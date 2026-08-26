"""User settings backed by JSON on disk."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from typing import Callable, Literal

from jot.core.paths import settings_path

TranscriptionMode = Literal["verbatim", "smart"]
HotkeyChoice = Literal["right_ctrl", "right_alt", "scroll_lock", "pause"]


@dataclass
class GeminiConfig:
    endpoint: str = "https://generativelanguage.googleapis.com"
    transcribe_model: str = "gemini-3.5-transcribe"
    cleanup_model: str = "gemini-3.5-flash-lite"


@dataclass
class FormattingPolicy:
    mode: TranscriptionMode = "smart"
    cleanup_pass: bool = False


@dataclass
class Settings:
    has_completed_onboarding: bool = False
    hotkey: HotkeyChoice = "right_ctrl"
    double_tap_lock: bool = False
    show_idle_indicator: bool = True
    sounds_enabled: bool = True
    auto_check_updates: bool = True
    skipped_update_version: str = ""
    last_update_check: float = 0.0
    endpoint_override: str = ""
    transcribe_model_override: str = ""
    cleanup_model_override: str = ""
    formatting: FormattingPolicy = field(default_factory=FormattingPolicy)
    uses_legacy_transcribe_endpoint: bool = False
    vocabulary: list[str] = field(default_factory=list)
    replacements: dict[str, str] = field(default_factory=dict)
    retention_days: int = 7

    def gemini_config(self) -> GeminiConfig:
        cfg = GeminiConfig()
        if self.endpoint_override.strip():
            cfg.endpoint = self.endpoint_override.strip().rstrip("/")
        if self.transcribe_model_override.strip():
            cfg.transcribe_model = self.transcribe_model_override.strip()
        if self.cleanup_model_override.strip():
            cfg.cleanup_model = self.cleanup_model_override.strip()
        return cfg


class SettingsStore:
    """Thread-safe settings with change notifications."""

    KEYRING_SERVICE = "jot-gemini"

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._settings = Settings()
        self._listeners: list[Callable[[str], None]] = []
        self._load()

    def get(self) -> Settings:
        with self._lock:
            return self._settings

    def update(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self._settings, key):
                    setattr(self._settings, key, value)
            self._save()
            for key in kwargs:
                self._notify(key)

    def add_listener(self, listener: Callable[[str], None]) -> None:
        self._listeners.append(listener)

    def _notify(self, key: str) -> None:
        for listener in self._listeners:
            listener(key)

    def _load(self) -> None:
        path = settings_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            fmt = raw.pop("formatting", {})
            self._settings = Settings(
                **{k: v for k, v in raw.items() if k in Settings.__dataclass_fields__},
                formatting=FormattingPolicy(**fmt) if fmt else FormattingPolicy(),
            )
        except (json.JSONDecodeError, TypeError):
            pass

    def _save(self) -> None:
        data = asdict(self._settings)
        settings_path().write_text(json.dumps(data, indent=2), encoding="utf-8")

    # --- API key via keyring ---

    def get_api_key(self) -> str | None:
        try:
            import keyring

            return keyring.get_password(self.KEYRING_SERVICE, "gemini_api_key")
        except Exception:
            return None

    def set_api_key(self, key: str) -> None:
        import keyring

        keyring.set_password(self.KEYRING_SERVICE, "gemini_api_key", key)
        self._notify("api_key")

    def clear_api_key(self) -> None:
        import keyring

        try:
            keyring.delete_password(self.KEYRING_SERVICE, "gemini_api_key")
        except keyring.errors.PasswordDeleteError:
            pass
        self._notify("api_key")
