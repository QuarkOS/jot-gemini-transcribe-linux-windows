"""Settings window."""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from jot.core.gemini_client import GeminiClient, KeyCheck
from jot.core.settings import HotkeyChoice, SettingsStore
from jot import __version__


class SettingsWindow(QWidget):
    settings_changed = pyqtSignal()

    def __init__(self, store: SettingsStore, on_check_updates: Optional[Callable[[], None]] = None, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._on_check_updates = on_check_updates
        self.setWindowTitle("Jot Settings")
        self.setMinimumWidth(480)
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # General tab
        general = QWidget()
        form = QFormLayout(general)
        self._api_key = QLineEdit()
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key.setPlaceholderText("Paste your Gemini API key")
        if self._store.get_api_key():
            self._api_key.setText("••••••••••••••••")
        form.addRow("API Key:", self._api_key)

        self._hotkey = QComboBox()
        self._hotkey.addItems(["Right Ctrl", "Right Alt", "Scroll Lock", "Pause"])
        hotkey_map = {"right_ctrl": 0, "right_alt": 1, "scroll_lock": 2, "pause": 3}
        self._hotkey.setCurrentIndex(hotkey_map.get(self._store.get().hotkey, 0))
        form.addRow("Dictation key:", self._hotkey)

        self._idle_dot = QCheckBox("Show idle indicator")
        self._idle_dot.setChecked(self._store.get().show_idle_indicator)
        form.addRow(self._idle_dot)

        self._sounds = QCheckBox("Play sounds")
        self._sounds.setChecked(self._store.get().sounds_enabled)
        form.addRow(self._sounds)

        self._auto_update = QCheckBox("Automatically check for updates")
        self._auto_update.setChecked(self._store.get().auto_check_updates)
        form.addRow(self._auto_update)

        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._save_general)
        form.addRow(save_btn)
        tabs.addTab(general, "General")

        # Dictation tab
        dictation = QWidget()
        dform = QFormLayout(dictation)
        self._mode = QComboBox()
        self._mode.addItems(["Smart (cleaned up)", "Verbatim"])
        self._mode.setCurrentIndex(0 if self._store.get().formatting.mode == "smart" else 1)
        dform.addRow("Transcription mode:", self._mode)

        self._cleanup = QCheckBox("Tone pass (optional cleanup)")
        self._cleanup.setChecked(self._store.get().formatting.cleanup_pass)
        dform.addRow(self._cleanup)

        self._vocab = QLineEdit()
        self._vocab.setText(", ".join(self._store.get().vocabulary))
        self._vocab.setPlaceholderText("Kubernetes, PostgreSQL, …")
        dform.addRow("Dictionary:", self._vocab)

        dict_save = QPushButton("Save")
        dict_save.clicked.connect(self._save_dictation)
        dform.addRow(dict_save)
        tabs.addTab(dictation, "Dictation")

        # Advanced tab
        advanced = QWidget()
        aform = QFormLayout(advanced)
        cfg = self._store.get().gemini_config()
        self._endpoint = QLineEdit(cfg.endpoint)
        self._model = QLineEdit(cfg.transcribe_model)
        aform.addRow("Endpoint:", self._endpoint)
        aform.addRow("Model:", self._model)
        adv_save = QPushButton("Save")
        adv_save.clicked.connect(self._save_advanced)
        aform.addRow(adv_save)
        tabs.addTab(advanced, "Advanced")

        # About tab
        about = QWidget()
        about_layout = QVBoxLayout(about)
        about_layout.addWidget(QLabel(
            "<h2>Jot</h2>"
            f"<p>Version {__version__}</p>"
            "<p>Gemini 3.5 Transcribe demo for Windows and Linux.</p>"
            "<p>Hold your dictation key, speak, release — polished text lands at your cursor.</p>"
            "<p>Ported from "
            "<a href='https://github.com/google-gemini/jot-gemini-transcribe-macOS'>"
            "google-gemini/jot-gemini-transcribe-macOS</a>.</p>"
            "<p>Your voice goes directly to the Gemini API with your key. "
            "No middleman server.</p>"
        ))
        check_btn = QPushButton("Check for updates…")
        check_btn.clicked.connect(self._check_updates)
        about_layout.addWidget(check_btn)
        about_layout.addStretch()
        tabs.addTab(about, "About")

    def _save_general(self) -> None:
        key_text = self._api_key.text().strip()
        if key_text and not key_text.startswith("•"):
            self._store.set_api_key(key_text)

        hotkey_choices: list[HotkeyChoice] = ["right_ctrl", "right_alt", "scroll_lock", "pause"]
        self._store.update(
            hotkey=hotkey_choices[self._hotkey.currentIndex()],
            show_idle_indicator=self._idle_dot.isChecked(),
            sounds_enabled=self._sounds.isChecked(),
            auto_check_updates=self._auto_update.isChecked(),
        )
        self.settings_changed.emit()
        QMessageBox.information(self, "Saved", "Settings saved.")

    def _save_dictation(self) -> None:
        from dataclasses import replace
        from jot.core.settings import FormattingPolicy

        mode = "smart" if self._mode.currentIndex() == 0 else "verbatim"
        policy = FormattingPolicy(mode=mode, cleanup_pass=self._cleanup.isChecked())
        vocab = [v.strip() for v in self._vocab.text().split(",") if v.strip()]
        self._store.update(formatting=policy, vocabulary=vocab)
        self.settings_changed.emit()
        QMessageBox.information(self, "Saved", "Dictation settings saved.")

    def _save_advanced(self) -> None:
        self._store.update(
            endpoint_override=self._endpoint.text().strip(),
            transcribe_model_override=self._model.text().strip(),
        )
        self.settings_changed.emit()
        QMessageBox.information(self, "Saved", "Advanced settings saved.")

    def _check_updates(self) -> None:
        if self._on_check_updates:
            self._on_check_updates()

    async def validate_api_key(self, key: str) -> KeyCheck:
        cfg = self._store.get().gemini_config()
        client = GeminiClient(api_key=key)
        result, _ = await client.validate_key(cfg.endpoint)
        return result
