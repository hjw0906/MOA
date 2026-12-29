"""Local-first P2P LAN Sync Node (HTTP server + client + offline queue + LWW merge)."""
from __future__ import annotations

import json
import sqlite3
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from core.security.crypto import DeviceAuth
from shared.protocols.sync_protocol import (
    SYNC_CATEGORIES,
    SyncEnvelope,
    SyncRecord,
    merge_record_sets,
)
from shared.schemas.models import DevicePeer, utc_now_iso
from .crypto_transport import SyncCryptoTransport


class PeerSyncNode:
    def __init__(
        self,
        db_path: str | Path,
        device_id: str,
        device_name: str,
        platform: str,
        shared_secret: str,
        listen_host: str = "0.0.0.0",
        listen_port: int = 8765,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.device_id = device_id
        self.device_name = device_name
        self.platform = platform
        self.shared_secret = shared_secret
        self.transport = SyncCryptoTransport(shared_secret)
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.enabled_categories: List[str] = list(SYNC_CATEGORIES)
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_records (
                    record_id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source_device TEXT NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_peers (
                    device_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    endpoint_url TEXT NOT NULL,
                    shared_secret_hash TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    ai_status TEXT NOT NULL,
                    active_model TEXT NOT NULL,
                    trusted INTEGER NOT NULL DEFAULT 1,
                    sync_categories_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS offline_queue (
                    queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    peer_device_id TEXT NOT NULL,
                    queued_at TEXT NOT NULL
                )
                """
            )

    def put_local_record(
        self,
        record_id: str,
        category: str,
        payload: Dict[str, object],
        deleted: bool = False,
        updated_at: Optional[str] = None,
    ) -> SyncRecord:
        rec = SyncRecord(
            record_id=record_id,
            category=category,
            payload=payload,
            updated_at=updated_at or utc_now_iso(),
            source_device=self.device_id,
            deleted=deleted,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sync_records
                (record_id, category, payload_json, updated_at, source_device, deleted)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.record_id,
                    rec.category,
                    json.dumps(rec.payload, ensure_ascii=False),
                    rec.updated_at,
                    rec.source_device,
                    1 if rec.deleted else 0,
                ),
            )
        return rec

    def get_all_records(self) -> Dict[str, SyncRecord]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM sync_records").fetchall()
        out: Dict[str, SyncRecord] = {}
        for r in rows:
            out[r["record_id"]] = SyncRecord(
                record_id=r["record_id"],
                category=r["category"],
                payload=json.loads(r["payload_json"]),
                updated_at=r["updated_at"],
                source_device=r["source_device"],
                deleted=bool(r["deleted"]),
            )
        return out

    def _save_records(self, records: Dict[str, SyncRecord]) -> None:
        with self._lock, self._connect() as conn:
            for rec in records.values():
                conn.execute(
                    """
                    INSERT OR REPLACE INTO sync_records
                    (record_id, category, payload_json, updated_at, source_device, deleted)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec.record_id,
                        rec.category,
                        json.dumps(rec.payload, ensure_ascii=False),
                        rec.updated_at,
                        rec.source_device,
                        1 if rec.deleted else 0,
                    ),
                )

    def register_peer(self, peer: DevicePeer) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sync_peers
                (device_id, name, platform, endpoint_url, shared_secret_hash, last_seen,
                 ai_status, active_model, trusted, sync_categories_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    peer.device_id,
                    peer.name,
                    peer.platform,
                    peer.endpoint_url.rstrip("/"),
                    peer.shared_secret_hash or DeviceAuth.hash_secret(self.shared_secret),
                    peer.last_seen,
                    peer.ai_status,
                    peer.active_model,
                    1 if peer.trusted else 0,
                    json.dumps(peer.sync_categories),
                ),
            )

    def list_peers(self) -> List[DevicePeer]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM sync_peers ORDER BY last_seen DESC").fetchall()
        return [
            DevicePeer(
                device_id=r["device_id"],
                name=r["name"],
                platform=r["platform"],
                endpoint_url=r["endpoint_url"],
                shared_secret_hash=r["shared_secret_hash"],
                last_seen=r["last_seen"],
                ai_status=r["ai_status"],
                active_model=r["active_model"],
                trusted=bool(r["trusted"]),
                sync_categories=json.loads(r["sync_categories_json"]),
            )
            for r in rows
        ]

    def handle_incoming_envelope(self, envelope: SyncEnvelope) -> Tuple[SyncEnvelope, Dict[str, int]]:
        incoming = self.transport.unpack(envelope)
        local_map = self.get_all_records()
        merged, stats = merge_record_sets(local_map, incoming, self.enabled_categories)
        self._save_records(merged)
        outbound = [r for r in merged.values() if r.category in self.enabled_categories]
        reply_env = self.transport.pack(self.device_id, self.device_name, self.platform, outbound)
        return reply_env, stats

    def sync_with_peer(self, peer: DevicePeer, timeout: float = 5.0) -> Dict[str, object]:
        local_map = self.get_all_records()
        allowed = [c for c in self.enabled_categories if c in peer.sync_categories]
        outbound = [r for r in local_map.values() if r.category in allowed]
        env = self.transport.pack(self.device_id, self.device_name, self.platform, outbound)

        url = f"{peer.endpoint_url.rstrip('/')}/moa/sync"
        req = urllib.request.Request(
            url,
            data=json.dumps(env.to_dict()).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                reply_data = json.loads(resp.read().decode("utf-8"))
            reply_env = SyncEnvelope.from_dict(reply_data["envelope"])
            incoming = self.transport.unpack(reply_env)
            merged, stats = merge_record_sets(local_map, incoming, allowed)
            self._save_records(merged)
            self._clear_offline_queue(peer.device_id)
            return {"ok": True, "peer": peer.name, "stats": stats}
        except Exception as exc:
            self._enqueue_offline(peer.device_id)
            return {"ok": False, "peer": peer.name, "queued_offline": True, "error": str(exc)}

    def _enqueue_offline(self, peer_device_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO offline_queue (peer_device_id, queued_at) VALUES (?, ?)",
                (peer_device_id, utc_now_iso()),
            )

    def _clear_offline_queue(self, peer_device_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM offline_queue WHERE peer_device_id = ?", (peer_device_id,))

    def pending_offline_count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM offline_queue").fetchone()
        return int(row["cnt"]) if row else 0

    def start_server(self) -> int:
        node = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_GET(self):
                if self.path == "/moa/health":
                    body = json.dumps(
                        {
                            "status": "ok",
                            "device_id": node.device_id,
                            "name": node.device_name,
                            "platform": node.platform,
                        }
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                if self.path != "/moa/sync":
                    self.send_response(404)
                    self.end_headers()
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(length)
                    env = SyncEnvelope.from_dict(json.loads(raw.decode("utf-8")))
                    reply_env, stats = node.handle_incoming_envelope(env)
                    resp_body = json.dumps(
                        {"ok": True, "envelope": reply_env.to_dict(), "stats": stats}
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(resp_body)
                except Exception as exc:
                    err_body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(err_body)

        self._server = ThreadingHTTPServer((self.listen_host, self.listen_port), Handler)
        actual_port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return actual_port

    def stop_server(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
