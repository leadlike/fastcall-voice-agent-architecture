#!/usr/bin/env bash
# Run every test: tests/run.sh   (bash only, no extra dependency)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
fail=0
for t in tests/test_*.sh; do
  echo "== $t"
  bash "$t" || fail=1
done
python3 -I -m py_compile scripts/*.py && echo "py_compile: ok" || fail=1
[ "$fail" -eq 0 ] && echo "ALL TESTS PASSED" || { echo "TESTS FAILED"; exit 1; }
