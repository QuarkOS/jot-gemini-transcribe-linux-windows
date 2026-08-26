"""Text insertion via clipboard paste ladder."""

from __future__ import annotations

import platform
import subprocess
import time
from dataclasses import dataclass
from enum import Enum, auto

from pynput.keyboard import Controller, Key


class InsertionOutcome(Enum):
    INSERTED = auto()
    COPIED_TO_CLIPBOARD = auto()
    AWAITING_CHIP = auto()


@dataclass
class InsertionCoordinator:
    """Paste text at cursor using clipboard + keyboard shortcut."""

    def insert(self, text: str) -> InsertionOutcome:
        system = platform.system()
        try:
            import pyperclip
        except ImportError:
            return self._fallback_clipboard(text, system)

        try:
            original = pyperclip.paste()
        except Exception:
            original = None

        try:
            pyperclip.copy(text)
            time.sleep(0.05)
            self._send_paste(system)
            time.sleep(0.15)
            if original is not None:
                try:
                    current = pyperclip.paste()
                    if current == text:
                        pyperclip.copy(original)
                except Exception:
                    pass
            return InsertionOutcome.INSERTED
        except Exception:
            try:
                pyperclip.copy(text)
            except Exception:
                pass
            return InsertionOutcome.COPIED_TO_CLIPBOARD

    def _send_paste(self, system: str) -> None:
        kb = Controller()
        if system == "Darwin":
            with kb.pressed(Key.cmd):
                kb.press("v")
                kb.release("v")
        else:
            with kb.pressed(Key.ctrl):
                kb.press("v")
                kb.release("v")

    def _fallback_clipboard(self, text: str, system: str) -> InsertionOutcome:
        if system == "Linux":
            try:
                proc = subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode(), check=True)
                self._send_paste(system)
                return InsertionOutcome.INSERTED
            except Exception:
                pass
        elif system == "Windows":
            try:
                subprocess.run(["clip"], input=text.encode("utf-16le"), check=True, shell=True)
                self._send_paste(system)
                return InsertionOutcome.INSERTED
            except Exception:
                pass
        return InsertionOutcome.COPIED_TO_CLIPBOARD
