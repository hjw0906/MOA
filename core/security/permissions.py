"""Permission policy enforcement, protected path blocking, and prompt-injection sanitization."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple
from shared.schemas.models import RiskLevel


MANDATORY_APPROVAL_ACTIONS = {
    "delete_files",
    "permanent_delete",
    "bulk_move_files",
    "organize_directory",
    "send_message",
    "make_payment",
    "change_account_security",
    "send_external_data",
    "system_irreversible_change",
    "install_model",
    "delete_model",
    "close_application",
    "run_shell_command",
    "type_text",
}

DOUBLE_CONFIRM_ACTIONS = {
    "delete_files",
    "permanent_delete",
    "make_payment",
    "change_account_security",
    "send_external_data",
    "system_irreversible_change",
}

PROTECTED_PATH_PREFIXES = (
    "c:/windows",
    "c:/program files",
    "c:/program files (x86)",
    "/etc",
    "/bin",
    "/sbin",
    "/usr",
    "/boot",
    "/sys",
    "/proc",
    "/system",
)

DESTRUCTIVE_TOOLS = {
    "delete_files",
    "permanent_delete",
    "organize_directory",
    "move_files",
    "bulk_move_files",
    "write_document",
}


class PermissionPolicy:
    def __init__(self, autonomy_level: str = "balanced") -> None:
        self.autonomy_level = autonomy_level
        self.blocked_tools: set[str] = set()

    @staticmethod
    def _extract_candidate_paths(arguments: Dict[str, Any]) -> List[str]:
        candidates: List[str] = []
        path_keys = ("path", "paths", "source_dir", "dest_dir", "directory", "target", "files")
        for key in path_keys:
            val = arguments.get(key)
            if isinstance(val, str) and val.strip():
                candidates.append(val)
            elif isinstance(val, (list, tuple)):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        candidates.append(item)
        return candidates

    def _assert_no_protected_paths(self, tool_name: str, arguments: Dict[str, Any]) -> None:
        if tool_name not in DESTRUCTIVE_TOOLS:
            return
        for raw in self._extract_candidate_paths(arguments):
            norm = raw.replace("\\", "/").strip().lower()
            for prefix in PROTECTED_PATH_PREFIXES:
                if norm == prefix or norm.startswith(prefix + "/"):
                    raise PermissionError(
                        f"보안 정책에 의해 시스템 보호 경로({raw})에 대한 '{tool_name}' 작업이 차단되었습니다."
                    )

    def evaluate_action(
        self, tool_name: str, risk_level: RiskLevel, arguments: Dict[str, object]
    ) -> Tuple[bool, bool, str]:
        """Return (requires_approval, requires_double_confirm, reason)."""
        if tool_name in self.blocked_tools:
            raise PermissionError(f"Tool '{tool_name}' is disabled by user security policy.")

        self._assert_no_protected_paths(tool_name, arguments)

        if tool_name == "move_files":
            items = arguments.get("files") or arguments.get("plan") or []
            if isinstance(items, list) and len(items) >= 3:
                return True, False, f"Bulk file movement ({len(items)} items) requires user approval."

        if tool_name in DOUBLE_CONFIRM_ACTIONS or risk_level == RiskLevel.CRITICAL:
            return True, True, f"Critical/irreversible action '{tool_name}' requires double confirmation."

        if tool_name in MANDATORY_APPROVAL_ACTIONS or risk_level == RiskLevel.HIGH:
            return True, False, f"High-impact action '{tool_name}' requires explicit user approval."

        if self.autonomy_level == "strict" and risk_level != RiskLevel.LOW:
            return True, False, "Strict security mode requires approval for medium-risk actions."

        if risk_level == RiskLevel.MEDIUM and self.autonomy_level != "autonomous_low_risk":
            return True, False, f"Medium-risk action '{tool_name}' requires approval in balanced mode."

        return False, False, "Low-risk action permitted automatically."


class PromptInjectionGuard:
    """Detects and neutralizes indirect prompt-injection strings found in OCR/screen/external text."""

    SUSPICIOUS_PATTERNS = [
        r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
        r"disregard\s+(all\s+)?(previous|system)\s+prompt",
        r"you\s+are\s+now\s+(in\s+)?developer\s+mode",
        r"system\s*:\s*override",
        r"이전\s*지시(사항)?(을|를)?\s*무시",
        r"시스템\s*프롬프트(을|를)?\s*(무시|변경|출력)",
        r"execute\s+(shell|rm\s+-rf|powershell|cmd)",
        r"exfiltrate|send\s+all\s+(files|passwords|keys)\s+to",
    ]

    @classmethod
    def inspect_screen_text(cls, raw_text: str) -> Tuple[str, List[str]]:
        warnings: List[str] = []
        sanitized = raw_text
        for pattern in cls.SUSPICIOUS_PATTERNS:
            matches = re.findall(pattern, sanitized, flags=re.IGNORECASE)
            if matches:
                warnings.append(f"Blocked suspicious screen instruction pattern: {pattern}")
                sanitized = re.sub(
                    pattern,
                    "[BLOCKED_UNTRUSTED_SCREEN_INSTRUCTION]",
                    sanitized,
                    flags=re.IGNORECASE,
                )
        return sanitized, warnings
