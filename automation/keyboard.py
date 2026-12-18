"""Safe keyboard automation using PyAutoGUI."""

from __future__ import annotations

import pyautogui

from core.models import AutomationResult

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.04


class KeyboardController:
    """Executes typing, single key presses, and keyboard shortcuts."""

    @staticmethod
    def type_text(text: str, interval: float = 0.01) -> AutomationResult:
        pyautogui.write(text, interval=interval)
        return AutomationResult(
            success=True,
            action="type_text",
            message=f"Typed {len(text)} character(s).",
        )

    @staticmethod
    def press_key(key: str) -> AutomationResult:
        pyautogui.press(key.strip().lower())
        return AutomationResult(
            success=True,
            action="press_key",
            message=f"Pressed key '{key}'.",
        )

    @staticmethod
    def hotkey(keys: list[str]) -> AutomationResult:
        cleaned = [k.strip().lower() for k in keys if k.strip()]
        if not cleaned:
            return AutomationResult(
                success=False, action="hotkey", message="No keys provided for hotkey."
            )
        pyautogui.hotkey(*cleaned)
        combo = "+".join(cleaned)
        return AutomationResult(
            success=True,
            action="hotkey",
            message=f"Executed shortcut '{combo}'.",
            data={"keys": cleaned},
        )
