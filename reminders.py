"""Background loop: reminds clients a few hours before the visit."""
import asyncio
import logging
from datetime import timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

import texts as T
from config import SHOP
from db import DB
from utils import local_now, row_summary

log = logging.getLogger(__name__)


async def send_due_reminders(bot: Bot, db: DB) -> int:
    now = local_now()
    rows = await db.due_reminders(now, now + timedelta(hours=SHOP.get("reminder_hours", 2)))
    for row in rows:
        try:
            await bot.send_message(row["user_id"], T.REMINDER.format(summary=row_summary(row)))
        except TelegramAPIError as e:
            log.warning("reminder for booking %s not sent: %s", row["id"], e)
        await db.mark_reminded(row["id"])
    return len(rows)


async def reminder_loop(bot: Bot, db: DB, every: int = 60) -> None:
    while True:
        try:
            await send_due_reminders(bot, db)
        except Exception:
            log.exception("reminder loop error")
        await asyncio.sleep(every)
