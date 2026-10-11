# PR #110 막힘 제거 — codeitsearch 작업을 데이터 없는 새 브랜치로 이전 (A안, 2026-09-30)

## 결론
- 원격 `feat/codeitsearch-aisearch-module`(dcc9e12)이 회사 채용공고 스냅샷 파일(`tools/codeitsearch/data/…json`)을 기록에 품고 있어, 모든 PR의 데이터 노출 기록 검사가 불합격한다.
- 같은 14개 커밋을 데이터 폴더만 빼고 다시 만든 새 브랜치 `feat/codeitsearch-aisearch-module-v2`(41bf15b, 최초 2be5545 는 작성자 치환 결함으로 폐기)로 옮기고, 옛 원격 브랜치는 지운다. 코드·시험·문서는 한 글자도 바꾸지 않는다.
- 위험등급 L3(원격 브랜치 삭제 = 파괴 작업). 배송 상태 `NOT_APPLICABLE`(제품 동작 변경 없음, git 참조만 바뀜).

## 판단 근거
- 근본 원인: `scripts/scan-data-exposure.sh:42-49` 금지 경로 판정(`*/data/*`)이 `scan_history`(`:79-`)에서 도달 가능한 모든 blob에 적용된다. 검토 예외(`.data-exposure-reviewed`)는 `pii` 모드에만 쓰인다. 따라서 원격 어디에서든 그 blob에 닿으면 불합격이다.
- 버린 길 1 — 파일을 `tests/fixtures/`로 옮겨 기록 재작성: 시험 2개가 계속 돌지만, 경로 규칙을 이름만 바꿔 피하는 우회이고 커밋 내용까지 바꾼다.
- 버린 길 2 — 원격만 삭제(B안): 원격에 작업 사본이 남지 않는다.
- 대가: 새 브랜치를 새로 클론하면 `test_ingest_positions.py`·`test_segmentation.py`가 스냅샷 파일이 없어 수집 단계에서 멈춘다(원래 로컬 입력 스냅샷 설계). 로컬에 파일을 두면 233 passed.

## 인수 기준 (EARS)
1. When 작업이 끝나면, `git ls-remote origin feat/codeitsearch-aisearch-module` 은 0줄이어야 한다.
2. When `--no-local` 새 클론에서 PR #110 head(2210ca1)로 `bash scripts/scan-data-exposure.sh all` 을 실행하면, 종료값 0이어야 한다. 대조군(옛 브랜치 존재)은 종료값 1.
3. When PR #110 CI 를 재실행하면, 같은 SHA 2210ca1 의 push·pull_request 둘 다 success, 0-5 만 skipped 이어야 한다.
4. `git diff dcc9e12 41bf15b` 는 데이터 파일 1개 삭제만 보여야 한다.
5. 새 브랜치 기록에서 `tools/codeitsearch/data` 를 건드린 커밋은 0개여야 한다.

counter-AC: ① 원격 삭제 후 다른 원격 브랜치·태그가 같은 blob에 도달 ② 재실행 CI SHA가 PR head와 다름 ③ 새 브랜치가 코드 일부를 잃음 ④ 다른 세션 워크트리를 reset/checkout 해 WIP 훼손.

## 비범위
PR #110 병합, base 변경, mutation 스크립트 CI 등록, 로컬 `task/codeitsearch-review` 워크트리 전환, 로컬 `task/search-sync-20260928`(b536e30 포함, 원격 미존재) 처분.

## 롤백
옛 브랜치 복구: `git push origin dcc9e12:refs/heads/feat/codeitsearch-aisearch-module`(로컬 `task/codeitsearch-review`와 bundle 백업에 dcc9e12 보존). 새 브랜치 폐기: `git push origin --delete feat/codeitsearch-aisearch-module-v2`.

## 적대 검증 로그
(아래에 명령·원문 추가)

### V1 — Codex (gpt-6-sol, `codex exec -s workspace-write`, session 01a0f150-c484-7a12-9684-f68afdd3f514, 16:56~17:07 KST)
- 판정 원문 첫 줄: `VERDICT: FAIL`. 원문 전체는 아래 부록에 붙임.
- Q2 작성자 변경(앞 10커밋이 noreply 주소로 바뀜) → **REPRODUCED**(`git cat-file commit` 원문 비교 10/14 DIFF). 원인: 재구성 때 `git log --format=%an` 등 치환된 값을 사용. 수정: 커밋 원문에서 tree/parent 줄만 교체해 재작성 → 새 끝 커밋 41bf15b, 14/14 원문 동일(tree/parent 제외), 서명 커밋 0개, 트리 해시 14개가 2be5545 체인과 동일.
- Q1 원격 전체 미확인(Codex 샌드박스 DNS 실패) → Codex 로서는 NOT_TESTED. 보완: GitHub `--no-local` 새 클론(원격 브랜치 전체 + 원격 태그 6개)에서 옛 브랜치 제거·v2 추가 후 `scan-data-exposure.sh all` rc=0(blob 5,052개 위반 0), 대조군 rc=1(blob 08d5017·e93ea58).

### 실행 기록
- 백업 추가: `~/Valuehire_backups/codeitsearch-aisearch-module-dcc9e12.bundle` sha256 391b15cb…70f4, 빈 저장소 복구로 dcc9e12·데이터 파일 확인.
- 새 브랜치 push: 깨끗한 임시 워크트리에서 `41bf15b → feat/codeitsearch-aisearch-module-v2`, pre-push 훅 전부 ok.
- 옛 브랜치 삭제: 직전 cwd 사용자 0, 원격값 dcc9e12 확인 후 lease 조건부 삭제. `git ls-remote origin feat/codeitsearch-aisearch-module` 0줄.
- codeitsearch 시험: dcc9e12 233 passed / 41bf15b(=2be5545 트리)+로컬 스냅샷 233 passed / 스냅샷 없으면 수집 오류 2.
- PR #110 CI 재실행: run 36516307646(push)·36516312317(pull_request) — attempt 3, headSha 2210ca1 둘 다 conclusion success, 단계 30 success + 1 skipped(0-5, main 전용), "데이터 노출 스캔" success.

## 부록 — V1 판정 원문 (sha256 1bc5a826…7302)

````text
VERDICT: FAIL

## 결론

확인 범위·실패·재시도·추정: 원본 저장소는 읽기만 했습니다. `git ls-remote origin`은 GitHub 주소 확인 실패로 끝났고, 재시도 대신 작업 폴더의 `git clone --no-local` 사본에 원본의 원격 추적 브랜치 164개와 로컬 태그 6개를 가져와 계획을 재현했습니다. 사본을 구성하는 첫 시도는 원격 전용 객체가 복사되지 않아 실패했고, 원본의 원격 추적 참조를 사본으로 다시 가져와 복구했습니다. 실제 원격의 현재 전체 브랜치·태그 목록과 그중 로컬에 없는 참조는 미확인입니다. 아래 Q1의 원격 전체에 관한 판단은 이 로컬 목록이 실제 원격과 같다는 **추정에 한정**됩니다.

Q1. 재현한 목록에서는 기존 브랜치를 지우고 새 브랜치를 넣은 뒤 문제 파일과 두 내용이 더는 발견되지 않았습니다. 실제 원격 전체에 대해서는 단정할 수 없습니다.

Q2. 새 브랜치는 지정한 자료 폴더 밖의 파일과 14개 변경 기록의 제목·본문을 보존했습니다. 그러나 앞의 10개 변경 기록에서 작성자가 다른 계정으로 바뀌었습니다. 따라서 두 질문을 함께 만족해야 하는 계획은 실패입니다.

## 판단 근거

- 선택: Q1은 원격에 남을 **참조**(브랜치나 태그가 가리키는 변경 기록)에서 도달 가능한지로 판단했습니다. 원본에 있는 `task/codeitsearch-review`는 로컬 브랜치일 뿐, 확인된 원격 추적 브랜치가 아니어서 재현 목록에 넣지 않았습니다.
- 버린 해석: 원본 저장소나 원본에서 바로 만든 일반 사본에서 `git rev-list --all --reflog --objects`의 양성 결과를 계획 후 원격 결과로 간주하지 않았습니다. 그 목록에는 로컬 전용 브랜치와 기존 브랜치가 포함됩니다. 사본에 기존 브랜치를 잠시 다시 넣었을 때 두 blob이 검출되는 양성 대조를 확인한 뒤 삭제했습니다.
- 틀리면 깨지는 것: 실제 원격에 로컬 추적 목록에 없는 브랜치 또는 태그가 문제 변경 기록을 가리키면 Q1의 재현 결과는 깨지고 기록 검사도 실패할 수 있습니다. 원격 전체 목록을 받지 못했으므로 이 가능성을 배제하지 않았습니다. 반면 Q2의 작성자 변경은 로컬의 두 지정 커밋을 직접 비교한 결과라 원격 목록과 무관합니다.

## 기술 상세와 증거 원문

### Q1: 계획 후 남는 참조

`blob`은 Git이 파일 내용을 저장하는 객체입니다. `git rev-list --all --reflog --objects`는 모든 참조와 참조 이동 기록에서 도달 가능한 객체를 나열합니다. 검사 기준의 근거는 다음과 같습니다.

- `/Users/kangsangmo/Desktop/Valuehire_v6/scripts/scan-data-exposure.sh:45` — `*/data/*`를 금지 경로로 분류하는 줄.
- `/Users/kangsangmo/Desktop/Valuehire_v6/scripts/scan-data-exposure.sh:84` — 모든 참조와 이동 기록의 객체를 나열하는 줄.
- `/Users/kangsangmo/Desktop/Valuehire_v6/scripts/scan-data-exposure.sh:95` — blob의 저장 경로를 찾는 줄.
- `/Users/kangsangmo/Desktop/Valuehire_v6/scripts/scan-data-exposure.sh:97` — 금지 경로를 발견하면 실패시키는 줄.
- `/Users/kangsangmo/Desktop/Valuehire_v6/.github/workflows/verify.yml:33` — CI가 `fetch-depth: 0`으로 전체 이력을 가져오도록 설정한 줄.
- `/Users/kangsangmo/Desktop/Valuehire_v6/.github/workflows/verify.yml:222` — CI가 해당 검사 스크립트를 실행하는 줄.

실제 원격 조회 원문:

```text
$ git ls-remote origin
fatal: unable to access 'https://github.com/sangmokang/Valuehire_v6.git/': Could not resolve host: github.com
```
→ 해석: 현재 원격 전체 참조를 직접 확인하지 못했습니다. 배경의 원격 상태를 검증된 사실로 받아들이지 않았습니다.

원본에 저장된 원격 추적 참조와 요청된 두 끝점의 원문:

```text
$ git rev-parse refs/remotes/origin/feat/codeitsearch-aisearch-module
dcc9e12942a2ccc2ea1f3ad325f9bd4ea2a2b57a
$ git rev-parse refs/heads/feat/codeitsearch-aisearch-module-v2
2be5545c404478e6421aa37387e5b84422c75ab6
$ git for-each-ref --contains=dcc9e12942a2ccc2ea1f3ad325f9bd4ea2a2b57a --format='%(refname) %(objectname)' refs/remotes/origin
refs/remotes/origin/feat/codeitsearch-aisearch-module dcc9e12942a2ccc2ea1f3ad325f9bd4ea2a2b57a
```
→ 해석: 로컬에 저장된 원격 추적 브랜치 중 기존 끝점을 포함하는 것은 삭제 예정 브랜치 하나입니다. 현재 GitHub 상태와 동일하다는 증거는 아닙니다.

사본 재현 절차와 출력 원문(경로는 이 작업 폴더 기준):

```text
$ git clone --no-local --bare /Users/kangsangmo/Desktop/Valuehire_v6 remote-sim.git
Cloning into bare repository 'remote-sim.git'...
$ git -C remote-sim.git fetch --no-tags /Users/kangsangmo/Desktop/Valuehire_v6 '+refs/remotes/origin/*:refs/heads/*'
$ git -C remote-sim.git update-ref -d refs/heads/feat/codeitsearch-aisearch-module
$ git -C remote-sim.git fetch --no-tags /Users/kangsangmo/Desktop/Valuehire_v6 refs/heads/feat/codeitsearch-aisearch-module-v2:refs/heads/feat/codeitsearch-aisearch-module-v2
 * [new branch]        feat/codeitsearch-aisearch-module-v2 -> feat/codeitsearch-aisearch-module-v2
$ git -C remote-sim.git fetch --no-tags /Users/kangsangmo/Desktop/Valuehire_v6 '+refs/tags/*:refs/tags/*'
$ git -C remote-sim.git for-each-ref --format='%(refname)' refs/heads | wc -l
164
$ git -C remote-sim.git for-each-ref --format='%(refname)' refs/tags | wc -l
6
$ git -C remote-sim.git rev-list --all --reflog --objects | rg '08d50170d20e093919437f5dd92fd1be008e9a94|e93ea580d4b7cbddd9ba1633a2a03fbe64ec1676|tools/codeitsearch/data/'
[출력 없음; rg 종료값 1]
$ git -C remote-sim.git rev-list --all --reflog --objects | wc -l
13537
```
→ 해석: 사본에는 삭제 예정 브랜치를 뺀 163개 추적 브랜치와 v2, 로컬 태그 6개가 있고, 이 범위의 13,537개 객체에서 지정한 두 blob과 경로가 검출되지 않았습니다. 태그 6개가 실제 원격 태그의 전부인지는 확인하지 못했습니다.

반증을 위해 사본에 기존 브랜치를 다시 넣고 같은 검색을 반복한 원문:

```text
$ git -C remote-sim.git fetch --no-tags /Users/kangsangmo/Desktop/Valuehire_v6 refs/remotes/origin/feat/codeitsearch-aisearch-module:refs/heads/feat/codeitsearch-aisearch-module
 * [new ref]           origin/feat/codeitsearch-aisearch-module -> feat/codeitsearch-aisearch-module
$ git -C remote-sim.git rev-list --all --reflog --objects | rg '08d50170d20e093919437f5dd92fd1be008e9a94|e93ea580d4b7cbddd9ba1633a2a03fbe64ec1676|tools/codeitsearch/data/'
e93ea580d4b7cbddd9ba1633a2a03fbe64ec1676 tools/codeitsearch/data/codeit_positions_2026-09-28.json
08d50170d20e093919437f5dd92fd1be008e9a94 tools/codeitsearch/data/codeit_positions_2026-09-28.json
$ git -C remote-sim.git update-ref -d refs/heads/feat/codeitsearch-aisearch-module
$ git -C remote-sim.git rev-list --all --reflog --objects | rg '08d50170d20e093919437f5dd92fd1be008e9a94|e93ea580d4b7cbddd9ba1633a2a03fbe64ec1676|tools/codeitsearch/data/'
[출력 없음]
```
→ 해석: 검색식은 해당 브랜치가 있을 때 두 문제 내용을 실제로 잡았고, 제거하면 다시 잡지 않았습니다. 이 반증은 재현 범위 안에서 성공했으며, 미조회 원격 참조의 가능성은 남습니다.

실패 후 재시도: 첫 사본에서는 원본의 원격 전용 객체 `b786f2e6faf2c0d05d8f3e74acb66a80e33e4d4f`가 일반 복사에 포함되지 않아 `update_ref failed ... nonexistent object`가 났습니다. 그래서 해당 참조들을 원본에서 `git fetch`해 사본에 실제 객체와 함께 가져왔습니다. 원본 참조는 변경하지 않았습니다.

### Q2: 파일, 변경 기록, 작성자

두 끝점의 파일 목록 차이와 지정 폴더를 제외한 내용 비교 원문:

```text
$ git diff --name-status dcc9e12942a2ccc2ea1f3ad325f9bd4ea2a2b57a 2be5545c404478e6421aa37387e5b84422c75ab6
D	tools/codeitsearch/data/codeit_positions_2026-09-28.json
$ git diff --quiet dcc9e12942a2ccc2ea1f3ad325f9bd4ea2a2b57a 2be5545c404478e6421aa37387e5b84422c75ab6 -- . ':(exclude)tools/codeitsearch/data/**'
nondata_diff_exit=0
$ git rev-list --count f1f7a01..dcc9e12
14
$ git rev-list --count f1f7a01..2be5545
14
```
→ 해석: 전체 끝점에서 사라진 파일은 지정 폴더의 한 파일뿐이며, 나머지 파일 내용은 같습니다. 두 갈래의 추가 변경 기록은 각각 14개입니다.

두 갈래의 변경 기록을 오래된 순서로 1:1 대응시키고, **전체 메시지 본문**, 작성자 이름·메일, 각 시점의 지정 폴더 밖 파일 내용을 비교한 출력 원문:

```text
pair old new message_equal author_equal nondata_tree_equal
1 f083a0855a4d 91217cebcd47 True False True
2 7c5df1363b5f 6c9335dafb99 True False True
3 0c15e53dbc4d 63da36742965 True False True
4 fc34826d508a 6dca34466b96 True False True
5 02ae094ad33d eb8d8891a7dd True False True
6 39f069874591 c2776faacd53 True False True
7 f8d00a008e01 c6129c96b0e5 True False True
8 b536e3083d2a 6ecdcaf54959 True False True
9 1836f0fe0c1f 578460fe1b19 True False True
10 0f83c64d964f 24663dcad321 True False True
11 bdbf71a903bf 3d3424d0a85a True True True
12 415260a57977 2c26d26d32c2 True True True
13 b2e4e16ea640 389c26c74078 True True True
14 dcc9e12942a2 2be5545c4044 True True True
counts 14 14
old_author_1 강상모 <sangmokang@valueconnect.kr>
new_author_1 sangmokang <10414767+sangmokang@users.noreply.github.com>
old_author_11 sangmokang <10414767+sangmokang@users.noreply.github.com>
new_author_11 sangmokang <10414767+sangmokang@users.noreply.github.com>
```
→ 해석: 14개 모두 메시지 본문과 지정 폴더 밖의 단계별 파일 내용이 같습니다. 작성자 이름과 메일은 1~10번째에서 바뀌었고 11~14번째는 같습니다. `True`는 비교 결과 동일, `False`는 다름입니다.

**결함 — 심각도: 높음. 원문 제목:** 첫 번째 해당 커밋의 `feat(codeitsearch): OOOsearch 인재 서치 파이프라인 신설`부터 열 번째 `fix(codeitsearch): codex 4차 — 3차 잔여 토큰 규칙이 정식 명칭까지 막던 회귀 수정`까지 작성자가 변경되었습니다. **원인:** 새 1~10번째 커밋의 작성자 메타데이터가 원래의 `강상모 <sangmokang@valueconnect.kr>` 대신 `sangmokang <10414767+sangmokang@users.noreply.github.com>`로 기록되었습니다. **사업 영향:** 변경 이력의 작성자 귀속과 감사 추적이 원본과 달라져, 요청한 1:1 보존 조건을 충족하지 못합니다.

### Q1 재현 사본 참조 전수

아래는 재현 후 사본의 참조 170개(브랜치 164개, 태그 6개)의 원문입니다. 실제 GitHub 전체 목록이 아닙니다.

```text
$ git -C remote-sim.git for-each-ref --format='%(objectname) %(refname)' refs/heads refs/tags
445373896f87e9a7a9c0c22654c4be49bd2f6cc7 refs/heads/claude/bistelience-5-position-recruiting-uluxyw
b786f2e6faf2c0d05d8f3e74acb66a80e33e4d4f refs/heads/claude/prd-requirements-research-2j3skm
f18779c71a572f8ece657c65eeaf41fb3f3b6cdf refs/heads/claude/repository-essential-topics-r7l6ru
727b6be07a232586a853722b1a2436b350a09105 refs/heads/claude/vercel-hobby-setup-j5a8wn
eac818488fb3ea77f39d5252485cecfb40b18f15 refs/heads/cursor/git-worktree-per-agent-ad31
c5d93e64884da88f7ee6843ccddbc8d8aaeccb0e refs/heads/deliver/checkpoint-gate
551929e556d7668e4e4aada117ec90e4e977c61f refs/heads/deliver/docs-contracts
afa7d627ba89623ad8e256e7b70e541446e6d978 refs/heads/deliver/docs-verdicts
da8203eba97343f7430720c24efbcf1ed21ec87d refs/heads/deliver/feature-sot-catalog
59274eb27e61f21b82c2d40e1f547da41c3002ac refs/heads/deliver/finding-runner
1f09603291740a5112539e5d07994213c882a758 refs/heads/docs/weekly-meeting-2026-09-14
2be5545c404478e6421aa37387e5b84422c75ab6 refs/heads/feat/codeitsearch-aisearch-module-v2
52285558809295b83c21928aa05e629606cbce20 refs/heads/hs-0401-storage-policy-contract-20260914
ff65a4dc8672285e75b5b9c57aef3b77f4dabeaa refs/heads/integration/invoice-local-ledger-20260905
7a2afd42b8bf9931150a01cbaf83c342e84ec186 refs/heads/integration/invoice-renderer-contract-20260905
f764a417ef4bd70d74e61228ee6561ee2a45fbfe refs/heads/main
3fc86ccddaed0015d84e0a1f3343b8b084ece39e refs/heads/split/p1-weekly-evidence-infra
922986cf15f6bf5483c403abb99ab967fd4aa08d refs/heads/split/p2-weekly-publication-hardening
4f50a571dc59048896f468d58ce6518f2521d61f refs/heads/split/p2b-sql-snapshot-anchor
eb5eda0e5bf96c972c1b83176e2db96372823f52 refs/heads/sync/task/ci-execution-proof-20260924
2a6aadf1937a13b34cf591163a3ed827adf352f0 refs/heads/sync/task/gate0-loop-proof-20260924
27882457be254178e6972e5e728fe809e67eae2a refs/heads/sync/task/hs-0101a-product-contracts-20260914-20260924
e190d60b324ecb8a83207c580471d8af30d8e5d9 refs/heads/sync/task/p13-patterns-scope-20260924
f6544c1dddfe42c3e1e5bf8560dedd158e3821ae refs/heads/task/admin-dashboard-phase-d
dbe349239b2afd0b4884b56091958bf3cce7046a refs/heads/task/admin-dashboard-position-cards-e1
5b6790da2426f8fa6b8bf840039418f5347f4456 refs/heads/task/admin-dashboard-shadow-ui
7daf31a1fa33597e90b082dd95471a9a692323a9 refs/heads/task/admin-weekly-dashboard-v6-goal-v2
53193499bc0e4a263e688ff2b84c9278777a7ff0 refs/heads/task/admin-weekly-dashboard-v6-p0-02-node-version-pin-a1
36b13a2c3d81e56d2e1e29fa71b72e9cf43d90ca refs/heads/task/admin-weekly-dashboard-v6-p0-02-node-version-pin-a2
dbb55566b9f656800892b7373678444641989432 refs/heads/task/admin-weekly-dashboard-v6-p0-02-node-version-pin-a3
ac26ece99e614d64dd69a4aae1c8ceb3617bf589 refs/heads/task/admin-weekly-dashboard-v6-p0-03-pnpm-version-pin-a1
55b71bb7ee8bf0b2877f040e57e92382fd45b6af refs/heads/task/admin-weekly-dashboard-v6-p0-03-pnpm-version-pin-a2
7e7fe3937c43a3abbcb4687c51ad85fb66eaab13 refs/heads/task/admin-weekly-dashboard-v6-p0-04-root-private-workspace-a1
a9a7f0a603a65baa67b70c94b49c88954abc005c refs/heads/task/admin-weekly-dashboard-v6-p0-04-root-private-workspace-a2
f91b59c7cd8e0c423f83225336ce61d46bb72597 refs/heads/task/admin-weekly-dashboard-v6-p0-04-root-private-workspace-audit-a3
a0c7f320ddfbf55a75130072f5c962420f23c35e refs/heads/task/admin-weekly-dashboard-v6-p0-04a-generated-artifact-ignore-a1
723ca6bea752f9a32b73f78bd7585d3c684b2bad refs/heads/task/admin-weekly-dashboard-v6-p0-04a-generated-artifact-ignore-a2
ecb0f7a7afc2dc9bde6bf3fdba9af709f8279d87 refs/heads/task/admin-weekly-dashboard-v6-p0-04a-generated-artifact-ignore-a3
b45afa58f9296dc4324481371b15b10dfce7233f refs/heads/task/admin-weekly-dashboard-v6-p0-04a-generated-artifact-ignore-a4
43f09018065f409f361aadb63aa44092cf90ddcc refs/heads/task/admin-weekly-dashboard-v6-p0-04a-generated-artifact-ignore-a5
9948669738ee8f22859795ab4821addafeb79b39 refs/heads/task/admin-weekly-dashboard-v6-phase0-plan-checker-hardening-a1
7c038bea1025937ff34b5161320d74e9468ac089 refs/heads/task/admin-weekly-dashboard-v6-phase0-plan-repair-a1
4cc9d4710872760ff79a05f54da7258659349c36 refs/heads/task/adr-decision-log
3d087878e771257454070a8898d77ac3b1ca8b49 refs/heads/task/adversarial-p0
7d53421dcb3ac95b59a6a91f7e297bb62b6ae021 refs/heads/task/allowlist-composite-line-guard
46c80c6d671a7c77c5db2688e6d180b30e9298e4 refs/heads/task/audit-workflow-20260907
91916f60fe058c76c3a77f29c9c3e7e1440b6ef3 refs/heads/task/checkout-v7-sha-pin-20260907
c18a2ba59569f84c8b1e64bf4a4a7271de09b567 refs/heads/task/ci-audit-closure-20260910
7dcba170afd5cc88657b68d4c5b050233ce0a002 refs/heads/task/ci-execution-proof
e52c803456cb9f8be1c438b78ed14f4d93be3493 refs/heads/task/ci-pipeline-review-doc
f6bdf2ca38dcc088a2ff4886cd46eee88e8e4c0f refs/heads/task/cleanroom-doc-rescue-dryrun
a3527a2836bf843a75fb494f00eefdff71385be7 refs/heads/task/codeaudit-wrap-2026-08-19
8f8477c05cd83ce1ff6696d71f1292fe11798f63 refs/heads/task/company-search-prompt-20260929
67b1e38d19d5dbbd510ab8ba3657eaec696bac29 refs/heads/task/cross-pc-handoff-20260922
a7a045334dc56f69163612ae2ecb09cdcc469773 refs/heads/task/docs-snapshot
b4fd4a803a716ccd55e60932e4abe6b190347b23 refs/heads/task/file-size-gate
040327574f05f4c85b1a5dcbd32ffc0822453230 refs/heads/task/gate0-large-blob-fix
9fced457b6c5cf11053e7f0e9b480c10d2a6671a refs/heads/task/gate0-loop-proof
996e0979a348466f762110defe3986171eb5bf29 refs/heads/task/gate0-reachable-large-blob-sigpipe
3ec842f7975a0de87fb17f155798e0338d884b09 refs/heads/task/gate0-unreachable-secret-scan
8a8dbc953144815ad3b0ea66f61798c3ae2017aa refs/heads/task/gha-book-eval-20260909
a9ff916da033bafec1a52d96ace487af965c794a refs/heads/task/history-scan-failclosed
9da86da719df62f24dcf5db9baeb83c218805e55 refs/heads/task/hook-enforcement
464220fb2d25193c626d3a8fb514661dab863d25 refs/heads/task/hs-0004-recovery-20260910
af3942a5fc79dfb11415dab65a293bc2574d9164 refs/heads/task/hs-0101a-product-contracts-20260914
0f46e711a52a427c3c8dfe2c2766547e1d28ef72 refs/heads/task/hs-0202-evidence-validation-20260914
381f1788a34e48b9bb700358f3419828c716303e refs/heads/task/hs-0203-evidence-coverage-20260914
58c71eb7f586dbed8f1716c35cbb90ac82284277 refs/heads/task/hs-0301-schema-20260917
7473ec8c343cb906b3f510c2d50f72dc8004cedd refs/heads/task/hs-0301-sqlite-schema-20260914
ab105a27a96ab2732fabf1b642935d3267708866 refs/heads/task/hs-0302-boundary-hardening-20260917
4650886194cc0d812f3d255a2dba540efc7ddc54 refs/heads/task/hs-0302-candidate-identity-20260914
d890872979bd760cc02f739626d0d6426a3a1d31 refs/heads/task/hs-0302-core-20260917
6df142c183eed0370bd7f5046a926415f553f55b refs/heads/task/hs-0302-r6-survivor-defenses-20260916
a5eed3b3f837241a5ac3a5a91fb39fff91556f50 refs/heads/task/hs-0302-storage-v2-20260917
773e795deaed9dea22e0640369aca18f9b49437a refs/heads/task/hs-0303a-encryption-contract-20260914
c7edd6403ba2845db1ceb5d469101934680a5175 refs/heads/task/hs-0402a-runner-boundary-20260914
10e9eec673f8391f1d9246963b46c0c5ca472572 refs/heads/task/hs-0501-aside-policy-20260914
840d12d17957747204d9897f3de9a9008c7ce4a6 refs/heads/task/hs-11-channel-order-20260914
e9e91e42384c1fdde53ab3ca6807510543e37556 refs/heads/task/hs-1103-linkedin-storage-contract-20260914
15534a11a221ebcd71a782e2778bb26bcf617f8b refs/heads/task/hs-1104a-rps-project-contract-20260914
bb311dcb2f958571e4901b4ddd4643bf3a47c98b refs/heads/task/hs-1104b-rps-resolution-20260914
1131294ccafc263c4302f5fb6740639d0d2ca23a refs/heads/task/hs-13-stack-20260910
c308eb086168b34811a9d78053785f4291b874d8 refs/heads/task/hs-cdp-handshake-proof
f99d06b4669c5b6b886b52be1a085a22d508a702 refs/heads/task/hs-cleanup-and-docs
387b25fa009c3d50445bff2a6ac8228e3379e882 refs/heads/task/hs-cross-pc-handoff-20260914
c9470a806629d54a081f173ee441f80ac583c012 refs/heads/task/hs-d1-permit
0516c0c84bcc32317d584f4cb5abaa144f7bf6ad refs/heads/task/hs-l1-malformed-url-fix
06110d9355ae352da58e4ee7e4e2551962cda7d4 refs/heads/task/hs-next-implementation-prompt-20260910
77b25c06e0c379d82e5b835b4cec26caa66736e1 refs/heads/task/hs-observe-url-crash
4e4fdf3f6e753ff359732d47e3aeabeccac47307 refs/heads/task/hs-prompts-20260915
443631e0e5447062b2f987b179d6a1dffdcad97b refs/heads/task/hs-resume-evidence-contract
d00d7a65f2fe74b96f154d82fe2d299845fa73dc refs/heads/task/hs-rps-before-rewrite-20260914
eb0b22523cef73a365270cb419a7a51133b84cff refs/heads/task/hs-supabase-storage-20260915
c1c191de65def47336ada4b84333cf1d647b78d2 refs/heads/task/hs0302-preflight-followup-20260917
478b8140480dd1b9261f72650886cef2f9046944 refs/heads/task/humansearch-d0-browser-contract
2d5280da6101b881531f2d8b508e5b5d9e7247b1 refs/heads/task/humansearch-g3-portal-constants
24146ae97d898449e28d32a63df32a1ba1124b96 refs/heads/task/invoice-defect-closure-20260905
1a33c2f22dcb4cef60a277969e8f94013b1263e1 refs/heads/task/issue71-minimal-20260922
7a8eebbfe8183943ee7105a03e9563a3fa7766d7 refs/heads/task/issue84-commit-guards-20260915
094d3be058d9ab98aaf9976114b534508bfea787 refs/heads/task/jd-connected-registration-20260922
a7549c49aaca12d87c762ff2c0ec133c31131e3c refs/heads/task/jd-skill-live-registration-20260923
ffdbee95f8321af3cbecb10eaa5db03beb40c16e refs/heads/task/jev-evidence-assessment-wu1
2210ca1feec6f0cad517a8df611204c7aca368b1 refs/heads/task/jev-evidence-assessment-wu1-split
37f7254744eeff98b4b02ac8ee2e0a4902061f30 refs/heads/task/jev-matching-prompt-20260923
6ce1e6aeffb92e035081a1743780591408a2cd0e refs/heads/task/jev-shadow-base-split
1b3dd6abd80ad612480c6030df325fa97900421d refs/heads/task/main-contamination-recovery-20260825T200952
975a33333a7d94b5164ad050fe6fb66f918a73f7 refs/heads/task/main-green-suppression-floor12
a60b417f8dc9ec8faf678d1a7b125fba3a923ef8 refs/heads/task/mutations-selfcontained
23389ba4ef543b1bce51500658f9b45474c13925 refs/heads/task/next-execution-prompt-20260910
903051ba46b0f672903a5f9a9adee47a3cd9ac02 refs/heads/task/p13-deletion-guard
5e7b0501b517eb9467cfabf1d6bfec54aca71cc2 refs/heads/task/p13-patterns-scope
a1433f0a092711777e3f4db896f954bfa36bfa70 refs/heads/task/p23-verify-recovery-20260910
7c50937af15e296fa20f046e49ffa50c38c373e8 refs/heads/task/p3-silent-failure-lint-v2
58bd2ed4668bd023a17c668eab45c36c4e8d175a refs/heads/task/pii-sot-exception-redo-20260915
16a6eeaf04d8235f6af31fe2f42adf3914d61fc7 refs/heads/task/pr29-history-scan-final-20260825
ae86e977a5b76091f9d5e2ea8a7fbd6fa9f88001 refs/heads/task/pr37-resolution-codex-20260910
013a552a74be3f7841fcb37020e00df42aa133fc refs/heads/task/pr37-resolution-fixes-20260910
12288d78b4825720290a5c83a4cf06c37978a2ca refs/heads/task/pr37-resolution-plan-snapshot-20260910
34aa2cbaed2530a3f33bc3d9b3e0911007b28cd0 refs/heads/task/production-first-sot-recovery-20260906
8d1417d5eb8f29f6e4514f95d97b2ce7901f1b94 refs/heads/task/production-walking-skeleton-20260904
8d6489027b9dfd8c19fa3110142314444b3ca385 refs/heads/task/recover-position-cards-goal-doc
fdac401be104bc5d9454401edf0477fb478636dc refs/heads/task/repository-data-protection-20260824
5488c37ae56c186df66898b4c01b5ad0922af8f9 refs/heads/task/repository-data-protection-followup-20260825
8332c8be25d9fd3707dbecb3bd0ac74fc9bc7dc6 refs/heads/task/retire-humansearch-l0-prompts
05f8bcf64eb8aeff429d5144e3bdc210abaa4cfe refs/heads/task/retro-20260910
db4832022bf2e0dcf2f1cbe26be9582e5b558eb7 refs/heads/task/review-gate-advisory
83fa18c92dc8e0bed816919edfa83745a81a9e0e refs/heads/task/rps-inmail-golden-20260922
98082972824ab7489629cf28a980702a3baca8cd refs/heads/task/saramin-registration-20260921
852ca2cebd0e1d3ebfaa9e8526cecc557c51a193 refs/heads/task/secret-allowlist-line-scope
852ca2cebd0e1d3ebfaa9e8526cecc557c51a193 refs/heads/task/secret-allowlist-rebased
46e20cca067dc1ee6d3cf5323a5eda60149adb8f refs/heads/task/secret-floor-12-policy-20260905
39c77c3d23a560f4933483ef8c5758396b0fc65d refs/heads/task/secret-session-patterns
8bb31ed912869275b17579b8b2d8042f47098cea refs/heads/task/secret-short-value-additive
6a2c28f9d3363828f3aa1b7a49b33fb702fd5a12 refs/heads/task/secret-webhook-vendor
e312a461e791e4d63255fdff79984b503169b816 refs/heads/task/size-and-ignore
0c68b6c18897249264113f131c83621814bdffa1 refs/heads/task/sot-outreach-sources
562bee8f0f5ca4da7c4aa8e408211f23833d2fea refs/heads/task/sot-outreach-sources-with-main-20260924
3ff974a1b6d6a9628805e10eb0991b8dc2d733df refs/heads/task/sot-report-delivery
5b1088a53ed679bd22aa19400191acfe3d96f792 refs/heads/task/sot-strict-contract-fix
143a79fbe597f9c069cc2bace688d546173df5b0 refs/heads/task/strict-workflow-sot-20260910
cd525ef3caf65c5cfe5315af0d6b4b105d6e76a5 refs/heads/task/suppressions-expiry-20260929
da5252488b5467cbf0ef091c7527a295092c7a44 refs/heads/task/task-done-ignored-artifact-gate
a9c9deede11116781eed909b4628334e8cfea343 refs/heads/task/verification-authority
b2b747f69024d10a0099cb31577ac7b8fc23d022 refs/heads/task/verify-ac-m
bc6541b5a6ded3a468392f43480d77f538fdf382 refs/heads/task/weekly-handoff-20260914
b61fec9545bd1996899011a7291e3d866b97cab5 refs/heads/task/weekly-ops-foundation
d0d1cf51e9618ee8069b982e4456e93953d9cc6b refs/heads/task/weekly-ops-outreach
ad91d536965e6ccb01364ce34b6ca908cf372f35 refs/heads/task/weekly-ops-skill
d594e36b114a9b4bf858ea1bd70b77fe834f84d8 refs/heads/task/weekly-ops-skill-stack-1
cd8d47d5f502142a068da8dd91a2346d1a88406a refs/heads/task/weekly-ops-skill-stack-2
5be9f389e19edee46f1463a445dfa3e27b25dee7 refs/heads/task/weekly-ops-skill-stack-3
90421be236d5a5eff18620a8aaddbf2e57986c60 refs/heads/task/work-unit-methodology
0b4dd2c57411a4f3eabc967fb27af071d54f2dfe refs/heads/task/work-unit-rebased
6e5e3cb50a4c57ef741ad22614429397ea36fb08 refs/heads/task/worktree-bootstrap-secret-patterns-20260825T220015
08e9d61eb79bddf78bbde4d4223026a42ea5f7bd refs/heads/task/wu-tdd-context-contract-20260910
d1b1ebed926424878161cd7a04c00c3878039e6a refs/heads/task/wu0a-ci-command-contract
d782079c3ede8effd09016b15ff48e2afbe5cf97 refs/heads/task/wu0a2-ci-static-context
1da7f828557e31f75b5b6d8fd6eeac8799a0172c refs/heads/task/wu0b-acceptance-output-integrity
cd797ce91d82c703865c893e49583ef81f34c419 refs/heads/task/wu3a-checkpoint-gate-20260825T200952
19a7773d62e54f9d849cc5688866c1017a64a66d refs/heads/task/wu3b-checkpoint-function-budget-20260825T212515
d3fd1294af196abc07c0625417b4e3920c647bfa refs/heads/task/wu3b-delivery-chain-20260827
c190c58fdeac3c93d0d81f8d3ba956900c4eea77 refs/heads/task/wu3c-checkpoint-independent-20260827
a32e6ac9c31e5c73fa08674e25591d297e997dc7 refs/heads/task/wu4a-finding-runner-20260825T200952
3094eefa646b102074dfb6401777afe450223e6c refs/heads/task/wu4a-finding-runner-original-20260825T200952
e7ac48d7fe4e83595be157d4a0aa1e6d670ffb3f refs/tags/archive/humansearch-g0-unreachable-secret-scan-20260825
80f9328f4e8ffbda36eaf71da686038b5c284930 refs/tags/archive/humansearch-g2-gates-20260825
43859ec0db337abd8cde90133f11292f34c29df3 refs/tags/archive/humansearch-plan-20260825
9652597611280e6cc99f3a046c7bf38850b13b90 refs/tags/backup-rescue-main-mixed-wip-20260901T211814
852ca2cebd0e1d3ebfaa9e8526cecc557c51a193 refs/tags/backup/secret-allowlist-preRebase-20260909
8bb31ed912869275b17579b8b2d8042f47098cea refs/tags/backup/secret-short-value-20260909
```
→ 해석: 재현 사본에서 검사한 참조의 범위를 누락 없이 적었습니다. 기존 브랜치는 없고 v2가 있으며, 실제 원격의 미조회 참조는 이 목록으로 배제할 수 없습니다.

````
