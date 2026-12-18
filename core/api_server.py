"""Optional lightweight local FastAPI backend for MEERANVI AI."""

from __future__ import annotations

import logging
import threading
from typing import Any

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

from core.async_runner import AsyncBridge
from core.brain import MeeranviBrain

logger = logging.getLogger("meeranvi.api")


class ChatRequest(BaseModel):
    message: str
    provider: str | None = None


class LocalAPIServer:
    """Runs an optional local FastAPI HTTP API bound strictly to localhost."""

    def __init__(self, brain: MeeranviBrain, bridge: AsyncBridge, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.brain = brain
        self.bridge = bridge
        self.host = host
        self.port = port
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self.app = self._build_app()

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="MEERANVI AI Local API", version="1.0.0")

        @app.get("/health")
        def health() -> dict[str, Any]:
            return {
                "status": "online",
                "assistant": self.brain.settings.assistant_name,
                "user": self.brain.settings.user_name,
                "emergency_stop": self.brain.security.is_emergency_stopped,
            }

        @app.get("/hardware")
        def hardware() -> dict[str, Any]:
            return self.brain.hardware.snapshot_sync().model_dump()

        @app.get("/usage")
        def usage() -> list[dict[str, Any]]:
            return [s.model_dump() for s in self.brain.store.get_usage_summary()]

        @app.post("/chat")
        def chat(req: ChatRequest) -> dict[str, Any]:
            fut = self.bridge.submit(
                self.brain.handle_user_input(req.message, preferred_provider=req.provider)
            )
            res = fut.result(timeout=45.0)
            return {
                "reply": res.reply,
                "provider": res.provider,
                "model": res.model,
                "latency_ms": res.latency_ms,
                "requires_confirmation": res.pending_confirmation is not None,
            }

        return app

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_running:
            return
        config = uvicorn.Config(
            self.app,
            host=self.host,
            port=self.port,
            log_level="warning",
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(
            target=self._server.run,
            name="MeeranviFastAPI",
            daemon=True,
        )
        self._thread.start()
        logger.info("Local FastAPI backend started at http://%s:%d", self.host, self.port)

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._server = None
        self._thread = None
