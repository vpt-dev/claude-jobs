"""jobd's own database: one SQLite file outside the repository (personal data never enters git).

The database lives in JOBD_HOME (default ~/jobd-data). It runs alongside the current system:
it only reads the old files (log.tsv, answers.tsv, the site's feeds) and never writes to them,
to the Claude Jobs sheet, or to any application form.
"""
import json
import os
import sqlite3
import time

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

-- Every role jobd knows about. key = stable id (the site's board id, or a hash of company+title+url).
CREATE TABLE IF NOT EXISTS roles (
  key TEXT PRIMARY KEY,
  company TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT,
  ats TEXT,
  login TEXT,
  country TEXT,
  source TEXT,
  first_seen TEXT,
  state TEXT DEFAULT 'new',        -- new | queued | skipped | filled | review | submitted | closed
  reason TEXT,
  score REAL
);
CREATE INDEX IF NOT EXISTS roles_company ON roles(lower(company));

-- Applications known from any system. origin = legacy-log | legacy-sheet | jobd.
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY,
  origin TEXT NOT NULL,
  company TEXT NOT NULL,
  title TEXT,
  url TEXT,
  status TEXT,
  at TEXT,
  note TEXT,
  role_key TEXT,
  UNIQUE(origin, company, title, url, status, at)
);
CREATE INDEX IF NOT EXISTS apps_company ON applications(lower(company));

-- The answer bank. norm = normalised question text used for matching.
CREATE TABLE IF NOT EXISTS answers (
  id INTEGER PRIMARY KEY,
  question TEXT NOT NULL,
  norm TEXT NOT NULL,
  answer TEXT NOT NULL,
  company TEXT,
  origin TEXT,
  approved INTEGER DEFAULT 1,
  at TEXT,
  UNIQUE(norm, answer, company)
);
CREATE INDEX IF NOT EXISTS answers_norm ON answers(norm);

-- Decision and change log: everything jobd, Claude, the local model or Veer did, and why.
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,             -- jobd | claude | local-model | veer | schedule
  kind TEXT NOT NULL,              -- decision | change | error | run | note
  subject TEXT,                    -- role key, setting name, job name...
  detail TEXT
);
CREATE INDEX IF NOT EXISTS events_subject ON events(subject);

-- Notes passed between the local model, Claude and Veer.
CREATE TABLE IF NOT EXISTS handoffs (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  from_actor TEXT NOT NULL,
  to_actor TEXT NOT NULL,
  text TEXT NOT NULL,
  status TEXT DEFAULT 'open',      -- open | done
  done_at TEXT,
  result TEXT
);

-- What Veer said to each assistant, so the other one can catch up.
CREATE TABLE IF NOT EXISTS conversation (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# Defaults. submit_mode is fixed to "review": jobd never presses a final Submit without Veer.
DEFAULT_SETTINGS = {
    "paused": False,
    "submit_mode": "review",
    "review_expiry_hours": 48,
    "parallel_with_legacy": True,
    "legacy_log": "",
    "legacy_answers": "",
    "rules": {
        "one_per_company": True,
        "no_quant": True,
        "us_software_only": True,
        "data_only_without_swe": True,
        "internships_only": True,
    },
}
LOCKED = {"submit_mode": "review"}


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def home():
    h = os.environ.get("JOBD_HOME") or os.path.join(os.path.expanduser("~"), "jobd-data")
    os.makedirs(h, exist_ok=True)
    for sub in ("state", "inbox", "inbox/done", "handoffs"):
        os.makedirs(os.path.join(h, sub), exist_ok=True)
    return h


def connect(path=None):
    path = path or os.path.join(home(), "jobd.sqlite")
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    con.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    for k, v in DEFAULT_SETTINGS.items():
        con.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (k, json.dumps(v)))
    con.commit()
    return con


def get_setting(con, key):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else DEFAULT_SETTINGS.get(key)


def set_setting(con, key, value, actor):
    if key in LOCKED and value != LOCKED[key]:
        raise ValueError(f"{key} is locked to {LOCKED[key]!r}: jobd never submits without Veer's review")
    if "." in key:  # rules.no_quant style
        top, sub = key.split(".", 1)
        cur = get_setting(con, top)
        if not isinstance(cur, dict) or sub not in cur:
            raise KeyError(key)
        old = cur[sub]
        cur[sub] = value
        con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (top, json.dumps(cur)))
    else:
        if key not in DEFAULT_SETTINGS:
            raise KeyError(key)
        old = get_setting(con, key)
        con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value)))
    log(con, actor, "change", key, {"from": old, "to": value})
    con.commit()
    return old


def log(con, actor, kind, subject, detail):
    con.execute("INSERT INTO events(at, actor, kind, subject, detail) VALUES (?,?,?,?,?)",
                (now(), actor, kind, subject, json.dumps(detail) if not isinstance(detail, str) else detail))
