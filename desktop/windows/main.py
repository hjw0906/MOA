"""Entrypoint for MOA Windows Desktop Application."""
from __future__ import annotations

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PySide6.QtWidgets import QApplication
from core.agent.moa_agent import MOAAgent
from desktop.windows.ui.main_window import MoaMainWindow


def get_app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".moa")
    return Path(base) / "MOA"


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("MOA")
    app.setOrganizationName("MyOwnAI")
    agent = MOAAgent(
        data_dir=get_app_data_dir(),
        device_name=os.environ.get("COMPUTERNAME", "MOA-Windows-PC"),
        platform_name="windows",
    )
    win = MoaMainWindow(agent)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
