"""Animated futuristic assistant orb widget reacting to AI & voice state."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from core.models import AssistantState


class AssistantOrbWidget(QWidget):
    """Smooth 30 FPS animated orb with state-based neon blue/purple/cyan aesthetics."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(170, 170)
        self.setMaximumHeight(200)
        self._state = AssistantState.IDLE
        self._audio_level = 0.0
        self._smoothed_level = 0.0
        self._phase = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 FPS, gentle on i7-4770TE
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: AssistantState) -> None:
        self._state = state
        if state in (AssistantState.IDLE, AssistantState.STOPPED):
            self._audio_level = 0.0
        self.update()

    def set_audio_level(self, level: float) -> None:
        self._audio_level = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        speed = {
            AssistantState.IDLE: 0.035,
            AssistantState.LISTENING: 0.085,
            AssistantState.THINKING: 0.14,
            AssistantState.SPEAKING: 0.11,
            AssistantState.STOPPED: 0.01,
            AssistantState.ERROR: 0.05,
        }.get(self._state, 0.04)
        self._phase = (self._phase + speed) % (math.pi * 200)
        self._smoothed_level = self._smoothed_level * 0.72 + self._audio_level * 0.28
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        base_r = min(w, h) * 0.27

        if self._state == AssistantState.STOPPED:
            c1, c2 = QColor("#EF4444"), QColor("#991B1B")
        elif self._state == AssistantState.LISTENING:
            c1, c2 = QColor("#22D3EE"), QColor("#0284C7")
        elif self._state == AssistantState.THINKING:
            c1, c2 = QColor("#A855F7"), QColor("#38BDF8")
        elif self._state == AssistantState.SPEAKING:
            c1, c2 = QColor("#38BDF8"), QColor("#C084FC")
        elif self._state == AssistantState.ERROR:
            c1, c2 = QColor("#F97316"), QColor("#DC2626")
        else:
            c1, c2 = QColor("#0EA5E9"), QColor("#8B5CF6")

        pulse = math.sin(self._phase * 1.4) * 3.0 + self._smoothed_level * 18.0
        core_r = base_r + pulse

        # Outer ambient aura
        aura = QRadialGradient(QPointF(cx, cy), core_r * 2.1)
        c_aura = QColor(c1)
        c_aura.setAlpha(65 if self._state != AssistantState.IDLE else 42)
        aura.setColorAt(0.0, c_aura)
        aura.setColorAt(0.65, QColor(c2.red(), c2.green(), c2.blue(), 18))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(aura)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), core_r * 2.1, core_r * 2.1)

        # Rotating energy rings
        for ring_idx, scale in enumerate((1.35, 1.58)):
            rr = base_r * scale + self._smoothed_level * (10.0 + ring_idx * 4.0)
            grad = QConicalGradient(QPointF(cx, cy), (self._phase * (35 if ring_idx == 0 else -25)) % 360)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(0.5, c2)
            grad.setColorAt(1.0, c1)
            pen = QPen(grad, 2.2 - ring_idx * 0.6)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            start_ang = int(((self._phase * (55 if ring_idx == 0 else -40)) % 360) * 16)
            painter.drawArc(
                int(cx - rr),
                int(cy - rr),
                int(rr * 2),
                int(rr * 2),
                start_ang,
                250 * 16,
            )

        # Inner glowing plasma sphere
        sphere = QRadialGradient(QPointF(cx - core_r * 0.25, cy - core_r * 0.25), core_r * 1.15)
        sphere.setColorAt(0.0, QColor("#E0F2FE"))
        sphere.setColorAt(0.35, c1)
        sphere.setColorAt(0.85, c2)
        sphere.setColorAt(1.0, QColor("#090F1D"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sphere)
        painter.drawEllipse(QPointF(cx, cy), core_r, core_r)

        # State label below orb
        painter.setPen(QColor("#94A3B8"))
        font = painter.font()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        label = f"MEERANVI • {self._state.value.upper()}"
        painter.drawText(0, int(h - 20), w, 18, Qt.AlignmentFlag.AlignCenter, label)
