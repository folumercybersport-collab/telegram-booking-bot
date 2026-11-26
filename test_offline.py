"""Offline check: drives the whole bot through a fake Telegram (no token, no internet).
Run:  python test_offline.py"""
import asyncio
import os
import sys
from datetime import date, datetime, timedelta

os.environ["ADMIN_IDS"] = "999"  # must be set before config is imported
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage  # noqa: E402
from aiogram.types import Chat, Message  # noqa: E402

import texts as T  # noqa: E402
from config import SHOP  # noqa: E402
from db import DB  # noqa: E402
from handlers import router  # noqa: E402
from reminders import send_due_reminders  # noqa: E402
from slots import free_slots  # noqa: E402
from utils import local_now  # noqa: E402

CLIENT, OTHER, ADMIN = 111, 222, 999


class FakeTelegram(BaseSession):
    """Pretends to be the Telegram API and records every call the bot makes."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.next_id = 1000

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, SendMessage):
            self.next_id += 1
            return Message(message_id=self.next_id, date=datetime.now(),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        pass


class User:
    """Sends updates to the bot the way Telegram would."""

    def __init__(self, dp, bot, tg):
        self.dp, self.bot, self.tg = dp, bot, tg
        self.update_id = 0

    @staticmethod
    def _from(uid):
        return {"id": uid, "is_bot": False, "first_name": {CLIENT: "Тарас", ADMIN: "Адмін"}.get(uid, "Гість")}

    def _msg(self, uid, **extra):
        return {"message_id": self.update_id, "date": int(datetime.now().timestamp()),
                "chat": {"id": uid, "type": "private"}, "from": self._from(uid), **extra}

    async def _feed(self, payload):
        self.update_id += 1
        before = len(self.tg.calls)
        await self.dp.feed_raw_update(self.bot, {"update_id": self.update_id, **payload})
        return self.tg.calls[before:]

    async def text(self, uid, text):
        extra = {"text": text}
        if text.startswith("/"):
            extra["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        return await self._feed({"message": self._msg(uid, **extra)})

    async def contact(self, uid, phone):
        return await self._feed({"message": self._msg(
            uid, contact={"phone_number": phone, "first_name": "Тарас", "user_id": uid})})

    async def press(self, uid, data):
        bot_msg = {"message_id": 500, "date": int(datetime.now().timestamp()),
                   "chat": {"id": uid, "type": "private"},
                   "from": {"id": 123456, "is_bot": True, "first_name": "Bot"}, "text": "..."}
        return await self._feed({"callback_query": {
            "id": str(self.update_id), "from": self._from(uid), "chat_instance": "x",
            "message": bot_msg, "data": data}})


def last(calls, kind):
    found = [c for c in calls if isinstance(c, kind)]
    assert found, f"bot did not call {kind.__name__}; it called {[type(c).__name__ for c in calls]}"
    return found[-1]


def button_data(method):
    return [b.callback_data for row in method.reply_markup.inline_keyboard for b in row]


def first(method, prefix):
    for data in button_data(method):
        if data and data.startswith(prefix + ":"):
            return data
    raise AssertionError(f"no '{prefix}' button among {button_data(method)}")


async def main():
    # 1) slot maths, on a fixed test schedule
    shop = {"hours": {"mon": ["10:00", "20:00"], "sun": None}, "slot_minutes": 30, "min_lead_minutes": 30}
    monday, night_before = date(2026, 11, 30), datetime(2026, 11, 29, 21, 0)
    hm = lambda slots: [t.strftime("%H:%M") for t in slots]  # noqa: E731
    s = hm(free_slots(shop, monday, 60, [], night_before))
    assert s[0] == "10:00" and s[-1] == "19:00" and len(s) == 19, s
    busy = [(datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 13, 0))]
    s = hm(free_slots(shop, monday, 60, busy, night_before))
    assert "11:00" in s and "13:00" in s and not {"11:30", "12:00", "12:30"} & set(s), s
    s = hm(free_slots(shop, monday, 60, [], datetime(2026, 11, 30, 15, 10)))
    assert s[0] == "16:00", s
    assert free_slots(shop, date(2026, 11, 29), 60, [], night_before) == []  # Sunday: closed
    print("slot maths: ok")

    # 2) the whole booking flow through a fake Telegram
    tg = FakeTelegram()
    bot = Bot("123456:TEST", session=tg, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    db = DB(":memory:")
    await db.open()
    dp = Dispatcher()
    dp["db"] = db
    dp.include_router(router)
    u = User(dp, bot, tg)

    calls = await u.text(CLIENT, "/start")
    assert last(calls, SendMessage).text.startswith("Вітаємо")
    calls = await u.text(CLIENT, T.BTN_BOOK)
    svc = first(last(calls, SendMessage), "svc")
    calls = await u.press(CLIENT, svc)
    mst = first(last(calls, EditMessageText), "mst")
    calls = await u.press(CLIENT, mst)
    day = first(last(calls, EditMessageText), "day")
    calls = await u.press(CLIENT, day)
    tm = first(last(calls, EditMessageText), "tm")
    calls = await u.press(CLIENT, tm)
    assert last(calls, SendMessage).text == T.ASK_NAME
    calls = await u.text(CLIENT, "Тарас")
    assert last(calls, SendMessage).text == T.ASK_PHONE
    calls = await u.text(CLIENT, "abc")
    assert last(calls, SendMessage).text == T.BAD_PHONE
    calls = await u.contact(CLIENT, "+380501112233")
    confirm = last(calls, SendMessage)
    assert confirm.text.startswith("Перевірте запис") and "Тарас" in confirm.text, confirm.text
    assert "nav:ok" in button_data(confirm)
    calls = await u.press(CLIENT, "nav:ok")
    assert last(calls, EditMessageText).text.startswith("Готово"), last(calls, EditMessageText).text
    to_admin = [c for c in calls if isinstance(c, SendMessage) and c.chat_id == ADMIN]
    assert to_admin and "Новий запис" in to_admin[0].text and "+380501112233" in to_admin[0].text
    rows = await db.for_day(date.fromisoformat(day.split(":", 1)[1]))
    assert len(rows) == 1 and rows[0]["client_name"] == "Тарас"
    booking = rows[0]
    print("booking flow: ok ->", booking["start"], booking["service_id"], booking["master_id"])

    # 3) the booked time is no longer offered, and a double booking is refused
    await u.text(OTHER, T.BTN_BOOK)
    await u.press(OTHER, svc)
    await u.press(OTHER, mst)
    calls = await u.press(OTHER, day)
    assert tm not in button_data(last(calls, EditMessageText)), "booked slot is still offered"
    start = datetime.strptime(booking["start"], "%Y-%m-%d %H:%M")
    dup = await db.add(user_id=OTHER, client_name="X", phone=None, service_id=booking["service_id"],
                       master_id=booking["master_id"], start=start, minutes=30, reminded=True)
    assert dup is None
    print("no double booking: ok")

    # 4) "my bookings" and cancelling
    calls = await u.text(CLIENT, T.BTN_MY)
    cancel = first(last(calls, SendMessage), "cancel")
    calls = await u.press(OTHER, cancel)
    assert any(isinstance(c, AnswerCallbackQuery) and c.text == T.NOT_YOURS for c in calls)
    calls = await u.press(CLIENT, cancel)
    assert T.CANCELLED in last(calls, EditMessageText).text
    assert any(isinstance(c, SendMessage) and c.chat_id == ADMIN and "скасував" in c.text for c in calls)
    assert (await db.get(booking["id"]))["status"] == "cancelled"
    print("my bookings + cancel: ok")

    # 5) admin panel
    calls = await u.text(CLIENT, "/admin")
    assert "лише для адміністратора" in last(calls, SendMessage).text
    calls = await u.text(ADMIN, "/admin")
    assert first(last(calls, SendMessage), "adm") == "adm:0"
    calls = await u.press(ADMIN, "adm:0")
    assert last(calls, SendMessage).text
    print("admin panel: ok")

    # 6) reminder goes out once, about an hour before the visit
    sid, mid = SHOP["services"][0]["id"], SHOP["masters"][0]["id"]
    await db.add(user_id=CLIENT, client_name="Тарас", phone=None, service_id=sid, master_id=mid,
                 start=local_now() + timedelta(hours=1), minutes=30, reminded=False)
    assert await send_due_reminders(bot, db) == 1 and "Нагадуємо" in tg.calls[-1].text
    assert await send_due_reminders(bot, db) == 0
    print("reminders: ok")

    await db.close()
    print("ALL OK")


asyncio.run(main())
