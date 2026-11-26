"""Barbershop booking bot: entry point.   Run:  python bot.py"""
import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

import config
from db import DB
from handlers import router
from reminders import reminder_loop


async def main() -> None:
    if not config.BOT_TOKEN:
        sys.exit("BOT_TOKEN is empty: open .env and paste the token from @BotFather after BOT_TOKEN=")
    db = DB(config.DB_PATH)
    await db.open()
    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp["db"] = db
    dp.include_router(router)
    reminders = asyncio.create_task(reminder_loop(bot, db))
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        me = await bot.get_me()
        logging.info("Bot @%s is running. Admins: %s. Stop with Ctrl+C.",
                     me.username, sorted(config.ADMIN_IDS) or "none yet (send /id, put it in ADMIN_IDS)")
        await dp.start_polling(bot)
    finally:
        reminders.cancel()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot stopped.")
