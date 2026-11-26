"""Time and formatting helpers shared by handlers and reminders."""
from datetime import date, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from config import MASTERS, SERVICES, SHOP

TZ = ZoneInfo(SHOP.get("timezone", "Europe/Kyiv"))
DB_FMT = "%Y-%m-%d %H:%M"
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]


def local_now() -> datetime:
    """Shop-local time without tzinfo (times are stored that way)."""
    return datetime.now(TZ).replace(tzinfo=None, second=0, microsecond=0)


def day_label(d: date, cap: bool = False) -> str:
    today = local_now().date()
    if d == today:
        word = "сьогодні"
    elif d == today + timedelta(days=1):
        word = "завтра"
    else:
        word = WD[d.weekday()]
    label = f"{word}, {d:%d.%m}"
    return label[0].upper() + label[1:] if cap else label


def summary(service_id: str, master_id: str, start: datetime, client=None, phone=None) -> str:
    s = SERVICES.get(service_id, {"name": service_id, "price": "?"})
    m = MASTERS.get(master_id, {"name": master_id})
    lines = [
        f"💈 {escape(s['name'])} — {s['price']} грн",
        f"👤 Майстер: {escape(m['name'])}",
        f"📅 {day_label(start.date(), cap=True)}, {start:%H:%M}",
    ]
    if client:
        lines.append(f"🙂 {escape(client)}" + (f", {escape(phone)}" if phone else ""))
    return "\n".join(lines)


def row_summary(row, with_client: bool = False) -> str:
    start = datetime.strptime(row["start"], DB_FMT)
    if with_client:
        return summary(row["service_id"], row["master_id"], start, row["client_name"], row["phone"])
    return summary(row["service_id"], row["master_id"], start)
