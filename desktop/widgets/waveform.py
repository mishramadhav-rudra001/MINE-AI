"""Real-time audio waveform visualizer widget."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget


class VoiceWaveformWidget(QWidget):
    """Displays live microphone/TTS amplitude bars with futuristic blue-purple gradient."""

    def __init__(self, bar_count: int = 32, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(44)
        self._bars = deque([0.04] * bar_count, maxlen=bar_count)

    def push_level(self, level: float) -> None:
        clamped = max(0.04, min(1.0, float(level)))
        self._bars.append(clamped)
        self.update()

    def clear(self) -> None:
        for _ in range(len(self._bars)):
            self._bars.append(0.04)
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()
        n = len(self._bars)
        if n == 0 or w <= 0:
            return

        slot_w = w / float(n)
        bar_w = max(3.0, slot_w * 0.58)
        mid_y = h / 2.0

        grad = QLinearGradient(0, 0, w, 0)
        grad.setColorAt(0.0, QColor("#0EA5E9"))
        grad.setColorAt(0.5, QColor("#38BDF8"))
        grad.setColorAt(1.0, QColor("#8B5CF6"))
        painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)

        for idx, amp in enumerate(self._bars):
            bh = max(4.0, amp * (h - 8))
            x = idx * slot_w + (slot_w - bar_w) / 2.0
            y = mid_y - bh / 2.0
            painter.drawRoundedRect(x, y, bar_w, bh, 2.0, 2.0)
