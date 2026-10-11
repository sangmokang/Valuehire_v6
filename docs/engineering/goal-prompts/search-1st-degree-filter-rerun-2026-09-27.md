# 17개 포지션 1촌 필터 재서치 + 사람인 보강 — 착수 프롬프트 (2026-09-27)

아래를 새 세션에 그대로 붙여 넣는다.

---

/search

Valuehire_v6 저장소(`/Users/kangsangmo/Desktop/Valuehire_v6`)에서 9/24에 서치한 17개 포지션을 **놓친 필터를 채워 다시 서치**하고, 포지션마다 끝나는 즉시 내부 4명에게 결과 메일을 보내라.

## 0. 시작 전 확인 (순서대로, 결과를 한 줄씩 기록)

1. Aside 브라우저(deviceId `0c136c08`)에서 RPS(`linkedin.com/talent/search`)와 사람인 기업회원(`saramin.co.kr/zf_user/memcom/talent-pool/main`) 로그인 상태를 확인한다. 둘 중 하나라도 로그인 화면이면 그 채널은 `BLOCKED_LOGIN`으로 기록하고 사용자에게 알린다. 비밀번호 입력·CAPTCHA 우회는 하지 않는다.
2. 다른 세션 산출물을 먼저 읽는다: `artifacts/search-20260924/ledger/mail_log.jsonl`(이미 보낸 메일 — 제목 중복 금지), `filter_audit_20260926.md`, `J01_rerun_checkpoint_20260926.md`, `J06_rerun_state.json`. 9/26 밤 `[서치 통합 재발송 v2]`가 이미 나갔으므로 같은 후보를 같은 내용으로 다시 보내지 않는다.
3. 실행 도구는 `artifacts/search-20260924/bin/` 을 재사용한다(`ls_read.py`, `save.py`, `save_rps.py`, `save_listings.py`, `email_extract.py`, `patch_first_degree.py`, `qa_quotes.py`, `evidence.py`, `send_mail.py`). `python3 bin/test_email_extract.py` 가 12/12 PASS 인지 먼저 확인한다.

## 1. 확인된 필터 누락 (이번에 고칠 것)

| 채널 | 누락 | 이번 조치 |
|---|---|---|
| RPS | Network relationships(촌수) 필터 미사용 | **1st Connections 필터를 건 검색을 포지션마다 별도로 수행** |
| RPS | 지역을 전 조합 South Korea 로 고정 | 1촌 검색은 지역 없음. J16(북미)은 지역 무제한 조합 1개 추가 |
| RPS | Job titles 칸 미사용(키워드 칸에만 입력) | 조합 중 최소 1개는 Job titles 칸에 직함 boolean |
| RPS | Years of experience / Seniority 미사용 | JD 경력 범위를 Years of experience 로 1개 조합 이상 적용 |
| RPS | 조합당 2페이지(약 50명)만 | 1촌 조합은 결과가 남아 있으면 4페이지까지 |
| 사람인 | J05–J12, J14, J16, J17 미검색 | 포지션당 5조합 이상 신규 실행 |
| 사람인 | J13·J15·J18·J19 는 `required`(경력 하한) 없음 | JD 경력 하한을 `required.career_min` 으로 적용해 재실행 |
| 사람인 | `lastUpdatePeriod=24month` 고정 | 조합 1개는 기간 제한을 넓혀 실행 |

## 2. 이미 된 것 (다시 하지 말 것)

- 2026-09-26: 1촌 필터 + 넓은 키워드 검색을 17개 모두 1회 실행, 목록 `listings/vh_J01_f1.json` ~ `vh_J17_f1.json` 저장 및 SQLite·Supabase 저장 완료. 이전 목록·열람에 없던 1촌 신규 카드 **551명**(포지션당 22–45명).
- 이미 상세 열람·저장한 RPS 프로필 214건(`profiles/raw/vh_P_J*_rps_*.json`), 그중 이메일 보이는 1촌 46명.

## 3. 포지션별 절차

JD 원문: `artifacts/search-20260924/jd/*.txt`(J01~J17 매핑은 `ledger/J*_final_prompt.txt` 의 JDFILE 참고).

1. **직무 핵심 3줄**을 먼저 쓴다(무엇을 만드나/무엇과 일하나/어떤 결과가 좋은가). 이것이 선별·평가 지시문 맨 앞에 들어가야 한다.
2. **RPS**: 1절의 누락을 반영한 조합을 추가 실행(1촌 조합 포함 최소 3개 신규). `vh_<JD>_f1` 목록의 신규 1촌 카드와 합쳐 선별한다.
3. **사람인**: 5조합 이상. 목록 원응답 저장 후 선별.
4. **선별**: `bin/screen_prompt.md` 기반 서브에이전트. 촌수는 적합도 점수에 넣지 않는다.
5. **상세 열람**: 선택 후보를 한 명씩 열고 본문·스크린샷 저장(`save_rps.py`). 1촌은 RPS 상단 연락처를 반드시 확인한다.
6. **이메일**: `email_extract.py` 규칙 — 후보 본인 영역에 보이면 **촌수 무관 수집**, 보이지 않으면 `확인되지 않음`. 추정·생성 금지. `@valueconnect.kr` 등 InMail/activity 주소와 Similar Profiles 주소는 귀속 금지.
7. **최종 평가·QA**: `final_prompt.md` → `qa_quotes.py`(인용 miss 0 확인, miss 는 원문 대조 후 수정) → `patch_first_degree.py`(연결·이메일 표) → `evidence.py`(이중 저장 표본 2건 + 전수 일치).
8. **메일**: `send_mail.py` 로 sangmokang·kcs·rogan·julian @valueconnect.kr 에게만. 제목 `[1촌·필터 재서치 N/17] <회사> <직무> — 추천 a·조건부 b`. 표는 `후보 | 연결 | 현직 | 적합 근거 | 이메일 | RPS 프로필 URL | LinkedIn 공개 URL`. 공개 URL 을 얻지 못한 후보는 `미확보` 로 쓴다.

## 4. 알려진 차단 (사용자 결정 전 시도 금지)

- 2026-09-26 RPS 내부 프로필 API(`/talent/api/talentLinkedInMemberProfiles`)로 공개 URL·이메일을 일괄 조회하려다 권한 분류기에 **PII 대량 수집으로 거부**됐다. 사용자가 권한을 명시적으로 허용하기 전에는 이 API 호출도, 같은 결과를 내는 우회(분할 호출·다른 도구)도 하지 않는다. 공개 URL 은 상세 화면을 사람처럼 한 명씩 열 때 화면에 보이는 링크로만 기록한다. 이것도 거부되면 멈추고 보고한다.
- 사람인 대량 큐(수십 조합 한 번에) 실행도 과거 거부된 적이 있다. 조합은 하나씩 실행한다.

## 5. 금지

후보자에게 이메일·InMail·연결 요청·프로젝트 저장·Hiring Assistant 사용 금지. 탐지 회피용 랜덤 지연 금지. 잠긴 프로필 Unlock 금지. 학교·나이·성별·국적으로 가감점 금지. 후보 원문은 gitignore 된 `artifacts/` 밖으로 커밋 금지.

## 6. 완료 보고 (포지션별 한 줄 + 끝에 요약)

포지션 | RPS 신규 조합 수 | 사람인 조합 수 | 신규 상세 열람 | 추천/조건부 | 이메일 확보(1촌/2·3촌) | 공개 URL 확보 | 메일 message_id. 막힌 단계는 `BLOCKED_*` 로 사실만 적는다.
