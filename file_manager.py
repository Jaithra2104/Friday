"""
file_manager.py — Safe Windows file & folder navigation and scoped search.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional

KNOWN_FOLDERS: Dict[str, Path] = {
    "desktop": Path.home() / "Desktop",
    "downloads": Path.home() / "Downloads",
    "download": Path.home() / "Downloads",
    "documents": Path.home() / "Documents",
    "document": Path.home() / "Documents",
    "docs": Path.home() / "Documents",
    "pictures": Path.home() / "Pictures",
    "photos": Path.home() / "Pictures",
    "music": Path.home() / "Music",
    "videos": Path.home() / "Videos",
    "home": Path.home(),
    "user": Path.home(),
}


def resolve_folder(query: str) -> Optional[Path]:
    """Resolve a spoken folder name or explicit local path to an existing directory."""
    cleaned = re.sub(r"\b(my|the|folder|directory|open)\b", " ", query.lower()).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)

    if cleaned in KNOWN_FOLDERS:
        folder = KNOWN_FOLDERS[cleaned]
        if folder.is_dir():
            return folder

    for key, folder in KNOWN_FOLDERS.items():
        if key in cleaned and folder.is_dir():
            return folder

    # Explicit path check
    raw_path = Path(os.path.expandvars(os.path.expanduser(query.strip().strip('"'))))
    if raw_path.is_dir():
        return raw_path

    # Search immediate subdirectories of Home / Documents / Desktop / Downloads
    if cleaned:
        for base in (Path.home(), Path.home() / "Documents", Path.home() / "Desktop", Path.home() / "Downloads"):
            if not base.is_dir():
                continue
            try:
                for child in base.iterdir():
                    if child.is_dir() and cleaned in child.name.lower():
                        return child
            except OSError:
                continue
    return None


def open_folder(query: str) -> dict:
    """Open a requested folder in Windows File Explorer."""
    folder = resolve_folder(query)
    if not folder:
        return {
            "ok": False,
            "path": "",
            "message": f"I couldn't locate the folder '{query.strip()}', sir.",
        }
    try:
        os.startfile(str(folder))
        return {
            "ok": True,
            "path": str(folder),
            "message": f"Opened {folder.name} folder, sir.",
        }
    except Exception as e:
        return {
            "ok": False,
            "path": str(folder),
            "message": f"Failed to open folder {folder}: {e}",
        }


def search_files(query: str, limit: int = 8) -> List[str]:
    """Search Desktop, Downloads, and Documents safely for files matching query."""
    term = query.strip().lower()
    if not term:
        return []

    roots = [
        Path.home() / "Desktop",
        Path.home() / "Downloads",
        Path.home() / "Documents",
    ]
    matches: List[str] = []
    max_depth = 3

    for root in roots:
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = len(Path(dirpath).parts) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
            # Skip noisy hidden/cache directories
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
            for fname in filenames:
                if term in fname.lower():
                    matches.append(os.path.join(dirpath, fname))
                    if len(matches) >= limit:
                        return matches
    return matches


def open_file(query: str) -> dict:
    """Open an explicit file path or the best matching file in user folders."""
    raw = Path(os.path.expandvars(os.path.expanduser(query.strip().strip('"'))))
    if raw.is_file():
        os.startfile(str(raw))
        return {"ok": True, "path": str(raw), "message": f"Opened {raw.name}, sir."}

    matches = search_files(query, limit=3)
    if not matches:
        return {
            "ok": False,
            "path": "",
            "message": f"I couldn't find any file matching '{query.strip()}', sir.",
        }
    target = Path(matches[0])
    os.startfile(str(target))
    return {
        "ok": True,
        "path": str(target),
        "matches": matches,
        "message": f"Opened {target.name}, sir.",
    }
