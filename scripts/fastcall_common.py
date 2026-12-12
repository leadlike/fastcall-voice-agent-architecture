"""Shared helpers for FastCall data scripts (stdlib only)."""
import json, os, sqlite3, time, urllib.request, urllib.error

BASE = os.environ.get("FASTCALL_HOME", "/opt/fastcall")
ENV_FILE = os.path.join(BASE, ".env")
DB_PATH = os.environ.get("FASTCALL_DB", os.path.join(BASE, "data", "fastcall.db"))
SCHEMA = os.path.join(BASE, "db", "schema.sql")


def load_env(path=ENV_FILE):
    """Load KEY=VALUE lines into os.environ without overriding existing values."""
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def http_json(method, url, body=None, headers=None, retries=3, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", **(headers or {})}
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:500]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(5 * (attempt + 1)); continue
            raise RuntimeError(f"HTTP {e.code} on {url.split('?')[0]}: {msg}")
        except urllib.error.URLError as e:
            if attempt < retries - 1:
                time.sleep(5 * (attempt + 1)); continue
            raise RuntimeError(f"Network error on {url.split('?')[0]}: {e}")


def gemini(model, parts, schema, temperature=0.2):
    """Call Gemini generateContent with a strict JSON response schema; returns the parsed JSON."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY missing in /opt/fastcall/.env")
    base = os.environ.get("GEMINI_API_BASE", "https://generativelanguage.googleapis.com")
    url = f"{base}/v1beta/models/{model}:generateContent"
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature,
                                 "responseMimeType": "application/json",
                                 "responseSchema": schema}}
    res = http_json("POST", url, body, {"x-goog-api-key": key})
    try:
        text = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
        return json.loads(text)
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        raise RuntimeError(f"Unexpected Gemini response: {json.dumps(res)[:500]}") from e


def active_version(con):
    row = con.execute("SELECT version, system_prompt FROM prompt_versions WHERE is_active=1").fetchone()
    return (row["version"], row["system_prompt"]) if row else (None, None)
