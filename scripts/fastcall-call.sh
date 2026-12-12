#!/usr/bin/env bash
# Originate one FastCall: Asterisk dials the callee via Telnyx; ElevenLabs is bridged only if AMD says HUMAN.
# Usage: sudo fastcall-call.sh <CALLEE_E164> "Test call" [INTRO_FILE=custom/intro_pro|casual] [USE_AMD=yes|no] [LEAVE_VM=yes|no] [GENDER=M|F|U] [CALL_CONTEXT=appointment|business|personal|medical|care_insurance]
#   GENDER: M -> masculine Hebrew, F -> feminine, U (default) -> neutral intro, agent detects the gender itself
set -euo pipefail
callee="${1:?E.164 number required, e.g. <CALLEE_E164>}"
task="${2:-Test call}"
intro="${3:-custom/intro_pro}"
use_amd="${4:-yes}"
leave_vm="${5:-no}"
gender="$(printf %s "${6:-U}" | tr a-z A-Z)"
[[ "$gender" =~ ^[MFU]$ ]] || { echo "Refused: GENDER must be M, F or U"; exit 1; }
call_context="${7:-appointment}"
[[ "$call_context" =~ ^(business|personal|medical|care_insurance|appointment)$ ]] || { echo "Refused: CALL_CONTEXT must be one of business, personal, medical, care_insurance, appointment"; exit 1; }
[[ "$callee" =~ ^\+(972|33)[0-9]{8,10}$ ]] || { echo "Refused: only +972 / +33 E.164 numbers"; exit 1; }
id="fastcall-$(date +%s)"
mkdir -p /var/spool/asterisk/tmp
tmp="/var/spool/asterisk/tmp/${id}.call"   # same filesystem as outgoing/ -> atomic mv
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
chown asterisk:asterisk "$tmp"
mv "$tmp" /var/spool/asterisk/outgoing/
echo "Queued ${id} -> ${callee} (gender ${gender}, context ${call_context}, intro ${intro})"
echo "Watch: sudo asterisk -rvvv | grep -E 'AMD|FastCall|Dial|elevenlabs|Hangup'"
