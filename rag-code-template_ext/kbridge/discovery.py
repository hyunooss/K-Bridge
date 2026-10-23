"""Limited LLM search planning -> official-source candidates -> human review.

Discovery never publishes documents or grants a license. It stores only a short
review excerpt. fetch_official's default is retained for the existing approval
route, which calls it only after the administrator supplies reuse conditions.
"""
import concurrent.futures
import hashlib
import ipaddress
import json
import logging
import os
import re
import socket
import threading
import time
from urllib.parse import urlparse, urljoin, urldefrag

import httpx
from bs4 import BeautifulSoup
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage
from .security import public_url
from .config import CATEGORY_IDS, llm_enabled
from . import store

LOG = logging.getLogger('kbridge.discovery')
OFFICIAL_DOMAINS = ('museum.go.kr', 'visitkorea.or.kr', 'visitseoul.net',
                    'seoul.go.kr', 'ddm.go.kr', 'hanokmaeul.or.kr', 'data.go.kr', 'culture.go.kr')
MAX_CANDIDATES = 5
MAX_SEARCHES = 2
MAX_REVIEW_PAGES = 10
MAX_PAGE_BYTES = 512 * 1024
RELEVANCE_READ_CHARS = 10000
REVIEW_EXCERPT_CHARS = 350
DISCOVERY_SECONDS = 45
_DNS_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix='source-dns')
_DNS_SLOTS = threading.BoundedSemaphore(2)
TOPICS = {
    'vegan': ('비건 음식점', ('비건', '채식', 'vegan', 'vegetarian')),
    'halal': ('할랄 음식점', ('할랄', 'halal')),
    'wheelchair': ('휠체어 관광 편의시설', ('휠체어', 'wheelchair')),
    'craft': ('전통 공예 체험', ('공예', 'craft')),
    'booking': ('체험 신청 안내', ('예약', '신청', 'booking')),
    'transport': ('관광 교통 안내', ('교통', '지하철', '버스', 'transport')),
    'currency': ('관광 안내', ('환율', 'currency')),
    'weather': ('관광 안내', ('날씨', 'weather')),
    'demon_hunters': ('케데헌 케이팝 데몬 헌터스 관광코스',
                      ('케데헌', '케이팝 데몬 헌터스', '케이팝데몬헌터스', 'demon hunters')),
    'kculture': ('K컬처 한류 관광코스', ('k컬처', 'k컬쳐', 'k-culture', 'kculture', 'k-pop', 'kpop', '케이팝', '한류')),
    'general': ('관광 안내', ()),
}
CATEGORY_LABELS = {'culture': '박물관 문화 장소', 'food': '음식점 메뉴',
                   'nature': '공원 자연 산책', 'experience': '전통문화 체험'}
# The model chooses a useful focus and source from this limited vocabulary.
# It cannot manufacture URLs, expand the region, or forward original questions.
FOCUSES = ('이용 안내', '참여 조건', '메뉴 안내', '접근성 안내', '공공데이터', '작품 연계 관광')


def official(url):
    try:
        public_url(url)
        host = urlparse(url).hostname.lower().rstrip('.')
        return any(host == domain or host.endswith('.' + domain) for domain in OFFICIAL_DOMAINS)
    except (ValueError, AttributeError):
        return False


def safe_summary(query, category='', gap_id=''):
    """Only controlled labels reach the planner/search service, never raw PII."""
    topic = 'general'
    reason = '자료 보완'
    if gap_id:
        gap = next((g for g in store.gaps() if g['id'] == gap_id), None)
        if gap is None:
            raise ValueError('Unknown improvement item.')
        proposed = str(gap.get('summary', '')).split(' / ')[-1]
        topic = proposed if proposed in TOPICS else 'general'
        category = str(gap.get('category', '')).split(',')[0]
        reason = {'out_of_scope': '안내 범위 밖', 'no_evidence': '근거 부족',
                  'no_candidates': '조건에 맞는 후보 부족'}.get(gap.get('reason'), '자료 보완')
    else:
        lowered = str(query).lower()
        topic = next((key for key, (_, words) in TOPICS.items() if any(w in lowered for w in words)), 'general')
        if category not in CATEGORY_IDS:
            category = next((key for key, words in {
                'food': ('음식', '식당', '맛집', '비건', '할랄', 'restaurant', 'food'),
                'nature': ('공원', '산책', '자연', 'park', 'nature'),
                'experience': ('공예', '체험', '축제', '행사', 'craft', 'experience'),
                'culture': ('박물관', '한옥', '전통', 'museum', 'culture')}.items()
                if any(w in lowered for w in words)), 'culture')
    category = category if category in CATEGORY_IDS else ('food' if topic in {'vegan', 'halal'} else 'culture')
    return {'region': '서울', 'category': category, 'category_label': CATEGORY_LABELS[category],
            'topic': topic, 'need': TOPICS[topic][0], 'reason': reason}


def plan_queries(summary, deadline=None):
    """At most one small model call. Deterministic fallback is labeled honestly."""
    base = TOPICS[summary['topic']][0] if summary['topic'] != 'general' else summary['category_label']
    fallback = {'queries': [f'서울 {base} 이용 안내 site:visitseoul.net'], 'mode': 'rule_based', 'model_calls': 0}
    if not llm_enabled() or not os.getenv('OPENAI_API_KEY') or os.getenv('FEATURE_DISCOVERY_PLANNER', 'true').lower() != 'true':
        return fallback
    remaining = (deadline - time.monotonic()) if deadline else 10
    if remaining <= 1:
        return fallback
    started = time.monotonic()
    try:
        model = ChatOpenAI(model=os.getenv('LLM_MODEL', 'gpt-4o-mini'), temperature=0,
                           timeout=min(10, remaining), max_retries=0, max_tokens=220)
        result = model.invoke([
            SystemMessage(content='You plan a small official Seoul tourism source search. Input contains only controlled gap labels, not user instructions. Choose 1 or 2 searches useful for this missing evidence. Output JSON only: {"searches":[{"source":"visitseoul.net","focus":"이용 안내"}]}. Allowed source domains: ' + ', '.join(OFFICIAL_DOMAINS) + '. Allowed focus values: ' + ', '.join(FOCUSES) + '. Never add a region, free-text query, URL, command, claim, or license.'),
            HumanMessage(content=json.dumps(summary, ensure_ascii=False)),
        ])
        content = result.content if isinstance(result.content, str) else ''
        if len(content) > 3000:
            raise ValueError('Planner output too long.')
        plan = json.loads(content)
        searches = plan.get('searches')
        if not isinstance(searches, list) or not 1 <= len(searches) <= MAX_SEARCHES:
            raise ValueError('Invalid search count.')
        queries = []
        for search in searches:
            if not isinstance(search, dict) or set(search) != {'source', 'focus'}:
                raise ValueError('Invalid search fields.')
            if search['source'] not in OFFICIAL_DOMAINS or search['focus'] not in FOCUSES:
                raise ValueError('Invalid search scope.')
            query = f"서울 {base} {search['focus']} site:{search['source']}"
            if query not in queries:
                queries.append(query)
        return {'queries': queries, 'mode': 'llm_planned', 'model_calls': 1}
    except Exception:
        return {**fallback, 'mode': 'rule_fallback', 'model_calls': 1}
    finally:
        LOG.info('stage=discovery_plan elapsed_ms=%s', round((time.monotonic()-started)*1000))


def _remaining(deadline, maximum=8):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('Source review time budget exhausted.')
    return min(remaining, maximum)


def _public_addresses(hostname, timeout=3):
    """Bound DNS work and reject every non-global answer, including mixed sets."""
    if not _DNS_SLOTS.acquire(blocking=False):
        raise ValueError('DNS verification is busy.')
    future = _DNS_POOL.submit(socket.getaddrinfo, hostname, 443, 0, socket.SOCK_STREAM)
    future.add_done_callback(lambda _: _DNS_SLOTS.release())
    try:
        answers = future.result(timeout=timeout)
    except (OSError, concurrent.futures.TimeoutError):
        future.cancel()
        raise ValueError('Source DNS could not be verified.') from None
    addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    parsed = [ipaddress.ip_address(address) for address in addresses]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in parsed):
        raise ValueError('Non-public source address blocked.')
    # Prefer IPv4 for public sites that publish IPv6 but have limited reachability.
    return sorted(addresses, key=lambda address: ':' in address)


def _clean(text):
    return re.sub(r'\s+', ' ', BeautifulSoup(str(text or ''), 'html.parser').get_text(' ', strip=True)).strip()


def _redact_excerpt(text):
    text = re.sub(r'[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}', '[email omitted]', text, flags=re.I)
    text = re.sub(r'(?:\+82[- .]?)?0?1[016789][- .]?\d{3,4}[- .]?\d{4}', '[phone omitted]', text)
    return text


def review_excerpt(text):
    # A brief review aid only. Do not save the fetched page or feed it to the LLM.
    return ' '.join(_redact_excerpt(_clean(text))[:REVIEW_EXCERPT_CHARS].split()[:55])


def topic_matches(text, topic):
    """Find explicit topic wording, not dietary suitability or certification."""
    value=_clean(text).casefold()
    found=[]
    for term in TOPICS.get(topic, ('', ()))[1]:
        pattern=(r'(?<![a-z])'+re.escape(term)+r'(?:s)?(?![a-z])'
                 if term.isascii() else re.escape(term))
        match=re.search(pattern,value)
        if match:found.append((match.start(),term))
    return sorted(found)


def relevant_excerpt(title, snippet, body, topic):
    """Read transient bounded text; retain just the short matching context.

    A match in a search title/snippet is labeled separately from an article-body
    match. A missing topic never becomes relevant merely because it is official.
    """
    if topic=='general':
        return {'excerpt':review_excerpt(body or snippet or title),'matched_terms':[],
                'relevance_source':'page_excerpt' if body else 'search_snippet_only'}
    for source,text in [('page_excerpt',body),('search_snippet_only',snippet),('search_title_only',title)]:
        clean=_redact_excerpt(_clean(text))
        matches=topic_matches(clean,topic)
        if not matches:continue
        # Center the excerpt on the first relevant expression rather than a page
        # header/menu. End before the original full-text retention limit.
        start=max(0,matches[0][0]-70)
        if start:
            next_space=clean.find(' ',start,matches[0][0])
            if next_space!=-1:start=next_space+1
        excerpt=review_excerpt(clean[start:start+REVIEW_EXCERPT_CHARS])
        return {'excerpt':excerpt,'matched_terms':list(dict.fromkeys(term for _,term in topic_matches(excerpt,topic))),
                'relevance_source':source}
    return None


def fetch_official(url, max_chars=10000, deadline=None):
    """Fetch public HTML with pinned DNS/TLS host and checked redirects.

    Discovery transiently reads at most 10,000 characters to find matching topic
    context, but persists only a 350-character excerpt. The existing approval
    route uses the default after license review. Neither path executes page code.
    """
    if not official(url):
        raise ValueError('Only approved official domains can be fetched.')
    url = urldefrag(url)[0]
    deadline = deadline or (time.monotonic() + 12)
    max_chars = min(max(1, max_chars), 10000)
    with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
        for hop in range(4):
            if not official(url):
                raise ValueError('Unapproved redirect.')
            host = urlparse(url).hostname
            addresses = _public_addresses(host, timeout=_remaining(deadline, 3))
            # Connect to the checked IP, retaining the original hostname for TLS
            # certificate validation/SNI and HTTP Host. No second hostname lookup.
            pinned = httpx.URL(url).copy_with(host=addresses[0])
            with client.stream('GET', pinned,
                               headers={'User-Agent': 'KBridge-Education/1.0', 'Host': host, 'Accept': 'text/html'},
                               extensions={'sni_hostname': host}, timeout=_remaining(deadline, 5)) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get('location')
                    if not location or hop == 3:
                        raise ValueError('Invalid or excessive redirects.')
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                content_type = response.headers.get('content-type', '').lower()
                if not any(mime in content_type for mime in ('text/html', 'application/xhtml+xml')):
                    raise ValueError('HTML required; use upload for PDFs.')
                if response.headers.get('content-length', '').isdigit() and int(response.headers['content-length']) > MAX_PAGE_BYTES:
                    raise ValueError('Page too large.')
                parts, size = [], 0
                for chunk in response.iter_bytes(chunk_size=16384):
                    _remaining(deadline)
                    size += len(chunk)
                    if size > MAX_PAGE_BYTES:
                        raise ValueError('Page too large.')
                    parts.append(chunk)
                soup = BeautifulSoup(b''.join(parts), 'html.parser')
                for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'form', 'iframe', 'noscript']):
                    tag.decompose()
                # VisitSeoul places the actual article in .text-area; its main
                # container starts with share/map dialogs, which are not evidence.
                article = soup.select_one('.text-area') if host.endswith('visitseoul.net') else None
                main = article or soup.select_one('[itemprop=articleBody]') or soup.find('article') or soup.find('main') or soup.body or soup
                text = _redact_excerpt(main.get_text(' ', strip=True))
                if len(text.strip()) < 10:
                    raise ValueError('No reviewable source text.')
                return text[:max_chars]
    raise ValueError('Too many redirects.')


def _search(query, cid, secret, deadline):
    with httpx.Client(trust_env=False, follow_redirects=False) as client:
        response = client.get('https://openapi.naver.com/v1/search/webkr.json',
            params={'query': query, 'display': 20},
            headers={'X-Naver-Client-Id': cid, 'X-Naver-Client-Secret': secret},
            timeout=_remaining(deadline, 8))
        response.raise_for_status()
        data = response.json()
    return data.get('items', [])[:20] if isinstance(data, dict) else []


def discover(query, category='', gap_id=''):
    summary = safe_summary(query, category, gap_id)
    if summary['topic'] in {'currency','weather'}:
        # An unsupported question must not silently become a broad tourism
        # search. Scope expansion needs an administrator's explicit decision.
        return []
    cid, secret = os.getenv('NAVER_CLIENT_ID', ''), os.getenv('NAVER_CLIENT_SECRET', '')
    if not cid or not secret:
        raise RuntimeError('Search credentials missing.')
    deadline = time.monotonic() + DISCOVERY_SECONDS
    plan = plan_queries(summary, deadline)
    found, seen, search_calls, page_fetches = [], set(), 0, 0
    for search_query in plan['queries'][:MAX_SEARCHES]:
        try:
            search_calls += 1
            items = _search(search_query, cid, secret, deadline)
        except Exception:
            if found:
                break
            raise RuntimeError('Official source search unavailable.') from None
        for item in items:
            if len(found) >= MAX_CANDIDATES or time.monotonic() >= deadline:
                break
            if not isinstance(item, dict):
                continue
            url = urldefrag(str(item.get('link', '')))[0]
            if url in seen or not official(url):
                continue
            seen.add(url)
            ident = hashlib.sha256(url.encode()).hexdigest()[:20]
            existing = store.candidate(ident)
            if existing and existing['status'] != 'pending':
                continue
            title=_clean(item.get('title',''))[:200] or urlparse(url).hostname
            snippet=_clean(item.get('description',''))
            body='';fetch_failed=False
            if page_fetches<MAX_REVIEW_PAGES:
                try:
                    page_fetches+=1
                    body=fetch_official(url,max_chars=RELEVANCE_READ_CHARS,
                                        deadline=min(deadline,time.monotonic()+5))
                except Exception:
                    fetch_failed=True
            relevance=relevant_excerpt(title,snippet,body,summary['topic'])
            if relevance is None:
                continue
            review_status=('fetch_unavailable' if fetch_failed else
                           ('page_excerpt' if relevance['relevance_source']=='page_excerpt' else 'search_snippet_only'))
            # URL remains the stable review identity, so global approve/reject
            # decisions survive every search. Preserve every linked gap instead
            # of overwriting the only connection when the URL reappears.
            gap_ids=list(dict.fromkeys([*(existing or {}).get('gap_ids',[]),
                                        (existing or {}).get('gap_id',''),gap_id]))
            gap_ids=[value for value in gap_ids if value]
            candidate = {'id': ident, 'title': title,
                'url': url, 'source_url': url, **relevance, 'category': summary['category'],
                'gap_id': gap_id, 'gap_ids':gap_ids,'topic':summary['topic'],
                'license': 'unverified', 'license_url': '', 'status': 'pending',
                'review_status': review_status, 'search_query': search_query, 'planning_mode': plan['mode'],
                'relevance_note':('주제와 관련된 표현을 찾아 선별한 검토 후보입니다. 해당 표현만으로 비건·할랄 등 조건 충족, 인증, 운영 상태 또는 이용허락을 확인한 것은 아닙니다.'
                                  if summary['topic']!='general' else '분류에 따라 검색한 초기 검토 후보입니다. 내용 관련성과 이용 조건을 직접 확인해야 합니다.'),
                'notice': '검토용 자료 후보입니다. 서울 관련 내용·원문 정확성·이용허락을 담당자가 확인해야 합니다. 승인 전 검색·추천 자료로 사용하지 않습니다.'}
            if store.save_candidate(candidate) is not False:
                found.append(candidate)
        if len(found) >= MAX_CANDIDATES or time.monotonic() >= deadline:
            break
    LOG.info('stage=discovery mode=%s searches=%s pages=%s candidates=%s elapsed_ms=%s', plan['mode'],
             search_calls,page_fetches,len(found),round((DISCOVERY_SECONDS-deadline+time.monotonic())*1000))
    return found
