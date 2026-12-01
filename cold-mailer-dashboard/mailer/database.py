from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


SENDABLE_STATUSES = ("pending", "error", "test")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    @contextmanager
    def session(self):
        connection = self.connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.session() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT NOT NULL UNIQUE,
                    company TEXT NOT NULL DEFAULT '',
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    account_id INTEGER NOT NULL CHECK(account_id BETWEEN 1 AND 3),
                    status TEXT NOT NULL DEFAULT 'pending',
                    source_row INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    sent_at TEXT,
                    replied_at TEXT,
                    message_id TEXT,
                    error TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_messages_status ON messages(status);
                CREATE INDEX IF NOT EXISTS idx_messages_account ON messages(account_id);
                """
            )

    @staticmethod
    def fingerprint(record: dict[str, object]) -> str:
        material = "\u241f".join(
            str(record.get(key, "")).strip()
            for key in ("email", "temat", "tresc")
        ).lower()
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def import_records(self, records: Iterable[dict[str, object]], replace_queue: bool = True) -> dict[str, int]:
        added = skipped = 0
        timestamp = now_iso()
        with self.session() as connection:
            if replace_queue:
                placeholders = ",".join("?" for _ in SENDABLE_STATUSES)
                connection.execute(
                    f"DELETE FROM messages WHERE status IN ({placeholders})",
                    SENDABLE_STATUSES,
                )
            for index, record in enumerate(records):
                requested = str(record.get("konto", "")).strip().lower()
                account_id = 0
                if requested:
                    for candidate in (1, 2, 3):
                        if requested in {str(candidate), f"konto {candidate}", f"konto{candidate}"}:
                            account_id = candidate
                            break
                if not account_id:
                    account_id = (index % 3) + 1
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO messages (
                        fingerprint, company, recipient, subject, body, account_id,
                        status, source_row, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
                    """,
                    (
                        self.fingerprint(record),
                        str(record.get("firma", "")).strip(),
                        str(record.get("email", "")).strip(),
                        str(record.get("temat", "")).strip(),
                        str(record.get("tresc", "")).strip(),
                        account_id,
                        int(record.get("source_row", 0) or 0),
                        timestamp,
                        timestamp,
                    ),
                )
                if cursor.rowcount:
                    added += 1
                else:
                    skipped += 1
        return {"added": added, "skipped": skipped}

    def messages(self, statuses: tuple[str, ...] | None = None) -> list[dict[str, object]]:
        query = "SELECT * FROM messages"
        params: tuple[object, ...] = ()
        if statuses:
            query += f" WHERE status IN ({','.join('?' for _ in statuses)})"
            params = tuple(statuses)
        query += " ORDER BY id DESC"
        with self.session() as connection:
            return [dict(row) for row in connection.execute(query, params).fetchall()]

    def selected_sendable(self, ids: list[int] | None = None) -> list[dict[str, object]]:
        placeholders = ",".join("?" for _ in SENDABLE_STATUSES)
        params: list[object] = list(SENDABLE_STATUSES)
        query = f"SELECT * FROM messages WHERE status IN ({placeholders})"
        if ids:
            query += f" AND id IN ({','.join('?' for _ in ids)})"
            params.extend(ids)
        query += " ORDER BY id ASC"
        with self.session() as connection:
            return [dict(row) for row in connection.execute(query, params).fetchall()]

    def set_result(self, message_id: int, status: str, *, mail_message_id: str = "", error: str = "") -> None:
        timestamp = now_iso()
        sent_at = timestamp if status == "sent" else None
        with self.session() as connection:
            connection.execute(
                """
                UPDATE messages
                SET status=?, message_id=?, error=?, sent_at=COALESCE(?, sent_at), updated_at=?
                WHERE id=?
                """,
                (status, mail_message_id, error[:1000], sent_at, timestamp, message_id),
            )

    def set_replied(self, message_id: int, replied_at: str) -> None:
        with self.session() as connection:
            connection.execute(
                """
                UPDATE messages SET status='replied', replied_at=?, updated_at=?, error=''
                WHERE id=? AND status='sent'
                """,
                (replied_at, now_iso(), message_id),
            )

    def reset_message(self, message_id: int) -> bool:
        with self.session() as connection:
            cursor = connection.execute(
                """
                UPDATE messages SET status='pending', error='', message_id='', sent_at=NULL, updated_at=?
                WHERE id=? AND status IN ('error', 'test', 'opened')
                """,
                (now_iso(), message_id),
            )
            return bool(cursor.rowcount)

    def stats(self) -> dict[str, int]:
        result = {key: 0 for key in ("all", "pending", "opened", "sent", "replied", "error", "test")}
        with self.session() as connection:
            for row in connection.execute("SELECT status, COUNT(*) AS count FROM messages GROUP BY status"):
                result[str(row["status"])] = int(row["count"])
        result["all"] = sum(value for key, value in result.items() if key != "all")
        return result

    def message(self, message_id: int) -> dict[str, object] | None:
        with self.session() as connection:
            row = connection.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
            return dict(row) if row else None

    def mark_opened(self, message_id: int) -> bool:
        with self.session() as connection:
            cursor = connection.execute(
                """
                UPDATE messages SET status='opened', error='', updated_at=?
                WHERE id=? AND status IN ('pending', 'error', 'test', 'opened')
                """,
                (now_iso(), message_id),
            )
            return bool(cursor.rowcount)

    def sent_today(self, account_id: int) -> int:
        """Ile wiadomości to konto wysłało dzisiaj (czas lokalny), do dziennego limitu."""
        today = datetime.now().astimezone().date().isoformat()
        with self.session() as connection:
            row = connection.execute(
                "SELECT COUNT(*) FROM messages WHERE account_id=? AND status IN ('sent','replied') "
                "AND substr(sent_at, 1, 10)=?",
                (account_id, today),
            ).fetchone()
            return int(row[0])

    def mark_browser_sent(self, message_id: int) -> bool:
        timestamp = now_iso()
        with self.session() as connection:
            cursor = connection.execute(
                """
                UPDATE messages
                SET status='sent', sent_at=?, updated_at=?, error='', message_id=''
                WHERE id=? AND status='opened'
                """,
                (timestamp, timestamp, message_id),
            )
            return bool(cursor.rowcount)
