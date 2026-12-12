"""A live check of the Geoapify key and of how Munshi reads Geoapify's answers: 3 real requests.

    GEOAPIFY_API_KEY=... uv run python scripts/check_maps.py        # or the key in .env
    (GitHub: Actions -> "Check maps" -> Run workflow, with the GEOAPIFY_API_KEY repository secret)

From a point in Indiranagar, Bengaluru: find Koramangala, get the road distance to it, and name the point.
Each answer must parse into what app/core/travel.py uses, with sane values. Prints the results, never the key.
Exit code 0 when all three pass.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402  (loads .env)
from app.core import maps, places  # noqa: E402

INDIRANAGAR = (12.9719, 77.6412)


def check(client: maps.Geoapify, out=print) -> list[str]:
    """Returns the problems found (empty when everything is right)."""
    problems: list[str] = []
    try:
        found = client.search("Koramangala", INDIRANAGAR)
        out(f"search  -> {found}")
        if found is None:
            problems.append("search: no result for Koramangala")
        else:
            straight = places.km(*INDIRANAGAR, found.lat, found.lon)
            out(f"           label {found.label()!r}, {straight:.1f} km in a straight line")
            if not 1 <= straight <= 15:
                problems.append(f"search: Koramangala is {straight:.1f} km from Indiranagar (expected 1-15)")
            if "koramangala" not in found.label().lower():
                problems.append(f"search: the label {found.label()!r} does not name Koramangala")
            metres, seconds = client.route(INDIRANAGAR, (found.lat, found.lon))
            out(f"route   -> {metres:.0f} m, {seconds / 60:.1f} min")
            if not (straight * 1000 <= metres <= straight * 3000 and 60 <= seconds <= 3600):
                problems.append(f"route: {metres:.0f} m / {seconds:.0f} s is not a plausible road route")
        me = client.reverse(*INDIRANAGAR)
        out(f"reverse -> {me}")
        if me is None or not me.label():
            problems.append("reverse: no name for a point in Indiranagar")
    except maps.MapsError as exc:
        problems.append(f"the map service failed: {exc}")
    out(f"{client.requests} request(s) made")
    return problems


def main() -> int:
    get_settings()
    client = maps.get_maps()
    if client is None:
        print("GEOAPIFY_API_KEY is not set.")
        return 2
    problems = check(client)
    for p in problems:
        print("PROBLEM:", p)
    print("all good" if not problems else f"{len(problems)} problem(s)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
