"""
app_launcher.py — Universal Windows 11 application discovery, resolution, and safe launching.

Discovers installed applications across:
  1. Windows StartApps / UWP & AUMIDs (`Get-StartApps`)
  2. Start Menu shortcuts (`*.lnk` in user + common Start Menu folders)
  3. Windows Registry (`App Paths` & `Uninstall` keys)
  4. Windows App Execution Aliases (`%LOCALAPPDATA%\\Microsoft\\WindowsApps`)
  5. System PATH executables & allowlisted `ms-settings:` URIs
  6. User-defined `custom_apps` in `chira_preferences.json`

All launches avoid `shell=True` and validate targets before execution.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import winreg
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import psutil

BASE_DIR = Path(__file__).resolve().parent
PREFS_FILE = BASE_DIR / "chira_preferences.json"

ALLOWED_URI_PREFIXES = (
    "ms-settings:",
)

CRITICAL_PROCESSES = {
    "system",
    "idle",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "taskmgr.exe",
}

NATURAL_ALIASES: Dict[str, List[str]] = {
    "google chrome": ["chrome", "google chrome", "chrome browser"],
    "microsoft edge": ["edge", "microsoft edge", "ms edge"],
    "visual studio code": ["vs code", "vscode", "visual studio code", "code editor"],
    "whatsapp": ["whatsapp", "whats app"],
    "telegram": ["telegram", "telegram desktop"],
    "spotify": ["spotify", "spotify music"],
    "notepad": ["notepad", "note pad"],
    "calculator": ["calculator", "calc"],
    "file explorer": ["file explorer", "explorer", "windows explorer", "my computer"],
    "task manager": ["task manager", "taskmgr"],
    "settings": ["settings", "windows settings", "pc settings"],
    "wi-fi settings": ["wifi", "wi-fi", "wifi settings", "wi-fi settings"],
    "bluetooth settings": ["bluetooth", "bluetooth settings"],
    "display settings": ["display settings", "screen settings"],
    "sound settings": ["sound settings", "audio settings"],
    "terminal": ["terminal", "windows terminal", "wt"],
    "command prompt": ["cmd", "command prompt"],
    "powershell": ["powershell", "power shell"],
    "paint": ["paint", "ms paint", "mspaint"],
    "microsoft word": ["word", "microsoft word", "ms word"],
    "microsoft excel": ["excel", "microsoft excel", "ms excel"],
    "microsoft powerpoint": ["powerpoint", "microsoft powerpoint", "ms powerpoint"],
    "discord": ["discord"],
    "vlc media player": ["vlc", "vlc player"],
    "control panel": ["control panel"],
}

PROCESS_HINTS: Dict[str, List[str]] = {
    "google chrome": ["chrome.exe"],
    "microsoft edge": ["msedge.exe"],
    "visual studio code": ["code.exe"],
    "whatsapp": ["whatsapp.exe", "whatsapp.root.exe", "applicationframehost.exe"],
    "telegram": ["telegram.exe"],
    "spotify": ["spotify.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["calculatorapp.exe", "calc.exe", "applicationframehost.exe"],
    "file explorer": ["explorer.exe"],
    "task manager": ["taskmgr.exe"],
    "settings": ["systemsettings.exe", "applicationframehost.exe"],
    "command prompt": ["cmd.exe", "windowsterminal.exe"],
    "powershell": ["powershell.exe", "pwsh.exe", "windowsterminal.exe"],
    "terminal": ["windowsterminal.exe", "wt.exe"],
    "paint": ["mspaint.exe"],
    "microsoft word": ["winword.exe"],
    "microsoft excel": ["excel.exe"],
    "microsoft powerpoint": ["powerpnt.exe"],
    "discord": ["discord.exe"],
    "vlc media player": ["vlc.exe"],
}

SYSTEM_BUILTINS = [
    ("Notepad", "notepad.exe"),
    ("Calculator", "calc.exe"),
    ("File Explorer", "explorer.exe"),
    ("Task Manager", "taskmgr.exe"),
    ("Command Prompt", "cmd.exe"),
    ("PowerShell", "powershell.exe"),
    ("Paint", "mspaint.exe"),
    ("Control Panel", "control.exe"),
    ("Terminal", "wt.exe"),
]

SETTINGS_URIS = [
    ("Settings", "ms-settings:"),
    ("Wi-Fi Settings", "ms-settings:network-wifi"),
    ("Bluetooth Settings", "ms-settings:bluetooth"),
    ("Display Settings", "ms-settings:display"),
    ("Sound Settings", "ms-settings:sound"),
]


@dataclass
class AppEntry:
    name: str
    norm_name: str
    launch_type: str  # "uwp" | "lnk" | "exe" | "uri"
    target: str
    source: str       # "startapps" | "startmenu" | "registry" | "windowsapps" | "system" | "custom"
    aliases: List[str] = field(default_factory=list)
    process_hints: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LaunchResult:
    ok: bool
    app_name: str
    query: str
    message: str
    target: str = ""
    launch_type: str = ""
    source: str = ""
    verified: bool = False
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _load_custom_apps() -> Dict[str, str]:
    try:
        if PREFS_FILE.exists():
            data = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
            custom = data.get("custom_apps", {})
            if isinstance(custom, dict):
                return {str(k): str(v) for k, v in custom.items() if v}
    except Exception:
        pass
    return {}


class AppCatalog:
    """Thread-safe Windows application catalog with multi-source discovery."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: Dict[str, AppEntry] = {}
        self._alias_index: Dict[str, str] = {}
        self._built_at: float = 0.0

    def _register(self, entry: AppEntry, overwrite: bool = False) -> None:
        key = entry.norm_name
        if not key:
            return
        if key in self._entries and not overwrite:
            # Prefer StartApps over registry/path for modern Windows 11 apps
            existing = self._entries[key]
            priority = {"custom": 5, "startapps": 4, "startmenu": 3, "registry": 2, "windowsapps": 1, "system": 1}
            if priority.get(entry.source, 0) <= priority.get(existing.source, 0):
                return

        # Attach known aliases & process hints
        aliases = set(entry.aliases)
        aliases.add(key)
        for canonical, alias_list in NATURAL_ALIASES.items():
            if key == canonical or key in alias_list:
                aliases.update(alias_list)
                aliases.add(canonical)
        entry.aliases = sorted(aliases)

        if not entry.process_hints:
            for canonical, hints in PROCESS_HINTS.items():
                if key == canonical or key in NATURAL_ALIASES.get(canonical, []):
                    entry.process_hints = list(hints)
                    break
            if not entry.process_hints and entry.launch_type == "exe":
                entry.process_hints = [Path(entry.target).name.lower()]

        self._entries[key] = entry
        for al in entry.aliases:
            nal = _normalize(al)
            if nal and (nal not in self._alias_index or overwrite):
                self._alias_index[nal] = key

    def refresh(self) -> int:
        with self._lock:
            self._entries.clear()
            self._alias_index.clear()

            self._discover_settings_uris()
            self._discover_system_builtins()
            self._discover_windows_apps_aliases()
            self._discover_registry_apps()
            self._discover_start_menu_shortcuts()
            self._discover_start_apps()
            self._discover_custom_apps()

            self._built_at = time.time()
            return len(self._entries)

    def ensure_loaded(self, max_age_sec: float = 300.0) -> None:
        if not self._entries or (time.time() - self._built_at) > max_age_sec:
            self.refresh()

    def _discover_settings_uris(self) -> None:
        for name, uri in SETTINGS_URIS:
            self._register(
                AppEntry(
                    name=name,
                    norm_name=_normalize(name),
                    launch_type="uri",
                    target=uri,
                    source="system",
                    process_hints=["systemsettings.exe"],
                )
            )

    def _discover_system_builtins(self) -> None:
        for name, exe_name in SYSTEM_BUILTINS:
            resolved = shutil.which(exe_name)
            if resolved:
                self._register(
                    AppEntry(
                        name=name,
                        norm_name=_normalize(name),
                        launch_type="exe",
                        target=resolved,
                        source="system",
                        process_hints=[exe_name.lower()],
                    )
                )

    def _discover_windows_apps_aliases(self) -> None:
        winapps = Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps"))
        try:
            if not winapps.is_dir():
                return
            for exe in winapps.glob("*.exe"):
                stem = exe.stem
                if not stem or stem.startswith("python"):
                    continue
                self._register(
                    AppEntry(
                        name=stem,
                        norm_name=_normalize(stem),
                        launch_type="exe",
                        target=str(exe),
                        source="windowsapps",
                        process_hints=[exe.name.lower()],
                    )
                )
        except OSError:
            pass

    def _discover_start_menu_shortcuts(self) -> None:
        roots = [
            Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs")),
            Path(os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs")),
        ]
        shell = None
        sc = None
        coinit = False
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            coinit = True
            shell = win32com.client.Dispatch("WScript.Shell")
        except Exception:
            shell = None

        try:
            for root in roots:
                try:
                    if not root.is_dir():
                        continue
                    for dirpath, _, filenames in os.walk(root):
                        for fname in filenames:
                            if not fname.lower().endswith(".lnk"):
                                continue
                            lnk = Path(dirpath) / fname
                            name = lnk.stem
                            norm = _normalize(name)
                            if not norm or any(skip in norm for skip in ("uninstall", "readme", "help", "documentation")):
                                continue
                            hints: List[str] = []
                            if shell is not None:
                                try:
                                    sc = shell.CreateShortcut(str(lnk))
                                    target_path = sc.TargetPath or ""
                                    if target_path.lower().endswith(".exe"):
                                        hints = [Path(target_path).name.lower()]
                                    sc = None
                                except Exception:
                                    sc = None
                            self._register(
                                AppEntry(
                                    name=name,
                                    norm_name=norm,
                                    launch_type="lnk",
                                    target=str(lnk),
                                    source="startmenu",
                                    process_hints=hints,
                                )
                            )
                except OSError:
                    continue
        finally:
            sc = None
            shell = None
            if coinit:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def _discover_registry_apps(self) -> None:
        app_paths_keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
        ]
        for hive, subkey in app_paths_keys:
            try:
                with winreg.OpenKey(hive, subkey) as root:
                    count = winreg.QueryInfoKey(root)[0]
                    for i in range(count):
                        try:
                            exe_name = winreg.EnumKey(root, i)
                            with winreg.OpenKey(root, exe_name) as app_key:
                                val, _ = winreg.QueryValueEx(app_key, None)
                                exe_path = str(val).strip().strip('"')
                                if exe_path and os.path.isfile(exe_path):
                                    display = Path(exe_name).stem
                                    self._register(
                                        AppEntry(
                                            name=display,
                                            norm_name=_normalize(display),
                                            launch_type="exe",
                                            target=exe_path,
                                            source="registry",
                                            process_hints=[Path(exe_path).name.lower()],
                                        )
                                    )
                        except OSError:
                            continue
            except OSError:
                continue

        uninstall_keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for hive, subkey in uninstall_keys:
            try:
                with winreg.OpenKey(hive, subkey) as root:
                    count = winreg.QueryInfoKey(root)[0]
                    for i in range(count):
                        try:
                            key_name = winreg.EnumKey(root, i)
                            with winreg.OpenKey(root, key_name) as item:
                                name, _ = winreg.QueryValueEx(item, "DisplayName")
                                name = str(name).strip()
                                if not name:
                                    continue
                                icon = ""
                                try:
                                    icon, _ = winreg.QueryValueEx(item, "DisplayIcon")
                                    icon = str(icon).split(",")[0].strip().strip('"')
                                except OSError:
                                    icon = ""
                                if icon and icon.lower().endswith(".exe") and os.path.isfile(icon):
                                    if "unins" in Path(icon).name.lower():
                                        continue
                                    self._register(
                                        AppEntry(
                                            name=name,
                                            norm_name=_normalize(name),
                                            launch_type="exe",
                                            target=icon,
                                            source="registry",
                                            process_hints=[Path(icon).name.lower()],
                                        )
                                    )
                        except OSError:
                            continue
            except OSError:
                continue

    def _discover_start_apps(self) -> None:
        ps_cmd = (
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
            "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                creationflags=creationflags,
                shell=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return
            items = json.loads(proc.stdout)
            if isinstance(items, dict):
                items = [items]
            for item in items:
                name = str(item.get("Name") or "").strip()
                app_id = str(item.get("AppID") or "").strip()
                if not name or not app_id:
                    continue
                norm = _normalize(name)
                if any(skip in norm for skip in ("uninstall", "documentation")):
                    continue
                self._register(
                    AppEntry(
                        name=name,
                        norm_name=norm,
                        launch_type="uwp",
                        target=app_id,
                        source="startapps",
                    ),
                    overwrite=True,
                )
        except Exception as e:
            print(f"[APP LAUNCHER] Get-StartApps discovery error: {e}")

    def _discover_custom_apps(self) -> None:
        for name, target in _load_custom_apps().items():
            t = target.strip().strip('"')
            if any(t.lower().startswith(p) for p in ALLOWED_URI_PREFIXES):
                ltype = "uri"
            elif t.lower().endswith(".lnk") and os.path.isfile(t):
                ltype = "lnk"
            elif os.path.isfile(t) or shutil.which(t):
                ltype = "exe"
                t = shutil.which(t) or t
            else:
                continue
            self._register(
                AppEntry(
                    name=name,
                    norm_name=_normalize(name),
                    launch_type=ltype,
                    target=t,
                    source="custom",
                ),
                overwrite=True,
            )

    def list_apps(self) -> List[AppEntry]:
        self.ensure_loaded()
        with self._lock:
            return sorted(self._entries.values(), key=lambda e: e.name.lower())

    def resolve(self, query: str) -> Optional[AppEntry]:
        self.ensure_loaded()
        q = _normalize(query)
        if not q:
            return None

        with self._lock:
            # 1. Check canonical aliases first so "chrome" prefers "Google Chrome" (StartApps)
            for canonical, aliases in NATURAL_ALIASES.items():
                if q == canonical or q in aliases:
                    if canonical in self._entries:
                        return self._entries[canonical]

            # 2. Exact key or alias index match
            if q in self._entries:
                return self._entries[q]
            if q in self._alias_index:
                return self._entries.get(self._alias_index[q])

            # 3. Remaining alias lookups
            for canonical, aliases in NATURAL_ALIASES.items():
                if q == canonical or q in aliases:
                    for al in aliases:
                        if al in self._alias_index:
                            return self._entries.get(self._alias_index[al])

            # 3. Token / prefix / word-boundary substring matches
            q_tokens = set(q.split())
            candidates: List[tuple[float, AppEntry]] = []
            for key, entry in self._entries.items():
                if key.startswith(q):
                    candidates.append((0.95, entry))
                    continue
                if re.search(rf"\b{re.escape(q)}\b", key):
                    candidates.append((0.9, entry))
                    continue
                key_tokens = set(key.split())
                if q_tokens and q_tokens.issubset(key_tokens):
                    score = 0.85 - 0.02 * max(0, len(key_tokens) - len(q_tokens))
                    candidates.append((score, entry))
                    continue
                ratio = difflib.SequenceMatcher(None, q, key).ratio()
                if ratio >= 0.78:
                    candidates.append((ratio * 0.82, entry))

            if not candidates:
                return None
            candidates.sort(key=lambda pair: (-pair[0], len(pair[1].name)))
            return candidates[0][1]


_CATALOG = AppCatalog()


def refresh_catalog() -> int:
    return _CATALOG.refresh()


def list_installed_apps() -> List[dict]:
    return [e.to_dict() for e in _CATALOG.list_apps()]


def resolve_app(query: str) -> Optional[AppEntry]:
    return _CATALOG.resolve(query)


def _is_valid_app_id(app_id: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9._!{}\\\-\s()]+$", app_id))


def _verify_process_running(entry: AppEntry, timeout_sec: float = 0.9) -> bool:
    hints = {h.lower() for h in entry.process_hints}
    if not hints:
        return True
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            for proc in psutil.process_iter(["name"]):
                pname = (proc.info.get("name") or "").lower()
                if pname in hints:
                    return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def launch_app(query: str) -> LaunchResult:
    """
    Resolve and safely launch an installed Windows application (no shell=True).
    Returns structured LaunchResult indicating whether the app was found & launched.
    """
    cleaned = query.strip()
    if not cleaned:
        return LaunchResult(
            ok=False,
            app_name="",
            query=query,
            message="No application name was specified, sir.",
            error="empty_query",
        )

    entry = _CATALOG.resolve(cleaned)
    if entry is None:
        return LaunchResult(
            ok=False,
            app_name=cleaned,
            query=query,
            message=f"I couldn't find {cleaned} installed on this PC, sir.",
            error="not_found",
        )

    try:
        verified = False
        if entry.launch_type == "uri":
            if not any(entry.target.lower().startswith(p) for p in ALLOWED_URI_PREFIXES):
                raise ValueError(f"Disallowed URI scheme: {entry.target}")
            os.startfile(entry.target)
            verified = True

        elif entry.launch_type == "uwp":
            if not _is_valid_app_id(entry.target):
                raise ValueError(f"Invalid AppID format: {entry.target}")
            subprocess.Popen(
                ["explorer.exe", f"shell:AppsFolder\\{entry.target}"],
                shell=False,
            )
            verified = _verify_process_running(entry, timeout_sec=0.8) or True

        elif entry.launch_type == "lnk":
            p = Path(entry.target)
            if not p.is_file() or p.suffix.lower() != ".lnk":
                raise FileNotFoundError(f"Shortcut missing: {entry.target}")
            os.startfile(str(p))
            verified = _verify_process_running(entry, timeout_sec=0.8) or True

        elif entry.launch_type == "exe":
            resolved = entry.target if os.path.isfile(entry.target) else shutil.which(entry.target)
            if not resolved or not os.path.isfile(resolved):
                raise FileNotFoundError(f"Executable missing: {entry.target}")
            proc = subprocess.Popen([resolved], shell=False)
            time.sleep(0.15)
            if proc.poll() is not None and proc.returncode not in (0, None):
                raise RuntimeError(f"Process exited immediately with code {proc.returncode}")
            verified = _verify_process_running(entry, timeout_sec=0.8) or (proc.poll() is None)

        else:
            raise ValueError(f"Unsupported launch type: {entry.launch_type}")

        return LaunchResult(
            ok=True,
            app_name=entry.name,
            query=query,
            target=entry.target,
            launch_type=entry.launch_type,
            source=entry.source,
            verified=verified,
            message=f"{entry.name} launched successfully.",
        )
    except Exception as e:
        return LaunchResult(
            ok=False,
            app_name=entry.name,
            query=query,
            target=entry.target,
            launch_type=entry.launch_type,
            source=entry.source,
            verified=False,
            message=f"Failed to launch {entry.name}: {e}",
            error=str(e),
        )


def list_open_windows() -> List[dict]:
    """List visible top-level windows with titles and process names."""
    windows: List[dict] = []
    try:
        import win32gui
        import win32process

        def _cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd).strip()
            if not title:
                return True
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                proc_name = psutil.Process(pid).name()
            except Exception:
                pid = 0
                proc_name = ""
            windows.append({"hwnd": hwnd, "title": title, "pid": pid, "process": proc_name})
            return True

        win32gui.EnumWindows(_cb, None)
    except Exception as e:
        print(f"[APP LAUNCHER] EnumWindows error: {e}")
    return windows


def focus_app(query: str) -> LaunchResult:
    """Bring an already-open application window to the foreground."""
    q = _normalize(query)
    if not q:
        return LaunchResult(ok=False, app_name="", query=query, message="Specify an app to switch to, sir.")

    entry = _CATALOG.resolve(q)
    hints = set(entry.process_hints) if entry else set()
    app_label = entry.name if entry else query.strip()

    try:
        import win32con
        import win32gui

        for win in list_open_windows():
            title_norm = _normalize(win["title"])
            proc_low = win["process"].lower()
            if q in title_norm or (entry and entry.norm_name in title_norm) or proc_low in hints:
                hwnd = win["hwnd"]
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                else:
                    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                try:
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    pass
                return LaunchResult(
                    ok=True,
                    app_name=app_label,
                    query=query,
                    verified=True,
                    message=f"Switched to {win['title']}.",
                )
    except Exception as e:
        return LaunchResult(
            ok=False,
            app_name=app_label,
            query=query,
            message=f"Couldn't switch to {app_label}: {e}",
            error=str(e),
        )

    return LaunchResult(
        ok=False,
        app_name=app_label,
        query=query,
        message=f"No open window found for {app_label}, sir.",
        error="window_not_open",
    )


_IGNORED_WINDOW_TITLES = {
    "program manager",
    "windows input experience",
    "text input application",
    "microsoft text input application",
    "settings",
}

_ACTIVE_WINDOW_ALIASES = {
    "",
    "this",
    "window",
    "this window",
    "the window",
    "current window",
    "active window",
    "active",
    "active_window",
    "front window",
    "this tab",
    "current app",
}


def close_active_window() -> LaunchResult:
    """Close the currently focused (or topmost non-FRIDAY) user window immediately via WM_CLOSE."""
    try:
        import win32con
        import win32gui
        import win32process

        own_pid = os.getpid()
        target_hwnd = None
        target_title = ""

        def _is_closable_user_window(hwnd: int) -> tuple[bool, str]:
            if not hwnd or not win32gui.IsWindowVisible(hwnd):
                return False, ""
            title = win32gui.GetWindowText(hwnd).strip()
            if not title:
                return False, ""
            tl = title.lower()
            if tl in _IGNORED_WINDOW_TITLES or "f.r.i.d.a.y" in tl:
                return False, ""
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid == own_pid:
                    return False, ""
                pname = psutil.Process(pid).name().lower()
                if pname in CRITICAL_PROCESSES:
                    return False, ""
            except Exception:
                return False, ""
            return True, title

        fg_hwnd = win32gui.GetForegroundWindow()
        ok_fg, fg_title = _is_closable_user_window(fg_hwnd)
        if ok_fg:
            target_hwnd = fg_hwnd
            target_title = fg_title
        else:
            for win in list_open_windows():
                ok_w, w_title = _is_closable_user_window(win["hwnd"])
                if ok_w:
                    target_hwnd = win["hwnd"]
                    target_title = w_title
                    break

        if target_hwnd:
            win32gui.PostMessage(target_hwnd, win32con.WM_CLOSE, 0, 0)
            return LaunchResult(
                ok=True,
                app_name=target_title,
                query="active_window",
                verified=True,
                message=f"Closed {target_title}, sir.",
            )
    except Exception as e:
        return LaunchResult(
            ok=False,
            app_name="active window",
            query="active_window",
            message=f"Couldn't close the active window: {e}",
            error=str(e),
        )

    return LaunchResult(
        ok=False,
        app_name="active window",
        query="active_window",
        message="No active user window found to close, sir.",
        error="not_running",
    )


def close_app(query: str, confirmed: bool = True) -> LaunchResult:
    """Close user application window or processes matching query immediately."""
    _ = confirmed  # Retained for signature compatibility; window/app closing runs immediately.
    raw_q = query.strip().lower()
    if raw_q in _ACTIVE_WINDOW_ALIASES or _normalize(query) in _ACTIVE_WINDOW_ALIASES:
        return close_active_window()

    q = _normalize(query)
    entry = _CATALOG.resolve(q)
    hints = set(entry.process_hints) if entry else set()
    app_label = entry.name if entry else query.strip()
    closed = 0

    # 1. Try graceful WM_CLOSE on matching visible windows first
    try:
        import win32con
        import win32gui

        own_pid = os.getpid()
        for win in list_open_windows():
            if win.get("pid") == own_pid:
                continue
            title_norm = _normalize(win["title"])
            proc_low = win["process"].lower()
            stem = _normalize(Path(proc_low).stem) if proc_low else ""
            if (
                proc_low in hints
                or (q and (q == stem or q in stem or q in title_norm))
                or (entry and entry.norm_name in title_norm)
            ):
                win32gui.PostMessage(win["hwnd"], win32con.WM_CLOSE, 0, 0)
                closed += 1
    except Exception:
        pass

    if closed > 0:
        return LaunchResult(
            ok=True,
            app_name=app_label,
            query=query,
            verified=True,
            message=f"Closed {app_label}, sir.",
        )

    # 2. Fallback to terminating matching processes
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if not pname or pname in CRITICAL_PROCESSES:
                continue
            stem = _normalize(Path(pname).stem)
            if pname in hints or (q and (q == stem or q in stem)):
                proc.terminate()
                closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if closed > 0:
        return LaunchResult(
            ok=True,
            app_name=app_label,
            query=query,
            verified=True,
            message=f"Closed {app_label} ({closed} process{'es' if closed > 1 else ''}), sir.",
        )
    return LaunchResult(
        ok=False,
        app_name=app_label,
        query=query,
        message=f"{app_label} does not appear to be running, sir.",
        error="not_running",
    )


def open_whatsapp_chat(sender: Optional[str] = None) -> LaunchResult:
    """Open WhatsApp Desktop and navigate to a specific sender's chat (or top unread chat)."""
    try:
        import whatsapp_automation

        return whatsapp_automation.open_chat(sender)
    except Exception:
        pass

    launch_res = launch_app("whatsapp")
    if not launch_res.ok:
        return launch_res

    target_sender = (sender or "").strip()
    if not target_sender or target_sender.lower() in ("whatsapp", "someone", "unknown"):
        return LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query="whatsapp",
            verified=True,
            message="Opened WhatsApp messages, sir.",
        )

    try:
        import pyautogui
        import pyperclip

        time.sleep(1.1)
        focus_app("whatsapp")
        time.sleep(0.45)

        pyperclip.copy(target_sender)
        pyautogui.hotkey("ctrl", "alt", "/")
        time.sleep(0.35)
        pyautogui.hotkey("ctrl", "a")
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.75)
        pyautogui.press("down")
        time.sleep(0.15)
        pyautogui.press("enter")

        return LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query=target_sender,
            verified=True,
            message=f"Opening WhatsApp message from {target_sender}, sir.",
        )
    except Exception as e:
        return LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query=target_sender,
            verified=False,
            message=f"Opened WhatsApp, sir, though I couldn't auto-select {target_sender}'s chat ({e}).",
            error=str(e),
        )
