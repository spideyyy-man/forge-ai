"""Durable local WebSocket inbox and encrypted outbox."""
import base64
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class DeviceInboxStore:
    """Conservative at-most-once dispatch guard and encrypted outgoing queue."""

    def __init__(self, path: str | Path, encryption_secret: str = ""):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        key = base64.urlsafe_b64encode(hashlib.sha256(str(encryption_secret or "").encode("utf-8")).digest())
        self._fernet = Fernet(key)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS inbound_messages (
                    message_id TEXT PRIMARY KEY,
                    payload_hash TEXT NOT NULL,
                    message_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    processed_at TEXT
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS ix_inbound_messages_status ON inbound_messages(status)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS outbound_messages (
                    message_id TEXT PRIMARY KEY,
                    payload_hash TEXT NOT NULL,
                    message_type TEXT NOT NULL,
                    encrypted_payload BLOB NOT NULL,
                    replay_safe INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    acknowledged_at TEXT
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS ix_outbound_messages_status ON outbound_messages(status)")
            now = datetime.now(timezone.utc)
            db.execute(
                "DELETE FROM outbound_messages WHERE status = 'ACKED' AND created_at < ?",
                ((now - timedelta(days=30)).isoformat(),),
            )
            db.execute(
                "DELETE FROM inbound_messages WHERE status = 'PROCESSED' AND created_at < ?",
                ((now - timedelta(days=90)).isoformat(),),
            )

    def _connect(self):
        db = sqlite3.connect(str(self.path), timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=10000")
        return db

    @staticmethod
    def _hash(message: dict) -> str:
        encoded = json.dumps(message, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def claim(self, message: dict) -> str:
        message_id = message.get("message_id")
        if not isinstance(message_id, str) or not message_id or len(message_id) > 64:
            return "invalid"
        digest = self._hash(message)
        with self._connect() as db:
            row = db.execute(
                "SELECT payload_hash, status FROM inbound_messages WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            if row:
                if row[0] != digest:
                    return "conflict"
                return "processed" if row[1] == "PROCESSED" else "uncertain"
            db.execute(
                """INSERT INTO inbound_messages
                   (message_id, payload_hash, message_type, status, created_at)
                   VALUES (?, ?, ?, 'PROCESSING', ?)""",
                (message_id, digest, str(message.get("type", "unknown"))[:80], datetime.now(timezone.utc).isoformat()),
            )
            return "new"

    def complete(self, message_id: str) -> None:
        with self._connect() as db:
            db.execute(
                """UPDATE inbound_messages SET status = 'PROCESSED', processed_at = ?
                   WHERE message_id = ? AND status = 'PROCESSING'""",
                (datetime.now(timezone.utc).isoformat(), message_id),
            )

    def mark_uncertain(self, message_id: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE inbound_messages SET status = 'UNCERTAIN' WHERE message_id = ? AND status = 'PROCESSING'",
                (message_id,),
            )

    def enqueue(self, message: dict, *, replay_safe: bool) -> None:
        message_id = message.get("message_id")
        if not isinstance(message_id, str) or not message_id or len(message_id) > 64:
            raise ValueError("A valid message_id is required for durable outbound delivery")
        encoded = json.dumps(message, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        encrypted = self._fernet.encrypt(encoded.encode("utf-8"))
        with self._connect() as db:
            row = db.execute(
                "SELECT payload_hash FROM outbound_messages WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            if row:
                if row[0] != digest:
                    raise ValueError("message_id was reused with a different outbound payload")
                return
            db.execute(
                """INSERT INTO outbound_messages
                   (message_id, payload_hash, message_type, encrypted_payload, replay_safe, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'PENDING', ?)""",
                (message_id, digest, str(message.get("type", "unknown"))[:80], encrypted,
                 1 if replay_safe else 0, datetime.now(timezone.utc).isoformat()),
            )

    def mark_attempt(self, message_id: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE outbound_messages SET attempts = attempts + 1 WHERE message_id = ? AND status = 'PENDING'",
                (message_id,),
            )

    def acknowledge(self, message_id: str, status: str) -> None:
        if status not in {"processed", "duplicate", "uncertain"}:
            return
        with self._connect() as db:
            db.execute(
                """UPDATE outbound_messages SET status = ?, acknowledged_at = ?
                   WHERE message_id = ? AND status = 'PENDING'""",
                ("UNCERTAIN" if status == "uncertain" else "ACKED",
                 datetime.now(timezone.utc).isoformat(), message_id),
            )

    def replayable(self, limit: int = 100) -> list[dict]:
        messages = []
        with self._connect() as db:
            rows = db.execute(
                """SELECT message_id, encrypted_payload FROM outbound_messages
                   WHERE status = 'PENDING' AND (replay_safe = 1 OR attempts = 0)
                   ORDER BY created_at ASC LIMIT ?""",
                (limit,),
            ).fetchall()
            for message_id, encrypted in rows:
                try:
                    messages.append(json.loads(self._fernet.decrypt(encrypted).decode("utf-8")))
                except (InvalidToken, ValueError, json.JSONDecodeError):
                    db.execute(
                        "UPDATE outbound_messages SET status = 'UNCERTAIN' WHERE message_id = ?",
                        (message_id,),
                    )
        return messages

    def mark_ambiguous(self) -> None:
        with self._connect() as db:
            db.execute(
                """UPDATE outbound_messages SET status = 'UNCERTAIN'
                   WHERE status = 'PENDING' AND replay_safe = 0 AND attempts > 0"""
            )
