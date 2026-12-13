#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 1
. tests/lib.sh
. scripts/load-env.sh

# 1. The shipped example loads literally and yields the expected values.
( unset CALLER_NAME PHONE_E164 AGENT_REQUIRED_SNIPPETS ALLOWED_DESTINATIONS SERVER_IP
  load_env .env.example
  assert_eq "CALLER_NAME with a space is kept whole" "$CALLER_NAME" "John Doe"
  assert_eq "no inline comment leaks into AGENT_REQUIRED_SNIPPETS" "$AGENT_REQUIRED_SNIPPETS" "John Doe"
  assert_eq "PHONE_E164 is a plain E.164 value" "$PHONE_E164" "+15550100000"
  [[ "$SERVER_IP" != *'<'* ]] && ok "no <placeholder> left in SERVER_IP" || bad "placeholder in SERVER_IP"
  finish ) || exit 1

# 2. Hostile values are data, not code.
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/e" <<'ENV'
# comment
A=hello world
B="quoted value"
C='single'
D=$(touch PWNED_1)
E=`touch PWNED_2`
F=x; touch PWNED_3
G=<angle>
this is not an assignment
H=with=equals
ENV
( cd "$tmp"; unset A B C D E F G H
  load_env "$tmp/e" 2>/dev/null
  assert_eq "spaces" "$A" "hello world"
  assert_eq "double quotes stripped" "$B" "quoted value"
  assert_eq "single quotes stripped" "$C" "single"
  assert_eq '$() not executed' "$D" '$(touch PWNED_1)'
  assert_eq "backticks not executed" "$E" '`touch PWNED_2`'
  assert_eq "; not a command separator" "$F" "x; touch PWNED_3"
  assert_eq "<angle> kept" "$G" "<angle>"
  assert_eq "value containing =" "$H" "with=equals"
  [ -z "$(find "$tmp" -name "PWNED*")" ] && ok "no command was executed" || bad "a command was executed"
  finish ) || exit 1

# 3. Existing environment wins (same rule as the Python loader).
( export A=from_env; load_env "$tmp/e" 2>/dev/null; assert_eq "environment not overridden" "$A" "from_env"; finish ) || exit 1
