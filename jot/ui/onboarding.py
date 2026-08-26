"""First-run onboarding wizard."""

from __future__ import annotations

import asyncio

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from jot.core.gemini_client import GeminiClient, KeyCheck
from jot.core.settings import SettingsStore


class KeyValidator(QThread):
    finished_check = pyqtSignal(str, str)  # status, message

    def __init__(self, key: str, endpoint: str) -> None:
        super().__init__()
        self._key = key
        self._endpoint = endpoint

    def run(self) -> None:
        async def check():
            client = GeminiClient(api_key=self._key)
            result, detail = await client.validate_key(self._endpoint)
            model = await client.resolve_available_model(
                ["gemini-3.5-transcribe", "gemini-2.5-flash"], self._endpoint
            )
            return result, detail, model

        loop = asyncio.new_event_loop()
        result, detail, model = loop.run_until_complete(check())
        loop.close()

        if result == KeyCheck.VALID:
            if model:
                self.finished_check.emit("ok", f"Key valid. Model available: {model}")
            else:
                self.finished_check.emit("warn", "Key valid but gemini-3.5-transcribe may not be available.")
        elif result == KeyCheck.REJECTED:
            self.finished_check.emit("error", detail or "Invalid API key")
        else:
            self.finished_check.emit("warn", "Could not reach Gemini API — you can continue anyway.")


class OnboardingWindow(QWidget):
    completed = pyqtSignal()

    def __init__(self, store: SettingsStore, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self.setWindowTitle("Welcome to Jot")
        self.setMinimumSize(520, 420)
        self._stack = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.addWidget(self._stack)
        self._build_pages()

    def _build_pages(self) -> None:
        # Page 0: Welcome
        welcome = QWidget()
        wl = QVBoxLayout(welcome)
        wl.addWidget(QLabel("<h1>Welcome to Jot</h1>"))
        wl.addWidget(QLabel(
            "<p>Hold <b>Right Ctrl</b>, speak, release — your words appear wherever your cursor is.</p>"
            "<p>Powered by Gemini 3.5 Transcribe.</p>"
        ))
        next0 = QPushButton("Get started")
        next0.clicked.connect(lambda: self._stack.setCurrentIndex(1))
        wl.addWidget(next0)
        wl.addStretch()
        self._stack.addWidget(welcome)

        # Page 1: API Key
        key_page = QWidget()
        kl = QVBoxLayout(key_page)
        kl.addWidget(QLabel("<h2>Step 1: Gemini API Key</h2>"))
        kl.addWidget(QLabel(
            "Get a free key at "
            "<a href='https://aistudio.google.com/apikey'>Google AI Studio</a>. "
            "Stored securely in your system keychain."
        ))
        self._key_input = QLineEdit()
        self._key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._key_input.setPlaceholderText("Paste your API key")
        kl.addWidget(self._key_input)
        self._key_status = QLabel("")
        kl.addWidget(self._key_status)
        key_row = QHBoxLayout()
        validate_btn = QPushButton("Validate")
        validate_btn.clicked.connect(self._validate_key)
        next1 = QPushButton("Continue")
        next1.clicked.connect(self._save_key_and_continue)
        key_row.addWidget(validate_btn)
        key_row.addWidget(next1)
        kl.addLayout(key_row)
        kl.addStretch()
        self._stack.addWidget(key_page)

        # Page 2: Hotkey info
        hotkey_page = QWidget()
        hl = QVBoxLayout(hotkey_page)
        hl.addWidget(QLabel("<h2>Step 2: Your dictation key</h2>"))
        hl.addWidget(QLabel(
            "<p>Default: <b>Right Ctrl</b> — hold to record, release to transcribe.</p>"
            "<p><b>Hands-free:</b> Hold Right Ctrl, tap Space, let go. Press Right Ctrl again to finish.</p>"
            "<p><b>Cancel:</b> Press Esc while recording.</p>"
            "<p>You can change the key in Settings → General.</p>"
        ))
        next2 = QPushButton("Continue")
        next2.clicked.connect(lambda: self._stack.setCurrentIndex(3))
        hl.addWidget(next2)
        hl.addStretch()
        self._stack.addWidget(hotkey_page)

        # Page 3: Test
        test_page = QWidget()
        tl = QVBoxLayout(test_page)
        tl.addWidget(QLabel("<h2>Step 3: Try it</h2>"))
        tl.addWidget(QLabel("Hold Right Ctrl and say something. Or type here to test insertion:"))
        self._test_field = QTextEdit()
        self._test_field.setPlaceholderText("Hold Right Ctrl and speak…")
        tl.addWidget(self._test_field)
        finish = QPushButton("Finish setup")
        finish.clicked.connect(self._finish)
        tl.addWidget(finish)
        self._stack.addWidget(test_page)

    def _validate_key(self) -> None:
        key = self._key_input.text().strip()
        if not key:
            self._key_status.setText("Enter a key first.")
            return
        self._key_status.setText("Checking…")
        cfg = self._store.get().gemini_config()
        self._validator = KeyValidator(key, cfg.endpoint)
        self._validator.finished_check.connect(self._on_key_check)
        self._validator.start()

    def _on_key_check(self, status: str, message: str) -> None:
        color = {"ok": "green", "warn": "orange", "error": "red"}.get(status, "black")
        self._key_status.setText(f'<span style="color:{color}">{message}</span>')

    def _save_key_and_continue(self) -> None:
        key = self._key_input.text().strip()
        if key:
            self._store.set_api_key(key)
        self._stack.setCurrentIndex(2)

    def _finish(self) -> None:
        self._store.update(has_completed_onboarding=True)
        self.completed.emit()
        self.close()
