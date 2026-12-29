"""5-Tier Memory System for MOA.

Tiers:
1. short_term  - Current conversation context
2. long_term   - User-approved persistent personal memories
3. working     - Active in-progress task state
4. environment - Device, UI, and user preferences
5. knowledge   - User-stored notes, documents, and reference facts

Features: CRUD, full-text search, category & importance filtering, deduplication,
optional AES-256-GCM encryption at rest, JSON export/import, and soft-delete tombstones for P2P sync.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional
from shared.schemas.models import MemoryEntry, MemoryTier, new_id, utc_now_iso
from core.security.crypto import LocalCrypto


class MemoryStore:
    def __init__(
        self,
        db_path: str | Path,
        device_id: str = "local",
        crypto: Optional[LocalCrypto] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.device_id = device_id
        self.crypto = crypto
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    memory_id TEXT PRIMARY KEY,
                    tier TEXT NOT NULL,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 3,
                    approved INTEGER NOT NULL DEFAULT 1,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    source_device TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_tier ON memories(tier, deleted);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_updated ON memories(updated_at);")

    def _enc(self, value: str) -> str:
        return self.crypto.encrypt_text(value) if self.crypto else value

    def _dec(self, value: str) -> str:
        return self.crypto.decrypt_text(value) if self.crypto else value

    def _row_to_entry(self, row: sqlite3.Row) -> MemoryEntry:
        return MemoryEntry(
            memory_id=row["memory_id"],
            tier=row["tier"],
            category=row["category"],
            title=self._dec(row["title"]),
            content=self._dec(row["content"]),
            importance=int(row["importance"]),
            approved=bool(row["approved"]),
            tags=json.loads(row["tags_json"]),
            source_device=row["source_device"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            deleted=bool(row["deleted"]),
        )

    def create(
        self,
        tier: MemoryTier | str,
        title: str,
        content: str,
        category: str = "general",
        importance: int = 3,
        approved: bool = True,
        tags: Optional[List[str]] = None,
        memory_id: Optional[str] = None,
    ) -> MemoryEntry:
        tier_val = tier.value if isinstance(tier, MemoryTier) else str(tier)
        if tier_val not in {t.value for t in MemoryTier}:
            raise ValueError(f"Unsupported memory tier: {tier_val}")
        importance = max(1, min(5, int(importance)))
        now = utc_now_iso()
        entry = MemoryEntry(
            memory_id=memory_id or new_id("mem"),
            tier=tier_val,
            category=category,
            title=title,
            content=content,
            importance=importance,
            approved=approved,
            tags=tags or [],
            source_device=self.device_id,
            created_at=now,
            updated_at=now,
            deleted=False,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO memories
                (memory_id, tier, category, title, content, importance, approved, tags_json,
                 source_device, created_at, updated_at, deleted)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    entry.memory_id,
                    entry.tier,
                    entry.category,
                    self._enc(entry.title),
                    self._enc(entry.content),
                    entry.importance,
                    1 if entry.approved else 0,
                    json.dumps(entry.tags, ensure_ascii=False),
                    entry.source_device,
                    entry.created_at,
                    entry.updated_at,
                ),
            )
        return entry

    def get(self, memory_id: str, include_deleted: bool = False) -> Optional[MemoryEntry]:
        q = "SELECT * FROM memories WHERE memory_id = ?"
        if not include_deleted:
            q += " AND deleted = 0"
        with self._connect() as conn:
            row = conn.execute(q, (memory_id,)).fetchone()
        return self._row_to_entry(row) if row else None

    def list_memories(
        self,
        tier: Optional[MemoryTier | str] = None,
        category: Optional[str] = None,
        min_importance: int = 1,
        only_approved: bool = False,
        include_deleted: bool = False,
        limit: int = 200,
    ) -> List[MemoryEntry]:
        clauses = ["importance >= ?"]
        params: List[object] = [min_importance]
        if not include_deleted:
            clauses.append("deleted = 0")
        if tier is not None:
            clauses.append("tier = ?")
            params.append(tier.value if isinstance(tier, MemoryTier) else str(tier))
        if category:
            clauses.append("category = ?")
            params.append(category)
        if only_approved:
            clauses.append("approved = 1")

        sql = (
            f"SELECT * FROM memories WHERE {' AND '.join(clauses)} "
            f"ORDER BY importance DESC, updated_at DESC LIMIT ?"
        )
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def search(
        self, query: str, tier: Optional[MemoryTier | str] = None, limit: int = 50
    ) -> List[MemoryEntry]:
        """Decrypted in-memory keyword + tag search (works even when AES-256-GCM is enabled)."""
        q_lower = query.strip().lower()
        candidates = self.list_memories(tier=tier, limit=1000)
        if not q_lower:
            return candidates[:limit]

        scored = []
        tokens = [t for t in q_lower.split() if t]
        for entry in candidates:
            haystack = " ".join(
                [entry.title, entry.content, entry.category, " ".join(entry.tags)]
            ).lower()
            hits = sum(1 for tok in tokens if tok in haystack)
            if hits > 0:
                score = hits * 10 + entry.importance
                scored.append((score, entry))
        scored.sort(key=lambda item: (item[0], item[1].updated_at), reverse=True)
        return [e for _, e in scored[:limit]]

    def update(
        self,
        memory_id: str,
        title: Optional[str] = None,
        content: Optional[str] = None,
        category: Optional[str] = None,
        importance: Optional[int] = None,
        approved: Optional[bool] = None,
        tags: Optional[List[str]] = None,
    ) -> Optional[MemoryEntry]:
        existing = self.get(memory_id)
        if not existing:
            return None
        updated = MemoryEntry(
            memory_id=existing.memory_id,
            tier=existing.tier,
            category=category if category is not None else existing.category,
            title=title if title is not None else existing.title,
            content=content if content is not None else existing.content,
            importance=max(1, min(5, int(importance))) if importance is not None else existing.importance,
            approved=approved if approved is not None else existing.approved,
            tags=tags if tags is not None else existing.tags,
            source_device=self.device_id,
            created_at=existing.created_at,
            updated_at=utc_now_iso(),
            deleted=False,
        )
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE memories
                SET category=?, title=?, content=?, importance=?, approved=?, tags_json=?,
                    source_device=?, updated_at=?
                WHERE memory_id=?
                """,
                (
                    updated.category,
                    self._enc(updated.title),
                    self._enc(updated.content),
                    updated.importance,
                    1 if updated.approved else 0,
                    json.dumps(updated.tags, ensure_ascii=False),
                    updated.source_device,
                    updated.updated_at,
                    updated.memory_id,
                ),
            )
        return updated

    def delete(self, memory_id: str, hard: bool = False) -> bool:
        with self._connect() as conn:
            if hard:
                cur = conn.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,))
            else:
                cur = conn.execute(
                    "UPDATE memories SET deleted = 1, updated_at = ?, source_device = ? WHERE memory_id = ?",
                    (utc_now_iso(), self.device_id, memory_id),
                )
            return cur.rowcount > 0

    def deduplicate(self, tier: Optional[MemoryTier | str] = None) -> int:
        """Remove exact normalized-content duplicates, keeping highest importance / newest."""
        entries = self.list_memories(tier=tier, limit=5000)
        seen: Dict[tuple[str, str], MemoryEntry] = {}
        removed = 0
        for entry in entries:
            key = (entry.tier, " ".join(entry.content.lower().split()))
            if key in seen:
                self.delete(entry.memory_id, hard=False)
                removed += 1
            else:
                seen[key] = entry
        return removed

    def export_json(self, include_deleted: bool = False) -> str:
        entries = self.list_memories(include_deleted=include_deleted, limit=10000)
        payload = {
            "schema": "moa_memory_export_v1",
            "exported_at": utc_now_iso(),
            "device_id": self.device_id,
            "count": len(entries),
            "memories": [e.to_dict() for e in entries],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def import_json(self, json_text: str) -> int:
        data = json.loads(json_text)
        items = data.get("memories", [])
        imported = 0
        for item in items:
            entry = MemoryEntry.from_dict(item)
            if entry.deleted:
                self.delete(entry.memory_id, hard=False)
                continue
            self.create(
                tier=entry.tier,
                title=entry.title,
                content=entry.content,
                category=entry.category,
                importance=entry.importance,
                approved=entry.approved,
                tags=entry.tags,
                memory_id=entry.memory_id,
            )
            imported += 1
        return imported
