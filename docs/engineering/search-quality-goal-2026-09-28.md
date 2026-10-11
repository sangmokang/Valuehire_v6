# Goal — 검색 품질 중심 서치 계약 간소화 (2026-09-28)

## 1층 결론

검색량 기준(후보 20명+20명, 조합 5개)을 제거하고, 실제 적합 후보를 찾는 품질 질문을 검색 계약의 필수 기준으로 올린다. J01/J06 포지션 혼동, 로그인 불가, 원문 미저장, 기존 접촉 오판은 계속 차단한다.

## 2층 판단 근거

기존 수량 기준은 적합자가 적은 검색에서 후보를 억지로 열게 하며, 검색했다는 기록이 후보 품질보다 커지는 문제가 있었다. 반대로 수량을 모두 없애면 한두 번 검색한 뒤 성급히 종료할 위험이 있으므로 키워드 완전성, 필터 적용 확인, 업계 실무 용어, 회사 직원 프로필을 통한 가설 검토, 현재 재직 여부, 계약 형태, 원문과 검색 결과 저장을 필수 질문으로 둔다.

## 현재 상태와 증거

- `docs/sot/search-query-and-filter-rules.md`: 검색 규칙 정본. 기존 규칙에 기술 용어 영문 고정과 다수의 필터 조합 요구가 혼재한다.
- `artifacts/search-20260924/ledger/J01_rerun_checkpoint_20260926.md`: RPS 연결 실패, 사람인 기업 로그인 화면으로 이동, 신규 상세 검증 0건.
- `artifacts/search-20260924/ledger/J06_rerun_state.json`: J06 `RESET_FOR_RESEARCH`, RPS 재검증 0명, 사람인 유효 후보 0명.

## EARS 인수 기준

1. When a search starts, the system must bind the supplied JD URL to exactly one company, position title, and internal ID before candidate evaluation.
2. When keywords are extracted, the search record must include JD terms, Korean/English spelling variants, spacing variants, abbreviations, and role-specific industry terms that were actually considered.
3. When filters are applied, the saved listing record must show the final visible filter state and result page so an un-applied filter cannot be reported as applied.
4. When company employee profiles are reviewed, their role, career, and education patterns must be recorded as discovery context; user-requested education priority may be recorded as a secondary weighting only when the candidate's own profile explicitly shows the school, degree, or major.
5. When a candidate is evaluated, current employment and role must be supported by the candidate's own profile evidence; a past role at the target company must not be treated as current suitability.
6. When contract status is visible, freelance or short-contract work must be recorded as a readiness check unless the JD explicitly makes it a requirement; it must not be inferred from a title alone.
7. When nationality or foreign status is not explicitly job-relevant and evidenced, it must not be used as a screening factor. Job-related Korean communication or work-location/work-authorization facts may be recorded only when directly supported.
8. When a candidate or listing is counted as reviewed, its own source text, URL, observation time, and screenshot or equivalent visible capture must be present and mutually consistent.
9. If RPS or Saramin cannot be opened in an authenticated usable session, the run must stop as `BLOCKED` without fabricating candidates or continuing unrelated implementation work.

## Counter-AC

- Five keyword searches with the wrong JD or an unapplied filter must fail.
- A candidate with only a target-company past role must not pass as current employee.
- A school or nationality inferred from a name/photo must not affect the score.
- A populated listing without the opened profile must not count as a detailed review.
- A profile saved under another candidate's URL must fail the consistency check.
- A freelance title with no readiness evidence must remain pending, not silently become a rejection or recommendation.

## Non-scope

No new schema, crawler, scoring framework, or evidence pipeline is introduced. Existing browser, ledger, storage, and mail tools are reused. The SOT change is documentation and workflow policy only; delivery state is `NOT_APPLICABLE`.

## Adversarial review target

The reviewer must attack the simplified prompt for: J01/J06 mix-up, keyword language omissions, filters that were typed but not applied, employee-pattern overfitting, former-employee misclassification, nationality discrimination, freelance over-rejection, wrong-candidate captures, and premature completion after a single search.

## 적대 검증 로그

### V1 — 현재 세션 자체 공격, 2026-09-28

검사 명령: `python3`로 Claude 프롬프트에 JD 혼동 차단, 로그인 차단, 키워드 변형, 필터 적용 확인, 현재 재직 확인, 국적 보호, 프리랜서 보호, 저장 일치, 수량 할당 제거, 후보자 연락 금지 문구를 검사했다.

전체 출력:

```text
PASS JD mismatch stop
PASS login block
PASS keyword variants
PASS filter applied
PASS employee current check
PASS nationality guard
PASS freelance guard
PASS profile save
PASS no quota
PASS candidate outreach ban
```

→ 프롬프트가 핵심 반례를 문구 수준에서 누락하지 않았다는 뜻이다. 이 검사는 실제 RPS·사람인 후보 품질을 증명하지 않으며, 라이브 서치가 막히면 `BLOCKED`로 남겨야 한다.

### V2 — 실행 접근 재공격, 2026-09-28

검사 명령: `playwright.connect_over_cdp`로 RPS 포트 9223과 사람인 포트 9225의 실제 탭·제목을 읽었다.

전체 출력:

```text
PORT 9223
PAGE about:blank
PORT 9225
PAGE https://www.saramin.co.kr/zf_user/auth?ut=c&url=https%3A%2F%2Fhiring.saramin.co.kr%2Fapplicant-view%2Fposition%2Fresume%2F25368084 사람인
```

→ RPS는 빈 탭이고 사람인은 기업 로그인 화면이다. 따라서 라이브 후보 서치는 `BLOCKED`이며, 기존 장부를 새 검증 결과로 승격하거나 메일을 발송할 수 없다.


## 정정 — 2026-09-28 20:30 KST (Claude, 산출물 대조)

이 문서의 "현재 상태"는 2026-09-26 기록(`J01_rerun_checkpoint_20260926.md`, `J06_rerun_state.json`)을 근거로 했고, 그 뒤 2026-09-27 재서치 결과를 반영하지 않았다. 실제 현재 상태:

- J01: 2026-09-27 신규 상세 14건(RPS 8·사람인 6), 추천 5·조건부 8·보류 1, 내부 메일 `1a0e0b73edffbf18` 발송(Gmail 발신함 readback 확인, 수신자 내부 4명).
- J06: 2026-09-27 신규 상세 15건(RPS 9·사람인 6), 추천 10·조건부 3·보류 2, 내부 메일 `1a0e2d5fe638e1ae` 발송(동일 확인).
- 근거: `artifacts/search-20260924/ledger/rerun_20260927_report.md`, `J01_r27_final.json`, `J06_r27_final.json`, `opened.jsonl`(kind=profile, at=2026-09-27), `qa_quotes.py` r27 J01 62/0·J06 52/0 miss, 이메일 10건 모두 후보 본인 헤더에서 확인.
- "BLOCKED" 판정은 Chrome CDP 포트(9223·9225)만 검사한 결과다. 실제 작업 브라우저는 Aside이며(`docs/sot/search-query-and-filter-rules.md` 2026-09-28 절), 2026-09-27·28 서치는 Aside에서 로그인 상태로 수행됐다. 따라서 J01·J06 재검색은 필요하지 않다.
- 독립 검증: Codex `codex exec -s read-only` V1 VERDICT: PASS (2026-09-28).
