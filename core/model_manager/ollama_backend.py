"""Ollama REST API backend using Python standard library."""
from __future__ import annotations

import json
import time
import urllib.request
from typing import Dict, Iterator, List, Optional
from .base import ChatMessage, GenerationResult, ModelBackend, ProgressCallback


class OllamaBackend(ModelBackend):
    name = "ollama"

    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: Optional[Dict] = None, timeout: Optional[float] = None):
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        return urllib.request.urlopen(req, timeout=timeout or self.timeout)

    def is_available(self) -> bool:
        try:
            with self._request("GET", "/api/tags", timeout=2.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def list_installed_models(self) -> List[Dict[str, object]]:
        try:
            with self._request("GET", "/api/tags", timeout=5.0) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            results = []
            for m in body.get("models", []):
                results.append(
                    {
                        "model_id": m.get("name", ""),
                        "size_bytes": int(m.get("size", 0)),
                        "modified_at": m.get("modified_at", ""),
                        "digest": m.get("digest", ""),
                        "details": m.get("details", {}),
                    }
                )
            return results
        except Exception:
            return []

    def pull_model(
        self, model_id: str, progress_cb: Optional[ProgressCallback] = None
    ) -> bool:
        payload = {"name": model_id, "stream": True}
        try:
            with self._request("POST", "/api/pull", payload=payload, timeout=3600.0) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    chunk = json.loads(line)
                    status = chunk.get("status", "downloading")
                    total = float(chunk.get("total") or 0)
                    completed = float(chunk.get("completed") or 0)
                    pct = (completed / total * 100.0) if total > 0 else 0.0
                    if progress_cb:
                        progress_cb(status, min(100.0, round(pct, 1)))
                    if chunk.get("error"):
                        return False
            if progress_cb:
                progress_cb("completed", 100.0)
            return True
        except Exception as exc:
            if progress_cb:
                progress_cb(f"error: {exc}", 0.0)
            return False

    def delete_model(self, model_id: str) -> bool:
        try:
            with self._request("DELETE", "/api/delete", payload={"name": model_id}, timeout=15.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    @staticmethod
    def _encode_messages(messages: List[ChatMessage]) -> List[Dict[str, object]]:
        encoded = []
        for m in messages:
            item: Dict[str, object] = {"role": m.role, "content": m.content}
            if m.images_b64:
                item["images"] = m.images_b64
            encoded.append(item)
        return encoded

    def chat(
        self,
        model_id: str,
        messages: List[ChatMessage],
        temperature: float = 0.3,
        num_ctx: int = 4096,
    ) -> GenerationResult:
        t0 = time.perf_counter()
        payload = {
            "model": model_id,
            "messages": self._encode_messages(messages),
            "stream": False,
            "options": {"temperature": temperature, "num_ctx": num_ctx},
        }
        with self._request("POST", "/api/chat", payload=payload, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        elapsed = max(0.001, time.perf_counter() - t0)
        text = body.get("message", {}).get("content", "")
        eval_count = int(body.get("eval_count") or max(1, len(text.split())))
        eval_dur_ns = int(body.get("eval_duration") or 0)
        tps = (
            round(eval_count / (eval_dur_ns / 1e9), 2)
            if eval_dur_ns > 0
            else round(eval_count / elapsed, 2)
        )
        return GenerationResult(
            text=text,
            model=model_id,
            tokens_generated=eval_count,
            elapsed_sec=round(elapsed, 3),
            tokens_per_sec=tps,
        )

    def stream_chat(
        self,
        model_id: str,
        messages: List[ChatMessage],
        temperature: float = 0.3,
        num_ctx: int = 4096,
    ) -> Iterator[str]:
        payload = {
            "model": model_id,
            "messages": self._encode_messages(messages),
            "stream": True,
            "options": {"temperature": temperature, "num_ctx": num_ctx},
        }
        with self._request("POST", "/api/chat", payload=payload, timeout=self.timeout) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                chunk = json.loads(line)
                content = chunk.get("message", {}).get("content", "")
                if content:
                    yield content
                if chunk.get("done"):
                    break
