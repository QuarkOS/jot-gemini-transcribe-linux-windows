"""Global hotkey listener using pynput."""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from pynput import keyboard

from jot.core.hotkey_processor import HotkeyEvent, HotkeyIntent, HotkeyProcessor
from jot.core.settings import HotkeyChoice

HOTKEY_MAP: dict[HotkeyChoice, set] = {
    "right_ctrl": {keyboard.Key.ctrl_r},
    "right_alt": {keyboard.Key.alt_r},
    "scroll_lock": {keyboard.Key.scroll_lock},
    "pause": {keyboard.Key.pause},
}


class HotkeyEngine:
    """Listens for global hotkey events and emits intents."""

    def __init__(
        self,
        hotkey: HotkeyChoice,
        processor: HotkeyProcessor,
        on_intent: Callable[[HotkeyIntent], None],
    ) -> None:
        self._hotkey_keys = HOTKEY_MAP.get(hotkey, HOTKEY_MAP["right_ctrl"])
        self._processor = processor
        self._on_intent = on_intent
        self._listener: Optional[keyboard.Listener] = None
        self._timer: Optional[threading.Timer] = None
        self._hotkey_down = False
        self._lock = threading.Lock()

    def start(self) -> None:
        self._listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
            suppress=False,
        )
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
        self._disarm_timer()

    def update_hotkey(self, hotkey: HotkeyChoice) -> None:
        self._hotkey_keys = HOTKEY_MAP.get(hotkey, HOTKEY_MAP["right_ctrl"])

    def _on_press(self, key) -> None:
        now = time.monotonic()
        with self._lock:
            if key in self._hotkey_keys:
                self._hotkey_down = True
                fx = self._processor.handle(HotkeyEvent.HOTKEY_DOWN, now)
                self._apply_effects(fx)
            elif key == keyboard.Key.esc and self._processor.is_session_active:
                fx = self._processor.handle(HotkeyEvent.ESC_DOWN, now)
                self._apply_effects(fx)
            elif key == keyboard.Key.space and self._processor.is_key_held:
                fx = self._processor.handle(HotkeyEvent.SPACE_LOCK, now)
                self._apply_effects(fx)
            elif self._processor.is_session_active and key not in self._hotkey_keys:
                fx = self._processor.handle(HotkeyEvent.OTHER_KEY_DOWN, now)
                self._apply_effects(fx)

    def _on_release(self, key) -> None:
        now = time.monotonic()
        with self._lock:
            if key in self._hotkey_keys:
                self._hotkey_down = False
                fx = self._processor.handle(HotkeyEvent.HOTKEY_UP, now)
                self._apply_effects(fx)

    def _apply_effects(self, fx) -> None:
        if fx.disarm_timer:
            self._disarm_timer()
        if fx.arm_timer is not None:
            self._disarm_timer()
            self._timer = threading.Timer(fx.arm_timer, self._on_timer)
            self._timer.daemon = True
            self._timer.start()
        for intent in fx.intents:
            self._on_intent(intent)

    def _on_timer(self) -> None:
        fx = self._processor.handle(HotkeyEvent.DOUBLE_TAP_TIMEOUT, time.monotonic())
        self._apply_effects(fx)

    def _disarm_timer(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
