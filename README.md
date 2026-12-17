# Lawra Bot for Python

Build a bot that replies to direct messages on [Lawra](https://www.lawra.site) using the official async Python SDK for Bot API v1. Register commands, handle button taps and send files. Run your code on your own computer or server.

[Installation](#installation) · [Python API](#python-api) · [Examples](https://github.com/alex46x/lawra-bot-python/tree/main/examples) · [MIT license](https://github.com/alex46x/lawra-bot-python/blob/main/LICENSE)

## Upgrading from 0.1.0

Existing command, callback, text and media handlers work unchanged. Upgrade with `python -m pip install --upgrade lawra-bot`. The 1.x series preserves documented public calls. Server quotas and pilot permissions can change independently.

## Installation

Use Python 3.10 or later. In a virtual environment, install the `lawra-bot` distribution and import it as `lawra`.

```sh
python -m pip install lawra-bot
python -c "from lawra import Bot, Button"
```

## Run your first bot

Create a workspace and a bot in [LawraDev](https://www.lawra.site/lawradev). Save your workspace recovery key separately. The program only needs the **bot token**.

Save this as `bot.py`.

```python
import os
from lawra import Bot, Button, Message

bot = Bot(os.environ["LAWRA_BOT_TOKEN"])


@bot.command("start")
async def start(message: Message) -> None:
    await message.reply("Welcome!", buttons=[[Button("Help", "help")]])


@bot.callback("help")
@bot.command("help")
async def help_menu(message: Message) -> None:
    await message.reply("Send /start to see the menu.")


@bot.message()
async def fallback(message: Message) -> None:
    await message.reply("Try /help.")


if __name__ == "__main__":
    bot.run()
```

Set `LAWRA_BOT_TOKEN` in your hosting service's secret settings. To run locally, use one of these prompts to keep the token out of your command history.

**Windows PowerShell**

```powershell
$env:LAWRA_BOT_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Bot token' -AsSecureString)).Password
python bot.py
Remove-Item Env:LAWRA_BOT_TOKEN
```

**Linux or macOS with Bash**

```bash
read -rsp "Bot token: " LAWRA_BOT_TOKEN
export LAWRA_BOT_TOKEN
python bot.py
unset LAWRA_BOT_TOKEN
```

In LawraDev, open the bot's **Test chat**, press **Start** and tap **Help**. Allow up to a minute for an idle worker to poll. Press Ctrl+C to stop polling.

Keep one polling process running per token. Pending bots are available to their owners for testing. Request admin approval before making yours public. Bots can reply to users in direct chats only. They cannot join rooms. Scheduled inbox notices require separate approval and subscription.

## Conversations and routing

See [the course example](https://github.com/alex46x/lawra-bot-python/blob/main/examples/conversation.py). Register handlers on a `Router()`, then call `bot.include(router)`. Commands take priority over the current `@bot.step("course")`, followed by the first matching `@bot.message(filters.photo)` or `filters.regex(...)` and finally the default message handler. Callbacks have separate routes. Middleware registered with `@bot.middleware` receives the message and an async next handler. Call `await next_handler(message)` or reply or acknowledge directly.

Pass `store=MemoryStore()`, `SQLiteStore("bot.sqlite")` or `RedisStore(async_client)` to Bot. State is scoped to the token and chat. Call `await m.state.set("course", ttl=300, topic="math")`, read `m.state.data` and call `await m.state.clear()` on completion or cancellation. TTL defaults to 15 minutes. Expiry prevents reads. Memory and SQLite cleanup is lazy. Keep data minimal and protect local files. Token rotation resets the namespace. Stateful dispatch serializes each chat within one bot instance. Coordinate multiple workers and deduplicate side effects before advancing state.

## Interactive replies

```python
from lawra import pagination


@bot.command("topics")
async def topics(m: Message) -> None:
    await m.action("typing")
    await m.reply_many(
        ["**Course guide**", "Page 1 of 3"],
        parse_mode="Markdown",
        quote=True,
        buttons=[pagination(1, 3)],
    )


@bot.callback()
async def change_page(m: Message) -> None:
    value = m.callback_data or ""
    if value not in {"page:1", "page:2", "page:3"}:
        await m.ack()
        return
    page = int(value.split(":")[1])
    await m.reply(f"Page {page} of 3", buttons=[pagination(page, 3)])
```

Register these handlers before calling `bot.run()`. The web client supports a flat Markdown subset with bold, italic, underline, strikethrough, code, fenced code, quotes, spoilers and HTTPS links. Plain text is the default. Use `filters.all_of` and `filters.any_of` to combine predicates.

## Python API

| Call | Behavior |
| --- | --- |
| `Bot(token, base_url=..., timeout=15)` | Uses https://www.lawra.site by default. Use a separate local token for http://127.0.0.1:3188. Only set a custom origin you trust with your token. |
| `await bot.get_me()` | Profile dictionary including username and review status |
| `await bot.get_updates(limit=10)` | 1–25 unanswered raw updates. Call `await bot.dispatch(update)` to route one. |
| `await bot.poll_once()` | Process one batch and return number fetched. Custom loops must wait at least five seconds. |
| `await bot.start()` | Long-running polling inside an existing event loop. Use `async with bot` and cancel the task for shutdown. |
| `@bot.command("hello")` | Exact slash command. Read the remainder in `m.args`. Add shortcuts separately in LawraDev. |
| `@bot.callback("value")` | Match callback data. Use `@bot.callback()` as fallback. Labels never trigger commands. |
| `@bot.message()` | Ordinary text, unmatched commands and incoming attachments |
| `await m.reply(text, buttons=...)` | One atomic response per incoming update. Use `reply_many` for multiple text bubbles. Up to 2,000 UTF-16 units, 5 rows of 3 buttons, labels up to 40 units, data up to 64 UTF-8 bytes. |
| `await m.reply_many(["**Welcome**", "Choose a topic"], parse_mode="Markdown", quote=True)` | 2–5 text bubbles, one quota unit each. Quote the incoming message on the first bubble. Edit the last bubble or delete the batch. |
| `Button("Docs", url="https://example.org")`, `Button("Copy", copy="123")` | HTTPS and copy actions run locally. Use `buttons=` on the reply or edit. Use `remove_keyboard=True` to clear the keyboard. |
| `await m.action("typing")` | Show typing, processing, upload_photo, upload_document or record_voice for up to eight seconds. Still reply or acknowledge the update. |
| `await m.ack()` | Mark handled without replying. Events with no matching handler are automatically acknowledged. |
| `await m.edit(text)`, `await m.delete()` | Change or remove this update's existing bot reply |
| `await m.download(m.files[0], max_bytes=...)` | Download bounded bytes. Default cap 16 MiB. Treat media and names as untrusted input. |
| `await m.upload(name, data, voice=False)` | Reserve and upload bytes once, returning a File with a file_id |
| `await m.reply_media(kind, file_id, caption=..., buttons=...)` | photo, video, audio, voice or document. Use voice=True for voice uploads. Audio supports thumbnail_id from a separate photo upload. |
| `await m.reply_album(file_ids)` | 2–4 distinct uploaded photo IDs from this turn |

Message fields include `text`, `args`, `files`, `callback_data`, `source_id`, `created_at`, `chat_id` and `update_id`. Use an explicit reply or ack in every matching handler. Each intentional button tap has its own update ID. Unhandled failures may redeliver. Make external side effects idempotent using a durable record keyed by bot and update ID. Save file IDs and reuse the exact reply on retry. A timeout can mean the first request succeeded.

Use [the media example](https://github.com/alex46x/lawra-bot-python/blob/main/examples/media.py) with GUIDE_PDF set to a local file. Media needs enabled private storage on Lawra and available bot quota. The SDK does not require R2 keys. HTTPX request logging can include signed storage URLs. Keep it disabled and do not log incoming messages or webhook bodies.

## Opt-in inbox and Mini Apps

An admin must enable notifications. Users subscribe by topic in Bot Info. Call `await bot.notify("Class moved to 302", key="class-101-20261218")` to reach subscribers. The topics are `announcements` (default), `daily` and `reminders`. Pass `chat_id=m.chat_id` for an individual reminder and a timezone-aware `schedule=` up to seven days ahead. Use the same key and payload on retries. Each message appears for up to 24 hours when the chat opens or refreshes. Plan for ten notices per bot per UTC day. The daily topic does not repeat automatically. Schedule each occurrence separately.

Mini Apps need separate admin approval on the bot's verified webhook host. On each user-approved launch the sandboxed frame receives a one-time ticket in the URL fragment `#lawra=...`. Send it over HTTPS to your own server and call `chat_id = await bot.verify_launch(ticket)` there within 60 seconds. Keep bot credentials on the server. The frame has an opaque origin. Avoid cookie authentication and never trust the origin alone. Never log the ticket or relay it to third parties.

## Webhook pilot

Use either polling or a verified webhook. The operator must allow the HTTPS host. Install `fastapi` and `uvicorn` in the example environment, set LAWRA_BOT_TOKEN and LAWRA_SIGNING_KEY, then run `python -m uvicorn webhook:app` from the repository's examples directory behind your HTTPS proxy. Configure the /lawra endpoint in LawraDev and verify it. [This example](https://github.com/alex46x/lawra-bot-python/blob/main/examples/webhook.py) reuses the polling handlers.

For other frameworks pass raw bytes and headers to `await Webhook(bot, key).handle(headers, body)`. Create one receiver per bot at startup. Return its status and headers unchanged. The receiver verifies HMAC, handles the proof challenge and remembers the last 2,048 successes per process. Server retries depend on the operator's scheduler. Durable deduplication across workers and restarts belongs to your application.

## Troubleshooting and development

- 401 means check the bot token and its status. A workspace recovery key will not authenticate.
- 403 on media can mean storage is disabled. A 409 on polling means disconnect the webhook first.
- Polling backs off for 429, 5xx and network errors. Handle APIError, NetworkError and ProtocolError in custom integrations.
- Use `python -m pip install -e ".[dev]"`, `python -m unittest discover -s tests -v` and `python -m build`. Tests use fake tokens and HTTP fixtures.

Read [architecture and roadmap](https://github.com/alex46x/lawra-bot-python/blob/main/ARCHITECTURE.md) and [release checklist](https://github.com/alex46x/lawra-bot-python/blob/main/RELEASE.md).
