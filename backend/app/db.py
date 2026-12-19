"""SQLite 数据访问层（使用标准库 sqlite3，无 ORM 依赖）。"""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "app.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    filename    TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    size        INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'pending',
    progress    INTEGER NOT NULL DEFAULT 0,
    stage       TEXT,
    error       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS sections (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      INTEGER NOT NULL,
    no          TEXT,
    title       TEXT,
    content     TEXT,
    anchor      TEXT,
    char_start  INTEGER,
    char_end    INTEGER
);

CREATE TABLE IF NOT EXISTS rule_results (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      INTEGER NOT NULL,
    rule_id     TEXT,
    name        TEXT,
    category    TEXT,
    kind        TEXT,
    verdict     TEXT,
    evidence    TEXT,
    section_no  TEXT,
    message     TEXT,
    suggestion  TEXT,
    confidence  REAL,
    need_human  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS review_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      INTEGER NOT NULL,
    status      TEXT,
    started_at  TEXT,
    finished_at TEXT,
    model       TEXT,
    summary     TEXT
);

CREATE TABLE IF NOT EXISTS rules (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id     TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    category    TEXT,
    kind        TEXT NOT NULL DEFAULT 'semantic',
    material    TEXT NOT NULL DEFAULT 'sections',
    sections    TEXT NOT NULL DEFAULT '',
    section_no  TEXT NOT NULL DEFAULT '',
    prompt      TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS llm_logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id        INTEGER NOT NULL,
    run_id        INTEGER,
    rule_id       TEXT,
    rule_name     TEXT,
    model         TEXT,
    system_prompt TEXT,
    rule_prompt   TEXT,
    material      TEXT,
    raw_output    TEXT,
    parsed_output TEXT,
    status        TEXT NOT NULL DEFAULT 'success',
    error         TEXT,
    duration_ms   INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""


def get_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        _local.conn = conn
    return conn


@contextmanager
def tx():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def query(sql: str, params=()):
    return get_conn().execute(sql, params).fetchall()


def one(sql: str, params=()):
    return get_conn().execute(sql, params).fetchone()


def execute(sql: str, params=()):
    conn = get_conn()
    cur = conn.execute(sql, params)
    conn.commit()
    return cur
