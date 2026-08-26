"""Tests for dictation state machine."""

from jot.core.state_machine import (
    DictationEvent,
    DictationFailure,
    DictationOutcome,
    DictationState,
    DictationStateMachine,
)


def test_idle_to_warming():
    result = DictationStateMachine.transition(DictationState.idle(), DictationEvent.HOTKEY_BEGIN)
    assert result and result.kind == "warming"


def test_warming_to_recording():
    result = DictationStateMachine.transition(DictationState.warming(), DictationEvent.ENGINE_STARTED)
    assert result and result.kind == "recording"


def test_recording_finalize_to_transcribing():
    state = DictationState.recording()
    state = DictationStateMachine.transition(state, DictationEvent.FINALIZE)
    assert state and state.kind == "finalizing"
    state = DictationStateMachine.transition(state, DictationEvent.AUDIO_FINALIZED)
    assert state and state.kind == "transcribing"


def test_transcribing_to_inserted():
    state = DictationState.transcribing()
    state = DictationStateMachine.transition(state, DictationEvent.TRANSCRIPT_READY)
    assert state and state.kind == "inserting"
    state = DictationStateMachine.transition(state, DictationEvent.INSERTED)
    assert state and state.kind == "done"
    assert state.outcome == DictationOutcome.INSERTED


def test_no_audio_fails():
    state = DictationState.finalizing()
    result = DictationStateMachine.transition(state, DictationEvent.NO_AUDIO_CAPTURED)
    assert result and result.kind == "failed"
    assert result.failure == DictationFailure.NO_AUDIO
