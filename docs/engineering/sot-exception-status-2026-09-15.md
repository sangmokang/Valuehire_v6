# SOT 예외 조항 작업(WU-B) 상태 — 2026-09-15

## 1. 어느 워크트리에서 작업했는가, 왜 두 개인가

- 실제로 조사·판단이 이뤄진 곳: `/Users/kangsangmo/Desktop/weekly-ops-pii-sot-exception-20260915`
  (브랜치 `task/weekly-ops-pii-sot-exception-20260915`, `git worktree add -b ... origin/main` 로 생성)
- `worktrees/weekly-ops-pii-sot-exception-20260915-b`(브랜치 `...-b`)는 내가 의도적으로 만든 게 아니다.
  같은 fork 작업이 완료 후에도 SubagentStop 알림이 반복적으로 재발화되면서, 같은 에이전트가
  여러 차례 재개(resume)된 것으로 보인다. 재개 중 한 번이 `git worktree add -b task/weekly-ops-pii-sot-exception-20260915 ...`를
  다시 시도하다 "브랜치 이미 존재" 충돌을 만났고, 그 결과로 `-b` 접미사가 붙은 두 번째 워크트리가
  origin/main 그대로(fc6beed, 변경 0) 생성된 것으로 추정된다(직접 로그로 100% 확증하지는 못함 — 추정).
- 결과적으로 실제 조사·판단은 첫 번째 워크트리 한 곳에서만 이뤄졌고, 두 번째는 빈 채로 남았다.

## 2. SOT/PII 정본으로 무엇을 찾았는가

찾은 파일과 결과:

- `scripts/scan-data-exposure.sh` — 저장소의 실제 개인정보(PII) 검사기. 직접 열어서 확인함.
  - `pii` 모드(179행)는 `*.csv`·`*.tsv`·`*.sql` 확장자만 검사 대상으로 삼는다
    (`case "$lf" in *.csv|*.tsv) ;; *.sql) ;; *) continue ;; esac`).
  - `is_forbidden_path()`(42~50행)는 `artifacts/*`, `data/*`, `private-reviews/*`, `*.db` 류만 막는다.
  - 결론: 이 검사기는 **마크다운 파일(.md)을 애초에 검사하지 않는다.** 따라서 문제의 개인정보
    문서(`docs/engineering/weekly-brief-FY26W38-2026-09-14.md`)는 이 검사기의 대상이 아니었다 —
    "예외를 걸어야 할 대상"이 원래 없다.
- `docs/sot/coding-principles.md`, `docs/sot/principles.yaml` — 회사 공통 규정 정본. `rg -n "후보자|개인정보|PII|실명"`으로
  전수 검색함. 매칭된 것은 P9(DB 접근 정책/외부 효과 중복 방지)와 P10(일일 접촉 후보자 수 보고)뿐이었고,
  둘 다 "마크다운 문서에 후보자 이름·이메일을 남기면 안 된다"는 규칙이 아니다.
  P21("데이터는 git에 넣지 않는다")도 1MB 초과 데이터 파일 크기 문제이지 이 사안과 다르다.
  → **이 문제를 다루는 기존 글로벌 SOT 규칙 자체가 없다.**
- "weekly-ops 정본은 후보자 이름을 금지한다"는 근거로 삼을 문서(`docs/engineering/weekly-handoff-README-2026-09-14.md` 등
  weekly-handoff 관련 3개 문서)를 이 워크트리(origin/main 기준)에서 찾아봤으나 **존재하지 않았다**
  (`ls` 결과 `No such file or directory`). 이 문서들은 아직 origin에 push되지 않은
  `task/weekly-handoff-fix-20260914` / `task/weekly-handoff-fix2-20260915` 로컬 브랜치에만 있다.

## 3. 왜 예외 조항을 아직 커밋하지 못했는가

**시간 초과가 아니라 의도적 판단 보류다.** 근거:

- 예외를 걸 기존 규칙(글로벌 SOT)도 없고, 예외 대상 파일도 이 브랜치(origin/main 기준) 트리에는
  없다. 이 상태에서 `docs/sot/coding-principles.md`에 새 예외 조항을 적으면:
  1. 존재하지 않던 규칙을 이번 건 처리하려고 즉흥적으로 새로 만드는 것이 되고(요청 범위 초과),
  2. 그 조항이 가리키는 파일이 이 브랜치 트리에 없어 "가리키는 대상이 없는 정본 참조"(과거
     SOT-30 팬텀 참조 사고와 같은 패턴)가 된다.
- 그래서 코드를 쓰지 않고 멈춘 뒤, 이 판단을 사람(사장님)에게 보고하고 지시를 기다리는 쪽을 택했다.
  실제로 이 내용은 채팅으로 이미 한 차례 상세 보고했다(파일:줄 근거 포함, `scripts/scan-data-exposure.sh:179`,
  `docs/sot/coding-principles.md` P9/P10/P21 등).
- 즉 "23분 동안 37번 도구를 호출했는데 결과물이 없다"는 관찰은 맞지만, 그 이유는 고장이 아니라
  "잘못된 전제로 코드를 억지로 만들지 않고 멈춘 것"이다. 다만 그 판단과 근거가 채팅에서 사용자에게
  제대로 도달했는지는 이번 알림(긴 채팅 응답 유실 반복 확인)으로 볼 때 불확실하다 — 그래서 이 파일에
  별도로 남긴다.

## 4. 두 워크트리의 실제 git status/log 스냅샷 (2026-09-15, 이 보고 작성 시점)

### `/Users/kangsangmo/Desktop/weekly-ops-pii-sot-exception-20260915` (`task/weekly-ops-pii-sot-exception-20260915`)

```
git status --short   → (빈 출력, 변경 없음)
git rev-parse --short HEAD → fc6beed
git log --oneline -5:
fc6beed 실패 누락과 main 대기 검사 취소를 막는다 (#81)
c18a2ba main 검사 증거와 과거 실패가 조용히 사라지지 않게 한다
4379b2f main 검증 증거를 보존하며 중복 실행과 장시간 점유를 줄인다 (#70)
8a8dbc9 검증 오류가 수정된 main 위에서 실행 제한을 검증한다
3de3633 실패한 검사가 완료 판정에 가려지지 않게 한다 (#80)
```
→ origin/main 그대로. 이 브랜치에서 만든 커밋 0개, 읽기·조사만 하고 아무것도 쓰지 않았다.

### `worktrees/weekly-ops-pii-sot-exception-20260915-b` (`task/weekly-ops-pii-sot-exception-20260915-b`)

```
git status --short   → (빈 출력, 변경 없음)
git rev-parse --short HEAD → fc6beed
git log --oneline -5: (첫 번째 워크트리와 동일, origin/main 그대로)
```
→ 위에서 추정한 대로, 반복된 재개(resume) 중 한 번이 이 워크트리를 새로 만들기만 하고
아무 작업도 하지 않은 것으로 보인다.

## 다음에 필요한 결정 (참고)

- 이 문제(마크다운 문서의 후보자 개인정보를 회사 공통 SOT 수준에서 다룰지)를 별도의 더 큰 결정으로
  다룰지, 아니면 "weekly-handoff-fix2 브랜치 자체 기록(f5cded8 커밋)으로 충분하다"고 볼지 사람 판단 필요.
- 두 워크트리 모두 변경이 없으므로, 정리(worktree remove)해도 손실 없음. 다만 이 파일 작성자는
  정리 작업을 수행하지 않았다(요청 범위 밖).
