"""Unified Tool Interface and Registry for MOA."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Dict, List, Optional
from shared.schemas.models import RiskLevel


@dataclass
class ToolResult:
    success: bool
    output: str
    data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    verified: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ToolDefinition:
    name: str
    description: str
    category: str
    risk_level: RiskLevel
    parameters_schema: Dict[str, Any]
    handler: Callable[[Dict[str, Any]], ToolResult]
    requires_double_confirm: bool = False
    platforms: List[str] = field(default_factory=lambda: ["windows", "android"])
    enabled: bool = True

    def metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "risk_level": self.risk_level.value,
            "requires_double_confirm": self.requires_double_confirm,
            "parameters": self.parameters_schema,
            "platforms": self.platforms,
            "enabled": self.enabled,
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> Optional[ToolDefinition]:
        return self._tools.get(name)

    def set_enabled(self, name: str, enabled: bool) -> bool:
        tool = self._tools.get(name)
        if not tool:
            return False
        tool.enabled = enabled
        return True

    def list_tools(self, only_enabled: bool = False) -> List[ToolDefinition]:
        tools = list(self._tools.values())
        if only_enabled:
            tools = [t for t in tools if t.enabled]
        return tools

    def export_metadata(self, only_enabled: bool = True) -> List[Dict[str, Any]]:
        return [t.metadata() for t in self.list_tools(only_enabled=only_enabled)]
