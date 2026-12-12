#!/usr/bin/env python3
"""FastCall prompt self-improvement loop.
  improve-prompt.py                  # propose vN from the last failing calls (saved, NOT deployed)
  improve-prompt.py --auto-deploy    # propose and PATCH the ElevenLabs agent if guardrails pass
  improve-prompt.py --deploy v3      # deploy an already saved proposal after review
  improve-prompt.py --rollback v1    # same as --deploy, for an older version
  improve-prompt.py --register FILE --reason "..."   # record a prompt already applied by hand as the new active version
Options: --limit 10 (calls analysed)  --min 5 (minimum failing calls needed)  --threshold 95"""
import argparse, difflib, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fastcall_common as fc

PROPOSALS = os.path.join(os.path.dirname(fc.DB_PATH), "proposals")

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "failure_patterns": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "pattern": {"type": "STRING"}, "evidence": {"type": "STRING"},
            "calls_affected": {"type": "INTEGER"}, "fix": {"type": "STRING"}},
            "required": ["pattern", "evidence", "fix"]}},
        "new_system_prompt": {"type": "STRING"},
        "change_reason": {"type": "STRING", "description": "short summary in French of what changed and why"},
    },
    "required": ["failure_patterns", "new_system_prompt", "change_reason"],
}

META_PROMPT = """You are a senior prompt engineer for real-time voice agents (ElevenLabs Conversational AI, phone calls in Hebrew/French/English).
Below: (A) the CURRENT system prompt of the agent, (B) real call transcripts with the issues found by an automated QA.

Context you must respect:
- Before the AI joins, Asterisk has already played a recorded intro in John's voice ("שלום, מדבר ג'ון דו..."), so the agent must not re-introduce itself.
- The agent speaks as John Doe (the exact name spelling is mandatory), with a natural French accent that it never mentions or apologizes for unless asked.
- The agent gives the ID number and date of birth only when asked, never invents data, and never denies being an AI when sincerely asked.
- The service makes confirmations and phone requests, never sales.
- Hebrew gender agreement is mandatory: masculine if {{{{sip_interlocutor_gender}}}} is M, feminine if F, strictly neutral
  phrasing (no gendered 2nd-person forms) while U and until the gender is certain. Keep and strengthen this rule.
- Tone matrix by {{{{sip_call_context}}}} (business / personal / medical / care_insurance / appointment) must be kept;
  in medical and care_insurance, short sentences, commas and dashes slow the TTS down.
- Spoken style: short sentences, one question at a time, no lists or markdown in speech.

Your job:
1. Analyse the RECURRING failure patterns across the transcripts (not one-off noise). For each: pattern, evidence (quote + call id), number of calls affected, fix.
2. Rewrite the COMPLETE system prompt to fix these patterns WITHOUT breaking any existing rule. Keep every {{{{dynamic_variable}}}} placeholder exactly as written ({placeholders}). Keep the structure readable (markdown headings). Prefer concrete behavioural instructions and short Hebrew example phrases over vague advice. Do not make it much longer than needed.
3. change_reason: 1-3 sentences in French.

(A) CURRENT SYSTEM PROMPT ({version}):
<<<
{prompt}
>>>

(B) CALLS:
{calls}"""

REQUIRED_SNIPPETS = [x for x in os.environ.get("AGENT_REQUIRED_SNIPPETS", "John Doe").split("|") if x] + ["{{sip_interlocutor_gender}}", "{{sip_call_context}}"]


def guardrails(old, new):
    errors = []
    for ph in sorted(set(re.findall(r"\{\{\s*\w+\s*\}\}", old))):
        if ph not in new:
            errors.append(f"placeholder {ph} removed")
    for s in REQUIRED_SNIPPETS:
        if s in old and s not in new:
            errors.append(f"'{s}' removed")
    if "Dough" in new and "never" not in new.lower():
        errors.append("Dough spelling appears")
    if not re.search(r"\bAI\b|artificial|בינה מלאכותית", new):
        errors.append("the 'do not deny being an AI' rule seems gone")
    if len(new) < 0.6 * len(old):
        errors.append(f"prompt shrank too much ({len(old)} -> {len(new)} chars)")
    if len(new) > 3 * len(old):
        errors.append(f"prompt grew too much ({len(old)} -> {len(new)} chars)")
    return errors


def deploy(con, version):
    row = con.execute("SELECT system_prompt FROM prompt_versions WHERE version=?", (version,)).fetchone()
    if not row:
        sys.exit(f"Unknown version {version}")
    agent, key = os.environ.get("ELEVENLABS_AGENT_ID"), os.environ.get("ELEVENLABS_API_KEY")
    if not (agent and key):
        sys.exit("ELEVENLABS_AGENT_ID / ELEVENLABS_API_KEY missing in /opt/fastcall/.env")
    base = os.environ.get("ELEVENLABS_API_BASE", "https://api.elevenlabs.io")
    fc.http_json("PATCH", f"{base}/v1/convai/agents/{agent}",
                 {"conversation_config": {"agent": {"prompt": {"prompt": row["system_prompt"]}}}},
                 {"xi-api-key": key})
    con.execute("UPDATE prompt_versions SET is_active = (version = ?)", (version,))
    con.commit()
    print(f"Deployed {version} to ElevenLabs agent {agent}; it is now the active version.")


def next_version(con):
    n = 1 + max([int(v[0][1:]) for v in con.execute("SELECT version FROM prompt_versions") if v[0][1:].isdigit()] or [0])
    return f"v{n}"


def failing_calls(con, limit, threshold):
    out = []
    for r in con.execute("""SELECT id, created_at, task, amd_status, gender, call_context, duration_sec, transcript, qa_score, qa_issues, prompt_version
                            FROM calls WHERE transcript IS NOT NULL AND transcript != ''
                            ORDER BY created_at DESC, id DESC LIMIT 200"""):
        issues = [i for i in json.loads(r["qa_issues"] or "[]") if i.get("category") not in ("outcome", "pipeline")]
        if (r["qa_score"] is not None and r["qa_score"] < threshold) or issues:
            out.append((r, issues))
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto-deploy", action="store_true")
    ap.add_argument("--deploy"); ap.add_argument("--rollback")
    ap.add_argument("--register"); ap.add_argument("--reason", default="Manual update")
    ap.add_argument("--limit", type=int, default=10); ap.add_argument("--min", type=int, default=5)
    ap.add_argument("--threshold", type=int, default=95)
    a = ap.parse_args()
    fc.load_env()
    con = fc.db()

    if a.deploy or a.rollback:
        return deploy(con, a.deploy or a.rollback)
    if a.register:
        text = open(a.register, encoding="utf-8").read().strip()
        if text == (fc.active_version(con)[1] or "").strip():
            print("Same as the active version: nothing registered"); return
        v = next_version(con)
        con.execute("INSERT INTO prompt_versions(version, system_prompt, change_reason, is_active) VALUES(?,?,?,0)", (v, text, a.reason))
        con.execute("UPDATE prompt_versions SET is_active = (version = ?)", (v,)); con.commit()
        print(f"Registered {v} as the active version"); return

    version, prompt = fc.active_version(con)
    if not prompt:
        sys.exit("No active prompt version: run init-db.py first")
    calls = failing_calls(con, a.limit, a.threshold)
    if len(calls) < a.min:
        print(f"Only {len(calls)} failing call(s) with transcript (need {a.min}). Nothing to improve yet.")
        return

    blocks = []
    for r, issues in calls:
        blocks.append(f"--- call {r['id']} | {r['created_at']} | prompt {r['prompt_version']} | AMD {r['amd_status']} | gender {r['gender'] or 'U'} | context {r['call_context'] or 'appointment'} | "
                      f"{r['duration_sec']}s | QA {r['qa_score']}/100\nTask: {r['task']}\n"
                      f"Issues: {json.dumps(issues, ensure_ascii=False)}\nTranscript:\n{r['transcript']}")
    placeholders = ", ".join(sorted(set(re.findall(r"\{\{\s*\w+\s*\}\}", prompt)))) or "none"
    text = META_PROMPT.format(placeholders=placeholders, version=version, prompt=prompt, calls="\n\n".join(blocks))
    res = fc.gemini(os.environ.get("GEMINI_IMPROVE_MODEL", "gemini-3.5-flash"), [{"text": text}], SCHEMA, temperature=0.4)
    new = res["new_system_prompt"].strip()

    print("=== Recurring failure patterns ===")
    for p in res.get("failure_patterns", []):
        print(f"- {p['pattern']} ({p.get('calls_affected','?')} calls)\n    evidence: {p['evidence']}\n    fix: {p['fix']}")

    errors = guardrails(prompt, new)
    if errors:
        print("\nREJECTED by guardrails (nothing saved):\n- " + "\n- ".join(errors))
        sys.exit(2)
    if new == prompt.strip():
        print("\nGemini returned the same prompt: nothing to do."); return

    new_version = next_version(con)
    reason = f"{res['change_reason']} (from {len(calls)} calls: {', '.join(str(r['id']) for r, _ in calls)})"
    con.execute("INSERT INTO prompt_versions(version, system_prompt, change_reason, is_active) VALUES(?,?,?,0)",
                (new_version, new, reason))
    con.commit()

    diff = "".join(difflib.unified_diff(prompt.splitlines(True), (new + "\n").splitlines(True),
                                        fromfile=f"{version}.prompt.md", tofile=f"{new_version}.prompt.md"))
    os.makedirs(PROPOSALS, exist_ok=True)
    open(os.path.join(PROPOSALS, f"{new_version}.diff"), "w", encoding="utf-8").write(diff)
    open(os.path.join(PROPOSALS, f"{new_version}.prompt.md"), "w", encoding="utf-8").write(new + "\n")
    print(f"\n=== Saved {new_version} (not active) ===\nReason: {reason}\n\n=== Diff {version} -> {new_version} ===\n{diff}")
    print(f"Files: {PROPOSALS}/{new_version}.prompt.md and .diff")

    if a.auto_deploy:
        deploy(con, new_version)
    else:
        print(f"To apply: sudo -u asterisk /opt/fastcall/bin/improve-prompt.py --deploy {new_version}")


if __name__ == "__main__":
    main()
