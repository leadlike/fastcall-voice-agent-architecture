# FastCall voice agent architecture

**Asterisk + ElevenLabs Conversational AI + Gemini QA loop.** A hybrid phone-calling stack where a classic PBX does
everything that needs no intelligence (dialing, answering-machine detection, the greeting) and a voice AI agent is
bridged in only when a human is on the line. Every call is then recorded, transcribed and scored by Gemini,
and the scores drive a guarded, versioned rewrite of the agent's system prompt.

Built for service calls in Hebrew, French and English (appointment booking, confirmations, administrative requests),
so it also handles Hebrew grammatical gender and adapts the agent's tone and pace to the call context.

```mermaid
flowchart LR
    A["fastcall-call.sh"] --> B["Asterisk<br/>(SIP trunk)"]
    B --> C{"AMD"}
    C -- machine --> D["voicemail.wav / hang up<br/>0 AI cost"]
    C -- human --> E["local intro wav<br/>by gender"]
    E --> F["SIP bridge → ElevenLabs agent<br/>X-Task, X-Interlocutor-Gender, X-Call-Context"]
    B -. MixMonitor .-> G["post-call.sh"]
    G --> H["Gemini QA<br/>transcript + score + issues"]
    H --> I[("SQLite")]
    I --> J["improve-prompt.py<br/>guarded rewrite → vN"]
    J -. "opt-in deploy" .-> F
```

Full diagrams, cost model and design notes: **[docs/architecture.md](docs/architecture.md)**.

## Why this design
| Choice | Effect |
|---|---|
| **Asterisk in front, AI bridged late** | No AI minutes on ringing, no answer, busy or voicemail, and none on the greeting. Saves 10–45 % of AI minutes with mostly human pick-ups and **70–85 %+ in high-voicemail campaigns** ([cost model](docs/architecture.md#31-zero-waste-ai-asterisk-in-front-of-the-agent)). |
| **Local intro in the cloned voice** | The first words come instantly (no LLM/TTS latency) and sound identical to the agent. |
| **Hebrew gender M/F/U** | Gendered intro selected by the dialplan, gender passed to the agent as a SIP header, neutral phrasing until the gender is certain, QA penalty for agreement errors. |
| **Tone and prosody by context** | `business`, `personal`, `medical`, `care_insurance`, `appointment`: word choice, energy, and pace driven by punctuation (short sentences, dashes) so the TTS slows down where it should. |
| **Closed QA loop** | Gemini audits the real audio (strict JSON schema), results are tied to the prompt version, rewrites pass guardrails and deploy only on demand, with rollback. |

## Repository layout
```
asterisk/   extensions_fastcall.conf (optimizer, post-hook, pre-dial headers, test extensions 700-711), amd.conf, pjsip template
agents/     agent.prompt.md: system prompt with {{sip_task}}, {{sip_interlocutor_gender}}, {{sip_call_context}}
scripts/    fastcall-call.sh, post-call.sh, post_call_qa.py, improve-prompt.py, init-db.py, deploy.sh, convert-audio.sh, sync-d1.py
db/         schema.sql (calls, prompt_versions)
audio/      intro scripts (wav files are git-ignored)
docs/       architecture.md
```

## Quick start
Requirements: a Linux server with a public IP (Ubuntu 24.04, 1 vCPU and 1 GB are enough, e.g. an always-free cloud VM),
a SIP trunk provider, an ElevenLabs account with a Conversational AI agent, a Gemini API key.

1. **Server**: `sudo apt install asterisk ffmpeg sox python3`. Open UDP/TCP 5060 (SIP) and UDP 10000-10100 (RTP)
   in the cloud firewall and in iptables. Check `asterisk -rx "module show like app_amd"` → Running.
2. **ElevenLabs**:
   - Create the agent and paste `agents/agent.prompt.md` as its system prompt.
   - Add default values for the dynamic variables: `sip_task=none`, `sip_interlocutor_gender=U`, `sip_call_context=appointment`.
   - Import a phone number as a **SIP trunk**: inbound from `<YOUR_SERVER_IP>`, with digest credentials.
3. **Audio**: generate the intros listed in `audio/README.md` with your cloned voice, then convert each one with
   `scripts/convert-audio.sh file.mp3 intro_pro` on the server.
4. **Config**: `cp .env.example .env && chmod 600 .env`, then fill in the server, trunk, ElevenLabs and Gemini values,
   and the `ALLOWED_DESTINATIONS` allow-list (E.164 numbers; empty = every call is refused). The file is read literally
   (`scripts/load-env.sh`), never executed: one `KEY=VALUE` per line, comments on their own line.
5. **Deploy**: `scripts/deploy.sh`. It renders the placeholders, installs the dialplan and pipeline, creates the SQLite
   database, registers prompt v1 and reloads Asterisk.
6. **Test without the PSTN**: register a softphone on the server in a context that includes `fastcall-tests`. Then dial:
   - 700: intro, then the agent.
   - 702 / 704 / 705: gender M / F / U.
   - 706 / 707 / 708 / 711: tone contexts.
   - 710: plays every recording.
7. **Real call** (the number must be in `ALLOWED_DESTINATIONS`): `sudo fastcall-call <CALLEE_E164> "Book a dentist appointment next week" casual yes no F appointment`.
8. **Review**: open `/opt/fastcall/data/fastcall.db` to see scores and issues. Then run
   `sudo -u asterisk /opt/fastcall/bin/improve-prompt.py` to get a proposal (diff in `data/proposals/`).
   `--deploy vN` puts it live.

## Tests
`bash tests/run.sh` (also run by CI): config loader, allow-list and call-file injection checks, no Asterisk needed.

## Security
- Secrets stay in `.env` (git-ignored) and `/opt/fastcall/.env` (`root:asterisk 640`), never on a command line.
- Recordings, transcripts and the database contain personal data: they stay on your server and are git-ignored.
- Destination allow-list enforced by `fastcall-call.sh` (deny by default); arguments are validated so a value cannot add or change a line of the generated `.call` file. A 15-minute cap applies per call. Respect local rules on automated and AI-voiced calls.
  The agent must not deny being an AI when sincerely asked.

## License
MIT
