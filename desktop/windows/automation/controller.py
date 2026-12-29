"""Windows Device Control Tools."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Any, Dict, List
from shared.schemas.models import RiskLevel
from shared.tools.tool_interface import ToolDefinition, ToolRegistry, ToolResult
from core.security.approval import ApprovalManager
from .vision import WindowsVisionSystem


DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".hwp", ".hwpx", ".txt", ".md",
    ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".rtf",
}

CATEGORY_EXTENSIONS = {
    "Documents": DOCUMENT_EXTENSIONS,
    "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
    "Archives": {".zip", ".7z", ".rar", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".apk"},
}

SAFE_APP_ALIASES = {
    "메모장": "notepad.exe",
    "notepad": "notepad.exe",
    "계산기": "calc.exe",
    "calculator": "calc.exe",
    "탐색기": "explorer.exe",
    "explorer": "explorer.exe",
    "터미널": "wt.exe",
    "cmd": "cmd.exe",
    "크롬": "chrome",
    "chrome": "chrome",
    "엣지": "msedge",
    "edge": "msedge",
}


class WindowsController:
    def __init__(
        self,
        workspace_dir: str | Path,
        vision: WindowsVisionSystem,
        approval: ApprovalManager,
    ) -> None:
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.vision = vision
        self.approval = approval

    def register_tools(self, registry: ToolRegistry) -> None:
        registry.register(
            ToolDefinition(
                name="inspect_directory",
                description="Inspect files in a directory and classify them by type.",
                category="files",
                risk_level=RiskLevel.LOW,
                parameters_schema={"path": "string", "filter_documents": "boolean"},
                handler=self.inspect_directory,
                platforms=["windows", "linux"],
            )
        )
        registry.register(
            ToolDefinition(
                name="organize_directory",
                description="Move files into organized folders (requires user approval).",
                category="files",
                risk_level=RiskLevel.HIGH,
                parameters_schema={
                    "source_dir": "string",
                    "dest_dir": "string",
                    "only_documents": "boolean",
                },
                handler=self.organize_directory,
                platforms=["windows", "linux"],
            )
        )
        registry.register(
            ToolDefinition(
                name="write_document",
                description="Create and save a text or Markdown document locally.",
                category="files",
                risk_level=RiskLevel.LOW,
                parameters_schema={"filename": "string", "content": "string", "directory": "string"},
                handler=self.write_document,
                platforms=["windows", "linux"],
            )
        )
        registry.register(
            ToolDefinition(
                name="delete_files",
                description="Permanently delete specified files (requires double confirmation).",
                category="files",
                risk_level=RiskLevel.CRITICAL,
                requires_double_confirm=True,
                parameters_schema={"paths": "list[string]"},
                handler=self.delete_files,
                platforms=["windows", "linux"],
            )
        )
        registry.register(
            ToolDefinition(
                name="open_browser",
                description="Open a URL in the default web browser.",
                category="browser",
                risk_level=RiskLevel.LOW,
                parameters_schema={"url": "string"},
                handler=self.open_browser,
                platforms=["windows"],
            )
        )
        registry.register(
            ToolDefinition(
                name="launch_application",
                description="Launch a desktop application on Windows.",
                category="apps",
                risk_level=RiskLevel.MEDIUM,
                parameters_schema={"app_name": "string"},
                handler=self.launch_application,
                platforms=["windows"],
            )
        )
        registry.register(
            ToolDefinition(
                name="close_application",
                description="Terminate a running application by process name (requires approval).",
                category="apps",
                risk_level=RiskLevel.HIGH,
                parameters_schema={"process_name": "string"},
                handler=self.close_application,
                platforms=["windows"],
            )
        )
        registry.register(
            ToolDefinition(
                name="analyze_screen",
                description="Capture current screen, run OCR/VLM safely, and describe it.",
                category="vision",
                risk_level=RiskLevel.LOW,
                parameters_schema={"query": "string"},
                handler=self.analyze_screen,
                platforms=["windows"],
            )
        )
        registry.register(
            ToolDefinition(
                name="list_windows",
                description="List currently visible application windows.",
                category="window",
                risk_level=RiskLevel.LOW,
                parameters_schema={},
                handler=self.list_windows,
                platforms=["windows"],
            )
        )
        registry.register(
            ToolDefinition(
                name="type_text",
                description="Type text into the currently focused window (requires approval).",
                category="input",
                risk_level=RiskLevel.HIGH,
                parameters_schema={"text": "string"},
                handler=self.type_text,
                platforms=["windows"],
            )
        )

    def inspect_directory(self, args: Dict[str, Any]) -> ToolResult:
        target = Path(str(args.get("path", self.workspace_dir))).expanduser()
        only_docs = bool(args.get("filter_documents", False))
        if not target.exists() or not target.is_dir():
            return ToolResult(success=False, output="", error=f"폴더를 찾을 수 없습니다: {target}")

        counts: Dict[str, int] = {}
        matched_files: List[str] = []
        for item in sorted(target.iterdir()):
            if not item.is_file():
                continue
            ext = item.suffix.lower()
            cat = "Others"
            for cname, exts in CATEGORY_EXTENSIONS.items():
                if ext in exts:
                    cat = cname
                    break
            counts[cat] = counts.get(cat, 0) + 1
            if not only_docs or ext in DOCUMENT_EXTENSIONS:
                matched_files.append(item.name)

        summary = ", ".join(f"{k}: {v}개" for k, v in counts.items()) or "파일 없음"
        return ToolResult(
            success=True,
            output=f"폴더 '{target}' 분석 완료 — 총 {sum(counts.values())}개 ({summary}). 대상 파일: {len(matched_files)}개",
            data={"path": str(target), "counts": counts, "matched_files": matched_files[:50]},
            verified=True,
        )

    def organize_directory(self, args: Dict[str, Any]) -> ToolResult:
        self.approval.check_emergency_stop()
        src = Path(str(args.get("source_dir", ""))).expanduser()
        dest_root = Path(str(args.get("dest_dir", src / "Organized"))).expanduser()
        only_docs = bool(args.get("only_documents", False))

        if not src.exists() or not src.is_dir():
            return ToolResult(success=False, output="", error=f"원본 폴더가 없습니다: {src}")

        dest_root.mkdir(parents=True, exist_ok=True)
        moved: List[str] = []
        for item in sorted(src.iterdir()):
            self.approval.check_emergency_stop()
            if not item.is_file():
                continue
            ext = item.suffix.lower()
            if only_docs and ext not in DOCUMENT_EXTENSIONS:
                continue

            if only_docs:
                target_dir = dest_root
            else:
                cat = "Others"
                for cname, exts in CATEGORY_EXTENSIONS.items():
                    if ext in exts:
                        cat = cname
                        break
                target_dir = dest_root / cat
                target_dir.mkdir(parents=True, exist_ok=True)

            target_path = target_dir / item.name
            counter = 1
            while target_path.exists():
                target_path = target_dir / f"{item.stem}_{counter}{item.suffix}"
                counter += 1
            shutil.move(str(item), str(target_path))
            moved.append(target_path.name)

        return ToolResult(
            success=True,
            output=f"총 {len(moved)}개 파일을 '{dest_root}'로 안전하게 이동했습니다.",
            data={"moved_count": len(moved), "moved_files": moved[:50], "dest_dir": str(dest_root)},
            verified=True,
        )

    def write_document(self, args: Dict[str, Any]) -> ToolResult:
        filename = Path(str(args.get("filename", "moa_document.md"))).name
        directory = Path(str(args.get("directory", self.workspace_dir))).expanduser()
        content = str(args.get("content", ""))
        directory.mkdir(parents=True, exist_ok=True)
        out_path = directory / filename
        out_path.write_text(content, encoding="utf-8")
        verified = out_path.exists() and out_path.stat().st_size >= len(content.encode("utf-8"))
        return ToolResult(
            success=True,
            output=f"문서 저장 완료: {out_path}",
            data={"path": str(out_path)},
            verified=verified,
        )

    def delete_files(self, args: Dict[str, Any]) -> ToolResult:
        self.approval.check_emergency_stop()
        paths = args.get("paths") or []
        deleted: List[str] = []
        for raw in paths:
            p = Path(str(raw)).expanduser()
            if p.exists() and p.is_file():
                p.unlink()
                deleted.append(str(p))
        return ToolResult(
            success=True,
            output=f"영구 삭제 완료: {len(deleted)}개 파일",
            data={"deleted": deleted},
            verified=True,
        )

    def open_browser(self, args: Dict[str, Any]) -> ToolResult:
        url = str(args.get("url", "https://www.google.com"))
        if not (url.startswith("http://") or url.startswith("https://")):
            url = "https://" + url
        opened = webbrowser.open(url)
        return ToolResult(
            success=bool(opened),
            output=f"브라우저에서 {url}을(를) 열었습니다.",
            data={"url": url},
            verified=bool(opened),
        )

    def launch_application(self, args: Dict[str, Any]) -> ToolResult:
        app_raw = str(args.get("app_name", "")).strip()
        cmd = SAFE_APP_ALIASES.get(app_raw.lower(), app_raw)
        if not cmd:
            return ToolResult(success=False, output="", error="실행할 프로그램 이름이 비어 있습니다.")
        try:
            if platform.system() == "Windows":
                os.startfile(cmd)  # type: ignore[attr-defined]
            else:
                subprocess.Popen([cmd])
            return ToolResult(
                success=True, output=f"프로그램 '{cmd}' 실행을 요청했습니다.", verified=True
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"프로그램 실행 실패: {exc}")

    def close_application(self, args: Dict[str, Any]) -> ToolResult:
        proc_name = str(args.get("process_name", "")).strip()
        if not proc_name:
            return ToolResult(success=False, output="", error="종료할 프로세스 이름이 필요합니다.")
        if platform.system() != "Windows":
            return ToolResult(success=False, output="", error="Windows 환경에서만 지원됩니다.")
        res = subprocess.run(
            ["taskkill", "/IM", proc_name, "/F"], capture_output=True, text=True, check=False
        )
        if res.returncode == 0:
            return ToolResult(success=True, output=f"프로세스 '{proc_name}' 종료 완료", verified=True)
        return ToolResult(success=False, output="", error=res.stderr.strip() or res.stdout.strip())

    def analyze_screen(self, args: Dict[str, Any]) -> ToolResult:
        query = str(args.get("query", "현재 화면에 무엇이 있는지 설명해 줘."))
        report = self.vision.analyze_screen(query)
        return ToolResult(success=True, output=report, verified=True)

    def list_windows(self, _args: Dict[str, Any]) -> ToolResult:
        wins = self.vision.list_visible_windows()
        lines = [f"- {w['title']}" for w in wins[:20]]
        return ToolResult(
            success=True,
            output="\n".join(lines) if lines else "감지된 창이 없습니다.",
            data={"windows": wins},
            verified=True,
        )

    def type_text(self, args: Dict[str, Any]) -> ToolResult:
        self.approval.check_emergency_stop()
        text = str(args.get("text", ""))
        try:
            import pyautogui  # type: ignore
            pyautogui.FAILSAFE = True
            pyautogui.write(text, interval=0.02)
            return ToolResult(success=True, output=f"텍스트 입력 완료 ({len(text)}자)", verified=True)
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"텍스트 입력 실패: {exc}")
