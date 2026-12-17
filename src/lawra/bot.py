"""Single-consumer polling and shared event dispatch."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from .client import APIError, Client, NetworkError
from .filters import Predicate
from .message import Message
from .state import Conversation, Store

Handler = Callable[[Message], Awaitable[None]]
Decorator = Callable[[Handler], Handler]
log = logging.getLogger("lawra")


Middleware = Callable[[Message, Handler], Awaitable[None]]


class Router:
    def __init__(self) -> None:
        self._filters: list[tuple[Predicate, Handler]] = []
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

    def step(self, name: str) -> Decorator:
        if not name:
            raise ValueError("Step needs a name")
        return self._register("step", name)

    def include(self, router: Router) -> None:
        if self._routes.keys() & router._routes.keys() or self is router:
            raise ValueError("Duplicate routes")
        self._routes.update(router._routes)
        self._filters.extend(router._filters)

    def message(self, predicate: Predicate | None = None) -> Decorator:
        """Handle ordinary messages, files and unmatched commands."""
        if predicate is None:
            return self._register("message")

        def add(handler: Handler) -> Handler:
            self._filters.append((predicate, handler))
            return handler

        return add


class Bot(Client, Router):
    def __init__(self, token: str, *, store: Store | None = None, **options: Any):
        Client.__init__(self, token, **options)
        Router.__init__(self)
        self._store = store
        self._locks = [asyncio.Lock() for _ in range(64)] if store is not None else []
        self._prefix = "lawra:" + hashlib.sha256(token.encode()).hexdigest()[:24] + ":"
        self._middleware: list[Middleware] = []

    def middleware(self, handler: Middleware) -> Middleware:
        self._middleware.append(handler)
        return handler

    async def _route(self, msg: Message) -> None:
        if msg.callback_data is not None:
            handler = self._routes.get(("callback", msg.callback_data)) or self._routes.get(
                ("callback", "")
            )
        else:
            command = msg.text.split(maxsplit=1)[0][1:] if msg.text.startswith("/") else ""
            handler = self._routes.get(("command", command))
            if not handler and msg._state and msg.state.step:
                handler = self._routes.get(("step", msg.state.step))
            if not handler:
                handler = next(
                    (h for check, h in self._filters if check(msg)),
                    self._routes.get(("message", "")),
                )
        if handler is None:
            await msg.ack()
        else:
            await handler(msg)

    async def dispatch(self, update: dict[str, Any]) -> None:
        msg = Message.parse(self, update)
        if self._store is not None:
            # A bounded lock pool serializes same-chat webhook callbacks in this process.
            async with self._locks[hash(msg.chat_id) % len(self._locks)]:
                await self._dispatch(msg)
        else:
            await self._dispatch(msg)

    async def _dispatch(self, msg: Message) -> None:
        if self._store is not None:
            msg._state = Conversation(self._store, self._prefix + msg.chat_id)
            await msg.state.load()

        async def call(message: Message, index: int = 0) -> None:
            if index == len(self._middleware):
                await self._route(message)
            else:
                await self._middleware[index](message, lambda current: call(current, index + 1))

        await call(msg)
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
