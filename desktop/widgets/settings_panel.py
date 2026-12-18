"""Settings, Voice Configuration, Security Policy, and Independent API Provider Management panel."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config.settings import CredentialStore, MeeranviSettings, save_settings
from database.sqlite_store import SQLiteStore
from providers.edge_tts.adapter import DEFAULT_EDGE_VOICES
from services.voice.audio_engine import list_input_devices


class SettingsPanel(QWidget):
    """Manages Voice, Independent API Providers & Keys, Security Policies, and Local API."""

    settings_saved = Signal()
    test_voice_requested = Signal(str)
    toggle_api_server_requested = Signal(bool)

    def __init__(
        self,
        settings: MeeranviSettings,
        store: SQLiteStore,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.store = store
        self._provider_inputs: dict[str, dict[str, QWidget]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)

        hdr = QHBoxLayout()
        title = QLabel("Settings & Independent API Providers")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        btn_save = QPushButton("Save Settings")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._save_all)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(btn_save)
        root.addLayout(hdr)

        tabs = QTabWidget()
        tabs.addTab(self._build_voice_tab(), "Assistant & Voice")
        tabs.addTab(self._build_providers_tab(), "API Providers & Usage")
        tabs.addTab(self._build_security_tab(), "Security & Backend")
        root.addWidget(tabs)

        self.refresh_usage_table()

    def _build_voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(12)

        self.in_user_name = QLineEdit(self.settings.user_name)
        self.in_wake = QLineEdit(self.settings.voice.wake_phrase)

        self.cmb_listen_mode = QComboBox()
        self.cmb_listen_mode.addItems(["push_to_talk", "wake_word", "continuous"])
        self.cmb_listen_mode.setCurrentText(self.settings.voice.listen_mode)

        self.cmb_mic = QComboBox()
        self.cmb_mic.addItem("System Default Microphone", None)
        for dev in list_input_devices():
            self.cmb_mic.addItem(f"[{dev['index']}] {dev['name']}", dev["index"])
        if self.settings.voice.mic_device_index is not None:
            idx = self.cmb_mic.findData(self.settings.voice.mic_device_index)
            if idx >= 0:
                self.cmb_mic.setCurrentIndex(idx)

        self.cmb_stt = QComboBox()
        self.cmb_stt.addItems(["google_web", "groq_whisper", "gemini_stt", "openai_whisper"])
        self.cmb_stt.setCurrentText(self.settings.voice.stt_provider)

        self.cmb_lang = QComboBox()
        self.cmb_lang.addItems(["en-IN", "hi-IN", "en-US", "en-GB"])
        self.cmb_lang.setCurrentText(self.settings.voice.stt_language)

        self.cmb_tts = QComboBox()
        self.cmb_tts.addItems(["edge_tts", "pyttsx3"])
        self.cmb_tts.setCurrentText(self.settings.voice.tts_provider)

        voice_row = QHBoxLayout()
        self.cmb_edge_voice = QComboBox()
        for v in DEFAULT_EDGE_VOICES:
            self.cmb_edge_voice.addItem(v["label"], v["id"])
        v_idx = self.cmb_edge_voice.findData(self.settings.voice.edge_voice)
        if v_idx >= 0:
            self.cmb_edge_voice.setCurrentIndex(v_idx)
        btn_test_voice = QPushButton("Test Voice")
        btn_test_voice.clicked.connect(
            lambda: self.test_voice_requested.emit(
                f"Hello {self.in_user_name.text().strip() or 'Madhav'}! Meeranvi voice check is complete."
            )
        )
        voice_row.addWidget(self.cmb_edge_voice, 1)
        voice_row.addWidget(btn_test_voice)

        form.addRow("Address User As:", self.in_user_name)
        form.addRow("Wake Phrase:", self.in_wake)
        form.addRow("Listening Mode:", self.cmb_listen_mode)
        form.addRow("Microphone Device:", self.cmb_mic)
        form.addRow("Speech-to-Text Provider:", self.cmb_stt)
        form.addRow("Recognition Language:", self.cmb_lang)
        form.addRow("Text-to-Speech Provider:", self.cmb_tts)
        form.addRow("Voice Selection:", voice_row)
        return w

    def _build_providers_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        top = QHBoxLayout()
        top.addWidget(QLabel("Primary AI Provider:"))
        self.cmb_primary_ai = QComboBox()
        self.cmb_primary_ai.addItems(list(self.settings.ai_providers.keys()))
        self.cmb_primary_ai.setCurrentText(self.settings.default_ai_provider)
        top.addWidget(self.cmb_primary_ai)

        top.addWidget(QLabel("Vision AI Provider:"))
        self.cmb_vision_ai = QComboBox()
        self.cmb_vision_ai.addItems(["gemini", "openai", "openrouter", "ollama"])
        self.cmb_vision_ai.setCurrentText(self.settings.default_vision_provider)
        top.addWidget(self.cmb_vision_ai)
        top.addStretch()
        lay.addLayout(top)

        # Per-provider independent settings & credential manager storage
        box = QGroupBox("Independent Provider Configuration (Keys stored in Windows Credential Manager)")
        grid = QVBoxLayout(box)
        for name, cfg in self.settings.ai_providers.items():
            row = QHBoxLayout()
            chk = QCheckBox(name.upper())
            chk.setChecked(cfg.enabled)
            chk.setMinimumWidth(110)

            model_in = QLineEdit(cfg.model)
            model_in.setPlaceholderText("Model ID")
            model_in.setMinimumWidth(210)

            rpm_in = QSpinBox()
            rpm_in.setRange(1, 500)
            rpm_in.setValue(cfg.rate_limit_rpm)
            rpm_in.setSuffix(" RPM")

            key_in = QLineEdit()
            key_in.setEchoMode(QLineEdit.EchoMode.Password)
            if name == "ollama":
                key_in.setPlaceholderText("Local Ollama (No API key required)")
                key_in.setText(cfg.base_url)
                key_in.setEchoMode(QLineEdit.EchoMode.Normal)
            else:
                key_in.setPlaceholderText(f"API Key ({CredentialStore.masked_key(name)})")

            row.addWidget(chk)
            row.addWidget(model_in, 1)
            row.addWidget(rpm_in)
            row.addWidget(key_in, 1)
            grid.addLayout(row)
            self._provider_inputs[name] = {
                "enabled": chk,
                "model": model_in,
                "rpm": rpm_in,
                "key": key_in,
            }

        lay.addWidget(box)

        # Usage & cost tracking table
        usage_hdr = QHBoxLayout()
        usage_hdr.addWidget(QLabel("API Usage & Estimated Cost Tracking:"))
        btn_ref = QPushButton("Refresh Usage")
        btn_ref.clicked.connect(self.refresh_usage_table)
        usage_hdr.addStretch()
        usage_hdr.addWidget(btn_ref)
        lay.addLayout(usage_hdr)

        self.tbl_usage = QTableWidget(0, 6)
        self.tbl_usage.setHorizontalHeaderLabels(
            ["Provider", "Requests", "Failures", "Input Tokens", "Output Tokens", "Est. Cost ($)"]
        )
        self.tbl_usage.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.tbl_usage)
        return w

    def _build_security_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        sec = self.settings.security
        self.chk_conf_del = QCheckBox("Require confirmation before deleting files/folders")
        self.chk_conf_del.setChecked(sec.require_confirm_delete)
        self.chk_conf_power = QCheckBox("Require confirmation before shutdown / restart")
        self.chk_conf_power.setChecked(sec.require_confirm_power)
        self.chk_conf_install = QCheckBox("Require confirmation before installing software")
        self.chk_conf_install.setChecked(sec.require_confirm_install)
        self.chk_conf_admin = QCheckBox("Require confirmation before administrative operations")
        self.chk_conf_admin.setChecked(sec.require_confirm_admin)
        self.chk_conf_screen = QCheckBox("Require permission before taking screenshots")
        self.chk_conf_screen.setChecked(sec.require_screenshot_permission)
        self.chk_screen_cloud = QCheckBox("Allow sending screenshots to Cloud Vision AI")
        self.chk_screen_cloud.setChecked(sec.allow_screen_cloud_upload)
        self.chk_unlisted_apps = QCheckBox("Allow launching unlisted apps (with confirmation)")
        self.chk_unlisted_apps.setChecked(sec.allow_unlisted_apps)

        for cb in (
            self.chk_conf_del,
            self.chk_conf_power,
            self.chk_conf_install,
            self.chk_conf_admin,
            self.chk_conf_screen,
            self.chk_screen_cloud,
            self.chk_unlisted_apps,
        ):
            lay.addWidget(cb)

        lay.addWidget(QLabel("Allowed Applications (comma-separated):"))
        self.in_allowed_apps = QLineEdit(", ".join(sec.allowed_apps))
        lay.addWidget(self.in_allowed_apps)

        lay.addWidget(QLabel("Permitted File Directories (one per line):"))
        self.txt_allowed_dirs = QTextEdit("\n".join(sec.allowed_directories))
        self.txt_allowed_dirs.setMaximumHeight(95)
        lay.addWidget(self.txt_allowed_dirs)

        api_row = QHBoxLayout()
        self.chk_fastapi = QCheckBox(
            f"Enable optional Local FastAPI Backend (http://{self.settings.fastapi_host}:{self.settings.fastapi_port})"
        )
        self.chk_fastapi.toggled.connect(self.toggle_api_server_requested.emit)
        api_row.addWidget(self.chk_fastapi)
        lay.addLayout(api_row)

        lay.addStretch()
        return w

    def refresh_usage_table(self) -> None:
        stats = self.store.get_usage_summary()
        self.tbl_usage.setRowCount(len(stats))
        for r, s in enumerate(stats):
            self.tbl_usage.setItem(r, 0, QTableWidgetItem(s.provider))
            self.tbl_usage.setItem(r, 1, QTableWidgetItem(str(s.requests)))
            self.tbl_usage.setItem(r, 2, QTableWidgetItem(str(s.failures)))
            self.tbl_usage.setItem(r, 3, QTableWidgetItem(str(s.input_tokens)))
            self.tbl_usage.setItem(r, 4, QTableWidgetItem(str(s.output_tokens)))
            self.tbl_usage.setItem(r, 5, QTableWidgetItem(f"${s.estimated_cost_usd:.5f}"))

    def _save_all(self) -> None:
        self.settings.user_name = self.in_user_name.text().strip() or "Madhav"
        self.settings.voice.wake_phrase = self.in_wake.text().strip().lower() or "hey meeranvi"
        self.settings.voice.listen_mode = self.cmb_listen_mode.currentText()
        self.settings.voice.mic_device_index = self.cmb_mic.currentData()
        self.settings.voice.stt_provider = self.cmb_stt.currentText()
        self.settings.voice.stt_language = self.cmb_lang.currentText()
        self.settings.voice.tts_provider = self.cmb_tts.currentText()
        self.settings.voice.edge_voice = self.cmb_edge_voice.currentData()

        self.settings.default_ai_provider = self.cmb_primary_ai.currentText()
        self.settings.default_vision_provider = self.cmb_vision_ai.currentText()

        for name, widgets in self._provider_inputs.items():
            cfg = self.settings.ai_providers[name]
            cfg.enabled = widgets["enabled"].isChecked()  # type: ignore[attr-defined]
            cfg.model = widgets["model"].text().strip()  # type: ignore[attr-defined]
            cfg.rate_limit_rpm = int(widgets["rpm"].value())  # type: ignore[attr-defined]
            key_val = widgets["key"].text().strip()  # type: ignore[attr-defined]
            if name == "ollama":
                if key_val:
                    cfg.base_url = key_val
            elif key_val:
                CredentialStore.set_key(name, key_val)
                widgets["key"].clear()  # type: ignore[attr-defined]
                widgets["key"].setPlaceholderText(  # type: ignore[attr-defined]
                    f"API Key ({CredentialStore.masked_key(name)})"
                )

        sec = self.settings.security
        sec.require_confirm_delete = self.chk_conf_del.isChecked()
        sec.require_confirm_power = self.chk_conf_power.isChecked()
        sec.require_confirm_install = self.chk_conf_install.isChecked()
        sec.require_confirm_admin = self.chk_conf_admin.isChecked()
        sec.require_screenshot_permission = self.chk_conf_screen.isChecked()
        sec.allow_screen_cloud_upload = self.chk_screen_cloud.isChecked()
        sec.allow_unlisted_apps = self.chk_unlisted_apps.isChecked()
        sec.allowed_apps = [
            a.strip() for a in self.in_allowed_apps.text().split(",") if a.strip()
        ]
        sec.allowed_directories = [
            d.strip() for d in self.txt_allowed_dirs.toPlainText().splitlines() if d.strip()
        ]

        save_settings(self.settings)
        self.settings_saved.emit()
