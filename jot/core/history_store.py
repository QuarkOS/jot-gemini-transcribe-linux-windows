"""SQLite history store for dictation sessions."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from jot.core.paths import history_db_path


@dataclass
class DictationRecord:
    id: str
    created_at: str
    status: str
    raw_transcript: str = ""
    final_transcript: str = ""
    duration_seconds: float = 0.0
    audio_path: str = ""
    error: str = ""


class HistoryStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._path = history_db_path()
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self._path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS dictations (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    raw_transcript TEXT DEFAULT '',
                    final_transcript TEXT DEFAULT '',
                    duration_seconds REAL DEFAULT 0,
                    audio_path TEXT DEFAULT '',
                    error TEXT DEFAULT '',
                    meta_json TEXT DEFAULT '{}'
                )
            """)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS dictations_fts USING fts5(
                    id UNINDEXED, final_transcript, content='dictations', content_rowid='rowid'
                )
            """)
            conn.commit()

    def create_session(self, audio_path: Path) -> str:
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, sqlite3.connect(self._path) as conn:
            conn.execute(
                "INSERT INTO dictations (id, created_at, status, audio_path) VALUES (?, ?, ?, ?)",
                (session_id, now, "recording", str(audio_path)),
            )
            conn.commit()
        return session_id

    def update(self, session_id: str, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [session_id]
        with self._lock, sqlite3.connect(self._path) as conn:
            conn.execute(f"UPDATE dictations SET {cols} WHERE id = ?", vals)
            if "final_transcript" in fields:
                conn.execute(
                    "INSERT INTO dictations_fts (id, final_transcript) VALUES (?, ?)",
                    (session_id, fields["final_transcript"]),
                )
            conn.commit()

    def list_recent(self, limit: int = 50) -> list[DictationRecord]:
        with self._lock, sqlite3.connect(self._path) as conn:
            rows = conn.execute(
                "SELECT id, created_at, status, raw_transcript, final_transcript, duration_seconds, audio_path, error "
                "FROM dictations ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [DictationRecord(*r) for r in rows]

    def search(self, query: str, limit: int = 20) -> list[DictationRecord]:
        with self._lock, sqlite3.connect(self._path) as conn:
            rows = conn.execute(
                "SELECT d.id, d.created_at, d.status, d.raw_transcript, d.final_transcript, "
                "d.duration_seconds, d.audio_path, d.error "
                "FROM dictations_fts f JOIN dictations d ON d.id = f.id "
                "WHERE dictations_fts MATCH ? ORDER BY rank LIMIT ?",
                (query, limit),
            ).fetchall()
        return [DictationRecord(*r) for r in rows]

    def get(self, session_id: str) -> Optional[DictationRecord]:
        with self._lock, sqlite3.connect(self._path) as conn:
            row = conn.execute(
                "SELECT id, created_at, status, raw_transcript, final_transcript, duration_seconds, audio_path, error "
                "FROM dictations WHERE id = ?",
                (session_id,),
            ).fetchone()
        return DictationRecord(*row) if row else None

    def recover_orphaned(self, recordings_root: Path) -> list[str]:
        """Find recording folders not marked completed."""
        recovered = []
        with self._lock, sqlite3.connect(self._path) as conn:
            for folder in recordings_root.iterdir():
                if not folder.is_dir():
                    continue
                wav = folder / "audio.wav"
                if not wav.exists():
                    continue
                existing = conn.execute("SELECT status FROM dictations WHERE audio_path LIKE ?", (f"%{folder.name}%",)).fetchone()
                if existing and existing[0] in ("inserted", "completed", "cancelled"):
                    continue
                session_id = str(uuid.uuid4())
                now = datetime.now(timezone.utc).isoformat()
                conn.execute(
                    "INSERT OR IGNORE INTO dictations (id, created_at, status, audio_path) VALUES (?, ?, ?, ?)",
                    (session_id, now, "recovered", str(wav)),
                )
                recovered.append(session_id)
            conn.commit()
        return recovered
