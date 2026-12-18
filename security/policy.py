"""Controlled permissions, allowlists, emergency stop, and audit logging."""

from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Callable

from config.settings import MeeranviSettings
from core.models import SecurityDecision
from database.sqlite_store import SQLiteStore

audit_log = logging.getLogger("meeranvi.audit")

# Never allow AI-generated arbitrary shell execution or system-destructive commands
FORBIDDEN_COMMAND_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(format|diskpart|bcdedit|cipher|vssadmin|wbadmin)\b", re.I),
    re.compile(r"\b(reg\s+(delete|add)|regedit)\b", re.I),
    re.compile(r"\b(net\s+user|net\s+localgroup|takeown|icacls)\b", re.I),
    re.compile(r"\b(powershell.*(-enc|-encodedcommand|iex|invoke-expression))\b", re.I),
    re.compile(r"\b(bypass|disable-mppreference|set-executionpolicy\s+bypass)\b", re.I),
    re.compile(r"\b(rm\s+-rf|del\s+/[sqf]|rmdir\s+/s|erase\s+/[sqf])\b", re.I),
    re.compile(r"(\|\s*sh|\|\s*cmd|\|\s*powershell|&&\s*del)", re.I),
]

PROTECTED_SYSTEM_PATHS: tuple[str, ...] = (
    "c:\\windows",
    "c:\\program files",
    "c:\\program files (x86)",
    "c:\\programdata\\microsoft",
    "c:\\recovery",
    "c:\\$recycle.bin",
)

POWER_COMMANDS = {"shutdown", "restart", "reboot", "sleep", "hibernate", "logoff", "lock"}
INSTALL_COMMANDS = {"install_app", "winget_install", "pip_install", "run_installer"}
ADMIN_COMMANDS = {"admin_task", "service_control", "firewall", "task_kill_system"}


class SecurityManager:
    """Enforces allowlists, confirmation gates, emergency stop, and audit trail."""

    def __init__(self, settings: MeeranviSettings, store: SQLiteStore) -> None:
        self.settings = settings
        self.store = store
        self._lock = threading.RLock()
        self._emergency_stopped = False
        self._abort_callbacks: list[Callable[[], None]] = []

    def register_abort_callback(self, cb: Callable[[], None]) -> None:
        with self._lock:
            if cb not in self._abort_callbacks:
                self._abort_callbacks.append(cb)

    @property
    def is_emergency_stopped(self) -> bool:
        with self._lock:
            return self._emergency_stopped

    def trigger_emergency_stop(self, source: str = "user") -> None:
        with self._lock:
            self._emergency_stopped = True
            callbacks = list(self._abort_callbacks)
        self._audit("emergency_stop", source, "triggered", "high", "Emergency stop activated")
        for cb in callbacks:
            try:
                cb()
            except Exception as exc:
                audit_log.error("Abort callback failed: %s", exc)

    def reset_emergency_stop(self, source: str = "user") -> None:
        with self._lock:
            self._emergency_stopped = False
        self._audit("emergency_stop", source, "reset", "medium", "Emergency stop cleared")

    def _audit(
        self,
        action: str,
        target: str,
        decision: str,
        risk_level: str,
        reason: str = "",
    ) -> None:
        audit_log.info(
            "action=%s target=%s decision=%s risk=%s reason=%s",
            action,
            target,
            decision,
            risk_level,
            reason,
        )
        try:
            self.store.record_audit(action, target, decision, risk_level, reason)
        except Exception as exc:
            audit_log.error("Failed recording audit log to DB: %s", exc)

    def validate_shell_command(self, command: str) -> SecurityDecision:
        """Strictly blocks arbitrary AI-generated shell commands."""
        if self.is_emergency_stopped:
            return SecurityDecision(
                allowed=False,
                risk_level="blocked",
                reason="Emergency stop is active.",
            )

        for pat in FORBIDDEN_COMMAND_PATTERNS:
            if pat.search(command):
                self._audit("shell_command", command, "blocked", "blocked", "Matched forbidden pattern")
                return SecurityDecision(
                    allowed=False,
                    risk_level="blocked",
                    reason="Command blocked by security policy (dangerous or forbidden pattern).",
                )

        # Arbitrary shell commands are never executed automatically
        self._audit("shell_command", command, "blocked", "high", "Arbitrary shell execution disabled")
        return SecurityDecision(
            allowed=False,
            risk_level="blocked",
            reason="Arbitrary shell execution is disabled. Use approved Meeranvi automation actions instead.",
        )

    def check_app_launch(self, app_name: str) -> SecurityDecision:
        if self.is_emergency_stopped:
            return SecurityDecision(
                allowed=False, risk_level="blocked", reason="Emergency stop is active."
            )

        clean = app_name.strip().lower().removesuffix(".exe")
        if not clean:
            return SecurityDecision(
                allowed=False, risk_level="blocked", reason="Empty application name."
            )

        for pat in FORBIDDEN_COMMAND_PATTERNS:
            if pat.search(clean):
                self._audit("app_launch", app_name, "blocked", "blocked", "Forbidden app pattern")
                return SecurityDecision(
                    allowed=False, risk_level="blocked", reason="Application name blocked by policy."
                )

        allowed_list = {a.strip().lower().removesuffix(".exe") for a in self.settings.security.allowed_apps}
        if clean in allowed_list:
            self._audit("app_launch", app_name, "allowed", "low", "In allowlist")
            return SecurityDecision(allowed=True, risk_level="low", reason="Application is allowlisted.")

        if self.settings.security.allow_unlisted_apps:
            self._audit("app_launch", app_name, "confirm", "medium", "Unlisted app requires confirmation")
            return SecurityDecision(
                allowed=True,
                requires_confirmation=True,
                risk_level="medium",
                reason="Application is not in the allowlist.",
                confirmation_prompt=f"Allow launching unlisted application '{app_name}'?",
            )

        self._audit("app_launch", app_name, "blocked", "medium", "Not in application allowlist")
        return SecurityDecision(
            allowed=False,
            risk_level="medium",
            reason=f"'{app_name}' is not in the allowed applications list. You can add it in Settings -> Security.",
        )

    def check_file_operation(self, operation: str, path_str: str) -> SecurityDecision:
        if self.is_emergency_stopped:
            return SecurityDecision(
                allowed=False, risk_level="blocked", reason="Emergency stop is active."
            )

        try:
            resolved = Path(path_str).expanduser().resolve()
        except Exception:
            return SecurityDecision(
                allowed=False, risk_level="blocked", reason=f"Invalid path: {path_str}"
            )

        lowered = str(resolved).lower()
        for protected in PROTECTED_SYSTEM_PATHS:
            if lowered == protected or lowered.startswith(protected + "\\"):
                self._audit(f"file_{operation}", str(resolved), "blocked", "blocked", "Protected OS directory")
                return SecurityDecision(
                    allowed=False,
                    risk_level="blocked",
                    reason=f"Access to protected system path '{resolved}' is forbidden.",
                )

        allowed_roots = [
            Path(p).expanduser().resolve()
            for p in self.settings.security.allowed_directories
            if p.strip()
        ]
        in_allowed_dir = any(
            resolved == root or root in resolved.parents for root in allowed_roots
        )
        if not in_allowed_dir:
            self._audit(f"file_{operation}", str(resolved), "blocked", "high", "Outside permitted directories")
            return SecurityDecision(
                allowed=False,
                risk_level="high",
                reason=f"Path '{resolved}' is outside permitted folders. Add the folder in Settings -> Security if needed.",
            )

        if operation == "delete" and self.settings.security.require_confirm_delete:
            self._audit("file_delete", str(resolved), "confirm", "high", "Deletion requires confirmation")
            return SecurityDecision(
                allowed=True,
                requires_confirmation=True,
                risk_level="high",
                reason="File deletion requires explicit user confirmation.",
                confirmation_prompt=f"Confirm permanent deletion of '{resolved}'?",
            )

        self._audit(f"file_{operation}", str(resolved), "allowed", "low", "Within permitted directories")
        return SecurityDecision(allowed=True, risk_level="low", reason="Permitted file operation.")

    def check_action(self, action: str, target: str = "") -> SecurityDecision:
        if self.is_emergency_stopped:
            return SecurityDecision(
                allowed=False, risk_level="blocked", reason="Emergency stop is active."
            )

        act = action.strip().lower()
        if act in POWER_COMMANDS:
            if self.settings.security.require_confirm_power:
                self._audit(act, target or "system", "confirm", "high", "Power operation requires confirmation")
                return SecurityDecision(
                    allowed=True,
                    requires_confirmation=True,
                    risk_level="high",
                    reason="Power state change requires confirmation.",
                    confirmation_prompt=f"Are you sure you want to {act} the computer?",
                )

        if act in INSTALL_COMMANDS:
            if self.settings.security.require_confirm_install:
                self._audit(act, target, "confirm", "high", "Software install requires confirmation")
                return SecurityDecision(
                    allowed=True,
                    requires_confirmation=True,
                    risk_level="high",
                    reason="Software installation requires confirmation.",
                    confirmation_prompt=f"Confirm installing software: '{target}'?",
                )

        if act in ADMIN_COMMANDS:
            if self.settings.security.require_confirm_admin:
                self._audit(act, target, "confirm", "high", "Administrative action requires confirmation")
                return SecurityDecision(
                    allowed=True,
                    requires_confirmation=True,
                    risk_level="high",
                    reason="Administrative operation requires confirmation.",
                    confirmation_prompt=f"Confirm administrative operation '{act}' on '{target}'?",
                )

        if act == "screenshot":
            if self.settings.security.require_screenshot_permission:
                self._audit("screenshot", target or "screen", "confirm", "medium", "Screenshot permission required")
                return SecurityDecision(
                    allowed=True,
                    requires_confirmation=True,
                    risk_level="medium",
                    reason="Screen capture requires permission.",
                    confirmation_prompt="Allow Meeranvi to capture a screenshot of your screen?",
                )

        self._audit(act, target, "allowed", "low", "Standard permitted action")
        return SecurityDecision(allowed=True, risk_level="low", reason="Action permitted.")

    def record_confirmation_outcome(self, action: str, target: str, approved: bool) -> None:
        decision = "approved" if approved else "denied"
        self._audit(action, target, decision, "medium", f"User {decision} confirmation prompt")
