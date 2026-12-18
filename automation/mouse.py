"""Safe mouse automation using PyAutoGUI."""

from __future__ import annotations

import pyautogui

from core.models import AutomationResult

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.04


class MouseController:
    """Controls cursor movement, clicks, and scrolling."""

    @staticmethod
    def get_position() -> tuple[int, int]:
        pos = pyautogui.position()
        return int(pos.x), int(pos.y)

    @staticmethod
    def get_screen_size() -> tuple[int, int]:
        size = pyautogui.size()
        return int(size.width), int(size.height)

    @staticmethod
    def move_to(x: int, y: int, duration: float = 0.2) -> AutomationResult:
        w, h = MouseController.get_screen_size()
        cx = max(1, min(w - 2, x))
        cy = max(1, min(h - 2, y))
        pyautogui.moveTo(cx, cy, duration=duration)
        return AutomationResult(
            success=True,
            action="mouse_move",
            message=f"Moved cursor to ({cx}, {cy}).",
            data={"x": cx, "y": cy},
        )

    @staticmethod
    def click(
        x: int | None = None,
        y: int | None = None,
        button: str = "left",
        clicks: int = 1,
    ) -> AutomationResult:
        if x is not None and y is not None:
            w, h = MouseController.get_screen_size()
            x = max(1, min(w - 2, x))
            y = max(1, min(h - 2, y))
            pyautogui.click(x=x, y=y, clicks=clicks, button=button)
        else:
            pyautogui.click(clicks=clicks, button=button)
        return AutomationResult(
            success=True,
            action="mouse_click",
            message=f"Performed {clicks} {button} click(s).",
        )

    @staticmethod
    def scroll(amount: int) -> AutomationResult:
        pyautogui.scroll(amount)
        direction = "up" if amount >= 0 else "down"
        return AutomationResult(
            success=True,
            action="mouse_scroll",
            message=f"Scrolled {direction} ({amount}).",
        )
