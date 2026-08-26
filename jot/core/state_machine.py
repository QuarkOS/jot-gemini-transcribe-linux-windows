"""Pure dictation session state machine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional


class DictationFailure(Enum):
    AUDIO = auto()
    NO_MICROPHONE = auto()
    NO_AUDIO = auto()
    NETWORK = auto()
    AUTH = auto()
    MODEL_ACCESS = auto()
    BAD_REQUEST = auto()
    RATE_LIMITED = auto()
    QUOTA_EXHAUSTED = auto()
    TIMEOUT = auto()
    VALIDATION = auto()
    SAFETY_BLOCKED = auto()
    STORAGE = auto()


class DictationOutcome(Enum):
    INSERTED = auto()
    AWAITING_CHIP = auto()
    COPIED_TO_CLIPBOARD = auto()
    HELD_FOR_SECURE_FIELD = auto()
    QUEUED_FOR_RETRY = auto()
    SILENT = auto()


@dataclass
class DictationState:
    kind: str
    locked: bool = False
    outcome: Optional[DictationOutcome] = None
    failure: Optional[DictationFailure] = None

    @staticmethod
    def idle() -> DictationState:
        return DictationState("idle")

    @staticmethod
    def warming() -> DictationState:
        return DictationState("warming")

    @staticmethod
    def recording(locked: bool = False) -> DictationState:
        return DictationState("recording", locked=locked)

    @staticmethod
    def finalizing() -> DictationState:
        return DictationState("finalizing")

    @staticmethod
    def transcribing() -> DictationState:
        return DictationState("transcribing")

    @staticmethod
    def inserting() -> DictationState:
        return DictationState("inserting")

    @staticmethod
    def done(outcome: DictationOutcome) -> DictationState:
        return DictationState("done", outcome=outcome)

    @staticmethod
    def cancelled() -> DictationState:
        return DictationState("cancelled")

    @staticmethod
    def failed(failure: DictationFailure) -> DictationState:
        return DictationState("failed", failure=failure)

    @property
    def is_terminal(self) -> bool:
        return self.kind in ("done", "cancelled", "failed")


class DictationEvent(Enum):
    HOTKEY_BEGIN = auto()
    LOCK_IN = auto()
    FINALIZE = auto()
    CANCEL = auto()
    ABORT_ACCIDENTAL = auto()
    ENGINE_STARTED = auto()
    ENGINE_FAILED = auto()
    AUDIO_FINALIZED = auto()
    NO_AUDIO_CAPTURED = auto()
    SILENCE_ONLY = auto()
    TRANSCRIPT_READY = auto()
    TRANSCRIPT_FAILED = auto()
    QUEUED_FOR_RETRY = auto()
    INSERTED = auto()
    INSERTION_FELL_BACK_TO_CLIPBOARD = auto()
    FRONTMOST_CHANGED_AWAITING_CHIP = auto()
    INSERTION_BLOCKED_SECURE = auto()


class DictationStateMachine:
    """Pure transition function for session lifecycle rules."""

    @staticmethod
    def transition(state: DictationState, event: DictationEvent, failure: Optional[DictationFailure] = None) -> Optional[DictationState]:
        k = state.kind

        if k == "idle" and event == DictationEvent.HOTKEY_BEGIN:
            return DictationState.warming()

        if k == "warming":
            if event == DictationEvent.ENGINE_STARTED:
                return DictationState.recording(False)
            if event == DictationEvent.ENGINE_FAILED:
                return DictationState.failed(failure or DictationFailure.AUDIO)
            if event in (DictationEvent.CANCEL, DictationEvent.ABORT_ACCIDENTAL):
                return DictationState.cancelled()
            if event == DictationEvent.FINALIZE:
                return DictationState.finalizing()

        if k == "recording":
            if event == DictationEvent.LOCK_IN and not state.locked:
                return DictationState.recording(True)
            if event == DictationEvent.FINALIZE:
                return DictationState.finalizing()
            if event in (DictationEvent.CANCEL, DictationEvent.ABORT_ACCIDENTAL):
                return DictationState.cancelled()
            if event == DictationEvent.ENGINE_FAILED:
                return DictationState.finalizing()

        if k == "finalizing":
            if event == DictationEvent.AUDIO_FINALIZED:
                return DictationState.transcribing()
            if event == DictationEvent.NO_AUDIO_CAPTURED:
                return DictationState.failed(DictationFailure.NO_AUDIO)
            if event == DictationEvent.SILENCE_ONLY:
                return DictationState.done(DictationOutcome.SILENT)
            if event == DictationEvent.CANCEL:
                return DictationState.cancelled()

        if k == "transcribing":
            if event == DictationEvent.TRANSCRIPT_READY:
                return DictationState.inserting()
            if event == DictationEvent.SILENCE_ONLY:
                return DictationState.done(DictationOutcome.SILENT)
            if event == DictationEvent.TRANSCRIPT_FAILED:
                return DictationState.failed(failure or DictationFailure.NETWORK)
            if event == DictationEvent.QUEUED_FOR_RETRY:
                return DictationState.done(DictationOutcome.QUEUED_FOR_RETRY)
            if event == DictationEvent.CANCEL:
                return DictationState.cancelled()

        if k == "inserting":
            if event == DictationEvent.INSERTED:
                return DictationState.done(DictationOutcome.INSERTED)
            if event == DictationEvent.INSERTION_FELL_BACK_TO_CLIPBOARD:
                return DictationState.done(DictationOutcome.COPIED_TO_CLIPBOARD)
            if event == DictationEvent.FRONTMOST_CHANGED_AWAITING_CHIP:
                return DictationState.done(DictationOutcome.AWAITING_CHIP)
            if event == DictationEvent.INSERTION_BLOCKED_SECURE:
                return DictationState.done(DictationOutcome.HELD_FOR_SECURE_FIELD)

        return None
