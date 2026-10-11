# Codex 실행 프롬프트 — 4포지션 재서치 (핀테크→최상위 테크조직 · 인서울 학력) 2026-10-03

> Claude Code 와 같은 작업을 Codex 에서도 돌릴 수 있게 쓴 정본 프롬프트. 이 파일만 읽고 끝까지 수행한다.
> 작업 폴더: `/Users/kangsangmo/Desktop/Valuehire_v6/artifacts/search-20261003-four-positions` (gitignore. 후보 원문은 이 밖으로 커밋 금지)
> 모든 보고는 한국어 존댓말.

## 0. 한 줄 목표
아래 4개 포지션 각각에 대해 **사람인 인재풀 + LinkedIn Recruiter(RPS)** 에서 후보를 찾아, 포지션 하나가 끝날 때마다 내부 4명(sangmokang·kcs·rogan·julian `@valueconnect.kr`)에게 결과 메일 1통을 보낸다. 후보에게 연락(메일·InMail·연결 요청·제안)은 하지 않는다.

| # | 키 | 회사 · 포지션 | JD 원문 |
|---|---|---|---|
| 1 | P1 | 두나무 DevOps Engineer (AI Gateway·플랫폼) | 사장님 대화 붙여넣기 → `jd/p1.txt` (없으면 `../search-20261002-dunamu-devops/jd/rubrics_v1.json` 의 url) |
| 2 | P2 | 여기어때(GC Company) DevOps Team Leader | https://gccompany.career.greetinghr.com/ko/o/229111 → `jd/p2.txt` |
| 3 | P3 | 여기어때(GC Company) Site Reliability Engineer | https://gccompany.career.greetinghr.com/ko/o/176690 → `jd/p3.txt` |
| 4 | P4 | 스푼랩스 DBA (신입/경력) | https://career.spoonlabs.com/ko/o/223436 → `jd/p4.txt` |

## 1. 사장님 이번 지시 (최신 지시가 SOT 보다 우선 — 충돌은 메일 하단에 한 줄로 명시)
1. **후보 회사 우선순위**: ① 국내 Top tier 핀테크(토스 계열[비바리퍼블리카·토스뱅크·토스증권·토스페이먼츠·토스플레이스], 카카오페이, 카카오뱅크, 케이뱅크, 네이버파이낸셜, 빗썸, 코빗, 뱅크샐러드, 핀다, 페이히어 등) → ② 그 다음 최고 수준 인재밀도 테크조직(네이버·라인, 카카오, 쿠팡, 우아한형제들, 당근, 하이퍼커넥트, 센드버드, 몰로코, 크래프톤, 넥슨, 엔씨, 버킷플레이스, 무신사, 컬리, 쏘카, 야놀자, 리디, 업스테이지 등). 목록은 검색 순서·정렬용 예시이며 목록 밖 회사를 자동 탈락시키지 않는다(③ 기타 = 직무 근거가 매우 강할 때만, 별도 표).
   - P1 은 위 순서 그대로. P2~P4 는 같은 순서를 쓰되 해당 도메인(트래픽 큰 B2C 플랫폼·글로벌 서비스) 경험을 ①과 동급으로 본다.
   - **고객사 현직자는 제외**: P1=두나무 현직, P2·P3=여기어때컴퍼니 현직, P4=스푼랩스 현직. 퇴사자는 가능(재직 상태는 후보 본인 최신 원문으로 확인).
2. **인서울만**: 후보 본인 프로필 원문에 **서울 캠퍼스 4년제 대학**(학사 또는 석·박사) 학력이 보이는 사람만 추천 표에 넣는다.
   - 분교·지방캠퍼스(연세 원주·고려 세종·한양 ERICA·중앙 안성·경희 국제·한국외대 글로벌·동국 WISE·건국 글로컬·홍익 세종 등) 제외. KAIST·POSTECH·UNIST·지방 국립대·인하대·인천대는 인서울 아님(사장님 별도 지시 전까지).
   - 학교가 안 보이거나 캠퍼스 불명 → `학력 확인되지 않음` 으로 장부에 남기고 추천 표에서 빼되, 메일 하단 "학력 미확인 강한 후보" 표(최대 10명)로 별도 표기. 학교를 추정하지 않는다.
   - 학교 순위·사람인 '인서울 대학' 태그(tag_res_101)는 1차 거름에만 쓰고 최종 판정은 원문 학교명.
3. **채널**: 사람인 + LinkedIn RPS 에서 시작(잡코리아는 이번 범위 밖 → 메일에 `NOT_RUN(사장님 지시 범위 밖)`).
4. **LinkedIn URL 필수**: 모든 RPS 후보에 RPS URL + 공개 프로필 URL(`linkedin.com/in/...`, 상세 화면에 보이는 값만, 없으면 `미확보`). 사람인 후보도 이름·회사로 RPS 에서 같은 사람이 확실히 확인되면 LinkedIn URL 을 붙인다(동명이인 불확실 시 붙이지 않음).
5. **1촌 이메일**: 1촌은 Contact info 의 이메일을 반드시 확인해 표에 넣는다. 1촌 외라도 본인 영역에 보이면 넣는다. 안 보이면 `확인되지 않음`. 추정·생성·외부 조회 금지. `@valueconnect.kr`·InMail 서명·Similar Profiles 주소 금지.
6. **포지션 하나당 메일 1통**(4통). 끝나는 즉시 발송, 확인 질문 없이 발송(사장님 승인됨).

## 2. 시작 게이트 (실측 없이 다음 단계 금지)
1. 동시 실행 확인: Claude Code 도 같은 작업을 할 수 있다. `ledger/lock_P{n}.json` 이 있고 `engine` 이 자기 자신이 아니며 `updated_at` 이 30분 이내면 그 포지션은 건드리지 않는다. **Codex 는 P4→P3→P2→P1 순(Claude 는 P1→P4 순)** 으로 잡고, 잡을 때 `{"engine":"codex","started_at":..,"updated_at":..}` 를 쓰고 10분마다 갱신. 끝나면 `status:"sent"` 와 message_id 를 남긴다.
2. 기발송 확인: 아래 메일과 후보가 겹친다. 그 후보는 **새로 추천하지 말고** "기발송 후보 재분류" 표로만 보낸다(이번 인서울·회사 기준으로 남는지 한 줄씩).
   - P1: `../search-20261002-dunamu-devops/ledger/{candidates.json,mail_log.jsonl}` (10-02 14:46, 1a0fb26262e5492d)
   - P2·P3: `../search-20261002-gccompany/ledger/…` (10-02 11:49, 1a0fa848a27fa8ac), `../search-20260924/ledger/` J10(9/27 1a0e324e3d4ffe2a)
   - P4: `../search-20260924/ledger/` J07(9/27 1a0e2d606aeaf281)
   - 그 밖에 `artifacts/search-*/ledger/mail_log.jsonl` 전체를 회사·포지션명으로 한 번 더 grep.
3. 브라우저는 **Aside 만**(Chrome·Playwright 금지). AppleScript 로 전 창 탭 id·URL 을 읽고 **이미 열린 RPS·사람인 탭을 재사용**(새 창·새 탭 금지). 사장님 메인 창의 활성 탭을 바꾸지 않는다. 다른 세션이 쓰는 탭(최근 1시간 lock·로그에 탭 id 가 있음)은 건드리지 않는다.
4. 로그인·CAPTCHA·RPS "multiple sign-ins" → 우회·로그아웃 금지. `VERDICT: BLOCKED / 채널 / 화면 / 사장님이 할 한 가지` 로 멈추고 다른 채널은 계속.

## 3. 사람인 조회 한도 (최우선, `docs/sot/search-query-and-filter-rules.md` + 2026-09-30 캡차 사고)
- **계정 합산**(Claude+Codex 모든 세션) 분당 2 · 2분 3 · 시간당 60 · 하루 300 이하. 목록·요약·이력서 모두 1회로 센다.
- 요청 간격은 **30~75초 무작위**, 중간 스크롤도 무작위. 고정 sleep 루프 금지. 어제 키트 `sr_collect.py` 의 `random.uniform(6,15)` 는 한도 위반이므로 **복사 후 30~75 로 바꿔 쓴다**.
- 두 엔진이 동시에 돌면 각자 시간당 30 으로 반으로 나눈다(`ledger/saramin_budget.jsonl` 에 조회마다 한 줄: engine·시각·종류 — 시작 전 최근 60분 합계를 센다).
- `/recaptcha`·`captcha:true`·"반복적인 이력서 조회" 감지 즉시 사람인 전면 정지 → 메일·보고에 `BLOCKED_CAPTCHA`, 자동 해제 시도 금지.

## 4. 포지션별 파이프라인
도구는 어제 키트를 `bin/` 으로 복사해 재사용: `../search-20261002-dunamu-devops/bin/` (rps_collect.py · rps_api.js · rps_prof.js · rps_qs.txt · sr_collect.py · sr_lib.js · score.py · mk_report.py · archive.py · verify_store.py · send_mail.py · tab.scpt). 새 프레임워크·DB·테이블을 만들지 않는다. 탭 id 는 2-3 에서 실측한 값으로 바꾼다.

1. **JD 고정 한 줄**: 회사·직무·경력요건·필수/우대. 예) P2 = 여기어때 DevOps Team Leader, Linux DevOps 10년+, EKS 기반 CI/CD(GitLab Runner·Jenkins·Argo CD·Helm·GitOps), DORA, IDP 개발. 루브릭(합 100)을 `jd/rubrics_v2.json` 에 동결(P1 은 v1 재사용 + 회사 우선순위·인서울 게이트 추가).
2. **검색어**(기술용어 영문, 한글 직무명 병기): 핵심 + 유관어 + 현업 jargon.
   - P1: AI Gateway, LLM Gateway, LiteLLM, Bedrock, Vertex AI, MCP, Platform Engineering, EKS, Terraform, Helm, Packer, Karpenter, ArgoCD, FinOps, Zero Trust
   - P2: DevOps Lead, Platform Engineering, Internal Developer Platform, Backstage, GitLab Runner, Argo CD, GitOps, DORA, Jenkins, SonarQube, EKS
   - P3: SRE, Site Reliability, Observability, Prometheus, Grafana, Thanos, OpenTelemetry, Datadog, EKS, Karpenter, Istio, incident, on-call, SLO
   - P4: DBA, MySQL, Aurora, PostgreSQL, RDS, Redis, MongoDB, replication, query tuning, slow query, schema migration, Percona, ProxySQL, DynamoDB
   - 핀테크 우선은 키워드가 아니라 **회사 필터/정렬**로: RPS `Current company` / `Past company` 에 ① 목록 회사를 넣은 조합을 먼저, 그다음 ② 목록 조합, 마지막에 회사 필터 없는 조합.
   - RPS 학교 필터(Schools attended)에 서울 주요 대학을 넣은 조합을 하나 이상 포함(서울대·연세대·고려대·성균관대·한양대·서강대·중앙대·경희대·한국외대·서울시립대·건국대·동국대·홍익대·국민대·숭실대·세종대·광운대·이화여대·숙명여대 등). 결과는 반드시 원문 학교·캠퍼스로 재확인.
3. **RPS**: 1촌 먼저 → 2·3촌. 조합마다 `listings/` 에 channel·query·filters·start·total·observed_at·hits 저장. 촌수는 화면 그대로 기록, 점수에 넣지 않음.
4. **사람인**: 경력 하한·상한 둘 다 JD 에 맞춰 명시(P1 5~13 · P2 10~20 · P3 5~13 · P4 신입/경력이므로 0~10 과 3~12 두 군), 조합마다 근속·기업규모·정렬 등 필터를 바꿈. 검색바 문자열·총 인원을 확인. 카드에 기존 제안/저장 이력이 보이면 `prior_contact`.
5. **선별 → 상세**: listing 한 줄로 추천하지 않는다. 회사 우선순위 ①②·인서울 가능성·직무 직결 순으로 상세를 연다. 상세 원문(본문 텍스트 또는 창 캡처)을 `profiles/` 에 저장.
6. **판정**: 추천 / 조건부(근거 1개 부족) / 보류. 근거는 후보 본인 원문 인용 2~3개. 과거 목표회사 재직 ≠ 현재 재직. 국적·나이·성별 미사용. 인서울 아닌 사람은 추천·조건부에 넣지 않는다.
7. **저장**: 새 listing·새 프로필만 기존 archive 경로(SQLite + Supabase)로 저장하고 `verify_store.py` 로 양쪽 readback. 실패는 숨기지 말고 메일·보고에 숫자로.

## 5. 메일 (포지션당 1통)
- 발송: `AGENT=codex python3 bin/send_mail.py <키> "<제목>" ledger/<키>_briefing.html` (send_mail.py 가 `[aisearch]codex ` 접두사와 같은 제목 중복을 검사). 수신 4명 고정.
- 제목: `[aisearch]codex [핀테크·인서울 재서치 n/4] <회사> <직무> — 추천 a·조건부 b (신규 c·기발송 재분류 d)`
- 본문 순서: ① 요약 한 줄(검색 범위·상세 열람 수·추천 수·1촌 이메일 확보 수) ② **추천 표**(회사 우선순위 ①→②→③ 순 정렬) ③ 조건부 표 ④ 기발송 후보 재분류 표 ⑤ 학력 미확인 강한 후보 표 ⑥ 검색 조합·미실행 범위(잡코리아 NOT_RUN 포함)·BLOCKED ⑦ 사장님 지시와 SOT 충돌 한 줄(인서울 하드 필터 — SOT 는 학력 보조 기준).
- 표 열: 후보 | 판정 | 회사 등급(①/②/③) | 현직(회사·직함·기간) | 학력(원문, 캠퍼스) | JD 직결 근거(원문 인용) | 부족·확인 필요 | 촌수 | 이메일 | RPS URL | LinkedIn 공개 URL | 사람인 URL | 기존 접촉.
- 메일 본문은 장부(`ledger/<키>_candidates.json`)에서 생성. 인용문은 그 후보 원문에 실제로 있는지 전수 대조(miss 0), 전화번호·주민번호 등 불필요 개인정보 미포함.

## 6. 금지
후보 연락 전부, Hiring Assistant·프로젝트 생성·저장, Unlock·크레딧 소모, 사람인 제안 발송, 비밀번호 입력, CAPTCHA 우회, 새 창·새 탭, Chrome, 한도 초과 조회, 수치 채우기용 후보 추가, 후보 개인정보 git 커밋.

## 7. 완료 보고 (한국어, 포지션당 한 줄)
`VERDICT: COMPLETE / PARTIAL / BLOCKED` + `키 / RPS 조합·상세 N / 사람인 조합·상세 N / 추천 a·조건부 b / 1촌 이메일 확보 x/y / LinkedIn 공개 URL z / 저장 readback SQLite·Supabase / message_id / 남은 문제`. 증거는 파일 경로로만.
