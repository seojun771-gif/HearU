"""SQLite 저장소: 감지 기록(events)과 설정(settings). 원본 오디오는 저장하지 않는다."""
import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "hearu.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id       TEXT PRIMARY KEY,
    device_id      TEXT NOT NULL,
    class_id       INTEGER NOT NULL,
    label          TEXT NOT NULL,
    confidence     REAL NOT NULL,
    level          TEXT NOT NULL,          -- CONFIRMED(>=0.80) / WEAK(0.60~0.80)
    detected_at    TEXT NOT NULL,          -- ISO 8601 (+09:00)
    duration_ms    INTEGER,
    priority       INTEGER NOT NULL,
    acknowledged   INTEGER NOT NULL DEFAULT 0,
    feedback_label TEXT,                   -- 오분류 신고 시 올바른 라벨 (맞음이면 원래 라벨)
    is_test        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(detected_at);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init():
    with connect() as con:
        con.executescript(SCHEMA)


def row_to_event(r) -> dict:
    d = dict(r)
    d["acknowledged"] = bool(d["acknowledged"])
    d["is_test"] = bool(d["is_test"])
    return d


def insert_event(e: dict):
    cols = ["event_id", "device_id", "class_id", "label", "confidence", "level", "detected_at",
            "duration_ms", "priority", "is_test"]
    with connect() as con:
        con.execute(f"INSERT INTO events ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                    [int(e[c]) if isinstance(e[c], bool) else e[c] for c in cols])


def list_events(label=None, date=None, limit=50) -> list:
    q, args = "SELECT * FROM events WHERE 1=1", []
    if label:
        q += " AND label = ?"; args.append(label)
    if date:                                   # YYYY-MM-DD
        q += " AND substr(detected_at, 1, 10) = ?"; args.append(date)
    q += " ORDER BY detected_at DESC LIMIT ?"; args.append(limit)
    with connect() as con:
        return [row_to_event(r) for r in con.execute(q, args)]


def get_event(event_id):
    with connect() as con:
        r = con.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
    return row_to_event(r) if r else None


def update_event(event_id, **fields):
    sets = ", ".join(f"{k} = ?" for k in fields)
    with connect() as con:
        cur = con.execute(f"UPDATE events SET {sets} WHERE event_id = ?", [*fields.values(), event_id])
    return cur.rowcount > 0


def count_today_prefix(prefix) -> int:
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM events WHERE event_id LIKE ?", (prefix + "%",)).fetchone()[0]


def load_settings(default: dict) -> dict:
    with connect() as con:
        rows = {r["key"]: json.loads(r["value"]) for r in con.execute("SELECT * FROM settings")}
    return {**default, **{k: v for k, v in rows.items() if k in default}}


def save_settings(s: dict):
    with connect() as con:
        con.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                        [(k, json.dumps(v, ensure_ascii=False)) for k, v in s.items()])
