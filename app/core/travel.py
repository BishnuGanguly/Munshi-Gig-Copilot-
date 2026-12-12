""""How far is X, and is it worth going?" and "where am I?", answered from the rider's real position.

  where they are   the latest location the phone shared (presence), if it is recent
  where X is       Geoapify place search near them (app/core/maps.py)
  how far          Geoapify road distance and time; a straight line if the route fails
  worth it         the rider's OWN earnings: what they made a day in that area over the last 30 days,
                   against their usual day. No maps app can say this, because only Munshi has the book.

Every number is computed here; the model only rewords the sentence (and the number guard checks it).
"""
import logging
from datetime import date, datetime, timedelta

from . import analysis, places
from .maps import SEARCH_RADIUS_KM, Found, MapsError, get_maps
from .registry import Context, Outcome
from .replies import fmt_money

log = logging.getLogger("munshi.travel")

POSITION_MAX_AGE = timedelta(minutes=30)     # older than this, the rider has moved on
LOW_CONFIDENCE = 0.5                          # below this Geoapify guessed: say which place it found
WORTH_DAYS = 30
SAME_PCT = 5                                  # within this, an area pays "about the same"

NOT_SET_UP = "Place questions are not set up on this server yet."
NO_POSITION = ("I don't know where you are right now. Turn on Share location in the app, allow it, "
               "and ask again.")
SERVICE_DOWN = "I can't reach the map service right now. Please try again in a minute."


def position(conn, user_id: str, now: datetime) -> tuple[float, float] | None:
    """The rider's latest shared location, if it is recent enough to be where they are."""
    row = conn.execute("SELECT at, lat, lon FROM presence WHERE user_id = ? AND lat IS NOT NULL "
                       "ORDER BY at DESC, id DESC LIMIT 1", (user_id,)).fetchone()
    if row is None:
        return None
    at = datetime.fromisoformat(str(row["at"]))
    if at.tzinfo is None or now - at > POSITION_MAX_AGE or at - now > timedelta(minutes=5):
        return None
    return float(row["lat"]), float(row["lon"])


def say_km(metres: float) -> str:
    km = metres / 1000
    if km < 1:
        return f"{max(100, round(metres, -2)):.0f} metres"
    return f"{km:.1f} km" if km < 10 else f"{round(km)} km"


def say_minutes(seconds: float) -> str:
    m = max(1, round(seconds / 60))
    return "1 minute" if m == 1 else f"{m} minutes"


# ------------------------------------------------------------------ worth it: the rider's own book
def _area_of(found: Found, names: list[str]) -> str | None:
    """Which of the rider's own area names the place is in: by name, else by being near that area's centre."""
    text = f"{found.name} {found.suburb} {found.formatted}".lower()
    for n in sorted(names, key=len, reverse=True):
        if n.lower() in text:
            return n
    area = places.locate(found.lat, found.lon).area
    return area if area in names else None


def worth(conn, user_id: str, found: Found, today: date) -> str:
    start = today - timedelta(days=WORTH_DAYS)
    rows = analysis.analyze(conn, user_id, "area", "income", start, today, today=today)["rows"]
    if not rows:
        return ("Your entries have no areas yet, so I can't say whether it pays better: keep Share location on "
                "while you log.")
    area = _area_of(found, [r["name"] for r in rows])
    days = [d for d in analysis._per_day(conn, user_id, start, today).items()
            if d[0] != today.isoformat() and d[1]["income"] > 0]
    usual = round(sum(d[1]["income"] for d in days) / len(days)) if days else 0
    if area is None:
        best = rows[0]
        return (f"You have no earnings logged there in the last {WORTH_DAYS} days, so I can't say if it pays "
                f"better. Your best area lately is {best['name']}, {fmt_money(best['value'])} a day.")
    row = next(r for r in rows if r["name"] == area)
    avg, n = row["value"], row["days"]
    said = (f"On the {n} days you worked in {area}" if n > 1 else f"On the one day you worked in {area}") + \
        f" in the last {WORTH_DAYS} days, you earned {fmt_money(avg)} a day"
    if not usual or abs(avg - usual) * 100 < SAME_PCT * usual:
        said += ", about the same as your usual day" if usual else ""
    elif avg > usual:
        said += f", {fmt_money(avg - usual)} more than your usual {fmt_money(usual)}"
    else:
        said += f", {fmt_money(usual - avg)} less than your usual {fmt_money(usual)}"
    return said + ("." if n > 1 else ". One day is only a rough guide.")


# ------------------------------------------------------------------ finding the place
AREA_AGREES_KM = 3              # the map service's spot for a named area must be this close to our centre for it


def find_place(maps, place: str, here: tuple[float, float]) -> Found | None:
    """Speech-to-text spells areas as it hears them ("madapur", "nala gandla"), and a map search takes text
    literally: "Madapur" is a real village 32 km from Madhapur. So a name that sounds like one of the rider's
    city's areas (places.match_area) is searched by that area's spelling, and our centre for it is used if the
    service puts it somewhere else. Anything else ("Inorbit mall") goes to the service as said."""
    city = places.locate(*here).city
    area = places.match_area(place, city)
    if area is None:
        return maps.search(place, here)
    centre = places.AREAS[city][area]
    found = maps.search(area, here)
    if found is not None and places.km(found.lat, found.lon, *centre) <= AREA_AGREES_KM:
        return found
    return Found(area, centre[0], centre[1], area, city)


# ------------------------------------------------------------------ the action
def how_far(ctx: Context, place: str | None, maps=None) -> Outcome:
    maps = maps if maps is not None else get_maps()
    if maps is None:
        return Outcome(NOT_SET_UP, intent="how_far")
    here = position(ctx.conn, ctx.user_id, ctx.now)
    if here is None:
        return Outcome(NO_POSITION, intent="how_far")
    place = (place or "").strip()
    try:
        if not place:                                            # "where am I?"
            me = maps.reverse(*here)
            if me is None:
                return Outcome("I can see your location but can't name the area.", intent="how_far")
            return Outcome(f"You are near {me.label()}.", intent="how_far")
        found = find_place(maps, place, here)
    except MapsError as exc:
        log.warning("maps: %s", exc)
        return Outcome(SERVICE_DOWN, intent="how_far", warnings=[f"maps_unavailable: {exc}"])
    if found is None:
        return Outcome(f"I couldn't find {place} near you. Say the name with the area or city, for example "
                       "Koramangala Bengaluru.", intent="how_far")
    straight = places.km(here[0], here[1], found.lat, found.lon)
    if straight > SEARCH_RADIUS_KM:
        return Outcome(f"{found.label()} is about {round(straight)} km from you in a straight line, outside your "
                       "city. If you meant a place nearby, say its name with the area.", intent="how_far")
    warnings: list[str] = []
    try:
        metres, seconds = maps.route(here, (found.lat, found.lon))
        reply = f"{found.label()} is about {say_km(metres)} by road from you, around {say_minutes(seconds)} without traffic."
    except MapsError as exc:
        warnings.append(f"route_unavailable: {exc}")
        reply = f"{found.label()} is about {say_km(straight * 1000)} from you in a straight line."
    if found.confidence < LOW_CONFIDENCE:
        reply += " If that is not the place you meant, say its name with the area."
    return Outcome(reply + " " + worth(ctx.conn, ctx.user_id, found, ctx.today), intent="how_far",
                   warnings=warnings)
