"""Regression tests with synthetic records only; no API calls or live-event claims."""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rag-code-template_ext'))
from fastapi import HTTPException
from kbridge import engine, security
from kbridge.catalog import Catalog, Record


def record(ident, category, **kwargs):
    base = dict(id=ident, name=ident, name_en=ident, category=category,
                description='Synthetic test fixture describing a registered place.',
                address='서울 용산구', source_url='https://example.org/source',
                license='CC0 synthetic fixture', license_url='https://example.org/license',
                source='web', ingested_at='2026-10-23T00:00:00Z')
    return Record.model_validate({**base, **kwargs}).model_dump(mode='json')


def request(prompt, **kwargs):
    return SimpleNamespace(**{**dict(prompt=prompt, language='ko', category=None, profile={},
                                    budget=None, travel_date=None, top_k=4, source='all'), **kwargs})


class RagReviewTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'RAG_OFFLINE': 'true', 'FEATURE_PROFILES': 'true',
                                          'JWT_SECRET': 'synthetic-test-secret-' + 'x'*32})
        self.env.start()
        self.today = patch.object(engine, 'seoul_today', return_value=date(2026, 10, 23))
        self.today.start()
        self.gaps = patch.object(engine.store, 'record_gap')
        self.gaps.start()
        self.stats = patch.object(engine, 'review_stats', return_value=[])
        self.stats.start()
        self.temp = tempfile.TemporaryDirectory()
        self.catalog = Catalog(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()
        self.stats.stop(); self.gaps.stop(); self.today.stop(); self.env.stop()

    def test_museum_is_origin_not_destination(self):
        for prompt in ['국중박 보고 공원 추천', '국중박 관람 후 산책할 공원',
                       '박물관을 보고 나서 공원을 가고 싶어요',
                       'After visiting the National Museum of Korea recommend a park',
                       '국립중앙박물관 방문 후 갈 만한 공원을 추천해 주세요.',
                       '박물관에 다녀온 뒤 공원 추천',
                       'Please recommend a park to visit after the National Museum of Korea.',
                       'After a visit to the museum, recommend a park',
                       '국립중앙박물관 방문 후 갈 공원 추천 Please recommend a park to visit after the National Museum of Korea.']:
            self.assertEqual(engine.classify(prompt), ('search', ['nature']), prompt)

    def test_craft_museum_is_not_a_workshop_request(self):
        self.assertEqual(engine.classify('한국 공예를 볼 수 있는 박물관'), ('search', ['culture']))

    def test_myeongdong_condition_does_not_admit_other_junggu_restaurants(self):
        docs=[record('myeongdong','food',address='서울 중구 명동길'),record('elsewhere','food',address='서울 중구 초동')]
        self.assertEqual(engine.filter_records(docs,['food'],None,date(2026,10,23),'명동 음식점 추천'),{'myeongdong'})

    def test_pdf_reference_is_evidence_not_stamp_place(self):
        self.catalog.records=[record('pdfpage','nature',kind='reference',source='pdf',page=1)]
        result=engine.answer(request('공원 설명'),self.catalog)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['recommendations'],[])
        self.assertEqual(result['sources'][0]['id'],'pdfpage')

    def test_museum_desired_visit_remains_culture(self):
        self.assertEqual(engine.classify('박물관 보고 싶어요'), ('search', ['culture']))
        self.assertEqual(engine.classify('Please recommend a museum to visit.'), ('search', ['culture']))

    def test_question_overrides_old_category_chip(self):
        self.assertEqual(engine.classify('국중박 보고 공원 추천', 'culture')[1], ['nature'])
        self.assertEqual(engine.classify('추천해주세요', 'culture')[1], ['culture'])

    def test_no_setup_is_required_and_old_interests_do_not_limit_results(self):
        all_categories=[c['id'] for c in engine.CATEGORIES]
        self.assertEqual(engine.classify('어디 가면 좋을까요?', profile={'interests':['food','nature']})[1], all_categories)
        self.assertEqual(engine.classify('어디 가면 좋을까요?')[1], all_categories)

    def test_explicit_companion_overrides_profile(self):
        self.assertEqual(engine.effective_companion('부모님과 공원에 가요', {'companion':'solo'}), 'parents')

    def test_preference_boost_uses_documented_tags(self):
        yes = record('craft', 'experience', tags=['부모님과함께','age:30s'])
        no = record('other', 'experience')
        profile = {'interests':['experience'], 'age_group':'30s'}
        self.assertGreater(engine.preference_boost(yes, profile, 'parents'), engine.preference_boost(no, profile, 'parents'))

    def test_vegan_restriction_only_filters_food(self):
        docs = [record('park', 'nature'), record('vegan', 'food', tags=['vegan']), record('unknown', 'food')]
        ids = engine.filter_records(docs, ['food','nature'], None, date(2026,10,23), '비건 식당과 공원')
        self.assertEqual(ids, {'park','vegan'})

    def test_food_budget_does_not_assume_park_price(self):
        docs = [record('park', 'nature'), record('meal', 'food', price_krw=10000), record('unknown', 'food')]
        ids = engine.filter_records(docs, ['food','nature'], 20000, date(2026,10,23), '식비 2만원 식당과 공원')
        self.assertEqual(ids, {'park','meal'})

    def test_per_place_budget_rejects_unknown_price(self):
        ids = engine.filter_records([record('park', 'nature')], ['nature'], 20000, date(2026,10,23), '공원 추천')
        self.assertEqual(ids, set())

    def test_saved_budget_does_not_hide_unpriced_parks(self):
        self.catalog.records=[record('park','nature')]
        for profile,budget in [({},None),({'budget':20000},None),({},20000),({'budget':0},None)]:
            result=engine.answer(request('국립중앙박물관 근처에서 산책할 공원을 추천해 주세요.',profile=profile,budget=budget),self.catalog)
            self.assertEqual(result['status'],'ok')
            self.assertEqual(result['recommendations'][0]['id'],'park')
            if budget is not None or profile:
                self.assertIn('가격 자료가 없는',result['budget_notice'])
        strict=engine.answer(request('입장료 2만원 이하 공원 추천'),self.catalog)
        self.assertEqual(strict['status'],'no_candidates')

    def test_question_language_is_independent_from_ui_and_speech_hint(self):
        for prompt,ui,hint,expected in [
            ('국립중앙박물관 근처 공원 추천','en','en','ko'),
            ('Please recommend a park near the National Museum of Korea','ko','ko','en'),
            ('Please recommend a park near 국립중앙박물관','ko','ko','en'),
            ('K-pop에 관심있어요. 공원 추천해주세요','en','en','ko')]:
            self.catalog.records=[record('park','nature')]
            result=engine.answer(request(prompt,language=ui,input_language=hint),self.catalog)
            self.assertEqual(result['language'],expected)
        result=engine.answer(request('What is the exchange rate?',language='ko'),self.catalog)
        self.assertEqual(result['language'],'en')
        self.assertIn('outside',result['answer'])

    def test_travel_notes_consider_documented_facilities_without_claiming_accessibility(self):
        self.catalog.records=[record('park','nature',description='등록된 공원 시설은 벤치와 잔디광장입니다.')]
        result=engine.answer(request('공원 추천',profile={'travel_notes':['step_free','stroller','low_stairs_rest']}),self.catalog)
        self.assertEqual(result['status'],'ok')
        self.assertTrue(result['needs_review'])
        self.assertIn('모든 조건을 충족한다고 확인된 것은 아니',result['travel_notes_notice'])
        self.assertGreater(engine.preference_boost(self.catalog.records[0],{'travel_notes':['low_stairs_rest']},'other'),0)
        strict=engine.answer(request('휠체어 이용 가능한 공원 추천',profile={'travel_notes':['step_free']}),self.catalog)
        self.assertEqual(strict['status'],'no_evidence')

    def test_old_age_and_interests_no_longer_boost_candidates(self):
        r=record('park','nature',tags=['age:30s'])
        self.assertEqual(engine.preference_boost(r,{'age_group':'30s','interests':['nature']},'other'),0)

    def test_old_demographic_notes_do_not_infer_access_requirements(self):
        profile={'travel_notes':['senior','child','disability']}
        self.assertEqual(engine.effective_travel_notes('어르신과 아이와 공원 산책',profile),[])
        self.assertEqual(engine.preference_boost(record('park','nature',tags=['wheelchair','bench']),profile,'other'),0)
        self.assertEqual(engine.effective_travel_notes('유모차 이용 가능한 공원',profile),['stroller'])

    def test_access_preferences_require_documented_tags_for_boost(self):
        profile={'travel_notes':['step_free','stroller']}
        unknown=record('park','nature',description='잔디광장과 어린이 놀이터가 있는 공원. 휠체어 이용 여부는 미확인입니다.')
        self.assertEqual(engine.preference_boost(unknown,profile,'other'),0)
        known=record('accessible','nature',tags=['stroller_accessible','step_free'])
        self.assertGreater(engine.preference_boost(known,profile,'other'),0)

    def test_grouped_dietary_preferences_boost_only_food_and_do_not_claim_certification(self):
        profile={'travel_notes':['vegetarian_vegan','pork_free_halal']}
        veggie=record('veggie','food',tags=['vegetarian','pork_free'])
        park=record('park','nature',tags=['vegetarian','pork_free'])
        self.assertGreater(engine.preference_boost(veggie,profile,'other'),0)
        self.assertEqual(engine.preference_boost(park,profile,'other'),0)
        self.catalog.records=[veggie,park]
        result=engine.answer(request('음식점과 공원 추천',profile=profile),self.catalog)
        self.assertEqual({r['id'] for r in result['recommendations']},{'veggie','park'})
        self.assertIn('각각 별도 조건',result['travel_notes_notice'])
        self.assertIn('채식 메뉴와 비건 메뉴는 다르',result['travel_notes_notice'])
        # A broad preference must never weaken an explicitly vegan query.
        strict=engine.answer(request('비건 음식점 추천',profile=profile),self.catalog)
        self.assertEqual(strict['status'],'no_evidence')

    def test_expired_and_undated_events_not_recommended(self):
        docs = [record('expired','experience',is_event=True,event_start='2026-10-01',event_end='2026-10-22'),
                record('undated','experience',is_event=True),
                record('current','experience',is_event=True,event_start='2026-10-23',event_end='2026-10-24')]
        ids = engine.filter_records(docs, ['experience'], None, date(2026,10,23), '축제')
        self.assertEqual(ids, {'current'})

    def test_date_fields_imply_event(self):
        self.assertTrue(record('dated','experience',event_start='2026-10-23')['is_event'])

    def test_event_question_does_not_substitute_craft_places(self):
        docs=[record('craft','experience'),record('festival','experience',event_start='2026-10-23',event_end='2026-10-24')]
        self.assertEqual(engine.filter_records(docs,['experience'],None,date(2026,10,23),'오늘 축제 추천'), {'festival'})
        self.assertEqual(engine.filter_records(docs,['experience'],None,date(2026,10,23),'traditional festival'), {'festival'})

    def test_broken_rollback_preserves_current_catalog(self):
        self.catalog.publish([record('original','nature')])
        previous=self.catalog.version
        self.catalog.publish([record('current','food')])
        current=self.catalog.version
        pointer=(self.catalog.directory/'active.json').read_text()
        (self.catalog.directory/previous/'records.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.catalog.rollback()
        self.assertEqual(self.catalog.version,current)
        self.assertEqual([r['id'] for r in self.catalog.records],['current'])
        self.assertEqual((self.catalog.directory/'active.json').read_text(),pointer)

    def test_tomorrow_and_day_after_tomorrow(self):
        self.assertEqual(engine.constraints('내일 축제', request(''))[1], date(2026,10,24))
        self.assertEqual(engine.constraints('모레 축제', request(''))[1], date(2026,10,25))

    def test_weekend_must_clarify_even_with_profile_date(self):
        with self.assertRaises(engine.ClarificationNeeded):
            engine.constraints('이번 주말 축제', request('', profile={'travel_date':'2026-10-24'}))
        result = engine.answer(request('이번 주말 축제'), self.catalog)
        self.assertEqual(result['status'], 'clarify')
        self.assertIn('YYYY-MM-DD', result['answer'])

    def test_explicit_date_resolves_weekend(self):
        self.assertEqual(engine.constraints('이번 주말 2026-10-24 축제', request(''))[1], date(2026,10,24))

    def test_total_budget_requires_clarification(self):
        result = engine.answer(request('총예산 5만원으로 음식점과 공원 코스'), self.catalog)
        self.assertEqual(result['status'], 'clarify')
        self.assertIn('합계', result['answer'])

    def test_precise_walking_time_requires_clarification(self):
        result = engine.answer(request('국중박 근처 도보 10분 공원 추천'), self.catalog)
        self.assertEqual(result['status'], 'clarify')
        self.assertIn('도보 시간', result['answer'])

    def test_near_museum_filters_district_not_distance(self):
        self.catalog.records = [record('yongsan','nature'), record('jongno','nature',address='서울 종로구')]
        result = engine.answer(request('국중박 근처 공원 추천'), self.catalog)
        self.assertEqual([r['id'] for r in result['recommendations']], ['yongsan'])
        self.assertIn('도보 시간', result['proximity_notice'])

    def test_search_keeps_all_requested_categories(self):
        self.catalog.records = [record('food'+str(i),'food',description='음식 맛집 식당 점심 synthetic fixture') for i in range(10)] + [record('park','nature')]
        result = self.catalog.search('음식 맛집 식당 점심', ['food','nature'], top_k=2)
        self.assertEqual({r['category'] for r,_ in result}, {'food','nature'})

    def test_category_with_no_matching_food_does_not_generate(self):
        self.catalog.records = [record('park','nature'), record('unknown','food')]
        with patch.object(engine, 'llm') as model:
            result = engine.answer(request('비건 음식점과 공원 추천'), self.catalog)
        self.assertEqual(result['status'], 'no_evidence')
        self.assertEqual(result['recommendations'], [])
        model.assert_not_called()

    def test_missing_data_uses_short_spoken_template(self):
        result = engine.answer(request('비건 음식점 추천'), self.catalog)
        self.assertTrue(result['logged'])
        self.assertNotIn('기록', result['spoken_answer'])
        self.assertEqual(result['sources'], [])

    def _fake_model_answer(self, obj):
        message = SimpleNamespace(content=json.dumps(obj), usage_metadata={'input_tokens':40,'output_tokens':20,'total_tokens':60})
        model = SimpleNamespace(invoke=lambda *_args, **_kwargs: message)
        self.catalog.records = [record('park1','nature'),record('park2','nature')]
        with patch.object(engine, 'llm_enabled', return_value=True), patch.object(engine, 'llm', return_value=model):
            return engine.answer(request('공원 추천'), self.catalog)

    def test_llm_selected_ids_control_cards_and_sources(self):
        result = self._fake_model_answer({'answer':'park2 추천', 'spoken_answer':'park2 추천', 'record_ids':['park2'], 'reasons':{'park2':'자료에 있는 장소'}})
        self.assertEqual([r['id'] for r in result['recommendations']], ['park2'])
        self.assertEqual([s['id'] for s in result['sources']], ['park2'])
        self.assertEqual(result['metrics']['llm_tokens']['total_tokens'],60)
        self.assertGreaterEqual(result['metrics']['stages_ms']['generation'],0)

    def test_unknown_llm_place_is_rejected(self):
        with self.assertRaises(RuntimeError):
            self._fake_model_answer({'answer':'허위 장소', 'spoken_answer':'허위 장소', 'record_ids':['invented'], 'reasons':{}})

    def test_invalid_spoken_type_is_rejected(self):
        with self.assertRaises(RuntimeError):
            self._fake_model_answer({'answer':'설명','spoken_answer':{},'record_ids':['park1']})

    def test_no_evidence_model_reply_never_shows_candidates(self):
        result=self._fake_model_answer({'insufficient':True})
        self.assertEqual(result['status'],'no_evidence')
        self.assertEqual(result['recommendations'],[])

    def test_malformed_jwt_headers_always_401(self):
        def encode(obj):
            return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip('=')
        for header in [[], None, 'bad', 7]:
            unsigned=encode(header)+'.'+encode({'exp':time.time()+60})
            signature=hmac.new(os.environ['JWT_SECRET'].encode(),unsigned.encode(),hashlib.sha256).digest()
            token=unsigned+'.'+base64.urlsafe_b64encode(signature).decode().rstrip('=')
            with self.assertRaises(HTTPException) as error:
                security.verify_token(token)
            self.assertEqual(error.exception.status_code,401)

    def test_nonfinite_expiry_is_rejected(self):
        def encode(obj):
            return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip('=')
        claims={'iss':os.environ.get('JWT_ISSUER','simple-auth-server'),'sub':'1','username':'fixture','role':'user','exp':float('nan')}
        unsigned=encode({'alg':'HS256'})+'.'+encode(claims)
        token=unsigned+'.'+base64.urlsafe_b64encode(hmac.new(os.environ['JWT_SECRET'].encode(),unsigned.encode(),hashlib.sha256).digest()).decode().rstrip('=')
        with self.assertRaises(HTTPException) as error:
            security.verify_token(token)
        self.assertEqual(error.exception.status_code,401)


if __name__ == '__main__':
    unittest.main()
