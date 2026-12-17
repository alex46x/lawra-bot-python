# Lawra Bot for Python

[MIT licensed](LICENSE) · Local developer preview

Async Python client for developer-hosted Lawra bots. Alpha, targeting Bot API v1. Requires Python 3.10 or later. This is a source checkout. Do not assume a package with a similar name on PyPI belongs to this project.

## Run a bot in five minutes

1. Open [LawraDev](https://www.lawra.site/lawradev), create a workspace and a bot. Store the recovery key separately. Use the bot token for this process. A pending bot is available for owner testing.
2. Install from this repository in PowerShell. The prompt keeps the token out of command history.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
$env:LAWRA_BOT_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Bot token' -AsSecureString)).Password
.\.venv\Scripts\python.exe examples\hello.py
```

3. Open the bot's Test chat and press Start. Tap Help and try `/hello Riya`. Allow up to a minute for an idle worker to poll. Stop with Ctrl+C, then run `Remove-Item Env:LAWRA_BOT_TOKEN` in that shell.
4. For a public launch, request admin approval and host the worker on a machine you control. Keep one polling instance per token. Closing your laptop stops a local worker. A bot has no room or broadcast access.

```python
import os
from lawra import Bot, Button, Message

bot = Bot(os.environ["LAWRA_BOT_TOKEN"])

@bot.command("start")
async def start(m: Message):
    await m.reply("Choose a topic", buttons=[[Button("Python", "topic:python")]])

@bot.callback("topic:python")
async def python_topic(m: Message):
    await m.reply("Try /help for instructions.")

@bot.message()
async def fallback(m: Message):
    await m.reply("Send /start to see the menu.")

bot.run()
```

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
| `await m.reply(text, buttons=...)` | One reply per incoming update. Up to 2,000 UTF-16 units, 5 rows of 3 buttons, labels up to 40 units, data up to 64 UTF-8 bytes. |
| `await m.ack()` | Mark handled without replying. Events with no matching handler are automatically acknowledged. |
| `await m.edit(text)`, `await m.delete()` | Change or remove this update's existing bot reply |
| `await m.download(m.files[0], max_bytes=...)` | Download bounded bytes. Default cap 16 MiB. Treat media and names as untrusted input. |
| `await m.upload(name, data, voice=False)` | Reserve and upload bytes once, returning a File with a file_id |
| `await m.reply_media(kind, file_id, caption=..., buttons=...)` | photo, video, audio, voice or document. Use voice=True for voice uploads. Audio supports thumbnail_id from a separate photo upload. |
| `await m.reply_album(file_ids)` | 2–4 distinct uploaded photo IDs from this turn |

Message fields include `text`, `args`, `files`, `callback_data`, `source_id`, `created_at`, `chat_id` and `update_id`. Use an explicit reply or ack in every matching handler. Each intentional button tap has its own update ID. Unhandled failures may redeliver. Make external side effects idempotent using a durable record keyed by bot and update ID. Save file IDs and reuse the exact reply on retry. A timeout can mean the first request succeeded.

Use [the media example](examples/media.py) with GUIDE_PDF set to a local file. Media needs enabled private storage on Lawra and available bot quota. The SDK does not require R2 keys. HTTPX request logging can include signed storage URLs. Keep it disabled and do not log incoming messages or webhook bodies.

## Webhook pilot

Use either polling or a verified webhook. The operator must allow the HTTPS host. Install `fastapi` and `uvicorn` in the example environment, set LAWRA_BOT_TOKEN and LAWRA_SIGNING_KEY, then run `python -m uvicorn webhook:app` inside examples behind your HTTPS proxy. Configure the /lawra endpoint in LawraDev and verify it. [This example](examples/webhook.py) reuses the polling handlers.

For other frameworks pass raw bytes and headers to `await Webhook(bot, key).handle(headers, body)`. Create one receiver per bot at startup. Return its status and headers unchanged. The receiver verifies HMAC, handles the proof challenge and remembers the last 2,048 successes per process. Server retries depend on the operator's scheduler. Durable deduplication across workers and restarts belongs to your application.

## Troubleshooting and development

- 401 means check the bot token and its status. A workspace recovery key will not authenticate.
- 403 on media can mean storage is disabled. A 409 on polling means disconnect the webhook first.
- Polling backs off for 429, 5xx and network errors. Handle APIError, NetworkError and ProtocolError in custom integrations.
- Use `python -m pip install -e ".[dev]"`, `python -m unittest discover -s tests -v` and `python -m build`. Tests use fake tokens and HTTP fixtures.

Read [architecture and roadmap](ARCHITECTURE.md) and [release checklist](RELEASE.md).
