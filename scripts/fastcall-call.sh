#!/usr/bin/env bash
# Originate one FastCall: Asterisk dials the callee via Telnyx; ElevenLabs is bridged only if AMD says HUMAN.
# Usage: sudo fastcall-call.sh <CALLEE_E164> "Test call" [INTRO_FILE=custom/intro_pro|casual] [USE_AMD=yes|no] [LEAVE_VM=yes|no] [GENDER=M|F|U] [CALL_CONTEXT=appointment|business|personal|medical|care_insurance]
#   GENDER: M -> masculine Hebrew, F -> feminine, U (default) -> neutral intro, agent detects the gender itself
# Safety: the callee must be listed in ALLOWED_DESTINATIONS (/opt/fastcall/.env); every argument is validated
# before it is written into the .call file, so a value can never add or change a line of that file.
set -euo pipefail
export LC_ALL=C
refuse() { echo "Refused: $*" >&2; exit 1; }

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FASTCALL_HOME="${FASTCALL_HOME:-/opt/fastcall}"
SPOOL="${FASTCALL_SPOOL:-/var/spool/asterisk}"
if [ -f "$here/load-env.sh" ]; then . "$here/load-env.sh"; else . "$FASTCALL_HOME/bin/load-env.sh"; fi
load_env "$FASTCALL_HOME/.env"

callee="${1:?E.164 number required, e.g. +15550100001}"
task="${2:-Test call}"
intro="${3:-custom/intro_pro}"
use_amd="${4:-yes}"
leave_vm="${5:-no}"
gender="$(printf %s "${6:-U}" | tr a-z A-Z)"
call_context="${7:-appointment}"

# No control character (newline, CR, tab, NUL...) in any argument: a .call file is parsed line by line.
for v in "$callee" "$task" "$intro" "$use_amd" "$leave_vm" "$gender" "$call_context"; do
  [[ "$v" != *[[:cntrl:]]* ]] || refuse "control characters are not allowed in arguments"
done
[ "${#task}" -le 500 ] || refuse "task longer than 500 bytes"
[[ "$intro" =~ ^(casual|[a-z0-9_]+(/[a-z0-9_]+)*)$ ]] || refuse "INTRO_FILE must be 'casual' or a path like custom/intro_pro"
[[ "$use_amd" =~ ^(yes|no)$ ]] || refuse "USE_AMD must be yes or no"
[[ "$leave_vm" =~ ^(yes|no)$ ]] || refuse "LEAVE_VM must be yes or no"
[[ "$gender" =~ ^[MFU]$ ]] || refuse "GENDER must be M, F or U"
[[ "$call_context" =~ ^(business|personal|medical|care_insurance|appointment)$ ]] || refuse "CALL_CONTEXT must be one of business, personal, medical, care_insurance, appointment"
[[ "$callee" =~ ^\+[1-9][0-9]{7,14}$ ]] || refuse "callee must be an E.164 number"

# Authorization = explicit allow-list (a country filter says where, not who). Empty list = deny everything.
read -ra _allowed <<< "$(printf %s "${ALLOWED_DESTINATIONS:-}" | tr ',\t\n' '   ')"
[ "${#_allowed[@]}" -gt 0 ] || refuse "ALLOWED_DESTINATIONS is empty: no destination is authorized"
_ok=no
for n in "${_allowed[@]}"; do [ "$n" = "$callee" ] && _ok=yes; done
[ "$_ok" = yes ] || refuse "destination is not in ALLOWED_DESTINATIONS"

id="fastcall-$(date +%s)"
mkdir -p "$SPOOL/tmp"
tmp="$SPOOL/tmp/${id}.call"   # same filesystem as outgoing/ -> atomic mv
cat > "$tmp" <<CALL
Channel: PJSIP/${callee}@telnyx
CallerID: "<CALLER_NAME>" <<YOUR_PHONE_E164>>
MaxRetries: 0
WaitTime: 40
Context: outbound-ai-optimizer
Extension: s
Priority: 1
Setvar: CALLEE=${callee}
Setvar: TASK=${task}
Setvar: INTRO_FILE=${intro}
Setvar: USE_AMD=${use_amd}
Setvar: LEAVE_VM=${leave_vm}
Setvar: GENDER=${gender}
Setvar: CALL_CONTEXT=${call_context}
Archive: yes
CALL
[ -n "${FASTCALL_SPOOL:-}" ] || chown asterisk:asterisk "$tmp"
mv "$tmp" "$SPOOL/outgoing/"
echo "Queued ${id} -> ${callee} (gender ${gender}, context ${call_context}, intro ${intro})"
echo "Watch: sudo asterisk -rvvv | grep -E 'AMD|FastCall|Dial|elevenlabs|Hangup'"
