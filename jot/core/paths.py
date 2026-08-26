"""Platform-specific application support paths and file layout."""

from __future__ import annotations

import os
import platform
from pathlib import Path


def app_support_dir() -> Path:
    """Return the per-user application data directory."""
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        path = base / "Jot"
    elif system == "Darwin":
        path = Path.home() / "Library" / "Application Support" / "Jot"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg) if xdg else Path.home() / ".local" / "share"
        path = base / "jot"
    path.mkdir(parents=True, exist_ok=True)
    return path


def recordings_dir() -> Path:
    path = app_support_dir() / "recordings"
    path.mkdir(parents=True, exist_ok=True)
    return path


def history_db_path() -> Path:
    return app_support_dir() / "history.db"


def settings_path() -> Path:
    return app_support_dir() / "settings.json"
