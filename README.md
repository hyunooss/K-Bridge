# K-Bridge | 서울 여행자를 위한 한·영 AI 가이드

서울을 방문한 여행자가 한국어나 영어로 질문하면, 관광기관이 검토한 자료에서 다음에 갈 장소를 찾고 화면에 추천 근거와 출처를 보여 줍니다. 음성으로는 장소 이름과 주의사항을 안내합니다.

**이현우 · RAG 검색, LLM 응답 검증, 음성 연동 담당** · 5인 팀 프로젝트

한국어 관광 자료를 검색하는 RAG 파이프라인을 구현하고, LLM이 검색된 장소 안에서만 후보를 고르도록 제한했습니다. 기존 음성 인식(STT)과 음성 합성(TTS) 서비스를 이 파이프라인에 연결했습니다.

**사용 기술**　Python · FastAPI · LangChain · FAISS · OpenAI API · faster-whisper

[추천 엔진](rag-code-template_ext/kbridge/engine.py) · [하이브리드 검색](rag-code-template_ext/kbridge/catalog.py#L282-L313) · [화면·음성 답변](rag-code-template_ext/kbridge/grounding.py#L34-L93) · [추천 테스트](tests/test_rag_review.py)

## 한 질문이 추천으로 이어지는 과정

> “Please recommend a park to visit after the National Museum of Korea.”  
> 국립중앙박물관 관람 후에 갈 공원을 추천해 주세요.

이 질문에서 박물관은 출발지이고, 찾는 장소는 공원입니다. [출발지를 가리키는 표현을 분리](rag-code-template_ext/kbridge/engine.py#L144-L150)해 추천 목록에 박물관이 섞이지 않도록 했습니다. [한국어와 영어 표현 9개를 사용한 테스트](tests/test_rag_review.py#L54-L63)로 공원 카테고리(`nature`)만 선택하는지 확인합니다.

```mermaid
flowchart TD
    A["음성 질문"] --> B["Whisper · 원어 인식"]
    B --> C["개인정보 패턴 마스킹"]
    D["텍스트 질문"] --> C
    C --> E["원문에서 답변 언어 판별 · 한국어 검색문 생성"]
    E --> F["여행 조건 필터링 · FAISS와 키워드로 검색"]
    F --> G["LLM 후보 선택 · 장소 ID 검증"]
    G --> H["화면 · 장소별 설명과 출처"]
    G -->|음성 요청| I["음성 · 후보 이름과 주의사항"]
    I --> J["OpenAI TTS"]
```

## 담당한 기술 과제

### 1. RAG · 질문의 언어와 검색 언어 분리

영어 질문은 한국어 관광 자료를 검색할 수 있도록 번역합니다. [번역 시 지명·가격·날짜·식이 조건을 유지](rag-code-template_ext/kbridge/engine.py#L110-L126)하도록 모델에 지시했습니다. 고유명사의 표기가 달라질 수 있어 [원문과 번역문을 함께 사용해 의도를 분류](rag-code-template_ext/kbridge/engine.py#L572-L608)합니다.

검색 단계에서는 **FAISS 벡터 유사도에 키워드, 제목, 장소명 일치 점수**를 더합니다. 음식점과 공원을 함께 찾는 경우에는 카테고리마다 후보를 먼저 한 곳씩 확보합니다. [음식점 10곳과 공원 1곳에서 두 곳을 뽑는 테스트](tests/test_rag_review.py#L239-L243)로 한 카테고리가 결과를 독점하는 상황을 점검했습니다.

### 2. LLM · 후보 선택과 최종 답변 구성 분리

- **생성 전**에 [요청별 JSON Schema](rag-code-template_ext/kbridge/engine.py#L80-L94)를 만들어 이번 검색에서 얻은 장소 ID만 모델이 선택하도록 제한했습니다.
- **생성 후**에 [Pydantic으로 응답을 검증](rag-code-template_ext/kbridge/engine.py#L669-L697)하고, 후보에 없는 ID는 거부합니다. 근거가 부족하면 `no_evidence`와 빈 추천 목록을 반환합니다.
- **화면에 표시할 때**는 선택된 장소의 [등록 설명과 검토된 기사 요약](rag-code-template_ext/kbridge/grounding.py#L34-L87)을 출처별로 인용합니다. 모델이 문장을 자연스럽게 작성해도 다른 장소의 시설이나 가격을 섞을 수 있기 때문입니다.

### 3. 음성 · STT에서 추천을 거쳐 TTS까지 연결

Whisper가 인식한 원문에서 [이메일·연락처 등을 가린 뒤](shared/kbridge_privacy.py#L42) 감지 언어와 함께 추천 API에 전달했습니다. [질문 언어를 우선 판별](rag-code-template_ext/kbridge/engine.py#L129-L141)해 영어로 말한 여행자는 한국어 자료를 검색한 뒤에도 영어로 안내받습니다.

화면용 본문을 중간에서 자르면 “현재 운영 여부는 확인되지 않았습니다” 같은 단서가 사라질 수 있습니다. 그래서 [음성 전용 답변](rag-code-template_ext/kbridge/grounding.py#L88-L93)에 후보 이름을 최대 3개까지 담고, [과거 행사나 시설 범위에 관한 주의사항](rag-code-template_ext/kbridge/engine.py#L714-L723)을 덧붙였습니다. 음성 합성이 실패해도 화면에는 답변과 출처가 남습니다.

## 검증

**공개본의 추천·검색 관련 테스트 72개를 Python 3.12 환경에서 실행해 모두 통과했습니다.** 가상 장소 데이터와 모의 모델 응답으로 분류·검색·출력 규칙을 검증했습니다. 실제 여행 추천의 정확도나 음성 인식률은 이 테스트로 측정하지 않았습니다.

| 테스트 | 건수 | 대표 검증 사례 |
| --- | ---: | --- |
| [추천 조건과 응답 검증](tests/test_rag_review.py#L239-L283) | 38 | 비건 식당을 요청했는데 근거가 없으면 추천을 보류하고, 모델이 만든 미등록 ID는 거부 |
| [검색과 후보 순위](tests/test_retrieval_boundaries.py#L38-L56) | 18 | 장소명 뒤에 조사가 붙어도 해당 장소를 우선 검색 |
| [출처와 음성 안내](tests/test_theme_sources.py#L168-L204) | 16 | 모델이 주의사항을 빠뜨려도 과거 전시의 현재 운영 여부를 확인하라는 안내를 화면과 음성에 유지 |

<details>
<summary>추천 테스트 72개 실행하기</summary>

저장소 루트에서 Python 3.12 가상환경을 활성화한 후 실행합니다. 외부 API 키나 별도 서버는 필요하지 않습니다.

```sh
python -m pip install langchain-openai==1.1.7 langchain-community==0.4.1 langchain-text-splitters==1.1.3 fastapi==0.169.1 httpx==0.28.1 python-dotenv==1.2.5 beautifulsoup4==4.15.0 tzdata
cd tests
python -X utf8 -m unittest test_rag_review test_retrieval_boundaries test_theme_sources
```

</details>

<details>
<summary>지도·도장첩과 비용 계산 테스트 실행하기</summary>

저장소 루트에서 Node.js 20 이상과 Python 3.12로 실행합니다. 비용 계산은 2026년 10월 24일 기준 단가 예시를 사용합니다.

```sh
node --test tests/route-map.test.cjs tests/stamp-book.test.cjs
python -X utf8 -m unittest discover -s tools -p "test_estimate_operating_cost.py"
```

</details>

## 공개 범위와 팀 구성

이 저장소는 팀이 직접 개발한 모듈을 선별한 공개본입니다. 음성 안내 문구를 만드는 코드와 테스트는 공개했고, 수업 코드 기반의 STT·TTS 서버와 인증 서버 진입점, 내부 문서, 제출물, 운영 데이터는 제외했습니다. 전체 서비스 실행에는 비공개 구성 요소가 필요합니다.

<details>
<summary>팀원별 역할</summary>

| 담당 | 역할 |
| --- | --- |
| 김희윤 | 데이터 선정·이용조건·출처, 전처리·청킹·자료 적재 검증 |
| **이현우** | **RAG 분류·검색·추천, LLM 응답 검증, STT·TTS 연결** |
| 박종찬 | Java 회원·인증·JWT·권한, 개인 설정·코스·이름·스탬프 저장 |
| 김민정 | Vue 여행자/관리자 화면, 질문·답변·출처·지도·도장첩 UI |
| 박진원 | API 규격, 후기 저장·조회·집계 API, 서비스 통합·Docker·검증 |

</details>
