#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 1
. tests/lib.sh
S="$PWD/scripts/fastcall-call.sh"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
export FASTCALL_SPOOL="$tmp/spool" FASTCALL_HOME="$tmp/home"
mkdir -p "$FASTCALL_SPOOL/outgoing" "$FASTCALL_HOME"
count() { find "$FASTCALL_SPOOL/outgoing" -name '*.call' | wc -l | tr -d ' '; }
run() { ALLOWED_DESTINATIONS="${ALLOWED:-+15550100001}" bash "$S" "$@"; }

# Accepted path
run +15550100001 "Book a dentist appointment" custom/intro_pro yes no F appointment >/dev/null 2>&1
assert_eq "authorized destination queues one call" "$(count)" "1"
f="$(find "$FASTCALL_SPOOL/outgoing" -name '*.call')"
assert_eq "TASK line is intact" "$(grep -c '^Setvar: TASK=Book a dentist appointment$' "$f")" "1"
assert_eq "exactly 7 Setvar lines" "$(grep -c '^Setvar: ' "$f")" "7"

rm -f "$FASTCALL_SPOOL"/outgoing/*
# Authorization
assert_refused "destination not in allow-list is refused" run +15550100002 "x"
assert_refused "empty allow-list refuses everything" env ALLOWED_DESTINATIONS= bash "$S" +15550100001 "x"
assert_refused "country prefix alone is not authorization" run +33123456789 "x"
ALLOWED="+15550100001,+33123456789" run +33123456789 "x" >/dev/null 2>&1 && ok "comma-separated allow-list works" || bad "comma-separated allow-list"
rm -f "$FASTCALL_SPOOL"/outgoing/*

# Injection into the .call file
assert_refused "newline in task is refused"   run +15550100001 $'Test\nSetvar: GENDER=M'
assert_refused "CR in task is refused"        run +15550100001 $'Test\rSetvar: GENDER=M'
assert_refused "newline in intro is refused"  run +15550100001 "x" $'custom/intro_pro\nContext: evil'
assert_refused "path traversal in intro is refused" run +15550100001 "x" ../../etc/passwd
assert_refused "newline in callee is refused" run $'+15550100001\nSetvar: A=B' "x"
assert_refused "bad GENDER refused"           run +15550100001 "x" custom/intro_pro yes no X
assert_refused "bad CALL_CONTEXT refused"     run +15550100001 "x" custom/intro_pro yes no U evil
assert_refused "task over 500 bytes refused"  run +15550100001 "$(head -c 501 /dev/zero | tr '\0' a)"
assert_eq "no .call file was written by any refused request" "$(count)" "0"
assert_eq "no temp file left behind" "$(find "$FASTCALL_SPOOL/tmp" -type f 2>/dev/null | wc -l | tr -d ' ')" "0"

# Non-ASCII task text (Hebrew/French) stays allowed
run +15550100001 "Prendre rendez-vous — שלום" >/dev/null 2>&1 && ok "UTF-8 task accepted" || bad "UTF-8 task"
finish
