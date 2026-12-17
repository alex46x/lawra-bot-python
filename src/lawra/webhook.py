"""Framework-neutral Lawra webhook receiver."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from collections import OrderedDict
from collections.abc import Mapping

from .bot import Bot
from .client import APIError

Response = tuple[int, dict[str, str]]


class Webhook:
    """Use one instance per bot and process. Persist external effect IDs separately."""

    def __init__(self, bot: Bot, signing_key: str):
        if not re.fullmatch("wh_[0-9a-f]{64}", signing_key):
            raise ValueError("Use the signing key issued by LawraDev")
        self._bot = bot
        self._key = signing_key.encode()
        self._done: OrderedDict[str, None] = OrderedDict()
        self._busy: set[str] = set()

    def _mac(self, data: bytes) -> str:
        return hmac.new(self._key, data, hashlib.sha256).hexdigest()

    async def handle(self, headers: Mapping[str, str], body: bytes) -> Response:
        """Return (status, headers). Pass the exact request bytes, before parsing JSON."""
        if len(body) > 1024 * 1024:
            return 413, {}
        fields = {k.lower(): v for k, v in headers.items()}
        stamp = fields.get("x-lawra-time", "")
        event = fields.get("x-lawra-id", "")
        signature = fields.get("x-lawra-signature", "")
        if (
            not re.fullmatch("[0-9]{10}", stamp)
            or abs(time.time() - int(stamp)) > 300
            or not re.fullmatch("[a-zA-Z0-9_-]{1,128}", event)
            or not re.fullmatch("v1=[a-f0-9]{64}", signature)
        ):
            return 401, {}
        expected = self._mac(f"{stamp}.{event}.".encode() + body)
        if not hmac.compare_digest(signature[3:], expected):
            return 401, {}
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            return 400, {}
        if not isinstance(data, dict):
            return 400, {}
        if data.get("type") == "verify" and data.get("challenge") == event:
            return 204, {"X-Lawra-Proof": self._mac(b"verify." + event.encode())}
        kind = "callback_query" if data.get("callbackQuery") is not None else "message"
        if data.get("type") != kind or data.get("updateId") != event:
            return 400, {}
        if event in self._done:
            return 204, {}
        if event in self._busy:
            return 503, {}
        self._busy.add(event)
        try:
            await self._bot.dispatch(data)
        except APIError as exc:
            return (410 if exc.status in (404, 409, 410) else 503), {}
        except Exception:  # noqa: BLE001 - request redelivery on handler failure
            return 503, {}
        finally:
            self._busy.remove(event)
        self._done[event] = None
        if len(self._done) > 2048:
            self._done.popitem(last=False)
        return 204, {}
