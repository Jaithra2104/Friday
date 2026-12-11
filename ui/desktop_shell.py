"""
desktop_shell.py — PySide6 QWebEngineView + QWebChannel desktop host for FRIDAY 2.1.

Features:
  1. Hosts React + Three.js holographic frontend (`ui/frontend/dist/index.html` or `--dev`)
  2. Single-instance protection via QLocalServer IPC (brings existing instance to front)
  3. Windows System Tray integration (`QSystemTrayIcon` with arc reactor icon)
  4. Runs silently in the background when dashboard is closed or minimized
  5. Pauses expensive 3D WebGL render loop when minimized/hidden to optimize resources
  6. "Start with Windows" setting via Windows Registry (HKCU Run key)
  7. Clean shutdown and process cleanup without zombie threads
"""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QFile, QIODevice, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

UI_DIR = Path(__file__).resolve().parent
ROOT_DIR = UI_DIR.parent
DIST_INDEX = UI_DIR / "frontend" / "dist" / "index.html"
DEV_URL = "http://localhost:5173"
IPC_SERVER_NAME = "FridayDesktopSingleInstanceIPC"
REG_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "FridayDesktopAssistant"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def is_autostart_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(val)
    except Exception:
        return False


def set_autostart_enabled(enabled: bool) -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                cmd = f'"{sys.executable}" "{ROOT_DIR / "friday.pyw"}"'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception as e:
        print(f"[AUTOSTART] Error setting autostart: {e}")
        return False


def create_arc_reactor_icon() -> QIcon:
    """Generate a high-definition cyan arc reactor icon for the system tray."""
    size = 64
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)

    # Outer glow ring
    painter.setPen(QPen(QColor(0, 229, 255, 230), 3))
    painter.drawEllipse(3, 3, 58, 58)

    # Middle stabilizer ring
    painter.setPen(QPen(QColor(0, 160, 230, 200), 2))
    painter.drawEllipse(13, 13, 38, 38)

    # Core glow
    painter.setBrush(QBrush(QColor(0, 229, 255)))
    painter.setPen(QPen(QColor(0, 255, 255), 1))
    painter.drawEllipse(23, 23, 18, 18)

    # Center power dot
    painter.setBrush(QBrush(QColor(255, 255, 255)))
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(28, 28, 8, 8)

    painter.end()
    return QIcon(pix)


class MockOnlyDesktopBridge(QObject):
    """Lightweight window-only QWebChannel bridge when launched with `--ui-only`."""

    bridge_event = Signal(str)

    def __init__(self, window: "FridayDesktopWindow"):
        super().__init__(window)
        self._window = window

    @Slot(str, result=str)
    def dispatch_command(self, payload_json: str) -> str:
        _ = payload_json
        return json.dumps({"handled": False})

    @Slot(str)
    def set_view_mode(self, mode: str) -> None:
        self._window.apply_view_mode(mode)

    @Slot(bool)
    def set_always_on_top(self, enabled: bool) -> None:
        self._window.apply_always_on_top(enabled)

    @Slot()
    def minimize_window(self) -> None:
        self._window.hide_dashboard()

    @Slot()
    def close_window(self) -> None:
        self._window.close()

    @Slot()
    def start_drag(self) -> None:
        handle = self._window.windowHandle()
        if handle is not None:
            handle.startSystemMove()


class FridayDesktopWindow(QMainWindow):
    def __init__(
        self,
        use_dev_server: bool = False,
        enable_backend: bool = True,
        require_voice_auth: bool = False,
    ):
        super().__init__()
        self._view_mode = "command-deck"
        self._always_on_top = False
        self._enable_backend = enable_backend
        self._services_started = False
        self._force_exit = False

        self.setWindowTitle("F.R.I.D.A.Y. 2.0 — Holographic Interface")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WA_TranslucentBackground, True)
        self.view.page().setBackgroundColor(QColor(3, 8, 18))

        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        settings.setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)

        self._inject_qwebchannel_script()

        self.channel = QWebChannel(self.view.page())
        if enable_backend:
            from desktop_bridge import FridayBackendBridge

            self.bridge = FridayBackendBridge(self, require_voice_auth=require_voice_auth)
        else:
            self.bridge = MockOnlyDesktopBridge(self)

        self.channel.registerObject("fridayBridge", self.bridge)
        self.view.page().setWebChannel(self.channel)

        self._tray_icon: Optional[QSystemTrayIcon] = None

        self.setCentralWidget(self.view)
        self.apply_view_mode("command-deck")

        if enable_backend:
            self.view.loadFinished.connect(self._on_load_finished)

        if use_dev_server:
            self.view.load(QUrl(DEV_URL))
        else:
            if not DIST_INDEX.exists():
                raise FileNotFoundError(
                    f"Production build not found at {DIST_INDEX}. "
                    "Run `npm run build` in ui/frontend first."
                )
            self.view.load(QUrl.fromLocalFile(str(DIST_INDEX)))

        # Defer system tray registration until event loop starts so window shows immediately
        QTimer.singleShot(0, self._setup_system_tray)

    def _setup_system_tray(self) -> None:
        self._tray_icon = QSystemTrayIcon(create_arc_reactor_icon(), self)
        self._tray_icon.setToolTip("F.R.I.D.A.Y. 2.0 — Desktop Assistant")

        tray_menu = QMenu()
        act_show = tray_menu.addAction("Show F.R.I.D.A.Y.")
        act_show.triggered.connect(self.show_dashboard)

        act_hide = tray_menu.addAction("Hide to Tray")
        act_hide.triggered.connect(self.hide_dashboard)

        tray_menu.addSeparator()

        self._act_autostart = tray_menu.addAction("Start with Windows")
        self._act_autostart.setCheckable(True)
        self._act_autostart.setChecked(is_autostart_enabled())
        self._act_autostart.triggered.connect(self._on_toggle_autostart)

        tray_menu.addSeparator()

        act_exit = tray_menu.addAction("Exit F.R.I.D.A.Y.")
        act_exit.triggered.connect(self.force_exit_friday)

        self._tray_icon.setContextMenu(tray_menu)
        self._tray_icon.activated.connect(self._on_tray_activated)
        self._tray_icon.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.hide_dashboard()
            else:
                self.show_dashboard()

    def _on_toggle_autostart(self, checked: bool) -> None:
        set_autostart_enabled(checked)
        self._act_autostart.setChecked(is_autostart_enabled())

    def show_dashboard(self) -> None:
        self.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        self.view.page().runJavaScript("window.dispatchEvent(new Event('friday-resume-render'));")

    def hide_dashboard(self) -> None:
        self.view.page().runJavaScript("window.dispatchEvent(new Event('friday-pause-render'));")
        self.hide()

    def force_exit_friday(self) -> None:
        self._force_exit = True
        self.close()

    def changeEvent(self, event) -> None:
        # Pause 3D animation loop when window is minimized to reduce CPU/GPU
        if event.type() == event.Type.WindowStateChange:
            if self.isMinimized():
                self.view.page().runJavaScript("window.dispatchEvent(new Event('friday-pause-render'));")
            else:
                self.view.page().runJavaScript("window.dispatchEvent(new Event('friday-resume-render'));")
        super().changeEvent(event)

    def _on_load_finished(self, ok: bool) -> None:
        if ok and self._enable_backend and not self._services_started:
            self._services_started = True
            self.bridge.start_services()

    def _inject_qwebchannel_script(self) -> None:
        qfile = QFile(":/qtwebchannel/qwebchannel.js")
        if not qfile.open(QIODevice.ReadOnly):
            return
        source = bytes(qfile.readAll()).decode("utf-8")
        qfile.close()

        script = QWebEngineScript()
        script.setName("qwebchannel_init")
        script.setSourceCode(source)
        script.setInjectionPoint(QWebEngineScript.DocumentCreation)
        script.setWorldId(QWebEngineScript.MainWorld)
        script.setRunsOnSubFrames(False)
        self.view.page().profile().scripts().insert(script)

    def apply_view_mode(self, mode: str) -> None:
        self._view_mode = mode
        screen = QGuiApplication.primaryScreen().availableGeometry()
        if mode == "compact":
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.view.setAttribute(Qt.WA_TranslucentBackground, True)
            self.view.page().setBackgroundColor(Qt.transparent)
            w, h = 326, 446
            self.setMinimumSize(w, h)
            self.setMaximumSize(w, h)
            self.resize(w, h)
            self.move(screen.right() - w - 24, screen.bottom() - h - 24)
        else:
            self.setAttribute(Qt.WA_TranslucentBackground, False)
            self.view.setAttribute(Qt.WA_TranslucentBackground, False)
            self.view.page().setBackgroundColor(QColor(3, 8, 18))
            w = min(1260, max(960, screen.width() - 80))
            h = min(780, max(640, screen.height() - 80))
            self.setMinimumSize(940, 620)
            self.setMaximumSize(16777215, 16777215)
            self.resize(w, h)
            self.move(
                screen.left() + (screen.width() - w) // 2,
                screen.top() + (screen.height() - h) // 2,
            )

    def apply_always_on_top(self, enabled: bool) -> None:
        self._always_on_top = enabled
        flags = Qt.FramelessWindowHint | Qt.Window
        if enabled:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()

    def closeEvent(self, event) -> None:
        if self._force_exit:
            # Full application exit
            if self._tray_icon:
                self._tray_icon.hide()
            if hasattr(self.bridge, "shutdown") and self._enable_backend:
                try:
                    self._enable_backend = False
                    self.bridge.shutdown()
                except Exception:
                    pass
            super().closeEvent(event)
            QApplication.quit()
        else:
            # Minimize to tray instead of quitting
            event.ignore()
            self.hide_dashboard()
            if self._tray_icon and self._tray_icon.supportsMessages():
                self._tray_icon.showMessage(
                    "F.R.I.D.A.Y. 2.0",
                    "F.R.I.D.A.Y. is running in the background. Voice listener remains active.",
                    QSystemTrayIcon.Information,
                    2000,
                )


def _handle_ipc_connection(server: QLocalServer, window: FridayDesktopWindow) -> None:
    socket = server.nextPendingConnection()
    if socket is not None:
        if socket.waitForReadyRead(800):
            msg = bytes(socket.readAll()).decode("utf-8").strip()
            if "SHOW" in msg:
                window.show_dashboard()
        socket.disconnectFromServer()


def main() -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
        "--enable-gpu-rasterization "
        "--enable-zero-copy "
        "--ignore-gpu-blocklist "
        "--disable-background-timer-throttling "
        "--disable-renderer-backgrounding"
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    # ── Single-Instance IPC Check ───────────────────────────────────────────
    client_socket = QLocalSocket()
    client_socket.connectToServer(IPC_SERVER_NAME)
    if client_socket.waitForConnected(600):
        client_socket.write(b"SHOW\n")
        client_socket.waitForBytesWritten(1000)
        client_socket.disconnectFromServer()
        print("[FRIDAY] Existing instance notified. Exiting duplicate process.")
        return 0

    use_dev = "--dev" in sys.argv
    ui_only = "--ui-only" in sys.argv
    # Preserve "hello friday" passphrase authentication by default unless `--no-auth` is passed
    require_auth = "--no-auth" not in sys.argv

    window = FridayDesktopWindow(
        use_dev_server=use_dev,
        enable_backend=not ui_only,
        require_voice_auth=require_auth,
    )

    # Primary instance IPC server
    ipc_server = QLocalServer()
    QLocalServer.removeServer(IPC_SERVER_NAME)
    ipc_server.listen(IPC_SERVER_NAME)
    ipc_server.newConnection.connect(lambda: _handle_ipc_connection(ipc_server, window))

    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
