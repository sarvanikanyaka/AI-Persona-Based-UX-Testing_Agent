"""SQLite storage for runs, persona sessions and findings."""
import json
import sqlite3
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB_PATH = DATA / "fieldtest.db"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, created_at TEXT, label TEXT, target_url TEXT, target_kind TEXT,
  status TEXT, progress REAL, message TEXT, config TEXT, summary TEXT, brain TEXT,
  reviewer TEXT, signed_off_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, run_id TEXT, seq INTEGER, persona_id TEXT, journey_id TEXT,
  outcome TEXT, reason TEXT, seconds INTEGER, pages TEXT, steps TEXT
);
CREATE TABLE IF NOT EXISTS findings (
  id TEXT PRIMARY KEY, run_id TEXT, seq INTEGER, fkey TEXT, rule TEXT, source TEXT, category TEXT,
  severity TEXT, score INTEGER, title TEXT, page TEXT, element TEXT, why TEXT, fix TEXT, wcag TEXT,
  personas TEXT, journeys TEXT, evidence TEXT, nodes TEXT, blocking INTEGER,
  status TEXT DEFAULT 'open', note TEXT DEFAULT '', reviewed_at TEXT, patch TEXT
);
CREATE TABLE IF NOT EXISTS custom_personas (id TEXT PRIMARY KEY, created_at TEXT, data TEXT);
"""
JSON_COLS = {"config", "summary", "pages", "steps", "personas", "journeys", "evidence", "nodes", "patch", "data"}


def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(findings)")}
        if "patch" not in cols:
            c.execute("ALTER TABLE findings ADD COLUMN patch TEXT")


def _row(r):
    if r is None:
        return None
    d = dict(r)
    for k in JSON_COLS & d.keys():
        if d[k]:
            try:
                d[k] = json.loads(d[k])
            except Exception:
                pass
    return d


def q(sql, args=(), one=False):
    with _lock, conn() as c:
        cur = c.execute(sql, args)
        rows = cur.fetchall()
    rows = [_row(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def ex(sql, args=()):
    with _lock, conn() as c:
        c.execute(sql, args)
        c.commit()


def insert(table, data):
    data = {k: (json.dumps(v) if k in JSON_COLS and not isinstance(v, str) else v) for k, v in data.items()}
    cols = ",".join(data)
    marks = ",".join("?" for _ in data)
    ex(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})", tuple(data.values()))


def update(table, id_, **data):
    data = {k: (json.dumps(v) if k in JSON_COLS and not isinstance(v, str) else v) for k, v in data.items()}
    sets = ",".join(f"{k}=?" for k in data)
    ex(f"UPDATE {table} SET {sets} WHERE id=?", tuple(data.values()) + (id_,))
