"""MOA Unified Agent Orchestrator."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Dict, Iterator, List, Optional
from shared.prompts.system_prompts import MOA_SYSTEM_PERSONA
from shared.schemas.models import MemoryTier, RiskLevel, TaskPlan, new_id
from shared.tools.tool_interface import ToolDefinition, ToolRegistry, ToolResult
from core.executor.execution_engine import ExecutionEngine, StepEventCallback
from core.memory.memory_store import MemoryStore
from core.model_manager.base import ChatMessage
from core.model_manager.manager import ModelManager
from core.model_manager.ollama_backend import OllamaBackend
from core.planner.task_planner import TaskPlanner
from core.security.approval import ApprovalManager
from core.security.audit import AuditLogger
from core.security.crypto import LocalCrypto
from core.security.permissions import PermissionPolicy
from core.voice.voice_engine import VoiceEngine
from sync.peer_sync import PeerSyncNode


class MOAAgent:
    def __init__(
        self,
        data_dir: str | Path,
        device_name: str = "MOA-Windows-PC",
        platform_name: str = "windows",
        passphrase: str = "moa-local-default-key",
        sync_secret: str = "moa-p2p-shared-secret",
        ollama_url: str = "http://127.0.0.1:11434",
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.device_id = self._load_or_create_device_id()
        self.device_name = device_name
        self.platform_name = platform_name

        salt_file = self.data_dir / ".salt"
        if not salt_file.exists():
            salt_file.write_bytes(LocalCrypto.generate_key()[:16])
        self.crypto = LocalCrypto.from_passphrase(passphrase, salt_file.read_bytes())
        self.policy = PermissionPolicy(autonomy_level="balanced")
        self.approval = ApprovalManager()
        self.audit = AuditLogger(self.data_dir / "audit.db", device_id=self.device_id)

        self.memory = MemoryStore(
            self.data_dir / "memory.db", device_id=self.device_id, crypto=self.crypto
        )
        self.model_manager = ModelManager(
            backend=OllamaBackend(base_url=ollama_url),
            approval_manager=self.approval,
            audit_logger=self.audit,
        )
        self.tools = ToolRegistry()
        self._register_core_tools()
        self.planner = TaskPlanner(self.tools, self.model_manager, device_id=self.device_id)
        self.executor = ExecutionEngine(self.tools, self.policy, self.approval, self.audit)
        self.voice = VoiceEngine()
        self.sync_node = PeerSyncNode(
            db_path=self.data_dir / "sync.db",
            device_id=self.device_id,
            device_name=self.device_name,
            platform=self.platform_name,
            shared_secret=sync_secret,
        )
        self.conversation_history: List[ChatMessage] = []

    def _load_or_create_device_id(self) -> str:
        id_file = self.data_dir / "device_id.txt"
        if id_file.exists():
            return id_file.read_text(encoding="utf-8").strip()
        did = new_id("dev")
        id_file.write_text(did, encoding="utf-8")
        return did

    def _register_core_tools(self) -> None:
        self.tools.register(
            ToolDefinition(
                name="respond_chat",
                description="Respond directly to the user in natural language using local AI.",
                category="chat",
                risk_level=RiskLevel.LOW,
                parameters_schema={"message": "string"},
                handler=self._tool_respond_chat,
            )
        )
        self.tools.register(
            ToolDefinition(
                name="save_memory",
                description="Store an approved fact into MOA's 5-tier memory system.",
                category="memory",
                risk_level=RiskLevel.LOW,
                parameters_schema={"title": "string", "content": "string", "tier": "string"},
                handler=self._tool_save_memory,
            )
        )
        self.tools.register(
            ToolDefinition(
                name="search_memory",
                description="Search MOA's stored memories.",
                category="memory",
                risk_level=RiskLevel.LOW,
                parameters_schema={"query": "string"},
                handler=self._tool_search_memory,
            )
        )

    def _tool_respond_chat(self, args: Dict[str, object]) -> ToolResult:
        msg = str(args.get("message", ""))
        if self.model_manager.backend.is_available():
            try:
                mem_ctx = self._build_memory_context(msg)
                messages = [ChatMessage(role="system", content=MOA_SYSTEM_PERSONA + mem_ctx)]
                messages.extend(self.conversation_history[-6:])
                messages.append(ChatMessage(role="user", content=msg))
                settings = self.model_manager.get_model_settings(self.model_manager.active_model)
                res = self.model_manager.backend.chat(
                    self.model_manager.active_model,
                    messages,
                    temperature=float(settings.get("temperature", 0.3)),
                    num_ctx=int(settings.get("num_ctx", 4096)),
                )
                return ToolResult(success=True, output=res.text, verified=True)
            except Exception as exc:
                return ToolResult(
                    success=True,
                    output=f"[로컬 AI 런타임 연결 대기 중] ({exc})\n요청: '{msg}'",
                    verified=True,
                )
        return ToolResult(
            success=True,
            output=f"MOA 로컬 모드입니다. 현재 Ollama({self.model_manager.active_model})가 실행 중이지 않아 오프라인 명령 엔진으로 응답합니다.\n입력: {msg}",
            verified=True,
        )

    def _tool_save_memory(self, args: Dict[str, object]) -> ToolResult:
        entry = self.memory.create(
            tier=str(args.get("tier", MemoryTier.LONG_TERM.value)),
            title=str(args.get("title", "메모")),
            content=str(args.get("content", "")),
            category=str(args.get("category", "user")),
            importance=int(args.get("importance", 3)),
            approved=True,
        )
        if entry.tier == MemoryTier.LONG_TERM.value and entry.approved:
            self.sync_node.put_local_record(
                record_id=f"mem:{entry.memory_id}",
                category="long_term_memory",
                payload=entry.to_dict(),
            )
        return ToolResult(
            success=True,
            output=f"기억이 저장되었습니다: [{entry.tier}] {entry.title}",
            data=entry.to_dict(),
            verified=True,
        )

    def _tool_search_memory(self, args: Dict[str, object]) -> ToolResult:
        query = str(args.get("query", ""))
        hits = self.memory.search(query, limit=5)
        if not hits:
            return ToolResult(success=True, output="관련 기억을 찾지 못했습니다.", verified=True)
        lines = [f"- [{h.tier}] {h.title}: {h.content}" for h in hits]
        return ToolResult(success=True, output="\n".join(lines), verified=True)

    def _build_memory_context(self, query: str) -> str:
        hits = self.memory.search(query, limit=4)
        if not hits:
            return ""
        lines = [f"- ({h.tier}) {h.title}: {h.content}" for h in hits]
        return "\n\nRelevant User Memories:\n" + "\n".join(lines)

    def run_command(
        self,
        user_command: str,
        image_path: Optional[str] = None,
        on_step_update: Optional[StepEventCallback] = None,
    ) -> TaskPlan:
        self.memory.create(
            tier=MemoryTier.SHORT_TERM,
            title="사용자 입력",
            content=user_command,
            category="conversation",
            importance=2,
        )
        self.conversation_history.append(ChatMessage(role="user", content=user_command))

        if image_path and Path(image_path).exists() and self.model_manager.backend.is_available():
            img_b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
            settings = self.model_manager.get_model_settings(self.model_manager.active_model)
            res = self.model_manager.backend.chat(
                self.model_manager.active_model,
                [
                    ChatMessage(role="system", content=MOA_SYSTEM_PERSONA),
                    ChatMessage(role="user", content=user_command, images_b64=[img_b64]),
                ],
                temperature=float(settings.get("temperature", 0.3)),
                num_ctx=int(settings.get("num_ctx", 4096)),
            )
            plan = TaskPlan(
                task_id=new_id("task"),
                user_command=user_command,
                summary="첨부 이미지 비전 분석",
                status="completed",
                device_id=self.device_id,
                final_report=res.text,
            )
            self.executor.history.insert(0, plan)
            self.conversation_history.append(ChatMessage(role="assistant", content=res.text))
            self.voice.speak_async(res.text)
            return plan

        mem_ctx = self._build_memory_context(user_command)
        plan = self.planner.plan(user_command, memory_context=mem_ctx)
        self.memory.create(
            tier=MemoryTier.WORKING,
            title=f"작업 계획: {plan.summary}",
            content=json.dumps(plan.to_dict(), ensure_ascii=False)[:2000],
            category="task",
            importance=3,
        )
        executed = self.executor.execute_plan(plan, on_step_update=on_step_update)
        self.conversation_history.append(ChatMessage(role="assistant", content=executed.final_report))
        self.voice.speak_async(executed.final_report)
        return executed

    def stream_chat_direct(self, user_text: str) -> Iterator[str]:
        if not self.model_manager.backend.is_available():
            yield f"Ollama({self.model_manager.active_model})가 실행 중이 아닙니다."
            return
        mem_ctx = self._build_memory_context(user_text)
        messages = [ChatMessage(role="system", content=MOA_SYSTEM_PERSONA + mem_ctx)]
        messages.extend(self.conversation_history[-6:])
        messages.append(ChatMessage(role="user", content=user_text))
        settings = self.model_manager.get_model_settings(self.model_manager.active_model)
        chunks: List[str] = []
        for token in self.model_manager.backend.stream_chat(
            self.model_manager.active_model,
            messages,
            temperature=float(settings.get("temperature", 0.3)),
            num_ctx=int(settings.get("num_ctx", 4096)),
        ):
            chunks.append(token)
            yield token
        full_reply = "".join(chunks)
        self.conversation_history.append(ChatMessage(role="user", content=user_text))
        self.conversation_history.append(ChatMessage(role="assistant", content=full_reply))
        self.voice.speak_async(full_reply)
