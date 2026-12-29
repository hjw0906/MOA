"""Unified data schemas shared across MOA desktop, core, and sync layers.
Mirrors mobile/android/.../core/MoaModels.kt field-for-field for P2P sync compatibility.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}_{uid}" if prefix else uid


class PlatformType(str, Enum):
    WINDOWS = "windows"
    ANDROID_PHONE = "android_phone"
    ANDROID_TABLET = "android_tablet"
    LINUX = "linux"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TaskStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    RUNNING = "running"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class MemoryTier(str, Enum):
    SHORT_TERM = "short_term"
    LONG_TERM = "long_term"
    WORKING = "working"
    ENVIRONMENT = "environment"
    KNOWLEDGE = "knowledge"


@dataclass
class HardwareProfile:
    platform: str
    os_version: str
    cpu_model: str
    cpu_cores: int
    ram_total_gb: float
    ram_available_gb: float
    gpu_name: Optional[str] = None
    vram_total_gb: float = 0.0
    vram_free_gb: float = 0.0
    disk_free_gb: float = 0.0
    detected_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ModelSpec:
    model_id: str
    display_name: str
    backend: str
    parameter_size: str
    quantization: str
    min_vram_gb: float
    min_ram_gb: float
    context_length: int
    supports_vision: bool = False
    supports_tools: bool = True
    installed: bool = False
    size_bytes: int = 0
    platform_targets: List[str] = field(default_factory=lambda: ["windows"])
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TaskStep:
    step_id: str
    index: int
    title: str
    description: str
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    risk_level: str = RiskLevel.LOW.value
    requires_approval: bool = False
    requires_double_confirm: bool = False
    status: str = TaskStatus.PENDING.value
    output: Optional[str] = None
    error: Optional[str] = None
    retries: int = 0
    max_retries: int = 2
    verification_note: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TaskPlan:
    task_id: str
    user_command: str
    summary: str
    steps: List[TaskStep] = field(default_factory=list)
    status: str = TaskStatus.PENDING.value
    device_id: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    final_report: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "user_command": self.user_command,
            "summary": self.summary,
            "steps": [s.to_dict() for s in self.steps],
            "status": self.status,
            "device_id": self.device_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "final_report": self.final_report,
        }


@dataclass
class MemoryEntry:
    memory_id: str
    tier: str
    category: str
    title: str
    content: str
    importance: int = 3  # 1 (low) to 5 (critical)
    approved: bool = True
    tags: List[str] = field(default_factory=list)
    source_device: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    deleted: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MemoryEntry":
        return cls(
            memory_id=data["memory_id"],
            tier=data["tier"],
            category=data.get("category", "general"),
            title=data.get("title", ""),
            content=data["content"],
            importance=int(data.get("importance", 3)),
            approved=bool(data.get("approved", True)),
            tags=list(data.get("tags", [])),
            source_device=data.get("source_device", ""),
            created_at=data.get("created_at", utc_now_iso()),
            updated_at=data.get("updated_at", utc_now_iso()),
            deleted=bool(data.get("deleted", False)),
        )


@dataclass
class ApprovalRequest:
    request_id: str
    task_id: str
    step_id: str
    action_title: str
    action_detail: str
    risk_level: str
    double_confirm: bool = False
    reason: str = ""
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DevicePeer:
    device_id: str
    name: str
    platform: str
    endpoint_url: str
    shared_secret_hash: str
    last_seen: str = field(default_factory=utc_now_iso)
    ai_status: str = "ready"
    active_model: str = ""
    trusted: bool = True
    sync_categories: List[str] = field(
        default_factory=lambda: ["settings", "persona", "long_term_memory", "tasks", "tools"]
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScreenContext:
    captured_at: str
    active_window: str
    ocr_text: str
    ui_elements: List[Dict[str, Any]] = field(default_factory=list)
    image_path: Optional[str] = None
    injection_warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AuditLogEntry:
    log_id: str
    timestamp: str
    actor: str
    action: str
    status: str
    risk_level: str
    detail: str
    device_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
