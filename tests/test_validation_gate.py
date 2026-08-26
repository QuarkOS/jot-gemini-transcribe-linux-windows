"""Tests for validation gate."""

from jot.core.validation_gate import strip_artifacts, validate


def test_strip_code_fences():
    assert strip_artifacts("```\nHello world\n```") == "Hello world"


def test_reject_answer_pattern():
    raw = "what is the weather today"
    cleaned = "Sure, the weather today is sunny"
    verdict = validate(raw, cleaned)
    assert not verdict.accepted
    assert verdict.reason == "answer_pattern"


def test_accept_faithful_cleanup():
    raw = "um lets meet at one pm actually no make it two pm"
    cleaned = "Let's meet at 2pm."
    verdict = validate(raw, cleaned)
    assert verdict.accepted


def test_reject_ai_self_reference():
    verdict = validate("hello", "As an AI language model, I cannot help")
    assert not verdict.accepted
