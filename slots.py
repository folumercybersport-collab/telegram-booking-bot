"""Free-slot maths. Pure functions: no Telegram, no database, easy to test."""
from datetime import date, datetime, time, timedelta

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _hm(text: str) -> time:
    h, m = text.split(":")
    return time(int(h), int(m))


def work_hours(shop: dict, day: date):
    """(open, close) for that day, or None if the shop is closed."""
    hours = shop["hours"].get(WEEKDAYS[day.weekday()])
    return (_hm(hours[0]), _hm(hours[1])) if hours else None


def candidate_days(shop: dict, today: date) -> list[date]:
    """Open days from today on, `days_ahead` days forward."""
    days = (today + timedelta(days=i) for i in range(shop.get("days_ahead", 7)))
    return [d for d in days if work_hours(shop, d)]


def free_slots(shop: dict, day: date, minutes: int, busy: list, now: datetime) -> list[datetime]:
    """Start times on `day` where a `minutes`-long service fits.

    busy: [(start, end), ...] already booked for this master that day.
    now:  current shop-local time; slots sooner than min_lead_minutes are hidden.
    """
    hours = work_hours(shop, day)
    if not hours:
        return []
    step = timedelta(minutes=shop.get("slot_minutes", 30))
    length = timedelta(minutes=minutes)
    earliest = now + timedelta(minutes=shop.get("min_lead_minutes", 30))
    t, close = datetime.combine(day, hours[0]), datetime.combine(day, hours[1])
    slots = []
    while t + length <= close:
        if t >= earliest and all(t + length <= b_start or t >= b_end for b_start, b_end in busy):
            slots.append(t)
        t += step
    return slots
