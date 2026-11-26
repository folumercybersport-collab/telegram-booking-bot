"""SQLite storage for bookings (one file, no database server needed)."""
import asyncio
from datetime import date, datetime, timedelta

import aiosqlite

from utils import DB_FMT

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    client_name TEXT    NOT NULL,
    phone       TEXT,
    service_id  TEXT    NOT NULL,
    master_id   TEXT    NOT NULL,
    start       TEXT    NOT NULL,                   -- 'YYYY-MM-DD HH:MM', shop-local time
    minutes     INTEGER NOT NULL,
    status      TEXT    NOT NULL DEFAULT 'active',  -- active | cancelled
    reminded    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS bookings_master_start ON bookings (master_id, start);
"""


class DB:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()  # two clients can't grab the same slot at once

    async def open(self) -> None:
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(SCHEMA)
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()

    async def _all(self, sql: str, args=()) -> list:
        async with self.conn.execute(sql, args) as cur:
            return list(await cur.fetchall())

    async def busy(self, master_id: str, day: date) -> list:
        rows = await self._all(
            "SELECT start, minutes FROM bookings"
            " WHERE master_id = ? AND status = 'active' AND start LIKE ?",
            (master_id, f"{day.isoformat()}%"))
        out = []
        for r in rows:
            s = datetime.strptime(r["start"], DB_FMT)
            out.append((s, s + timedelta(minutes=r["minutes"])))
        return out

    async def add(self, *, user_id: int, client_name: str, phone, service_id: str, master_id: str,
                  start: datetime, minutes: int, reminded: bool) -> int | None:
        """Save a booking. Returns its id, or None if the slot was taken a moment ago."""
        end = start + timedelta(minutes=minutes)
        async with self._write_lock:
            for b_start, b_end in await self.busy(master_id, start.date()):
                if start < b_end and end > b_start:
                    return None
            cur = await self.conn.execute(
                "INSERT INTO bookings (user_id, client_name, phone, service_id, master_id, start, minutes, reminded)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (user_id, client_name, phone, service_id, master_id, start.strftime(DB_FMT), minutes, int(reminded)))
            await self.conn.commit()
            return cur.lastrowid

    async def get(self, booking_id: int):
        rows = await self._all("SELECT * FROM bookings WHERE id = ?", (booking_id,))
        return rows[0] if rows else None

    async def upcoming_for_user(self, user_id: int, now: datetime) -> list:
        return await self._all(
            "SELECT * FROM bookings WHERE user_id = ? AND status = 'active' AND start >= ? ORDER BY start",
            (user_id, now.strftime(DB_FMT)))

    async def for_day(self, day: date) -> list:
        return await self._all(
            "SELECT * FROM bookings WHERE status = 'active' AND start LIKE ? ORDER BY start, master_id",
            (f"{day.isoformat()}%",))

    async def cancel(self, booking_id: int) -> bool:
        cur = await self.conn.execute(
            "UPDATE bookings SET status = 'cancelled' WHERE id = ? AND status = 'active'", (booking_id,))
        await self.conn.commit()
        return cur.rowcount == 1

    async def due_reminders(self, now: datetime, until: datetime) -> list:
        return await self._all(
            "SELECT * FROM bookings WHERE status = 'active' AND reminded = 0 AND start > ? AND start <= ?",
            (now.strftime(DB_FMT), until.strftime(DB_FMT)))

    async def mark_reminded(self, booking_id: int) -> None:
        await self.conn.execute("UPDATE bookings SET reminded = 1 WHERE id = ?", (booking_id,))
        await self.conn.commit()
