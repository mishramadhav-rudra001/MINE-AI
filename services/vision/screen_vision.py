"""Permission-gated screen capture, window inspection, and AI vision analysis."""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import datetime
from pathlib import Path

import mss
import pygetwindow as gw
from PIL import Image

from config.settings import SCREENSHOT_DIR, MeeranviSettings
from core.models import ChatMessage, TaskCategory, VisionAnalysis
from security.policy import SecurityManager
from services.ai.router import AIRouter
from services.automation.executor import ConfirmationRequiredError

logger = logging.getLogger("meeranvi.vision")


class ScreenVisionService:
    """Captures screenshots with permission and analyzes UI/windows."""

    def __init__(
        self,
        settings: MeeranviSettings,
        security: SecurityManager,
        ai_router: AIRouter,
    ) -> None:
        self.settings = settings
        self.security = security
        self.ai_router = ai_router
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def get_window_context() -> tuple[str, list[str]]:
        active_title = ""
        try:
            active = gw.getActiveWindow()
            if active and active.title:
                active_title = active.title.strip()
        except Exception:
            pass

        visible: list[str] = []
        try:
            for w in gw.getAllWindows():
                t = (w.title or "").strip()
                if t and w.visible and t not in visible:
                    visible.append(t)
        except Exception:
            pass
        return active_title, visible[:25]

    @staticmethod
    def _capture_png_sync(save_path: Path, max_width: int = 1440) -> bytes:
        with mss.mss() as sct:
            monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(monitor)
            img = Image.frombytes("RGB", raw.size, raw.rgb)
            img.save(save_path, format="PNG", optimize=True)

            # Downscale copy for lightweight AI vision upload if needed
            if img.width > max_width:
                ratio = max_width / float(img.width)
                resized = img.resize(
                    (max_width, int(img.height * ratio)),
                    Image.Resampling.LANCZOS,
                )
            else:
                resized = img
            buf = io.BytesIO()
            resized.save(buf, format="PNG", optimize=True)
            return buf.getvalue()

    async def capture_and_analyze(
        self,
        question: str = "Describe what is visible on screen, identify the active application and key interface elements.",
        confirmed: bool = False,
        allow_cloud: bool | None = None,
    ) -> VisionAnalysis:
        decision = self.security.check_action("screenshot", "primary_display")
        if not decision.allowed:
            raise PermissionError(decision.reason)
        if decision.requires_confirmation and not confirmed:
            raise ConfirmationRequiredError(
                decision,
                "screenshot",
                {"question": question, "allow_cloud": allow_cloud},
            )
        if confirmed:
            self.security.record_confirmation_outcome("screenshot", "primary_display", True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = SCREENSHOT_DIR / f"screen_{ts}.png"
        image_bytes = await asyncio.to_thread(self._capture_png_sync, save_path)
        active_win, visible_wins = await asyncio.to_thread(self.get_window_context)

        should_upload = (
            self.settings.security.allow_screen_cloud_upload
            if allow_cloud is None
            else allow_cloud
        )
        if not should_upload:
            local_summary = (
                f"Screenshot saved locally at {save_path.name}.\n"
                f"Active Window: {active_win or 'Unknown'}\n"
                f"Visible Windows ({len(visible_wins)}): {', '.join(visible_wins[:10])}\n"
                "(Cloud screenshot upload is disabled in Settings -> Security. Enable it or click 'Analyze with AI' to send to your Vision provider.)"
            )
            return VisionAnalysis(
                screenshot_path=str(save_path),
                active_window=active_win,
                visible_windows=visible_wins,
                analysis_text=local_summary,
                provider="local_windows",
                sent_to_cloud=False,
            )

        prompt = (
            f"Active Windows title: {active_win or 'Unknown'}\n"
            f"Open visible windows: {', '.join(visible_wins[:12])}\n\n"
            f"User request: {question}"
        )
        resp = await self.ai_router.complete(
            messages=[ChatMessage(role="user", content=prompt)],
            system_prompt=(
                "You are MEERANVI's screen vision assistant helping Madhav. "
                "Identify visible UI elements, active window state, text/errors, and clear GUI steps."
            ),
            task=TaskCategory.VISION,
            image_bytes=image_bytes,
            image_mime="image/png",
            temperature=0.3,
            max_tokens=700,
        )
        return VisionAnalysis(
            screenshot_path=str(save_path),
            active_window=active_win,
            visible_windows=visible_wins,
            analysis_text=resp.text,
            provider=f"{resp.provider}/{resp.model}",
            sent_to_cloud=True,
        )
