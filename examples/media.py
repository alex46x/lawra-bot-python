"""Reply with a file selected by the operator. Requires Lawra media to be enabled."""

import asyncio
import os
from pathlib import Path

from lawra import Bot, Message

bot = Bot(os.environ["LAWRA_BOT_TOKEN"])


@bot.command("start")
async def start(message: Message) -> None:
    await message.reply("Send /guide for the PDF.")


@bot.command("guide")
async def guide(message: Message) -> None:
    path = Path(os.environ["GUIDE_PDF"])
    data = await asyncio.to_thread(path.read_bytes)
    file = await message.upload("guide.pdf", data)
    await message.reply_media("document", file.file_id, caption="Your guide")


if __name__ == "__main__":
    bot.run()
