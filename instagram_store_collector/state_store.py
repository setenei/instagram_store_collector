from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    username TEXT PRIMARY KEY COLLATE NOCASE,
                    discovered_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    added_to_excel INTEGER NOT NULL DEFAULT 0,
                    last_stats_at TEXT,
                    last_join_attempt_at TEXT,
                    last_error TEXT NOT NULL DEFAULT '',
                    is_following INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    result TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

            # Migration for databases created by v1-v3.
            columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(accounts)").fetchall()
            }
            if "is_following" not in columns:
                conn.execute(
                    "ALTER TABLE accounts ADD COLUMN is_following INTEGER NOT NULL DEFAULT 0"
                )

    def replace_following_snapshot(self, usernames: Iterable[str]) -> int:
        """Replace the current Following snapshot with one exact scanned list."""
        now = utc_now()
        cleaned = sorted({self.clean_username(item) for item in usernames if self.clean_username(item)})
        with self._connect() as conn:
            before = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
            conn.execute("UPDATE accounts SET is_following=0")
            conn.executemany(
                """
                INSERT INTO accounts(username, discovered_at, last_seen_at, is_following)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(username) DO UPDATE SET
                    last_seen_at=excluded.last_seen_at,
                    is_following=1
                """,
                [(username, now, now) for username in cleaned],
            )
            conn.execute(
                """
                INSERT INTO metadata(key, value) VALUES ('following_snapshot_at', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (now,),
            )
            conn.execute(
                """
                INSERT INTO metadata(key, value) VALUES ('following_snapshot_count', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (str(len(cleaned)),),
            )
            after = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        return int(after - before)

    def has_following_snapshot(self) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM metadata WHERE key='following_snapshot_at'"
            ).fetchone()
        return row is not None

    def following_snapshot_count(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM metadata WHERE key='following_snapshot_count'"
            ).fetchone()
        return int(row["value"]) if row else 0

    def is_currently_following(self, username: str) -> bool:
        clean = self.clean_username(username)
        if not clean:
            return False
        with self._connect() as conn:
            row = conn.execute(
                "SELECT is_following FROM accounts WHERE username=?",
                (clean,),
            ).fetchone()
        return bool(row and int(row["is_following"]) == 1)

    def mark_excel_accounts(self, usernames: Iterable[str]) -> None:
        now = utc_now()
        cleaned = sorted({self.clean_username(item) for item in usernames if self.clean_username(item)})
        if not cleaned:
            return
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO accounts(username, discovered_at, last_seen_at, added_to_excel)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(username) DO UPDATE SET added_to_excel=1
                """,
                [(username, now, now) for username in cleaned],
            )

    def pending_new_accounts(self, limit: int) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT username FROM accounts
                WHERE added_to_excel = 0 AND is_following = 1
                ORDER BY discovered_at, username
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [str(row["username"]) for row in rows]

    def mark_added(self, username: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET added_to_excel=1, last_error='' WHERE username=?",
                (self.clean_username(username),),
            )

    def mark_stats(self, username: str, error: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET last_stats_at=?, last_error=? WHERE username=?",
                (utc_now(), error, self.clean_username(username)),
            )

    def mark_join_attempt(self, username: str, error: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET last_join_attempt_at=?, last_error=? WHERE username=?",
                (utc_now(), error, self.clean_username(username)),
            )

    def start_run(self, action: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO runs(action, started_at) VALUES (?, ?)",
                (action, utc_now()),
            )
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, result: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET finished_at=?, result=? WHERE id=?",
                (utc_now(), result, run_id),
            )

    @staticmethod
    def clean_username(value: str) -> str:
        raw = str(value or "").strip()
        if "instagram.com" in raw.lower():
            parsed = urlparse(raw if "://" in raw else f"https://{raw}")
            parts = [part for part in parsed.path.split("/") if part]
            raw = parts[0] if parts else ""
        else:
            raw = raw.lstrip("@").strip().strip("/")
            raw = raw.split("?", 1)[0].split("#", 1)[0].strip("/")
        clean = raw.lower()
        return clean if USERNAME_RE.fullmatch(clean) else ""
