"""Single-consumer polling and shared event dispatch."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from .client import APIError, Client, NetworkError
from .message import Message

Handler = Callable[[Message], Awaitable[None]]
Decorator = Callable[[Handler], Handler]
log = logging.getLogger("lawra")


class Bot(Client):
    def __init__(self, token: str, **options: Any):
        super().__init__(token, **options)
        self._routes: dict[tuple[str, str], Handler] = {}
        self._polling = False

    def _register(self, kind: str, name: str = "") -> Decorator:
        def add(handler: Handler) -> Handler:
            key = (kind, name)
            if key in self._routes:
                raise ValueError(f"Duplicate {kind} handler")
            self._routes[key] = handler
            return handler

        return add

    def command(self, name: str) -> Decorator:
        if not re.fullmatch("[a-z][a-z0-9_]{0,31}", name):
            raise ValueError("Use a command name such as start, without /")
        return self._register("command", name)

    def callback(self, data: str = "") -> Decorator:
        """Match exact callback data, or omit data for a fallback."""
        return self._register("callback", data)

    def message(self) -> Decorator:
        """Handle ordinary messages, files and unmatched commands."""
        return self._register("message")

    async def dispatch(self, update: dict[str, Any]) -> None:
        msg = Message.parse(self, update)
        if msg.callback_data is not None:
            handler = self._routes.get(("callback", msg.callback_data)) or self._routes.get(
                ("callback", "")
            )
        else:
            command = msg.text.split(maxsplit=1)[0][1:] if msg.text.startswith("/") else ""
            handler = self._routes.get(("command", command)) or self._routes.get(("message", ""))
        if handler is None:
            await msg.ack()
            return
        await handler(msg)
        if not msg.answered:
            raise RuntimeError("Handler returned without reply() or ack()")

    async def poll_once(self, limit: int = 10) -> int:
        batch = await self.get_updates(limit)
        for update in batch:
            try:
                await self.dispatch(update)
            except APIError as exc:
                if exc.status not in (404, 409, 410):
                    raise
                log.warning("Unavailable or conflicting update (HTTP %d)", exc.status)
            except NetworkError:
                raise
            except Exception as exc:  # noqa: BLE001 - isolate developer handlers
                # Avoid logging arbitrary exception strings containing user data.
                log.error(
                    "Handler error (%s). Check the handler before redelivery.", type(exc).__name__
                )
        return len(batch)

    async def start(self, *, interval: float = 5, limit: int = 10) -> None:
        """Poll until cancelled. Use async with Bot(...) for resource cleanup."""
        if not 5 <= interval <= 60:
            raise ValueError("Choose a polling interval between 5 and 60 seconds")
        if self._polling:
            raise RuntimeError("Polling already started")
        self._polling = True
        delay = interval
        try:
            while True:
                try:
                    count = await self.poll_once(limit)
                    delay = interval if count else min(60, delay * 2)
                except APIError as exc:
                    if exc.status != 429 and not 500 <= exc.status < 600:
                        raise
                    delay = max(exc.retry_after, min(60, delay * 2))
                    log.warning("Lawra HTTP %d, polling paused for %s seconds", exc.status, delay)
                except NetworkError:
                    delay = min(60, delay * 2)
                    log.warning("Connection error, polling paused for %s seconds", delay)
                await asyncio.sleep(delay)
        finally:
            self._polling = False

    def run(self) -> None:
        """Run a standalone worker. In a running event loop use await bot.start()."""

        async def worker() -> None:
            async with self:
                await self.start()

        try:
            asyncio.run(worker())
        except KeyboardInterrupt:
            pass
