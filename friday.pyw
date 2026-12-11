"""
friday.pyw — F.R.I.D.A.Y. 2.0 Entry Point.

Launches the PySide6 QWebEngineView holographic desktop UI (`FridayDesktopWindow`)
connected via QWebChannel (`FridayBackendBridge`) to:
  - `voice_engine.py` + `voice_auth.py` ("Hello Friday" passphrase gate + STT + COM SAPI5 TTS)
  - `command_engine.py` + `action_dispatcher.py` (allowlisted NL command pipeline)
  - `app_launcher.py`, `system_control.py`, `file_manager.py`
  - `doc_handler.py`, `file_analyzer.py`, `reminder_store.py`, `mobile_sender.py`, `notification_watcher.py`
"""

import os
import sys

# Force UTF-8 output so special chars don't crash on Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ui.desktop_shell import main as shell_main


def main() -> int:
    return shell_main()


if __name__ == "__main__":
    sys.exit(main())
