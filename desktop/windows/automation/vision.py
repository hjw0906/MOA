"""Windows Screen Recognition System (Capture + Win32 Windows + OCR + Qwen3-VL + Injection Guard)."""
from __future__ import annotations

import base64
import platform
from pathlib import Path
from typing import Any, Dict, List, Optional
from shared.prompts.system_prompts import SCREEN_ANALYSIS_PROMPT
from shared.schemas.models import ScreenContext, new_id, utc_now_iso
from core.model_manager.base import ChatMessage
from core.model_manager.manager import ModelManager
from core.security.permissions import PromptInjectionGuard


class WindowsVisionSystem:
    def __init__(self, capture_dir: str | Path, model_manager: ModelManager) -> None:
        self.capture_dir = Path(capture_dir)
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.model_manager = model_manager
        self.consent_granted: bool = True

    def get_active_window_title(self) -> str:
        if platform.system() != "Windows":
            return "Non-Windows Environment"
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            return buf.value or "Desktop"
        except Exception:
            return "Unknown Window"

    def list_visible_windows(self) -> List[Dict[str, Any]]:
        if platform.system() != "Windows":
            return []
        windows: List[Dict[str, Any]] = []
        try:
            import ctypes
            user32 = ctypes.windll.user32
            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def _cb(hwnd, _lparam):
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buf, length + 1)
                        if buf.value.strip():
                            windows.append({"hwnd": int(hwnd), "title": buf.value.strip()})
                return True

            user32.EnumWindows(WNDENUMPROC(_cb), 0)
        except Exception:
            pass
        return windows[:40]

    def capture_screen(self) -> Optional[Path]:
        if not self.consent_granted:
            raise PermissionError("화면 캡처 권한 동의가 필요합니다.")
        out_path = self.capture_dir / f"screen_{new_id()}.png"
        try:
            import mss  # type: ignore
            from PIL import Image  # type: ignore

            with mss.mss() as sct:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                shot = sct.grab(monitor)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                img.thumbnail((1600, 1000))
                img.save(out_path, format="PNG")
            return out_path
        except Exception:
            return None

    def run_ocr(self, image_path: Optional[Path]) -> str:
        if not image_path or not image_path.exists():
            return ""
        try:
            import pytesseract  # type: ignore
            from PIL import Image  # type: ignore
            return str(pytesseract.image_to_string(Image.open(image_path), lang="kor+eng")).strip()
        except Exception:
            return ""

    def capture_context(self) -> ScreenContext:
        active_win = self.get_active_window_title()
        ui_windows = self.list_visible_windows()
        img_path = self.capture_screen()
        raw_ocr = self.run_ocr(img_path)
        safe_ocr, warnings = PromptInjectionGuard.inspect_screen_text(raw_ocr)
        return ScreenContext(
            captured_at=utc_now_iso(),
            active_window=active_win,
            ocr_text=safe_ocr,
            ui_elements=ui_windows[:15],
            image_path=str(img_path) if img_path else None,
            injection_warnings=warnings,
        )

    def analyze_screen(self, user_query: str = "이 화면에 무엇이 있는지 설명해 줘.") -> str:
        ctx = self.capture_context()
        warning_prefix = ""
        if ctx.injection_warnings:
            warning_prefix = (
                f"[보안 경고: 화면 텍스트에서 {len(ctx.injection_warnings)}건의 의심스러운 지시 문구가 감지되어 격리되었습니다.]\n\n"
            )

        if self.model_manager.backend.is_available():
            prompt = SCREEN_ANALYSIS_PROMPT.format(
                user_query=user_query,
                active_window=ctx.active_window,
                ocr_text=ctx.ocr_text[:2500] or "(OCR 미설치 또는 텍스트 없음)",
                ui_elements=", ".join(w["title"] for w in ctx.ui_elements[:10]) or "(없음)",
            )
            images: List[str] = []
            if ctx.image_path and Path(ctx.image_path).exists():
                images.append(base64.b64encode(Path(ctx.image_path).read_bytes()).decode("ascii"))
            try:
                res = self.model_manager.backend.chat(
                    self.model_manager.active_model,
                    [ChatMessage(role="user", content=prompt, images_b64=images)],
                    temperature=0.2,
                    num_ctx=4096,
                )
                return warning_prefix + res.text
            except Exception as exc:
                return f"{warning_prefix}활성 창: {ctx.active_window}\n로컬 VLM 분석 오류({exc})"

        return (
            f"{warning_prefix}현재 활성 창: {ctx.active_window}\n"
            f"감지된 창({len(ctx.ui_elements)}개): "
            + (", ".join(w["title"] for w in ctx.ui_elements[:8]) or "없음")
            + (f"\nOCR 요약: {ctx.ocr_text[:400]}" if ctx.ocr_text else "\n(Ollama Qwen3-VL 실행 시 시각적 상세 설명이 활성화됩니다.)")
        )
