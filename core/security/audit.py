"""SQLite-backed execution and security audit log."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List
from shared.schemas.models import AuditLogEntry, new_id, utc_now_iso


class AuditLogger:
    def __init__(self, db_path: str | Path, device_id: str = "local") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.device_id = device_id
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    log_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    device_id TEXT NOT NULL
                )
                """
            )

    def record(
        self,
        action: str,
        status: str,
        detail: str,
        risk_level: str = "low",
        actor: str = "moa_agent",
    ) -> AuditLogEntry:
        entry = AuditLogEntry(
            log_id=new_id("log"),
            timestamp=utc_now_iso(),
            actor=actor,
            action=action,
            status=status,
            risk_level=risk_level,
            detail=detail,
            device_id=self.device_id,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (log_id, timestamp, actor, action, status, risk_level, detail, device_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.log_id,
                    entry.timestamp,
                    entry.actor,
                    entry.action,
                    entry.status,
                    entry.risk_level,
                    entry.detail,
                    entry.device_id,
                ),
            )
        return entry

    def recent(self, limit: int = 100) -> List[AuditLogEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        return [AuditLogEntry(**dict(r)) for r in rows]
