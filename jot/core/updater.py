"""GitHub release checker and pip-based updater (Sparkle-style for Windows/Linux)."""

from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

import httpx

from jot import __version__

GITHUB_OWNER = "QuarkOS"
GITHUB_REPO = "jot-gemini-transcribe-linux-windows"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
GIT_INSTALL_URL = f"git+https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}.git"
CHECK_INTERVAL_SECONDS = 24 * 3600


class UpdateCheckStatus(Enum):
    OK = "ok"
    NO_RELEASES = "no_releases"
    NETWORK_ERROR = "network_error"


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    tag: str
    url: str
    notes: str


@dataclass(frozen=True)
class UpdateCheckResult:
    status: UpdateCheckStatus
    release: Optional[ReleaseInfo] = None


def parse_version(version: str) -> tuple[int, ...]:
    """Parse semver-ish strings into comparable integer tuples."""
    cleaned = version.strip().lstrip("v")
    parts: list[int] = []
    for segment in cleaned.split("."):
        match = re.match(r"(\d+)", segment)
        if not match:
            break
        parts.append(int(match.group(1)))
    return tuple(parts)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def _release_from_payload(data: dict) -> Optional[ReleaseInfo]:
    tag = (data.get("tag_name") or "").lstrip("v")
    if not tag:
        return None
    return ReleaseInfo(
        version=tag,
        tag=data.get("tag_name") or f"v{tag}",
        url=data.get("html_url") or f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest",
        notes=(data.get("body") or "").strip(),
    )


async def fetch_latest_release() -> UpdateCheckResult:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                GITHUB_API,
                headers={"Accept": "application/vnd.github+json"},
            )
        if resp.status_code == 404:
            return UpdateCheckResult(status=UpdateCheckStatus.NO_RELEASES)
        if resp.status_code != 200:
            return UpdateCheckResult(status=UpdateCheckStatus.NETWORK_ERROR)
        release = _release_from_payload(resp.json())
        if not release:
            return UpdateCheckResult(status=UpdateCheckStatus.NO_RELEASES)
        return UpdateCheckResult(status=UpdateCheckStatus.OK, release=release)
    except httpx.HTTPError:
        return UpdateCheckResult(status=UpdateCheckStatus.NETWORK_ERROR)


def fetch_latest_release_sync() -> UpdateCheckResult:
    import asyncio

    return asyncio.run(fetch_latest_release())


def install_release(tag: str) -> tuple[bool, str]:
    """Upgrade the installed package from GitHub. Returns (success, message)."""
    spec = f"{GIT_INSTALL_URL}@{tag}"
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", spec],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, "Update timed out after 5 minutes."
    except OSError as exc:
        return False, str(exc)

    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = tail[-1] if tail else f"exit code {proc.returncode}"
        return False, detail
    return True, f"Updated to {tag.lstrip('v')}. Restart Jot to use the new version."


class UpdateChecker:
    """Background update checks with optional callback on the main thread."""

    def __init__(
        self,
        *,
        current_version: str = __version__,
        on_update_available: Optional[Callable[[ReleaseInfo], None]] = None,
        get_skipped_version: Callable[[], str] = lambda: "",
        get_last_check: Callable[[], float] = lambda: 0.0,
        set_last_check: Callable[[float], None] = lambda _t: None,
        auto_check_enabled: Callable[[], bool] = lambda: True,
    ) -> None:
        self._current = current_version
        self._on_update = on_update_available
        self._get_skipped = get_skipped_version
        self._get_last_check = get_last_check
        self._set_last_check = set_last_check
        self._auto_check = auto_check_enabled
        self._thread: Optional[threading.Thread] = None

    def check_now(self, *, force: bool = False) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run_check,
            args=(force,),
            daemon=True,
            name="jot-update-check",
        )
        self._thread.start()

    def check_on_startup(self) -> None:
        if not self._auto_check():
            return
        now = time.time()
        if now - self._get_last_check() < CHECK_INTERVAL_SECONDS:
            return
        self.check_now(force=False)

    def _run_check(self, force: bool) -> None:
        result = fetch_latest_release_sync()
        self._set_last_check(time.time())
        release = result.release
        if result.status != UpdateCheckStatus.OK or not release:
            return
        if not is_newer(release.version, self._current):
            return
        if not force and release.version == self._get_skipped():
            return
        if self._on_update:
            self._on_update(release)
