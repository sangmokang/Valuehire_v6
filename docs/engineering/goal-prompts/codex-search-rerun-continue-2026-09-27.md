# Codex 이어받기 프롬프트 — 1촌·필터 재서치 (2026-09-27 오후 인계)

> Claude Code 세션 토큰 소진 대비. Codex가 이 파일만 읽고 같은 작업을 이어서 끝낼 수 있게 쓴다.
> 작업 폴더: `/Users/kangsangmo/Desktop/Valuehire_v6/artifacts/search-20260924` (gitignore, 후보 원문은 이 밖으로 커밋 금지)

## 0. 한 줄 목표
9/24 서치한 17개 포지션(+J20 뤼튼 JP Service Operations Manager)을 놓친 필터를 채워 재서치하고, 포지션마다 끝나는 즉시 내부 4명(sangmokang·kcs·rogan·julian @valueconnect.kr)에게 결과 메일을 보낸다.
제목: `[1촌·필터 재서치 N/17] <회사> <직무> — 추천 a·조건부 b` / 표 열: 후보 | 연결 | 현직 | 적합 근거 | 이메일 | RPS URL | LinkedIn 공개 URL(없으면 "미확보").

## 1. 현재 상태 (2026-09-27 14시경)
| JD | 상태 |
|---|---|
| J01~J05 | 발송 완료 (message_id: J01 1a0e0b73edffbf18, J02 1a0e0d93645877d7, J03 1a0e0d9ad830e931, J04 1a0e0f750f98a5c5, J05 1a0e10aab8cdc3e3) |
| J06 | RPS g1~g3·사람인 s11~s15 수집, 풀·선별(`ledger/J06_screen_20260927.json`, RPS 9·사람인 6) 완료, 사람인 상세 6건 캡처 완료. **남음: RPS 상세 9건 → 최종평가 → 발송** |
| J07 | 위와 동일 단계. 선별 RPS 4·사람인 6, 사람인 상세 6건 캡처 완료(18738155 후보는 "스푼랩스 DBA 포지션 제안 이력" 있음 → `ledger/rerun_sr_notes_20260927.jsonl`). **남음: RPS 상세 4건 → 최종평가 → 발송** |
| J08~J17, J20 | 사람인 s11~s15 수집 완료(`listings/vh_Jxx_s1[1-5].json`). **남음: RPS 3조합(J16은 g4 지역무제한 추가) → rerun_pool → 선별 → 상세 → 최종평가 → 발송** |

진행 장부: `ledger/rerun_20260927_report.md` (한 줄씩 추가). 조합 설계: `ledger/rerun_20260927_plan.json`.
RPS 로그인: 사용자가 이 맥북에 다시 로그인해 둠(09-27 오후). 다른 PC 동시 로그인 시 "multiple sign-ins" 화면 → **상대 세션 로그아웃 버튼 누르지 말고 즉시 보고(BLOCKED_SESSION_CONFLICT)**.

## 2. 사용자 신규 지시 (반드시 반영)
1. **기술용어는 전부 영문으로** 검색한다(예: 카프카 ✗ → Kafka ✓, 쿠버네티스 ✗ → Kubernetes). 한글 직무명(예: 총무, 데이터 엔지니어)은 병기 가능.
2. 키워드 설계 = 핵심 키워드 + **유관 검색어** + **그 직무를 최고 수준으로 잘하는 사람들이 서로 쓰는 실무 용어(mutual jargon)** 를 탐색해 넣는다. 예) Data Engineer → Spark, Flink, Kafka, Iceberg, CDC, Debezium, dbt, lakehouse, backfill, idempotent. 직무별로 JD+현업 용어를 먼저 뽑아 조합에 반영.
3. **사람인 필터는 새 후보군을 찾을 때마다 바꿔가며** 쓴다. 쓸 수 있는 필터(화면 실측):
   - 경력 `N년 이상`(select[0]) **+ `N년 이하`(select[1])** → JD 경력 하한·상한 모두 사용(이전 세션은 하한만 씀 — 오류)
   - 근속연수 `N년 이상 필수`(select[2]), 휴식기간 `N년 이상 제외`(select[3])
   - 연봉 최저(select[4])/최고(select[5]), 학력·지역·직무·기업규모·재직/구직 체크, 스페셜 태그
   - 업데이트 기간 select[8]: 3일~**24개월(최대)**. "기간 넓히기"는 이 드롭다운 한계 → 대신 경력 상한 해제/직무 카테고리 변경/정렬(업데이트일순) 등으로 다른 후보군을 연다.
   - 조합마다 어떤 필터를 바꿨는지 listing 메타에 기록.
4. 시행착오는 SOT(`docs/sot/`)와 search 스킬(Claude `~/.claude/skills/search`, Codex `~/.codex/skills/search`) 양쪽에 업데이트.

## 3. 절대 규칙 (원 지시 유지)
- Aside 브라우저, 화면에 보이는 것을 한 명씩 열어 저장. RPS 내부 API `/talent/api/talentLinkedInMemberProfiles` 일괄 호출·우회 금지. 공개 URL은 상세 화면의 보이는 링크로만.
- 사람인 API 사용 금지(분류기 거부됨) — UI만. 조합은 하나씩.
- 금지: 후보에게 메일/InMail/연결/프로젝트 저장/Hiring Assistant, 랜덤 지연, Unlock, 학교·나이·성별·국적 가감점, 촌수 점수 반영, 비밀번호 입력·CAPTCHA 우회(→ BLOCKED_LOGIN).
- 이메일: 후보 본인 영역에 보이는 것만. 추정 금지. @valueconnect.kr·활동기록·Similar Profiles 주소 제외.
- 9/26 `[서치 통합 재발송 v2]`와 같은 후보·같은 내용 재발송 금지, mail_log 제목 중복 금지(`send_mail.py`가 검사).
- 메일은 확인 질문 없이 바로 발송(사용자 승인됨).

## 4. 포지션별 파이프라인 (도구는 `bin/`)
1. RPS 조합(plan의 rps[]): g1=1촌+Job titles+Years, 지역없음, 4p / g2=titles+keywords+South Korea+years|seniority, 2p / g3=1촌+keywords, 4p.
   - 페이지 헬퍼: `eval(localStorage.getItem('vhH'))` → `__vhAdd('Job titles or boolean'|'Profile keywords or boolean'|'How closely'|'Total years of work experience'|'Levels of responsibility'|'Candidate geographic location')`, 텍스트는 실제 키 입력 후 Return·Escape, `__vh1st()`, `__vhYears(a,b)`(첫 호출 `inputs:0`이면 한 번 더), `await __vhSen([...])`, 위치는 "South Korea" 입력 후 제안 (244,225) 클릭, `__vhCount()`로 필터 확인, `__vhSearch()`.
   - 카드 가상화: `__vhStart()` → (scrollBy 500 + 0.1배 스크린샷) ×13 → `__vhSave(key, query)` → `__vhNext()` 반복.
2. 사람인 조합: 스크롤 300 → 실제 휠 위로 → 초기화(1080,89) 클릭 → `__srFocus(0)` OR 키워드 / `__srFocus(1)` AND 키워드 입력+Return → **경력 하한·상한 명시 설정**(초기화가 경력 select를 지우지 않음! 조건 없으면 `__srCareer('')`) → `await __srCollect2(key, meta, 3)`. `items<60 & total:undefined`면 로딩 미완 → 재수집.
3. 디스크 추출: `uv run -q --with cramjam python bin/ls_read.py vh_Jxx_ listings/`
4. 풀: `python3 bin/rerun_pool.py Jxx` → `python3 bin/mk_prompt_20260927.py Jxx` → 서브에이전트가 `ledger/Jxx_screen_prompt_20260927.txt` 수행 → `ledger/Jxx_screen_20260927.json`. (이전 추가서치 후보는 prev_final로 표시해 제외)
5. RPS 상세: 프로필 URL navigate → `eval(localStorage.getItem('vhP'));await __vhOpen('P_Jxx_rps_<pid>')` → 0.5배 스크린샷 save_to_disk → `python3 bin/save_rps_batch.py Jxx pid:스크린샷번호 ...`
6. 사람인 상세: 같은 조합 재실행 → `__srGo(page)` → `await __srRect(['이름마스크','NN세','회사일부'])` 좌표 → 실제 좌클릭(새 탭) → 새 탭에서 `eval(localStorage.getItem('vhS2'));__srScroll(0..3)` + 0.7배 스크린샷 저장 → `python3 bin/rec_sr.py Jxx RID 조합 "힌트" 첫번호 끝번호` → 탭 닫기.
7. 최종: `python3 bin/mk_final_20260927.py Jxx` → 서브에이전트가 `ledger/Jxx_final_prompt_20260927.txt` 수행 → `python3 bin/prep_send_r27.py Jxx`(quotes miss 0, evidence 전수 일치, 헤더·전화번호 검사) → `python3 bin/send_mail.py Jxx "제목" ledger/Jxx_r27_mail_send.html` → report 한 줄.

## 5. 이번 세션 시행착오 (SOT·스킬 반영 대상)
- 사람인 초기화 버튼은 경력 select를 안 지운다 → 조합마다 경력 명시.
- 사람인 경력은 하한·상한 두 칸 — 상한 미사용은 누락.
- "기간 넓히기" = 업데이트 드롭다운(최대 24개월) — 경력 필터와 혼동해 보고한 오류가 있었다.
- 한글 유니코드 이스케이프 입력 중 오타('서브컴처') 발생 → 입력 후 `__srBar()`로 검색바 문자열 확인 필수.
- J11_s14처럼 3페이지 미로딩 반복 시 41건으로 기록하고 사유 남김.
- RPS 동시 로그인 → 상대 로그아웃 금지, 보고.
- 사람인 카드에 "OO 포지션에서 제안한 이력" 표시 → 선별·메일에 prior_contact로 명시.

## 6. 완료 보고 형식
포지션별 한 줄: RPS 신규 조합 수 · 사람인 조합 수 · 신규 상세 열람 수 · 추천/조건부 · 이메일(1촌 / 2·3촌) · 공개 URL 수 · message_id. 막힌 단계는 `BLOCKED_*` 사실만.

## 7. 추가 (09-27 오후 RPS 재로그인 후)
- 재로그인 후 RPS Advanced Search 화면 배치가 바뀜: Job titles·Locations·Keywords·Network relationships·Seniority가 **왼쪽 열**로 이동. 기존 `__vhAdd`(오른쪽 카드 클릭)는 `ok`를 반환해도 입력이 안 들어감 → `__vhCount()`로 반드시 확인.
- 대응: 왼쪽 열 링크를 텍스트로 클릭하는 `__vhL(text)` (localStorage `vhL`, 정의: 왼쪽 x<420 요소 중 innerText 일치 클릭). 사용 예 `__vhL('Job titles or boolean')`, `__vhL('Profile keywords or boolean')`(열린 textarea 클릭 후 입력), `__vhL('Candidate geographic locations')`, 1촌은 `__vhL('How closely you\'re connected')` 후 "1st Connections" 링크 클릭.
- Years of experience는 오른쪽 "Total years of work experience" 카드를 직접 클릭한 뒤 `__vhYears(a,b)`.
- J06·J07 RPS 상세는 재로그인 후 완료, 최종평가 서브에이전트 실행됨(`ledger/J0{6,7}_r27_final.json` 확인 후 prep_send → send).
- J08: g1(1촌 17명)·g2(32명) 수집 완료, g3부터 이어서.
- RPS Keywords 입력: 왼쪽 "Profile keywords or boolean" 클릭 → textarea 클릭 → 입력 → **Return 필수**(Return 없이 다른 곳 클릭하면 입력이 버려진다). 1촌은 Network relationships 링크를 누르면 나오는 "1st Connections (NN)" 링크 클릭.
- RPS 결과 페이지는 가상화로 페이지당 21/25 카드만 잡히는 경우가 많다(scrollBy 400으로 줄여도 동일) — 누락 4건은 기록만.
- J10: g1 16·g2 15(1페이지뿐)·g3 84(4p) 수집 완료, 풀 RPS 130·사람인 265, 선별 서브에이전트 실행.

## 8. 진행 (09-27 23시경)
- J10 발송 완료(1a0e324e3d4ffe2a). J11 상세 16건 완료→최종평가 중(끝나면 prep_send→send→`python3 bin/report_line_r27.py J11 "여기어때 Privacy Team Leader" <message_id>`). J12 RPS 3조합 수집·선별 중. J13부터 RPS 조합 시작.
- 새 도구 `bin/report_line_r27.py JD "회사 직무" message_id`: final.json 의 recommendation("제안 검토 추천"/"보완 확인 후 검토") 기준으로 보고 한 줄을 만들어 report.md 에 추가.
- 사람인 `__srRect([...])` 가 이름 마스킹 글자(○) 때문에 match:0 을 내는 경우가 있다 → 나이+회사·부서명 두 개로만 찾으면 잡힌다(예: `['39세','무신사 정보보안실']`).
- RPS 프로필 `__vhOpen` 이 pub:N 을 내면 같은 URL 을 다시 열어 재시도(대개 Y 로 바뀜).
- RPS Advanced Search 첫 클릭은 페이지 로드 직후 무시되는 경우가 많다 → 스크린샷으로 입력칸 열렸는지 확인 후 입력.
- **`__srRect` 가 match:0 인데 (631,216) 클릭하면 엉뚱한 후보 탭이 열린다** → 반드시 새 탭 본문 첫 줄(마스킹 이름·경력)을 확인하고, 다르면 저장 없이 닫는다. 재조회로 못 찾으면 rerun_sr_notes 에 BLOCKED_NOT_FOUND 기록.
- 09-28 00시: J10~J14 발송 완료(J10 1a0e324e3d4ffe2a, J11 1a0e32abedcb2d1d, J12 1a0e3425f4489729, J13 1a0e35240d1512b5, J14 1a0e36d3d1de223b). J15 상세 16건 완료→최종평가 중. 다음 J16(g1~g4)·J17·J20.
- `bin/rerun_pool.py`: 옛 r6/r7 목록은 `href` 대신 `url` 키 → fallback 추가됨(KeyError 'href' 해결).
- RPS Job titles 칸에 "FP&A" 입력 시 &amp;amp; 로 이중 이스케이프 표시됨(검색은 진행). 다른 용어로 보완할 것.
- 사람인 상세 탭 본문 첫 줄 확인 시 로딩 전이면 MISMATCH 로 오판 → 스크린샷의 이름·나이·경력으로 최종 대조.

## 9-b. 진행 (09-28 새벽)
- J15 발송(1a0e37bc83d3626b), J16 발송(1a0e39aba3b3da28, 9/26 v2 와 겹친 1명 제외). J17 상세 완료→최종평가 중.
- J20(뤼튼 JP Service Operations Manager): 사람인 s11~s15 는 09-27 14:10 에 이미 수집돼 있었다(재실행 금지). RPS g1 30/35·g2 44/251·g3 53/60 수집 → 풀 RPS 116(1촌 73)·사람인 241 → 선별 중.
- RPS 새 검색은 `https://www.linkedin.com/talent/search/advanced` 로 navigate 하면 빈 Advanced Search 가 열린다. `__vhAdd` 로 연 Keywords 칸은 다른 칸 입력 시 버려지는 경우가 있다 → `__vhCount()` 로 확인하고 빠졌으면 왼쪽 "Profile keywords or boolean" 을 직접 클릭해 다시 입력. `__vhSen` 은 `{}` 만 반환하고 적용 안 될 때가 있다 → Seniority 링크를 직접 클릭하고 zoom 으로 "Senior (N)" 등 좌표 확인 후 클릭.
- 09-28 01시: J17 발송(1a0e3a5b088513a4) → 17/17 완료. J20 상세 14건(RPS 8·사람인 6) 저장 완료 → 최종평가 중.
- **사람인 페이지를 새로고침하면 `__sr*` 헬퍼가 전부 사라진다**(localStorage 에 저장 안 돼 있었음). 정의만 모은 `artifacts/search-20260924/bin/sr_helpers.js` 를 만들었다 → 파일 내용을 javascript_exec 로 주입 후 `await __srClear()` 가 `CLEARED` 를 내는지 확인. 새로고침 직후 "삭제 예정인 인재풀 포지션" 안내 팝업이 뜨면 X 로 닫는다.
- 사람인 초기화(1080,89) 좌표 클릭이 스크롤 상태에 따라 칩을 눌러 안 먹는 경우가 있다 → `__srClear()` 사용(검색바가 빈 상태 문구로 돌아올 때까지 재시도).
- `__srRect` 를 두 번 연달아 부르면 두 번째 호출이 스크롤을 옮겨 첫 좌표가 무효가 된다 → 한 번 부르고 바로 클릭.
- 09-28 01:34 J20 발송(1a0e3b7ee500ca7a). **17개 + J20 전부 완료.** 남은 일 없음(최종 장부: artifacts/search-20260924/ledger/rerun_20260927_report.md).
