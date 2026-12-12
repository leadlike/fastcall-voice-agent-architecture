-- FastCall data model (SQLite on Oracle: /opt/fastcall/data/fastcall.db; same schema for Cloudflare D1)
CREATE TABLE IF NOT EXISTS prompt_versions (
  version        TEXT PRIMARY KEY,                 -- v1, v2, ...
  created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  system_prompt  TEXT NOT NULL,
  change_reason  TEXT,
  is_active      INTEGER NOT NULL DEFAULT 0        -- 1 = live on the ElevenLabs agent (exactly one row)
);

CREATE TABLE IF NOT EXISTS calls (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  callee         TEXT,
  task           TEXT,
  amd_status     TEXT,                             -- HUMAN | MACHINE | NOTSURE | HANGUP | SKIPPED
  duration_sec   REAL,
  audio_path     TEXT UNIQUE,                      -- mp3 on the server
  transcript     TEXT,                             -- "[mm:ss] [Agent] ..." / "[mm:ss] [Client] ..."
  qa_score       INTEGER,                          -- 0-100, NULL = QA not run yet
  qa_issues      TEXT,                             -- JSON array
  prompt_version TEXT REFERENCES prompt_versions(version),
  gender         TEXT,                             -- M | F | U, as sent to the agent (X-Interlocutor-Gender)
  call_context   TEXT                              -- appointment | business | personal | medical | care_insurance
);

CREATE INDEX IF NOT EXISTS idx_calls_created ON calls(created_at);
CREATE INDEX IF NOT EXISTS idx_calls_score   ON calls(qa_score);
