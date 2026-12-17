"""The Lawra v1 wire protocol. Only API requests carry bot credentials."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal, TypeVar
from urllib.parse import urlsplit

import httpx


class LawraError(Exception):
    """Base class for SDK transport and protocol errors."""


class APIError(LawraError):
    def __init__(self, method: str, status: int, retry_after: int = 0):
        self.status = status
        self.retry_after = retry_after
        super().__init__(f"{method} failed (HTTP {status})")


class NetworkError(LawraError):
    """Delivery outcome may be unknown. Do not blindly repeat external effects."""


class ProtocolError(LawraError):
    """Unexpected response from a Lawra server."""


T = TypeVar("T", bound="Client")


class Client:
    def __init__(
        self,
        token: str,
        *,
        base_url: str = "https://www.lawra.site",
        timeout: float = 15,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        if not re.fullmatch(r"lb_[A-Za-z0-9_-]{43}", token):
            raise ValueError("Use the Lawra bot token from LawraDev")
        origin = urlsplit(base_url)
        if (
            not origin.hostname
            or origin.username is not None
            or origin.query
            or origin.fragment
            or origin.path not in ("", "/")
            or "\\" in base_url
            or (
                origin.scheme != "https"
                and not (
                    origin.scheme == "http" and origin.hostname in ("127.0.0.1", "localhost", "::1")
                )
            )
        ):
            raise ValueError("Use an HTTPS origin or a local development server")
        self._url = base_url.rstrip("/") + "/api/bot/v1/"
        self._token = token
        self._http = httpx.AsyncClient(
            timeout=timeout, transport=transport, follow_redirects=False, trust_env=False
        )

    async def __aenter__(self: T) -> T:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, **payload: Any) -> Any:
        try:
            r = await self._http.post(
                self._url + method, json=payload, headers={"Authorization": "Bearer " + self._token}
            )
        except httpx.HTTPError:
            raise NetworkError(f"{method} connection failed") from None
        if r.status_code != 200:
            delay = r.headers.get("Retry-After", "")
            raise APIError(
                method, r.status_code, int(delay) if re.fullmatch("[0-9]{1,8}", delay) else 0
            )
        try:
            body = r.json()
        except ValueError:
            raise ProtocolError(f"{method} returned invalid JSON") from None
        if not isinstance(body, dict) or body.get("ok") is not True or "result" not in body:
            raise ProtocolError(f"Invalid {method} response")
        return body["result"]

    async def notify(
        self,
        text: str,
        *,
        key: str,
        topic: Literal["announcements", "reminders", "daily"] = "announcements",
        chat_id: str | None = None,
        schedule: datetime | None = None,
    ) -> str:
        """Deliver a scheduled or immediate inbox notice to opted-in chats. Reuse key on retries."""
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key)
            or not text.strip()
            or len(text.encode("utf-16-le")) > 2000
        ):
            raise ValueError("Use a unique key and at most 1000 UTF-16 units")
        data: dict[str, Any] = {"text": text, "key": key, "topic": topic}
        if chat_id is not None:
            data["chatId"] = chat_id
        if schedule is not None:
            if schedule.utcoffset() is None:
                raise ValueError("Provide a timezone-aware datetime")
            data["schedule"] = (
                schedule.astimezone(timezone.utc)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z")
            )
        result = await self._call("sendNotification", **data)
        if not isinstance(result, dict) or not isinstance(result.get("id"), str):
            raise ProtocolError("Invalid notice confirmation")
        return str(result["id"])

    async def verify_launch(self, ticket: str) -> str:
        """Redeem a one-time Mini App ticket on the developer server."""
        if not re.fullmatch(r"[\w-]{43}", ticket, re.ASCII):
            raise ValueError("Invalid launch ticket")
        result = await self._call("verifyLaunch", token=ticket)
        if not isinstance(result, dict) or not isinstance(result.get("chatId"), str):
            raise ProtocolError("Invalid launch response")
        return str(result["chatId"])

    async def get_me(self) -> dict[str, Any]:
        profile = await self._call("getMe")
        if not isinstance(profile, dict) or not isinstance(profile.get("username"), str):
            raise ProtocolError("Invalid bot profile")
        return profile

    async def get_updates(self, limit: int = 10) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 25:
            raise ValueError("limit must be between 1 and 25")
        batch = await self._call("getUpdates", limit=limit)
        if not isinstance(batch, list) or not all(isinstance(item, dict) for item in batch):
            raise ProtocolError("Invalid update batch")
        return batch

    async def _transfer(
        self,
        method: Literal["GET", "PUT"],
        url: str,
        *,
        data: bytes | None = None,
        mime: str = "",
        limit: int = 0,
    ) -> bytes:
        # Only accept HTTPS storage URLs from the API. Never reuse API headers.
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or not parts.hostname.endswith(".r2.cloudflarestorage.com")
            or parts.port not in (None, 443)
            or "\\" in url
        ):
            raise ProtocolError("Invalid signed R2 URL")
        headers = {"Accept-Encoding": "identity"}
        if method == "PUT":
            headers.update({"Content-Type": mime, "If-None-Match": "*"})
        try:
            async with self._http.stream(method, url, content=data, headers=headers) as r:
                if not r.is_success:
                    raise APIError("storage", r.status_code)
                if method == "PUT":
                    return b""
                result = bytearray()
                async for chunk in r.aiter_bytes():
                    if len(result) + len(chunk) > limit:
                        raise ProtocolError("File exceeds download limit")
                    result.extend(chunk)
                return bytes(result)
        except httpx.HTTPError:
            raise NetworkError("Storage transfer failed") from None
