"""Gemini API client for transcription."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal

import httpx


class TranscriptionError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        self.kind = kind
        self.detail = detail
        super().__init__(f"{kind}: {detail}")


class KeyCheck(Enum):
    VALID = "valid"
    REJECTED = "rejected"
    UNREACHABLE = "unreachable"


TranscriptionMode = Literal["verbatim", "smart"]


@dataclass
class GeminiClient:
    api_key: str
    timeout: float = 600.0

    def _headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

    async def validate_key(self, endpoint: str) -> tuple[KeyCheck, str | None]:
        url = f"{endpoint.rstrip('/')}/v1beta/models?pageSize=1"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=self._headers())
        except httpx.RequestError:
            return KeyCheck.UNREACHABLE, None

        if resp.status_code == 200:
            return KeyCheck.VALID, None
        if resp.status_code in (400, 401, 403):
            return KeyCheck.REJECTED, _error_message(resp.text)
        if 500 <= resp.status_code <= 599:
            return KeyCheck.UNREACHABLE, None
        return KeyCheck.REJECTED, _error_message(resp.text)

    async def resolve_available_model(self, candidates: list[str], endpoint: str) -> str | None:
        async with httpx.AsyncClient(timeout=8.0) as client:
            for model in candidates:
                url = f"{endpoint.rstrip('/')}/v1beta/models/{model}"
                try:
                    resp = await client.get(url, headers=self._headers())
                    if resp.status_code == 200:
                        return model
                except httpx.RequestError:
                    continue
        return None

    async def transcribe_interaction(
        self,
        audio: bytes,
        *,
        model: str,
        endpoint: str,
        mode: TranscriptionMode,
        custom_vocabulary: list[str],
        deadline: float,
    ) -> str:
        body: dict[str, Any] = {
            "model": model,
            "input": [{"type": "audio", "mime_type": "audio/flac", "data": base64.b64encode(audio).decode()}],
        }
        config = _transcription_config(mode, custom_vocabulary)
        if config:
            body["generation_config"] = {"transcription_config": config}

        data = await self._post(f"{endpoint.rstrip('/')}/v1beta/interactions", body, deadline, model_in_path=False)
        return _extract_interaction_text(data)

    async def transcribe_legacy(
        self,
        flac_data: bytes,
        *,
        model: str,
        endpoint: str,
        deadline: float,
        custom_vocabulary: list[str],
    ) -> str:
        audio_config: dict[str, Any] = {"wordTimestamp": True, "diarization": False}
        if custom_vocabulary:
            audio_config["customVocabulary"] = custom_vocabulary
        body = {
            "contents": [{"role": "user", "parts": [
                {"inline_data": {"mime_type": "audio/flac", "data": base64.b64encode(flac_data).decode()}}
            ]}],
            "generationConfig": {"temperature": 0, "audioTranscriptionConfig": audio_config},
        }
        url = f"{endpoint.rstrip('/')}/v1beta/models/{model}:generateContent"
        data = await self._post(url, body, deadline)
        return _extract_text(data)

    async def cleanup(self, prompt: str, *, model: str, endpoint: str, deadline: float) -> str:
        thinking = {"thinkingBudget": 0} if model.startswith("gemini-2") else {"thinkingLevel": "low"}
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "thinkingConfig": thinking},
        }
        url = f"{endpoint.rstrip('/')}/v1beta/models/{model}:generateContent"
        data = await self._post(url, body, deadline)
        return _extract_text(data)

    async def _post(self, url: str, body: dict, deadline: float, *, model_in_path: bool = True, retry_429: bool = False) -> dict:
        try:
            async with httpx.AsyncClient(timeout=deadline) as client:
                resp = await client.post(url, headers=self._headers(), json=body)
        except httpx.TimeoutException:
            raise TranscriptionError("timeout")
        except httpx.RequestError as e:
            code = getattr(e, "errno", str(e))
            raise TranscriptionError("network", str(code))

        if resp.status_code == 200:
            return resp.json()

        if resp.status_code == 401:
            raise TranscriptionError("auth")
        if resp.status_code in (403, 404):
            if not model_in_path:
                raise TranscriptionError("network", f"interactions_unavailable_{resp.status_code}")
            raise TranscriptionError("model_unavailable", _error_message(resp.text) or "")
        if resp.status_code == 429:
            if not retry_429:
                delay = _retry_delay(resp)
                if delay and delay <= 8:
                    await asyncio.sleep(delay)
                    return await self._post(url, body, deadline, model_in_path=model_in_path, retry_429=True)
            if "PerDay" in resp.text:
                raise TranscriptionError("rate_limited_daily")
            raise TranscriptionError("rate_limited_transient")
        if resp.status_code == 400:
            raise TranscriptionError("bad_request", _error_message(resp.text) or f"http_{resp.status_code}")
        if 500 <= resp.status_code <= 599:
            raise TranscriptionError("network", f"http_{resp.status_code}")
        raise TranscriptionError("network", _error_message(resp.text) or f"http_{resp.status_code}")


def _transcription_config(mode: TranscriptionMode, vocabulary: list[str]) -> dict[str, Any] | None:
    if mode == "verbatim":
        return {"custom_vocabulary": vocabulary} if vocabulary else None
    config: dict[str, Any] = {"mode": "smart"}
    if vocabulary:
        config["custom_vocabulary"] = vocabulary
    return config


def _extract_text(data: dict) -> str:
    feedback = data.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        raise TranscriptionError("safety_blocked")
    candidates = data.get("candidates") or []
    if not candidates:
        raise TranscriptionError("network", "no_candidates")
    first = candidates[0]
    if first.get("finishReason") == "SAFETY":
        raise TranscriptionError("safety_blocked")
    parts = (first.get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if "text" in p)


def _extract_interaction_text(data: dict) -> str:
    status = data.get("status", "missing")
    if status != "completed":
        detail = (data.get("error") or {}).get("message", "")
        if status in ("failed", "error"):
            if "safety" in detail.lower() or "blocked" in detail.lower():
                raise TranscriptionError("safety_blocked")
            raise TranscriptionError("network", "interaction_failed")
        raise TranscriptionError("network", f"interaction_status_{status}")
    steps = data.get("steps") or []
    texts = []
    for step in steps:
        if step.get("type") != "model_output":
            continue
        for part in step.get("content") or []:
            if part.get("type") == "text":
                texts.append(part.get("text", ""))
    return "".join(texts)


def _error_message(text: str) -> str | None:
    try:
        root = json.loads(text)
    except json.JSONDecodeError:
        return None
    obj = root[0] if isinstance(root, list) and root else root
    if isinstance(obj, dict):
        err = obj.get("error")
        if isinstance(err, dict):
            return err.get("message")
    return None


def _retry_delay(resp: httpx.Response) -> float | None:
    header = resp.headers.get("Retry-After")
    if header:
        try:
            return float(header)
        except ValueError:
            pass
    match = re.search(r'"retryDelay"\s*:\s*"([0-9.]+)s"', resp.text)
    if match:
        return float(match.group(1))
    return None


def overall_deadline(audio_duration: float) -> float:
    return 30 + audio_duration / 4
