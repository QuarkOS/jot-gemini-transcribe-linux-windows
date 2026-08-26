"""Main application — wires core engine to PyQt6 UI."""

from __future__ import annotations

import sys
import threading
import time

from PyQt6.QtCore import Qt, QObject, pyqtSignal, QTimer
from PyQt6.QtWidgets import QApplication

from jot import __version__
from jot.core.coordinator import DictationCoordinator, HUDUpdate
from jot.core.hotkey_engine import HotkeyEngine
from jot.core.hotkey_processor import HotkeyProcessor
from jot.core.settings import SettingsStore
from jot.core.updater import (
    ReleaseInfo,
    UpdateChecker,
    UpdateCheckStatus,
    fetch_latest_release_sync,
    is_newer,
)
from jot.ui.history_window import HistoryWindow
from jot.ui.hud import PillHUD
from jot.ui.onboarding import OnboardingWindow
from jot.ui.settings_window import SettingsWindow
from jot.ui.tray import TrayController
from jot.ui.update_prompt import show_check_failed, show_no_update, show_update_dialog


class HUDBridge(QObject):
    updated = pyqtSignal(object)

    def emit_update(self, update: HUDUpdate) -> None:
        self.updated.emit(update)


class UpdateBridge(QObject):
    update_available = pyqtSignal(object)
    check_finished = pyqtSignal(object)  # UpdateCheckResult


class JotApp:
    def __init__(self) -> None:
        self._settings = SettingsStore()
        self._update_bridge = UpdateBridge()
        self._update_bridge.update_available.connect(self._on_update_available)
        self._update_bridge.check_finished.connect(self._on_manual_check_done)
        self._updater = UpdateChecker(
            current_version=__version__,
            on_update_available=lambda r: self._update_bridge.update_available.emit(r),
            get_skipped_version=lambda: self._settings.get().skipped_update_version,
            get_last_check=lambda: self._settings.get().last_update_check,
            set_last_check=lambda t: self._settings.update(last_update_check=t),
            auto_check_enabled=lambda: self._settings.get().auto_check_updates,
        )
        self._processor = HotkeyProcessor(
            double_tap_lock_enabled=self._settings.get().double_tap_lock
        )
        self._hud_widget = PillHUD()
        self._hud_bridge = HUDBridge()
        self._hud_bridge.updated.connect(self._hud_widget.update_hud)
        self._coordinator = DictationCoordinator(
            settings=self._settings,
            on_hud=self._hud_bridge.emit_update,
            on_sound=lambda _: None,
        )
        self._hotkey = HotkeyEngine(
            hotkey=self._settings.get().hotkey,
            processor=self._processor,
            on_intent=self._coordinator.handle_intent,
        )
        self._tray = TrayController()
        self._settings_window: SettingsWindow | None = None
        self._history_window: HistoryWindow | None = None

    def start(self) -> None:
        self._tray.build_menu({
            "Settings": self._show_settings,
            "History": self._show_history,
            "Check for Updates…": self._check_for_updates,
            "---": lambda: None,
            "Quit": QApplication.instance().quit,
        })
        self._tray.show()
        self._hotkey.start()
        self._settings.add_listener(self._on_setting_changed)

        if not self._settings.get().has_completed_onboarding:
            onboarding = OnboardingWindow(self._settings)
            onboarding.completed.connect(self._coordinator._sync_hud)
            onboarding.show()
        else:
            self._coordinator._sync_hud()

        # Sparkle-style: check once per day after launch (non-blocking).
        QTimer.singleShot(3000, self._updater.check_on_startup)

    def _on_setting_changed(self, key: str) -> None:
        if key == "hotkey":
            self._hotkey.update_hotkey(self._settings.get().hotkey)
        if key == "double_tap_lock":
            self._processor.double_tap_lock_enabled = self._settings.get().double_tap_lock

    def _show_settings(self) -> None:
        if not self._settings_window:
            self._settings_window = SettingsWindow(self._settings, on_check_updates=self._check_for_updates)
        self._settings_window.show()
        self._settings_window.raise_()
        self._settings_window.activateWindow()

    def _show_history(self) -> None:
        if not self._history_window:
            self._history_window = HistoryWindow(self._coordinator.history)
        self._history_window.refresh()
        self._history_window.show()
        self._history_window.raise_()
        self._history_window.activateWindow()

    def _check_for_updates(self) -> None:
        def run():
            result = fetch_latest_release_sync()
            self._settings.update(last_update_check=time.time())
            self._update_bridge.check_finished.emit(result)

        threading.Thread(target=run, daemon=True, name="jot-manual-update-check").start()

    def _on_update_available(self, release: ReleaseInfo) -> None:
        show_update_dialog(release, on_skip_version=lambda v: self._settings.update(skipped_update_version=v))

    def _on_manual_check_done(self, result) -> None:
        parent = QApplication.activeWindow()
        if result.status == UpdateCheckStatus.NETWORK_ERROR:
            show_check_failed(parent)
            return
        release = result.release
        if release and is_newer(release.version, __version__):
            show_update_dialog(release, on_skip_version=lambda v: self._settings.update(skipped_update_version=v))
        else:
            show_no_update(parent)

    def stop(self) -> None:
        self._hotkey.stop()


def run_app() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Jot")
    app.setOrganizationName("Jot")
    app.setQuitOnLastWindowClosed(False)

    jot = JotApp()
    jot.start()
    code = app.exec()
    jot.stop()
    return code
