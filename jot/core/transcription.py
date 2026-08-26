"""Transcription pipeline: WAV → FLAC → Gemini → optional cleanup."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from jot.core.audio_engine import AudioCaptureEngine
from jot.core.gemini_client import GeminiClient, TranscriptionError, overall_deadline
from jot.core.settings import SettingsStore
from jot.core.validation_gate import apply_replacements, strip_artifacts, validate


@dataclass
class TranscriptionResult:
    raw_transcript: str
    cleaned_transcript: str
    model_id: str


CLEANUP_DEADLINE = 1.5


class TranscriptionService:
    def __init__(self, settings: SettingsStore) -> None:
        self._settings = settings
        self._vocabulary_suppressed: int | None = None

    async def transcribe(self, wav_path: Path, duration: float) -> TranscriptionResult:
        api_key = self._settings.get_api_key()
        if not api_key:
            raise TranscriptionError("auth", "No API key configured")

        settings = self._settings.get()
        config = settings.gemini_config()
        policy = settings.formatting
        client = GeminiClient(api_key=api_key)

        import io
        import soundfile as sf

        data, sr = sf.read(str(wav_path), dtype="int16")
        buf = io.BytesIO()
        sf.write(buf, data, sr, format="FLAC", subtype="PCM_16")
        flac_data = buf.getvalue()

        vocabulary = self._vocabulary(settings)
        deadline = overall_deadline(duration)

        raw = await self._transcribe_with_retry(
            client, flac_data, config, policy.mode, vocabulary, deadline, settings.uses_legacy_transcribe_endpoint
        )

        trimmed = raw.strip()
        if not trimmed and duration >= 0.6:
            raw = await self._send_transcribe(
                client, flac_data, config, policy.mode, vocabulary, deadline, settings.uses_legacy_transcribe_endpoint
            )
            trimmed = raw.strip()

        if not trimmed:
            raise TranscriptionError("empty_transcript")

        rules = settings.replacements
        if not policy.cleanup_pass:
            text = apply_replacements(rules, trimmed)
            return TranscriptionResult(trimmed, text, f"{config.transcribe_model}/{policy.mode}")

        cleaned = await self._cleanup_or_fallback(client, trimmed, config, rules)
        return TranscriptionResult(trimmed, cleaned, f"{config.transcribe_model}/{policy.mode}+{config.cleanup_model}")

    def _vocabulary(self, settings) -> list[str]:
        vocab = [v.strip() for v in settings.vocabulary if v.strip()]
        if self._vocabulary_suppressed is not None and self._vocabulary_suppressed == hash(tuple(vocab)):
            return []
        return vocab

    async def _transcribe_with_retry(self, client, flac_data, config, mode, vocabulary, deadline, legacy):
        try:
            return await self._send_transcribe(client, flac_data, config, mode, vocabulary, deadline, legacy)
        except TranscriptionError as e:
            if e.kind in ("network", "timeout"):
                await asyncio.sleep(0.5)
                return await self._send_transcribe(client, flac_data, config, mode, vocabulary, deadline, legacy)
            raise

    async def _send_transcribe(self, client, flac_data, config, mode, vocabulary, deadline, legacy):
        try:
            if legacy:
                return await client.transcribe_legacy(
                    flac_data, model=config.transcribe_model, endpoint=config.endpoint,
                    deadline=deadline, custom_vocabulary=vocabulary,
                )
            return await client.transcribe_interaction(
                flac_data, model=config.transcribe_model, endpoint=config.endpoint,
                mode=mode, custom_vocabulary=vocabulary, deadline=deadline,
            )
        except TranscriptionError as e:
            if e.kind == "bad_request" and vocabulary:
                text = await self._send_transcribe(client, flac_data, config, mode, [], deadline, legacy)
                self._vocabulary_suppressed = hash(tuple(vocabulary))
                return text
            raise

    async def _cleanup_or_fallback(self, client, raw, config, rules) -> str:
        prompt = f"Clean up this transcript for readability. Output only the cleaned text.\n\n{raw}"
        try:
            response = await client.cleanup(
                prompt, model=config.cleanup_model, endpoint=config.endpoint, deadline=CLEANUP_DEADLINE
            )
            cleaned = strip_artifacts(response)
            verdict = validate(raw, cleaned)
            if not verdict.accepted:
                return apply_replacements(rules, raw)
            return apply_replacements(rules, cleaned)
        except Exception:
            return apply_replacements(rules, raw)
