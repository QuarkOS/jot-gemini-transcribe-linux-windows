"""Tests for hotkey processor."""

import pytest

from jot.core.hotkey_processor import HotkeyEvent, HotkeyIntent, HotkeyProcessor, HotkeyTuning


def test_hold_finalizes_on_release():
    p = HotkeyProcessor()
    p.handle(HotkeyEvent.HOTKEY_DOWN, 0.0)
    fx = p.handle(HotkeyEvent.HOTKEY_UP, HotkeyTuning.HOLD_THRESHOLD + 0.1)
    assert HotkeyIntent.FINALIZE in fx.intents
    assert p.phase == "idle"


def test_short_tap_hint_when_double_tap_disabled():
    p = HotkeyProcessor(double_tap_lock_enabled=False)
    p.handle(HotkeyEvent.HOTKEY_DOWN, 0.0)
    fx = p.handle(HotkeyEvent.HOTKEY_UP, 0.1)
    assert HotkeyIntent.SHORT_TAP_HINT in fx.intents


def test_space_lock_hands_free():
    p = HotkeyProcessor()
    p.handle(HotkeyEvent.HOTKEY_DOWN, 0.0)
    fx = p.handle(HotkeyEvent.SPACE_LOCK, 0.05)
    assert HotkeyIntent.LOCK_IN in fx.intents
    assert p.phase == "locked"
    fx = p.handle(HotkeyEvent.HOTKEY_DOWN, 1.0)
    assert HotkeyIntent.FINALIZE in fx.intents


def test_esc_cancels():
    p = HotkeyProcessor()
    p.handle(HotkeyEvent.HOTKEY_DOWN, 0.0)
    fx = p.handle(HotkeyEvent.ESC_DOWN, 0.1)
    assert HotkeyIntent.CANCEL in fx.intents
    assert p.phase == "idle"
