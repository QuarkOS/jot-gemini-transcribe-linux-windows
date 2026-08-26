"""Audio capture with crash-safe WAV recording."""

from __future__ import annotations

import io
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import sounddevice as sd
import soundfile as sf

from jot.core.paths import recordings_dir

SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"
BLOCK_SIZE = 4096


@dataclass
class AudioSession:
    id: str
    folder: Path
    wav_path: Path
    started_at: float = field(default_factory=time.monotonic)
    frames_written: int = 0
    peak_level: float = 0.0


class AudioCaptureEngine:
    """Captures 16 kHz mono PCM to WAV from the first buffer."""

    def __init__(self, on_level: Optional[Callable[[float], None]] = None) -> None:
        self._on_level = on_level
        self._stream: Optional[sd.InputStream] = None
        self._session: Optional[AudioSession] = None
        self._lock = threading.Lock()
        self._buffers: list[np.ndarray] = []
        self._running = False
        self._last_level_time = 0.0

    @property
    def session(self) -> Optional[AudioSession]:
        return self._session

    def start(self) -> AudioSession:
        session_id = str(uuid.uuid4())
        folder = recordings_dir() / session_id
        folder.mkdir(parents=True, exist_ok=True)
        wav_path = folder / "audio.wav"
        self._session = AudioSession(id=session_id, folder=folder, wav_path=wav_path)
        self._buffers = []
        self._running = True

        def callback(indata, _frames, _time_info, status):
            if status:
                pass
            if not self._running:
                return
            chunk = (indata[:, 0] * 32767).astype(np.int16).copy()
            with self._lock:
                self._buffers.append(chunk)
                if self._session:
                    self._session.frames_written += len(chunk)
                    peak = float(np.max(np.abs(indata)))
                    self._session.peak_level = max(self._session.peak_level, peak)
            now = time.monotonic()
            if self._on_level and now - self._last_level_time > 0.033:
                self._last_level_time = now
                self._on_level(min(1.0, peak * 3))

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="float32",
            blocksize=BLOCK_SIZE,
            callback=callback,
        )
        self._stream.start()
        return self._session

    def stop(self) -> tuple[Path, float, float]:
        self._running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        if not self._session:
            raise RuntimeError("No active session")

        with self._lock:
            if self._buffers:
                audio = np.concatenate(self._buffers)
            else:
                audio = np.array([], dtype=np.int16)

        duration = len(audio) / SAMPLE_RATE if len(audio) else 0.0
        peak = self._session.peak_level

        if len(audio) > 0:
            sf.write(str(self._session.wav_path), audio, SAMPLE_RATE, subtype="PCM_16")

        path = self._session.wav_path
        self._session = None
        self._buffers = []
        return path, duration, peak

    def encode_flac(self, wav_path: Path) -> bytes:
        data, sr = sf.read(str(wav_path), dtype="int16")
        buf = io.BytesIO()
        sf.write(buf, data, sr, format="FLAC", subtype="PCM_16")
        return buf.getvalue()

    @staticmethod
    def list_input_devices() -> list[str]:
        try:
            devices = sd.query_devices()
            return [d["name"] for d in devices if d["max_input_channels"] > 0]
        except Exception:
            return []
