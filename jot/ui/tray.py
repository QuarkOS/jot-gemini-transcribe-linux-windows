"""System tray icon and menu."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QCursor
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon


def _make_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(66, 133, 244))
    painter.setPen(QColor(66, 133, 244))
    painter.drawEllipse(8, 8, 48, 48)
    painter.setPen(QColor(255, 255, 255))
    font = painter.font()
    font.setPointSize(24)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pix.rect(), 0x84, "J")  # AlignCenter
    painter.end()
    return QIcon(pix)


class TrayController(QSystemTrayIcon):
    def __init__(self, parent=None) -> None:
        super().__init__(_make_icon(), parent)
        self.setToolTip("Jot — Hold Right Ctrl to dictate")
        self._menu = QMenu()
        self.setContextMenu(self._menu)
        # XFCE captures right-click on the panel; left-click opens the menu instead.
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.Context,
        ):
            self._menu.popup(QCursor.pos())

    def build_menu(self, actions: dict[str, Callable[[], None]]) -> None:
        self._menu.clear()
        for label, callback in actions.items():
            if label == "---":
                self._menu.addSeparator()
            else:
                self._menu.addAction(label, callback)
