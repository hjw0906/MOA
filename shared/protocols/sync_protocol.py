"""Canonical P2P Sync Protocol (v1) shared by Windows and Android MOA nodes.

Design principles:
- Local-first: every node works 100% offline; sync is optional peer-to-peer over LAN.
- Encrypted in transit: AES-256-GCM authenticated payload with per-message random nonce
  and HMAC-SHA256 device authentication header.
- Conflict resolution: Last-Write-Wins (LWW) using UTC ISO-8601 timestamps with
  deterministic device_id tie-breaker, plus soft-delete tombstones so deletions propagate.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Tuple
from shared.schemas.models import utc_now_iso

SYNC_PROTOCOL_VERSION = "1.0"

SYNC_CATEGORIES = (
    "settings",
    "persona",
    "long_term_memory",
    "conversations",
    "tasks",
    "devices",
    "tools",
)


@dataclass
class SyncRecord:
    record_id: str
    category: str
    payload: Dict[str, Any]
    updated_at: str
    source_device: str
    deleted: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SyncRecord":
        return cls(
            record_id=data["record_id"],
            category=data["category"],
            payload=dict(data.get("payload", {})),
            updated_at=data["updated_at"],
            source_device=data.get("source_device", ""),
            deleted=bool(data.get("deleted", False)),
        )


@dataclass
class SyncEnvelope:
    protocol_version: str
    sender_device_id: str
    sender_name: str
    sender_platform: str
    sent_at: str
    nonce_b64: str
    ciphertext_b64: str
    mac_hex: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SyncEnvelope":
        return cls(
            protocol_version=data.get("protocol_version", SYNC_PROTOCOL_VERSION),
            sender_device_id=data["sender_device_id"],
            sender_name=data.get("sender_name", "unknown"),
            sender_platform=data.get("sender_platform", "unknown"),
            sent_at=data.get("sent_at", utc_now_iso()),
            nonce_b64=data["nonce_b64"],
            ciphertext_b64=data["ciphertext_b64"],
            mac_hex=data["mac_hex"],
        )


def resolve_lww_conflict(
    local_record: SyncRecord | None, incoming_record: SyncRecord
) -> Tuple[SyncRecord, str]:
    """Resolve a conflict between a local record and an incoming peer record.

    Returns (winning_record, resolution_reason).
    """
    if local_record is None:
        return incoming_record, "inserted_new"

    if incoming_record.updated_at > local_record.updated_at:
        return incoming_record, "incoming_newer"
    if incoming_record.updated_at < local_record.updated_at:
        return local_record, "local_newer"

    # Deterministic tie-breaker when timestamps are identical
    if incoming_record.source_device > local_record.source_device:
        return incoming_record, "tie_breaker_incoming"
    return local_record, "tie_breaker_local"


def merge_record_sets(
    local_map: Dict[str, SyncRecord],
    incoming_records: List[SyncRecord],
    allowed_categories: List[str],
) -> Tuple[Dict[str, SyncRecord], Dict[str, int]]:
    """Merge incoming sync records into local_map honoring allowed_categories."""
    allowed = set(allowed_categories)
    merged = dict(local_map)
    stats = {"inserted": 0, "updated": 0, "skipped_older": 0, "filtered_category": 0}

    for inc in incoming_records:
        if inc.category not in allowed:
            stats["filtered_category"] += 1
            continue
        existing = merged.get(inc.record_id)
        winner, reason = resolve_lww_conflict(existing, inc)
        merged[inc.record_id] = winner
        if reason == "inserted_new":
            stats["inserted"] += 1
        elif reason in ("incoming_newer", "tie_breaker_incoming"):
            stats["updated"] += 1
        else:
            stats["skipped_older"] += 1

    return merged, stats
