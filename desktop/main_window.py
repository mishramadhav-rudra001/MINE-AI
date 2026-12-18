"""Main futuristic desktop window for MEERANVI AI."""

from __future__ import annotations

import html
import logging
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from config.settings import MeeranviSettings, save_settings
from core.api_server import LocalAPIServer
from core.async_runner import AsyncBridge
from core.brain import BrainTurnResult, MeeranviBrain
from core.logging_config import ui_log_handler
from core.models import AssistantState, HardwareSnapshot, VisionAnalysis
from desktop.theme import DARK_FUTURISTIC_QSS
from desktop.widgets.assistant_orb import AssistantOrbWidget
from desktop.widgets.hardware_panel import HardwarePanel
from desktop.widgets.logs_panel import LogsPanel
from desktop.widgets.memory_panel import MemoryPanel
from desktop.widgets.settings_panel import SettingsPanel
from desktop.widgets.vision_panel import VisionPanel
from desktop.widgets.waveform import VoiceWaveformWidget
from services.automation.executor import ConfirmationRequiredError
from services.stt.service import STTService
from services.tts.service import TTSService
from services.voice.audio_engine import VoiceEngine

logger = logging.getLogger("meeranvi.ui")


class UISignals(QObject):
    """Thread-safe Qt signal bridge from AsyncBridge callbacks to GUI widgets."""

    state_changed = Signal(str)
    audio_level = Signal(float)
    turn_completed = Signal(object)
    turn_error = Signal(str)
    transcript_ready = Signal(str)
    hardware_updated = Signal(object)
    vision_completed = Signal(object)
    vision_confirmation = Signal(object)
    vision_error = Signal(str)
    log_line = Signal(str, str)


class MeeranviMainWindow(QMainWindow):
    """Primary desktop interface for MEERANVI AI."""

    def __init__(
        self,
        settings: MeeranviSettings,
        bridge: AsyncBridge,
        brain: MeeranviBrain,
        stt: STTService,
        tts: TTSService,
        voice: VoiceEngine,
        api_server: LocalAPIServer,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.bridge = bridge
        self.brain = brain
        self.stt = stt
        self.tts = tts
        self.voice = voice
        self.api_server = api_server
        self.signals = UISignals()
        self._ptt_recording = False
        self._pending_hardware_poll = False

        self.setWindowTitle("MEERANVI AI — Personal Desktop Assistant")
        self.resize(1220, 790)
        self.setMinimumSize(980, 660)
        self.setStyleSheet(DARK_FUTURISTIC_QSS)

        self._build_ui()
        self._connect_signals()
        self._load_initial_history()
        self._start_background_services()

    def _build_ui(self) -> None:
        root_widget = QWidget()
        root_widget.setObjectName("RootWindow")
        self.setCentralWidget(root_widget)
        outer = QVBoxLayout(root_widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Top Status Bar ────────────────────────────────────────────────
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(54)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(16, 8, 16, 8)

        brand = QLabel("MEERANVI AI")
        brand.setStyleSheet("font-size: 16px; font-weight: 800; color: #38BDF8; letter-spacing: 1px;")
        self.lbl_status_pill = QLabel("ONLINE • Ready for Madhav")
        self.lbl_status_pill.setStyleSheet(
            "background-color: #0F172A; border: 1px solid #1E293B; border-radius: 12px; padding: 4px 12px; color: #A5F3FC;"
        )

        self.progress_ai = QProgressBar()
        self.progress_ai.setRange(0, 0)
        self.progress_ai.setFixedWidth(130)
        self.progress_ai.setVisible(False)

        self.lbl_quick_hw = QLabel("CPU: --% | RAM: --%")
        self.lbl_quick_hw.setStyleSheet("color: #94A3B8; font-size: 12px;")

        self.cmb_quick_mode = QComboBox()
        self.cmb_quick_mode.addItems(["push_to_talk", "wake_word", "continuous"])
        self.cmb_quick_mode.setCurrentText(self.settings.voice.listen_mode)
        self.cmb_quick_mode.setToolTip("Voice listening mode")

        self.btn_emergency = QPushButton("EMERGENCY STOP")
        self.btn_emergency.setObjectName("EmergencyStop")
        self.btn_emergency.setCheckable(True)

        tb.addWidget(brand)
        tb.addSpacing(12)
        tb.addWidget(self.lbl_status_pill)
        tb.addSpacing(10)
        tb.addWidget(self.progress_ai)
        tb.addStretch()
        tb.addWidget(self.lbl_quick_hw)
        tb.addSpacing(12)
        tb.addWidget(QLabel("Mic Mode:"))
        tb.addWidget(self.cmb_quick_mode)
        tb.addSpacing(10)
        tb.addWidget(self.btn_emergency)
        outer.addWidget(top_bar)

        # ── Main Body: Left Sidebar + Stacked Content ─────────────────────
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(210)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(10, 14, 10, 14)
        sb.setSpacing(6)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        nav_items = [
            ("Chat & Voice", 0),
            ("Hardware Monitor", 1),
            ("Screen Vision", 2),
            ("Memory & Commands", 3),
            ("Activity & Audit Logs", 4),
            ("Providers & Settings", 5),
        ]
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            if idx == 0:
                btn.setChecked(True)
            self.nav_group.addButton(btn, idx)
            sb.addWidget(btn)

        sb.addStretch()
        self.lbl_provider_badge = QLabel("")
        self.lbl_provider_badge.setWordWrap(True)
        self.lbl_provider_badge.setStyleSheet(
            "background-color: #0F172A; border: 1px solid #1E293B; border-radius: 10px; padding: 8px; color: #94A3B8; font-size: 11px;"
        )
        sb.addWidget(self.lbl_provider_badge)
        body.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.chat_page = self._build_chat_page()
        self.hw_panel = HardwarePanel()
        self.vision_panel = VisionPanel(self.settings.security.allow_screen_cloud_upload)
        self.memory_panel = MemoryPanel(self.brain.memory)
        self.logs_panel = LogsPanel(self.brain.store)
        self.settings_panel = SettingsPanel(self.settings, self.brain.store)

        self.stack.addWidget(self.chat_page)
        self.stack.addWidget(self.hw_panel)
        self.stack.addWidget(self.vision_panel)
        self.stack.addWidget(self.memory_panel)
        self.stack.addWidget(self.logs_panel)
        self.stack.addWidget(self.settings_panel)
        body.addWidget(self.stack, 1)

        outer.addLayout(body, 1)
        self._refresh_provider_badge()

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(16)

        # Left column: Orb + Waveform + Quick Actions
        left_card = QFrame()
        left_card.setObjectName("Card")
        left_card.setFixedWidth(275)
        lc = QVBoxLayout(left_card)
        lc.setContentsMargins(12, 12, 12, 12)
        lc.setSpacing(10)

        self.orb = AssistantOrbWidget()
        self.waveform = VoiceWaveformWidget()
        lc.addWidget(self.orb)
        lc.addWidget(self.waveform)

        self.chk_voice_reply = QCheckBox("Speak Replies Aloud")
        self.chk_voice_reply.setChecked(True)
        lc.addWidget(self.chk_voice_reply)

        self.btn_interrupt = QPushButton("Stop Speaking")
        self.btn_interrupt.clicked.connect(self._interrupt_speech)
        lc.addWidget(self.btn_interrupt)

        quick_lbl = QLabel("Quick Commands")
        quick_lbl.setStyleSheet("color: #38BDF8; font-weight: 600; margin-top: 6px;")
        lc.addWidget(quick_lbl)

        for label, cmd in [
            ("Hardware Status", "hardware status"),
            ("List Open Windows", "list windows"),
            ("Analyze Screen", "what is on my screen"),
            ("Open Notepad", "open notepad"),
        ]:
            qb = QPushButton(label)
            qb.clicked.connect(lambda _=False, c=cmd: self._submit_text(c))
            lc.addWidget(qb)

        lc.addStretch()
        lay.addWidget(left_card)

        # Right column: Chat History + Input Bar
        right = QVBoxLayout()
        right.setSpacing(10)

        self.chat_view = QTextBrowser()
        self.chat_view.setOpenExternalLinks(True)
        self.chat_view.setStyleSheet(
            "background-color: #0B1120; border: 1px solid #1E293B; border-radius: 12px; padding: 12px;"
        )
        right.addWidget(self.chat_view, 1)

        input_row = QHBoxLayout()
        self.txt_input = QLineEdit()
        self.txt_input.setPlaceholderText(
            f"Ask Meeranvi anything in English, Hindi, or Hinglish, {self.settings.user_name}..."
        )
        self.txt_input.returnPressed.connect(self._on_send_clicked)

        self.btn_mic = QPushButton("Start Mic (PTT)")
        self.btn_mic.setObjectName("MicButton")
        self.btn_mic.setCheckable(True)
        self.btn_mic.clicked.connect(self._on_mic_toggled)

        self.btn_send = QPushButton("Send")
        self.btn_send.setObjectName("PrimaryButton")
        self.btn_send.clicked.connect(self._on_send_clicked)

        input_row.addWidget(self.txt_input, 1)
        input_row.addWidget(self.btn_mic)
        input_row.addWidget(self.btn_send)
        right.addLayout(input_row)

        lay.addLayout(right, 1)
        return page

    def _connect_signals(self) -> None:
        self.nav_group.idClicked.connect(self._on_nav_changed)
        self.btn_emergency.toggled.connect(self._on_emergency_toggled)
        self.cmb_quick_mode.currentTextChanged.connect(self._on_quick_mode_changed)

        self.signals.state_changed.connect(self._apply_state)
        self.signals.audio_level.connect(self._on_audio_level)
        self.signals.turn_completed.connect(self._on_turn_completed)
        self.signals.turn_error.connect(self._on_turn_error)
        self.signals.transcript_ready.connect(self._submit_text)
        self.signals.hardware_updated.connect(self._on_hardware_updated)
        self.signals.vision_completed.connect(self.vision_panel.show_analysis)
        self.signals.vision_confirmation.connect(self._handle_confirmation)
        self.signals.vision_error.connect(
            lambda msg: QMessageBox.warning(self, "Screen Vision", msg)
        )
        self.signals.log_line.connect(self.logs_panel.append_log_line)

        ui_log_handler.add_callback(
            lambda lvl, msg: self.signals.log_line.emit(lvl, msg)
        )

        self.brain.security.register_abort_callback(self._on_emergency_abort_callback)

        self.vision_panel.capture_requested.connect(self._on_vision_capture)
        self.vision_panel.refresh_windows_requested.connect(self._refresh_vision_windows)
        self.settings_panel.settings_saved.connect(self._on_settings_saved)
        self.settings_panel.test_voice_requested.connect(self._speak_text)
        self.settings_panel.toggle_api_server_requested.connect(self._on_toggle_api_server)
        self.memory_panel.memory_changed.connect(self._reload_chat_display)

    def _start_background_services(self) -> None:
        # Hardware telemetry timer (every 2 seconds, non-blocking via AsyncBridge)
        self.hw_timer = QTimer(self)
        self.hw_timer.setInterval(2000)
        self.hw_timer.timeout.connect(self._poll_hardware)
        self.hw_timer.start()
        self._poll_hardware()
        self._refresh_vision_windows()

        # Start background wake-word / continuous listener if configured
        if self.settings.voice.listen_mode != "push_to_talk":
            self._restart_voice_listener()

    def _load_initial_history(self) -> None:
        self._reload_chat_display()
        greeting = (
            f"Hello {self.settings.user_name}! Meeranvi is online. How can I help you today?"
        )
        self._append_chat_bubble("assistant", greeting, "system", "greeting")

    def _reload_chat_display(self) -> None:
        self.chat_view.clear()
        msgs = self.brain.memory.get_recent_messages(limit=25)
        for m in msgs:
            self._append_chat_bubble(m.role, m.content, m.provider, m.model)

    def _append_chat_bubble(
        self, role: str, text: str, provider: str = "", model: str = ""
    ) -> None:
        safe = html.escape(text).replace("\n", "<br>")
        is_user = role == "user"
        sender = self.settings.user_name if is_user else "MEERANVI"
        color = "#A855F7" if is_user else "#38BDF8"
        bg = "#161B33" if is_user else "#0E1A2F"
        meta = f" • {html.escape(provider)}/{html.escape(model)}" if provider else ""
        ts = datetime.now().strftime("%H:%M")

        block = f"""
        <div style="background-color:{bg}; border:1px solid #1E293B; border-radius:10px; padding:10px 12px; margin-bottom:8px;">
            <div style="font-size:11px; font-weight:700; color:{color}; margin-bottom:4px;">
                {html.escape(sender)} <span style="color:#64748B; font-weight:400;">({ts}{meta})</span>
            </div>
            <div style="color:#E2E8F0; line-height:1.45;">{safe}</div>
        </div>
        """
        self.chat_view.append(block)

    def _on_nav_changed(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        if idx == 3:
            self.memory_panel.refresh_all()
        elif idx == 4:
            self.logs_panel.refresh_audit()
        elif idx == 5:
            self.settings_panel.refresh_usage_table()

    def _apply_state(self, state_str: str) -> None:
        state = AssistantState(state_str)
        self.orb.set_state(state)
        self.progress_ai.setVisible(state == AssistantState.THINKING)
        status_map = {
            AssistantState.IDLE: f"ONLINE • Ready for {self.settings.user_name}",
            AssistantState.LISTENING: "LISTENING • Speak now...",
            AssistantState.THINKING: "THINKING • Processing request...",
            AssistantState.SPEAKING: "SPEAKING • Voice active",
            AssistantState.STOPPED: "EMERGENCY STOP ACTIVE",
            AssistantState.ERROR: "ERROR • Check logs",
        }
        self.lbl_status_pill.setText(status_map.get(state, "ONLINE"))

    def _on_audio_level(self, level: float) -> None:
        self.orb.set_audio_level(level)
        self.waveform.push_level(level)

    def _on_send_clicked(self) -> None:
        text = self.txt_input.text().strip()
        if not text:
            return
        self.txt_input.clear()
        self._submit_text(text)

    def _submit_text(self, text: str) -> None:
        if self.brain.security.is_emergency_stopped:
            QMessageBox.warning(
                self,
                "Emergency Stop Active",
                "Emergency Stop is currently active. Toggle it off in the top bar to continue.",
            )
            return

        self._append_chat_bubble("user", text)
        self.signals.state_changed.emit(AssistantState.THINKING.value)
        self.bridge.submit(
            self.brain.handle_user_input(text),
            on_success=lambda res: self.signals.turn_completed.emit(res),
            on_error=lambda exc: self.signals.turn_error.emit(str(exc)),
        )

    def _on_turn_completed(self, result: BrainTurnResult) -> None:
        self._append_chat_bubble("assistant", result.reply, result.provider, result.model)
        self.signals.state_changed.emit(AssistantState.IDLE.value)

        if result.pending_confirmation is not None:
            self._handle_confirmation(result.pending_confirmation)
            return

        if self.chk_voice_reply.isChecked() and result.reply:
            self._speak_text(result.reply)

    def _on_turn_error(self, err: str) -> None:
        self._append_chat_bubble("assistant", f"Error: {err}", "error", "error")
        self.signals.state_changed.emit(AssistantState.ERROR.value)

    def _handle_confirmation(self, conf: ConfirmationRequiredError) -> None:
        ans = QMessageBox.question(
            self,
            "Meeranvi Security Confirmation",
            conf.decision.confirmation_prompt or conf.decision.reason,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        approved = ans == QMessageBox.StandardButton.Yes
        if not approved:
            self.brain.security.record_confirmation_outcome(conf.action, str(conf.params), False)
            self._append_chat_bubble("assistant", "Action cancelled by Madhav.", "security", "denied")
            return

        self.signals.state_changed.emit(AssistantState.THINKING.value)
        self.bridge.submit(
            self.brain.execute_confirmed_action(conf),
            on_success=lambda res: self.signals.turn_completed.emit(res),
            on_error=lambda exc: self.signals.turn_error.emit(str(exc)),
        )

    def _speak_text(self, text: str) -> None:
        if self.brain.security.is_emergency_stopped:
            return
        self.bridge.submit(
            self.tts.speak(
                text,
                on_level=lambda lvl: self.signals.audio_level.emit(lvl),
                on_state=lambda speaking: self.signals.state_changed.emit(
                    AssistantState.SPEAKING.value if speaking else AssistantState.IDLE.value
                ),
            )
        )

    def _interrupt_speech(self) -> None:
        self.tts.interrupt()
        self.waveform.clear()
        self.signals.state_changed.emit(AssistantState.IDLE.value)

    def _on_mic_toggled(self, checked: bool) -> None:
        if checked:
            self.tts.interrupt()
            try:
                self.voice.start_push_to_talk(
                    on_level=lambda lvl: self.signals.audio_level.emit(lvl)
                )
                self._ptt_recording = True
                self.btn_mic.setText("Stop & Send")
                self.signals.state_changed.emit(AssistantState.LISTENING.value)
            except Exception as exc:
                self.btn_mic.setChecked(False)
                QMessageBox.warning(self, "Microphone Error", f"Could not open microphone: {exc}")
        else:
            if not self._ptt_recording:
                return
            self._ptt_recording = False
            self.btn_mic.setText("Start Mic (PTT)")
            self.waveform.clear()
            pcm = self.voice.stop_push_to_talk()
            if len(pcm) < 1600:
                self.signals.state_changed.emit(AssistantState.IDLE.value)
                return
            self.signals.state_changed.emit(AssistantState.THINKING.value)
            self.bridge.submit(
                self.stt.transcribe(pcm, self.settings.voice.sample_rate),
                on_success=self._on_ptt_transcribed,
                on_error=lambda exc: self.signals.turn_error.emit(f"STT failed: {exc}"),
            )

    def _on_ptt_transcribed(self, text: str) -> None:
        if text:
            self.signals.transcript_ready.emit(text)
        else:
            self.signals.state_changed.emit(AssistantState.IDLE.value)

    def _poll_hardware(self) -> None:
        if self._pending_hardware_poll:
            return
        self._pending_hardware_poll = True
        self.bridge.submit(
            self.brain.hardware.snapshot(),
            on_success=lambda snap: self.signals.hardware_updated.emit(snap),
            on_error=lambda _: setattr(self, "_pending_hardware_poll", False),
        )

    def _on_hardware_updated(self, snap: HardwareSnapshot) -> None:
        self._pending_hardware_poll = False
        self.lbl_quick_hw.setText(
            f"CPU: {snap.cpu_percent:.0f}% | RAM: {snap.ram_percent:.0f}% ({snap.ram_used_gb:.1f}/{snap.ram_total_gb:.0f}GB)"
        )
        self.hw_panel.update_snapshot(snap)

    def _refresh_vision_windows(self) -> None:
        active, windows = self.brain.vision.get_window_context()
        self.vision_panel.set_windows(active, windows)

    def _on_vision_capture(self, question: str, allow_cloud: bool) -> None:
        def _err(exc: Exception) -> None:
            if isinstance(exc, ConfirmationRequiredError):
                self.signals.vision_confirmation.emit(exc)
            else:
                self.signals.vision_error.emit(str(exc))

        self.bridge.submit(
            self.brain.vision.capture_and_analyze(question=question, allow_cloud=allow_cloud),
            on_success=lambda vis: self.signals.vision_completed.emit(vis),
            on_error=_err,
        )

    def _on_emergency_toggled(self, active: bool) -> None:
        if active:
            self.btn_emergency.setText("RESET STOP")
            self.brain.security.trigger_emergency_stop("ui_button")
        else:
            self.btn_emergency.setText("EMERGENCY STOP")
            self.brain.security.reset_emergency_stop("ui_button")
            self.signals.state_changed.emit(AssistantState.IDLE.value)

    def _on_emergency_abort_callback(self) -> None:
        self.tts.interrupt()
        self.voice.stop_background_listener()
        self.signals.state_changed.emit(AssistantState.STOPPED.value)

    def _on_quick_mode_changed(self, mode: str) -> None:
        self.settings.voice.listen_mode = mode
        save_settings(self.settings)
        self._restart_voice_listener()

    def _restart_voice_listener(self) -> None:
        if self.settings.voice.listen_mode == "push_to_talk":
            self.voice.stop_background_listener()
        else:
            self.voice.start_background_listener(
                loop=self.bridge.loop,
                on_transcript=lambda txt: self.signals.transcript_ready.emit(txt),
                on_level=lambda lvl: self.signals.audio_level.emit(lvl),
                is_tts_speaking=lambda: self.tts.is_speaking,
            )

    def _on_settings_saved(self) -> None:
        self.brain.ai_router.reload_providers()
        self.stt.reload()
        self.cmb_quick_mode.setCurrentText(self.settings.voice.listen_mode)
        self._restart_voice_listener()
        self._refresh_provider_badge()
        QMessageBox.information(self, "Settings Saved", "Meeranvi settings updated successfully.")

    def _refresh_provider_badge(self) -> None:
        configured = self.brain.ai_router.get_configured_providers()
        primary = self.settings.default_ai_provider
        if configured:
            txt = f"Primary AI: {primary.upper()}\nReady: {', '.join(configured)}"
        else:
            txt = "AI Mode: Local Intents\n(Add free Gemini/Groq key in Settings for cloud AI)"
        self.lbl_provider_badge.setText(txt)

    def _on_toggle_api_server(self, enabled: bool) -> None:
        if enabled:
            self.api_server.start()
        else:
            self.api_server.stop()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self.hw_timer.stop()
        self.tts.interrupt()
        self.voice.stop_background_listener()
        self.api_server.stop()
        try:
            self.bridge.submit(self.brain.automation.browser.close_session()).result(timeout=2.0)
        except Exception:
            pass
        self.bridge.stop()
        self.brain.store.close()
        event.accept()
