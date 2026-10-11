# PR #110 병합 전 마지막 막힘 — 되살아난 원격 브랜치 처분 (2026-09-30)

먼저 `clear` 후 `/strict` 로 진행하세요. PR #110 병합·auto-merge·main push·force push 는 이번에도 금지입니다.

## 2026-09-30 세션에서 실제 확인된 사실 (재확인은 1번 항목만)

- PR #110 head `2210ca1feec6f0cad517a8df611204c7aca368b1`, base 는 **main 이 아니라** `task/jev-shadow-base-split`(= PR #109, head `6ce1e6a`).
- PR #110 CI 2회차(run 36516307646 push / 36516312317 pull_request)는 같은 SHA 에서 29단계 중 28 success + 1 skipped(0-5, `if: github.ref == 'refs/heads/main'`). 2회차는 원격 브랜치 삭제(09-29 07:38:12Z) 13초 뒤 시작됐다.
- 그 뒤 다른 세션이 `feat/codeitsearch-aisearch-module` 을 다시 만들었다(09-29 17:59Z 재생성 → 19:16Z `dcc9e12`). `b536e30` 이 그 조상이라 `tools/codeitsearch/data/codeit_positions_2026-09-28.json` blob 2개(08d5017…, e93ea58…)가 다시 도달 가능하다.
- `--no-local` 새 클론에서 `bash scripts/scan-data-exposure.sh all` → rc=1, 원인은 이 ref 하나뿐. 즉 지금 PR #110 CI 를 재실행하거나 병합 후 push 이벤트가 돌면 빨간불.
- 로컬 `task/codeitsearch-review`(worktrees/codeitsearch-review, `dcc9e12`, 깨끗함)가 이 원격 브랜치를 쓴다.
- 백업: 로컬 `backup/codeitsearch-aisearch-module-b536e30` = b536e30, bundle `~/Valuehire_backups/codeitsearch-aisearch-module-b536e30.bundle` (sha256 573e350f…) verify PASS·임시 저장소 fetch 복구 확인.
- 로컬 태그 `backup-rescue-main-mixed-wip-20260901T211814` 는 원격에 없음(원격 태그 6개 중 0) → 현재 CI 영향 없음. `git push --tags` 금지.
- PR #111(suppressions.yaml 만) 과 PR #109 는 CI 빨강. PR #110 은 #111 과 같은 억제 연장 커밋(fbf0c1f)을 품고 있다.

## 이번 세션의 단 하나의 행동

사용자가 고른 처분 하나만 실행한다.

- **A (권장)**: codeitsearch 작업을 데이터 파일이 없는 새 브랜치로 옮긴다 — `task/codeitsearch-review` 에서 `tools/codeitsearch/data/` 를 뺀 히스토리를 새 이름으로 만들고(기존 커밋은 bundle 로 추가 백업), 원격 `feat/codeitsearch-aisearch-module` 을 삭제한다. 그 작업을 하는 세션이 없는지 먼저 lsof 로 확인.
- **B**: 원격 브랜치만 다시 삭제하고, codeitsearch 세션에 "이 이름으로 다시 push 금지"를 전달한다.

## 인수 기준

1. `git ls-remote origin feat/codeitsearch-aisearch-module` 결과 0줄.
2. `--no-local` 새 클론 + PR head checkout 에서 `bash scripts/scan-data-exposure.sh all` rc=0.
3. PR #110 CI 를 재실행(`gh run rerun`)해 **같은 SHA 2210ca1** 의 push·pull_request 둘 다 success, 0-5 만 skipped.
4. 옮긴 codeitsearch 작업이 새 브랜치에서 dcc9e12 와 같은 트리(데이터 폴더 제외)임을 `git diff` 로 확인.
5. 적대 검증: Codex 에 "다른 ref 로 같은 blob 이 도달 가능한가, 재실행 CI SHA 가 PR head 와 같은가" 만 반증시킨다.

## 그다음(이번 세션 범위 밖, 사용자 결정)

- `scripts/acceptance-evidence-assessment-mutations.sh`(PR #110 신규, 86 변이) 는 pre-push 에서만 돈다. `verify.yml` 호출 0건 — `docs/sot/verification-commands.md:53` 은 CI 등록을 요구한다. 등록 여부는 사용자 결정.
- PR #110 은 base 가 PR #109 브랜치다. main 반영 순서(#109 → #110 또는 #110 base 를 main 으로 변경)와 억제 연장(fbf0c1f)을 #110 에 둘지 #111 로 분리할지는 사용자가 정한다.
