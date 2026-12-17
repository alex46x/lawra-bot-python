"""One v1 update and the actions that belong to that update."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

from .client import Client, ProtocolError
from .state import Conversation


def _validate(text: str, maximum: int = 2000, *, optional: bool = False) -> str:
    text = text.strip()
    if (not text and not optional) or len(text.encode("utf-16-le")) > maximum * 2:
        raise ValueError(f"Invalid text, maximum {maximum} UTF-16 units")
    return text


@dataclass(frozen=True)
class Button:
    text: str
    data: str | None = None
    url: str | None = None
    copy: str | None = None

    def payload(self) -> dict[str, str]:
        label = _validate(self.text, 40)
        if re.search(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", label):
            raise ValueError("Invalid button label")
        if sum(v is not None for v in (self.data, self.url, self.copy)) != 1:
            raise ValueError("Choose one button action")
        if self.url is not None:
            dest = urlsplit(self.url)
            if (
                dest.scheme != "https"
                or not dest.hostname
                or dest.username is not None
                or re.search(r"[\s\\]", self.url)
            ):
                raise ValueError("Use a valid HTTPS URL without credentials")
            return {"text": label, "url": _validate(self.url, 1024)}
        if self.copy is not None:
            return {"text": label, "copy": _validate(self.copy, 256)}
        if self.data is None or not self.data.strip() or len(self.data.encode()) > 64:
            raise ValueError("Button data must be 1 to 64 UTF-8 bytes")
        return {"text": label, "data": self.data}


Keyboard = Sequence[Sequence[Button]]


def pagination(page: int, pages: int, *, prefix: str = "page") -> list[Button]:
    """A one-based navigation row. Use @bot.callback() to handle prefix:number."""
    if not 1 <= page <= pages or not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", prefix) or pages > 10**9:
        raise ValueError("Choose a valid page and callback prefix")
    row = []
    if page > 1:
        row.append(Button("Previous", f"{prefix}:{page - 1}"))
    if page < pages:
        row.append(Button("Next", f"{prefix}:{page + 1}"))
    return row


Kind = Literal["photo", "audio", "video", "document", "voice"]


def _buttons(rows: Keyboard | None) -> dict[str, Any]:
    if rows is None:
        return {}
    if not 1 <= len(rows) <= 5 or any(not 1 <= len(row) <= 3 for row in rows):
        raise ValueError("Use 1 to 5 rows of 1 to 3 buttons")
    return {"buttons": [[button.payload() for button in row] for row in rows]}


@dataclass(frozen=True)
class File:
    file_id: str
    name: str
    size: int
    kind: str
    mime: str
    music: dict[str, Any] | None = field(default=None, repr=False)

    @classmethod
    def parse(cls, data: dict[str, Any]) -> File:
        return cls(
            data["fileId"],
            data["name"],
            data["size"],
            data["kind"],
            data["mime"],
            data.get("music"),
        )


@dataclass(repr=False)
class Message:
    client: Client
    chat_id: str
    update_id: str
    text: str
    created_at: str
    callback_data: str | None = None
    source_id: str | None = None
    files: tuple[File, ...] = ()
    _state: Conversation | None = field(default=None, init=False)

    @property
    def state(self) -> Conversation:
        if self._state is None:
            raise RuntimeError("Configure Bot(..., store=MemoryStore()) to use conversations")
        return self._state

    answered: bool = field(default=False, init=False)

    @classmethod
    def parse(cls, client: Client, data: dict[str, Any]) -> Message:
        try:
            cb = data.get("callbackQuery")
            if cb is not None and not (
                isinstance(cb["data"], str) and isinstance(cb["messageId"], str)
            ):
                raise ProtocolError("Invalid callback")
            if not all(
                isinstance(data[key], str) for key in ("chatId", "updateId", "text", "createdAt")
            ):
                raise ProtocolError("Invalid update fields")
            return cls(
                client,
                data["chatId"],
                data["updateId"],
                data["text"],
                data["createdAt"],
                cb["data"] if cb else None,
                cb["messageId"] if cb else None,
                tuple(File.parse(item) for item in data.get("files", [])),
            )
        except (TypeError, KeyError, AttributeError):
            raise ProtocolError("Invalid update") from None

    @property
    def args(self) -> str:
        parts = self.text.split(maxsplit=1)
        return (
            parts[1]
            if len(parts) == 2 and self.text.startswith("/") and self.callback_data is None
            else ""
        )

    async def _call(self, method: str, **data: Any) -> dict[str, Any]:
        result = await self.client._call(
            method, chatId=self.chat_id, updateId=self.update_id, **data
        )
        if not isinstance(result, dict):
            raise ProtocolError(f"Invalid {method} result")
        return result

    def _open(self) -> None:
        if self.answered:
            raise RuntimeError("Already answered this update. Use edit() to change a reply.")

    async def _finish(self, method: str, **data: Any) -> None:
        self._open()
        result = await self._call(method, **data)
        if result.get("updateId") != self.update_id:
            raise ProtocolError("Reply confirmation mismatch")
        self.answered = True

    async def action(
        self,
        action: Literal[
            "typing", "processing", "upload_photo", "upload_document", "record_voice"
        ] = "typing",
    ) -> None:
        self._open()
        await self._call("sendChatAction", action=action)

    @staticmethod
    def _options(
        buttons: Keyboard | None,
        parse_mode: Literal["Markdown"] | None,
        quote: bool,
        remove_keyboard: bool,
    ) -> dict[str, Any]:
        if buttons is not None and remove_keyboard:
            raise ValueError("Choose buttons or remove_keyboard")
        options = _buttons(buttons)
        if parse_mode is not None:
            if parse_mode != "Markdown":
                raise ValueError("Only Markdown is supported")
            options["parseMode"] = parse_mode
        if quote:
            options["quote"] = True
        if remove_keyboard:
            options["removeKeyboard"] = True
        return options

    async def reply(
        self,
        text: str,
        *,
        buttons: Keyboard | None = None,
        parse_mode: Literal["Markdown"] | None = None,
        quote: bool = False,
        remove_keyboard: bool = False,
    ) -> None:
        await self._finish(
            "sendMessage",
            text=_validate(text),
            **self._options(buttons, parse_mode, quote, remove_keyboard),
        )

    async def reply_many(
        self,
        texts: Sequence[str],
        *,
        buttons: Keyboard | None = None,
        parse_mode: Literal["Markdown"] | None = None,
        quote: bool = False,
        remove_keyboard: bool = False,
    ) -> None:
        """Send two to five bubbles atomically. Buttons belong to the last bubble."""
        if isinstance(texts, str) or not 2 <= len(texts) <= 5:
            raise ValueError("Provide 2 to 5 messages")
        await self._finish(
            "sendMessages",
            texts=[_validate(t) for t in texts],
            **self._options(buttons, parse_mode, quote, remove_keyboard),
        )

    async def ack(self) -> None:
        await self._finish("ack")

    async def edit(
        self,
        text: str,
        *,
        buttons: Keyboard | None = None,
        remove_keyboard: bool = False,
        parse_mode: Literal["Markdown"] | None = None,
    ) -> None:
        await self._call(
            "editMessageText",
            text=_validate(text),
            **self._options(buttons, parse_mode, False, remove_keyboard),
        )

    async def delete(self) -> None:
        await self._call("deleteMessage")

    async def upload(self, name: str, data: bytes, *, voice: bool = False) -> File:
        """Reserve and PUT once. Keep the returned file ID to retry a final send."""
        self._open()
        if len(data) < 8 or "/" in name or "\\" in name:
            raise ValueError("Provide a file name and at least 8 bytes")
        res = await self._call("prepareUpload", name=name, size=len(data), voice=voice)
        file = File.parse(res["file"])
        headers = res["headers"]
        if (
            file.size != len(data)
            or headers.get("Content-Type") != file.mime
            or headers.get("If-None-Match") != "*"
        ):
            raise ProtocolError("Upload reservation mismatch")
        await self.client._transfer("PUT", res["url"], data=data, mime=file.mime)
        return file

    async def download(self, file: File, *, max_bytes: int = 16 * 1024**2) -> bytes:
        if file.size > max_bytes or file.size <= 0:
            raise ValueError("Invalid file size or download limit exceeded")
        info = await self._call("getFile", fileId=file.file_id)
        data = await self.client._transfer("GET", info["url"], limit=file.size)
        if len(data) != file.size:
            raise ProtocolError("Downloaded size mismatch")
        return data

    async def reply_media(
        self,
        kind: Kind,
        file_id: str,
        *,
        caption: str = "",
        buttons: Keyboard | None = None,
        thumbnail_id: str | None = None,
    ) -> None:
        methods = {
            "photo": "sendPhoto",
            "video": "sendVideo",
            "audio": "sendAudio",
            "voice": "sendVoice",
            "document": "sendDocument",
        }
        if kind not in methods or (thumbnail_id is not None and kind != "audio"):
            raise ValueError("Unsupported media or thumbnail type")
        options = _buttons(buttons)
        if thumbnail_id is not None:
            options["thumbnailFileId"] = thumbnail_id
        await self._finish(
            methods[kind], fileId=file_id, caption=_validate(caption, optional=True), **options
        )

    async def reply_album(
        self, file_ids: Sequence[str], *, caption: str = "", buttons: Keyboard | None = None
    ) -> None:
        if (
            isinstance(file_ids, str)
            or not 2 <= len(file_ids) <= 4
            or len(set(file_ids)) != len(file_ids)
        ):
            raise ValueError("Use 2 to 4 distinct photo IDs")
        await self._finish(
            "sendMediaGroup",
            fileIds=list(file_ids),
            caption=_validate(caption, optional=True),
            **_buttons(buttons),
        )
