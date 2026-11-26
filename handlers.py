"""Bot logic: booking flow, "my bookings", cancelling, admin panel."""
import logging
import re
from datetime import date, datetime, timedelta
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import keyboards as kb
import texts as T
from config import ADMIN_IDS, MASTERS, SERVICES, SHOP
from db import DB
from keyboards import AdminDay, Cancel, Day, Mst, Nav, Svc, Tm
from slots import candidate_days, free_slots
from utils import day_label, local_now, row_summary, summary

router = Router()
log = logging.getLogger(__name__)
REMIND_HOURS = SHOP.get("reminder_hours", 2)


class Book(StatesGroup):
    name = State()
    phone = State()
    confirm = State()


# ------------------------------------------------------------------ helpers

def _start_of(data: dict) -> datetime:
    return datetime.strptime(f"{data['day']} {data['time']}", "%Y-%m-%d %H%M")


async def _slots(db: DB, data: dict, day: date) -> list[datetime]:
    minutes = SERVICES[data["service"]]["minutes"]
    return free_slots(SHOP, day, minutes, await db.busy(data["master"], day), local_now())


async def _need(c: CallbackQuery, state: FSMContext, *keys: str) -> dict | None:
    """Choices live in memory; after a bot restart, old buttons lose them."""
    data = await state.get_data()
    ok = all(k in data for k in keys) and data.get("service") in SERVICES
    ok = ok and ("master" not in keys or data.get("master") in MASTERS)
    if ok:
        return data
    await state.clear()
    await c.message.edit_text(T.EXPIRED, reply_markup=kb.services())
    return None


async def _show_days(c: CallbackQuery, state: FSMContext, db: DB, text: str = T.CHOOSE_DAY) -> None:
    data = await _need(c, state, "service", "master")
    if not data:
        return
    days = [d for d in candidate_days(SHOP, local_now().date()) if await _slots(db, data, d)]
    if days:
        await c.message.edit_text(text, reply_markup=kb.days(days))
    else:
        await c.message.edit_text(T.NO_DAYS, reply_markup=kb.masters())


async def _show_times(c: CallbackQuery, state: FSMContext, db: DB, text: str | None = None) -> None:
    data = await _need(c, state, "service", "master", "day")
    if not data:
        return
    day = date.fromisoformat(data["day"])
    slots = await _slots(db, data, day)
    if not slots:
        await _show_days(c, state, db, text=T.NO_TIMES)
        return
    await c.message.edit_text(text or T.CHOOSE_TIME.format(day=day_label(day)), reply_markup=kb.times(slots))


async def _ask_confirm(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(Book.confirm)
    await message.answer(T.ALMOST, reply_markup=kb.main_menu())
    text = summary(data["service"], data["master"], _start_of(data), data["name"], data.get("phone"))
    await message.answer(T.CONFIRM.format(summary=text), reply_markup=kb.confirm())


async def _notify_admins(bot: Bot, text: str, markup=None) -> None:
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, reply_markup=markup)
        except TelegramAPIError as e:  # admin never pressed /start, or blocked the bot
            log.warning("cannot notify admin %s: %s", admin_id, e)


async def _finish(c: CallbackQuery, state: FSMContext, db: DB, bot: Bot) -> None:
    if await state.get_state() != Book.confirm.state:
        await state.clear()
        await c.message.edit_text(T.EXPIRED, reply_markup=kb.services())
        return
    data = await state.get_data()
    start = _start_of(data)
    soon = start - local_now() <= timedelta(hours=REMIND_HOURS)
    booking_id = None
    if start in await _slots(db, data, start.date()):
        booking_id = await db.add(
            user_id=c.from_user.id, client_name=data["name"], phone=data.get("phone"),
            service_id=data["service"], master_id=data["master"], start=start,
            minutes=SERVICES[data["service"]]["minutes"], reminded=soon)
    if booking_id is None:  # someone was faster, or the time has already passed
        await state.set_state(None)
        await _show_times(c, state, db, text=T.SLOT_TAKEN)
        return
    await state.clear()
    short = summary(data["service"], data["master"], start)
    await c.message.edit_text(T.BOOKED_SOON.format(summary=short) if soon
                              else T.BOOKED.format(summary=short, hours=REMIND_HOURS))
    full = summary(data["service"], data["master"], start, data["name"], data.get("phone"))
    await _notify_admins(bot, T.ADMIN_NEW.format(id=booking_id, summary=full), kb.cancel_booking(booking_id))


# ------------------------------------------------------------------ commands & main menu

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(T.WELCOME.format(name=escape(SHOP["name"])), reply_markup=kb.main_menu())


@router.message(Command("id"))
async def cmd_id(message: Message):
    await message.answer(T.YOUR_ID.format(id=message.from_user.id))


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer(T.NOT_ADMIN.format(id=message.from_user.id))
        return
    await message.answer(T.ADMIN_MENU, reply_markup=kb.admin_days())


@router.message(F.text == T.BTN_PRICES)
async def prices(message: Message):
    lines = "\n".join(T.PRICE_LINE.format(name=escape(s["name"]), price=s["price"], minutes=s["minutes"])
                      for s in SHOP["services"])
    await message.answer(T.PRICES.format(lines=lines))


@router.message(F.text == T.BTN_CONTACTS)
async def contacts(message: Message):
    text = T.CONTACTS.format(name=escape(SHOP["name"]), address=escape(SHOP["address"]),
                             phone=escape(SHOP["phone"]))
    if SHOP.get("map_url"):
        text += f'\n🗺 <a href="{escape(SHOP["map_url"])}">{T.MAP}</a>'
    await message.answer(text)


@router.message(F.text == T.BTN_BOOK)
async def book(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(T.CHOOSE_SERVICE, reply_markup=kb.services())


@router.message(F.text == T.BTN_MY)
async def my_bookings(message: Message, db: DB):
    rows = await db.upcoming_for_user(message.from_user.id, local_now())
    if not rows:
        await message.answer(T.NO_BOOKINGS)
        return
    for row in rows:
        await message.answer(row_summary(row), reply_markup=kb.cancel_booking(row["id"]))


# ------------------------------------------------------------------ booking flow (inline buttons)

@router.callback_query(Svc.filter())
async def pick_service(c: CallbackQuery, callback_data: Svc, state: FSMContext):
    if callback_data.id in SERVICES:
        await state.set_state(None)
        await state.update_data(service=callback_data.id)
        await c.message.edit_text(T.CHOOSE_MASTER, reply_markup=kb.masters())
    await c.answer()


@router.callback_query(Mst.filter())
async def pick_master(c: CallbackQuery, callback_data: Mst, state: FSMContext, db: DB):
    await state.update_data(master=callback_data.id)
    await _show_days(c, state, db)
    await c.answer()


@router.callback_query(Day.filter())
async def pick_day(c: CallbackQuery, callback_data: Day, state: FSMContext, db: DB):
    await state.update_data(day=callback_data.d)
    await _show_times(c, state, db)
    await c.answer()


@router.callback_query(Tm.filter())
async def pick_time(c: CallbackQuery, callback_data: Tm, state: FSMContext, db: DB):
    data = await _need(c, state, "service", "master", "day")
    if data:
        start = _start_of({**data, "time": callback_data.t})
        if start not in await _slots(db, data, start.date()):
            await _show_times(c, state, db, text=T.SLOT_TAKEN)
        else:
            await state.update_data(time=callback_data.t)
            await c.message.edit_text(T.CHOSEN_SLOT.format(day=day_label(start.date()), time=f"{start:%H:%M}"))
            if "name" in data:  # came back from the confirm step to change the time
                await _ask_confirm(c.message, state)
            else:
                await state.set_state(Book.name)
                await c.message.answer(T.ASK_NAME, reply_markup=kb.name_kb(c.from_user.first_name))
    await c.answer()


@router.callback_query(Nav.filter())
async def nav(c: CallbackQuery, callback_data: Nav, state: FSMContext, db: DB, bot: Bot):
    to = callback_data.to
    if to == "x":
        await state.clear()
        await c.message.edit_text(T.FLOW_CANCELLED)
    elif to == "svc":
        await c.message.edit_text(T.CHOOSE_SERVICE, reply_markup=kb.services())
    elif to == "mst":
        await c.message.edit_text(T.CHOOSE_MASTER, reply_markup=kb.masters())
    elif to == "day":
        await _show_days(c, state, db)
    elif to == "time":
        await state.set_state(None)
        await _show_times(c, state, db)
    elif to == "ok":
        await _finish(c, state, db, bot)
    await c.answer()


# ------------------------------------------------------------------ cancelling a booking

@router.callback_query(Cancel.filter())
async def cancel_booking(c: CallbackQuery, callback_data: Cancel, db: DB, bot: Bot):
    row = await db.get(callback_data.id)
    by_client = row is not None and row["user_id"] == c.from_user.id
    if row is None or not (by_client or c.from_user.id in ADMIN_IDS):
        await c.answer(T.NOT_YOURS, show_alert=True)
        return
    if not await db.cancel(row["id"]):
        await c.message.edit_reply_markup(reply_markup=None)
        await c.answer(T.ALREADY_CANCELLED, show_alert=True)
        return
    await c.message.edit_text(f"{row_summary(row, with_client=not by_client)}\n\n{T.CANCELLED}")
    if by_client:
        await _notify_admins(bot, T.ADMIN_CLIENT_CANCELLED.format(
            id=row["id"], summary=row_summary(row, with_client=True)))
    else:
        try:
            await bot.send_message(row["user_id"], T.CLIENT_SHOP_CANCELLED.format(summary=row_summary(row)))
        except TelegramAPIError as e:
            log.warning("cannot tell client %s about the cancel: %s", row["user_id"], e)
    await c.answer()


# ------------------------------------------------------------------ admin panel

@router.callback_query(AdminDay.filter())
async def admin_day(c: CallbackQuery, callback_data: AdminDay, db: DB):
    if c.from_user.id in ADMIN_IDS:
        day = local_now().date() + timedelta(days=callback_data.offset)
        rows = await db.for_day(day)
        if rows:
            lines = "\n\n".join(T.ADMIN_DAY_LINE.format(
                time=r["start"][11:16],
                service=escape(SERVICES.get(r["service_id"], {}).get("name", r["service_id"])),
                master=escape(MASTERS.get(r["master_id"], {}).get("name", r["master_id"])),
                client=escape(r["client_name"]),
                phone=f", {escape(r['phone'])}" if r["phone"] else "") for r in rows)
            await c.message.answer(T.ADMIN_DAY.format(day=day_label(day), lines=lines))
        else:
            await c.message.answer(T.ADMIN_DAY_EMPTY.format(day=day_label(day)))
    await c.answer()


# ------------------------------------------------------------------ name & phone (typed answers)

@router.message(StateFilter(Book.name, Book.phone, Book.confirm), F.text == T.BTN_CANCEL)
async def cancel_typing(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(T.FLOW_CANCELLED, reply_markup=kb.main_menu())


@router.message(Book.name, F.text)
async def got_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())[:40]
    if not name or name.startswith("/"):
        await message.answer(T.ASK_NAME)
        return
    await state.update_data(name=name)
    await state.set_state(Book.phone)
    await message.answer(T.ASK_PHONE, reply_markup=kb.phone_kb())


@router.message(Book.phone, F.contact)
async def got_contact(message: Message, state: FSMContext):
    await state.update_data(phone=message.contact.phone_number)
    await _ask_confirm(message, state)


@router.message(Book.phone, F.text == T.BTN_SKIP)
async def skip_phone(message: Message, state: FSMContext):
    await state.update_data(phone=None)
    await _ask_confirm(message, state)


@router.message(Book.phone, F.text)
async def typed_phone(message: Message, state: FSMContext):
    text = message.text.strip()
    digits = re.sub(r"\D", "", text)
    if not (9 <= len(digits) <= 15 and re.fullmatch(r"\+?[\d\s()-]+", text)):
        await message.answer(T.BAD_PHONE)
        return
    await state.update_data(phone=text)
    await _ask_confirm(message, state)


@router.message()
async def fallback(message: Message):
    await message.answer(T.MENU_HINT, reply_markup=kb.main_menu())
