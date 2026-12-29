"""Swappable AI Model Backend interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterator, List, Optional


@dataclass
class ChatMessage:
    role: str
    content: str
    images_b64: List[str] = field(default_factory=list)


@dataclass
class GenerationResult:
    text: str
    model: str
    tokens_generated: int = 0
    elapsed_sec: float = 0.0
    tokens_per_sec: float = 0.0


ProgressCallback = Callable[[str, float], None]


class ModelBackend(ABC):
    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        pass

    @abstractmethod
    def list_installed_models(self) -> List[Dict[str, object]]:
        pass

    @abstractmethod
    def pull_model(
        self, model_id: str, progress_cb: Optional[ProgressCallback] = None
    ) -> bool:
        pass

    @abstractmethod
    def delete_model(self, model_id: str) -> bool:
        pass

    @abstractmethod
    def chat(
        self,
        model_id: str,
        messages: List[ChatMessage],
        temperature: float = 0.3,
        num_ctx: int = 4096,
    ) -> GenerationResult:
        pass

    @abstractmethod
    def stream_chat(
        self,
        model_id: str,
        messages: List[ChatMessage],
        temperature: float = 0.3,
        num_ctx: int = 4096,
    ) -> Iterator[str]:
        pass
