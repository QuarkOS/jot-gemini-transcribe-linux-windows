"""Dictation session orchestrator."""

from __future__ import annotations

import asyncio
import threading
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from jot.core.audio_engine import AudioCaptureEngine
from jot.core.gemini_client import TranscriptionError
from jot.core.history_store import HistoryStore
from jot.core.hotkey_processor import HotkeyIntent
from jot.core.insertion import InsertionCoordinator, InsertionOutcome
from jot.core.state_machine import DictationEvent, DictationFailure, DictationOutcome, DictationState, DictationStateMachine
from jot.core.settings import SettingsStore
from jot.core.transcription import TranscriptionService


class HUDState(Enum):
    HIDDEN = "hidden"
    IDLE_DOT = "idle_dot"
    LISTENING = "listening"
    PROCESSING = "processing"
    SUCCESS = "success"
    NOTICE = "notice"
    ERROR = "error"


@dataclass
class HUDUpdate:
    state: HUDState
    message: str = ""
    level: float = 0.0
    locked: bool = False
    elapsed: float = 0.0
    slow: bool = False


class DictationCoordinator:
    """Orchestrates audio capture, transcription, and text insertion."""

    SILENCE_PEAK_THRESHOLD = 0.02
    MIN_SPEECH_DURATION = 0.3

    def __init__(
        self,
        settings: SettingsStore,
        on_hud: Callable[[HUDUpdate], None],
        on_sound: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._settings = settings
        self._on_hud = on_hud
        self._on_sound = on_sound
        self._audio = AudioCaptureEngine(on_level=self._on_audio_level)
        self._history = HistoryStore()
        self._insertion = InsertionCoordinator()
        self._transcription = TranscriptionService(settings)
        self._state = DictationState.idle()
        self._session_id: Optional[str] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _run_async(self, coro):
        if self._loop:
            asyncio.run_coroutine_threadsafe(coro, self._loop)

    def _transition(self, event: DictationEvent, failure: Optional[DictationFailure] = None) -> None:
        new_state = DictationStateMachine.transition(self._state, event, failure)
        if new_state is None:
            return
        self._state = new_state
        self._sync_hud()

    def _sync_hud(self) -> None:
        s = self._state
        if s.kind == "idle":
            show_idle = self._settings.get().show_idle_indicator
            self._on_hud(HUDUpdate(HUDState.IDLE_DOT if show_idle else HUDState.HIDDEN))
        elif s.kind == "warming":
            self._on_hud(HUDUpdate(HUDState.LISTENING, locked=False))
        elif s.kind == "recording":
            self._on_hud(HUDUpdate(HUDState.LISTENING, locked=s.locked))
        elif s.kind in ("finalizing", "transcribing"):
            self._on_hud(HUDUpdate(HUDState.PROCESSING))
        elif s.kind == "inserting":
            self._on_hud(HUDUpdate(HUDState.PROCESSING))
        elif s.kind == "done":
            if s.outcome == DictationOutcome.INSERTED:
                self._on_hud(HUDUpdate(HUDState.SUCCESS, message="Inserted"))
                self._play("success")
            elif s.outcome == DictationOutcome.COPIED_TO_CLIPBOARD:
                self._on_hud(HUDUpdate(HUDState.NOTICE, message="Copied — press Ctrl+V"))
            elif s.outcome == DictationOutcome.SILENT:
                self._on_hud(HUDUpdate(HUDState.NOTICE, message="No speech detected"))
            elif s.outcome == DictationOutcome.QUEUED_FOR_RETRY:
                self._on_hud(HUDUpdate(HUDState.NOTICE, message="Queued for retry"))
            else:
                self._on_hud(HUDUpdate(HUDState.SUCCESS))
            threading.Timer(1.5, lambda: self._reset_to_idle()).start()
        elif s.kind == "cancelled":
            self._on_hud(HUDUpdate(HUDState.HIDDEN))
            self._play("cancel")
            threading.Timer(0.5, lambda: self._reset_to_idle()).start()
        elif s.kind == "failed":
            msg = self._failure_message(s.failure)
            self._on_hud(HUDUpdate(HUDState.ERROR, message=msg))
            self._play("error")
            threading.Timer(2.0, lambda: self._reset_to_idle()).start()

    def _reset_to_idle(self) -> None:
        self._state = DictationState.idle()
        self._sync_hud()

    def _failure_message(self, failure: Optional[DictationFailure]) -> str:
        messages = {
            DictationFailure.AUDIO: "Microphone error",
            DictationFailure.NO_MICROPHONE: "No microphone found",
            DictationFailure.NO_AUDIO: "No audio captured",
            DictationFailure.NETWORK: "Network error — retry from History",
            DictationFailure.AUTH: "Invalid API key — check Settings",
            DictationFailure.MODEL_ACCESS: "Model unavailable — check Settings",
            DictationFailure.TIMEOUT: "Request timed out",
            DictationFailure.RATE_LIMITED: "Rate limited — try again shortly",
            DictationFailure.QUOTA_EXHAUSTED: "Daily quota exhausted",
        }
        return messages.get(failure, "Something went wrong") if failure else "Error"

    def _play(self, name: str) -> None:
        if self._on_sound and self._settings.get().sounds_enabled:
            self._on_sound(name)

    def _on_audio_level(self, level: float) -> None:
        if self._state.kind == "recording":
            self._on_hud(HUDUpdate(HUDState.LISTENING, level=level, locked=self._state.locked))

    def handle_intent(self, intent: HotkeyIntent) -> None:
        if intent == HotkeyIntent.BEGIN:
            self._begin()
        elif intent == HotkeyIntent.LOCK_IN:
            self._transition(DictationEvent.LOCK_IN)
        elif intent == HotkeyIntent.FINALIZE:
            self._finalize()
        elif intent == HotkeyIntent.CANCEL:
            self._cancel()
        elif intent == HotkeyIntent.ABORT_ACCIDENTAL:
            self._transition(DictationEvent.ABORT_ACCIDENTAL)
        elif intent == HotkeyIntent.SHORT_TAP_HINT:
            self._on_hud(HUDUpdate(HUDState.NOTICE, message="Hold to dictate · Space while held for hands-free"))
            threading.Timer(2.0, self._sync_hud).start()

    def _begin(self) -> None:
        if self._state.kind not in ("idle",):
            return
        if not self._settings.get_api_key():
            self._on_hud(HUDUpdate(HUDState.ERROR, message="Add your Gemini API key in Settings"))
            return
        self._transition(DictationEvent.HOTKEY_BEGIN)
        try:
            session = self._audio.start()
            self._session_id = self._history.create_session(session.wav_path)
            self._transition(DictationEvent.ENGINE_STARTED)
            self._play("start")
        except Exception:
            self._transition(DictationEvent.ENGINE_FAILED, DictationFailure.AUDIO)

    def _finalize(self) -> None:
        if self._state.kind not in ("warming", "recording", "finalizing"):
            return
        self._transition(DictationEvent.FINALIZE)
        try:
            wav_path, duration, peak = self._audio.stop()
        except Exception:
            self._transition(DictationEvent.ENGINE_FAILED, DictationFailure.AUDIO)
            return

        if duration < self.MIN_SPEECH_DURATION and peak < self.SILENCE_PEAK_THRESHOLD:
            self._transition(DictationEvent.SILENCE_ONLY)
            if self._session_id:
                self._history.update(self._session_id, status="silent", duration_seconds=duration)
            return

        if duration <= 0:
            self._transition(DictationEvent.NO_AUDIO_CAPTURED)
            return

        self._transition(DictationEvent.AUDIO_FINALIZED)
        self._play("stop")
        self._run_async(self._transcribe_and_insert(wav_path, duration))

    async def _transcribe_and_insert(self, wav_path, duration: float) -> None:
        try:
            result = await self._transcription.transcribe(wav_path, duration)
        except TranscriptionError as e:
            failure = self._map_error(e)
            self._transition(DictationEvent.TRANSCRIPT_FAILED, failure)
            if self._session_id:
                self._history.update(
                    self._session_id, status="failed", duration_seconds=duration,
                    error=e.kind, raw_transcript="",
                )
            return

        if self._session_id:
            self._history.update(
                self._session_id,
                status="transcribed",
                raw_transcript=result.raw_transcript,
                final_transcript=result.cleaned_transcript,
                duration_seconds=duration,
            )

        self._transition(DictationEvent.TRANSCRIPT_READY)
        outcome = self._insertion.insert(result.cleaned_transcript)
        if outcome == InsertionOutcome.INSERTED:
            self._transition(DictationEvent.INSERTED)
            if self._session_id:
                self._history.update(self._session_id, status="inserted")
        else:
            self._transition(DictationEvent.INSERTION_FELL_BACK_TO_CLIPBOARD)
            if self._session_id:
                self._history.update(self._session_id, status="clipboard")

    def _cancel(self) -> None:
        if self._state.kind in ("idle", "done", "cancelled", "failed"):
            return
        if self._state.kind in ("warming", "recording"):
            try:
                self._audio.stop()
            except Exception:
                pass
        self._transition(DictationEvent.CANCEL)
        if self._session_id:
            self._history.update(self._session_id, status="cancelled")

    def _map_error(self, e: TranscriptionError) -> DictationFailure:
        mapping = {
            "auth": DictationFailure.AUTH,
            "timeout": DictationFailure.TIMEOUT,
            "network": DictationFailure.NETWORK,
            "model_unavailable": DictationFailure.MODEL_ACCESS,
            "bad_request": DictationFailure.BAD_REQUEST,
            "rate_limited_daily": DictationFailure.QUOTA_EXHAUSTED,
            "rate_limited_transient": DictationFailure.RATE_LIMITED,
            "safety_blocked": DictationFailure.SAFETY_BLOCKED,
            "empty_transcript": DictationFailure.NO_AUDIO,
        }
        return mapping.get(e.kind, DictationFailure.NETWORK)

    @property
    def history(self) -> HistoryStore:
        return self._history
