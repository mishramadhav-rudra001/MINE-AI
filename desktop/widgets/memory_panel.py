"""Persistent Memory management panel (Preferences, Frequent Apps, Custom Commands, History)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QComboBox,
)

from services.memory.memory_service import MemoryService


class MemoryPanel(QWidget):
    """Allows Madhav to inspect, add, and delete persistent SQLite memories."""

    memory_changed = Signal()

    def __init__(self, memory: MemoryService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.memory = memory
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)

        hdr = QHBoxLayout()
        title = QLabel("Personal Memory & Custom Commands")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(self.refresh_all)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(btn_refresh)
        root.addLayout(hdr)

        tabs = QTabWidget()

        # ── Tab 1: Preferences ────────────────────────────────────────────
        pref_tab = QWidget()
        pl = QVBoxLayout(pref_tab)
        add_pref = QHBoxLayout()
        self.in_pref_k = QLineEdit()
        self.in_pref_k.setPlaceholderText("Preference key (e.g., favorite_editor)")
        self.in_pref_v = QLineEdit()
        self.in_pref_v.setPlaceholderText("Value (e.g., VS Code)")
        btn_add_pref = QPushButton("Save Preference")
        btn_add_pref.setObjectName("PrimaryButton")
        btn_del_pref = QPushButton("Delete Selected")
        add_pref.addWidget(self.in_pref_k)
        add_pref.addWidget(self.in_pref_v)
        add_pref.addWidget(btn_add_pref)
        add_pref.addWidget(btn_del_pref)
        pl.addLayout(add_pref)

        self.tbl_prefs = QTableWidget(0, 3)
        self.tbl_prefs.setHorizontalHeaderLabels(["Key", "Value", "Updated"])
        self.tbl_prefs.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        pl.addWidget(self.tbl_prefs)
        tabs.addTab(pref_tab, "Preferences")

        # ── Tab 2: Custom Commands ────────────────────────────────────────
        cmd_tab = QWidget()
        cl = QVBoxLayout(cmd_tab)
        add_cmd = QHBoxLayout()
        self.in_cmd_trigger = QLineEdit()
        self.in_cmd_trigger.setPlaceholderText("Trigger phrase (e.g., 'work mode')")
        self.cmb_cmd_type = QComboBox()
        self.cmb_cmd_type.addItems(["open_app", "open_url", "organize_folder", "hotkey"])
        self.in_cmd_payload = QLineEdit()
        self.in_cmd_payload.setPlaceholderText('JSON payload e.g. {"app": "code"}')
        btn_add_cmd = QPushButton("Save Command")
        btn_add_cmd.setObjectName("PrimaryButton")
        btn_del_cmd = QPushButton("Delete Selected")
        add_cmd.addWidget(self.in_cmd_trigger)
        add_cmd.addWidget(self.cmb_cmd_type)
        add_cmd.addWidget(self.in_cmd_payload)
        add_cmd.addWidget(btn_add_cmd)
        add_cmd.addWidget(btn_del_cmd)
        cl.addLayout(add_cmd)

        self.tbl_cmds = QTableWidget(0, 4)
        self.tbl_cmds.setHorizontalHeaderLabels(["ID", "Trigger Phrase", "Action Type", "Payload"])
        self.tbl_cmds.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self.tbl_cmds)
        tabs.addTab(cmd_tab, "Custom Commands")

        # ── Tab 3: Frequent Apps ──────────────────────────────────────────
        app_tab = QWidget()
        al = QVBoxLayout(app_tab)
        btn_del_app = QPushButton("Remove Selected App Stat")
        al.addWidget(btn_del_app)
        self.tbl_apps = QTableWidget(0, 3)
        self.tbl_apps.setHorizontalHeaderLabels(["Application", "Launch Count", "Last Used"])
        self.tbl_apps.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        al.addWidget(self.tbl_apps)
        tabs.addTab(app_tab, "Frequent Apps")

        # ── Tab 4: Conversation History ───────────────────────────────────
        hist_tab = QWidget()
        hl = QVBoxLayout(hist_tab)
        h_ctrl = QHBoxLayout()
        btn_del_msg = QPushButton("Delete Selected Message")
        btn_clear_hist = QPushButton("Clear All Conversation History")
        h_ctrl.addWidget(btn_del_msg)
        h_ctrl.addStretch()
        h_ctrl.addWidget(btn_clear_hist)
        hl.addLayout(h_ctrl)

        self.tbl_hist = QTableWidget(0, 4)
        self.tbl_hist.setHorizontalHeaderLabels(["ID", "Role", "Content", "Timestamp"])
        self.tbl_hist.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        hl.addWidget(self.tbl_hist)
        tabs.addTab(hist_tab, "Conversation History")

        root.addWidget(tabs)

        btn_add_pref.clicked.connect(self._add_pref)
        btn_del_pref.clicked.connect(self._del_pref)
        btn_add_cmd.clicked.connect(self._add_cmd)
        btn_del_cmd.clicked.connect(self._del_cmd)
        btn_del_app.clicked.connect(self._del_app)
        btn_del_msg.clicked.connect(self._del_msg)
        btn_clear_hist.clicked.connect(self._clear_hist)

        self.refresh_all()

    def refresh_all(self) -> None:
        prefs = self.memory.list_preferences()
        self.tbl_prefs.setRowCount(len(prefs))
        for r, p in enumerate(prefs):
            self.tbl_prefs.setItem(r, 0, QTableWidgetItem(p["key"]))
            self.tbl_prefs.setItem(r, 1, QTableWidgetItem(p["value"]))
            self.tbl_prefs.setItem(r, 2, QTableWidgetItem(p["updated_at"][:19]))

        cmds = self.memory.list_custom_commands()
        self.tbl_cmds.setRowCount(len(cmds))
        for r, c in enumerate(cmds):
            self.tbl_cmds.setItem(r, 0, QTableWidgetItem(str(c["id"])))
            self.tbl_cmds.setItem(r, 1, QTableWidgetItem(c["trigger_phrase"]))
            self.tbl_cmds.setItem(r, 2, QTableWidgetItem(c["action_type"]))
            self.tbl_cmds.setItem(r, 3, QTableWidgetItem(c["action_payload"]))

        apps = self.memory.list_frequent_apps()
        self.tbl_apps.setRowCount(len(apps))
        for r, a in enumerate(apps):
            self.tbl_apps.setItem(r, 0, QTableWidgetItem(a["app_name"]))
            self.tbl_apps.setItem(r, 1, QTableWidgetItem(str(a["launch_count"])))
            self.tbl_apps.setItem(r, 2, QTableWidgetItem(a["last_used"][:19]))

        hist = self.memory.get_history_rows(limit=80)
        self.tbl_hist.setRowCount(len(hist))
        for r, m in enumerate(hist):
            self.tbl_hist.setItem(r, 0, QTableWidgetItem(str(m["id"])))
            self.tbl_hist.setItem(r, 1, QTableWidgetItem(m["role"]))
            self.tbl_hist.setItem(r, 2, QTableWidgetItem(m["content"][:180]))
            self.tbl_hist.setItem(r, 3, QTableWidgetItem(m["timestamp"][:19]))

    def _add_pref(self) -> None:
        k, v = self.in_pref_k.text().strip(), self.in_pref_v.text().strip()
        if k and v:
            self.memory.set_preference(k, v)
            self.in_pref_k.clear()
            self.in_pref_v.clear()
            self.refresh_all()

    def _del_pref(self) -> None:
        row = self.tbl_prefs.currentRow()
        if row >= 0:
            key = self.tbl_prefs.item(row, 0).text()
            self.memory.delete_preference(key)
            self.refresh_all()

    def _add_cmd(self) -> None:
        trig = self.in_cmd_trigger.text().strip()
        atype = self.cmb_cmd_type.currentText()
        payload = self.in_cmd_payload.text().strip() or "{}"
        if trig:
            self.memory.upsert_custom_command(trig, atype, payload)
            self.in_cmd_trigger.clear()
            self.in_cmd_payload.clear()
            self.refresh_all()

    def _del_cmd(self) -> None:
        row = self.tbl_cmds.currentRow()
        if row >= 0:
            cid = int(self.tbl_cmds.item(row, 0).text())
            self.memory.delete_custom_command(cid)
            self.refresh_all()

    def _del_app(self) -> None:
        row = self.tbl_apps.currentRow()
        if row >= 0:
            app = self.tbl_apps.item(row, 0).text()
            self.memory.delete_frequent_app(app)
            self.refresh_all()

    def _del_msg(self) -> None:
        row = self.tbl_hist.currentRow()
        if row >= 0:
            mid = int(self.tbl_hist.item(row, 0).text())
            self.memory.delete_message(mid)
            self.refresh_all()

    def _clear_hist(self) -> None:
        self.memory.clear_history()
        self.refresh_all()
        self.memory_changed.emit()
