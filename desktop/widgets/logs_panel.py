"""Automation Activity & Security Audit Logs panel."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from database.sqlite_store import SQLiteStore


class LogsPanel(QWidget):
    """Displays real-time application logs and persistent security audit trail."""

    def __init__(self, store: SQLiteStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)

        hdr = QHBoxLayout()
        title = QLabel("Activity & Security Audit Logs")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        btn_refresh = QPushButton("Refresh Audit Table")
        btn_refresh.clicked.connect(self.refresh_audit)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(btn_refresh)
        root.addLayout(hdr)

        tabs = QTabWidget()

        self.txt_live = QPlainTextEdit()
        self.txt_live.setReadOnly(True)
        self.txt_live.setMaximumBlockCount(600)
        tabs.addTab(self.txt_live, "Live Runtime Log")

        self.tbl_audit = QTableWidget(0, 6)
        self.tbl_audit.setHorizontalHeaderLabels(
            ["Timestamp", "Action", "Target", "Decision", "Risk", "Reason"]
        )
        self.tbl_audit.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabs.addTab(self.tbl_audit, "Security Audit Trail")

        root.addWidget(tabs)
        self.refresh_audit()

    def append_log_line(self, level: str, message: str) -> None:
        self.txt_live.appendPlainText(message)

    def refresh_audit(self) -> None:
        rows = self.store.list_audit_logs(limit=120)
        self.tbl_audit.setRowCount(len(rows))
        for r, item in enumerate(rows):
            self.tbl_audit.setItem(r, 0, QTableWidgetItem(item["timestamp"][:19]))
            self.tbl_audit.setItem(r, 1, QTableWidgetItem(item["action"]))
            self.tbl_audit.setItem(r, 2, QTableWidgetItem(item["target"]))
            self.tbl_audit.setItem(r, 3, QTableWidgetItem(item["decision"]))
            self.tbl_audit.setItem(r, 4, QTableWidgetItem(item["risk_level"]))
            self.tbl_audit.setItem(r, 5, QTableWidgetItem(item["reason"]))
