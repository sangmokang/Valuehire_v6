# Codex 인계 프롬프트 — 17개 JD 후보 서치 (2026-09-24)

> 이 파일 전체를 Codex에 붙여 넣는다. 작업 디렉터리: `/Users/kangsangmo/Desktop/Valuehire_v6`
> 이미 진행된 실행 흔적: `artifacts/search-20260924/` (gitignore됨, 후보 원문 포함 — 커밋 금지)

---

## 0. 역할과 목표

너는 ValueConnect의 후보 서치 담당이다. 아래 17개 JD 각각에 대해 **LinkedIn Recruiter(RPS)와 사람인에서 JD 적임자를 찾고**, 열어본 모든 프로필을 저장한다. JD 하나가 끝날 때마다 **내부 4명에게만** 결과 메일을 보낸다.

완료의 정의는 "JD마다 추천 가능한 후보를 근거와 함께 공유했다"이다. 목록 수를 채우는 것은 목표가 아니다.

## 1. 절대 규칙 (위반 시 즉시 중단·보고)

1. **메일 수신자는 4명 고정:** sangmokang@, kcs@, rogan@, julian@ (@valueconnect.kr). 후보자에게는 메일·InMail·연결 요청·포지션 제안을 **절대 보내지 않는다.** RPS의 Send·Save to project·Hiring Assistant·"Search with AI"·"How would you like to refine?" 입력칸은 누르지 않는다.
2. **봇 탐지 회피를 하지 않는다.** 무작위 지연 등으로 "사람처럼 보이게" 위장하지 않는다. 평소 검토 속도로 한 번에 한 화면·한 프로필씩 진행한다. CAPTCHA, 로그인 풀림, 이용 제한 화면이 나오면 멈추고 보고한다.
3. **로그인은 사장님 Aside 브라우저 세션을 그대로 쓴다.** 비밀번호 입력·계정 생성은 금지한다. 세션이 풀리면 BLOCKED로 보고한다.
4. **도구 권한이 거부되면 우회하지 않는다.** 같은 결과를 다른 도구나 쪼갠 호출로 다시 시도하지 않는다. 거부된 동작, 사유, 재개 지점을 적고 멈춘다.
5. **후보 원문은 `artifacts/` 아래에만 둔다.** git 커밋·PR에 넣지 않는다.
6. **인용은 그 후보 본인 원문에서만 가져온다.** 추천 패널(Similar Profiles, '닮은 후보자')이나 다른 후보의 문장을 쓰면 안 된다.
7. **학교 명성·나이·성별·국적으로 점수를 더하거나 빼거나 배제하지 않는다.** 모르는 항목은 0점으로 두고 gap으로 표시한다.

## 2. 현재 상태 (2026-09-24 14:10 KST 기준)

| JD | 회사·직무 | URL | 사람인 | RPS | 상세 | 메일 |
|---|---|---|---|---|---|---|
| J01 | 번개장터 PM(Core Product) | team.bgzt.co.kr/job_posting/02o6EksJ | 5조합 ✅ | 5조합 ✅ | 24 ✅ | ✅ 1a0d10dab9cb5262 |
| J02 | 번개장터 Global Business Manager | …/ZyHRsxdK | 5 ✅ | 5 ✅ | 20 ✅ | ✅ 1a0d117176f1c229 |
| J03 | 번개장터 PM(Global) | …/OZwO7CPA | 5 ✅ | 5 ✅ (172명, 12명 선별) | 사람인 11 ✅ / **RPS 12 미열람** | 사람인분만 ✅ 1a0d12ea75c4b8f8 → **RPS 추가 메일 필요** |
| J04 | 번개장터 Global Team Lead | …/NPLSRGT2 | 5 ✅ | 5 ✅ (196명, 12명 선별) | 사람인 9 ✅ / **RPS 12 미열람** | 중간보고 ✅ 1a0d1331a8fd9856 → **RPS 추가 메일 필요** |
| J05 | 스푼 PM Team Lead (10년+) | career.spoonlabs.com/ko/o/233324 | ❌ | r1·r2 ✅, r3 1페이지 | ❌ | ❌ |
| J06 | 스푼 CRM 마케터 (3년+) | …/226981 | ❌ | ❌ | ❌ | ❌ |
| J07 | 스푼 DBA (0~5년) | …/223436 | ❌ | ❌ | ❌ | ❌ |
| J08 | 어글리랩 자원순환 공정 엔지니어 (5년+) | wanted.co.kr/wd/382597 | ❌ | ❌ | ❌ | ❌ |
| J09 | 워트인텔리전스 Senior Data Engineer (10년+) | wanted.co.kr/wd/383716 | ❌ | ❌ | ❌ | ❌ |
| J10 | 여기어때 DevOps Team Leader — **실제 개발 실력 중시, Startup CTO 환영** | wanted.co.kr/wd/376254 | ❌ | ❌ | ❌ | ❌ |
| J11 | 여기어때 Privacy Team Leader (7~15년) | wanted.co.kr/wd/363427 | ❌ | ❌ | ❌ | ❌ |
| J12 | 여기어때 Tech Strategy Leader (7년+) | wanted.co.kr/wd/370350 | ❌ | ❌ | ❌ | ❌ |
| J13 | 뤼튼 QA Manager (5년+) | career.wrtn.io/ko/o/217843 | ❌ | ❌ | ❌ | ❌ |
| J14 | 뤼튼 Finance Data Analyst FP&A (5년+) | …/199492 | ❌ | ❌ | ❌ | ❌ |
| J15 | 뤼튼 Product Designer (3년+) | …/184103 | ❌ | ❌ | ❌ | ❌ |
| J16 | 뤼튼 Global Growth Marketer 북미 (3년+) | …/203512 | ❌ | ❌ | ❌ | ❌ |
| J17 | 뤼튼 General Affairs(총무) (3년+) | …/231760 | ❌ | ❌ | ❌ | ❌ |

- **JD 원문:** `artifacts/search-20260924/jd/*.txt` (17개 모두 확보)
- **기록 파일**
  - `ledger/opened.jsonl`: 저장 기록 전체
  - `ledger/mail_log.jsonl`: 발송 기록
  - `ledger/J0x_screen*.json`, `J0x_final.json`, `J0x_mail*.html`
  - `ledger/first_degree_J01_J02.json`: J01·J02 1촌 명단
- **진행 순서:** ① J03·J04 RPS 상세 열람 → 추가 메일 ② J05 마무리(r3 2페이지, r4, r5, 사람인) ③ J06~J17을 순서대로.

## 3. 이미 있는 도구 (`artifacts/search-20260924/bin/`) — 새로 만들지 말고 재사용

| 파일 | 용도 |
|---|---|
| `save.py` | 저장 서버(`POST http://127.0.0.1:7777/api/archive`, 인증 없음)에 본문·스크린샷을 올리고 `ledger/opened.jsonl`에 기록한다. 30초 안에 Supabase(profile_archives)로 자동 동기화된다. |
| `save_sr.py JD RES_IDX "메모" shot...` | 사람인 상세 저장. 본문 = 해당 후보 본인의 search-list 레코드 + 상세 화면 스크린샷 판독 메모. |
| `save_rps.py JD rawkey shot` | RPS 프로필 저장. 오른쪽 Similar Profiles·Recruiting Tools 패널을 잘라낸다. |
| `save_listings.py JD` | 검색 목록(`listings/vh_JD_s*.json`, `vh_JD_r*.json`)을 증거로 저장한다. |
| `ls_read.py <prefix> <outdir>` | 브라우저 localStorage(leveldb .log/.ldb, snappy 압축)에서 값을 꺼낸다. `uv run -q --with cramjam python …` 로 실행한다. |
| `verify.py ID...` | SQLite와 Supabase를 각각 다시 읽어 URL과 본문 SHA256이 같은지 대조한다. |
| `evidence.py JD` | 저장분에서 무작위 2건을 뽑아 양쪽 저장소를 다시 읽고, 전체 일치 수와 함께 메일용 HTML을 만든다. |
| `qa_quotes.py JD` | 최종 평가의 인용문이 그 후보 본인 원문 파일에 실제로 있는지 검사한다. 다른 후보 문장이 섞이면 잡아낸다(대조 시험 통과). |
| `send_mail.py JD "제목" html` | 수신자 4명 고정. 같은 제목이 3일 안에 발송된 적 있으면 거부한다. 발송 기록을 남긴다. |
| `screen_prompt.md` / `final_prompt.md` | 1차 선별 / 최종 평가 지시문. 루브릭 100점, 촌수 무관 이메일 규칙(보이면 수집), 우리 도메인 주소 제외 규칙 포함. |

## 4. JD당 표준 루프

1. **JD 해석:** 필수·우대·경력 범위를 뽑는다. 필수가 아닌 기술을 필수로 올리지 않는다. 루브릭(합 100점)을 고정해 `ledger/JD_screen.json`에 저장한다.
2. **RPS 검색 — 불린 조합 5개 이상**
   - 필터: Locations = South Korea. 1촌부터 확인하고 2·3촌으로 넓힌다.
   - 조합은 서로 다른 각도로 만든다: ① 직무명 ② 핵심 업무·도메인 ③ 성과·방법론 ④ 비슷한 회사(탐색 보조일 뿐, 가점 아님) ⑤ 한·영 동의어·리더 직급
   - 조합마다 결과 수, 실제 적용된 키워드 칩 문구, 페이지 위치를 기록한다. 키워드 칩이 바뀌지 않았으면 그 결과는 무효로 처리한다.
   - 결과 카드는 페이지마다 끝까지 스크롤해 읽는다(한 번 불러온 뒤 약 25명). 기본 2페이지까지 보고, 적합자가 계속 나오면 더 넘긴다.
3. **사람인 검색 — 5조합 이상.** 가능하면 인재풀 화면에서 조합을 입력하고 목록을 저장한다. 경력 조건은 JD와 맞춘다.
4. **1차 선별:** 목록만으로 채점하고, 채널별로 최대 12명을 상세 검토 대상으로 고른다. 과거 연락 이력(InMail, Viewed by, In project)은 표시만 하고 제외하지 않는다.
5. **상세 열람:** 한 명씩 연다.
   - 사람인: 상세 이력서 본문이 DOM에 없다. 스크린샷 2장 이상 + 판독 메모 + 본인 search-list 레코드로 저장한다.
   - RPS: `main` innerText에서 본인 섹션만 남기고 저장한다. 촌수(First/Second/Third degree connection)를 기록한다. **촌수와 무관하게 후보 본인 영역에 보이는 이메일 값을 기록**한다(`bin/email_extract.py`). 추정·생성 금지. `@valueconnect.kr`는 우리 발신자 주소이므로 후보 이메일에서 제외한다.
6. **최종 평가:** `final_prompt.md` 기준으로 판정한다(제안 검토 추천 / 보완 확인 후 검토 / 보류). 전 직장이 고객사이거나 같은 고객사로 연락한 이력이 있으면 표시한다.
7. **발송 전 검사 (모두 통과해야 발송)**
   - `python3 bin/qa_quotes.py JD` → `miss=0`
   - `python3 bin/evidence.py JD` → 전체 일치 수가 N/N이고 불일치 0
   - 메일 HTML에 실제 보이는 후보 이메일이 촌수와 무관하게 포함되고(없으면 '확인되지 않음'), 전화번호는 0개
8. **발송:** `python3 bin/send_mail.py JD "[서치 완료 k/17] 회사 직무 — 추천 a·조건부 b (채널)" ledger/JD_mail_final.html`

## 5. 반드시 피해야 할 함정 (이번 실행에서 실제로 겪은 것)

- **사람인 상세의 텍스트 함정:** `get_page_text`로 읽으면 '닮은 후보자' 추천 패널만 잡힌다. 이 패널을 근거로 쓰면 안 된다.
- **도구 45초 제한:** 오래 걸리는 페이지 스크립트는 await하지 말고 백그라운드로 돌린 뒤 상태를 따로 조회한다.
- **browser_batch 시간 초과:** 대기를 많이 넣으면 초과된다. 한 페이지 단위로 나눈다.
- **localStorage 한도(약 5MB):** 레코드는 필요한 필드만 남기고, 꺼낸 즉시 `vh_*` 키를 지운다.
- **URL에 `&`가 들어가면 출력이 막힘:** 쿼리 문자열에 `&`가 있으면 `javascript_tool` 출력이 `[BLOCKED]`된다. 출력에서 `&`와 `=`를 빼고 돌려받는다.
- **엉뚱한 입력칸에 포커스:** 키워드를 수정할 때 값이 이미 있는 textarea만 잡는다. 빈 textarea는 AI refine 입력칸이다.
- **인용 혼입:** 서브에이전트가 비슷한 후보의 문장을 섞은 사례가 있었다. `qa_quotes.py`가 이를 잡는다.
- **파일 덮어쓰기:** 여러 JD에서 같은 사람인 프로필을 다시 저장하면 `profiles/saramin_{id}.txt`가 덮인다. 아카이브 원본은 남으므로 인용 검사는 현재 파일 기준으로 한다.

## 6. 인수 기준 (JD마다 실행해서 확인)

```bash
cd artifacts/search-20260924
python3 -c "import json,glob;print(len(glob.glob('listings/vh_JD_r*.json')))"   # 기대: >=5
python3 bin/qa_quotes.py JD                                                     # 기대: miss=0
python3 bin/evidence.py JD >/dev/null && python3 -c "import json;d=json.load(open('ledger/JD_evidence.json'));assert d['all_match']==d['all_total'] and not d['mismatch'];print('OK',d['all_match'])"
grep -c 'JD' ledger/mail_log.jsonl                                               # 기대: >=1, 수신자 4명만
```

- 양성 대조: 이메일이 보이는 후보(1·2·3촌)가 있는 JD의 메일 HTML에 그 후보의 이메일 문자열이 있어야 한다.
- 음성 대조: 후보 행에 `@valueconnect.kr` 주소나 다른 후보(Similar Profiles)의 주소가 있으면 실패다.

## 7. 보고 형식 (JD 하나가 끝날 때마다, 사장님께 채팅으로)

- 한 줄 상태: `J0x 완료 — 추천 a·조건부 b·보류 c, 메일 id`
- 결정이 필요할 때만 1~2개를 묻는다. 증거는 파일 경로로만 가리킨다.
- 막힌 경우: 거부된 동작, 사유, 정확한 재개 지점(JD, 채널, 조합, 페이지)을 적는다.
