"""Offline retrieval/rights regressions; synthetic places and mocked LLM only."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from datetime import date
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rag-code-template_ext'))
from pydantic import ValidationError
from kbridge import engine
from kbridge.catalog import Catalog, Record, SupportingSource, retrieval_terms, same_place


def record(ident, name, **changes):
    return Record.model_validate({**dict(id=ident, name=name, category='culture',
        description='자동 검사 전용 가상 장소 자료입니다. 실제 관광 장소가 아닙니다.',
        address='서울 가상구 예시로 1', source_url=f'https://example.org/{ident}',
        license='CC0 synthetic fixture', license_url='https://example.org/license'), **changes}).model_dump(mode='json')


def request(prompt):
    return SimpleNamespace(prompt=prompt, language='ko', category=None, profile={},
                           budget=None, travel_date=None, top_k=4, source='all')


class RetrievalBoundariesTests(unittest.TestCase):
    def setUp(self):
        for mocked in (patch.dict(os.environ, {'RAG_OFFLINE': 'true'}),
                       patch.object(engine.store, 'record_gap'),
                       patch.object(engine, 'review_stats', return_value=[])):
            mocked.start(); self.addCleanup(mocked.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.catalog = Catalog(self.temp.name)

    def test_korean_particles_preserve_topic_and_named_place(self):
        terms = retrieval_terms('한국 공예를 볼 수 있는 박물관을 추천해 주세요. 가상한방센터에서')
        self.assertTrue({'공예', '박물관', '가상한방센터'}.issubset(terms))
        self.assertNotIn('한국', terms)

    def test_specialist_museum_outranks_generic_culture_after_particle_normalization(self):
        self.catalog.records = [record(f'generic-{i}', f'가상 역사박물관 {i}',
                                      description='한국 문화를 소개하는 가상의 역사 전시 장소입니다.') for i in range(7)]
        self.catalog.records.append(record('craft', '가상공예박물관'))
        ranked = self.catalog.search('한국 공예를 볼 수 있는 박물관을 추천해 주세요.', ['culture'], top_k=4)
        self.assertEqual(ranked[0][0]['id'], 'craft')

    def test_exact_place_title_is_preserved_with_case_particle(self):
        self.catalog.records = [record(f'generic-{i}', f'가상 박물관 {i}') for i in range(7)]
        self.catalog.records.append(record('named', '가상한방진흥센터'))
        ranked = self.catalog.search('가상한방진흥센터에서 어떤 전시를 볼 수 있나요?', ['culture'], top_k=4)
        self.assertEqual(ranked[0][0]['id'], 'named')

    def test_named_relationship_question_uses_registered_category(self):
        self.catalog.records = [record('named', '가상한방진흥센터')]
        result = engine.answer(request('가상한방진흥센터는 케데헌이나 트웰브와 어떤 관련이 있나요?'), self.catalog)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([r['id'] for r in result['recommendations']], ['named'])
        # Recognizing a place never bypasses a fixed unsupported-topic boundary.
        result = engine.answer(request('가상한방진흥센터 관련 오늘 날씨는?'), self.catalog)
        self.assertEqual(result['status'], 'out_of_scope')

    def test_retrieving_named_place_does_not_force_unsupported_exhibition_answer(self):
        self.catalog.records = [record('named', '가상한방진흥센터')]
        reply = SimpleNamespace(content=json.dumps({'answer':'', 'spoken_answer':'', 'record_ids':[],
                                                     'reasons':[], 'insufficient':True}))
        with patch.object(engine, 'llm_enabled', return_value=True), patch.object(engine, 'llm') as model:
            model.return_value.invoke.return_value = reply
            result = engine.answer(request('가상한방진흥센터에서 어떤 전시를 볼 수 있나요?'), self.catalog)
        self.assertEqual(result['status'], 'no_evidence')
        self.assertEqual(result['recommendations'], [])

    def test_duplicate_registration_preserves_complete_record_and_fills_next_slot(self):
        original = record('original', '가상공원', category='nature', latitude=37.5, longitude=127.0)
        duplicate = record('copy', '가상공원 등록 테스트', category='nature', source_url=original['source_url'])
        other = record('other', '다른공원', category='nature')
        self.catalog.records = [duplicate, original, other]
        ranked = self.catalog.search('공원 추천', ['nature'], top_k=2)
        self.assertEqual({r['id'] for r, _ in ranked}, {'original', 'other'})
        self.assertEqual(len(self.catalog.records), 3)

    def test_shared_article_or_address_does_not_merge_distinct_places(self):
        left = record('one', '가상 제1박물관')
        right = record('two', '가상 제2박물관', source_url=left['source_url'])
        self.assertFalse(same_place(left, right))
        self.assertFalse(same_place(left, {**left, 'source_url':'https://example.org/other'}))
        self.assertFalse(same_place(left, {**left, 'address':'다른 주소'}))

    def test_reference_documents_are_not_deduplicated_as_places(self):
        left = record('page-one', '가상 안내문', kind='reference', source='pdf', page=1)
        right = {**left, 'id':'page-two', 'page':2}
        self.assertFalse(same_place(left, right))

    def test_both_primary_and_supporting_records_require_reviewed_rights(self):
        for value in ['unverified', 'UNKNOWN', 'pending', 'not verified', '미확인', '확인 필요', '   ']:
            with self.subTest(license=value):
                with self.assertRaises(ValidationError): record('one', '가상 장소', license=value)
                with self.assertRaises(ValidationError):
                    SupportingSource(title='가상 출처', url='https://example.org/article',
                        license=value, license_url='https://example.org/license', summary='가상 출처의 자동 검사용 설명입니다.')

    def activity_records(self):
        return [record('wood', '가상 목공예 공간', category='experience', tags=['목공예', '공예체험']),
                record('knot', '가상 매듭 공간', category='experience', tags=['매듭체험']),
                record('food', '가상 식당', category='food', description='김치를 포함한 가상 식사 메뉴를 소개합니다.'),
                record('park', '가상 공원', category='nature')]

    def test_explicit_activity_excludes_other_crafts_but_preserves_requested_food(self):
        docs = self.activity_records()
        ids = engine.filter_records(docs, ['experience', 'food'], None, date(2026,10,24), '목공예 체험과 음식점 추천')
        self.assertEqual(ids, {'wood', 'food'})
        self.catalog.records = docs
        result = engine.answer(request('목공예 체험과 음식점을 추천해 주세요.'), self.catalog)
        self.assertEqual({r['id'] for r in result['recommendations']}, {'wood', 'food'})

    def test_alternative_activities_accept_either_while_both_request_needs_both(self):
        docs = self.activity_records()[:2]
        query = '목공예 또는 매듭 체험 추천'
        self.assertEqual(engine.filter_records(docs, ['experience'], None, date(2026,10,24), query), {'wood', 'knot'})
        self.assertEqual(engine.missing_activities(docs[:1], query, ['experience']), set())
        self.assertEqual(engine.missing_activities(docs[:1], '목공예와 매듭 체험', ['experience']), {'knot'})
        self.assertEqual(engine.missing_activities(docs[:1], 'woodworking or knot workshop', ['experience']), set())

    def test_excluded_activity_is_not_recommended(self):
        docs = self.activity_records()[:2]
        for query in ['목공예 말고 매듭 체험', '목공예 체험은 제외하고 매듭 체험',
                      'not woodworking, knot workshop please']:
            with self.subTest(query=query):
                self.assertEqual(engine.filter_records(docs, ['experience'], None, date(2026,10,24), query), {'knot'})

    def test_missing_activity_returns_no_evidence_without_generating_an_alternative(self):
        self.catalog.records = [self.activity_records()[1]]
        with patch.object(engine, 'llm') as model:
            result = engine.answer(request('목공예를 체험할 곳을 추천해 주세요.'), self.catalog)
        self.assertEqual(result['status'], 'no_evidence')
        model.assert_not_called()

    def test_negative_program_evidence_is_not_positive_activity_support(self):
        unavailable = record('closed', '가상 목공예 공간', category='experience',
                             description='목공예 체험은 제공하지 않습니다. 전시 관람만 안내하는 가상 자료입니다.')
        self.assertNotIn('woodwork', engine.record_activities(unavailable))

    def test_eating_kimchi_does_not_request_kimchi_making(self):
        self.assertEqual(engine.activity_request('김치를 먹고 목공예 체험을 하고 싶어요.')[0], {'woodwork'})
        self.assertEqual(engine.activity_request('김치 만들기 체험')[0], {'kimchi'})
        self.assertEqual(engine.activity_request('kimchi-making workshop')[0], {'kimchi'})

    def test_budget_menu_is_extracted_only_from_matching_explicit_source_scope(self):
        menu = record('food', '가상 식당', category='food', price_krw=10000,
            description='큰 메뉴 30,000원. 예산 필터에 사용하는 가격은 자료에 표시된 가상국밥 1메뉴의 가격 10,000원이며 전체 식사 금액이 아닙니다.')
        self.assertEqual(engine.documented_budget_menu(menu), {'name':'가상국밥', 'price_krw':10000})
        self.assertIsNone(engine.documented_budget_menu({**menu, 'price_krw':30000}))
        self.assertIsNone(engine.documented_budget_menu(record('unknown', '가상 식당', category='food')))

    def test_multi_area_caveat_survives_generation_and_scope_fields_reach_model(self):
        park = record('park', '가상 공원', category='nature', description='원본은 A·B·C·D 네 구역을 함께 다룹니다. 여러 구역의 시설은 별도로 확인해야 합니다.')
        food = record('food', '가상 식당', category='food', price_krw=10000,
            description='예산 필터에 사용하는 가격은 자료에 표시된 가상국밥 1메뉴의 가격 10,000원이며 전체 식사 금액이 아닙니다.')
        self.catalog.records = [park, food]
        reply = SimpleNamespace(content=json.dumps({'answer':'가상 후보입니다.', 'spoken_answer':'가상 후보입니다.',
            'record_ids':['park','food'], 'reasons':{'park':'등록 공원', 'food':'등록 식당'}, 'insufficient':False}))
        with patch.object(engine, 'llm_enabled', return_value=True), patch.object(engine, 'llm') as model:
            model.return_value.invoke.return_value = reply
            result = engine.answer(request('식비 2만원 이하 음식점과 공원을 추천해 주세요.'), self.catalog)
        self.assertIn('여러 구역을 함께', result['scope_notice'])
        self.assertIn('방문할 구역의 시설을 따로 확인', result['spoken_answer'])
        prompt = model.return_value.invoke.call_args.args[0][0].content
        self.assertIn('"documented_budget_menu": {"name": "가상국밥", "price_krw": 10000}', prompt)
        self.assertIn('"source_covers_multiple_areas": true', prompt)
        self.assertIn('exhibition details are unverified', prompt)

    def test_model_cannot_silently_drop_one_of_two_required_activities(self):
        self.catalog.records = self.activity_records()[:2]
        reply = SimpleNamespace(content=json.dumps({'answer':'목공예만 추천', 'spoken_answer':'목공예만 추천',
            'record_ids':['wood'], 'reasons':{'wood':'목공예'}, 'insufficient':False}))
        with patch.object(engine, 'llm_enabled', return_value=True), patch.object(engine, 'llm') as model:
            model.return_value.invoke.return_value = reply
            result = engine.answer(request('목공예와 매듭 체험을 모두 추천해 주세요.'), self.catalog)
        self.assertEqual(result['status'], 'no_evidence')


if __name__ == '__main__':
    unittest.main()
