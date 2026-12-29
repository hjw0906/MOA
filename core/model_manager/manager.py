"""Model Manager with swappable backends, hardware-aware sizing, user approval gate, and benchmarking."""
from __future__ import annotations

from typing import Dict, List, Optional
from shared.schemas.models import (
    ApprovalRequest,
    HardwareProfile,
    ModelSpec,
    RiskLevel,
    new_id,
)
from core.hardware.detector import HardwareDetector
from core.security.approval import ApprovalManager
from core.security.audit import AuditLogger
from .base import ChatMessage, GenerationResult, ModelBackend, ProgressCallback
from .ollama_backend import OllamaBackend


DEFAULT_MODEL_CATALOG: List[ModelSpec] = [
    ModelSpec(
        model_id="qwen3-vl:4b",
        display_name="Qwen3-VL 4B (Vision + Agent)",
        backend="ollama",
        parameter_size="4B",
        quantization="Q4_K_M",
        min_vram_gb=5.0,
        min_ram_gb=8.0,
        context_length=4096,
        supports_vision=True,
        supports_tools=True,
        platform_targets=["windows"],
        notes="Primary recommended model for NVIDIA RTX 4060 Ti 8GB VRAM.",
    ),
    ModelSpec(
        model_id="qwen3-vl:2b",
        display_name="Qwen3-VL 2B (Fast Vision + Agent)",
        backend="ollama",
        parameter_size="2B",
        quantization="Q4_K_M",
        min_vram_gb=3.0,
        min_ram_gb=6.0,
        context_length=4096,
        supports_vision=True,
        supports_tools=True,
        platform_targets=["windows", "android"],
        notes="Fast multimodal model leaving generous VRAM/RAM headroom.",
    ),
    ModelSpec(
        model_id="qwen2.5:7b",
        display_name="Qwen 2.5 7B Instruct (Text/Coding)",
        backend="ollama",
        parameter_size="7B",
        quantization="Q4_K_M",
        min_vram_gb=6.0,
        min_ram_gb=12.0,
        context_length=8192,
        supports_vision=False,
        supports_tools=True,
        platform_targets=["windows"],
        notes="High-accuracy Korean & tool-calling text model for 8GB VRAM.",
    ),
    ModelSpec(
        model_id="qwen2.5:3b",
        display_name="Qwen 2.5 3B Instruct (Compact)",
        backend="ollama",
        parameter_size="3B",
        quantization="Q4_K_M",
        min_vram_gb=3.0,
        min_ram_gb=6.0,
        context_length=4096,
        supports_vision=False,
        supports_tools=True,
        platform_targets=["windows", "android"],
        notes="Balanced lightweight model for CPU fallback or mobile.",
    ),
]


class ModelManager:
    def __init__(
        self,
        backend: Optional[ModelBackend] = None,
        approval_manager: Optional[ApprovalManager] = None,
        audit_logger: Optional[AuditLogger] = None,
        active_model: str = "qwen3-vl:4b",
    ) -> None:
        self.backend: ModelBackend = backend or OllamaBackend()
        self.approval_manager = approval_manager or ApprovalManager()
        self.audit = audit_logger
        self.active_model = active_model
        self.catalog: Dict[str, ModelSpec] = {m.model_id: m for m in DEFAULT_MODEL_CATALOG}
        self.model_settings: Dict[str, Dict[str, object]] = {
            "qwen3-vl:4b": {"temperature": 0.3, "num_ctx": 4096},
            "qwen3-vl:2b": {"temperature": 0.3, "num_ctx": 4096},
        }

    def register_custom_model(self, spec: ModelSpec) -> None:
        self.catalog[spec.model_id] = spec

    def detect_hardware_and_recommend(self) -> Dict[str, object]:
        hw: HardwareProfile = HardwareDetector.detect()
        rec = HardwareDetector.recommend_pc_profile(hw)
        return {"hardware": hw.to_dict(), "recommendation": rec}

    def list_models(self) -> List[ModelSpec]:
        installed_map = {
            str(m["model_id"]): int(m.get("size_bytes", 0))
            for m in self.backend.list_installed_models()
        }
        result: List[ModelSpec] = []
        seen = set()
        for mid, spec in self.catalog.items():
            seen.add(mid)
            is_inst = mid in installed_map or f"{mid}:latest" in installed_map
            size = installed_map.get(mid, installed_map.get(f"{mid}:latest", 0))
            spec.installed = is_inst
            spec.size_bytes = size
            result.append(spec)

        for inst_id, size in installed_map.items():
            base_id = inst_id[:-7] if inst_id.endswith(":latest") else inst_id
            if inst_id not in seen and base_id not in seen:
                result.append(
                    ModelSpec(
                        model_id=inst_id,
                        display_name=inst_id,
                        backend=self.backend.name,
                        parameter_size="custom",
                        quantization="local",
                        min_vram_gb=2.0,
                        min_ram_gb=4.0,
                        context_length=4096,
                        supports_vision=("vl" in inst_id.lower() or "vision" in inst_id.lower()),
                        supports_tools=True,
                        installed=True,
                        size_bytes=size,
                    )
                )
        return result

    def set_active_model(self, model_id: str) -> None:
        self.active_model = model_id
        if self.audit:
            self.audit.record("switch_model", "ok", f"Active model set to {model_id}")

    def update_model_settings(self, model_id: str, temperature: float, num_ctx: int) -> None:
        self.model_settings[model_id] = {
            "temperature": max(0.0, min(1.5, float(temperature))),
            "num_ctx": max(512, min(32768, int(num_ctx))),
        }

    def get_model_settings(self, model_id: str) -> Dict[str, object]:
        return self.model_settings.get(model_id, {"temperature": 0.3, "num_ctx": 4096})

    def install_model(
        self, model_id: str, progress_cb: Optional[ProgressCallback] = None
    ) -> bool:
        req = ApprovalRequest(
            request_id=new_id("apr"),
            task_id="model_manager",
            step_id="install_model",
            action_title=f"AI 모델 설치: {model_id}",
            action_detail=f"로컬 런타임({self.backend.name})에 모델 '{model_id}'을(를) 다운로드 및 설치합니다.",
            risk_level=RiskLevel.HIGH.value,
            double_confirm=False,
            reason="모델 설치는 디스크 용량 및 네트워크 대역폭을 사용하므로 사용자 승인이 필요합니다.",
        )
        if not self.approval_manager.request_approval(req):
            if self.audit:
                self.audit.record("install_model", "denied", f"User denied install of {model_id}", "high")
            return False

        ok = self.backend.pull_model(model_id, progress_cb=progress_cb)
        if self.audit:
            self.audit.record(
                "install_model",
                "ok" if ok else "failed",
                f"Install {model_id} via {self.backend.name}",
                "high",
            )
        return ok

    def delete_model(self, model_id: str) -> bool:
        req = ApprovalRequest(
            request_id=new_id("apr"),
            task_id="model_manager",
            step_id="delete_model",
            action_title=f"AI 모델 삭제: {model_id}",
            action_detail=f"로컬 저장소에서 모델 '{model_id}' 파일을 영구 삭제합니다.",
            risk_level=RiskLevel.HIGH.value,
            double_confirm=False,
            reason="모델 삭제는 되돌리려면 재다운로드가 필요하므로 사용자 승인이 필요합니다.",
        )
        if not self.approval_manager.request_approval(req):
            if self.audit:
                self.audit.record("delete_model", "denied", f"User denied delete of {model_id}", "high")
            return False

        ok = self.backend.delete_model(model_id)
        if self.audit:
            self.audit.record(
                "delete_model",
                "ok" if ok else "failed",
                f"Delete {model_id} via {self.backend.name}",
                "high",
            )
        return ok

    def benchmark(self, model_id: Optional[str] = None) -> Dict[str, object]:
        target = model_id or self.active_model
        if not self.backend.is_available():
            return {"ok": False, "model": target, "error": "Local AI backend is not reachable."}
        try:
            res: GenerationResult = self.backend.chat(
                target,
                [ChatMessage(role="user", content="Reply with one short sentence confirming readiness.")],
                temperature=0.0,
                num_ctx=1024,
            )
            return {
                "ok": True,
                "model": target,
                "tokens_generated": res.tokens_generated,
                "elapsed_sec": res.elapsed_sec,
                "tokens_per_sec": res.tokens_per_sec,
                "sample_output": res.text[:160],
            }
        except Exception as exc:
            return {"ok": False, "model": target, "error": str(exc)}
