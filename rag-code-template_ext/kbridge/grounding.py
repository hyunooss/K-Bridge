"""Render registered evidence, never publish unchecked model paraphrases.

The model still selects candidates and may refuse insufficient evidence. Its
free-form answer/reason is not a factual source: source-local excerpts below
are the final text. English uses the reviewed English record when present.
This does not verify an administrator's source itself or its current validity.
"""
import hashlib
import json
from pathlib import Path


_QUALIFICATIONS = {
    item['record_id']: item
    for item in json.loads(Path(__file__).with_name('source_qualifications_en.json').read_text())['items']
}


def source_qualifications(record):
    """Reviewed translations apply only to the exact source they were checked against."""
    item = _QUALIFICATIONS.get(record['id'])
    if not item or record.get('source_url') != item['source_url']:
        return []
    source = record.get('description', '')
    if hashlib.sha256(source.encode()).hexdigest() != item['source_description_sha256']:
        return []
    return [part for part in item['qualifications'] if part['source_text'] in source]


def _quote(text):
    return ' '.join(str(text or '').split()).strip()


def evidence_reply(records, language):
    korean = language == 'ko'
    blocks = []
    evidence = []
    names = []
    for record in records:
        name = record['name'] if korean else record.get('name_en') or record['name']
        names.append(name)
        # description remains the Korean original until this step. The public
        # recommendation card is localized separately by the caller.
        translated = record.get('description_en') if not korean else None
        text = _quote(translated or record['description'])
        label = '등록 자료' if korean else ('Registered source' if translated else 'Registered source (original language)')
        if record.get('page'):
            label += f" · p. {record['page']}"
        stamp = record.get('updated_at') or record.get('ingested_at')
        if stamp:
            label += ' · ' + str(stamp)[:10]
        rows = [f'{name} — {label}: “{text}”']
        evidence.append({'record_id': record['id'], 'source_url': record['source_url'],
                         'field': 'description_en' if translated else 'description',
                         'text': text, 'page': record.get('page')})
        if translated:
            for part in source_qualifications(record):
                detail = part.get('kind') == 'detail'
                part_label = 'Additional source detail' if detail else 'Source qualification'
                rows.append(f'{part_label} (reviewed translation): “{part["text_en"]}”')
                evidence.append({'record_id': record['id'], 'source_url': record['source_url'],
                                 'field': 'description.detail' if detail else 'description.qualification', 'text': part['text_en'],
                                 'source_text': part['source_text'], 'page': record.get('page'),
                                 'translation_method': 'reviewed_static_source_detail' if detail else 'reviewed_static_source_qualification',
                                 'source_description_sha256': _QUALIFICATIONS[record['id']]['source_description_sha256']})
        # Keep each work/article's qualification with its own complete summary.
        # An English record is already a reviewed translation; do not append a
        # new, unreviewed model translation or pretend Korean prose is English.
        if korean or not translated:
            seen = {text}
            for source in record.get('supporting_sources', []):
                summary = _quote(source['summary'])
                if summary in seen:
                    continue
                seen.add(summary)
                date = f" ({source['published_at']})" if source.get('published_at') else ''
                article_label = '검토된 기사 요약' if korean else 'Reviewed article summary (original language)'
                rows.append(f"{article_label} · {source['title']}{date}: “{summary}”")
                evidence.append({'record_id': record['id'], 'source_url': source['url'],
                                 'field': 'supporting_sources.summary', 'text': summary, 'page': None})
        blocks.append('\n'.join(rows))
        # Reasons cannot leak an unsupported model inference into the cards.
        record['reason'] = ('등록 자료에서 고른 후보예요. 아래 답변에서 이 장소의 출처와 설명을 확인해 주세요.'
                            if korean else 'A candidate selected from registered sources. See this place’s description and sources in the answer.')
    intro = ('등록 자료에서 고른 후보와 확인할 수 있는 근거예요.' if korean else
             'Here are candidates and the evidence in the registered sources.')
    answer = intro + '\n\n' + '\n\n'.join(blocks)
    # Speech deliberately summarizes the selection, not a truncated quotation
    # that might omit a source's negation/qualification or read URLs aloud.
    spoken_names = ', '.join(names[:3])
    spoken = (f'등록 자료에서 {spoken_names}을 찾았어요. 장소별 설명과 출처를 화면에서 확인해 주세요.'
              if korean else f'I found {spoken_names} in the registered sources. Please read each place’s description and sources on the screen.')
    return answer, spoken, evidence
