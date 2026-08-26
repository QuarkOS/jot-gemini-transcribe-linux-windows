"""Validation gate — never insert garbage from cleanup pass."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Verdict:
    accepted: bool
    reason: str | None = None


MIN_LENGTH_RATIO = 0.20
MAX_LENGTH_RATIO = 1.60
MIN_CONTAINMENT = 0.50
MIN_TRIGRAM_SIMILARITY = 0.55

ANSWER_PATTERN = re.compile(
    r"^(sure|okay|certainly|of course|great question|here('s| is)|i can('|no)t|as an ai|i'm (sorry|an ai))\b",
    re.IGNORECASE,
)

NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "twenty": "20",
    "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100",
}


def strip_artifacts(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"```[a-z]*\n?", "", s)
        s = s.replace("```", "").strip()
    for label in ("CLEAN:", "Clean:", "Transcript:", "TRANSCRIPT:"):
        if s.startswith(label):
            s = s[len(label):].strip()
    if len(s) > 1 and s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    return s


def normalize(text: str) -> str:
    s = text.lower()
    for word, digit in NUMBER_WORDS.items():
        s = re.sub(rf"\b{word}\b", digit, s)
    return s


def content_words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", normalize(text)) if w]


def trigrams(s: str) -> set[str]:
    chars = [c for c in s if not c.isspace()]
    if len(chars) < 3:
        return {''.join(chars)} if chars else set()
    return {''.join(chars[i:i + 3]) for i in range(len(chars) - 2)}


def trigram_similarity(a: str, b: str) -> float:
    ta, tb = trigrams(normalize(a)), trigrams(normalize(b))
    if not ta or not tb:
        return 1.0 if a == b else 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def validate(raw: str, cleaned: str) -> Verdict:
    raw_words = content_words(raw)
    clean_words = content_words(cleaned)

    if not clean_words:
        return Verdict(True) if not raw_words else Verdict(False, "empty_output")

    if ANSWER_PATTERN.match(cleaned) and (not clean_words or clean_words[0] != raw_words[0] if raw_words else True):
        return Verdict(False, "answer_pattern")

    lower = cleaned.lower()
    if "as an ai" in lower or "language model" in lower:
        return Verdict(False, "ai_selfreference")

    if not raw_words:
        return Verdict(True)

    ratio = len(clean_words) / len(raw_words)
    if len(raw_words) >= 3 and ratio > MAX_LENGTH_RATIO:
        return Verdict(False, f"expansion_ratio_{ratio:.2f}")
    if len(raw_words) >= 6 and ratio < MIN_LENGTH_RATIO:
        return Verdict(False, f"shrink_ratio_{ratio:.2f}")

    raw_set = set(raw_words)
    contained = sum(1 for w in clean_words if w in raw_set)
    containment = contained / len(clean_words)
    trigram = trigram_similarity(raw, cleaned)
    if containment < MIN_CONTAINMENT and trigram < MIN_TRIGRAM_SIMILARITY:
        return Verdict(False, f"content_divergence_c{containment:.2f}_t{trigram:.2f}")

    return Verdict(True)


def apply_replacements(rules: dict[str, str], text: str) -> str:
    result = text
    for wrong, right in rules.items():
        result = re.sub(re.escape(wrong), right, result, flags=re.IGNORECASE)
    return result
