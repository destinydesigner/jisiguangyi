"""Durable requests and delivery state. Callers supply authenticated identities."""

import json
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing_extensions import TypedDict
from uuid import uuid4

KINDS = {"request_cross_check", "submit_feedback"}
TIMESTAMPS = ("created_at", "delivered_at", "replied_at")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class RequestStatus(TypedDict):
    request_id: str
    persistence: str
    delivery: str
    review: str
    response: str | None
    grants_authorization: bool
    created_at: str | None
    delivered_at: str | None
    replied_at: str | None


class Conflict(ValueError):
    pass


class RateLimited(ValueError):
    pass


class Replay(Conflict):
    pass


def encode(value: dict) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


class Store:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS requests (
                    id TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    destination TEXT,
                    delivery TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt REAL NOT NULL DEFAULT 0,
                    lease TEXT,
                    reply TEXT,
                    created_at TEXT,
                    delivered_at TEXT,
                    replied_at TEXT,
                    UNIQUE(owner, kind, idem_key)
                );
                CREATE INDEX IF NOT EXISTS delivery_due
                    ON requests(destination, delivery, next_attempt);
                CREATE TABLE IF NOT EXISTS limits (
                    principal TEXT PRIMARY KEY,
                    window INTEGER NOT NULL,
                    calls INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reply_messages (
                    id TEXT PRIMARY KEY,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS reply_expiry ON reply_messages(expires_at);
            """)
        with self.transaction() as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(requests)")}
            for name in TIMESTAMPS:
                if name not in columns:
                    db.execute(f"ALTER TABLE requests ADD COLUMN {name} TEXT")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def rate_limit(self, principal: str, calls_per_minute: int) -> None:
        window = int(time.time() // 60)
        with self.transaction() as db:
            row = db.execute("""
                INSERT INTO limits VALUES (?, ?, 1)
                ON CONFLICT(principal) DO UPDATE SET
                    calls = CASE WHEN window = excluded.window THEN calls + 1 ELSE 1 END,
                    window = excluded.window
                RETURNING calls
            """, (principal, window)).fetchone()
            if row["calls"] > calls_per_minute:
                raise RateLimited("Rate limit exceeded")

    def submit(self, owner: str, kind: str, key: str, payload: dict,
               destination: str | None = None) -> RequestStatus:
        if kind not in KINDS or not isinstance(key, str) or not 1 <= len(key) <= 128:
            raise ValueError("Invalid request kind or idempotency key")
        if set(payload) - {"summary", "observations", "assumptions", "question"}:
            raise ValueError("Unexpected request field")
        if any(not isinstance(value, str) for value in payload.values()):
            raise ValueError("Request fields must be text")
        if not payload.get("summary", "").strip():
            raise ValueError("Summary is required")
        data = encode(payload)
        if len(data) > 16_384:
            raise ValueError("Request is too large")
        with self.transaction() as db:
            row = db.execute("""
                SELECT * FROM requests WHERE owner = ? AND kind = ? AND idem_key = ?
            """, (owner, kind, key)).fetchone()
            if row:
                if row["payload"] != data:
                    raise Conflict("Idempotency key already used with different content")
                return self.status(row)
            row = db.execute("""
                INSERT INTO requests (id, owner, kind, idem_key, payload, destination, delivery, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *
            """, (uuid4().hex, owner, kind, key, data, destination,
                  "pending" if destination else "disabled", utc_now())).fetchone()
            return self.status(row)

    @staticmethod
    def status(row: sqlite3.Row) -> RequestStatus:
        return {
            "request_id": row["id"],
            "persistence": "stored",
            "delivery": row["delivery"],
            "review": "responded" if row["reply"] is not None else "pending",
            "response": row["reply"],
            "grants_authorization": False,
            "created_at": row["created_at"],
            "delivered_at": row["delivered_at"],
            "replied_at": row["replied_at"],
        }

    def get(self, owner: str, request_id: str) -> RequestStatus | None:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT * FROM requests WHERE owner = ? AND id = ?", (owner, request_id)
            ).fetchone()
            return self.status(row) if row else None

    def reply(self, request_id: str, destination: str, response: str,
              *, message_id: str | None = None) -> bool:
        if not isinstance(response, str) or not response.strip() or len(encode({"response": response})) > 16_384:
            raise ValueError("Invalid response text")
        with self.transaction() as db:
            if message_id is not None:
                now = time.time()
                db.execute("DELETE FROM reply_messages WHERE expires_at < ?", (now,))
                # A verified timestamp can be up to five minutes ahead of receipt.
                inserted = db.execute(
                    "INSERT OR IGNORE INTO reply_messages VALUES (?, ?)",
                    (message_id, now + 610),
                )
                if inserted.rowcount == 0:
                    raise Replay("Reply message was already processed")
            row = db.execute("""
                SELECT reply FROM requests WHERE id = ? AND destination = ? AND attempts > 0
            """, (request_id, destination)).fetchone()
            if row is None:
                return False
            if row["reply"] is not None and row["reply"] != response:
                raise Conflict("Request already has a different response")
            if row["reply"] is None:
                db.execute("UPDATE requests SET reply = ?, replied_at = ? WHERE id = ?",
                           (response, utc_now(), request_id))
            return True

    def claim(self, destination: str, now: float, max_attempts: int, lease_seconds: float) -> dict | None:
        with self.transaction() as db:
            db.execute("""
                UPDATE requests SET delivery = 'failed', lease = NULL
                WHERE delivery = 'pending' AND
                      (destination <> ? OR (next_attempt <= ? AND attempts >= ?))
            """, (destination, now, max_attempts))
            row = db.execute("""
                UPDATE requests
                SET attempts = attempts + 1, lease = ?, next_attempt = ?
                WHERE id = (
                    SELECT id FROM requests WHERE destination = ? AND delivery = 'pending'
                    AND next_attempt <= ? ORDER BY next_attempt, rowid LIMIT 1
                ) RETURNING id, kind, payload, attempts, lease
            """, (uuid4().hex, now + lease_seconds, destination, now)).fetchone()
            return dict(row) if row else None

    def fail_unconfigured_delivery(self) -> None:
        with self.transaction() as db:
            db.execute("UPDATE requests SET delivery = 'failed', lease = NULL WHERE delivery = 'pending'")

    def finish(self, request_id: str, lease: str, delivered: bool,
               max_attempts: int, retry_at: float) -> bool:
        with self.transaction() as db:
            cursor = db.execute("""
                UPDATE requests
                SET delivery = CASE WHEN ? THEN 'delivered'
                                    WHEN attempts >= ? THEN 'failed' ELSE 'pending' END,
                    next_attempt = ?, lease = NULL, delivered_at = ?
                WHERE id = ? AND lease = ? AND delivery = 'pending'
            """, (delivered, max_attempts, retry_at, utc_now() if delivered else None,
                  request_id, lease))
            return cursor.rowcount == 1
