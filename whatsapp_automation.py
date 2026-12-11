"""
whatsapp_automation.py — Precise Windows UI Automation control for WhatsApp Desktop.

Inspects live unread chats inside the WhatsApp Desktop (WebView2 / WinUI) UI tree,
opens specific or next unread chats deterministically, reads the currently active
open chat name, and sends replies in the active or target WhatsApp conversation.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import psutil

import app_launcher
import message_summarizer
import notification_watcher

_logger = logging.getLogger("friday.whatsapp")

# Standard UI Automation numeric constants (avoid brittle runtime lookups)
UIA_BUTTON = 50000
UIA_CHECKBOX = 50002
UIA_EDIT = 50004
UIA_HYPERLINK = 50005
UIA_LISTITEM = 50007
UIA_LIST = 50008
UIA_RADIOBUTTON = 50013
UIA_TABITEM = 50019
UIA_TEXT = 50020
UIA_GROUP = 50026
UIA_DATAGRID = 50028
UIA_DATAITEM = 50029
UIA_DOCUMENT = 50030
UIA_PANE = 50033

UIA_PATTERN_INVOKE = 10000
UIA_PATTERN_VALUE = 10002
UIA_PATTERN_SELECTION_ITEM = 10010
UIA_PATTERN_TOGGLE = 10015

_TIME_RE = re.compile(
    r"^(?:\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?|yesterday|today|"
    r"(?:mon|tue|wed|thu|fri|sat|sun)(?:day|nesday|rsday)?|"
    r"\d{1,2}[/\-.]\d{1,2}(?:[/\-.]\d{2,4})?)$",
    re.I,
)
_UNREAD_PHRASE_RE = re.compile(r"(\d+)?\s*unread(?:\s+messages?)?", re.I)
_IGNORED_ROW_LABELS = {
    "archived",
    "locked chats",
    "no unread chats",
    "no unread messages",
    "view all chats",
    "clear filter",
    "mark all as read",
    "chats",
    "contacts",
    "messages",
    "communities",
    "channels",
    "pinned",
    "muted",
    "status",
    "all",
    "unread",
    "favorites",
    "groups",
    "loading your chats",
    "end-to-end encrypted",
}
_IGNORED_PREVIEW_TOKENS = {
    "status-check",
    "status-dblcheck",
    "status-time",
    "pinned",
    "muted",
    "unread",
    "msg-check",
    "msg-dblcheck",
    "default-user",
    "default-group",
}


@contextlib.contextmanager
def _com_session():
    """Initialize COM on worker threads safely without tearing down Qt STA unnecessarily."""
    com_inited = False
    try:
        import comtypes

        try:
            comtypes.CoInitialize()
            com_inited = True
        except OSError:
            # Already initialized with another apartment model on this thread (e.g. Qt main thread)
            com_inited = False
        yield
    finally:
        if com_inited:
            try:
                import comtypes

                comtypes.CoUninitialize()
            except Exception:
                pass


def _get_uia():
    """Return (uia_obj, uia_module) for Windows UIAutomationCore."""
    import comtypes.client

    uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
    uia_obj = comtypes.client.CreateObject(uia_mod.CUIAutomation, interface=uia_mod.IUIAutomation)
    return uia_obj, uia_mod


def _rect_tuple(el: Any) -> Tuple[int, int, int, int]:
    """Return (left, top, right, bottom) bounding box of a UIA element."""
    try:
        r = el.CurrentBoundingRectangle
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        return (0, 0, 0, 0)


def _find_whatsapp_hwnd() -> Optional[int]:
    """Locate the main visible or minimized WhatsApp Desktop window handle (ignoring 0x0 helper HWNDs)."""
    try:
        import win32gui
        import win32process

        candidates: List[Tuple[int, int, int]] = []

        def _cb(hwnd, _):
            try:
                if not (win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd)):
                    return True
                title = (win32gui.GetWindowText(hwnd) or "").strip()
                tl = title.lower()
                if "f.r.i.d.a.y" in tl:
                    return True
                is_wa_title = tl == "whatsapp" or tl.startswith("whatsapp") or bool(re.match(r"^\(\d+\)\s*whatsapp\b", tl))
                proc_name = ""
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    proc_name = psutil.Process(pid).name().lower()
                except Exception:
                    pass
                is_wa_proc = "whatsapp" in proc_name
                if not (is_wa_title or (is_wa_proc and title)):
                    return True

                iconic = bool(win32gui.IsIconic(hwnd))
                area = 0
                try:
                    l, t, r, b = win32gui.GetWindowRect(hwnd)
                    w, h = r - l, b - t
                    if not iconic and (w < 260 or h < 180):
                        return True
                    area = max(0, w * h)
                except Exception:
                    pass

                score = (4 if not iconic else 0) + (2 if (is_wa_title and is_wa_proc) else (1 if is_wa_title else 0))
                candidates.append((score, area, hwnd))
            except Exception:
                pass
            return True

        win32gui.EnumWindows(_cb, None)
        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            return candidates[0][2]
    except Exception as e:
        _logger.debug("WhatsApp window scan error: %s", e)
    return None


def _bring_to_foreground(hwnd: int) -> bool:
    """Restore and focus a window reliably even from a background worker thread."""
    try:
        import win32api
        import win32con
        import win32gui
        import win32process

        if not hwnd:
            return False
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

        fg = win32gui.GetForegroundWindow()
        if fg == hwnd:
            return True

        fg_thread = win32process.GetWindowThreadProcessId(fg)[0] if fg else 0
        cur_thread = win32api.GetCurrentThreadId()
        attached = False
        try:
            if fg_thread and fg_thread != cur_thread:
                win32process.AttachThreadInput(cur_thread, fg_thread, True)
                attached = True
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
        finally:
            if attached:
                try:
                    win32process.AttachThreadInput(cur_thread, fg_thread, False)
                except Exception:
                    pass
        return True
    except Exception as e:
        _logger.debug("Bring foreground failed: %s", e)
        return False


def ensure_whatsapp_window(wait_seconds: float = 4.5) -> Tuple[Optional[int], app_launcher.LaunchResult]:
    """Launch/focus WhatsApp Desktop and wait until its window handle exists."""
    hwnd = _find_whatsapp_hwnd()
    if hwnd:
        _bring_to_foreground(hwnd)
        return hwnd, app_launcher.LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query="whatsapp",
            verified=True,
            message="WhatsApp is ready.",
        )

    launch_res = app_launcher.launch_app("whatsapp")
    if not launch_res.ok:
        return None, launch_res

    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        hwnd = _find_whatsapp_hwnd()
        if hwnd:
            _bring_to_foreground(hwnd)
            return hwnd, launch_res
        time.sleep(0.15)

    return None, launch_res


def _get_uia_window(uia_obj: Any, uia_mod: Any, hwnd: int) -> Optional[Any]:
    """Get UIA AutomationElement for the WhatsApp window handle (or name fallback)."""
    try:
        if hwnd:
            el = uia_obj.ElementFromHandle(hwnd)
            if el:
                return el
    except Exception:
        pass
    try:
        root = uia_obj.GetRootElement()
        cond = uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, uia_mod.UIA_WindowControlTypeId)
        wins = root.FindAll(uia_mod.TreeScope_Children, cond)
        for i in range(wins.Length):
            w = wins.GetElement(i)
            name = (w.CurrentName or "").strip().lower()
            if "f.r.i.d.a.y" in name:
                continue
            if name == "whatsapp" or name.startswith("whatsapp") or re.match(r"^\(\d+\)\s*whatsapp\b", name):
                return w
    except Exception:
        pass
    return None


def _is_element_selected(el: Any, uia_mod: Any) -> bool:
    """Detect whether a filter tab/toggle button ('Unread') is currently selected/pressed."""
    try:
        sel = el.GetCurrentPattern(UIA_PATTERN_SELECTION_ITEM)
        if sel:
            si = sel.QueryInterface(uia_mod.IUIAutomationSelectionItemPattern)
            if bool(si.CurrentIsSelected):
                return True
    except Exception:
        pass
    try:
        tog = el.GetCurrentPattern(UIA_PATTERN_TOGGLE)
        if tog:
            tp = tog.QueryInterface(uia_mod.IUIAutomationTogglePattern)
            if int(tp.CurrentToggleState) == 1:
                return True
    except Exception:
        pass
    try:
        aria = (el.CurrentAriaProperties or "").lower()
        if "selected=true" in aria or "pressed=true" in aria or "checked=true" in aria:
            return True
    except Exception:
        pass
    return False


def _real_mouse_click(cx: int, cy: int) -> bool:
    """Perform a native Windows left-click at screen coordinates (cx, cy)."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.SetCursorPos(int(cx), int(cy))
        time.sleep(0.03)
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
        time.sleep(0.02)
        user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
        return True
    except Exception:
        try:
            import pyautogui

            pyautogui.click(int(cx), int(cy))
            return True
        except Exception as e:
            _logger.debug("Native mouse click failed: %s", e)
            return False


def _clickable_point(el: Any, uia_obj: Optional[Any] = None, win_el: Optional[Any] = None) -> Optional[Tuple[int, int]]:
    """Return a valid clickable (x, y) center on el or its first visible descendant within window bounds."""
    win_box = _rect_tuple(win_el) if win_el is not None else (0, 0, 0, 0)

    def _valid(box: Tuple[int, int, int, int]) -> bool:
        l, t, r, b = box
        if r - l < 6 or b - t < 6:
            return False
        if win_box[2] > win_box[0] and win_box[3] > win_box[1]:
            cx, cy = (l + r) // 2, (t + b) // 2
            if cx < win_box[0] or cx > win_box[2] or cy < win_box[1] or cy > win_box[3]:
                return False
        return True

    box = _rect_tuple(el)
    if _valid(box):
        return ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)

    if uia_obj is not None:
        try:
            walker = uia_obj.ControlViewWalker
            cur = walker.GetFirstChildElement(el)
            steps = 0
            while cur is not None and steps < 6:
                cbox = _rect_tuple(cur)
                if _valid(cbox):
                    return ((cbox[0] + cbox[2]) // 2, (cbox[1] + cbox[3]) // 2)
                cur = walker.GetNextSiblingElement(cur)
                steps += 1
        except Exception:
            pass
    return None


def _invoke_or_click(
    el: Any,
    uia_mod: Any,
    hwnd: Optional[int] = None,
    uia_obj: Optional[Any] = None,
    win_el: Optional[Any] = None,
) -> bool:
    """
    Trigger a WebView2 / WinUI element reliably.
    Performs an actual left mouse click first (ARIA Select/Invoke on WebView2 often skips React onClick).
    """
    pt = _clickable_point(el, uia_obj=uia_obj, win_el=win_el)
    if pt is not None:
        if hwnd:
            _bring_to_foreground(hwnd)
            time.sleep(0.05)
        if _real_mouse_click(pt[0], pt[1]):
            return True

    try:
        inv = el.GetCurrentPattern(UIA_PATTERN_INVOKE)
        if inv:
            ip = inv.QueryInterface(uia_mod.IUIAutomationInvokePattern)
            ip.Invoke()
            return True
    except Exception:
        pass
    try:
        sel = el.GetCurrentPattern(UIA_PATTERN_SELECTION_ITEM)
        if sel:
            si = sel.QueryInterface(uia_mod.IUIAutomationSelectionItemPattern)
            si.Select()
            return True
    except Exception:
        pass
    return False


def _click_element_center(
    el: Any,
    hwnd: Optional[int] = None,
    uia_obj: Optional[Any] = None,
    win_el: Optional[Any] = None,
) -> bool:
    """Click the center of a UIA element (essential for focusing Edit boxes inside WebView2)."""
    pt = _clickable_point(el, uia_obj=uia_obj, win_el=win_el)
    if pt is not None:
        if hwnd:
            _bring_to_foreground(hwnd)
            time.sleep(0.05)
        if _real_mouse_click(pt[0], pt[1]):
            return True
    try:
        el.SetFocus()
        return True
    except Exception:
        return False


def parse_chat_row_texts(
    texts: List[str],
    row_name: str = "",
    unread_filter_active: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Parse text/name tokens from a single WhatsApp chat list row into structured metadata:
    {sender, unread_count, preview, time, is_unread}.
    Returns None for placeholder/section rows or malformed entries.
    """
    raw_items: List[str] = []
    seen_raw = set()
    for t in [*(texts or []), row_name or ""]:
        if not t:
            continue
        for line in str(t).splitlines():
            clean = re.sub(r"\s+", " ", line).strip()
            if not clean:
                continue
            low = clean.lower()
            if low in _IGNORED_PREVIEW_TOKENS:
                continue
            if clean not in seen_raw:
                seen_raw.add(clean)
                raw_items.append(clean)

    if not raw_items:
        return None

    joined_low = " ".join(raw_items).lower()
    if any(
        phrase in joined_low
        for phrase in ("no unread chats", "no unread messages", "view all chats", "clear filter", "loading your chats")
    ):
        return None

    unread_count = 0
    is_unread = False
    sender = ""
    time_label = ""
    preview_parts: List[str] = []

    # Check if row_name itself encodes multiple comma/newline chunks or unread label
    for item in raw_items:
        low = item.lower()
        if low in _IGNORED_ROW_LABELS:
            if low == "unread":
                is_unread = True
            continue

        m_unread = _UNREAD_PHRASE_RE.search(item)
        if m_unread and ("unread" in low):
            is_unread = True
            if m_unread.group(1):
                try:
                    unread_count = max(unread_count, int(m_unread.group(1)))
                except ValueError:
                    pass
            # If item only stated unread count, skip adding as sender/preview
            stripped_u = _UNREAD_PHRASE_RE.sub("", item).strip(" ,:-•")
            if not stripped_u:
                continue
            item = stripped_u

        # Pure unread badge counter at bottom-right of row (e.g. "2" or "99+")
        if sender and re.fullmatch(r"\d{1,3}\+?", item):
            is_unread = True
            try:
                unread_count = max(unread_count, int(item.rstrip("+")))
            except ValueError:
                pass
            continue

        if _TIME_RE.match(item):
            if not time_label:
                time_label = item
            continue

        if not sender:
            sender = item
        else:
            preview_parts.append(item)

    if not sender or sender.lower() in _IGNORED_ROW_LABELS:
        return None

    # Deduplicate preview vs row_name concatenation if row_name repeated sender + preview
    cleaned_preview = ""
    for part in preview_parts:
        if part.lower() == sender.lower():
            continue
        if part.lower().startswith(sender.lower() + " ") and len(preview_parts) == 1:
            continue
        cleaned_preview = part
        break

    if unread_filter_active:
        is_unread = True
        if unread_count <= 0:
            unread_count = 1
    elif is_unread and unread_count <= 0:
        unread_count = 1

    return {
        "sender": sender,
        "unread_count": unread_count,
        "preview": cleaned_preview,
        "time": time_label,
        "is_unread": is_unread,
    }


def _collect_row_texts(uia_obj: Any, uia_mod: Any, row_el: Any, max_nodes: int = 16) -> List[str]:
    """Collect descendant element Names inside one chat row using a lightweight bounded walk."""
    texts: List[str] = []
    try:
        walker = uia_obj.ControlViewWalker
        first_child = walker.GetFirstChildElement(row_el)
        if not first_child:
            return texts
        stack = [first_child]
        seen_nodes = 0
        while stack and seen_nodes < max_nodes:
            cur = stack.pop(0)
            if not cur:
                continue
            seen_nodes += 1
            nm = (cur.CurrentName or "").strip()
            if nm:
                texts.append(nm)
            child = walker.GetFirstChildElement(cur)
            if child:
                stack.append(child)
            sib = walker.GetNextSiblingElement(cur)
            if sib:
                stack.append(sib)
    except Exception:
        pass
    return texts


def _find_sidebar_container(uia_obj: Any, uia_mod: Any, win_el: Any) -> Optional[Any]:
    """Locate the left-hand #pane-side chat list container with early-exit FindFirst."""
    try:
        c_pane = uia_obj.CreatePropertyCondition(uia_mod.UIA_AutomationIdPropertyId, "pane-side")
        found = win_el.FindFirst(uia_mod.TreeScope_Descendants, c_pane)
        if found is not None:
            return found
    except Exception:
        pass

    win_l, win_t, win_r, win_b = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)
    win_h = max(win_b - win_t, 600)
    try:
        list_cond = uia_obj.CreateOrCondition(
            uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_DATAGRID),
            uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_LIST),
        )
        lists = win_el.FindAll(uia_mod.TreeScope_Descendants, list_cond)
        for i in range(min(lists.Length, 10)):
            cand = lists.GetElement(i)
            cname = (cand.CurrentName or "").lower()
            l, t, r, b = _rect_tuple(cand)
            if "chat" in cname or (r > l and l < win_l + win_w * 0.42 and (b - t) > win_h * 0.30):
                return cand
    except Exception:
        pass
    return None


def _find_filter_button(
    uia_obj: Any,
    uia_mod: Any,
    win_el: Any,
    target: str = "unread",
    scope_el: Optional[Any] = None,
) -> Optional[Any]:
    """Locate the 'Unread' or 'All' filter pill button quickly via FindFirst before fallback scan."""
    search_root = scope_el or win_el
    ctrl_cond = uia_obj.CreateOrCondition(
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_BUTTON),
        uia_obj.CreateOrCondition(
            uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_TABITEM),
            uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_RADIOBUTTON),
        ),
    )

    for exact_label in (target.capitalize(), target.lower()):
        try:
            exact_cond = uia_obj.CreateAndCondition(
                uia_obj.CreatePropertyCondition(uia_mod.UIA_NamePropertyId, exact_label),
                ctrl_cond,
            )
            hit = search_root.FindFirst(uia_mod.TreeScope_Descendants, exact_cond)
            if hit is not None:
                return hit
        except Exception:
            pass

    items = search_root.FindAll(uia_mod.TreeScope_Descendants, ctrl_cond)
    win_l, _, win_r, _ = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 800)
    target_low = target.lower()

    for i in range(min(items.Length, 60)):
        el = items.GetElement(i)
        name = (el.CurrentName or "").strip()
        if not name:
            continue
        nl = name.lower()
        el_l, _, el_r, _ = _rect_tuple(el)
        if el_r > el_l and el_l > win_l + win_w * 0.50:
            continue
        if nl == target_low or re.match(rf"^{re.escape(target_low)}(?:\s*\(?\d+\)?)?$", nl):
            return el
    return None


def _wait_for_sidebar_ready(uia_obj: Any, uia_mod: Any, win_el: Any, timeout: float = 2.5) -> Optional[Any]:
    """Wait briefly until WhatsApp WebView2/WinUI renders its sidebar, returning #pane-side if found."""
    cond_pane = uia_obj.CreatePropertyCondition(uia_mod.UIA_AutomationIdPropertyId, "pane-side")
    cond_edit = uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_EDIT)
    deadline = time.time() + timeout
    while True:
        try:
            pane = win_el.FindFirst(uia_mod.TreeScope_Descendants, cond_pane)
            if pane is not None:
                return pane
            if win_el.FindFirst(uia_mod.TreeScope_Descendants, cond_edit) is not None:
                return None
        except Exception:
            pass
        if time.time() >= deadline:
            return None
        time.sleep(0.2)


def _find_chat_rows(
    uia_obj: Any,
    uia_mod: Any,
    win_el: Any,
    max_rows: int = 25,
    container: Optional[Any] = None,
) -> List[Any]:
    """Return UIA elements representing chat rows in WhatsApp's left sidebar."""
    win_l, _, win_r, _ = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)

    if container is None:
        container = _find_sidebar_container(uia_obj, uia_mod, win_el)

    scope_root = container or win_el
    row_cond = uia_obj.CreateOrCondition(
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_DATAITEM),
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_LISTITEM),
    )
    items = scope_root.FindAll(uia_mod.TreeScope_Descendants, row_cond)
    rows: List[Any] = []
    for i in range(min(items.Length, max_rows * 2)):
        el = items.GetElement(i)
        l, t, r, b = _rect_tuple(el)
        w = r - l
        h = b - t
        if w > 0 and h > 0:
            if h < 36 or h > 160:
                continue
            if container is None and l >= win_l + win_w * 0.45:
                continue
        rows.append(el)
        if len(rows) >= max_rows:
            break
    return rows


def _extract_active_chat_from_win(uia_obj: Any, uia_mod: Any, win_el: Any) -> str:
    """Read the currently open chat's contact/group name from compose box label or chat header."""
    win_l, win_t, win_r, win_b = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)
    win_h = max(win_b - win_t, 600)

    # Scope to #main if present so we skip sidebar nodes cleanly
    main_pane = None
    try:
        main_pane = win_el.FindFirst(
            uia_obj.TreeScope_Descendants,
            uia_obj.CreatePropertyCondition(uia_mod.UIA_AutomationIdPropertyId, "main"),
        )
    except Exception:
        main_pane = None
    scope = main_pane or win_el

    # 1. Most reliable in WhatsApp Web/Desktop: compose box aria-label "Type a message to <Name>"
    edit_cond = uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_EDIT)
    edits = scope.FindAll(uia_mod.TreeScope_Descendants, edit_cond)
    for i in range(min(edits.Length, 10)):
        el = edits.GetElement(i)
        name = (el.CurrentName or "").strip()
        m = re.match(r"^(?:type a message to|type to|message)\s+(.+)$", name, re.I)
        if m:
            candidate = m.group(1).strip()
            if candidate and candidate.lower() not in ("whatsapp", "search"):
                return candidate

    # 2. Fallback: header button / heading in the top-right chat pane
    hdr_cond = uia_obj.CreateOrCondition(
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_BUTTON),
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_TEXT),
    )
    hdr_els = scope.FindAll(uia_mod.TreeScope_Descendants, hdr_cond)
    for i in range(min(hdr_els.Length, 40)):
        el = hdr_els.GetElement(i)
        l, t, r, b = _rect_tuple(el)
        if r <= l or b <= t:
            continue
        if l < win_l + win_w * 0.30 or t > win_t + min(150, int(win_h * 0.22)):
            continue
        nm = (el.CurrentName or "").strip()
        nl = nm.lower()
        if not nm or nl in (
            "profile details", "voice call", "video call", "search", "search...",
            "menu", "more options", "close", "minimize", "maximize", "restore",
        ):
            continue
        if re.match(r"^(?:last seen|online|typing|click here for contact info)", nl):
            continue
        if len(nm) <= 60:
            return nm
    return ""


_CHAT_CHROME_IGNORE = {
    "today",
    "yesterday",
    "read",
    "delivered",
    "sent",
    "sending",
    "forwarded",
    "react",
    "reply",
    "forward",
    "menu",
    "more",
    "scroll to bottom",
    "down",
    "voice message",
    "video call",
    "voice call",
    "search",
    "profile details",
    "disappearing messages",
    "messages and calls are end-to-end encrypted. only people in this chat can read, listen to, or share them. click to learn more.",
    "messages and calls are end-to-end encrypted",
}


def extract_relevant_chat_snippets(
    ordered_texts: List[str],
    active_chat: str = "",
    limit: int = 4,
) -> List[str]:
    """Filter UIA message-pane text nodes down to actual message content/links (preferring unread items)."""
    cleaned: List[str] = []
    unread_idx = -1
    active_low = (active_chat or "").strip().lower()

    for raw in ordered_texts or []:
        t = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not t:
            continue
        tl = t.lower()
        if re.fullmatch(r"\d+\s+unread\s+messages?", tl):
            unread_idx = len(cleaned)
            continue
        if tl in _CHAT_CHROME_IGNORE or tl == active_low or _TIME_RE.match(t):
            continue
        if tl.startswith(("messages and calls are end-to-end encrypted", "type a message", "click to learn more")):
            continue
        if re.fullmatch(r"[\W_]+", t) or re.fullmatch(r"\d{1,3}", t):
            continue
        cleaned.append(t)

    if not cleaned:
        return []

    if unread_idx >= 0 and unread_idx < len(cleaned):
        candidate = cleaned[unread_idx:]
    else:
        candidate = cleaned[-max(limit, 1) :]

    # Preserve order while deduplicating adjacent identical strings
    deduped: List[str] = []
    for item in candidate:
        if not deduped or deduped[-1] != item:
            deduped.append(item)
    return deduped[-limit:]


def _extract_chat_messages_from_win(
    uia_obj: Any,
    uia_mod: Any,
    win_el: Any,
    limit: int = 4,
) -> Tuple[str, List[str]]:
    """Read visible incoming/latest messages and links from the active right-hand chat pane (#main)."""
    win_l, win_t, win_r, win_b = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)
    win_h = max(win_b - win_t, 600)
    active_chat = _extract_active_chat_from_win(uia_obj, uia_mod, win_el)

    main_pane = None
    try:
        main_pane = win_el.FindFirst(
            uia_obj.TreeScope_Descendants,
            uia_obj.CreatePropertyCondition(uia_mod.UIA_AutomationIdPropertyId, "main"),
        )
    except Exception:
        main_pane = None
    scope = main_pane or win_el

    cond = uia_obj.CreateOrCondition(
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_TEXT),
        uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_HYPERLINK),
    )
    found = scope.FindAll(uia_mod.TreeScope_Descendants, cond)
    items: List[Tuple[int, int, str]] = []
    min_left = win_l + int(win_w * 0.28)
    min_top = win_t + min(115, int(win_h * 0.16))
    max_bottom = win_b - min(80, int(win_h * 0.12))

    # Focus on the tail end where newest messages live to stay sub-second even in long chats
    total = found.Length
    start_idx = max(0, total - 80)
    for i in range(start_idx, total):
        el = found.GetElement(i)
        l, t, r, b = _rect_tuple(el)
        if r > l and b > t:
            if l < min_left or t < min_top or b > max_bottom:
                continue
        txt = (el.CurrentName or "").strip()
        if el.CurrentControlType == UIA_HYPERLINK and ("http" not in txt.lower()):
            try:
                vp = el.GetCurrentPattern(UIA_PATTERN_VALUE)
                if vp:
                    url_val = str(vp.QueryInterface(uia_mod.IUIAutomationValuePattern).CurrentValue or "").strip()
                    if url_val:
                        txt = url_val
            except Exception:
                pass
        if txt:
            items.append((t, l, txt))

    items.sort(key=lambda row: (row[0], row[1]))
    snippets = extract_relevant_chat_snippets([row[2] for row in items], active_chat=active_chat, limit=limit)
    return active_chat, snippets


def summarize_active_chat(limit: int = 4) -> Dict[str, Any]:
    """Read and summarize the latest/unread messages in the currently open WhatsApp chat."""
    hwnd = _find_whatsapp_hwnd()
    if not hwnd:
        return {"ok": False, "sender": "", "messages": [], "summary": "WhatsApp is not open right now, sir."}
    try:
        with _com_session():
            uia_obj, uia_mod = _get_uia()
            win_el = _get_uia_window(uia_obj, uia_mod, hwnd)
            if win_el is None:
                return {"ok": False, "sender": "", "messages": [], "summary": "WhatsApp window is not accessible right now, sir."}
            active_chat, snippets = _extract_chat_messages_from_win(uia_obj, uia_mod, win_el, limit=limit)
            if not snippets:
                who = active_chat or "this chat"
                return {
                    "ok": False,
                    "sender": active_chat,
                    "messages": [],
                    "summary": f"I couldn't read any recent message text in {who}, sir.",
                }
            combined = "\n".join(snippets)
            summary = message_summarizer.format_sender_summary(active_chat or "They", combined, use_ai=True)
            return {
                "ok": True,
                "sender": active_chat,
                "messages": snippets,
                "summary": summary,
            }
    except Exception as e:
        return {"ok": False, "sender": "", "messages": [], "summary": f"Couldn't read the WhatsApp message, sir: {e}"}


def _build_chat_open_result(
    uia_obj: Any,
    uia_mod: Any,
    win_el: Any,
    resolved_name: str,
) -> app_launcher.LaunchResult:
    """Summarize the opened chat's latest/unread messages quickly without reading raw links."""
    time.sleep(0.22)
    try:
        _, snippets = _extract_chat_messages_from_win(uia_obj, uia_mod, win_el, limit=4)
    except Exception:
        snippets = []

    if snippets:
        combined = "\n".join(snippets)
        msg_summary = message_summarizer.summarize_content(combined, kind="WhatsApp message", max_chars=140, use_ai=False)
        if msg_summary:
            if msg_summary.lower().startswith(("a youtube", "an instagram", "a facebook", "a tiktok", "a post on x", "a linkedin", "a github", "a spotify", "a reddit", "a link")):
                spoken = f"Opened {resolved_name}'s chat, sir. They sent {msg_summary}."
            else:
                spoken = f"Opened {resolved_name}'s chat, sir. {msg_summary}"
            return app_launcher.LaunchResult(
                ok=True,
                app_name="WhatsApp",
                query=resolved_name,
                verified=True,
                message=spoken,
            )

    return app_launcher.LaunchResult(
        ok=True,
        app_name="WhatsApp",
        query=resolved_name,
        verified=True,
        message=f"Opening WhatsApp chat with {resolved_name}, sir.",
    )


def get_active_chat_name() -> str:
    """Return the name of the chat currently open in WhatsApp Desktop, or ''."""
    hwnd = _find_whatsapp_hwnd()
    if not hwnd:
        return ""
    try:
        with _com_session():
            uia_obj, uia_mod = _get_uia()
            win_el = _get_uia_window(uia_obj, uia_mod, hwnd)
            if win_el is None:
                return ""
            return _extract_active_chat_from_win(uia_obj, uia_mod, win_el)
    except Exception as e:
        _logger.debug("get_active_chat_name error: %s", e)
        return ""


def get_unread_chats(
    limit: int = 8,
    ensure_open: bool = True,
    activate_unread_filter: bool = True,
) -> Dict[str, Any]:
    """
    Open/focus WhatsApp and inspect actual unread chats via Windows UI Automation.
    Falls back to OS notifications only if live UIA inspection could not access WhatsApp.
    """
    hwnd = None
    launch_res = app_launcher.LaunchResult(
        ok=True,
        app_name="WhatsApp",
        query="whatsapp",
        message="WhatsApp is ready.",
    )
    if ensure_open:
        hwnd, launch_res = ensure_whatsapp_window()
    else:
        hwnd = _find_whatsapp_hwnd()

    if hwnd:
        try:
            with _com_session():
                uia_obj, uia_mod = _get_uia()
                win_el = _get_uia_window(uia_obj, uia_mod, hwnd)
                if win_el is not None:
                    pane_side = _wait_for_sidebar_ready(uia_obj, uia_mod, win_el, timeout=2.5)
                    unread_btn = _find_filter_button(uia_obj, uia_mod, win_el, "unread")
                    unread_filter_active = False

                    if activate_unread_filter and unread_btn is not None:
                        already = _is_element_selected(unread_btn, uia_mod)
                        if already:
                            unread_filter_active = True
                        elif _invoke_or_click(unread_btn, uia_mod, hwnd, uia_obj=uia_obj, win_el=win_el):
                            time.sleep(0.28)
                            unread_filter_active = True

                    rows = _find_chat_rows(uia_obj, uia_mod, win_el, max_rows=max(limit * 3, 20), container=pane_side)
                    chats: List[Dict[str, Any]] = []
                    seen_senders = set()

                    for row in rows:
                        row_name = (row.CurrentName or "").strip()
                        texts = _collect_row_texts(uia_obj, uia_mod, row)
                        parsed = parse_chat_row_texts(
                            texts,
                            row_name=row_name,
                            unread_filter_active=unread_filter_active,
                        )
                        if not parsed:
                            continue
                        if not unread_filter_active and not parsed.get("is_unread"):
                            continue
                        key = parsed["sender"].lower()
                        if key in seen_senders:
                            continue
                        seen_senders.add(key)
                        chats.append(parsed)
                        if len(chats) >= limit:
                            break

                    return {
                        "ok": True,
                        "uia_available": True,
                        "unread_filter_used": unread_filter_active,
                        "chats": chats,
                        "source": "uia",
                        "launched": launch_res.to_dict(),
                    }
        except Exception as e:
            _logger.warning("WhatsApp UIA unread scan failed: %s", e)

    # Fallback ONLY when live UIA wasn't available
    notif_msgs = notification_watcher.get_recent_whatsapp_messages(limit=limit)
    chats_fb = [
        {
            "sender": m.get("sender", ""),
            "unread_count": 1,
            "preview": m.get("message", ""),
            "time": "",
            "is_unread": True,
        }
        for m in notif_msgs
        if m.get("sender")
    ]
    return {
        "ok": launch_res.ok,
        "uia_available": False,
        "unread_filter_used": False,
        "chats": chats_fb,
        "source": "notifications" if chats_fb else "none",
        "launched": launch_res.to_dict(),
    }


def _find_sidebar_search_box(uia_obj: Any, uia_mod: Any, win_el: Any) -> Optional[Any]:
    """Locate the left sidebar 'Search or start a new chat' Edit control quickly."""
    win_l, _, win_r, _ = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)
    edit_cond = uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_EDIT)

    for exact_name in ("Search or start a new chat", "Search input textbox"):
        try:
            c = uia_obj.CreateAndCondition(
                edit_cond,
                uia_obj.CreatePropertyCondition(uia_mod.UIA_NamePropertyId, exact_name),
            )
            hit = win_el.FindFirst(uia_mod.TreeScope_Descendants, c)
            if hit is not None:
                return hit
        except Exception:
            pass

    first_edit = win_el.FindFirst(uia_mod.TreeScope_Descendants, edit_cond)
    if first_edit is not None:
        name = (first_edit.CurrentName or "").strip().lower()
        el_l, _, el_r, _ = _rect_tuple(first_edit)
        if (el_r <= el_l or el_l < win_l + win_w * 0.45) and ("type a message" not in name):
            return first_edit
    return None


def _match_sender_row(
    uia_obj: Any,
    uia_mod: Any,
    win_el: Any,
    target_sender: str,
    unread_filter_active: bool = False,
    container: Optional[Any] = None,
) -> Optional[Tuple[Any, str]]:
    """Find best matching chat row element for target_sender (or first unread row if target empty)."""
    rows = _find_chat_rows(uia_obj, uia_mod, win_el, max_rows=25, container=container)
    target_l = target_sender.strip().lower()
    best_partial: Optional[Tuple[Any, str]] = None

    for row in rows:
        row_name = (row.CurrentName or "").strip()
        texts = _collect_row_texts(uia_obj, uia_mod, row)
        parsed = parse_chat_row_texts(texts, row_name=row_name, unread_filter_active=unread_filter_active)
        if not parsed:
            continue
        sender_name = parsed["sender"]
        if not target_l:
            return (row, sender_name)
        sl = sender_name.lower()
        if sl == target_l:
            return (row, sender_name)
        if target_l in sl or sl in target_l:
            if best_partial is None:
                best_partial = (row, sender_name)
    return best_partial


def _click_and_verify_row(
    uia_obj: Any,
    uia_mod: Any,
    win_el: Any,
    hwnd: int,
    row_el: Any,
    resolved_name: str,
    target_sender: str,
) -> Optional[app_launcher.LaunchResult]:
    """Click a chat row with real mouse click and verify the target chat actually opened."""
    if not _invoke_or_click(row_el, uia_mod, hwnd, uia_obj=uia_obj, win_el=win_el):
        return None
    time.sleep(0.22)
    active = _extract_active_chat_from_win(uia_obj, uia_mod, win_el)
    if target_sender:
        tl = target_sender.lower()
        rl = resolved_name.lower()
        if active:
            al = active.lower()
            if tl not in al and al not in tl and rl not in al and al not in rl:
                return None
    elif not active:
        return None
    return _build_chat_open_result(uia_obj, uia_mod, win_el, active or resolved_name)


def open_chat(sender: Optional[str] = None) -> app_launcher.LaunchResult:
    """
    Open WhatsApp Desktop and click/open the requested sender's chat (or first unread chat).
    Uses fast scoped UIA, real mouse clicks, and search-box fallback with verification.
    """
    hwnd, launch_res = ensure_whatsapp_window()
    if not launch_res.ok:
        return launch_res

    target_sender = (sender or "").strip()
    if target_sender.lower() in ("whatsapp", "someone", "unknown", "unread", "unread chats"):
        target_sender = ""

    if hwnd:
        try:
            with _com_session():
                uia_obj, uia_mod = _get_uia()
                win_el = _get_uia_window(uia_obj, uia_mod, hwnd)
                if win_el is not None:
                    pane_side = _wait_for_sidebar_ready(uia_obj, uia_mod, win_el, timeout=2.5)
                    unread_btn = _find_filter_button(uia_obj, uia_mod, win_el, "unread")
                    unread_active = bool(unread_btn is not None and _is_element_selected(unread_btn, uia_mod))

                    # 1. If no specific sender was named, ensure Unread filter then open top unread chat
                    if not target_sender:
                        if unread_btn is not None and not unread_active:
                            if _invoke_or_click(unread_btn, uia_mod, hwnd, uia_obj=uia_obj, win_el=win_el):
                                time.sleep(0.28)
                                unread_active = True
                        matched = _match_sender_row(
                            uia_obj, uia_mod, win_el, "", unread_filter_active=unread_active, container=pane_side
                        )
                        if matched:
                            row_el, resolved_name = matched
                            res = _click_and_verify_row(uia_obj, uia_mod, win_el, hwnd, row_el, resolved_name, "")
                            if res is not None:
                                return res
                            return _build_chat_open_result(uia_obj, uia_mod, win_el, resolved_name)
                        return app_launcher.LaunchResult(
                            ok=True,
                            app_name="WhatsApp",
                            query="whatsapp",
                            verified=True,
                            message="Opened WhatsApp, sir, though I don't see any unread chat to open right now.",
                        )

                    # 2. Try matching target_sender directly in currently visible chat rows
                    matched = _match_sender_row(
                        uia_obj, uia_mod, win_el, target_sender, unread_filter_active=unread_active, container=pane_side
                    )
                    if matched:
                        row_el, resolved_name = matched
                        res = _click_and_verify_row(uia_obj, uia_mod, win_el, hwnd, row_el, resolved_name, target_sender)
                        if res is not None:
                            return res

                    # 3. Switch back to 'All' filter if 'Unread' was hiding the contact, then check rows again
                    all_btn = _find_filter_button(uia_obj, uia_mod, win_el, "all")
                    if unread_active and all_btn is not None and not _is_element_selected(all_btn, uia_mod):
                        _invoke_or_click(all_btn, uia_mod, hwnd, uia_obj=uia_obj, win_el=win_el)
                        time.sleep(0.28)
                        matched = _match_sender_row(
                            uia_obj, uia_mod, win_el, target_sender, unread_filter_active=False, container=pane_side
                        )
                        if matched:
                            row_el, resolved_name = matched
                            res = _click_and_verify_row(uia_obj, uia_mod, win_el, hwnd, row_el, resolved_name, target_sender)
                            if res is not None:
                                return res

                    # 4. Use sidebar Search box via real mouse click (or Ctrl+Alt+/)
                    import pyautogui
                    import pyperclip

                    _bring_to_foreground(hwnd)
                    search_box = _find_sidebar_search_box(uia_obj, uia_mod, win_el)
                    if search_box is not None:
                        _click_element_center(search_box, hwnd, uia_obj=uia_obj, win_el=win_el)
                    else:
                        pyautogui.hotkey("ctrl", "alt", "/")
                    time.sleep(0.18)
                    pyautogui.hotkey("ctrl", "a")
                    pyautogui.press("backspace")
                    pyperclip.copy(target_sender)
                    pyautogui.hotkey("ctrl", "v")
                    time.sleep(0.55)

                    # Click best matching search result in UIA
                    matched_search = _match_sender_row(
                        uia_obj, uia_mod, win_el, target_sender, unread_filter_active=False, container=pane_side
                    )
                    if matched_search:
                        row_el, resolved_name = matched_search
                        res = _click_and_verify_row(uia_obj, uia_mod, win_el, hwnd, row_el, resolved_name, target_sender)
                        if res is not None:
                            return res

                    # Keyboard fallback inside search results
                    pyautogui.press("down")
                    time.sleep(0.12)
                    pyautogui.press("enter")
                    time.sleep(0.25)
                    active = _extract_active_chat_from_win(uia_obj, uia_mod, win_el)
                    if active:
                        return _build_chat_open_result(uia_obj, uia_mod, win_el, active)
        except Exception as e:
            _logger.warning("UIA open_chat error: %s", e)

    # Final fallback if UIA was unreachable
    if not target_sender:
        return app_launcher.LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query="whatsapp",
            verified=True,
            message="Opened WhatsApp messages, sir.",
        )

    try:
        import pyautogui
        import pyperclip

        time.sleep(1.0)
        if hwnd:
            _bring_to_foreground(hwnd)
        pyperclip.copy(target_sender)
        pyautogui.hotkey("ctrl", "alt", "/")
        time.sleep(0.35)
        pyautogui.hotkey("ctrl", "a")
        pyautogui.hotkey("ctrl", "v")
        time.sleep(0.75)
        pyautogui.press("down")
        time.sleep(0.15)
        pyautogui.press("enter")
        return app_launcher.LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query=target_sender,
            verified=False,
            message=f"Opened WhatsApp and searched for {target_sender}, sir.",
        )
    except Exception as e:
        return app_launcher.LaunchResult(
            ok=True,
            app_name="WhatsApp",
            query=target_sender,
            verified=False,
            message=f"Opened WhatsApp, sir, though I couldn't select {target_sender}'s chat ({e}).",
            error=str(e),
        )


def _find_compose_box(uia_obj: Any, uia_mod: Any, win_el: Any) -> Optional[Any]:
    """Locate the bottom-right WhatsApp message input textbox via UIA."""
    win_l, win_t, win_r, win_b = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)
    win_h = max(win_b - win_t, 600)

    cond = uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_EDIT)
    edits = win_el.FindAll(uia_mod.TreeScope_Descendants, cond)
    best_match = None
    for i in range(min(edits.Length, 25)):
        el = edits.GetElement(i)
        name = (el.CurrentName or "").strip().lower()
        el_l, el_t, el_r, el_b = _rect_tuple(el)
        if "search" in name:
            continue
        if re.match(r"^(?:type a message|type to|message\b)", name):
            return el
        if el_r > el_l and el_l >= win_l + win_w * 0.28 and el_t >= win_t + win_h * 0.55:
            best_match = el
    return best_match


def _find_send_button(uia_obj: Any, uia_mod: Any, win_el: Any) -> Optional[Any]:
    """Locate the Send button next to the compose box (visible once text is entered)."""
    win_l, win_t, win_r, win_b = _rect_tuple(win_el)
    win_w = max(win_r - win_l, 900)
    win_h = max(win_b - win_t, 600)

    cond = uia_obj.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, UIA_BUTTON)
    btns = win_el.FindAll(uia_mod.TreeScope_Descendants, cond)
    for i in range(min(btns.Length, 160)):
        el = btns.GetElement(i)
        name = (el.CurrentName or "").strip().lower()
        if name != "send":
            continue
        el_l, el_t, el_r, _ = _rect_tuple(el)
        if el_r > el_l and el_l >= win_l + win_w * 0.50 and el_t >= win_t + win_h * 0.55:
            return el
    return None


def reply_to_chat(message: str, sender: Optional[str] = None) -> app_launcher.LaunchResult:
    """
    Send a reply message in WhatsApp Desktop.
    If sender is provided, opens/switches to that chat first; otherwise replies in the
    currently active WhatsApp chat.
    """
    reply_text = (message or "").strip()
    if not reply_text:
        return app_launcher.LaunchResult(
            ok=False,
            app_name="WhatsApp",
            query=sender or "",
            message="What should I reply, sir?",
            error="empty_message",
        )

    target_sender = (sender or "").strip()
    if target_sender:
        active_now = get_active_chat_name()
        if not active_now or target_sender.lower() not in active_now.lower():
            open_res = open_chat(target_sender)
            if not open_res.ok:
                return open_res
            time.sleep(0.35)

    hwnd, launch_res = ensure_whatsapp_window()
    if not launch_res.ok or not hwnd:
        return app_launcher.LaunchResult(
            ok=False,
            app_name="WhatsApp",
            query=target_sender,
            message=launch_res.message or "Couldn't open WhatsApp to send your reply, sir.",
            error=launch_res.error or "whatsapp_not_open",
        )

    try:
        with _com_session():
            uia_obj, uia_mod = _get_uia()
            win_el = _get_uia_window(uia_obj, uia_mod, hwnd)
            if win_el is None:
                return app_launcher.LaunchResult(
                    ok=False,
                    app_name="WhatsApp",
                    query=target_sender,
                    message="WhatsApp window is not accessible right now, sir.",
                    error="uia_window_missing",
                )

            _wait_for_sidebar_ready(uia_obj, uia_mod, win_el, timeout=2.0)
            active_chat = _extract_active_chat_from_win(uia_obj, uia_mod, win_el) or target_sender
            compose = _find_compose_box(uia_obj, uia_mod, win_el)
            if compose is None:
                return app_launcher.LaunchResult(
                    ok=False,
                    app_name="WhatsApp",
                    query=active_chat,
                    message="No WhatsApp chat is currently open to reply to, sir. Tell me which contact to message.",
                    error="no_active_chat",
                )

            import pyautogui
            import pyperclip

            _bring_to_foreground(hwnd)
            _click_element_center(compose, hwnd, uia_obj=uia_obj, win_el=win_el)
            time.sleep(0.14)

            pyperclip.copy(reply_text)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.15)

            send_btn = _find_send_button(uia_obj, uia_mod, win_el)
            if send_btn is not None:
                _invoke_or_click(send_btn, uia_mod, hwnd, uia_obj=uia_obj, win_el=win_el)
            else:
                pyautogui.press("enter")

            label = active_chat or "the active chat"
            return app_launcher.LaunchResult(
                ok=True,
                app_name="WhatsApp",
                query=label,
                verified=True,
                message=f"Replied to {label}, sir.",
            )
    except Exception as e:
        return app_launcher.LaunchResult(
            ok=False,
            app_name="WhatsApp",
            query=target_sender,
            message=f"Couldn't send the WhatsApp reply, sir: {e}",
            error=str(e),
        )
