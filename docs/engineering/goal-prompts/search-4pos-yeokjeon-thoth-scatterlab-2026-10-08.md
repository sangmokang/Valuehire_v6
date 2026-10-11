# 서치 실행 프롬프트 — 역전에프앤씨 HMR·토트 백엔드·스캐터랩 인턴·MLR (2026-10-08 실행분 재현용)

> Claude Code·Codex 공용. 이 파일만 읽고 끝까지 수행한다. 모든 보고는 한국어 존댓말.
> 실행 기록: `artifacts/search-20261008-{yeokjeon-hmr,thoth-be,scatterlab}` (gitignore. 후보 원문은 커밋 금지)
> 결과 메일(10/08): 본 4통 `1a11907c4e5207ea`·`1a11907ce7dcb1c3`·`1a11907d8a4cb8da`·`1a11907e2802a966`(10:01), 보충 2통 `1a11b2968455e640`·`1a11b2972445fa19`(19:57)

## 0. 목표
4개 포지션을 **사람인 인재풀 + LinkedIn RPS** 에서 찾는다. 포지션마다 결과 메일 1통을 내부 4명(sangmokang·kcs·rogan·julian `@valueconnect.kr`)에게 보낸다. 모든 포지션이 끝나면 한꺼번에 발송한다. 후보에게는 어떤 연락도 하지 않는다.

| 키 | 포지션 | JD 원천 | 핵심 조건 |
|---|---|---|---|
| H | 역전에프앤씨 HMR사업팀장(석관동 떡볶이) | 로건 의뢰 메일 Gmail `1a10f1e6f526ec71` + JD_260928 | 온라인 유통/MD 10년+ (과장급 7년+도 가능), P&L, 쿠팡·컬리·B마트 직매입, 스마트스토어·라이브. 우대: 식품·HMR·FMCG |
| T | 토트(THOTH) 백엔드 | ClickUp `z8nfn6ph1w` | **연봉 5천만 원 이하**, TypeScript·Python·Java 백엔드, **AI 경험 필수**, **하남 출퇴근(잠실까지 OK)** |
| I | 스캐터랩 ML Research Intern | https://www.scatterlab.co.kr/ko/o/220860 | 3개월 전환형 신입. 딥러닝 학습 파이프라인(정제→학습→평가) 직접 경험. 우대: 주요 학회 논문·실서비스 |
| M | 스캐터랩 ML Researcher | https://www.scatterlab.co.kr/ko/o/148529 | 경력 무관. LLM CPT·SFT·선호최적화(DPO/GRPO/RLHF)·서빙·평가 |

## 1. 시작 게이트
1. 기발송 확인: `artifacts/search-*/ledger/mail_log.jsonl` 에서 같은 포지션 메일을 찾는다. 이전 후보 URL(LinkedIn `talent/profile`·`/in/`, 사람인 `resume/<id>`)을 뽑아 "기접촉"으로 분리한다.
   - H: 10/06 `search-20261006-yeokjeon-hmr`
   - T: 10/02·10/05·10/06 메일
   - M: 10/02 `search-20261002-scatterlab-mlr` (sangmokang 단독 수신이었으므로 4명 메일에는 재분류 표로 포함)
2. ClickUp 기존 후보 카드(예: 역전에프앤씨 타 포지션 후보 이름)와 이름이 일치하면 기접촉으로 표시한다.
3. 브라우저는 **Aside 만** 쓴다. 이미 열린 RPS·사람인 탭을 재사용하고, 새 창·새 탭을 만들지 않는다. 사장님 활성 탭은 건드리지 않는다. 동시에 도는 다른 세션(최근 1시간 안의 산출물·실행 중인 수집기)이 있으면 건드리지 않고 보고한다.
4. 도구: `artifacts/search-20261008-*/bin/` 키트(rps_collect·rps_api·rps_prof·sr_collect·sr_lib·score·archive·verify_store·send_mail)와 `search-20261008-common/{mk_review.py,mk_report2.py}` 를 복사해 쓴다.

## 2. 사람인 — 반드시 지킬 것 (10/08 사고 2건)
- **시간당 상한:** 계정 합산(모든 세션·시험 호출·사장님 수동 열람 포함) 시간당 50회 이하, 요청 사이 30~40초. 수집기는 `search-20261008-common/saramin_calls.log` 의 최근 60분 합계를 **매 요청 전에** 세는 게이트(`gate()`)를 쓴다. 간격만 지키면 시간당 100회를 넘는다(10/08 80분 105회 → 사이트 IP 차단).
- **이상 응답 즉시 정지:** 응답이 JSON 이 아니거나(`missing value`·NetworkError) `/recaptcha`·`captcha` 가 보이면 `BAD_STOP` 으로 끝낸다. 재시도하지 않는다. `curl -s -o /dev/null -w '%{http_code}' https://www.saramin.co.kr/` 로 도달 여부만 확인하고 보고한다.
- **화면 저장 조건 금지:** `get-condition-temp`(사장님 화면에 마지막으로 저장된 조건)를 쓰지 않는다. 기본 조건 객체에서 시작한다. 10/08 에는 인서울 태그 `res_101` 와 희망연봉 하한 23(=1억↑)이 섞여 들어와 결과가 좁아졌다.
- **필터 코드(실측):**
  - 거주지역 `live_area`: 하남 102500 · 강동 101020 · 송파 101180 · 광진 101060 · 구리 102090 · 남양주 102120 · 경기광주 102080
  - 희망연봉 상한 `salary_max`: 18 = 5,000만원 이하 (17=4,000, 19=6,000, 23=1억)
  - 신입 포함: `career_cd` 를 ['1','2'] 로 지정
  - 이 값은 숫자가 아니라 코드다. 사장님 화면 select 에서 다시 읽어 확인한다.
- 조합을 넣으면 첫 응답의 `total` 과 결과 표본(`salary`·`location`)으로 필터가 실제로 걸렸는지 확인한다. 예: Python 3~8년은 전국 14,724명, 거주지+연봉 필터 후 289명.

## 3. 검색 조합 (기술용어 영문, 조합마다 용어군 기록)
- **H 1차:** HMR·간편식·밀키트×온라인/쿠팡, 식품×쿠팡/컬리/B마트×MD/영업, 식품×온라인영업 리더, 식품×P&L/사업계획, D2C·스마트스토어·라이브×식품, 식품 대기업×온라인
- **H 2차:** 온라인MD, 카테고리/벤더 매니저×쿠팡·컬리·SSG·11번가·G마켓, 그로서리·신선·냉동·가공식품, D2C 리드, 온라인사업팀×외식·프랜차이즈, 외식×HMR
  - 사람인: 경력 하한·상한 명시 20개 조합. 과장급 레인 7~12년 포함.
- **T:** FastAPI·Django·Python / Spring·Java·Kotlin / NestJS·Node·TypeScript × LLM·RAG·AI·머신러닝, 백엔드×로봇·IoT×AI, MLOps·서빙
  - 사람인은 거주지+연봉 필터 + 경력 3~8년으로 9개 조합.
- **M:** Preference Optimization(DPO·GRPO·RLHF·reward model), MoE·Megatron·DeepSpeed, CPT·SFT×한국어/일본어, vLLM·SGLang·TensorRT-LLM·양자화, LLM 평가·LLM-as-a-judge, 롤플레이·페르소나·대화
- **I:** 석사·대학원×LLM 정렬, Research/AI/ML Intern, 주요 학회×학생
- RPS: 조합마다 전체 상위 75~100 + 1촌 100. 1촌은 Contact info 이메일을 반드시 확인한다.

## 4. 판정
1. 루브릭(합 100)을 `jd/rubrics_v1.json` 에 동결하고 `score.py` 로 1차 채점한다. 키워드 채점은 거칠다. 경력 4년 후보가 90점이 나오기도 한다.
2. 상위 후보는 서브에이전트(sonnet)가 **후보 본인 원문만** 정독해 강추천/추천/조건부/비추천으로 판정한다.
   - 정독 대상: 대략 75점↑ + 1촌 60점↑. 토트 사람인은 필터 통과자라 40점↑. 인턴은 경력 4년 이하.
   - 판정 결과는 `review/<키>_<n>.out.json` 파일로 받는다.
   - `quote` 는 원문 부분문자열로 기계 대조한다(miss 0 목표).
3. H: CEO·Head·임원급은 3인 팀장 자리 대비 "레벨·처우 확인 필요"로 표시한다.
4. T: 사람인은 희망연봉 원값을 표시한다("면접 후 결정·회사내규"는 처우 확인 필요). LinkedIn 은 거주지·연봉을 "확인 필요"로 둔다.
5. 국적·나이·성별은 쓰지 않는다. 학교는 기록만 한다.

## 5. 저장·메일
- 수집 원문은 `archive.py` 로 SQLite·Supabase 에 저장하고 `verify_store.py` 로 양쪽 원문 일치를 확인한다(10/08: 역전 1,076·스캐터랩 1,000 일치, 토트 606 중 605).
- 메일 본문은 `mk_report2.py` 로 만든다. 사람인 `<em class="highlight">` 태그는 지운다. 전화번호는 넣지 않는다.
  - 발송: `AGENT=claudecode python3 bin/send_mail.py <키> "<제목>" <html>` (제목 중복은 스크립트가 검사)
  - 제목 예: `[10/08 서치 1/4] 역전에프앤씨 HMR사업팀장 — 강추천74·추천46·조건부156 (1촌 메일 26)`
- 사람인이 막혀 일부를 못 돌렸으면 그 사실을 본문에 적는다. 해제 뒤 남은 조합만 돌려 "[보충]" 메일로 **새 후보만** 보낸다.

## 6. 완료 보고
포지션당 한 줄로 보고한다: `발견 N(RPS·사람인) → 정독 N → 강추천·추천·조건부 / 1촌 이메일 x/y / message_id / 미실행 범위·사유`. 사람인 조회량(최근 60분 최대치)도 함께 적는다.
