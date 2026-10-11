# 다음 서치 프롬프트 — 최소 범위 (2026-09-28)

`/strict` L1. 새 프레임워크·DB·테이블·점수체계·파서를 만들지 마십시오. 기존 `artifacts/search-*/bin/`, archive(SQLite+Supabase), `send_mail.py`만 재사용합니다.

## 0. 시작 5분 게이트 (실측 없이 다음 단계 금지)
1. 대상 JD URL → 회사·직무·경력요건·내부 JD 번호를 한 줄로 고정. 기존 번호와 안 맞으면 `BLOCKED_ID_MISMATCH`로 멈춤.
2. 이미 한 일 확인: 모든 `artifacts/search-*/ledger/mail_log.jsonl`에서 같은 JD 발송 여부, `opened.jsonl`에서 같은 후보 열람 여부. **최신 날짜 산출물이 상태의 정본**이며, 옛 체크포인트(`*_state.json`, `*checkpoint*`)를 현재 상태로 인용하지 않습니다. `superseded: true`면 무시.
3. 동시 작업 확인: `artifacts/search-*` 중 최근 1시간 안에 수정된 폴더가 있으면 다른 쉘의 작업입니다. 건드리지 말고 보고만 합니다(예: `search-20260928-thoth`).
4. 접근 확인은 **Aside에서만**(Chrome·Playwright·CDP 포트 검사 금지). RPS 검색 화면과 사람인 기업회원 인재풀을 실제로 열어 봅니다. 로그인·CAPTCHA·"multiple sign-ins"가 뜨면 우회하지 말고 `VERDICT: BLOCKED / 채널 / 화면 / 사장님이 해야 할 한 가지`로 멈춥니다.

## 1. JD 분석 → 검색어 (수량 목표 없음)
핵심 업무 / 필수 역량 / 우대 / 명백한 불일치 / 기존 검색이 놓쳤을 인접 직함·동의어(한글·영문·약어·띄어쓰기) 다섯 줄. 실질적으로 다른 조합만 추가합니다. 결과가 나쁘면 이유를 적고 1~2개만 고칩니다. 좋은 후보가 반복되면 종료 사유를 적고 멈춥니다. 필터는 입력 후 화면의 최종 적용 상태를 읽어 기록합니다(`docs/sot/search-query-and-filter-rules.md`).

## 2. 후보 판정
후보 본인 원문에서만 근거를 씁니다. 회사명·직함·학교·사진·Similar Profiles·listing 한 줄로 추천하지 않습니다. 과거 목표회사 재직을 현재 재직으로 보지 않습니다. 국적은 쓰지 않습니다. 프리랜서는 자동 탈락이 아니라 `확인 필요`. 학교 순위는 같은 직무 근거를 가진 후보 사이의 보조 참고(SOT 학력 절)이며 캠퍼스 불명이면 미적용. 추천이 적어도 기준을 낮추지 않습니다.

## 3. 연락처·촌수
촌수(1st/2nd/3rd/unknown)는 화면 그대로 기록하고 점수에 넣지 않습니다. 이메일은 후보 본인 헤더/Contact info에 보인 값만 저장(`@valueconnect.kr`·recruiter 서명·InMail 주소·다른 후보 카드 제외, 추정·생성 금지). 저장 직후 "원문 파일에서 그 이메일 바로 앞이 연결 수, 바로 뒤가 Add phone number인지"로 본인 헤더 여부를 확인합니다.

## 4. 저장
새로 연 프로필·새 listing만 기존 archive 경로로 저장하고 SQLite·Supabase readback(`evidence.py`) 결과를 남깁니다. 이미 저장된 URL은 다시 저장하지 않습니다. 후보 개인정보가 있는 산출물은 git에 넣지 않습니다(`artifacts/`는 gitignore).

## 5. 내부 메일
`qa_quotes.py` miss=0, evidence 불일치 0, 같은 JD 기발송 중복 없음이 모두 확인된 뒤 `AGENT=claudecode python3 bin/send_mail.py <JD> "<제목>" <html>`로 내부 4명에게만 발송합니다. 후보자에게 이메일·InMail·연결 요청·자동 제안은 금지입니다.

후보별 최소 항목: 판정(추천/조건부/보류) · 채널 · 촌수 · 현재 회사·직무(원문 기준) · JD 핵심 요건 대비 직접 근거 2~3개(원문 인용) · 부족한 근거 · 이메일(본인 표시값 또는 `확인되지 않음`) · 확인된 LinkedIn/RPS/사람인 URL · 기존 접촉(InMail·프로젝트·Viewed·제안) — **같은 포지션 기존 접촉 후보는 신규 추천과 별도 표로 분리**.

## 6. 보고 (한 번)
`VERDICT: COMPLETE / PARTIAL / BLOCKED` 다음 한 줄: `JD / RPS 상세 N / 사람인 상세 N / 추천 N / 기접촉 N / 이메일 확인 N / 저장 readback / 메일 message_id / 남은 문제`. 증거 원문은 ledger 파일 경로로만 가리킵니다.
