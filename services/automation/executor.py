"""Central automation executor enforcing SecurityManager checks and audit logging."""

from __future__ import annotations

import logging
import subprocess
from typing import Any

from automation.app_launcher import AppLauncher
from automation.browser import BrowserController
from automation.file_manager import FileManager
from automation.keyboard import KeyboardController
from automation.mouse import MouseController
from core.models import AutomationResult, SecurityDecision
from database.sqlite_store import SQLiteStore
from security.policy import SecurityManager

logger = logging.getLogger("meeranvi.automation.executor")


class ConfirmationRequiredError(Exception):
    """Raised when an action is permitted only after explicit user confirmation."""

    def __init__(self, decision: SecurityDecision, action: str, params: dict[str, Any]) -> None:
        super().__init__(decision.confirmation_prompt or decision.reason)
        self.decision = decision
        self.action = action
        self.params = params


class AutomationExecutor:
    """Executes local desktop, browser, and file automation safely."""

    def __init__(self, security: SecurityManager, store: SQLiteStore) -> None:
        self.security = security
        self.store = store
        self.apps = AppLauncher()
        self.keyboard = KeyboardController()
        self.mouse = MouseController()
        self.browser = BrowserController()
        self.files = FileManager()

    async def execute(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        confirmed: bool = False,
    ) -> AutomationResult:
        params = params or {}
        act = action.strip().lower()

        if self.security.is_emergency_stopped:
            return AutomationResult(
                success=False,
                action=act,
                message="Emergency stop is active. Reset Emergency Stop before running automation.",
            )

        # ── App Launcher & Windows ────────────────────────────────────────
        if act == "open_app":
            app = str(params.get("app", "")).strip()
            dec = self.security.check_app_launch(app)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            if dec.requires_confirmation and not confirmed:
                raise ConfirmationRequiredError(dec, act, params)
            res = self.apps.launch(app)
            if res.success:
                self.store.record_app_launch(app)
            return res

        if act == "close_app":
            app = str(params.get("app", "")).strip()
            dec = self.security.check_action("close_app", app)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.apps.close(app)

        if act == "list_windows":
            wins = self.apps.list_windows()
            return AutomationResult(
                success=True,
                action=act,
                message=f"Found {len(wins)} open window(s).",
                data={"windows": wins},
            )

        if act == "switch_window":
            title = str(params.get("title", ""))
            return self.apps.switch_window(title)

        # ── Keyboard & Mouse ──────────────────────────────────────────────
        if act == "type_text":
            dec = self.security.check_action("type_text", "keyboard")
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.keyboard.type_text(str(params.get("text", "")))

        if act == "press_key":
            return self.keyboard.press_key(str(params.get("key", "")))

        if act == "hotkey":
            keys = params.get("keys") or []
            if isinstance(keys, str):
                keys = [k.strip() for k in keys.replace("+", " ").split()]
            return self.keyboard.hotkey(list(keys))

        if act == "mouse_move":
            return self.mouse.move_to(int(params.get("x", 0)), int(params.get("y", 0)))

        if act == "mouse_click":
            return self.mouse.click(
                x=params.get("x"),
                y=params.get("y"),
                button=str(params.get("button", "left")),
                clicks=int(params.get("clicks", 1)),
            )

        if act == "mouse_scroll":
            return self.mouse.scroll(int(params.get("amount", 0)))

        # ── Browser & Web ─────────────────────────────────────────────────
        if act == "open_url":
            url = str(params.get("url", ""))
            if params.get("use_playwright"):
                return await self.browser.open_tab(url)
            return self.browser.open_url_system(url)

        if act == "web_search_browser":
            return self.browser.search_google_system(str(params.get("query", "")))

        if act == "browser_open_tab":
            return await self.browser.open_tab(str(params.get("url", "")))

        if act == "browser_list_tabs":
            tabs = await self.browser.list_tabs()
            return AutomationResult(
                success=True,
                action=act,
                message=f"{len(tabs)} managed browser tab(s) open.",
                data={"tabs": tabs},
            )

        if act == "browser_switch_tab":
            return await self.browser.switch_tab(int(params.get("index", 0)))

        if act == "browser_close_tab":
            idx = params.get("index")
            return await self.browser.close_tab(int(idx) if idx is not None else None)

        # ── File Management ───────────────────────────────────────────────
        if act == "list_dir":
            path_str = str(params.get("path", ""))
            dec = self.security.check_file_operation("read", path_str)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.files.list_dir(path_str)

        if act == "create_folder":
            path_str = str(params.get("path", ""))
            dec = self.security.check_file_operation("create", path_str)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.files.create_folder(path_str)

        if act == "create_file":
            path_str = str(params.get("path", ""))
            dec = self.security.check_file_operation("create", path_str)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.files.create_file(path_str, str(params.get("content", "")))

        if act == "rename_file":
            src = str(params.get("src", ""))
            dec = self.security.check_file_operation("rename", src)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.files.rename(src, str(params.get("new_name", "")))

        if act == "move_file":
            src = str(params.get("src", ""))
            dst = str(params.get("dst", ""))
            d1 = self.security.check_file_operation("move_src", src)
            d2 = self.security.check_file_operation("move_dst", dst)
            if not d1.allowed:
                return AutomationResult(success=False, action=act, message=d1.reason)
            if not d2.allowed:
                return AutomationResult(success=False, action=act, message=d2.reason)
            return self.files.move(src, dst)

        if act == "organize_folder":
            path_str = str(params.get("path", ""))
            dec = self.security.check_file_operation("organize", path_str)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            return self.files.organize_folder(path_str)

        if act == "delete_file":
            path_str = str(params.get("path", ""))
            dec = self.security.check_file_operation("delete", path_str)
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            if dec.requires_confirmation and not confirmed:
                raise ConfirmationRequiredError(dec, act, params)
            if confirmed:
                self.security.record_confirmation_outcome("file_delete", path_str, True)
            return self.files.delete(path_str)

        # ── Power Operations (Confirmation-Gated) ─────────────────────────
        if act in {"shutdown", "restart", "lock"}:
            dec = self.security.check_action(act, "Windows")
            if not dec.allowed:
                return AutomationResult(success=False, action=act, message=dec.reason)
            if dec.requires_confirmation and not confirmed:
                raise ConfirmationRequiredError(dec, act, params)
            if confirmed:
                self.security.record_confirmation_outcome(act, "Windows", True)
            if act == "shutdown":
                subprocess.Popen(["shutdown", "/s", "/t", "5"], shell=False)
                return AutomationResult(success=True, action=act, message="System will shut down in 5 seconds.")
            if act == "restart":
                subprocess.Popen(["shutdown", "/r", "/t", "5"], shell=False)
                return AutomationResult(success=True, action=act, message="System will restart in 5 seconds.")
            if act == "lock":
                subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], shell=False)
                return AutomationResult(success=True, action=act, message="Workstation locked.")

        return AutomationResult(
            success=False,
            action=act,
            message=f"Unsupported or disallowed automation action '{action}'.",
        )
