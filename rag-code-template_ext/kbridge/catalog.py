"""Teacher pipeline: Document -> RecursiveCharacterTextSplitter -> OpenAIEmbeddings -> FAISS.
Adds document metadata, additive ingestion, staging, and atomic version activation.
"""
import json
import ipaddress
import os
import re
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from pydantic import BaseModel, Field, ConfigDict, ValidationError, field_validator, model_validator
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings
from .config import DATA_DIR, CATEGORY_IDS, llm_enabled
from .security import public_url
from .privacy import mask_user_text


def reviewed_license(value):
    value = value.strip()
    if len(value) < 3 or value.lower() in {'unverified', 'unknown', 'pending', 'not verified', '미확인', '확인 필요'}:
        raise ValueError('A reviewed reuse condition is required.')
    return value


def retrieval_terms(query):
    """Small Korean particle normalization, not an inference of new query facts."""
    terms = set(re.findall(r'[가-힣A-Za-z0-9]{2,}', query.lower()))
    for term in list(terms):
        stem = re.sub(r'(?:으로|에서|에게|까지|부터|처럼|보다|와|과|을|를|은|는|이|가|에|도)$', '', term)
        if len(stem) >= 2:
            terms.add(stem)
    return terms - {'어떤', '있는', '있나요', '주세요', '추천', '추천해', '한국', 'korean', 'please', 'recommend', 'the', 'can', 'what', 'where'}


def matching_place_ids(query, records):
    compact = re.sub(r'\s+', '', query).lower()
    return {r['id'] for r in records for name in (r['name'], r.get('name_en', ''))
            if len(name.strip()) >= 3 and re.sub(r'\s+', '', name).lower() in compact}


def same_place(left, right):
    """A shared article alone does not identify a place; keep storage untouched."""
    def name(record):
        value = re.sub(r'\s*(?:등록\s*테스트|복사본|registration\s+test|test\s+copy)\s*$', '', record['name'], flags=re.I)
        return re.sub(r'\W+', '', value).lower()
    if (left.get('kind', 'place') != 'place' or right.get('kind', 'place') != 'place'
            or left['category'] != right['category'] or left['source_url'] != right['source_url']
            or not name(left) or name(left) != name(right)):
        return False
    addresses = [re.sub(r'\s+', '', r.get('address', '')).lower() for r in (left, right)]
    coordinates = [(r.get('latitude'), r.get('longitude')) for r in (left, right)]
    return bool(addresses[0] and addresses[0] == addresses[1]) or (
        all(value is not None for point in coordinates for value in point) and coordinates[0] == coordinates[1])


def unique_place_candidates(ranked):
    def completeness(record):
        return (bool(record.get('latitude') is not None and record.get('longitude') is not None),
                len(record.get('supporting_sources', [])), bool(record.get('description_en')), len(record['description']))
    result = []
    for record, score in ranked:
        duplicate = next((index for index, (other, _) in enumerate(result) if same_place(record, other)), None)
        if duplicate is None:
            result.append((record, score))
        else:
            previous, previous_score = result[duplicate]
            chosen = max((previous, record), key=completeness)
            result[duplicate] = (chosen, max(previous_score, score))
    return sorted(result, key=lambda item: item[1], reverse=True)


class SupportingSource(BaseModel):
    """Administrator-reviewed evidence supplementing a place's original source."""
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=200)
    url: str
    license: str = Field(min_length=3, max_length=300)
    license_url: str
    published_at: str | None = Field(default=None, max_length=40)
    summary: str = Field(min_length=10, max_length=3000)
    author: str | None = Field(default=None, max_length=200)

    @model_validator(mode='after')
    def validate_source(self):
        for url in (self.url, self.license_url):
            public_url(url)
            host=urlparse(url).hostname.lower().rstrip('.')
            if host=='localhost' or host.endswith(('.localhost','.local','.internal')):
                raise ValueError('A public supporting source URL is required.')
            try: address=ipaddress.ip_address(host)
            except ValueError: address=None
            if address and not address.is_global:
                raise ValueError('A public supporting source URL is required.')
        self.license = reviewed_license(self.license)
        if not self.title.strip() or not self.summary.strip():
            raise ValueError('Supporting source title and summary are required.')
        return self


def supporting_text(record):
    """Keep the source title with its reviewed summary during both retrieval modes."""
    return '\n'.join(f"추가 근거: {source['title']}\n{source['summary']}"
                     for source in record.get('supporting_sources', []))


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    name: str = Field(min_length=1,max_length=150)
    name_en: str = Field(default='',max_length=150)
    category: str
    kind: str = 'place'
    description: str = Field(min_length=10,max_length=12000)
    description_en: str = Field(default='',max_length=12000)
    address: str = Field(default='',max_length=250)
    region: str = '서울'
    source_url: str
    license: str = Field(min_length=3,max_length=300)
    license_url: str
    source: str = 'web'
    page: int | None = Field(default=None,ge=1)
    updated_at: str | None = None
    ingested_at: str = ''
    price_krw: int | None = Field(default=None,ge=0)
    event_start: date | None = None
    event_end: date | None = None
    is_event: bool = False
    tags: list[str] = Field(default_factory=list,max_length=30)
    closed_weekdays: list[int] = Field(default_factory=list,max_length=7)
    latitude: float | None = Field(default=None,ge=-90,le=90,allow_inf_nan=False,strict=True)
    longitude: float | None = Field(default=None,ge=-180,le=180,allow_inf_nan=False,strict=True)
    booking_url: str | None = None
    supporting_sources: list[SupportingSource] = Field(default_factory=list, max_length=8)

    @field_validator('name', 'name_en', 'address')
    @classmethod
    def plain_place_labels(cls, value):
        # Names and map labels are plain text, never author-supplied HTML.
        if re.search(r'<[^>]*>|[\x00-\x08\x0b\x0c\x0e-\x1f]', value):
            raise ValueError('Place names and addresses must be plain text.')
        return value

    @model_validator(mode='after')
    def validate_record(self):
        self.license = reviewed_license(self.license)
        if self.category not in CATEGORY_IDS or self.source not in {'web','pdf'}:
            raise ValueError('Unknown category/source.')
        if self.kind not in {'place','reference'}:
            raise ValueError('Unknown record kind.')
        public_url(self.source_url); public_url(self.license_url)
        if self.booking_url: public_url(self.booking_url)
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('Latitude and longitude must both be supplied or both be empty.')
        if self.event_start and self.event_end and self.event_start > self.event_end:
            raise ValueError('Event date order is invalid.')
        if self.event_start or self.event_end:
            self.is_event = True
        if any(x not in range(7) for x in self.closed_weekdays):
            raise ValueError('Weekday must be between 0 and 6.')
        if len({source.url for source in self.supporting_sources}) != len(self.supporting_sources):
            raise ValueError('Duplicate supporting source URLs.')
        if not self.ingested_at:
            self.ingested_at = datetime.now(timezone.utc).isoformat()
        return self

class Catalog:
    def __init__(self, directory=None):
        self.directory = Path(directory or DATA_DIR / 'catalog')
        self.directory.mkdir(parents=True,exist_ok=True)
        self.lock = threading.RLock()
        self.version = 'empty'
        self.previous = None
        self.records = []
        self.stores = {}
        self.load()

    def embeddings(self):
        return OpenAIEmbeddings(model=os.getenv('EMBEDDING_MODEL','text-embedding-3-small'),request_timeout=30,max_retries=1)

    def place_metadata(self, identifiers):
        """Return only validated place labels/coordinates; never retrieve or call LLMs."""
        fields = ('id', 'name', 'name_en', 'category', 'address', 'latitude', 'longitude', 'source_url')
        with self.lock:
            stored = {r['id']: r for r in self.records if r.get('kind', 'place') == 'place'}
            items = []
            missing = []
            for ident in identifiers:
                record = stored.get(ident)
                if record is None:
                    missing.append(ident)
                    continue
                try:
                    parsed = Record.model_validate(record)
                except ValidationError:
                    # Old malformed entries cannot become trusted stamp/map data.
                    missing.append(ident)
                    continue
                items.append({field: getattr(parsed, field) for field in fields})
        return {'items': items, 'missing_ids': missing}

    def load(self):
        active = self.directory/'active.json'
        if not active.exists(): return
        state=json.loads(active.read_text())
        records, stores = self._read_version(state['version'])
        self.version=state['version']; self.previous=state.get('previous')
        self.records=records; self.stores=stores

    def _read_version(self, version):
        folder=self.directory/version
        records=json.loads((folder/'records.json').read_text())
        stores={}
        if llm_enabled():
            for source in ['web','pdf']:
                if (folder/source/'index.faiss').exists():
                    # Own generated local index only; never deserialize uploads.
                    stores[source]=FAISS.load_local(str(folder/source),self.embeddings(),allow_dangerous_deserialization=True)
        return records, stores

    def documents(self, records):
        splitter=RecursiveCharacterTextSplitter(chunk_size=1000,chunk_overlap=100)
        docs=[]
        for r in records:
            text=f"장소: {r['name']} ({r.get('name_en','')})\n분류: {r['category']}\n주소: {r.get('address','')}\n태그: {', '.join(r.get('tags',[]))}\n{r['description']}"
            if r.get('supporting_sources'): text+='\n'+supporting_text(r)
            if r.get('price_krw') is not None: text+=f"\n확인된 비용: {r['price_krw']}원"
            if r.get('event_start'): text+=f"\n행사 기간: {r['event_start']} ~ {r.get('event_end')}"
            metadata={k:r.get(k) for k in ['id','name','category','source','source_url','page','ingested_at','updated_at']}
            docs.extend(splitter.split_documents([Document(page_content=text,metadata=metadata)]))
        return docs

    def publish(self, records):
        # Callers hold the same lock across read-modify-write to avoid lost updates.
        with self.lock:
            parsed=[Record.model_validate(r).model_dump(mode='json') for r in records]
            if len({r['id'] for r in parsed})!=len(parsed): raise ValueError('Duplicate document IDs.')
            if len(parsed)>1000: raise ValueError('Prototype supports up to 1000 documents.')
            version=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]
            folder=self.directory/version;folder.mkdir()
            (folder/'records.json').write_text(json.dumps(parsed,ensure_ascii=False,indent=2))
            docs=self.documents(parsed);stores={}
            for source in ['web','pdf']:
                group=[d for d in docs if d.metadata['source']==source]
                if group and llm_enabled():
                    stores[source]=FAISS.from_documents(group,self.embeddings())
                    stores[source].save_local(str(folder/source))
            # Stage validation before atomic pointer replacement; failed embeddings keep old data active.
            if parsed and not docs: raise ValueError('No searchable chunks.')
            state={'version':version,'previous':self.version if self.version!='empty' else None,'count':len(parsed),'chunks':len(docs)}
            temp=self.directory/'active.tmp';temp.write_text(json.dumps(state));os.replace(temp,self.directory/'active.json')
            self.previous=state['previous'];self.version=version;self.records=parsed;self.stores=stores
            return state

    def add(self,record):
        with self.lock:
            r=Record.model_validate(record).model_dump(mode='json')
            return self.publish([x for x in self.records if x['id']!=r['id']]+[r])

    def delete(self,ident):
        with self.lock:
            if not any(r['id']==ident for r in self.records): raise KeyError(ident)
            return self.publish([r for r in self.records if r['id']!=ident])

    def rollback(self):
        with self.lock:
            if not self.previous: raise ValueError('No previous version.')
            old=self.version
            # Validate the whole target first. A missing/corrupt version must not
            # replace the active pointer or partially change in-memory state.
            target=self.previous
            records, stores=self._read_version(target)
            temp=self.directory/'active.tmp';temp.write_text(json.dumps({'version':self.previous,'previous':old}))
            os.replace(temp,self.directory/'active.json')
            self.version=target; self.previous=old; self.records=records; self.stores=stores
            return {'version':self.version,'count':len(self.records)}

    def search(self,query,categories,source='all',top_k=6,eligible_ids=None):
        query=mask_user_text(query)
        with self.lock:
            allowed={r['id']:r for r in self.records if r['category'] in categories and (source=='all' or r['source']==source) and (eligible_ids is None or r['id'] in eligible_ids)}
            scores={}
            for key,store in self.stores.items():
                if source not in ('all',key): continue
                for rank,(doc,distance) in enumerate(store.similarity_search_with_score(query,k=min(max(top_k*5,30),len(store.index_to_docstore_id)))):
                    ident=doc.metadata['id']
                    if ident in allowed:
                        scores[ident]=max(scores.get(ident,0),1/(1+float(distance)))
            terms=retrieval_terms(query)
            exact_places=matching_place_ids(query, allowed.values())
            for ident,r in allowed.items():
                body=' '.join([r['name'],r.get('name_en',''),r['description'],' '.join(r.get('tags',[])),supporting_text(r)]).lower()
                lexical=sum(1 for t in terms if t in body)
                title=' '.join([r['name'],r.get('name_en','')]).lower()
                title_matches=sum(1 for t in terms if t in title)
                # Category intent already gives a valid candidate universe; lexical evidence ranks it.
                scores[ident]=scores.get(ident,0)+lexical*.15+title_matches*.25+(1 if ident in exact_places else 0)
            ranked = [(allowed[i], s) for i, s in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)]
            ranked = unique_place_candidates(ranked)
            # Reserve category coverage BEFORE trimming. Otherwise many food chunks can
            # crowd every park out of the shortlist for a food + nature request.
            selected = []
            for category in categories:
                first = next((item for item in ranked if item[0]['category'] == category), None)
                if first is not None:
                    selected.append(first)
            reserved_count = len(selected)
            selected.extend(item for item in ranked if item not in selected)
            return selected[:max(top_k, reserved_count)]
