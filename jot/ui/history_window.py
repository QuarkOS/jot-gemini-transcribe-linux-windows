"""History window showing past dictations."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jot.core.history_store import DictationRecord, HistoryStore


class HistoryWindow(QWidget):
    def __init__(self, history: HistoryStore, parent=None) -> None:
        super().__init__(parent)
        self._history = history
        self.setWindowTitle("Jot History")
        self.setMinimumSize(520, 400)
        self._build()
        self.refresh()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        search_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search transcripts…")
        self._search.returnPressed.connect(self._do_search)
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self._do_search)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        search_row.addWidget(self._search)
        search_row.addWidget(search_btn)
        search_row.addWidget(refresh_btn)
        layout.addLayout(search_row)

        self._list = QListWidget()
        self._list.itemClicked.connect(self._on_select)
        layout.addWidget(self._list)

        self._detail = QLabel("Select a dictation to view details.")
        self._detail.setWordWrap(True)
        self._detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._detail)

        copy_btn = QPushButton("Copy transcript")
        copy_btn.clicked.connect(self._copy_selected)
        layout.addWidget(copy_btn)

        self._records: list[DictationRecord] = []

    def refresh(self) -> None:
        self._records = self._history.list_recent()
        self._populate(self._records)

    def _do_search(self) -> None:
        query = self._search.text().strip()
        if query:
            self._records = self._history.search(query)
        else:
            self._records = self._history.list_recent()
        self._populate(self._records)

    def _populate(self, records: list[DictationRecord]) -> None:
        self._list.clear()
        for rec in records:
            preview = rec.final_transcript or rec.raw_transcript or f"({rec.status})"
            preview = preview[:80] + "…" if len(preview) > 80 else preview
            item = QListWidgetItem(f"{rec.created_at[:19]} — {preview}")
            item.setData(Qt.ItemDataRole.UserRole, rec.id)
            self._list.addItem(item)

    def _on_select(self, item: QListWidgetItem) -> None:
        rec_id = item.data(Qt.ItemDataRole.UserRole)
        rec = next((r for r in self._records if r.id == rec_id), None)
        if rec:
            text = rec.final_transcript or rec.raw_transcript or "(no transcript)"
            self._detail.setText(
                f"<b>Status:</b> {rec.status}<br>"
                f"<b>Duration:</b> {rec.duration_seconds:.1f}s<br>"
                f"<b>Transcript:</b><br>{text}"
            )

    def _copy_selected(self) -> None:
        item = self._list.currentItem()
        if not item:
            return
        rec_id = item.data(Qt.ItemDataRole.UserRole)
        rec = next((r for r in self._records if r.id == rec_id), None)
        if rec:
            import pyperclip
            pyperclip.copy(rec.final_transcript or rec.raw_transcript)
