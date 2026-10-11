# Weekly Operations — Supabase 정본 이식 착수 프롬프트 (2026-09-28, 적대 검증판)

원본: ChatGPT가 작성한 `[VALUEHIRE-WEEKLY-OPERATIONS — SUPABASE SOT & SOURCE RECONCILIATION]` 프롬프트.
이 문서는 원본을 2026-09-28 저장소·Notion·사이트 실측과 대조한 뒤 우리 상황에 맞게 다시 쓴 것이다.
1부는 감사 결과, 2부는 그대로 붙여 넣을 수 있는 착수 프롬프트다.

## 결론

원본대로 실행하면 안 된다. 원본은 목적지를 고객용 사이트로 잡아 후보자 정보가 바깥에 노출될 수 있다. 원본이 "옮겨 오라"고 한 사이트에는 옮길 계산 논리가 없다. 주차 이름도 두 주 틀려 있다. 이미 있는 내부 관리자 화면을 고치는 쪽이 맞다. 첫 작업은 "고객사 추천 발송" 한 지표로 좁혀 끝까지 병합한다. 2부가 그렇게 고친 프롬프트다.

---

## 1부. 원본 프롬프트 감사 (2026-09-28 실측)

커버 범위: 원본 프롬프트의 내용을 저장소·문서와 대조(A)하고 반례를 찾았다(B). 코드를 실행해 검사기를 깨 보는 검증(C)과 운영 환경 실행(D)은 하지 않았다.

### 원본의 전제 중 사실과 다른 것

| # | 원본의 주장·전제 | 실측 | 근거 | 심각도 → 사업 영향 |
|---|---|---|---|---|
| F1 | 최종 화면은 `valuehire.cc` | `valuehire.cc`는 **외부 B2B 고객용 호스트**다. 내부 화면은 `admin.valuehire.cc`이고 `requireAdmin` 검사를 거친다. | v4 `src/auth/hostType.ts:9-10`(호스트별 용도 정의), v4 `app/api/admin/dashboard/weekly-brief/route.ts:26`(관리자 검사) | 치명적 → 원본대로 하면 후보자 실명·고객 메일 링크가 고객 도메인에 올라간다. 개인정보 전체 노출 승인(2026-09-01)은 "내부 전용"이 전제다. |
| F2 | Sites에 `SUPABASE_URL`/publishable key가 연결돼 있다 | 사이트는 스스로 **"Supabase 미탑재"**라고 표시한다. Supabase 조회 7건 중 6건이 404(테이블 없음)였고, 숫자는 정적 JS(`live-verified-data*.js`)에 들어 있다. anon 키는 9/14 실측에서 무효였다. | 사이트 실측 9/28 · FY26W39 Notion "데이터 커버리지" 절 | 높음 → 사이트는 옮겨 올 "집계 논리"를 갖고 있지 않다. 그 자체가 수기로 만든 스냅샷이다. |
| F3 | Sites 공개 범위는 전제에 없음 | W39 기록: **공개 HTML/JS에서 후보자 정보와 Gmail 링크가 노출**됐다. | Notion FY26W39 "데이터 커버리지" 절 | 치명적 → 이식과 별개로 지금 당장 처리해야 한다(결정 A). |
| F4 | "FY week 표기는 현재 화면 규칙을 검증하라" | 사이트는 9/20–26을 **FY26W38**로 표시한다. Notion과 v6 코드는 같은 기간을 **FY26W40**(9/28 회의 주의 ISO 주차)으로 본다. 두 주 차이가 난다. | v6 `humansearch/src/humansearch/admin_weekly_dashboard/weekly_window.py:57-80`(회의일→일~토 창·라벨) · Notion FY26W39(9/13–19) | 높음 → 원본대로 하면 틀린 라벨이 정본이 된다. |
| F5 | 주간 경계 일~토 KST | v6는 이미 일~토 KST다. 반면 **v4 SQL은 월요일 시작**(`date_trunc('week')`)이고, 신규 포지션은 발생 시각이 아니라 **적재 시각(`imported_at`)**으로 센다. | v4 `supabase/migrations/20260725090000_weekly_brief_snapshot.sql:13`(월요일 절단), `:59-60`(imported_at 기준 집계) | 높음 → 기존 관리자 화면 숫자가 이미 원본의 원칙을 어기고 있다. 새로 만들기보다 이것부터 고쳐야 한다. |
| F6 | 기존 집계 함수를 감사하라(있는지 모르는 전제) | 이미 있다. v4 `/admin/dashboard` → `/api/admin/dashboard/weekly-brief` → RPC `weekly_brief_snapshot` 하나. 카드와 12주 추세가 같은 SQL에서 나온다. v6에는 `contracts/admin-weekly-dashboard/metric-contract-v1.json`과 `source-contract-v1.json`이 있다. | v4 route.ts:1-14(단일 RPC 계약) · v6 contracts/ | 중간 → 원본의 새 테이블 5종(raw·canonical·linkage·issue·sync_run)은 기존 구조와 겹칠 위험이 크다. |
| F7 | AI Search는 Gmail `aisearch` 라벨로 발송된다 | v4·v5·v6 어디에도 Gmail에 `aisearch` 라벨을 붙이는 코드가 없다. 연결된 dev@ 메일함에는 그 라벨이 없다. | `rg "aisearch"` 결과: v5 fleet 스킬 이름, v6 shadow_server의 `source_system`만 나옴 | 높음 → 발송 코드가 어느 기계·어느 메일함에 있는지부터 찾아야 한다(DISCOVERY_NEEDED). |
| F8 | Gmail이 이메일 활동의 정본 | 수집되는 것은 **대표 메일함 하나뿐**이다. 팀 3계정(rogan·kcs·julian)의 위임 키는 한 번도 존재한 적이 없다. `gmail_messages`는 정기 적재가 없다(9/23 일괄 1회). | 메모리 project-dashboard-sync-state-20260924 | 높음 → "Gmail 기준 팀 추천 수"는 구조적으로 과소 집계된다. 화면에 "관측 메일함 1/4"를 표시해야 한다. |
| F9 | ClickUp 대상 `6-901814621142-2` | `901814621142`는 후보 카드 리스트 ID다(`6-…-2`는 보기 URL 형식). 포지션 `901814621569`, AI Search `901818680208`는 따로 있다. | Notion FY26W39 출처 링크 | 낮음 → 리스트 3개를 설정으로 받아야 한다. |
| F10 | 사람인·잡코리아 "발송 URL" 입력 경로가 코드에 있다 | 입력 경로는 없다. 원천 조사는 SOT `docs/sot/outreach-sent-history-sources.md`에 있으나 **미병합**(task/sot-outreach-sources). 사람인은 초 단위(`hiring_spec_res_r_seq`, 보관 1년), **잡코리아는 날짜만**(`data-posg-send-no`, 기본 1개월 표시)이다. | 메모리 reference-outreach-sent-history-sources | 중간 → "시각 근접도 매칭"은 잡코리아에서 불가능하다. 1개월이 지나면 잡코리아 이력이 사라진다. |
| F11 | LinkedIn RPS는 계정 ID로 필터 | RPS 원천은 좌석(seat) 단위이고, 연속 13페이지를 조회하면 서버 오류로 막힌다. 발송 기록 테이블(`inmail_records`)은 0행이다. | 같은 SOT | 중간 |
| F12 | 확인 없는 "사이트 검증 완료" 수치 | 사이트는 9/20–26 고객사 추천을 **1건**(Gmail 1건)으로 "검증 완료" 표시한다. 최근 4주 Notion 표본은 주 5–11건이다. | 사이트 실측 · FY26W39 "최근 4주 고객 추천 흐름" | 높음 → ※ 9/20–26 실제 값은 이번에 재지 않았다. 사이트 숫자를 대조 기준으로 쓰면 안 된다. |

→ 원본의 전제 12개를 실측과 대조했다. 치명적 2건(F1 고객 도메인 노출, F3 사이트 공개 노출)과 높음 6건이 나왔다. 원본 전제의 절반 이상이 현재 상태와 맞지 않는다는 뜻이라 나쁜 소식이다.

### 원본이 놓친 것

- **이미 여러 번 시도했다.** 9/9 착수 프롬프트 v3(WU-0~8), `task/weekly-ops-skill` 67커밋, `admin-weekly-dashboard-*` 워크트리 20개(8/17), PR #66(9/6 이후 정지)이 있다. 병합된 것은 v6 `weekly_window.py`와 계약 JSON뿐이다. 막힌 곳은 만드는 단계가 아니라 **병합 단계**였다. 원본은 19단계·20항목 감사·완료조건 20개로 범위를 더 키운다.
- **이미 매시간 도는 동기화가 있다.** v4 `tools/gmail-recommendation-clickup-sync/hourly-hook.mjs`(launchd, 매시 5분, 9/24 복구)가 Gmail→ClickUp→Supabase(`pipeline_position_cards`·`pipeline_candidates`)를 돌린다. 새 cron을 만들면 원본이 금지한 "동시 실행 충돌"이 오히려 생긴다.
- **긍정·부정 회신 분류 규칙이 없다.** AI Search 지표 13개 중 긍정·부정 회신율은 LLM 분류가 필요한데, 판정 기준·재현성·검산 방법이 빠져 있다.
- **`PROBABLE_MATCH`를 어떻게 처리할지 정하지 않았다.** "제외하거나 별도 정책"으로만 적혀 있어서, 구현자가 정책을 고르게 된다.
- **회의 운영과 연결하지 않았다.** 위클리 브리프에는 파이프라인 두께 전주 대비, W-2→W0 흐름, 목표 대비, 지난주 액션 결과가 꼭 들어가야 한다. 원본의 KPI 9개에는 "지난주 액션 결과"와 "목표 대비"가 없다. 추천 목표는 Notion 속성 20과 본문 주 10이 충돌한 채 남아 있다.

### 원본에서 그대로 살릴 것

발생 시각과 수집 시각 분리, 원천 ID 보존, 0분모일 때 N/A, 누락과 0 구분(`incomplete`), 카드 숫자 = 상세 행 수, Gmail 사실을 ClickUp이 덮어쓰지 않기, 부분 실패를 성공으로 표시하지 않기, 외부 쓰기 금지와 읽기 전용 우선. 모두 v6 원칙·SOT-32(숫자 정직성)와 일치한다.

---

## 2부. 착수 프롬프트 (붙여 넣기용)

```text
[VALUEHIRE WEEKLY — 기존 관리자 화면을 Supabase 정본으로 고친다 · WU-1: 고객사 추천 발송]

## 역할과 목표
너는 Valuehire의 데이터 엔지니어다. 새 시스템을 만들지 않는다. 이미 있는 관리자 위클리 화면
(v4 admin.valuehire.cc/admin/dashboard → /api/admin/dashboard/weekly-brief → RPC weekly_brief_snapshot)을
"주간 기준이 맞고, 숫자를 누르면 원문이 나오는" 상태로 고친다.
이번 작업 범위는 지표 1개, "고객사 추천 발송"뿐이다. 나머지 지표는 이 WU가 병합된 뒤 같은 틀로 하나씩 추가한다.

## 절대 전제 (어기면 중단)
1. 화면 위치는 admin.valuehire.cc(requireAdmin 뒤)다. valuehire.cc·app.valuehire.cc·chatgpt.site 같은 공개 호스트에는
   후보자 이름·메일 링크를 절대 올리지 않는다(v4 src/auth/hostType.ts:9-10).
2. 주간 창과 라벨의 정본은 v6 humansearch/src/humansearch/admin_weekly_dashboard/weekly_window.py다.
   회의일(월) → 직전 일요일 00:00 ≤ t < 토요일 다음 날 00:00 KST(반개구간), 라벨은 회의일의 ISO 주차.
   예: 2026-09-28 회의 = FY26W40 = [2026-09-20, 2026-09-27). ChatGPT 사이트의 라벨(FY26W38)은 틀렸으므로 따르지 않는다.
3. 집계 시각은 원문의 발생 시각(Gmail internalDate)이다. imported_at·ingested_at·라벨 적용 시각으로 세지 않는다.
4. ChatGPT 사이트(valuehire-weekly-operations.sangmokang.chatgpt.site)의 숫자는 대조 기준이 아니다. 사이트는 스스로
   "Supabase 미탑재"라고 표시하는 수기 스냅샷이다.
5. 외부 쓰기(Gmail 발송·라벨, ClickUp 생성·수정, 포털 조작)는 금지한다. Supabase 쓰기는 마이그레이션·백필 dry-run에서 예상
   insert/update 건수를 보고하고, 사장님이 승인한 뒤에만 한다.
6. 미확인은 0으로 쓰지 않는다. 관측 범위(메일함 수, 기간)를 숫자 옆에 항상 표시한다.

## 0단계 — 착수 전 확인 (읽기 전용, 10분 이내, 표 1장)
각 항목을 FOUND / MISSING / CONFLICT로 판정하고 근거 file:line을 붙인다.
a. 같은 저장소에서 도는 다른 세션·워크트리: `git worktree list`, 열린 PR 목록. weekly·dashboard 관련 PR이 이미 열려 있으면 멈추고 보고한다.
b. v4 weekly_brief_snapshot의 현재 정의: 주간 절단 방식(월/일), 지표별 시각 컬럼(created_at·changed_at·imported_at·triggered_at).
c. 운영 Supabase에 실제로 있는 테이블: gmail_messages(최신 행 시각), pipeline_position_cards, pipeline_candidates,
   pipeline_stage_history(최신 시각), 추천 발송을 담을 기존 테이블이 있는지. service_role로 읽기만 한다. 키 값은 출력하지 않는다.
d. 매시간 동기화(launchd com.valuehire.gmail-rec-clickup-sync)의 마지막 성공 시각: v4 tools/gmail-recommendation-clickup-sync/_state/hourly/latest.json.
e. 추천 발송을 수집하는 메일함 목록. 팀 3계정이 빠져 있으면 "관측 1/4"로 기록한다(구조적 한계이며 이번 WU에서 풀지 않는다).

## WU-1 인수 기준 (하나)
2026-09-28 회의(FY26W40)와 직전 3주(FY26W37~39)에 대해 admin.valuehire.cc/admin/dashboard의 "고객사 추천 발송" 카드 숫자,
4주 추세 막대, 상세 행 수가 모두 같은 SQL 한 곳에서 나오고, 각 상세 행이 Gmail message id·thread id·발송 시각(KST)·고객사·포지션·
후보자·ClickUp task id(없으면 "ClickUp 없음")를 보여 준다.

### 추천 발송 판정 규칙 (Gmail 기준)
- 포함: 관측 메일함의 보낸편지함 메시지 중 ① 외부(valueconnect.kr 밖) 수신자가 있고 ② 스레드의 첫 추천 메시지이며
  (In-Reply-To·References 없음, 제목 Re:/Fwd: 아님) ③ 후보자 이력 첨부 또는 추천 본문 규칙에 맞는 것.
- 제외: 회신·전달, 내부 수신자만 있는 메일, 같은 (고객사, 포지션, 후보자)의 재발송. 재발송은 제외 사유와 함께 상세에 남긴다.
- 같은 후보가 다른 고객사·포지션에 추천되면 각각 1건이다.
- 기준 표본: Notion FY26W39 "고객 추천 발송 확인 11건"(9/13–19)과 "최근 4주 흐름 5→9→8→10". 이 표본을 골든 테스트로 쓴다.
  규칙과 표본이 어긋나면 규칙을 고치지 말고 차이 목록을 보고한다.

### ClickUp 대조 (이번 WU에서는 표시만)
- Gmail 추천 1건마다 후보 카드 리스트(901814621142)에서 같은 (고객사, 포지션, 후보자)를 찾아 MATCHED / GMAIL_ONLY / CONFLICT로 표시한다.
- ClickUp에만 있는 "고객사추천" 카드는 CLICKUP_ONLY로 따로 센다. 추천 수에 더하지 않는다.
- 이름만 같으면 합치지 않는다(CONFLICT). PROBABLE_MATCH는 쓰지 않는다. 확정하지 못하면 CONFLICT로 둔다.
- 리스트 ID는 설정값으로 받는다. 코드에 상수로 넣지 않는다.

### 구현 순서 (harness 게이트 준수)
1. 워크트리 `task/weekly-reco-sent-wu1`를 origin/main에서 딴다(로컬 main의 미푸시 커밋을 끌고 가지 않는다).
2. RED 먼저: ① KST 경계 테스트(토 23:59:59 포함, 일 00:00 다음 주), ② 회신·전달·내부 메일 제외, ③ 골든 표본 9/13–19 = 11건,
   ④ 카드 = 추세 막대 = 상세 행 수, ⑤ 월요일 시작 SQL로는 실패하는지. 실패를 확인하고 커밋한다.
3. 최소 구현: 기존 RPC를 일~토 창으로 고치거나 새 RPC 하나를 추가한다(둘 중 기존 화면을 덜 깨는 쪽을 골라 5줄 결정 카드로 적는다).
   추천 발송을 담을 테이블이 없으면 기존 명명 규칙으로 1개만 만든다(원천 id 유니크, occurred_at·ingested_at 분리, payload_hash).
4. Gmail 적재는 기존 매시간 동기화에 단계로 붙인다. 새 cron을 만들지 않는다. 같은 창을 두 번 돌려도 행 수가 같아야 한다(idempotent).
5. 백필 dry-run(FY26W37~40) → 예상 insert 건수·골든 차이 보고 → 승인 후 실행 → Supabase read-back으로 카드 숫자와 대조.
6. 검증: `./verify.sh` 출력 숫자를 그대로 붙인다. 적대 리뷰는 1회만 한다(권한·PII 경계와 KST 경계에 집중).
7. PR → CI 초록 → 병합까지가 완료다. 병합이 막히면(보호 규칙·억제 만료) 원인을 한 줄로 보고하고 멈춘다.

## 이번 WU에서 하지 않는 것 (다음 WU 후보, 순서대로)
WU-2 면접·과제 진입(pipeline_stage_history 사건 시각) · WU-3 신규 포지션(ClickUp date_created, imported_at 금지) ·
WU-4 포털 응답(사람인·잡코리아·LinkedIn 알림 메일, 발송 총량은 미확인 유지) · WU-5 사람인·잡코리아 발송 이력
(SOT outreach-sent-history-sources 병합 후, 잡코리아는 날짜 정밀도·1개월 보관) · WU-6 RPS(좌석 단위, 페이지 간격) ·
WU-7 AI Search(aisearch 라벨 부착 코드 위치부터 DISCOVERY) · WU-8 지난주 액션 결과·목표 대비(목표 20 vs 10 충돌 결정 후).
reconciliation 이슈 테이블, Data Sync 수동 전체 갱신 버튼, 팀 3계정 메일함 수집도 이번에는 하지 않는다.

## 최종 보고 (짧게)
1) 한 줄 상태: 병합됨/PR 열림/막힘 + 이유
2) FY26W37~40 추천 발송 수: 카드 / 상세 행 / SQL / 골든 표본(W39) — 일치 여부
3) ClickUp 대조: MATCHED / GMAIL_ONLY / CLICKUP_ONLY / CONFLICT 건수
4) 관측 범위: 메일함 수(예: 1/4), 기간
5) 실행한 명령과 통과·실패 숫자
6) 사장님 결정이 필요한 것 최대 2개(권고안 포함)
배포 판단은 READY / READY_WITH_WARNINGS / NOT_READY 중 하나로 쓰고, 관측 메일함이 1/4이면 READY_WITH_WARNINGS가 상한이다.
```

→ 위 블록은 실행 결과가 아니라 붙여 넣을 지시문이다. 범위는 지표 1개, 워크트리 1개, PR 1개로 줄였다. 원본의 나머지 요구는 WU-2~8로 미뤘다.
