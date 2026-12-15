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
from datetime import datetime, timedelta, timezone

import config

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

CREATE TABLE IF NOT EXISTS unlock_sessions (
    token       TEXT PRIMARY KEY,
    telegram_id INTEGER NOT NULL,
    created_ts  TEXT NOT NULL,
    expires_ts  TEXT NOT NULL,
    started_ts  TEXT,
    used_ts     TEXT,
    status      TEXT NOT NULL DEFAULT 'created'
);

CREATE TABLE IF NOT EXISTS unlocks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id  INTEGER NOT NULL,
    ts           TEXT NOT NULL,
    source       TEXT NOT NULL DEFAULT 'adsgram',
    session_token TEXT,
    ad_block     TEXT,
    access_until TEXT
);

CREATE INDEX IF NOT EXISTS idx_unlocks_user_ts ON unlocks (telegram_id, ts);

CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subscriptions (
    telegram_id    INTEGER PRIMARY KEY,
    status         TEXT NOT NULL DEFAULT 'active',
    auto_renew     INTEGER NOT NULL DEFAULT 1,
    charge_id      TEXT,
    last_charge_id TEXT,
    started_ts     TEXT NOT NULL,
    expires_ts     TEXT NOT NULL,
    stars_total    INTEGER NOT NULL DEFAULT 0,
    updated_ts     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id          INTEGER NOT NULL,
    ts                   TEXT NOT NULL,
    kind                 TEXT NOT NULL,
    stars                INTEGER NOT NULL DEFAULT 0,
    charge_id            TEXT,
    provider_charge_id   TEXT,
    payload              TEXT,
    expires_ts           TEXT,
    note                 TEXT
);

CREATE INDEX IF NOT EXISTS idx_payments_user_ts ON payments (telegram_id, ts);
CREATE INDEX IF NOT EXISTS idx_payments_ts ON payments (ts);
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
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
            if "ad_credits" not in cols:
                conn.execute("ALTER TABLE users ADD COLUMN ad_credits INTEGER NOT NULL DEFAULT 0")
            if "access_until" not in cols:
                # Window bought with a rewarded ad (or a subscription later).
                conn.execute("ALTER TABLE users ADD COLUMN access_until TEXT")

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

    # -- rewarded-ad unlock ----------------------------------------------
    def access_until(self, telegram_id: int) -> str | None:
        """ISO timestamp until which the user has the bonus, or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT access_until FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
        return row["access_until"] if row and row["access_until"] else None

    def set_access_until(self, telegram_id: int, iso_ts: str):
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE users SET access_until = ? WHERE telegram_id = ?",
                (iso_ts, telegram_id),
            )

    def ad_credits(self, telegram_id: int) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT ad_credits FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
        return int(row["ad_credits"]) if row and row["ad_credits"] is not None else 0

    def add_ad_credits(self, telegram_id: int, n: int) -> int:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE users SET ad_credits = COALESCE(ad_credits, 0) + ? WHERE telegram_id = ?",
                (n, telegram_id),
            )
        return self.ad_credits(telegram_id)

    def consume_ad_credit(self, telegram_id: int) -> bool:
        """Spend one credit; False when the user has none."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE users SET ad_credits = ad_credits - 1"
                " WHERE telegram_id = ? AND COALESCE(ad_credits, 0) > 0",
                (telegram_id,),
            )
        return cur.rowcount == 1

    def create_session(self, telegram_id: int, token: str, ttl_sec: int) -> dict:
        created = datetime.now(timezone.utc)
        expires = created + timedelta(seconds=ttl_sec)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO unlock_sessions (token, telegram_id, created_ts, expires_ts, status)"
                " VALUES (?, ?, ?, ?, 'created')",
                (
                    token,
                    telegram_id,
                    created.isoformat(timespec="seconds"),
                    expires.isoformat(timespec="seconds"),
                ),
            )
        return self.get_session(token)

    def get_session(self, token: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM unlock_sessions WHERE token = ?", (token,)
            ).fetchone()
        return dict(row) if row else None

    def start_session(self, token: str) -> bool:
        """created -> started, once. False when it was already started/used."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE unlock_sessions SET status = 'started', started_ts = ?"
                " WHERE token = ? AND status = 'created'",
                (_now(), token),
            )
        return cur.rowcount == 1

    def use_session(self, token: str) -> bool:
        """started -> used, once."""
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE unlock_sessions SET status = 'used', used_ts = ?"
                " WHERE token = ? AND status = 'started'",
                (_now(), token),
            )
        return cur.rowcount == 1

    def log_unlock(
        self,
        telegram_id: int,
        session_token: str,
        ad_block: str | None,
        access_until: str,
    ):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO unlocks (telegram_id, ts, source, session_token, ad_block, access_until)"
                " VALUES (?, ?, 'adsgram', ?, ?, ?)",
                (telegram_id, _now(), session_token, ad_block, access_until),
            )

    def unlock_count_today(self, telegram_id: int | None = None) -> int:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        sql = "SELECT COUNT(*) AS n FROM unlocks WHERE ts LIKE ?"
        args = [day + "%"]
        if telegram_id is not None:
            sql += " AND telegram_id = ?"
            args.append(telegram_id)
        with self._connect() as conn:
            row = conn.execute(sql, args).fetchone()
        return int(row["n"]) if row else 0

    def last_unlock(self, telegram_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM unlocks WHERE telegram_id = ? ORDER BY id DESC LIMIT 1",
                (telegram_id,),
            ).fetchone()
        return dict(row) if row else None

    # -- Telegram Stars subscription --------------------------------------
    def get_subscription(self, telegram_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM subscriptions WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
        return dict(row) if row else None

    def grant_subscription(
        self,
        telegram_id: int,
        expires_ts: str,
        charge_id: str | None = None,
        last_charge_id: str | None = None,
        stars: int = 0,
        auto_renew: bool = True,
    ) -> dict:
        """Make the paid window live: one row per user, plus the user's plan.

        expires_ts is the new end of the paid window, already worked out by
        the caller (Telegram's own date, or an extension on top of it).
        """
        now = _now()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM subscriptions WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO subscriptions (telegram_id, status, auto_renew, charge_id,"
                    " last_charge_id, started_ts, expires_ts, stars_total, updated_ts)"
                    " VALUES (?, 'active', ?, ?, ?, ?, ?, ?, ?)",
                    (
                        telegram_id,
                        1 if auto_renew else 0,
                        charge_id,
                        last_charge_id,
                        now,
                        expires_ts,
                        stars,
                        now,
                    ),
                )
            else:
                conn.execute(
                    "UPDATE subscriptions SET status = 'active', auto_renew = ?,"
                    " charge_id = COALESCE(?, charge_id),"
                    " last_charge_id = COALESCE(?, last_charge_id),"
                    " expires_ts = ?, stars_total = COALESCE(stars_total, 0) + ?, updated_ts = ?"
                    " WHERE telegram_id = ?",
                    (
                        1 if auto_renew else 0,
                        charge_id,
                        last_charge_id,
                        expires_ts,
                        stars,
                        now,
                        telegram_id,
                    ),
                )
            cur = conn.execute(
                "UPDATE users SET plan = ?, plan_expires_at = ? WHERE telegram_id = ?",
                (config.SUB_PLAN, expires_ts, telegram_id),
            )
            if cur.rowcount == 0:
                # Paid before the row existed (e.g. a forwarded invoice link).
                conn.execute(
                    "INSERT INTO users (telegram_id, username, first_seen, last_seen, plan,"
                    " plan_expires_at) VALUES (?, NULL, ?, ?, ?, ?)",
                    (telegram_id, now, now, config.SUB_PLAN, expires_ts),
                )
        return self.get_subscription(telegram_id) or {}

    def set_subscription_state(
        self,
        telegram_id: int,
        status: str | None = None,
        auto_renew: bool | None = None,
    ):
        """Cancelled / failed renewals keep the paid window until it runs out."""
        sets, args = [], []
        if status is not None:
            sets.append("status = ?")
            args.append(status)
        if auto_renew is not None:
            sets.append("auto_renew = ?")
            args.append(1 if auto_renew else 0)
        if not sets:
            return
        sets.append("updated_ts = ?")
        args.append(_now())
        args.append(telegram_id)
        with self._lock, self._connect() as conn:
            conn.execute(
                f"UPDATE subscriptions SET {', '.join(sets)} WHERE telegram_id = ?", args
            )

    def revoke_subscription(self, telegram_id: int, status: str = "revoked") -> bool:
        """Cut access now (refund or abuse), and stop any renewal."""
        now = _now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE subscriptions SET status = ?, auto_renew = 0, expires_ts = ?,"
                " updated_ts = ? WHERE telegram_id = ?",
                (status, now, now, telegram_id),
            )
            conn.execute(
                "UPDATE users SET plan = 'free', plan_expires_at = NULL WHERE telegram_id = ?",
                (telegram_id,),
            )
        return cur.rowcount >= 0

    def record_payment(
        self,
        telegram_id: int,
        kind: str,
        stars: int,
        charge_id: str | None = None,
        provider_charge_id: str | None = None,
        payload: str | None = None,
        expires_ts: str | None = None,
        note: str | None = None,
    ):
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO payments (telegram_id, ts, kind, stars, charge_id,"
                " provider_charge_id, payload, expires_ts, note)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    telegram_id,
                    _now(),
                    kind,
                    stars,
                    charge_id,
                    provider_charge_id,
                    payload,
                    expires_ts,
                    note,
                ),
            )

    def last_payment(self, telegram_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM payments WHERE telegram_id = ? AND kind LIKE 'subscription%'"
                " ORDER BY id DESC LIMIT 1",
                (telegram_id,),
            ).fetchone()
        return dict(row) if row else None

    def subscriptions_live(self, limit: int = 50) -> list[dict]:
        """Subscribers whose paid window is still open, longest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT s.*, u.username FROM subscriptions s"
                " LEFT JOIN users u ON u.telegram_id = s.telegram_id"
                " WHERE s.expires_ts > ? ORDER BY s.expires_ts DESC LIMIT ?",
                (_now(), limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def stars_totals(self) -> dict:
        """Stars received, this calendar month and ever (refunds subtracted)."""
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        with self._connect() as conn:
            total = conn.execute(
                "SELECT COALESCE(SUM(stars), 0) AS n FROM payments WHERE kind LIKE 'subscription%'"
            ).fetchone()["n"]
            this_month = conn.execute(
                "SELECT COALESCE(SUM(stars), 0) AS n FROM payments"
                " WHERE kind LIKE 'subscription%' AND ts LIKE ?",
                (month + "%",),
            ).fetchone()["n"]
            refunded = conn.execute(
                "SELECT COALESCE(SUM(-stars), 0) AS n FROM payments WHERE kind = 'refund'"
            ).fetchone()["n"]
            subscribers = conn.execute(
                "SELECT COUNT(*) AS n FROM subscriptions WHERE expires_ts > ?", (_now(),)
            ).fetchone()["n"]
        return {
            "stars_total": int(total) - int(refunded),
            "stars_month": int(this_month) - int(refunded),
            "subscribers": int(subscribers),
        }

    # -- admin views ------------------------------------------------------
    def admin_stats(self) -> dict:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as conn:
            users = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
            dl_total = conn.execute("SELECT COUNT(*) AS n FROM downloads WHERE ok = 1").fetchone()["n"]
            dl_today = conn.execute(
                "SELECT COUNT(*) AS n FROM downloads WHERE ok = 1 AND ts LIKE ?", (day + "%",)
            ).fetchone()["n"]
            unlocks_total = conn.execute("SELECT COUNT(*) AS n FROM unlocks").fetchone()["n"]
            unlocks_today = conn.execute(
                "SELECT COUNT(*) AS n FROM unlocks WHERE ts LIKE ?", (day + "%",)
            ).fetchone()["n"]
            active = conn.execute(
                "SELECT COUNT(*) AS n FROM users WHERE access_until IS NOT NULL AND access_until > ?",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
            ).fetchone()["n"]
        stats = {
            "users": int(users),
            "downloads_total": int(dl_total),
            "downloads_today": int(dl_today),
            "unlocks_total": int(unlocks_total),
            "unlocks_today": int(unlocks_today),
            "unlocked_now": int(active),
        }
        stats.update(self.stars_totals())
        return stats

    def admin_recent_users(self, limit: int = 10) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT u.telegram_id, u.username, u.downloads, u.access_until,"
                " (SELECT COUNT(*) FROM downloads d WHERE d.telegram_id = u.telegram_id AND d.ok = 1) AS ok_downloads,"
                " (SELECT COUNT(*) FROM unlocks x WHERE x.telegram_id = u.telegram_id) AS unlocks"
                " FROM users u ORDER BY u.last_seen DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def recent(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM downloads ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
