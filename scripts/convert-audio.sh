#!/usr/bin/env bash
# Convert ElevenLabs audio (mp3/wav, any rate) to Asterisk native: 8 kHz, mono, 16-bit PCM WAV.
# Usage: convert-audio.sh input.mp3 intro   -> /var/lib/asterisk/sounds/custom/intro.wav
set -euo pipefail
in="$1"; name="$2"; out="/var/lib/asterisk/sounds/custom/${name}.wav"
sudo mkdir -p /var/lib/asterisk/sounds/custom
ffmpeg -hide_banner -loglevel error -y -i "$in" -ar 8000 -ac 1 -sample_fmt s16 -c:a pcm_s16le "/tmp/${name}.wav"
sudo mv "/tmp/${name}.wav" "$out"
sudo chown asterisk:asterisk "$out"
soxi "$out" 2>/dev/null | grep -E 'Sample Rate|Channels|Precision|Duration' || true
