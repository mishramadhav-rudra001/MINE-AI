"""Browser & tab automation using system browser and Playwright."""

from __future__ import annotations

import logging
import urllib.parse
import webbrowser
from typing import Any

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from core.models import AutomationResult

logger = logging.getLogger("meeranvi.automation.browser")


class BrowserController:
    """Controls websites, web searches, and Playwright browser tabs."""

    def __init__(self) -> None:
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._pages: list[Page] = []
        self._active_index: int = 0

    @staticmethod
    def open_url_system(url: str) -> AutomationResult:
        target = url.strip()
        if not target.startswith(("http://", "https://")):
            target = "https://" + target
        webbrowser.open(target, new=2)
        return AutomationResult(
            success=True,
            action="open_url",
            message=f"Opened {target} in your default browser.",
            data={"url": target},
        )

    @staticmethod
    def search_google_system(query: str) -> AutomationResult:
        encoded = urllib.parse.quote_plus(query.strip())
        url = f"https://www.google.com/search?q={encoded}"
        webbrowser.open(url, new=2)
        return AutomationResult(
            success=True,
            action="web_search_browser",
            message=f"Opened browser search for '{query}'.",
            data={"url": url},
        )

    async def _ensure_session(self) -> BrowserContext:
        if self._context is not None:
            return self._context
        self._pw = await async_playwright().start()
        # Try Edge/Chrome channels first (already installed on Windows 10) then bundled Chromium
        last_err: Exception | None = None
        for kwargs in (
            {"channel": "msedge", "headless": False},
            {"channel": "chrome", "headless": False},
            {"headless": False},
        ):
            try:
                self._browser = await self._pw.chromium.launch(**kwargs)  # type: ignore[arg-type]
                break
            except Exception as exc:
                last_err = exc
        if self._browser is None:
            raise RuntimeError(f"Could not start Playwright browser: {last_err}")

        self._context = await self._browser.new_context()
        page = await self._context.new_page()
        self._pages = [page]
        self._active_index = 0
        return self._context

    async def open_tab(self, url: str) -> AutomationResult:
        target = url.strip()
        if not target.startswith(("http://", "https://")):
            target = "https://" + target
        try:
            ctx = await self._ensure_session()
            if len(self._pages) == 1 and self._pages[0].url == "about:blank":
                page = self._pages[0]
            else:
                page = await ctx.new_page()
                self._pages.append(page)
            self._active_index = len(self._pages) - 1
            await page.goto(target, wait_until="domcontentloaded", timeout=20000)
            title = await page.title()
            return AutomationResult(
                success=True,
                action="browser_open_tab",
                message=f"Opened tab {self._active_index + 1}: {title or target}",
                data={"tab_index": self._active_index, "title": title, "url": page.url},
            )
        except Exception as exc:
            logger.warning("Playwright open_tab failed, falling back to default browser: %s", exc)
            return self.open_url_system(target)

    async def list_tabs(self) -> list[dict[str, Any]]:
        if not self._pages:
            return []
        tabs = []
        for idx, page in enumerate(list(self._pages)):
            if page.is_closed():
                continue
            tabs.append(
                {
                    "index": idx,
                    "title": await page.title(),
                    "url": page.url,
                    "active": idx == self._active_index,
                }
            )
        return tabs

    async def switch_tab(self, index: int) -> AutomationResult:
        if 0 <= index < len(self._pages) and not self._pages[index].is_closed():
            self._active_index = index
            await self._pages[index].bring_to_front()
            title = await self._pages[index].title()
            return AutomationResult(
                success=True,
                action="browser_switch_tab",
                message=f"Switched to tab {index + 1}: {title}",
            )
        return AutomationResult(
            success=False,
            action="browser_switch_tab",
            message=f"Tab index {index} does not exist.",
        )

    async def close_tab(self, index: int | None = None) -> AutomationResult:
        if not self._pages:
            return AutomationResult(
                success=False, action="browser_close_tab", message="No managed browser tabs open."
            )
        idx = self._active_index if index is None else index
        if not (0 <= idx < len(self._pages)):
            return AutomationResult(
                success=False, action="browser_close_tab", message=f"Invalid tab index {idx}."
            )
        page = self._pages.pop(idx)
        if not page.is_closed():
            await page.close()
        self._active_index = max(0, min(self._active_index, len(self._pages) - 1))
        return AutomationResult(
            success=True,
            action="browser_close_tab",
            message=f"Closed browser tab {idx + 1}.",
        )

    async def close_session(self) -> None:
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None
        self._context = None
        self._pages.clear()
