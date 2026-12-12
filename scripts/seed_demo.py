"""Fill (or clear) one rider's book with sample entries, whatever DEMO_DATA says.

    uv run python scripts/seed_demo.py --user web-abc123                     # the app's database (DB_PATH)
    uv run python scripts/seed_demo.py --user cli --db data/chat.db          # the terminal chat's database
    uv run python scripts/seed_demo.py --user web-abc123 --days 42 --target 2000
    uv run python scripts/seed_demo.py --user web-abc123 --profile my_rider.json
    uv run python scripts/seed_demo.py --user web-abc123 --clear             # remove the sample, keep the rest
    uv run python scripts/seed_demo.py --show-profile                        # print the default profile as JSON
    uv run python scripts/seed_demo.py --user rider-pune --city Pune --apps Rapido,Uber --name Suresh
                                       # a sample made for a city and apps, as voice sign-up makes it
                                       # (the rider's name, city and apps are saved too)
    uv run python scripts/seed_demo.py --city Chennai --apps Uber,Ola --show-profile

The web page keeps its rider id in the browser (open the browser console and run
localStorage.getItem("munshi-user") to see it).
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402  (loads .env)
from app.core import db, demo_data, tools  # noqa: E402
from app.core.dates import now_ist  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user", help="the rider id")
    ap.add_argument("--db", help="database file (default: DB_PATH from .env, else data/munshi.db)")
    ap.add_argument("--days", type=int)
    ap.add_argument("--target", type=float, help="daily income target (0 = none)")
    ap.add_argument("--profile", help="a JSON file overriding the default profile")
    ap.add_argument("--clear", action="store_true", help="remove the rider's sample entries")
    ap.add_argument("--show-profile", action="store_true")
    ap.add_argument("--city", help="make the sample for this city (any city in app/core/places.py CITIES)")
    ap.add_argument("--apps", help="with --city: the apps, comma-separated (e.g. Swiggy,Zomato)")
    ap.add_argument("--name", help="with --city: the rider's name")
    args = ap.parse_args()
    get_settings()
    if args.profile:
        os.environ["DEMO_DATA_PROFILE"] = args.profile
    if args.days:
        os.environ["DEMO_DATA_DAYS"] = str(args.days)
    if args.target is not None:
        os.environ["DEMO_DATA_TARGET"] = str(args.target)
    if args.city:
        from app.core import registration
        city = registration.read_city(args.city)
        if not city:
            ap.error(f"unknown city {args.city!r}")
        apps = registration.read_platforms((args.apps or "").replace(",", " "))
        profile = demo_data.profile_for(city, apps, args.name)
    else:
        profile = demo_data.profile_from_env(args.user)
    if args.show_profile:
        print(json.dumps(demo_data.describe(profile), indent=2))
        return 0
    if not args.user:
        ap.error("--user is required")
    conn = db.connect(args.db or os.getenv("DB_PATH", "data/munshi.db"))
    db.ensure_user(conn, args.user)
    if args.city:
        db.set_profile(conn, args.user, args.name, profile.city, list(profile.platforms))
        db.set_region(conn, args.user, registration.REGION_OF[profile.city])
    if args.clear:
        print(f"removed {demo_data.clear(conn, args.user)} sample entries for {args.user}")
        return 0
    if demo_data.has_sample(conn, args.user):
        print(f"{args.user} already has sample entries; use --clear first to make new ones")
        return 1
    n = demo_data.seed(conn, args.user, now_ist().date(), profile)
    s = tools.get_summary(conn, args.user, None, None)
    print(f"added {n} sample entries for {args.user} ({profile.name}: {profile.about}) over {profile.days} days: income ₹{s['income']:,.0f}, "
          f"costs ₹{s['expense']:,.0f}" + (f", target ₹{profile.target:,.0f}" if profile.target else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
