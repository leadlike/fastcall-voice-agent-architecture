#!/usr/bin/env python3
"""Create /opt/fastcall/data/fastcall.db and register the current agent prompt as v1.
v1 = live ElevenLabs prompt if ELEVENLABS_API_KEY is set, else agents/agent.prompt.md."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fastcall_common as fc

fc.load_env()
os.makedirs(os.path.dirname(fc.DB_PATH), exist_ok=True)
con = fc.db()
con.executescript(open(fc.SCHEMA, encoding="utf-8").read())
# migrations for databases created by an older schema
cols = {r[1] for r in con.execute("PRAGMA table_info(calls)")}
if "gender" not in cols:
    con.execute("ALTER TABLE calls ADD COLUMN gender TEXT"); con.commit(); print("migrated: calls.gender added")
if "call_context" not in cols:
    con.execute("ALTER TABLE calls ADD COLUMN call_context TEXT"); con.commit(); print("migrated: calls.call_context added")

if con.execute("SELECT 1 FROM prompt_versions WHERE version='v1'").fetchone():
    print("v1 already registered:", fc.active_version(con)[0], "is active")
    sys.exit(0)

prompt, source = None, None
agent, key = os.environ.get("ELEVENLABS_AGENT_ID"), os.environ.get("ELEVENLABS_API_KEY")
if agent and key:
    try:
        base = os.environ.get("ELEVENLABS_API_BASE", "https://api.elevenlabs.io")
        a = fc.http_json("GET", f"{base}/v1/convai/agents/{agent}", headers={"xi-api-key": key})
        prompt, source = a["conversation_config"]["agent"]["prompt"]["prompt"], "ElevenLabs live agent"
    except Exception as e:
        print("Could not read the live prompt, falling back to the file:", e)
if not prompt:
    path = os.path.join(fc.BASE, "agents", "agent.prompt.md")
    prompt, source = open(path, encoding="utf-8").read().strip(), path

con.execute("INSERT INTO prompt_versions(version, system_prompt, change_reason, is_active) VALUES('v1', ?, ?, 1)",
            (prompt, f"Baseline: intro played by Asterisk, French accent never mentioned (from {source})"))
con.commit()
print(f"DB ready at {fc.DB_PATH}; v1 registered from {source} ({len(prompt)} chars)")
