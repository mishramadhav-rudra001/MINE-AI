"""Tests for SecurityManager allowlists, confirmations, emergency stop, and audit logs."""

from pathlib import Path

from config.settings import MeeranviSettings
from database.sqlite_store import SQLiteStore
from security.policy import SecurityManager


def test_security_gates_and_emergency_stop(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "sec.db")
    settings = MeeranviSettings()
    settings.security.allowed_directories = [str(tmp_path)]
    sec = SecurityManager(settings, store)

    # Arbitrary shell execution is always blocked
    dec = sec.validate_shell_command("powershell -enc ABC123")
    assert not dec.allowed
    assert dec.risk_level == "blocked"

    dec2 = sec.validate_shell_command("echo hello")
    assert not dec2.allowed

    # Allowlisted vs unlisted apps
    assert sec.check_app_launch("notepad").allowed
    assert not sec.check_app_launch("unknown_sketchy_tool").allowed

    # Protected OS paths blocked
    os_dec = sec.check_file_operation("delete", r"C:\Windows\System32\cmd.exe")
    assert not os_dec.allowed

    # Permitted directory read allowed, delete requires confirmation
    f_ok = sec.check_file_operation("create", str(tmp_path / "notes.txt"))
    assert f_ok.allowed and not f_ok.requires_confirmation

    f_del = sec.check_file_operation("delete", str(tmp_path / "notes.txt"))
    assert f_del.allowed and f_del.requires_confirmation

    # Power & screenshot require confirmation
    assert sec.check_action("shutdown").requires_confirmation
    assert sec.check_action("screenshot").requires_confirmation

    # Emergency stop triggers abort callback & blocks actions
    aborted = {"flag": False}
    sec.register_abort_callback(lambda: aborted.__setitem__("flag", True))
    sec.trigger_emergency_stop("test")
    assert aborted["flag"] is True
    assert sec.is_emergency_stopped
    assert not sec.check_app_launch("notepad").allowed

    sec.reset_emergency_stop("test")
    assert sec.check_app_launch("notepad").allowed

    assert len(store.list_audit_logs()) >= 4
    store.close()
