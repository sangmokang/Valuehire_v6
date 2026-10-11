/strict

[VALUEHIRE-V6-WU3-2 — 뒤집힌 사례의 고객사 거절 사유 분류] L1(분석). 새 체계 금지.

## 0. 시작 상태 (읽기 전용으로 확인만, 다시 만들지 말 것)

- WU1: 로컬 마감. 브랜치 task/jev-evidence-assessment-wu1, HEAD be46261
  (d3e05ad RED → be46261 GREEN 으로 shadow CLI 입출력 충돌·자기 별칭 거부 2건 종결).
  2026-09-25 HumanSearch pytest 437 passed. 원격 미푸시. WU1 은 다시 열지 않는다.
- Jev: 가입 막힘 → BLOCKED. 해결을 범위로 넣지 않는다. 판정은 Claude PROXY_RESULT 로만 표기.
- 실데이터: ~/valuehire-private/wu3/ (권한 700). Git 에 후보 원문·이름·메일 본문 금지.
  - wu3.sqlite3: rec_v2(보정 결과 라벨), event_v2(라벨 근거 메일 조각), jd_source/group_jd(JD 연결),
    wu31_case(요건×후보 1,494건), wu31_candidate(후보 점수·NOT_STATED 수), wu31_excluded(제외 38명과 사유)
  - wu31_verdicts_{0..5,r}.json + standin_verdict 표: PROXY 판정
  - wu31_reversed.json, WU3-1-result-2026-09-25.txt: WU3-1 결과
  - 스크립트: sot_fix.py(라벨) jd_index.py(JD) wu3_1_build.py(입력) wu3_1_compare.py(비교, WU1 `_coverage` 재사용)
  - 실행 파이썬: /Users/kangsangmo/Desktop/Valuehire_v6/worktrees/jev-evidence-assessment-wu1/humansearch/.venv/bin/python
- WU3-1 결과(PROXY): 44 포지션·139명(채용 7/면접 61/서류탈락 71). 같은 포지션 118쌍:
  면접·채용이 더 높음 65 / 동점 6 / 거절이 더 높음 47. 포지션 단위 16:17:11.
  뒤집힌 47쌍 중 NOT_STATED 가 주원인(면접 쪽이 20%p 이상 많음)은 10쌍뿐.
  대표 원인: 고객사가 레벨·깊이·도메인·회사 맥락으로 거절 / JD 요건 추출에 인사말 섞임 / 두 포지션 JD 혼합.

## 1. 할 일 (이것만)

뒤집힌 47쌍에 등장하는 **거절 후보**(서류탈락)의 고객사 거절 사유를 event_v2(kind='client_decline') 조각과
원본 메일(~/valuehire-private/valuehire_sot.sqlite3 gmail_message, 읽기 전용)에서 읽고, 후보마다 하나로 분류한다.

분류(고정, 늘리지 말 것):
- LEVEL: 연차·직급·리드 경험이 기대보다 높거나 낮음
- DOMAIN: 업계·도메인·제품 경험 불일치
- COMPANY_CONTEXT: 회사 규모·스타트업 경험·IT 기업 경력 등 회사 맥락
- SKILL_DEPTH: 기술·업무 깊이 부족(요건 키워드는 있으나 깊이 부족)
- CONDITIONS: 연봉·처우·근무지·병역 등 조건
- POSITION_CHANGE: 포지션 마감·방향 변경·다른 포지션이 더 적합
- JD_OR_DATA_ERROR: 우리 쪽 JD 연결·요건 추출·결과 라벨 오류
- NO_REASON: 사유 없음 / 판단 불가

각 분류에 "이력서만 보고도 잡을 수 있었나?"(예/아니오/애매) 한 칸을 붙인다.

## 2. 산출 (최소)

- ~/valuehire-private/wu3/wu32_decline_reasons.json: 후보별 {rec_id, group_key, category, resume_detectable, 근거 한 줄(이름 가림)}
- 분류별 건수 표 1개, "이력서로 잡을 수 있었던 비율" 1개.

## 3. 하지 말 것

WU1 재설계·수정, 새 점수 공식, 평가 기준을 결과에 맞춰 수정, 재수집(Gmail/ClickUp), 새 DB 구조,
V1/V2 연쇄 검증, 뮤테이션, Supabase, 등급표 확정, push/PR, 코드 줄수 논의.
JD_OR_DATA_ERROR 는 기록만 하고 이번 비교를 막는 경우에만 고친다.

## 4. 검증 (이것만)

- 47쌍의 거절 후보 수와 분류된 후보 수가 같다(누락 0).
- 분류 표본 10건을 원본 메일과 눈으로 대조해 몇 건이 맞는지 적는다.
- Git 상태가 시작 때와 같다(개인정보 추가 0).

## 5. 최종 보고 (헤드헌팅 관점, 짧게)

1. 분류별 건수
2. 이력서로 잡을 수 있었던 비율
3. 가장 많은 사유 2개와 대표 사례(이름 없이)
4. 다음 단계 하나만:
   - 이력서로 잡을 수 있는 사유(LEVEL·DOMAIN·COMPANY_CONTEXT·SKILL_DEPTH)가 다수 → 해당 요소 하나를 평가 질문에 넣는 작은 변경 제안
   - 조건·포지션 변경·사유 없음이 다수 → 현재 로직 유지, Jev 가능해지면 같은 표본 재실행
   - JD_OR_DATA_ERROR 가 다수 → 그 데이터만 보정
