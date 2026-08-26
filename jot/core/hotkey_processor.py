"""Pure hotkey grammar — hold, tap-tap lock, Space-while-holding."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional


class HotkeyIntent(Enum):
    BEGIN = auto()
    LOCK_IN = auto()
    FINALIZE = auto()
    CANCEL = auto()
    ABORT_ACCIDENTAL = auto()
    SHORT_TAP_HINT = auto()


class HotkeyTuning:
    HOLD_THRESHOLD = 0.3
    DOUBLE_TAP_WINDOW = 0.35
    INTERRUPTION_WINDOW = 1.0


class HotkeyEvent(Enum):
    HOTKEY_DOWN = auto()
    HOTKEY_UP = auto()
    ESC_DOWN = auto()
    OTHER_KEY_DOWN = auto()
    SPACE_LOCK = auto()
    DOUBLE_TAP_TIMEOUT = auto()


@dataclass
class HotkeyEffects:
    intents: list[HotkeyIntent] = field(default_factory=list)
    arm_timer: Optional[float] = None
    disarm_timer: bool = False


@dataclass
class HotkeyProcessor:
    """Clock-free hotkey state machine. Pass monotonic timestamps."""

    double_tap_lock_enabled: bool = False
    phase: str = "idle"
    _down_at: float = 0.0
    _session_start_at: float = 0.0
    _swallow_next_up: bool = False

    def reset(self) -> None:
        self.phase = "idle"
        self._swallow_next_up = False

    @property
    def is_key_held(self) -> bool:
        return self.phase == "pressed"

    @property
    def is_session_active(self) -> bool:
        return self.phase != "idle"

    def handle(self, event: HotkeyEvent, now: float) -> HotkeyEffects:
        fx = HotkeyEffects()

        if self.phase == "idle":
            if event == HotkeyEvent.HOTKEY_DOWN:
                self.phase = "pressed"
                self._down_at = now
                self._session_start_at = now
                self._swallow_next_up = False
                fx.intents = [HotkeyIntent.BEGIN]
            elif event == HotkeyEvent.HOTKEY_UP:
                self._swallow_next_up = False

        elif self.phase == "pressed":
            if event == HotkeyEvent.HOTKEY_UP:
                if self._swallow_next_up:
                    self._swallow_next_up = False
                elif now - self._down_at >= HotkeyTuning.HOLD_THRESHOLD:
                    self.phase = "idle"
                    fx.intents = [HotkeyIntent.FINALIZE]
                elif self.double_tap_lock_enabled:
                    self.phase = "pending_second_tap"
                    fx.arm_timer = HotkeyTuning.DOUBLE_TAP_WINDOW
                else:
                    self.phase = "idle"
                    fx.intents = [HotkeyIntent.SHORT_TAP_HINT]
            elif event == HotkeyEvent.ESC_DOWN:
                self.phase = "idle"
                self._swallow_next_up = True
                fx.intents = [HotkeyIntent.CANCEL]
            elif event == HotkeyEvent.OTHER_KEY_DOWN:
                if now - self._session_start_at < HotkeyTuning.INTERRUPTION_WINDOW:
                    self.phase = "idle"
                    self._swallow_next_up = True
                    fx.intents = [HotkeyIntent.ABORT_ACCIDENTAL]
            elif event == HotkeyEvent.SPACE_LOCK:
                self.phase = "locked"
                self._swallow_next_up = True
                fx.intents = [HotkeyIntent.LOCK_IN]

        elif self.phase == "pending_second_tap":
            if event == HotkeyEvent.HOTKEY_DOWN:
                self.phase = "locked"
                self._swallow_next_up = True
                fx.intents = [HotkeyIntent.LOCK_IN]
                fx.disarm_timer = True
            elif event == HotkeyEvent.DOUBLE_TAP_TIMEOUT:
                self.phase = "idle"
                fx.intents = [HotkeyIntent.SHORT_TAP_HINT]
            elif event == HotkeyEvent.ESC_DOWN:
                self.phase = "idle"
                fx.intents = [HotkeyIntent.CANCEL]
                fx.disarm_timer = True
            elif event == HotkeyEvent.OTHER_KEY_DOWN:
                self.phase = "idle"
                fx.disarm_timer = True
                if now - self._session_start_at < HotkeyTuning.INTERRUPTION_WINDOW:
                    fx.intents = [HotkeyIntent.ABORT_ACCIDENTAL]
                else:
                    fx.intents = [HotkeyIntent.CANCEL]
            elif event == HotkeyEvent.HOTKEY_UP:
                self._swallow_next_up = False

        elif self.phase == "locked":
            if event == HotkeyEvent.HOTKEY_DOWN:
                self.phase = "idle"
                self._swallow_next_up = True
                fx.intents = [HotkeyIntent.FINALIZE]
            elif event == HotkeyEvent.ESC_DOWN:
                self.phase = "idle"
                fx.intents = [HotkeyIntent.CANCEL]
            elif event == HotkeyEvent.HOTKEY_UP:
                self._swallow_next_up = False

        return fx
