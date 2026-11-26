"""Buttons. Inline buttons carry typed callback data (the classes below)."""
from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

import texts as T
from config import SHOP
from utils import day_label


class Svc(CallbackData, prefix="svc"):
    id: str


class Mst(CallbackData, prefix="mst"):
    id: str


class Day(CallbackData, prefix="day"):
    d: str  # YYYY-MM-DD


class Tm(CallbackData, prefix="tm"):
    t: str  # HHMM (":" is reserved by CallbackData)


class Nav(CallbackData, prefix="nav"):
    to: str  # svc | mst | day | time | ok | x


class Cancel(CallbackData, prefix="cancel"):
    id: int


class AdminDay(CallbackData, prefix="adm"):
    offset: int


def _nav_row(builder: InlineKeyboardBuilder, back: str | None = None) -> None:
    row = []
    if back:
        row.append(InlineKeyboardButton(text=T.BTN_BACK, callback_data=Nav(to=back).pack()))
    row.append(InlineKeyboardButton(text=T.BTN_CANCEL, callback_data=Nav(to="x").pack()))
    builder.row(*row)


def main_menu():
    b = ReplyKeyboardBuilder()
    for text in (T.BTN_BOOK, T.BTN_MY, T.BTN_PRICES, T.BTN_CONTACTS):
        b.button(text=text)
    b.adjust(1, 2, 1)
    return b.as_markup(resize_keyboard=True)


def services():
    b = InlineKeyboardBuilder()
    for s in SHOP["services"]:
        b.button(text=f"{s['name']} · {s['price']} грн", callback_data=Svc(id=s["id"]))
    b.adjust(1)
    _nav_row(b)
    return b.as_markup()


def masters():
    b = InlineKeyboardBuilder()
    for m in SHOP["masters"]:
        b.button(text=m["name"], callback_data=Mst(id=m["id"]))
    b.adjust(1)
    _nav_row(b, back="svc")
    return b.as_markup()


def days(day_list):
    b = InlineKeyboardBuilder()
    for d in day_list:
        b.button(text=day_label(d, cap=True), callback_data=Day(d=d.isoformat()))
    b.adjust(2)
    _nav_row(b, back="mst")
    return b.as_markup()


def times(slots):
    b = InlineKeyboardBuilder()
    for t in slots:
        b.button(text=f"{t:%H:%M}", callback_data=Tm(t=f"{t:%H%M}"))
    b.adjust(4)
    _nav_row(b, back="day")
    return b.as_markup()


def confirm():
    b = InlineKeyboardBuilder()
    b.button(text=T.BTN_CONFIRM, callback_data=Nav(to="ok"))
    b.button(text=T.BTN_OTHER_TIME, callback_data=Nav(to="time"))
    b.button(text=T.BTN_CANCEL, callback_data=Nav(to="x"))
    b.adjust(1, 2)
    return b.as_markup()


def name_kb(first_name: str | None):
    b = ReplyKeyboardBuilder()
    if first_name:
        b.button(text=first_name[:40])
    b.button(text=T.BTN_CANCEL)
    b.adjust(1)
    return b.as_markup(resize_keyboard=True, one_time_keyboard=True)


def phone_kb():
    b = ReplyKeyboardBuilder()
    b.row(KeyboardButton(text=T.BTN_SHARE_PHONE, request_contact=True))
    b.row(KeyboardButton(text=T.BTN_SKIP), KeyboardButton(text=T.BTN_CANCEL))
    return b.as_markup(resize_keyboard=True, one_time_keyboard=True)


def cancel_booking(booking_id: int):
    b = InlineKeyboardBuilder()
    b.button(text=T.BTN_CANCEL_BOOKING, callback_data=Cancel(id=booking_id))
    return b.as_markup()


def admin_days():
    b = InlineKeyboardBuilder()
    for offset, text in enumerate((T.BTN_TODAY, T.BTN_TOMORROW, T.BTN_AFTER_TOMORROW)):
        b.button(text=text, callback_data=AdminDay(offset=offset))
    b.adjust(3)
    return b.as_markup()
