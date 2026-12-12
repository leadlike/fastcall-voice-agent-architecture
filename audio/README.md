# Pre-recorded intros

Asterisk plays these **before** the AI is bridged, so the first seconds of every call cost nothing.
Generate them with your cloned voice (ElevenLabs TTS, e.g. `eleven_v3`), then convert to Asterisk native format
(8 kHz, mono, 16-bit PCM) with `scripts/convert-audio.sh input.mp3 intro_pro` → `/var/lib/asterisk/sounds/custom/`.
Audio files are git-ignored.

| File | Hebrew text (example) | When |
|---|---|---|
| intro_pro | שלום, מדבר ג'ון דו, אשמח לקבוע פגישה. | default, gender-neutral |
| intro_tor | שלום, מדבר ג'ון דו, אני מעוניין לקבוע תור בבקשה. | medical, gender-neutral |
| intro_casual_m | היי, מה קורה? מדבר ג'ון, רציתי לקבוע אִתְּךָ פגישה. | casual, man (*itcha*) |
| intro_casual_f | היי, מה קורה? מדבר ג'ון, רציתי לקבוע אִתָּךְ פגישה. | casual, woman (*itach*) |
| intro_neutral | היי, מה קורה? מדבר ג'ון. | casual, gender unknown |
| intro_short | היי, מה קורה? זה ג'ון, יש לך רגע? | casual short, man only |
| voicemail | שלום, מדבר ג'ון דו. התקשרתי כדי לקבוע פגישה, אשמח שתחזרו אליי למספר הזה. תודה ויום טוב. | AMD = MACHINE |

Tip: write the nikud (vowel points) on gendered words (אִתְּךָ / אִתָּךְ): unvocalized "איתך" is ambiguous and the TTS
will pick one gender at random.
