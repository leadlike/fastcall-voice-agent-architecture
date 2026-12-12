#!/usr/bin/env python3
"""Optional: mirror the SQLite tables to Cloudflare D1 (needs CF_ACCOUNT_ID, CF_D1_DATABASE_ID, CF_API_TOKEN in .env).
Idempotent upserts; run after each call or from cron."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fastcall_common as fc

fc.load_env()
acc, dbid, tok = (os.environ.get(k) for k in ("CF_ACCOUNT_ID", "CF_D1_DATABASE_ID", "CF_API_TOKEN"))
if not (acc and dbid and tok):
    print("D1 sync not configured (CF_ACCOUNT_ID / CF_D1_DATABASE_ID / CF_API_TOKEN): skipped"); sys.exit(0)
url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/d1/database/{dbid}/query"
hdr = {"Authorization": f"Bearer {tok}"}
q = lambda sql, params=None: fc.http_json("POST", url, {"sql": sql, "params": params or []}, hdr)

for stmt in open(fc.SCHEMA, encoding="utf-8").read().split(";"):
    body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
    if body:
        q(body)
con = fc.db()
for table, key in (("prompt_versions", "version"), ("calls", "id")):
    rows = con.execute(f"SELECT * FROM {table}").fetchall()
    for r in rows:
        cols = r.keys()
        sql = (f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?'*len(cols))}) "
               f"ON CONFLICT({key}) DO UPDATE SET " + ",".join(f"{c}=excluded.{c}" for c in cols if c != key))
        q(sql, list(r))
    print(f"{table}: {len(rows)} rows synced")
