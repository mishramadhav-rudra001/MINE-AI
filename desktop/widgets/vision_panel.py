"""Screen Vision panel for permission-gated screenshot capture and AI GUI analysis."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.models import VisionAnalysis


class VisionPanel(QWidget):
    """Lets Madhav inspect visible windows, capture screenshots with permission, and analyze UI."""

    capture_requested = Signal(str, bool)  # question, allow_cloud
    refresh_windows_requested = Signal()

    def __init__(self, allow_cloud_default: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        title = QLabel("Screen Vision & Window Awareness")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        root.addWidget(title)

        controls = QHBoxLayout()
        self.txt_question = QLineEdit()
        self.txt_question.setPlaceholderText(
            "What should Meeranvi analyze on your screen? (e.g., 'Explain this error' or 'What buttons are visible?')"
        )
        self.chk_cloud = QCheckBox("Allow Cloud Vision AI Upload")
        self.chk_cloud.setChecked(allow_cloud_default)
        self.btn_capture = QPushButton("Capture & Analyze Screen")
        self.btn_capture.setObjectName("PrimaryButton")
        self.btn_refresh = QPushButton("Refresh Windows")

        controls.addWidget(self.txt_question, 1)
        controls.addWidget(self.chk_cloud)
        controls.addWidget(self.btn_capture)
        controls.addWidget(self.btn_refresh)
        root.addLayout(controls)

        body = QHBoxLayout()

        left = QVBoxLayout()
        left.addWidget(QLabel("Visible Application Windows:"))
        self.list_windows = QListWidget()
        left.addWidget(self.list_windows, 1)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        self.lbl_preview = QLabel("No screenshot captured yet.")
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setMinimumHeight(240)
        self.lbl_preview.setStyleSheet(
            "background-color: #090F1D; border: 1px solid #1E293B; border-radius: 10px; color: #64748B;"
        )
        right.addWidget(self.lbl_preview, 1)

        right.addWidget(QLabel("Vision Analysis:"))
        self.txt_analysis = QTextEdit()
        self.txt_analysis.setReadOnly(True)
        self.txt_analysis.setMinimumHeight(150)
        right.addWidget(self.txt_analysis, 1)
        body.addLayout(right, 2)

        root.addLayout(body, 1)

        self.btn_capture.clicked.connect(self._on_capture)
        self.btn_refresh.clicked.connect(self.refresh_windows_requested.emit)

    def _on_capture(self) -> None:
        q = self.txt_question.text().strip() or (
            "Describe what is visible on screen, identify the active application and key interface elements."
        )
        self.capture_requested.emit(q, self.chk_cloud.isChecked())

    def set_windows(self, active: str, windows: list[str]) -> None:
        self.list_windows.clear()
        if active:
            self.list_windows.addItem(f"[ACTIVE] {active}")
        for w in windows:
            if w != active:
                self.list_windows.addItem(w)

    def show_analysis(self, result: VisionAnalysis) -> None:
        self.set_windows(result.active_window, result.visible_windows)
        if result.screenshot_path and Path(result.screenshot_path).exists():
            pix = QPixmap(result.screenshot_path)
            if not pix.isNull():
                scaled = pix.scaled(
                    self.lbl_preview.width() - 12,
                    self.lbl_preview.height() - 12,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.lbl_preview.setPixmap(scaled)
        self.txt_analysis.setPlainText(
            f"[Provider: {result.provider} | Cloud Upload: {result.sent_to_cloud}]\n\n{result.analysis_text}"
        )
