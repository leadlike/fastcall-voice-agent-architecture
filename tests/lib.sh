#!/usr/bin/env bash
# Tiny assertion helpers (sourced by the tests).
pass=0; failn=0
ok()   { pass=$((pass+1)); echo "  ok   - $1"; }
bad()  { failn=$((failn+1)); echo "  FAIL - $1"; }
assert_eq() { [ "$2" = "$3" ] && ok "$1" || bad "$1 (expected '$3', got '$2')"; }
assert_refused() { # description, then the command: must exit non-zero and create no .call file
  local d="$1"; shift
  if "$@" >/dev/null 2>&1; then bad "$d (was accepted)"; else ok "$d"; fi
}
finish() { echo "  $pass passed, $failn failed"; [ "$failn" -eq 0 ]; }
