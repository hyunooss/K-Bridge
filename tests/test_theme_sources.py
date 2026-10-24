"""Reviewed article evidence must retain place identity and not invent movie scenes."""
import json
import os
from pathlib import Path
import sys
import tempfile
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rag-code-template_ext'))
from pydantic import ValidationError
from kbridge import engine
from kbridge.catalog import Catalog, Record


def supporting(**changes):
    return {**dict(title='Synthetic reviewed tourism article', url='https://www.seoul.go.kr/test-article',
                   license='KOGL type 1 synthetic fixture', license_url='https://www.kogl.or.kr/info/license.do',
                   published_at='2025-09', author='Synthetic author',
                   summary='케데헌 관심에서 확장하는 합성 공원 예시이며 작품에 등장했다는 근거는 아닙니다.'), **changes}


def place(ident='park', category='nature', **changes):
    return Record.model_validate({**dict(id=ident, name=ident, category=category,
        description='A synthetic registered place for source contract tests.', address='서울 용산구',
        source_url=f'https://www.seoul.go.kr/places/{ident}', license='CC0 synthetic fixture',
        license_url='https://www.seoul.go.kr/test-license'), **changes}).model_dump(mode='json')


def request(prompt, **changes):
    return SimpleNamespace(**{**dict(prompt=prompt, language='ko', category=None, profile={},
        budget=None, travel_date=None, top_k=4, source='all'), **changes})


class ThemeSourcesTests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ, {'RAG_OFFLINE':'true'});env.start();self.addCleanup(env.stop)
        gaps=patch.object(engine.store,'record_gap');gaps.start();self.addCleanup(gaps.stop)
        stats=patch.object(engine,'review_stats',return_value=[]);stats.start();self.addCleanup(stats.stop)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.catalog=Catalog(self.temp.name)

    def test_theme_does_not_force_culture_for_explicit_destinations(self):
        examples={
            '케데헌 좋아하는데 공원 추천해 주세요.':['nature'],
            '케이팝 데몬 헌터스 관련 맛집 추천':['food'],
            'K-pop Demon Hunters fan: recommend a park':['nature'],
            'KPop fan: recommend food':['food'],
            'K-culture restaurant recommendation':['food'],
            '케데헌 보고 국중박 관람 후 공원 추천':['nature'],
            '케데헌 공원과 음식점 추천':['food','nature'],
            '케데헌의 한의원과 닮은 문화 장소':['culture'],
            '케데헌 무대의 일월오봉도와 관련된 박물관':['culture'],
            '북촌에서 전통차를 마실 곳':['food'],
            'K-pop 뮤직비디오를 직접 만들어 볼 체험 장소':['experience'],
            '2026-10-24 서울숲에서 국악을 들을 수 있는 행사를 추천해 주세요.':['experience'],
            '케데헌을 보고 한국 문화에 관심이 생겼어요. 공원과 한식집을 넣은 코스':['food','nature'],
            'I am interested in Korean culture. Recommend a park and restaurant':['food','nature'],
            '국립중앙박물관에서 전통 공예 체험 추천':['experience'],
            '2026-10-24 서울숲에서 하는 행사와 주변 공원 추천':['nature','experience'],
        }
        for prompt,categories in examples.items():
            with self.subTest(prompt=prompt):
                self.assertEqual(engine.classify(prompt,'culture'),('search',categories))

    def test_event_at_a_park_does_not_require_a_separate_park_recommendation(self):
        event=dict(event_start='2026-09-11',event_end='2026-10-24',is_event=True,
                   closed_weekdays=[0,1,2,3,6])
        self.catalog.records=[place('concert','experience',address='서울 성동구 서울숲',tags=['서울숲','국악'],**event),
                              place('other-concert','experience',address='서울 종로구',**event)]
        with patch.object(engine,'seoul_today',return_value=date(2026,10,23)):
            result=engine.answer(request('2026-10-24 서울숲에서 국악을 들을 수 있는 행사를 추천해 주세요.'),self.catalog)
        self.assertEqual(result['status'],'ok')
        self.assertEqual([r['id'] for r in result['recommendations']],['concert'])

    def test_resemblance_and_museum_motif_requests_do_not_require_depicted_venue(self):
        self.catalog.records=[place('museum','culture',supporting_sources=[supporting()],
                                    tags=['theme:demon_hunters:inspired'])]
        for query in ['케데헌의 한의원과 닮은 문화 장소',
                      '케데헌 무대의 일월오봉도와 관련된 박물관',
                      '케데헌에 등장하는 일월오봉도를 볼 수 있는 박물관',
                      '케데헌 실제 배경과 닮은 문화 장소']:
            with self.subTest(query=query):
                self.assertFalse(engine.requires_depicted_place(query))
                self.assertEqual(engine.answer(request(query),self.catalog)['status'],'ok')
        self.assertTrue(engine.requires_depicted_place('케데헌에 등장한 박물관에서 일월오봉도를 보고 싶어요'))

    def test_broad_theme_course_uses_available_categories_without_forcing_all_four(self):
        self.catalog.records=[place('park'),place('food','food')]
        self.assertEqual(engine.classify('케데헌 관련 코스 추천','culture')[1],
                         [category['id'] for category in engine.CATEGORIES])
        result=engine.answer(request('케데헌 관련 코스 추천'),self.catalog)
        self.assertEqual(result['status'],'ok')
        self.assertEqual({r['id'] for r in result['recommendations']},{'park','food'})
        # Explicit combinations still need evidence for every requested category.
        self.assertEqual(engine.answer(request('케데헌 공원과 박물관 추천'),self.catalog)['status'],'no_evidence')

    def test_actual_scene_request_needs_reviewed_depiction_not_interest_or_resemblance(self):
        self.assertTrue(engine.requires_depicted_place('Recommend actual locations from K-pop Demon Hunters'))
        self.assertFalse(engine.requires_depicted_place('K-pop Demon Hunters fan: recommend a park'))
        for tags,sources in [([],[]),(['theme:demon_hunters:interest'],[supporting()]),
                             (['theme:demon_hunters:inspired'],[supporting()]),
                             (['theme:demon_hunters:depicted'],[])]:
            self.catalog.records=[place(tags=tags,supporting_sources=sources)]
            with patch.object(engine,'llm') as model:
                result=engine.answer(request('케데헌에 실제 등장한 공원 추천'),self.catalog)
            self.assertEqual(result['status'],'no_evidence');model.assert_not_called()
        self.catalog.records=[place(tags=['theme:demon_hunters:depicted'],supporting_sources=[supporting(
            summary='테스트 전용 검토 자료: 이 가상 공원은 케데헌에 등장한 장소로 확인했다는 합성 fixture입니다.')])]
        self.assertEqual(engine.answer(request('케데헌에 실제 등장한 공원 추천'),self.catalog)['status'],'ok')

    def test_supporting_evidence_is_indexed_and_ranks_its_place(self):
        self.catalog.records=[place('ordinary'),place('supported',supporting_sources=[supporting(summary='고유검색어 달빛산책길에 관한 검토된 합성 자료입니다.')])]
        docs=self.catalog.documents(self.catalog.records)
        matching=[d for d in docs if '달빛산책길' in d.page_content]
        self.assertTrue(matching);self.assertTrue(all(d.metadata['id']=='supported' for d in matching))
        ranked=self.catalog.search('달빛산책길', ['nature'])
        self.assertEqual(ranked[0][0]['id'],'supported')

    def test_selected_place_keeps_primary_and_supporting_sources_without_duplicates(self):
        self.catalog.records=[place('one',supporting_sources=[supporting()]),place('two',supporting_sources=[supporting()])]
        result=engine.answer(request('공원 추천'),self.catalog)
        self.assertEqual({r['id'] for r in result['recommendations']},{'one','two'})
        self.assertEqual(len(result['sources']),3)
        additional=next(s for s in result['sources'] if s['url']==supporting()['url'])
        self.assertEqual(set(additional['place_ids']),{'one','two'})
        self.assertEqual(additional['published_at'],'2025-09')
        self.assertEqual(additional['author'],'Synthetic author')
        self.assertEqual(additional['license_url'],supporting()['license_url'])

    def test_primary_article_is_enriched_in_place_and_shared_places_are_linked(self):
        article=supporting()
        records=[place('one',source_url=article['url'],supporting_sources=[article]),
                 place('two',source_url=article['url'],supporting_sources=[article])]
        sources=engine.sources_for_records(records)
        self.assertEqual(len(sources),1)
        source=sources[0]
        self.assertEqual(source['title'],article['title'])
        self.assertEqual(source['article_title'],article['title'])
        self.assertEqual(source['author'],article['author'])
        self.assertEqual(source['published_at'],article['published_at'])
        self.assertEqual(source['url'],records[0]['source_url'])
        self.assertEqual(set(source['place_ids']),{'one','two'})

    def test_distinct_pdf_pages_keep_their_evidence_locations(self):
        records=[place('page-one',kind='reference',source='pdf',page=1,source_url='https://example.org/guide.pdf'),
                 place('page-two',kind='reference',source='pdf',page=2,source_url='https://example.org/guide.pdf')]
        self.assertEqual([s['page'] for s in engine.sources_for_records(records)],[1,2])

    def test_model_receives_reviewed_evidence_and_only_selected_place_sources_return(self):
        self.catalog.records=[place('one',supporting_sources=[supporting()]),place('two',supporting_sources=[supporting(url='https://www.seoul.go.kr/other')])]
        reply=SimpleNamespace(content=json.dumps({'answer':'one 추천','spoken_answer':'one 추천',
            'record_ids':['one'],'reasons':{'one':'검토 자료 근거'},'insufficient':False}))
        with patch.object(engine,'llm_enabled',return_value=True),patch.object(engine,'llm') as model:
            model.return_value.invoke.return_value=reply
            result=engine.answer(request('공원 추천'),self.catalog)
        prompt=model.return_value.invoke.call_args.args[0][0].content
        self.assertEqual(set(model.call_args.kwargs['allowed_ids']),{'one','two'})
        self.assertIn(supporting()['summary'],prompt)
        self.assertIn('an interest-based extension',prompt)
        self.assertIn('a short separate sentence naming each place',prompt)
        self.assertIn('unless every named record explicitly supports that same feature',prompt)
        self.assertEqual({s['url'] for s in result['sources']},
                         {'https://www.seoul.go.kr/places/one',supporting()['url']})

    def test_reply_schema_only_allows_this_requests_place_ids_for_choices_and_reasons(self):
        with patch.object(engine,'ChatOpenAI') as provider:
            engine.llm(structured=True,allowed_ids=['seoul-park-19','seoul-oa-21054-55124'])
            first=provider.call_args.kwargs['model_kwargs']['response_format']['json_schema']['schema']
            self.assertEqual(provider.call_args.kwargs['max_tokens'],1300)
            engine.llm(structured=True,allowed_ids=['different-place'])
            second=provider.call_args.kwargs['model_kwargs']['response_format']['json_schema']['schema']
        for schema,ids in [(first,['seoul-park-19','seoul-oa-21054-55124']),(second,['different-place'])]:
            self.assertEqual(schema['properties']['record_ids']['items']['enum'],ids)
            self.assertEqual(schema['properties']['reasons']['items']['properties']['id']['enum'],ids)
            self.assertNotIn('ondang-korean-tofu-culture',schema['properties']['record_ids']['items']['enum'])
        self.assertNotIn('enum',engine.REPLY_SCHEMA['properties']['record_ids']['items'])
        self.assertNotIn('enum',engine.REPLY_SCHEMA['properties']['reasons']['items']['properties']['id'])

    def test_empty_candidate_enum_fails_before_calling_provider(self):
        with patch.object(engine,'ChatOpenAI') as provider:
            with self.assertRaises(ValueError):engine.llm(structured=True,allowed_ids=[])
        provider.assert_not_called()

    def test_historical_caveat_survives_model_omission_in_text_and_long_speech(self):
        self.catalog.records=[place('historic','culture',name='검증 박물관',name_en='Fixture Museum',supporting_sources=[supporting(
            published_at='2025-11-19',summary='2025년 기사는 복원한 병풍 전시와 체험을 소개했다. 현재 전시와 체험 운영은 방문 전 확인해야 한다.')])]
        reply=SimpleNamespace(content=json.dumps({'answer':'검증 박물관은 관련 문화 탐방 후보입니다.',
            'spoken_answer':'관련 문화 탐방 후보를 소개합니다. '*40,
            'record_ids':['historic'],'reasons':{'historic':'검토 자료 근거'},'insufficient':False}))
        with patch.object(engine,'llm_enabled',return_value=True),patch.object(engine,'llm') as model:
            model.return_value.invoke.return_value=reply
            result=engine.answer(request('박물관 추천'),self.catalog)
        self.assertIn('2025-11-19',result['historical_notice'])
        self.assertIn('현재 운영·참여 가능 여부는 확인되지',result['answer'])
        self.assertTrue(result['needs_review'])
        self.assertIn('방문 전에 공식 안내를 확인해 주세요.',result['spoken_answer'])
        self.assertLessEqual(len(result['spoken_answer']),900)
        prompt=model.return_value.invoke.call_args.args[0][0].content
        self.assertIn('"current_availability_verified": false',prompt)
        self.assertIn('A place name alone cannot establish menus',prompt)

    def test_historical_caveat_english_and_unselected_sources(self):
        historic=place('old','experience',name_en='Fixture Experience',supporting_sources=[supporting(
            published_at='2022-07-20',summary='2022년 개관 안내에는 체험 공간이 소개됐다. 현재 체험 운영 여부와 이용 방법은 공식 안내를 확인해야 한다.')])
        self.assertIn('2022-07-20',engine.historical_notice([historic],'en'))
        self.assertIn('Current operation and participation are not verified',engine.historical_notice([historic],'en'))
        self.assertEqual(engine.historical_notice([place()],'ko'),'')
        self.assertEqual(engine.historical_sources({'supporting_sources':None}),[])

    def test_supporting_sources_reject_unknown_rights_invalid_urls_duplicates_and_overflow(self):
        for source in [supporting(license='unverified'),supporting(url='http://www.seoul.go.kr/a'),
                       supporting(url='https://127.0.0.1/a'),supporting(license_url='http://example.org/license')]:
            with self.subTest(source=source):
                with self.assertRaises(ValidationError):place(supporting_sources=[source])
        with self.assertRaises(ValidationError):place(supporting_sources=[supporting(),supporting()])
        with self.assertRaises(ValidationError):place(supporting_sources=[supporting(url=f'https://www.seoul.go.kr/{i}') for i in range(9)])

    def test_legacy_records_and_place_identity_survive_supporting_evidence(self):
        original=place();self.catalog.add(original)
        self.catalog.add({**original,'supporting_sources':[supporting()]})
        self.assertEqual([r['id'] for r in self.catalog.records],['park'])
        self.assertEqual(self.catalog.records[0]['source_url'],original['source_url'])
        self.assertEqual(self.catalog.place_metadata(['park'])['items'][0]['id'],'park')


if __name__=='__main__':unittest.main()
