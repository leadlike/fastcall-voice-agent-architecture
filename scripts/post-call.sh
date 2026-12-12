#!/usr/bin/env bash
# FastCall post-call pipeline. Launched in background by the Asterisk hangup handler [fastcall-posthook]:
#   post-call.sh <REC> <b64 callee> <b64 task> <AMDSTATUS|SKIPPED> <INTRO_FILE> <GENDER M|F|U> <CALL_CONTEXT>
# 1) waits for MixMonitor to close the .wav  2) converts to .mp3  3) optional copy to Google Drive
# 4) Gemini QA + transcript -> SQLite (post_call_qa.py)
set -uo pipefail
HOME_DIR=/opt/fastcall
set -a; [ -f "$HOME_DIR/.env" ] && . "$HOME_DIR/.env"; set +a
exec >>"$HOME_DIR/data/post-call.log" 2>&1

REC="${1:?REC name required}"
CALLEE=$(printf %s "${2:-}" | base64 -d 2>/dev/null || true)
TASK=$(printf %s "${3:-}" | base64 -d 2>/dev/null || true)
AMD="${4:-SKIPPED}"; INTRO="${5:-}"; GENDER="${6:-U}"; CTX="${7:-appointment}"
WAV="/var/spool/asterisk/monitor/${REC}.wav"
MP3="$HOME_DIR/recordings/${REC}.mp3"
echo "$(date -Is) [$REC] start callee=$CALLEE amd=$AMD intro=$INTRO gender=$GENDER context=$CTX"

# MixMonitor closes the file after the channel is gone: wait until size is stable (max 60 s)
last=-1
for _ in $(seq 1 30); do
  sleep 2
  [ -f "$WAV" ] || continue
  size=$(stat -c %s "$WAV"); [ "$size" = "$last" ] && break; last=$size
done
[ -s "$WAV" ] || { echo "$(date -Is) [$REC] no recording, abort"; exit 0; }

ffmpeg -nostdin -loglevel error -y -i "$WAV" -ac 1 -ar 16000 -codec:a libmp3lame -b:a 32k "$MP3" \
  || { echo "$(date -Is) [$REC] ffmpeg failed"; exit 1; }
[ "${DELETE_WAV_AFTER_MP3:-no}" = "yes" ] && rm -f "$WAV"

# Optional Google Drive: a locally synced folder (GDRIVE_DIR) or an rclone remote (RCLONE_REMOTE=gdrive:FastCall)
if [ -n "${GDRIVE_DIR:-}" ] && [ -d "$GDRIVE_DIR" ]; then cp "$MP3" "$GDRIVE_DIR/"; fi
if [ -n "${RCLONE_REMOTE:-}" ] && command -v rclone >/dev/null; then rclone copy "$MP3" "$RCLONE_REMOTE" || true; fi

python3 "$HOME_DIR/bin/post_call_qa.py" --mp3 "$MP3" --callee "$CALLEE" --task "$TASK" --amd "$AMD" --intro "$INTRO" --gender "$GENDER" --context "$CTX"
echo "$(date -Is) [$REC] done (exit $?)"
