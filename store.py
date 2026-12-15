"""Per-user records and a usage counter, in SQLite.

This is the piece that turns the bot from a script into something you can
sell later: every Telegram account gets a row, every download gets a row,
and the plan columns are already there for a subscription check.

On hosts with an ephemeral disk (Render's free plan) this file is wiped on
every redeploy. Swap _connect() for a real database when you start charging
money - nothing else in the code has to change.
"""

import logging
import os
import sqlite3
import threading
from datetime import datetime, timezone

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    telegram_id     INTEGER PRIMARY KEY,
    username        TEXT,
    first_seen      TEXT NOT NULL,
    last_seen       TEXT NOT NULL,
    downloads       INTEGER NOT NULL DEFAULT 0,
    bytes_total     INTEGER NOT NULL DEFAULT 0,
    plan            TEXT NOT NULL DEFAULT 'free',
    plan_expires_at TEXT,
    note            TEXT
);

CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL,
    ts          TEXT NOT NULL,
    url         TEXT,
    site        TEXT,
    ok          INTEGER NOT NULL,
    bytes       INTEGER NOT NULL DEFAULT 0,
    seconds     REAL NOT NULL DEFAULT 0,
    height      INTEGER,
    error       TEXT
);

CREATE INDEX IF NOT EXISTS idx_downloads_user_ts ON downloads (telegram_id, ts);

CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    # -- users -----------------------------------------------------------
    def touch_user(self, telegram_id: int, username: str | None, default_plan: str):
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT telegram_id FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO users (telegram_id, username, first_seen, last_seen, plan)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (telegram_id, username, _now(), _now(), default_plan),
                )
            else:
                conn.execute(
                    "UPDATE users SET last_seen = ?, username = COALESCE(?, username)"
                    " WHERE telegram_id = ?",
                    (_now(), username, telegram_id),
                )

    def get_user(self, telegram_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
        return dict(row) if row else None

    def add_usage(self, telegram_id: int, n_bytes: int):
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE users SET downloads = downloads + 1, bytes_total = bytes_total + ?"
                " WHERE telegram_id = ?",
                (n_bytes, telegram_id),
            )

    def count_today(self, telegram_id: int) -> int:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM downloads"
                " WHERE telegram_id = ? AND ok = 1 AND ts LIKE ?",
                (telegram_id, day + "%"),
            ).fetchone()
        return int(row["n"]) if row else 0

    # -- download log ----------------------------------------------------
    def log_download(
        self,
        telegram_id: int,
        url: str,
        site: str | None,
        ok: bool,
        n_bytes: int = 0,
        seconds: float = 0,
        height: int | None = None,
        error: str | None = None,
    ):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO downloads (telegram_id, ts, url, site, ok, bytes, seconds, height, error)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    telegram_id,
                    _now(),
                    url[:1000],
                    site,
                    1 if ok else 0,
                    n_bytes,
                    round(seconds, 1),
                    height,
                    (error or "")[:500] or None,
                ),
            )

    # -- tiny key/value store (remembers the last Telegram update id) -----
    def get_kv(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_kv(self, key: str, value: str):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def recent(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM downloads ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
