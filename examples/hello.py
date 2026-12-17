"""Run with python examples/hello.py. Set LAWRA_BOT_TOKEN in the process environment."""

import os

from lawra import Bot, Button, Message

bot = Bot(os.environ["LAWRA_BOT_TOKEN"])


@bot.command("start")
async def start(message: Message) -> None:
    await message.reply("স্বাগতম! কী জানতে চাও?", buttons=[[Button("Help", "help")]])


@bot.callback("help")
@bot.command("help")
async def help_menu(message: Message) -> None:
    await message.reply("Try /hello followed by your name.")


@bot.command("hello")
async def greet(message: Message) -> None:
    await message.reply(f"Hello, {message.args[:100] or 'friend'}!")


@bot.message()
async def other(message: Message) -> None:
    if message.files:
        await message.reply(f"Received {len(message.files)} file(s).")
    else:
        await message.reply("Try /help.")


if __name__ == "__main__":
    bot.run()
