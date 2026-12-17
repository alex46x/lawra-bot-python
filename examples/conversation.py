"""Start with /start. Send /cancel to end a conversation."""

import os

from lawra import Bot, Message, Router, SQLiteStore, filters

bot = Bot(os.environ["LAWRA_BOT_TOKEN"], store=SQLiteStore("bot.sqlite"))
router = Router()


@router.command("start")
async def start(m: Message) -> None:
    await m.state.set("course", ttl=300)
    await m.reply("Which course do you want to study?")


@router.command("cancel")
async def cancel(m: Message) -> None:
    await m.state.clear()
    await m.reply("Cancelled.")


@router.step("course")
async def course(m: Message) -> None:
    if not m.text:
        await m.reply("Send the course name as text.")
        return
    await m.state.clear()
    await m.reply_many(["Course saved for this reply.", m.text[:100]], quote=True)


@router.message(filters.document)
async def document(m: Message) -> None:
    await m.reply("Document received.")


bot.include(router)
if __name__ == "__main__":
    bot.run()
