"""Central MEERANVI AI Brain orchestrating NLU, local intents, memory, automation, vision, and voice."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

from config.settings import MeeranviSettings
from core.models import AIResponse, AutomationResult, ChatMessage, TaskCategory
from database.sqlite_store import SQLiteStore
from security.policy import SecurityManager
from services.ai.router import AIRouter, NoConfiguredProviderError
from services.automation.executor import AutomationExecutor, ConfirmationRequiredError
from services.hardware.monitor import HardwareMonitorService
from services.memory.memory_service import MemoryService
from services.vision.screen_vision import ScreenVisionService

logger = logging.getLogger("meeranvi.brain")

SYSTEM_PROMPT_TEMPLATE = """You are MEERANVI, a friendly, intelligent, professional personal AI desktop assistant on Windows 10.
Always address the user warmly as {user_name}.
You naturally understand English, Hindi, and Hinglish, and reply in a clear, helpful conversational style matching {user_name}'s language.
Current local date/time: {now_str}

{memory_context}

If {user_name} explicitly asks you to perform a desktop action, you may append ONE JSON action block at the very end wrapped in ```meeranvi_action ... ``` using ONLY these allowed actions:
- open_app: {{"app": "<app_name>"}}
- close_app: {{"app": "<app_name>"}}
- switch_window: {{"title": "<window_title_part>"}}
- open_url: {{"url": "<url>"}}
- web_search_browser: {{"query": "<query>"}}
- type_text: {{"text": "<text>"}}
- hotkey: {{"keys": ["ctrl", "c"]}}
- create_folder: {{"path": "<full_path>"}}
- organize_folder: {{"path": "<full_path>"}}
- list_dir: {{"path": "<full_path>"}}
- delete_file: {{"path": "<full_path>"}}
- screenshot: {{"question": "<what_to_check>"}}
- lock: {{}}
- shutdown: {{}}
- restart: {{}}

Never output arbitrary shell/cmd/powershell scripts. Never invent tool execution results. Keep responses concise and natural."""

ACTION_BLOCK_RE = re.compile(r"```meeranvi_action\s*(\{.*?\})\s*```", re.S)


class BrainTurnResult:
    """Result of a single user interaction turn."""

    def __init__(
        self,
        reply: str,
        provider: str = "local",
        model: str = "intent_router",
        latency_ms: float = 0.0,
        cost_usd: float = 0.0,
        automation_result: AutomationResult | None = None,
        pending_confirmation: ConfirmationRequiredError | None = None,
        screenshot_path: str = "",
    ) -> None:
        self.reply = reply
        self.provider = provider
        self.model = model
        self.latency_ms = latency_ms
        self.cost_usd = cost_usd
        self.automation_result = automation_result
        self.pending_confirmation = pending_confirmation
        self.screenshot_path = screenshot_path


class MeeranviBrain:
    """Coordinates local fast-path commands, memory, AI reasoning, automation, and vision."""

    def __init__(
        self,
        settings: MeeranviSettings,
        store: SQLiteStore,
        security: SecurityManager,
        ai_router: AIRouter,
        automation: AutomationExecutor,
        hardware: HardwareMonitorService,
        vision: ScreenVisionService,
        memory: MemoryService,
    ) -> None:
        self.settings = settings
        self.store = store
        self.security = security
        self.ai_router = ai_router
        self.automation = automation
        self.hardware = hardware
        self.vision = vision
        self.memory = memory

    async def handle_user_input(
        self,
        user_text: str,
        preferred_provider: str | None = None,
    ) -> BrainTurnResult:
        text = user_text.strip()
        if not text:
            return BrainTurnResult(reply=f"Yes {self.settings.user_name}, I'm listening.")

        # Save user message to persistent memory
        self.memory.add_message(ChatMessage(role="user", content=text))

        # 1. Check custom saved commands first (zero API cost)
        custom = self.memory.find_custom_command(text)
        if custom:
            try:
                payload = json.loads(custom["action_payload"])
            except Exception:
                payload = {"value": custom["action_payload"]}
            try:
                res = await self.automation.execute(custom["action_type"], payload)
                reply = f"Executed custom command '{custom['trigger_phrase']}': {res.message}"
                self._save_assistant_reply(reply, "local", "custom_command")
                return BrainTurnResult(reply=reply, automation_result=res)
            except ConfirmationRequiredError as conf:
                return BrainTurnResult(
                    reply=conf.decision.confirmation_prompt,
                    pending_confirmation=conf,
                )

        # 2. Fast deterministic local intents (saves API calls & responds instantly)
        local_turn = await self._try_local_intent(text)
        if local_turn is not None:
            if not local_turn.pending_confirmation:
                self._save_assistant_reply(
                    local_turn.reply, local_turn.provider, local_turn.model
                )
            return local_turn

        # 3. Conversational / complex reasoning via modular AI Router
        history = self.memory.get_recent_messages(limit=14)
        sys_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            user_name=self.settings.user_name,
            now_str=datetime.now().strftime("%A, %d %B %Y, %I:%M %p"),
            memory_context=self.memory.build_memory_context(),
        )
        try:
            ai_resp: AIResponse = await self.ai_router.complete(
                messages=history,
                system_prompt=sys_prompt,
                task=TaskCategory.CHAT,
                preferred_provider=preferred_provider,
                temperature=0.5,
                max_tokens=900,
            )
        except NoConfiguredProviderError as exc:
            reply = (
                f"I understood your message, {self.settings.user_name}, but no cloud or local AI provider "
                "is configured yet for open-ended conversation. "
                f"{exc}\n\nMeanwhile, local commands like opening apps, checking hardware, taking screenshots, "
                "web searches, and managing files work immediately without any API key!"
            )
            self._save_assistant_reply(reply, "local", "offline_notice")
            return BrainTurnResult(reply=reply, model="offline_notice")
        except Exception as exc:
            reply = f"I ran into an AI provider error, {self.settings.user_name}: {exc}"
            self._save_assistant_reply(reply, "error", "error")
            return BrainTurnResult(reply=reply, provider="error", model="error")

        reply_text = ai_resp.text
        action_match = ACTION_BLOCK_RE.search(reply_text)
        auto_res: AutomationResult | None = None
        pending_conf: ConfirmationRequiredError | None = None
        screenshot_path = ""

        if action_match:
            clean_reply = ACTION_BLOCK_RE.sub("", reply_text).strip()
            try:
                action_obj = json.loads(action_match.group(1))
                act_name = str(action_obj.get("action", "")).strip()
                act_params = action_obj.get("params") or {}
                if act_name == "screenshot":
                    vis = await self.vision.capture_and_analyze(
                        question=str(act_params.get("question", "Describe the screen."))
                    )
                    screenshot_path = vis.screenshot_path
                    clean_reply = f"{clean_reply}\n\n{vis.analysis_text}".strip()
                elif act_name:
                    auto_res = await self.automation.execute(act_name, act_params)
                    clean_reply = f"{clean_reply}\n\n[{auto_res.message}]".strip()
            except ConfirmationRequiredError as conf:
                pending_conf = conf
                clean_reply = f"{clean_reply}\n\nConfirmation needed: {conf.decision.confirmation_prompt}".strip()
            except Exception as exc:
                clean_reply = f"{clean_reply}\n\n(Action skipped: {exc})".strip()
            reply_text = clean_reply

        self._save_assistant_reply(
            reply_text,
            ai_resp.provider,
            ai_resp.model,
            {"latency_ms": ai_resp.latency_ms, "cost_usd": ai_resp.estimated_cost_usd},
        )
        return BrainTurnResult(
            reply=reply_text,
            provider=ai_resp.provider,
            model=ai_resp.model,
            latency_ms=ai_resp.latency_ms,
            cost_usd=ai_resp.estimated_cost_usd,
            automation_result=auto_res,
            pending_confirmation=pending_conf,
            screenshot_path=screenshot_path,
        )

    def _save_assistant_reply(
        self,
        text: str,
        provider: str,
        model: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.memory.add_message(
            ChatMessage(
                role="assistant",
                content=text,
                provider=provider,
                model=model,
                metadata=metadata or {},
            )
        )

    async def execute_confirmed_action(
        self, conf: ConfirmationRequiredError
    ) -> BrainTurnResult:
        if conf.action == "screenshot":
            vis = await self.vision.capture_and_analyze(
                question=str(conf.params.get("question", "Describe what is on my screen.")),
                confirmed=True,
                allow_cloud=conf.params.get("allow_cloud"),
            )
            self._save_assistant_reply(vis.analysis_text, "vision", vis.provider)
            return BrainTurnResult(
                reply=vis.analysis_text,
                provider="vision",
                model=vis.provider,
                screenshot_path=vis.screenshot_path,
            )

        res = await self.automation.execute(conf.action, conf.params, confirmed=True)
        self._save_assistant_reply(res.message, "local", "confirmed_action")
        return BrainTurnResult(reply=res.message, automation_result=res)

    async def _try_local_intent(self, text: str) -> BrainTurnResult | None:
        low = text.lower().strip()
        user = self.settings.user_name

        # Greetings
        if low in {"hi", "hello", "hey", "hey meeranvi", "namaste", "hello meeranvi"}:
            return BrainTurnResult(
                reply=f"Hello {user}! Meeranvi is online. How can I help you today?"
            )

        # Time & date
        if low in {"what time is it", "time", "tell me the time", "what is the time", "samay kya hua hai"}:
            return BrainTurnResult(
                reply=f"The current time is {datetime.now().strftime('%I:%M %p')}, {user}."
            )
        if low in {"what is today's date", "date", "today's date", "aaj ki tarikh"}:
            return BrainTurnResult(
                reply=f"Today is {datetime.now().strftime('%A, %d %B %Y')}, {user}."
            )

        # Hardware & System diagnostics
        if any(
            kw in low
            for kw in (
                "hardware status",
                "system status",
                "cpu usage",
                "ram usage",
                "system info",
                "check hardware",
                "battery status",
                "pc specs",
            )
        ):
            snap = await self.hardware.snapshot()
            summary = self.hardware.format_summary(snap)
            return BrainTurnResult(
                reply=f"Here is your current system status, {user}:\n{summary}",
                model="hardware_monitor",
            )

        # Remember preference: "remember <key> is <value>"
        m_rem = re.match(r"^remember\s+(?:that\s+)?(.+?)\s+is\s+(.+)$", text, re.I)
        if m_rem:
            k, v = m_rem.group(1).strip(), m_rem.group(2).strip()
            self.memory.set_preference(k, v)
            return BrainTurnResult(
                reply=f"Got it, {user}. I've saved your preference: {k} = {v}.",
                model="memory",
            )

        # Open URL
        m_url = re.match(r"^(?:open|visit|go to)\s+(https?://\S+|\S+\.(?:com|org|net|in|io|dev|ai)\S*)$", low)
        if m_url:
            res = await self.automation.execute("open_url", {"url": m_url.group(1)})
            return BrainTurnResult(reply=res.message, automation_result=res)

        # Open / Launch App
        m_open = re.match(r"^(?:open|launch|start)\s+([a-zA-Z0-9 _.-]+)$", text, re.I)
        if m_open:
            app_name = m_open.group(1).strip()
            try:
                res = await self.automation.execute("open_app", {"app": app_name})
                return BrainTurnResult(reply=res.message, automation_result=res)
            except ConfirmationRequiredError as conf:
                return BrainTurnResult(
                    reply=conf.decision.confirmation_prompt,
                    pending_confirmation=conf,
                )

        # Close App
        m_close = re.match(r"^(?:close|quit|exit)\s+([a-zA-Z0-9 _.-]+)$", text, re.I)
        if m_close:
            res = await self.automation.execute("close_app", {"app": m_close.group(1).strip()})
            return BrainTurnResult(reply=res.message, automation_result=res)

        # Switch Window
        m_win = re.match(r"^(?:switch to|focus window|switch window to)\s+(.+)$", text, re.I)
        if m_win:
            res = await self.automation.execute("switch_window", {"title": m_win.group(1).strip()})
            return BrainTurnResult(reply=res.message, automation_result=res)

        # List Windows
        if low in {"list windows", "open windows", "show open windows"}:
            res = await self.automation.execute("list_windows", {})
            titles = [w["title"] for w in res.data.get("windows", [])[:12]]
            return BrainTurnResult(
                reply=f"Open windows ({len(titles)}): " + (" | ".join(titles) if titles else "None"),
                automation_result=res,
            )

        # Search the internet
        m_search = re.match(r"^(?:search(?: the web| internet| google)? for|google)\s+(.+)$", text, re.I)
        if m_search:
            query = m_search.group(1).strip()
            try:
                hits = await self.ai_router.search_web(query, max_results=4)
                if hits:
                    lines = [f"- {h['title']}: {h['snippet']} ({h['url']})" for h in hits]
                    return BrainTurnResult(
                        reply=f"Here is what I found for '{query}', {user}:\n" + "\n".join(lines),
                        provider="duckduckgo",
                        model="web_search",
                    )
            except Exception as exc:
                logger.debug("Web search API fallback to browser: %s", exc)
            res = await self.automation.execute("web_search_browser", {"query": query})
            return BrainTurnResult(reply=res.message, automation_result=res)

        # Screen Vision
        if any(
            kw in low
            for kw in (
                "take screenshot",
                "take a screenshot",
                "capture screen",
                "what is on my screen",
                "analyze my screen",
                "see my screen",
            )
        ):
            try:
                vis = await self.vision.capture_and_analyze(question=text)
                return BrainTurnResult(
                    reply=vis.analysis_text,
                    provider="vision",
                    model=vis.provider,
                    screenshot_path=vis.screenshot_path,
                )
            except ConfirmationRequiredError as conf:
                return BrainTurnResult(
                    reply=conf.decision.confirmation_prompt,
                    pending_confirmation=conf,
                )

        # Power actions (always confirmation gated)
        if low in {"lock computer", "lock screen", "lock pc"}:
            res = await self.automation.execute("lock", {})
            return BrainTurnResult(reply=res.message, automation_result=res)
        if low in {"shutdown pc", "shut down computer", "shutdown"}:
            try:
                res = await self.automation.execute("shutdown", {})
                return BrainTurnResult(reply=res.message, automation_result=res)
            except ConfirmationRequiredError as conf:
                return BrainTurnResult(
                    reply=conf.decision.confirmation_prompt,
                    pending_confirmation=conf,
                )
        if low in {"restart pc", "restart computer", "reboot"}:
            try:
                res = await self.automation.execute("restart", {})
                return BrainTurnResult(reply=res.message, automation_result=res)
            except ConfirmationRequiredError as conf:
                return BrainTurnResult(
                    reply=conf.decision.confirmation_prompt,
                    pending_confirmation=conf,
                )

        return None
