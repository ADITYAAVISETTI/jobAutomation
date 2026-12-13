"""SQLite storage. One small file, no ORM, thread-safe via a lock + per-call connections."""
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

# JOBAPPLY_DATA_DIR lets tests run against a throwaway folder instead of your real data/
DATA_DIR = Path(os.environ.get("JOBAPPLY_DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "jobs.db"
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT, company TEXT, location TEXT, snippet TEXT,
    score INTEGER DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new',
    error TEXT,
    found_at TEXT NOT NULL,
    applied_at TEXT,
    UNIQUE(site, external_id)
);
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL, level TEXT NOT NULL, site TEXT, message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL UNIQUE,
    answer TEXT,
    site TEXT,
    seen_count INTEGER DEFAULT 1,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS site_state (
    site TEXT PRIMARY KEY,
    logged_in INTEGER DEFAULT 0,
    paused_until TEXT,
    pause_reason TEXT,
    consecutive_errors INTEGER DEFAULT 0,
    last_check TEXT
);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def execute(sql: str, params=()) -> int:
    with _lock, conn() as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


def query(sql: str, params=()) -> list[dict]:
    with _lock, conn() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def one(sql: str, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def init():
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
        if "experience" not in cols:  # added later: required experience, e.g. "2-5 yrs"
            c.execute("ALTER TABLE jobs ADD COLUMN experience TEXT")
    from .sites import SITES
    for s in SITES:
        execute("INSERT OR IGNORE INTO site_state(site) VALUES (?)", (s,))


# ---------- settings ----------
def get_setting(key: str, default=None):
    row = one("SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value):
    execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)))


# ---------- logs ----------
def log(message: str, level: str = "info", site: str | None = None):
    print(f"[{level.upper()}]{'[' + site + ']' if site else ''} {message}", flush=True)
    execute("INSERT INTO logs(ts,level,site,message) VALUES(?,?,?,?)", (now(), level, site, message))


# ---------- jobs ----------
def upsert_job(site, external_id, url, title, company, location, snippet, score, experience=None) -> bool:
    """Insert a newly found job. Returns True if it was new."""
    try:
        execute("""INSERT INTO jobs(site,external_id,url,title,company,location,snippet,score,status,found_at,experience)
                   VALUES(?,?,?,?,?,?,?,?, 'new', ?, ?)""",
                (site, external_id, url, title, company, location, snippet, score, now(), experience))
        return True
    except sqlite3.IntegrityError:
        return False


def set_job_status(job_id: int, status: str, error: str | None = None):
    applied_at = now() if status == "applied" else None
    execute("UPDATE jobs SET status=?, error=?, applied_at=COALESCE(?, applied_at) WHERE id=?",
            (status, error, applied_at, job_id))


def applied_count(site: str, since: datetime) -> int:
    row = one("SELECT COUNT(*) n FROM jobs WHERE site=? AND status='applied' AND applied_at>=?",
              (site, since.isoformat(timespec="seconds")))
    return row["n"]


def applied_today(site: str) -> int:
    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return applied_count(site, start)


def applied_last_hour(site: str) -> int:
    return applied_count(site, datetime.now() - timedelta(hours=1))


# ---------- questions ----------
def record_question(question: str, site: str):
    q = question.strip()[:300]
    if not q:
        return
    execute("""INSERT INTO questions(question,site,last_seen) VALUES(?,?,?)
               ON CONFLICT(question) DO UPDATE SET seen_count=seen_count+1, last_seen=excluded.last_seen""",
            (q, site, now()))


def answer_bank() -> dict[str, str]:
    return {r["question"].lower(): r["answer"] for r in
            query("SELECT question, answer FROM questions WHERE answer IS NOT NULL AND answer != ''")}


# ---------- site state ----------
def site_state(site: str) -> dict:
    return one("SELECT * FROM site_state WHERE site=?", (site,))


def update_site(site: str, **fields):
    cols = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE site_state SET {cols} WHERE site=?", (*fields.values(), site))
