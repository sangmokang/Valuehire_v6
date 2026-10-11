/strict

[VALUEHIRE-V6-WU3-6 — Vercel 충전 확인 후 Jev 실제 판정으로 같은 72쌍 비교] L1(분석). WU1 코드·DB 스키마·Git 변경 없음.

## 0. 시작 상태 (확인만, 다시 검증하지 않는다)

- WU3-5(2026-10-05) 결과: ~/valuehire-private/wu3/WU3-5-result-2026-10-05.txt
  - Jev 라이브 BLOCKED: Gateway 403 "Free tier users do not have access to this model"(jev 는 유료 크레딧 필요). 키 유효·잔액 $5.
  - 사장님 결정(2026-10-05): 실제 후보 발췌를 Gateway 경유 Jev 로 "가급적 많이" 보내도 된다(제3 공급자 경유 가능성 고지 후 승인).
  - 입력 1,494건은 WU3-1 과 지문 1,494/1,494 일치(run_jev.py 가 매 실행 재확인).
  - PROXY 역전율 37.5%(72쌍 41/4/27). JD·이력서 시점 민감도 35.6~38.0%.
  - Codex 적대검증 1회 완료(11항목). 수정 F1(철회 정규식)·F2(충돌 요건 점수 제외)·F3(시점 민감도) 반영. 다시 돌리지 않는다.
- 스크립트: ~/valuehire-private/wu3/wu35/run_jev.py, recount_wu35.py (실행 파이썬: worktrees/jev-ea-wu1-split/humansearch/.venv/bin/python)

## 1. 질문 하나

같은 1,494 요건 판정을 PROXY 대신 Jev 로 하면 72쌍 역전율 37.5% 가 달라지는가?

## 2. 절차 (순서 고정)

1. 충전 확인: `curl -s -H "Authorization: Bearer $K" https://ai-gateway.vercel.sh/v1/credits` (K 는 `security find-generic-password -s valuehire-ai-gateway -a sangmokang -w`, 값 출력 금지)
   후 `run_jev.py --limit 1 --workers 1` 한 건. 여전히 403 이면 여기서 멈추고 "Vercel AI 크레딧 충전 필요" 한 줄 보고. 다른 모델 우회 금지.
2. 되면 `run_jev.py --workers 6` 로 남은 건 전부(재실행 안전). 실패(error/invalid_response)는 같은 명령 1회 재실행까지만.
   각 건의 gateway_trace(실제 응답 공급자)를 남긴다. 키 조각이 출력에 보이면 스크립트가 스스로 멈춘다.
3. `recount_wu35.py --jev` — 점수 공식(WU1 _coverage, 충돌·실패는 점수 없음)·쌍 규칙·라벨(wu34/labels_after.json) 그대로.
4. PROXY 와 Jev 를 나란히: 주 결과, 시점 민감도 5종, 미판정(unscored) 수, CONFLICTING 수, 공급자 분포.

## 3. 해석 기준 (미리 고정, 사후 변경 금지)

- Jev 역전율이 37.5% 보다 10%p 이상 낮음 → PROXY 판정자가 원인. 다음은 Jev 를 기본 판정자로 563건 풀로 표본 확대.
- 10%p 미만 → 판정자가 아니라 "요건 충족 비율" 점수 공식이 결과를 못 가른다. 다음은 점수 공식 1곳만 검토.
- Jev 완료율이 90% 미만이면 결론 내지 않고 실패 사유 분포만 보고.

## 4. 하지 말 것

WU1 코드 수정, 새 스키마/DB, 라벨 재보정, Gmail 재수집, rec_v2 재생성, Supabase/ClickUp, V1/V2/뮤테이션·Codex 재검증,
기준 사후 변경, push/PR, Git 에 개인정보(이름·이력서 문장은 ~/valuehire-private 밖으로 내지 않는다).

## 5. 최종 보고 (짧게)

1. Jev 실행 건수·완료율·공급자 분포(불가면 막힌 이유 한 줄로 끝)
2. PROXY 37.5% vs Jev 역전율, 차이(%p), 시점 민감도
3. 결론 하나(판정자 문제 / 점수 공식 문제)와 다음 작업 하나
