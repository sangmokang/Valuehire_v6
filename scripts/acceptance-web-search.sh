#!/usr/bin/env bash
# acceptance-web-search.sh — 제품 검색 증분 테스트 게이트 (엔진 search_service + apps/web).
# 엔진: 전체 pytest 실제 실행(통합은 전용 DSN이 없으면 설계대로 skip) + ruff.
# 웹: 계약 테스트(vitest) + 타입체크 + 프로덕션 빌드.
# 수집 수·통과 수는 게이트가 직접 센다 — 시험 0건은 합격이 아니다 (P20).
# exit 0 = 전부 합격 | 1 = 검사 불합격 | 2 = 실행 불가 (fail-closed)
set -euo pipefail

unset GIT_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_WORK_TREE GIT_COMMON_DIR
unset GIT_ALTERNATE_OBJECT_DIRECTORIES

REPO=$(git rev-parse --show-toplevel) || {
  echo "FAIL: repository root unavailable"
  exit 2
}
ENGINE="$REPO/vc-talent-engine"
WEB="$REPO/apps/web"

for required in "$ENGINE/pyproject.toml" "$ENGINE/uv.lock" "$ENGINE/.python-version" \
  "$WEB/package.json" "$WEB/package-lock.json" "$WEB/lib/search-contract.ts"; do
  if [ ! -e "$required" ]; then
    echo "FAIL: missing $required"
    exit 1
  fi
done
command -v uv >/dev/null 2>&1 || { echo "FAIL: uv unavailable"; exit 2; }
command -v npm >/dev/null 2>&1 || { echo "FAIL: npm unavailable"; exit 2; }

# 러너는 출력을 파이프로 받으면서도 색을 강제한다(CI 환경). ANSI 코드가 남은 채로
# 통과 수를 세면 "31 passed"를 놓치므로 추출 전에 제거한다.
strip_ansi() {
  LC_ALL=C sed $'s/\x1b\\[[0-9;]*m//g'
}

checked=0
fail=0
record() {
  local ok="$1" desc="$2" detail="$3"
  checked=$((checked + 1))
  if [ "$ok" -eq 0 ]; then
    printf 'PASS: %s — %s\n' "$desc" "$detail"
  else
    printf 'FAIL: %s — %s\n' "$desc" "$detail"
    fail=1
  fi
}

if ! (cd "$ENGINE" && uv sync --locked >/dev/null 2>&1); then
  echo "FAIL: engine environment sync"
  exit 2
fi

collect_out=$(cd "$ENGINE" && uv run --no-sync pytest --collect-only -q tests 2>&1) || {
  printf '%s\n' "$collect_out" | tail -20
  echo "FAIL: pytest collection error"
  exit 1
}
collected=$(printf '%s\n' "$collect_out" | strip_ansi | awk '/::/ { n++ } END { print n + 0 }')
if [ "$collected" -lt 1 ]; then
  printf '%s\n' "$collect_out" | tail -20
  echo "FAIL: collected 0 tests"
  exit 1
fi

pytest_rc=0
pytest_out=$(cd "$ENGINE" && uv run --no-sync pytest -q tests 2>&1) || pytest_rc=$?
engine_passed=$(printf '%s\n' "$pytest_out" | strip_ansi | awk 'match($0, /[0-9]+ passed/) { n = substr($0, RSTART, RLENGTH); sub(/ passed/, "", n); last = n } END { print last }')
if [ "$pytest_rc" -ne 0 ] || [ -z "$engine_passed" ] || [ "$engine_passed" -lt 1 ]; then
  printf '%s\n' "$pytest_out" | tail -20
  record 1 "engine pytest" "exit=$pytest_rc passed=${engine_passed:-none}"
else
  record 0 "engine pytest" "$engine_passed passed (collected $collected)"
fi

ruff_rc=0
ruff_out=$(cd "$ENGINE" && uv run --no-sync ruff check . 2>&1) || ruff_rc=$?
if [ "$ruff_rc" -ne 0 ]; then
  printf '%s\n' "$ruff_out" | tail -20
  record 1 "engine ruff" "exit=$ruff_rc"
else
  record 0 "engine ruff" "clean"
fi

if ! (cd "$WEB" && npm ci --no-audit --no-fund >/dev/null 2>&1); then
  echo "FAIL: web npm ci"
  exit 2
fi

vitest_rc=0
vitest_out=$(cd "$WEB" && npm test 2>&1) || vitest_rc=$?
web_passed=$(printf '%s\n' "$vitest_out" | strip_ansi | sed -n 's/.*Tests[^0-9]*\([0-9][0-9]*\) passed.*/\1/p' | tail -1)
if [ "$vitest_rc" -ne 0 ] || [ -z "$web_passed" ] || [ "$web_passed" -lt 1 ]; then
  printf '%s\n' "$vitest_out" | tail -20
  record 1 "web contract tests" "exit=$vitest_rc passed=${web_passed:-none}"
else
  record 0 "web contract tests" "$web_passed passed"
fi

tsc_rc=0
tsc_out=$(cd "$WEB" && npm run typecheck 2>&1) || tsc_rc=$?
if [ "$tsc_rc" -ne 0 ]; then
  printf '%s\n' "$tsc_out" | tail -20
  record 1 "web typecheck" "exit=$tsc_rc"
else
  record 0 "web typecheck" "clean"
fi

build_rc=0
build_out=$(cd "$WEB" && npm run build 2>&1) || build_rc=$?
if [ "$build_rc" -ne 0 ]; then
  printf '%s\n' "$build_out" | tail -20
  record 1 "web build" "exit=$build_rc"
else
  record 0 "web build" "production build ok"
fi

printf 'CHECKED: %d\n' "$checked"
if [ "$fail" -eq 0 ]; then
  echo "VERDICT: PASS"
else
  echo "VERDICT: FAIL"
fi
exit "$fail"
