# Architecture: Asterisk front, ElevenLabs bridge, Gemini QA loop

## 1. End-to-end flow

```mermaid
flowchart LR
    subgraph Origination
        CLI["fastcall-call.sh<br/>E.164, task, intro,<br/>GENDER M/F/U, CALL_CONTEXT"]
    end
    subgraph Asterisk["Asterisk 20 (your server)"]
        SPOOL[".call file<br/>/var/spool/asterisk/outgoing"]
        OPT["[outbound-ai-optimizer]"]
        MIX["MixMonitor<br/>whole call → wav"]
        AMD{"AMD()"}
        VM["Playback voicemail.wav<br/>or hang up"]
        INTRO["Playback intro<br/>chosen by GENDER"]
        PRE["[fastcall-pre-dial]<br/>X-Task, X-Interlocutor-Gender,<br/>X-Call-Context"]
        HOOK["hangup handler<br/>[fastcall-posthook]"]
    end
    PSTN(("SIP trunk / PSTN<br/>callee"))
    subgraph EL["ElevenLabs Conversational AI"]
        AGENT["Agent<br/>{{sip_task}} {{sip_interlocutor_gender}}<br/>{{sip_call_context}}"]
        TTS["TTS, cloned voice"]
    end
    subgraph QA["Closed QA loop"]
        POST["post-call.sh<br/>wav → mp3"]
        GQA["Gemini QA<br/>transcript, score, issues"]
        DB[("SQLite<br/>calls / prompt_versions")]
        IMP["improve-prompt.py<br/>Gemini rewrite + guardrails"]
    end

    CLI --> SPOOL --> PSTN
    PSTN -- answered --> OPT --> MIX --> AMD
    AMD -- MACHINE --> VM
    AMD -- "HUMAN / NOTSURE" --> INTRO --> PRE --> AGENT
    AGENT <--> TTS
    AGENT <-. "RTP audio" .-> PSTN
    OPT -.-> HOOK --> POST --> GQA --> DB --> IMP
    IMP -- "PATCH prompt (opt-in --auto-deploy)" --> AGENT
```

## 2. Call sequence

```mermaid
sequenceDiagram
    autonumber
    participant O as fastcall-call.sh
    participant A as Asterisk
    participant C as Callee (PSTN)
    participant E as ElevenLabs agent
    participant G as Gemini
    O->>A: .call file (Setvar GENDER, CALL_CONTEXT, TASK)
    A->>C: INVITE via SIP trunk
    C-->>A: 200 OK (answered)
    A->>A: MixMonitor start, hangup handler armed
    A->>A: AMD() on the first seconds of audio
    alt MACHINE
        A->>C: voicemail.wav (optional) and hang up. AI never contacted
    else HUMAN
        A->>C: intro_*.wav in the cloned voice (0 AI cost)
        A->>E: INVITE + X-Task / X-Interlocutor-Gender / X-Call-Context
        E-->>C: conversation (bridged media through Asterisk)
    end
    C-->>A: hang up
    A->>A: post-call.sh (background): wav → mp3
    A->>G: audio + context (gender, tone) → strict JSON
    G-->>A: transcript, qa_score, qa_issues
    A->>A: INSERT INTO calls (prompt_version, gender, call_context)
```

## 3. Engineering choices

### 3.1 "Zero-waste AI": Asterisk in front of the agent
The voice agent is the expensive part (STT + LLM + TTS billed per minute). Asterisk handles everything that does not need
intelligence: dialing, ringing, busy, no answer, **answering machines** (`AMD()`), and the **greeting**, which is a local
wav in the cloned voice. ElevenLabs is dialed only when a human is on the line, and only after the intro.

AI minutes saved per answered call:

```
saved = m·t_machine + (1−m)·t_intro
        ───────────────────────────────────────────────
        m·t_machine + (1−m)·(t_intro + t_conversation)
```
with `m` = share of answered calls that reach a machine, `t_machine` = time a naive agent spends on a voicemail
(greeting + message, often until a 30–60 s silence timeout), `t_intro` ≈ 3 s.

| Scenario | m | t_machine | t_conversation | AI minutes saved |
|---|---|---|---|---|
| Few voicemails | 20 % | 30 s | 90 s | ≈ 10 % |
| Typical confirmation campaign | 50 % | 45 s | 60 s | ≈ 44 % |
| High voicemail rate (callbacks, evening) | 75 % | 60 s | 60 s | ≈ 75 % |
| Mostly voicemail, short conversations | 85 % | 60 s | 45 s | ≈ 88 % |

So the **70–85 %** figure holds for campaigns with a high voicemail rate (75 % and more of answered calls reaching a machine).
With mostly human pick-ups it is closer to 10–45 %. Measure your own `m` from the `amd_status` column of the `calls`
table. AMD also has false positives and negatives: tune `asterisk/amd.conf` and check the `amd_routing` QA issues.

### 3.2 Hebrew grammatical gender (M / F / U)
In Hebrew, 2nd-person verbs, adjectives and pronouns are gendered ("אתה יכול" vs "את יכולה", *itcha* vs *itach*).
A wrong form sounds rude or foreign, so gender is a first-class call parameter:
- **Asterisk** picks the recording: `casual` + M → `intro_casual_m`, F → `intro_casual_f`, U → `intro_neutral`. A
  safety net in the dialplan never plays a recording addressed to the wrong gender.
- **SIP header** `X-Interlocutor-Gender` becomes `{{sip_interlocutor_gender}}` in the agent prompt
  (ElevenLabs maps `X-Foo-Bar` to `{{sip_foo_bar}}`).
- **Prompt rule**: masculine if M, feminine if F; if U, infer from the first reply (self-referring verb endings
  "אני מדברת", the name, the voice) and speak only in neutral first-person / impersonal forms until certain.
- **QA**: every agreement error is a `gender_agreement` issue with at least a 15-point penalty.
- **TTS**: nikud on the gendered words in the recordings forces the right pronunciation.

### 3.3 Tone and prosody by context
`CALL_CONTEXT` (`business`, `personal`, `medical`, `care_insurance`, `appointment`) travels as `X-Call-Context` →
`{{sip_call_context}}`. The prompt maps it to word choice, sentence length and energy (jovial/dynamic, familiar with
light slang, slow and tired, slow and dictated, neutral). The TTS has no "speak slower" switch per turn, so the
pace is driven by **text**: in `medical` and `care_insurance` the agent writes short sentences separated by commas,
periods and dashes (—), which makes the voice engine pause. Voice settings stay balanced (stability ≈ 0.45,
similarity ≈ 0.75, speed 1.0) so the clone keeps its timbre at both ends of the range. QA reports `tone_mismatch`
from the audio, not only from the text.

### 3.4 Closed QA loop
1. **Record everything**: `MixMonitor` starts at answer, so the audit hears AMD, intro and AI together.
2. **Audit**: `post_call_qa.py` sends the mp3 plus the call context (task, AMD result, intro text, gender, tone) to
   Gemini with a `responseSchema`: timed transcript, `qa_score` 0–100, typed issues (`re_introduction`, `latency`,
   `gender_agreement`, `tone_mismatch`, `amd_routing`, `hallucination`, ...).
3. **Store**: one row per call in SQLite with the prompt version that was live.
4. **Improve**: `improve-prompt.py` takes the last N calls under a score threshold, asks Gemini for recurring failure
   patterns and a full rewrite, then applies **guardrails** (all `{{placeholders}}` kept, required snippets kept,
   AI-disclosure rule kept, size 0.6x–3x) and saves `vN` with a diff. It goes live only with `--auto-deploy` or
   `--deploy vN`; `--rollback vN` restores any earlier version.

```mermaid
flowchart TD
    A[Calls with qa_score below threshold] --> B[Gemini: failure patterns + rewrite]
    B --> C{Guardrails}
    C -- fail --> D[Rejected, logged]
    C -- pass --> E[prompt_versions vN + diff]
    E -- "--deploy vN / --auto-deploy" --> F[PATCH ElevenLabs agent]
    F --> G[New calls tagged vN]
    G --> A
```

## 4. Data model
`db/schema.sql`: `prompt_versions(version, created_at, system_prompt, change_reason, is_active)` and
`calls(id, created_at, callee, task, amd_status, duration_sec, audio_path, transcript, qa_score, qa_issues, prompt_version,
gender, call_context)`. A D1 sync (`scripts/sync-d1.py`) is optional. Transcripts may hold personal data: keep the
database on your server unless you have a reason to copy it.

## 5. Safety rails in the reference build
- Destination allow-list in `fastcall-call.sh` (`ALLOWED_DESTINATIONS`, exact E.164 numbers, deny by default; the country filter alone is not authorization), strict argument validation before the `.call` file is written, hard 15-minute cap per call (`TIMEOUT(absolute)`).
- Unknown SIP traffic from the provider or the agent lands in contexts that hang up.
- The agent never claims to be human when sincerely asked; service calls only (confirmations, requests), no sales.
- Check the rules for automated and AI-voiced calls in your country before calling people.
