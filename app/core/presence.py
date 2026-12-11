"""Presence: where and when the rider used Munshi, taken from the app (the phone it runs on), not from
anything the rider has to say.

Every message leaves one row: the server's time (the shift comes from it) and, if the rider turned on
location sharing in the app, the approximate place. While sharing is on and the page is open, the app also
sends a light "ping" now and then, so a working day has a few points even between messages. Insights can be
built on these rows later; this module only captures and stores them.

    presence (user_id, at, day, minute, kind, lat, lon, accuracy_m, cell, city, area, region,
              device_time, device_tz, message_id, source)

Privacy, by design:
    - Off until the rider turns it on in the app; they can turn it off, and "forget" deletes their places.
    - Coordinates are rounded to about 110 m before they are stored; nothing is sent to any map service.
    - Rows older than RETENTION_DAYS are deleted.

Time: the server's clock (IST) is the time of record: a phone's clock can be wrong or changed. The phone's own
time and time zone are kept with each row, and used to check that a location fix is fresh.
"""
import re
from datetime import date, datetime, timezone

from . import db, places
from .dates import IST

RETENTION_DAYS = 120
MAX_FIX_AGE_S = 15 * 60          # a fix older than this (by the phone's clock) is not where the rider is now
MAX_ACCURACY_M = 5000            # less precise than this is not a place
PING_MIN_GAP_S = 120             # pings closer together than this, from about the same spot, are dropped
PING_MIN_MOVE_KM = 0.2
MAX_ROWS_PER_DAY = 400
_TZ = re.compile(r"^[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS presence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id),
    at TEXT NOT NULL,                -- server time, IST, ISO 8601
    day TEXT NOT NULL,               -- the IST date: the same day the ledger uses
    minute INTEGER NOT NULL,         -- minute of that day (0-1439): the shift comes from it
    kind TEXT NOT NULL CHECK (kind IN ('message', 'ping')),
    lat REAL, lon REAL, accuracy_m INTEGER,
    cell TEXT, city TEXT, area TEXT, region TEXT,
    device_time TEXT, device_tz TEXT,
    message_id INTEGER,
    source TEXT                      -- 'demo' for sample rows
);
CREATE INDEX IF NOT EXISTS idx_presence_user_day ON presence (user_id, day);
"""


class LocationError(ValueError):
    pass


def _number(value, name: str) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise LocationError(f"{name} must be a number") from None


def parse_device_time(value) -> datetime | None:
    """The phone's time as an aware datetime. Accepts ISO 8601 (with Z) or epoch milliseconds."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).strip().lstrip("-").isdigit():
            return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc)
        t = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return t if t.tzinfo else None
    except (ValueError, OverflowError, OSError):
        return None


def clean_tz(value) -> str | None:
    value = (value or "").strip()
    return value if value and len(value) <= 64 and _TZ.match(value) else None


def parse(lat=None, lon=None, accuracy_m=None, fix_time=None, device_time=None) -> dict | None:
    """A usable location from what the app sent, or None if none was sent. Raises LocationError if it is
    malformed, out of range, too imprecise or stale."""
    la, lo = _number(lat, "lat"), _number(lon, "lon")
    if la is None and lo is None:
        return None
    if la is None or lo is None or not places.valid(la, lo):
        raise LocationError("lat and lon must both be given and be real coordinates")
    acc = _number(accuracy_m, "accuracy_m")
    if acc is not None and (acc < 0 or acc > MAX_ACCURACY_M):
        raise LocationError(f"accuracy_m must be between 0 and {MAX_ACCURACY_M}")
    fixed, now = parse_device_time(fix_time), parse_device_time(device_time)
    if fixed is not None and now is not None and (now - fixed).total_seconds() > MAX_FIX_AGE_S:
        raise LocationError("the location fix is too old")
    return {"lat": la, "lon": lo, "accuracy_m": None if acc is None else int(round(acc))}


def record(conn, user_id: str, now: datetime, kind: str, location: dict | None = None, device_time=None,
           device_tz=None, source: str | None = None) -> tuple[int | None, places.Place | None]:
    """Store one presence row. Returns (row id or None if dropped, the place or None).
    A ping is dropped when the rider has not moved since the last one moments ago, or past the daily cap."""
    now = now.astimezone(IST)
    day, minute = now.date().isoformat(), now.hour * 60 + now.minute
    place = places.locate(location["lat"], location["lon"], location.get("accuracy_m")) if location else None
    if kind == "ping":
        if place is None:
            return None, None
        last = conn.execute("SELECT at, lat, lon FROM presence WHERE user_id = ? AND lat IS NOT NULL "
                            "ORDER BY at DESC, id DESC LIMIT 1", (user_id,)).fetchone()
        if last is not None:
            gap = (now - datetime.fromisoformat(last["at"])).total_seconds()
            if 0 <= gap < PING_MIN_GAP_S and places.km(last["lat"], last["lon"], place.lat, place.lon) < PING_MIN_MOVE_KM:
                return None, place
    if conn.execute("SELECT COUNT(*) FROM presence WHERE user_id = ? AND day = ?", (user_id, day)).fetchone()[0] \
            >= MAX_ROWS_PER_DAY:
        return None, place
    dt = parse_device_time(device_time)
    with conn:
        row_id = conn.execute(
            "INSERT INTO presence (user_id, at, day, minute, kind, lat, lon, accuracy_m, cell, city, area, region, "
            "device_time, device_tz, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
            (user_id, now.isoformat(timespec="seconds"), day, minute, kind,
             place.lat if place else None, place.lon if place else None,
             location.get("accuracy_m") if location else None,
             place.cell if place else None, place.city if place else None, place.area if place else None,
             place.region if place else None, dt.isoformat(timespec="seconds") if dt else None, clean_tz(device_tz),
             source)).fetchone()[0]
        cutoff = date.fromordinal(now.date().toordinal() - RETENTION_DAYS).isoformat()
        conn.execute("DELETE FROM presence WHERE user_id = ? AND day < ?", (user_id, cutoff))
    if place is not None and place.region and source is None:
        db.set_region(conn, user_id, place.region)       # answers about state laws then fit where they work
    return row_id, place


def link_message(conn, row_id: int | None, message_id: int | None) -> None:
    if row_id and message_id:
        with conn:
            conn.execute("UPDATE presence SET message_id = ? WHERE id = ?", (message_id, row_id))


def forget(conn, user_id: str) -> int:
    """Delete every place the rider was seen at. Times of messages stay (they hold no location)."""
    with conn:
        n = conn.execute("DELETE FROM presence WHERE user_id = ? AND kind = 'ping'", (user_id,)).rowcount
        n += conn.execute("UPDATE presence SET lat = NULL, lon = NULL, accuracy_m = NULL, cell = NULL, city = NULL, "
                          "area = NULL, region = NULL WHERE user_id = ? AND lat IS NOT NULL", (user_id,)).rowcount
    return n


def now_label(place: places.Place | None, now: datetime) -> dict:
    """What the app shows next to a reply: the place (if shared) and the shift, both coarse."""
    now = now.astimezone(IST)
    return {"city": place.city if place else None, "area": place.area if place else None,
            "shift": places.shift_of(now.hour * 60 + now.minute)}


AREA_FRESH_MINUTES = 15          # a shared location older than this is not where the rider is now


def current_area(conn, user_id: str, now: datetime) -> str | None:
    """The named area the app last reported for the rider, if it is from the last few minutes."""
    now = now.astimezone(IST)
    row = conn.execute("SELECT at, area FROM presence WHERE user_id = ? AND area IS NOT NULL AND source IS NULL "
                       "ORDER BY at DESC, id DESC LIMIT 1", (user_id,)).fetchone()
    if row is None:
        return None
    age = (now - datetime.fromisoformat(row["at"])).total_seconds()
    return row["area"] if 0 <= age <= AREA_FRESH_MINUTES * 60 else None


def where_and_when(conn, user_id: str, now: datetime) -> tuple[str | None, str]:
    """(area, shift) for something logged now: the area if location sharing reported one moments ago, and
    the shift from the time (always known)."""
    local = now.astimezone(IST)
    return current_area(conn, user_id, now), places.shift_of(local.hour * 60 + local.minute)
