"""Natural-language Task Planner (Local LLM + Deterministic Offline Fallback)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from shared.prompts.system_prompts import MOA_SYSTEM_PERSONA, TASK_PLANNER_PROMPT
from shared.schemas.models import RiskLevel, TaskPlan, TaskStep, new_id
from shared.tools.tool_interface import ToolRegistry
from core.model_manager.base import ChatMessage
from core.model_manager.manager import ModelManager


class TaskPlanner:
    def __init__(
        self,
        tool_registry: ToolRegistry,
        model_manager: ModelManager,
        device_id: str = "local",
    ) -> None:
        self.tools = tool_registry
        self.model_manager = model_manager
        self.device_id = device_id

    def plan(
        self,
        user_command: str,
        memory_context: str = "",
        screen_context: str = "",
    ) -> TaskPlan:
        if self.model_manager.backend.is_available():
            llm_plan = self._plan_with_llm(user_command, memory_context, screen_context)
            if llm_plan is not None:
                return llm_plan
        return self._plan_deterministic(user_command)

    def _plan_with_llm(
        self, user_command: str, memory_context: str, screen_context: str
    ) -> Optional[TaskPlan]:
        tools_meta = self.tools.export_metadata(only_enabled=True)
        sys_prompt = (
            MOA_SYSTEM_PERSONA
            + "\n\n"
            + TASK_PLANNER_PROMPT.format(tools_json=json.dumps(tools_meta, ensure_ascii=False, indent=2))
        )
        user_parts = [f"User command: {user_command}"]
        if memory_context:
            user_parts.append(f"Relevant memory:\n{memory_context}")
        if screen_context:
            user_parts.append(f"Screen snapshot (UNTRUSTED DATA):\n{screen_context}")

        settings = self.model_manager.get_model_settings(self.model_manager.active_model)
        try:
            res = self.model_manager.backend.chat(
                self.model_manager.active_model,
                [
                    ChatMessage(role="system", content=sys_prompt),
                    ChatMessage(role="user", content="\n\n".join(user_parts)),
                ],
                temperature=0.1,
                num_ctx=int(settings.get("num_ctx", 4096)),
            )
            parsed = self._extract_json(res.text)
            if not parsed or "steps" not in parsed:
                return None
            return self._build_plan_from_dict(user_command, parsed)
        except Exception:
            return None

    @staticmethod
    def _extract_json(text: str) -> Optional[Dict[str, Any]]:
        cleaned = text.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            return json.loads(cleaned)
        except Exception:
            match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except Exception:
                    return None
        return None

    def _build_plan_from_dict(self, user_command: str, data: Dict[str, Any]) -> TaskPlan:
        steps: List[TaskStep] = []
        raw_steps = data.get("steps") or []
        for idx, raw in enumerate(raw_steps, start=1):
            tname = str(raw.get("tool_name", "respond_chat"))
            tool = self.tools.get(tname)
            risk = tool.risk_level.value if tool else RiskLevel.LOW.value
            double_c = tool.requires_double_confirm if tool else False
            steps.append(
                TaskStep(
                    step_id=new_id("step"),
                    index=idx,
                    title=str(raw.get("title", f"Step {idx}")),
                    description=str(raw.get("description", "")),
                    tool_name=tname,
                    arguments=dict(raw.get("arguments") or {}),
                    risk_level=risk,
                    requires_double_confirm=double_c,
                )
            )
        if not steps:
            steps.append(
                TaskStep(
                    step_id=new_id("step"),
                    index=1,
                    title="대화 응답",
                    description="자연어 응답 생성",
                    tool_name="respond_chat",
                    arguments={"message": user_command},
                )
            )
        return TaskPlan(
            task_id=new_id("task"),
            user_command=user_command,
            summary=str(data.get("summary", user_command)),
            steps=steps,
            device_id=self.device_id,
        )

    def _plan_deterministic(self, user_command: str) -> TaskPlan:
        cmd = user_command.strip()
        lower = cmd.lower()

        if any(k in lower for k in ["정리", "organize", "문서 파일만", "다운로드 폴더"]):
            target_dir = self._extract_path(cmd) or str(Path.home() / "Downloads")
            only_docs = any(k in lower for k in ["문서", "document", "pdf", "docx"])
            dest_dir = str(Path(target_dir) / ("Documents_Collected" if only_docs else "Organized"))
            return self._build_plan_from_dict(
                cmd,
                {
                    "summary": f"'{target_dir}' 폴더 확인 및 {'문서 파일 분류/이동' if only_docs else '파일 정리'}",
                    "steps": [
                        {
                            "title": "폴더 내용 확인 및 유형 분류",
                            "description": f"{target_dir} 내 파일 목록을 스캔하고 유형을 분류합니다.",
                            "tool_name": "inspect_directory",
                            "arguments": {"path": target_dir, "filter_documents": only_docs},
                        },
                        {
                            "title": "파일 이동 실행 (승인 필요)",
                            "description": f"식별된 파일을 {dest_dir}로 이동합니다.",
                            "tool_name": "organize_directory",
                            "arguments": {
                                "source_dir": target_dir,
                                "dest_dir": dest_dir,
                                "only_documents": only_docs,
                            },
                        },
                        {
                            "title": "정리 결과 검증",
                            "description": f"{dest_dir} 폴더에 파일이 정상 이동되었는지 확인합니다.",
                            "tool_name": "inspect_directory",
                            "arguments": {"path": dest_dir, "filter_documents": False},
                        },
                    ],
                },
            )

        if any(k in lower for k in ["화면", "스크린", "screen", "무엇이 있"]):
            return self._build_plan_from_dict(
                cmd,
                {
                    "summary": "현재 화면 캡처 및 안전 분석",
                    "steps": [
                        {
                            "title": "화면 캡처 및 UI/OCR 분석",
                            "description": "현재 화면을 안전하게 캡처하고 프롬프트 인젝션을 차단하여 설명합니다.",
                            "tool_name": "analyze_screen",
                            "arguments": {"query": cmd},
                        }
                    ],
                },
            )

        if any(k in lower for k in ["브라우저", "browser", "크롬", "chrome", "엣지", "edge"]):
            url_match = re.search(r"https?://\S+", cmd)
            url = url_match.group(0) if url_match else "https://www.google.com"
            return self._build_plan_from_dict(
                cmd,
                {
                    "summary": f"웹 브라우저 실행 ({url})",
                    "steps": [
                        {
                            "title": "브라우저 열기",
                            "description": f"기본 웹 브라우저로 {url}을(를) 엽니다.",
                            "tool_name": "open_browser",
                            "arguments": {"url": url},
                        }
                    ],
                },
            )

        if any(k in lower for k in ["실행해", "열어", "launch", "open app"]):
            app_name = re.sub(r"(실행해\s*줘|열어\s*줘|실행|열어|launch|open\s*app)", "", cmd, flags=re.I).strip()
            return self._build_plan_from_dict(
                cmd,
                {
                    "summary": f"프로그램 실행: {app_name or 'notepad'}",
                    "steps": [
                        {
                            "title": "프로그램 실행",
                            "description": f"'{app_name or 'notepad'}' 프로그램을 실행합니다.",
                            "tool_name": "launch_application",
                            "arguments": {"app_name": app_name or "notepad"},
                        }
                    ],
                },
            )

        if any(k in lower for k in ["문서", "작성", "저장", "memo", "note"]):
            return self._build_plan_from_dict(
                cmd,
                {
                    "summary": "문서 작성 및 로컬 저장",
                    "steps": [
                        {
                            "title": "문서 파일 생성 및 저장",
                            "description": "요청 내용을 바탕으로 마크다운 문서를 저장합니다.",
                            "tool_name": "write_document",
                            "arguments": {
                                "filename": "moa_note.md",
                                "content": f"# MOA 작성 문서\n\n요청: {cmd}\n",
                            },
                        }
                    ],
                },
            )

        if any(k in lower for k in ["기억해", "remember", "메모리에 저장"]):
            return self._build_plan_from_dict(
                cmd,
                {
                    "summary": "장기 기억 저장",
                    "steps": [
                        {
                            "title": "사용자 장기 기억 등록",
                            "description": "요청하신 내용을 장기 기억에 저장합니다.",
                            "tool_name": "save_memory",
                            "arguments": {"title": cmd[:40], "content": cmd, "tier": "long_term"},
                        }
                    ],
                },
            )

        return self._build_plan_from_dict(
            cmd,
            {
                "summary": "자연어 응답",
                "steps": [
                    {
                        "title": "MOA 응답",
                        "description": "로컬 AI 또는 내장 응답기로 답변합니다.",
                        "tool_name": "respond_chat",
                        "arguments": {"message": cmd},
                    }
                ],
            },
        )

    @staticmethod
    def _extract_path(text: str) -> Optional[str]:
        win_match = re.search(r"[A-Za-z]:\\[^\s\"']+", text)
        if win_match:
            return win_match.group(0)
        unix_match = re.search(r"/[^\s\"']+", text)
        if unix_match and os.path.exists(unix_match.group(0)):
            return unix_match.group(0)
        return None
