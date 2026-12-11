"""
system_control.py — Safe Windows 11 system control & telemetry module.

Reuses and extends `pc_control.py` for:
  - Volume state & adjustment (`pycaw`)
  - Screen brightness (WMI `WmiMonitorBrightness` / `WmiMonitorBrightnessMethods`)
  - Windows Settings pages (`ms-settings:network-wifi`, `ms-settings:bluetooth`, etc.)
  - Confirmation-gated power actions (lock, sleep, restart, shutdown)
  - Live CPU / Memory telemetry (`psutil`)
"""

from __future__ import annotations

import os
import subprocess
from typing import Optional

import psutil

import pc_control

SETTINGS_MAP = {
    "wifi": ("Wi-Fi Settings", "ms-settings:network-wifi"),
    "wi-fi": ("Wi-Fi Settings", "ms-settings:network-wifi"),
    "network": ("Network Settings", "ms-settings:network"),
    "bluetooth": ("Bluetooth Settings", "ms-settings:bluetooth"),
    "display": ("Display Settings", "ms-settings:display"),
    "sound": ("Sound Settings", "ms-settings:sound"),
    "settings": ("Windows Settings", "ms-settings:"),
}


def get_volume_state() -> dict:
    """Read current Windows master volume (0-100) and mute state via pycaw."""
    try:
        vol = pc_control._get_volume_interface()
        level = int(round(vol.GetMasterVolumeLevelScalar() * 100))
        muted = bool(vol.GetMute())
        return {"volume": level, "muted": muted}
    except Exception:
        return {"volume": 50, "muted": False}


def set_volume(action: Optional[str] = None, level: Optional[int] = None) -> dict:
    """Adjust system volume or mute state and return structured result + telemetry."""
    if level is not None:
        level = max(0, min(100, int(level)))
    msg = pc_control.set_volume(action=action, level=level)
    state = get_volume_state()
    ok = bool(msg and "Couldn't" not in msg)
    return {
        "ok": ok,
        "message": msg or "Volume adjusted.",
        "volume": state["volume"],
        "muted": state["muted"],
    }


def get_brightness() -> Optional[int]:
    """Read current laptop/monitor brightness (0-100) via Windows WMI if supported."""
    ps_cmd = (
        "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness "
        "-ErrorAction Stop | Select-Object -First 1 -ExpandProperty CurrentBrightness)"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=creationflags,
            shell=False,
        )
        if proc.returncode == 0 and proc.stdout.strip().isdigit():
            return int(proc.stdout.strip())
    except Exception:
        pass
    return None


def set_brightness(action: Optional[str] = None, level: Optional[int] = None) -> dict:
    """Adjust screen brightness on supported WMI monitors."""
    current = get_brightness()
    if current is None:
        return {
            "ok": False,
            "brightness": None,
            "message": "Brightness control is not supported on this display, sir.",
        }

    if level is not None:
        target = max(5, min(100, int(level)))
    elif action == "up":
        target = min(100, current + 15)
    elif action == "down":
        target = max(5, current - 15)
    else:
        target = current

    ps_cmd = (
        f"$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods "
        f"-ErrorAction Stop | Select-Object -First 1; "
        f"Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
        f"-Arguments @{{Timeout=1; Brightness={target}}} | Out-Null"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
            shell=False,
        )
        if proc.returncode == 0:
            return {
                "ok": True,
                "brightness": target,
                "message": f"Screen brightness set to {target} percent, sir.",
            }
    except Exception as e:
        return {
            "ok": False,
            "brightness": current,
            "message": f"Couldn't adjust brightness: {e}",
        }
    return {
        "ok": False,
        "brightness": current,
        "message": "Brightness control is unavailable on this monitor, sir.",
    }


def open_settings(section: str = "settings") -> dict:
    """Open allowlisted Windows Settings pages safely."""
    key = section.lower().strip()
    label, uri = SETTINGS_MAP.get(key, ("Windows Settings", "ms-settings:"))
    try:
        os.startfile(uri)
        return {"ok": True, "uri": uri, "message": f"Opened {label}, sir."}
    except Exception as e:
        return {"ok": False, "uri": uri, "message": f"Failed to open {label}: {e}"}


def take_screenshot() -> dict:
    """Capture desktop screenshot via pc_control and return path."""
    try:
        path = pc_control.take_screenshot()
        return {
            "ok": True,
            "path": path,
            "message": f"Screenshot saved to {os.path.basename(path)}, sir.",
        }
    except Exception as e:
        return {"ok": False, "path": "", "message": f"Screenshot failed: {e}"}


def execute_power_action(action: str, confirmed: bool = False) -> dict:
    """Execute Windows power actions safely, gating disruptive ones behind confirmation."""
    act = action.lower().strip()
    if act == "lock":
        pc_control.lock_pc()
        return {"ok": True, "message": "Locking your PC, sir."}

    if act in ("sleep", "restart", "shutdown"):
        if not confirmed:
            return {
                "ok": False,
                "confirmation_required": True,
                "action": act,
                "message": f"Please confirm: say yes or confirm to {act} your PC, sir.",
            }
        if act == "sleep":
            pc_control.sleep_pc()
            return {"ok": True, "message": "Putting your PC to sleep, sir."}
        if act == "restart":
            pc_control.restart_pc()
            return {"ok": True, "message": "Restarting your PC in 5 seconds, sir."}
        if act == "shutdown":
            pc_control.shutdown_pc()
            return {"ok": True, "message": "Shutting down your PC in 5 seconds, sir."}

    return {"ok": False, "message": f"Unsupported power action: {action}"}


def get_system_telemetry() -> dict:
    """Return live CPU, memory, and volume telemetry for the HUD."""
    vol = get_volume_state()
    return {
        "cpuLoad": int(round(psutil.cpu_percent(interval=None))),
        "memoryPercent": int(round(psutil.virtual_memory().percent)),
        "volume": vol["volume"],
        "muted": vol["muted"],
    }
