"""Bottom-center HUD pill overlay."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from jot.core.coordinator import HUDState, HUDUpdate


class PillHUD(QWidget):
    """Frameless always-on-top pill at the bottom of the screen."""

    stop_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._state = HUDState.HIDDEN
        self._message = ""
        self._level = 0.0
        self._locked = False
        self._slow = False
        self._wave_phase = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(33)
        self.hide()

    def update_hud(self, update: HUDUpdate) -> None:
        self._state = update.state
        self._message = update.message
        self._level = update.level
        self._locked = update.locked
        self._slow = update.slow
        if update.state == HUDState.HIDDEN:
            self.hide()
        else:
            self._reposition()
            self.show()
        self.update()

    def _reposition(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        width = self._pill_width()
        height = 48 if self._state != HUDState.IDLE_DOT else 12
        x = geo.x() + (geo.width() - width) // 2
        y = geo.y() + geo.height() - height - 24
        self.setGeometry(x, y, width, height)

    def _pill_width(self) -> int:
        if self._state == HUDState.IDLE_DOT:
            return 12
        if self._state == HUDState.LISTENING:
            return 268 if self._locked else 200
        if self._state == HUDState.PROCESSING:
            return 220 if self._slow else 132
        if self._state in (HUDState.NOTICE, HUDState.ERROR):
            return max(180, len(self._message) * 8 + 40)
        return 132

    def _animate(self) -> None:
        self._wave_phase = (self._wave_phase + 1) % 60
        if self._state in (HUDState.LISTENING, HUDState.PROCESSING):
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        if self._state == HUDState.IDLE_DOT:
            painter.setBrush(QColor(66, 133, 244, 180))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse((w - 12) // 2, (h - 12) // 2, 12, 12)
            return

        # Pill background
        painter.setBrush(QColor(30, 30, 30, 230))
        painter.setPen(QPen(QColor(60, 60, 60), 1))
        painter.drawRoundedRect(0, 0, w, h, h // 2, h // 2)

        if self._state == HUDState.LISTENING:
            self._draw_waveform(painter, w, h)
            if self._locked:
                painter.setPen(QColor(180, 180, 180))
                painter.setFont(QFont("Sans", 10))
                painter.drawText(12, h // 2 + 4, "🔒")
        elif self._state == HUDState.PROCESSING:
            self._draw_processing(painter, w, h)
        elif self._state == HUDState.SUCCESS:
            painter.setPen(QColor(52, 168, 83))
            painter.setFont(QFont("Sans", 11, QFont.Weight.Medium))
            painter.drawText(16, h // 2 + 4, "✓ " + (self._message or "Done"))
        elif self._state == HUDState.ERROR:
            painter.setPen(QColor(234, 67, 53))
            painter.setFont(QFont("Sans", 10))
            painter.drawText(16, h // 2 + 4, self._message or "Error")
        elif self._state == HUDState.NOTICE:
            painter.setPen(QColor(220, 220, 220))
            painter.setFont(QFont("Sans", 10))
            painter.drawText(16, h // 2 + 4, self._message)

    def _draw_waveform(self, painter: QPainter, w: int, h: int) -> None:
        cx = w // 2
        bars = 5
        for i in range(bars):
            offset = (self._wave_phase + i * 8) % 30
            amp = max(4, int((self._level + 0.3) * 20 * (1 + 0.5 * abs(15 - offset) / 15)))
            x = cx - (bars // 2) * 10 + i * 10
            painter.setBrush(QColor(66, 133, 244))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(x, (h - amp) // 2, 6, amp, 3, 3)

    def _draw_processing(self, painter: QPainter, w: int, h: int) -> None:
        cx = w // 2 - 20
        for i in range(3):
            offset = (self._wave_phase + i * 10) % 30
            alpha = 100 + int(155 * abs(15 - offset) / 15)
            painter.setBrush(QColor(66, 133, 244, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(cx + i * 14, h // 2 - 4, 8, 8)
        if self._slow:
            painter.setPen(QColor(180, 180, 180))
            painter.setFont(QFont("Sans", 10))
            painter.drawText(cx + 50, h // 2 + 4, "Still working…")
