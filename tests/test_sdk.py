import asyncio
import hashlib
import hmac
import json
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from lawra import APIError, Bot, Button, File, Message, NetworkError, ProtocolError, Webhook

TOKEN = "lb_" + "a" * 43
KEY = "wh_" + "c" * 64
TURN = dict(updateId="a" * 64, chatId="b" * 64, text="/start", createdAt="2026-12-10T00:00:00Z")
URL = "https://test.r2.cloudflarestorage.com/temp?sig=secret"


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.batch = [TURN]
        self.fail = 0
        self.bot = Bot(TOKEN, transport=httpx.MockTransport(self.respond))
        self.addAsyncCleanup(self.bot.close)

    def respond(self, req):
        if req.url.host != "www.lawra.site":
            self.assertNotIn("authorization", req.headers)
            self.calls.append((req.method, req))
            return httpx.Response(200, content=b"abcdefgh")
        self.assertEqual(req.method, "POST")
        self.assertEqual(req.headers["authorization"], "Bearer " + TOKEN)
        method = req.url.path.split("/")[-1]
        body = json.loads(req.content)
        self.calls.append((method, body))
        self.assertTrue(req.url.path.startswith("/api/bot/v1/"))
        if self.fail:
            return httpx.Response(
                self.fail, headers={"Retry-After": "17", "Location": URL}, text=TOKEN
            )
        result = {"updateId": body.get("updateId", TURN["updateId"])}
        if method == "sendNotification":
            result = {"id": "n"}
        if method == "verifyLaunch":
            result = {"chatId": TURN["chatId"]}
        if method == "getMe":
            result = {"username": "testbot"}
        if method == "getUpdates":
            result = self.batch
        if method == "prepareUpload":
            result = {
                "file": dict(fileId="f", kind="photo", mime="image/png", name="a.png", size=8),
                "headers": {"If-None-Match": "*", "Content-Type": "image/png"},
                "url": URL,
            }
        if method == "getFile":
            result = {"url": URL}
        return httpx.Response(200, json={"ok": True, "result": result})

    def msg(self):
        return Message.parse(self.bot, TURN)

    async def test_rich_replies(self):
        message = self.msg()
        await message.action()
        self.assertFalse(message.answered)
        for invalid in [
            Button("link", url="http://example.org"),
            Button("copy", "data", copy="abc"),
            Button("bad"),
        ]:
            with self.assertRaises(ValueError):
                invalid.payload()
        for texts in [["one"], ["a"] * 6, ["a", " "]]:
            with self.assertRaises(ValueError):
                await message.reply_many(texts)
        await message.reply_many(
            ["**A**", "B"],
            parse_mode="Markdown",
            quote=True,
            buttons=[[Button("Site", url="https://example.org"), Button("Copy", copy="abc")]],
        )
        self.assertEqual(self.calls[-1][0], "sendMessages")
        self.assertEqual(self.calls[-1][1]["buttons"][0][1], {"text": "Copy", "copy": "abc"})
        self.assertTrue(self.calls[-1][1]["quote"])
        with self.assertRaises(RuntimeError):
            await message.action()
        await message.edit("New", remove_keyboard=True)
        self.assertTrue(self.calls[-1][1]["removeKeyboard"])

    async def test_framework(self):
        import tempfile

        from lawra import MemoryStore, RedisStore, Router, SQLiteStore, filters

        redis = AsyncMock()
        cache = {}
        redis.get.side_effect = cache.get
        redis.set.side_effect = lambda k, v, ex: cache.update({k: v})
        redis.delete.side_effect = lambda k: cache.pop(k, None)
        with tempfile.TemporaryDirectory() as path:
            for store in (SQLiteStore(path + "/bot.db"), MemoryStore(), RedisStore(redis)):
                async with Bot(
                    TOKEN, store=store, transport=httpx.MockTransport(self.respond)
                ) as bot:
                    router = Router()
                    trace = []

                    @bot.middleware
                    async def guard(m, next_handler):
                        trace.append(m.chat_id)
                        await next_handler(m)

                    @router.command("start")
                    async def start(m):
                        await m.state.set("name", course="CSE")
                        await m.reply("Name?")

                    @router.step("name")
                    async def finish(m):
                        await m.reply(m.text + " " + m.state.data["course"])
                        await m.state.clear()

                    @router.message(filters.regex("^Sam"))
                    async def hello(m):
                        await m.reply("fallback")

                    bot.include(router)
                    with self.assertRaises(ValueError):
                        bot.include(router)
                    await bot.dispatch(TURN)
                    for chat, expected in [
                        ("other", "fallback"),
                        (TURN["chatId"], "Sam CSE"),
                        (TURN["chatId"], "fallback"),
                    ]:
                        await bot.dispatch(dict(TURN, chatId=chat, text="Sam"))
                        self.assertEqual(self.calls[-1][1]["text"], expected)
                    self.assertEqual(len(trace), 4)
        redis.set.assert_awaited_once()
        redis.delete.assert_awaited_once()

    async def test_permissions(self):
        from datetime import datetime, timezone

        when = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(
            await self.bot.notify("Reminder", key="r", schedule=when, topic="reminders"), "n"
        )
        self.assertEqual(self.calls[-1][1]["schedule"], "2030-01-01T00:00:00.000Z")
        self.assertEqual(await self.bot.verify_launch("a" * 43), TURN["chatId"])
        with self.assertRaises(ValueError):
            await self.bot.notify("Reminder", key="r", schedule=when.replace(tzinfo=None))
        self.fail = 403
        with self.assertRaises(APIError):
            await self.bot.notify("Reminder", key="r")

    async def test_pagination_and_serialization(self):
        from lawra import MemoryStore, filters, pagination

        self.assertEqual(pagination(1, 2), [Button("Next", "page:2")])
        self.assertEqual(pagination(2, 2), [Button("Previous", "page:1")])
        self.assertTrue(filters.all_of(filters.text, filters.regex("start"))(self.msg()))
        with self.assertRaises(ValueError):
            pagination(0, 2)
        async with Bot(
            TOKEN, store=MemoryStore(), transport=httpx.MockTransport(self.respond)
        ) as bot:

            @bot.command("start")
            async def slow(m):
                value = int(m.state.data.get("value", 0)) + 1
                await asyncio.sleep(0)
                await m.state.set("n", value=str(value))
                await m.reply(str(value))

            await asyncio.gather(bot.dispatch(TURN), bot.dispatch(dict(TURN, updateId="b" * 64)))
            self.assertEqual([body["text"] for _, body in self.calls], ["1", "2"])

    async def test_token_and_origin(self):
        for url in ("http://example.com", "https://user@example.com", "https://example.com/other"):
            with self.assertRaises(ValueError):
                Bot(TOKEN, base_url=url)
        with self.assertRaises(ValueError):
            Bot("ld_" + "x" * 43)
        self.assertEqual((await self.bot.get_me())["username"], "testbot")
        with self.assertRaises(ValueError):
            await self.bot.get_updates(26)

    async def test_commands_and_callbacks(self):
        @self.bot.command("start")
        async def start(m):
            await m.reply(m.args, buttons=[[Button("Start", "go")]])

        @self.bot.callback("go")
        async def go(m):
            await m.reply("callback")

        @self.bot.message()
        async def fallback(m):
            await m.reply("fallback")

        self.batch = [
            dict(TURN, text="/start world"),
            dict(TURN, callbackQuery={"data": "go", "messageId": "original"}),
            dict(TURN, text="normal"),
        ]
        self.assertEqual(await self.bot.poll_once(), 3)
        self.assertEqual([x[1]["text"] for x in self.calls[1:]], ["world", "callback", "fallback"])
        self.assertEqual(self.calls[1][1]["buttons"], [[{"text": "Start", "data": "go"}]])
        self.assertEqual(self.calls[2][1]["updateId"], TURN["updateId"])

    async def test_ack_and_one_reply(self):
        await self.bot.dispatch(TURN)
        self.assertEqual(self.calls[0][0], "ack")
        m = self.msg()
        await m.reply("hello")
        with self.assertRaises(RuntimeError):
            await m.ack()
        await m.edit("edit")
        await m.delete()
        self.assertEqual(
            [x[0] for x in self.calls], ["ack", "sendMessage", "editMessageText", "deleteMessage"]
        )

    async def test_validation(self):
        with self.assertRaises(ValueError):
            await self.msg().reply("😊" * 1001)
        for rows in ([], [[]], [[Button("x", "😃" * 17)]], [[Button("test", "ok")] * 4]):
            with self.assertRaises(ValueError):
                await self.msg().reply("test", buttons=rows)
        with self.assertRaises(ValueError):
            await self.msg().reply_album(["a", "a"])
        self.assertFalse(self.calls)

    async def test_failures_and_redirects(self):
        for self.fail in (302, 401, 403, 409, 429, 503):
            with self.assertRaises(APIError) as error:
                await self.bot.get_me()
            self.assertEqual(error.exception.status, self.fail)
            self.assertEqual(error.exception.retry_after, 17)
            self.assertNotIn(TOKEN, str(error.exception))
        self.assertEqual(len(self.calls), 6)

    async def test_bad_response(self):
        async with Bot(
            TOKEN, transport=httpx.MockTransport(lambda r: httpx.Response(200, text="html"))
        ) as bot:
            with self.assertRaises(ProtocolError):
                await bot.get_me()

        def broken(_):
            raise httpx.ReadTimeout(TOKEN)

        async with Bot(TOKEN, transport=httpx.MockTransport(broken)) as bot:
            with self.assertRaises(NetworkError) as error:
                await bot.get_me()
            self.assertNotIn(TOKEN, str(error.exception))

    async def test_handler_failure_not_acked(self):
        @self.bot.message()
        async def bad(m):
            raise RuntimeError("private text")

        with self.assertLogs("lawra") as log:
            await self.bot.poll_once()
        self.assertNotIn("private text", str(log.output))
        self.assertEqual(len(self.calls), 1)

    async def test_polling_backoff_and_stop(self):
        for self.fail in (401, 409):
            with self.assertRaises(APIError):
                await self.bot.start()
        self.batch = []
        for self.fail, seconds in [(429, 17), (503, 17), (0, 10)]:
            with patch(
                "lawra.bot.asyncio.sleep", new=AsyncMock(side_effect=asyncio.CancelledError)
            ) as sleep:
                with self.assertRaises(asyncio.CancelledError):
                    await self.bot.start()
                sleep.assert_awaited_once_with(seconds)
        with self.assertRaises(ValueError):
            await self.bot.start(interval=1)

    async def test_upload_download(self):
        m = self.msg()
        file = await m.upload("a.png", b"abcdefgh")
        req = self.calls[1][1]
        self.assertEqual(req.headers["if-none-match"], "*")
        self.assertEqual(req.headers["content-length"], "8")
        self.assertEqual(await m.download(file), b"abcdefgh")
        with self.assertRaises(ValueError):
            await m.download(file, max_bytes=4)
        with self.assertRaises(ProtocolError):
            await m.download(File("f", "x", 2, "photo", "image/png"))
        with self.assertRaises(ProtocolError):
            await self.bot._transfer("GET", "https://example.org/download")

    async def test_send_media(self):
        for kind in ("photo", "video", "voice", "document", "audio"):
            await self.msg().reply_media(
                kind, "file", caption="Hello", thumbnail_id="t" if kind == "audio" else None
            )
            self.assertEqual(self.calls[-1][0], "send" + kind.title())
        self.assertEqual(self.calls[-1][1]["thumbnailFileId"], "t")
        await self.msg().reply_album(["1", "2"])
        self.assertEqual(self.calls[-1][0], "sendMediaGroup")

    def sign(self, data, age=0):
        stamp = str(int(time.time()) - age)
        event = TURN["updateId"]
        body = json.dumps(data).encode()
        mac = hmac.new(
            KEY.encode(), f"{stamp}.{event}.".encode() + body, hashlib.sha256
        ).hexdigest()
        return {"X-Lawra-Time": stamp, "X-Lawra-Id": event, "X-Lawra-Signature": "v1=" + mac}, body

    async def test_challenge(self):
        hook = Webhook(self.bot, KEY)
        event = TURN["updateId"]
        code, headers = await hook.handle(*self.sign(dict(type="verify", challenge=event)))
        self.assertEqual(code, 204)
        self.assertEqual(
            headers["X-Lawra-Proof"],
            hmac.new(KEY.encode(), ("verify." + event).encode(), hashlib.sha256).hexdigest(),
        )
        self.assertFalse(self.calls)

    async def test_signature_expiry_replay(self):
        hook = Webhook(self.bot, KEY)
        payload = dict(TURN, type="message")
        headers, body = self.sign(payload)
        self.assertEqual((await hook.handle(headers, body + b" "))[0], 401)
        self.assertEqual((await hook.handle(*self.sign(payload, 310)))[0], 401)
        self.assertEqual((await hook.handle(*self.sign(dict(payload, updateId="wrong"))))[0], 400)
        self.assertFalse(self.calls)
        self.fail = 503
        self.assertEqual((await hook.handle(headers, body))[0], 503)
        self.fail = 0
        for _ in range(2):
            self.assertEqual((await hook.handle(headers, body))[0], 204)
        self.assertEqual(len(self.calls), 2)
