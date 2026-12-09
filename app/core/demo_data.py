"""Sample data for a demo: a new rider's book starts with a few weeks of realistic entries, so the daily
summary, the insights and the pattern questions have something to work with before anything is logged.

Off unless switched on:

    DEMO_DATA=new_users        fill the book of every NEW rider (default: off)
    DEMO_DATA_DAYS=28          how many days back, ending yesterday (today stays empty, for live logging)
    DEMO_DATA_TARGET=1500      the daily income target to start with (0 = none)
    DEMO_DATA_PROFILE=path     a JSON file overriding any field of Profile below

Every sample row is tagged `source = 'demo'`, so it can be cleared without touching what the rider logged.
The same rider id always gets the same sample (the random generator is seeded from it), so a demo can be
repeated. The data is shaped to show something worth seeing: weekends pay more and Mondays less, fuel goes up
in the last week, Zomato carries a penalty, and the target is met on some days and missed on others.

Entries also carry the area and shift they were "logged" in, as the app would record them: each working day
is spent mostly in one of the rider's areas (busy weekends more often in the first, best-paying one), the
bigger earning of the day comes in the Dinner shift and the smaller at Lunch, fuel is filled in the Morning.
Weekly incentives, savings and one-off costs have no area or shift, like an entry for another day.
"""
import json
import os
import random
from dataclasses import asdict, dataclass, field, fields
from datetime import date, timedelta

from . import places, validate

SOURCE = "demo"


@dataclass
class Profile:
    name: str = "Ravi"                      # who this sample book belongs to, shown on the page
    about: str = "Swiggy and Zomato delivery rider · petrol scooter · Bengaluru"
    days: int = 28
    target: float = 1500
    # Income per working day from each platform: a (low, high) range in rupees, before the weekday factor.
    platforms: dict = field(default_factory=lambda: {"Swiggy": [700, 1100], "Zomato": [350, 700]})
    # Monday = 0 ... Sunday = 6. Weekends pay more; Monday least.
    weekday_factor: list = field(default_factory=lambda: [0.7, 0.9, 0.95, 0.95, 1.05, 1.35, 1.25])
    rest_days_per_week: int = 1             # a random day off each week
    fuel_per_day: list = field(default_factory=lambda: [180, 250])
    fuel_rise_last_week: float = 1.3        # fuel costs more in the most recent week
    food_chance: float = 0.5                # how often a tea or meal is logged
    food: list = field(default_factory=lambda: [40, 120])
    weekly_incentive: dict = field(default_factory=lambda: {"Swiggy": [300, 600]})   # paid on Sundays
    penalties: dict = field(default_factory=lambda: {"Zomato": [100, 150]})          # every ~10 working days
    one_off_costs: list = field(default_factory=lambda: [["recharge", 299], ["emi", 3200], ["repair", 650]])
    weekly_saving: float = 200              # put aside on Sundays (0 = none)
    city: str = "Bengaluru"                 # where the sample rider works (a city in places.AREAS)
    areas: list = field(default_factory=lambda: ["Koramangala", "Indiranagar", "BTM Layout"])   # best-paying first

    def check(self) -> "Profile":
        if not 1 <= self.days <= 90:
            raise ValueError("DEMO_DATA_DAYS must be between 1 and 90")
        if len(self.weekday_factor) != 7:
            raise ValueError("weekday_factor needs 7 values, Monday first")
        for name in list(self.platforms) + list(self.weekly_incentive) + list(self.penalties):
            if name not in validate.PLATFORMS:
                raise ValueError(f"unknown platform {name!r}; use one of {', '.join(validate.PLATFORMS)}")
        for cat, _ in self.one_off_costs:
            if cat not in validate.EXPENSE_CATEGORIES:
                raise ValueError(f"unknown cost category {cat!r}")
        known = places.AREAS.get(self.city)
        if known is None:
            raise ValueError(f"unknown city {self.city!r}; use one of {', '.join(places.AREAS)}")
        if not self.areas or any(a not in known for a in self.areas):
            raise ValueError(f"areas must be localities of {self.city} listed in app/core/places.py")
        return self


# Different riders, so "New rider" on the page brings a genuinely different book: other apps, earnings,
# vehicle, costs and target. Every one keeps the same weekly rhythm (weekends best, Mondays least), a rising
# fuel or charging cost in the last week and a day off a week, so the summaries, patterns and suggestions all
# have something to say.
PERSONAS: list[Profile] = [
    Profile(),
    Profile(name="Imran", about="Blinkit and Zepto quick-commerce rider · electric scooter · Delhi",
            target=1300, platforms={"Blinkit": [650, 1000], "Zepto": [300, 600]},
            fuel_per_day=[60, 95],                                  # charging the scooter
            weekly_incentive={"Blinkit": [250, 500]}, penalties={"Zepto": [100, 150]},
            one_off_costs=[["recharge", 249], ["rent", 1800], ["repair", 400]], weekly_saving=150,
            city="Delhi", areas=["Lajpat Nagar", "Saket", "Laxmi Nagar"]),
    Profile(name="Suresh", about="Rapido and Uber bike-taxi rider · petrol bike · Hyderabad",
            target=1200, platforms={"Rapido": [600, 1000], "Uber": [250, 550]},
            fuel_per_day=[150, 220], weekly_incentive={"Rapido": [200, 450]}, penalties={"Uber": [100, 120]},
            one_off_costs=[["recharge", 299], ["emi", 2800], ["repair", 550]], weekly_saving=100,
            city="Hyderabad", areas=["Hitech City", "Madhapur", "Ameerpet"]),
    Profile(name="Lakshmi", about="Uber and Ola cab driver · CNG car · Chennai",
            target=2800, platforms={"Uber": [1400, 2300], "Ola": [700, 1300]},
            fuel_per_day=[450, 650], food=[60, 150], weekly_incentive={"Uber": [500, 900]},
            penalties={"Ola": [100, 200]},
            one_off_costs=[["recharge", 399], ["emi", 11000], ["repair", 1500]], weekly_saving=500,
            city="Chennai", areas=["T Nagar", "Anna Nagar", "Velachery"]),
]


def persona_for(user_id: str) -> Profile:
    """The sample rider for this id: always the same one for the same id, spread evenly across ids."""
    import hashlib
    return PERSONAS[int(hashlib.sha256(user_id.encode()).hexdigest(), 16) % len(PERSONAS)]


def enabled() -> bool:
    return os.getenv("DEMO_DATA", "off").strip().lower() in ("new_users", "on", "true", "1")


def profile_from_env(user_id: str | None = None) -> Profile:
    """The profile to seed with: a JSON file (DEMO_DATA_PROFILE) for everyone if set, otherwise this rider's
    persona (or the first, without a rider); DEMO_DATA_DAYS and DEMO_DATA_TARGET then override."""
    from dataclasses import replace
    path = os.getenv("DEMO_DATA_PROFILE", "").strip()
    if path:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        known = {f.name for f in fields(Profile)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"DEMO_DATA_PROFILE has unknown fields: {', '.join(sorted(unknown))}")
        profile = Profile(**data)
    else:
        profile = persona_for(user_id) if user_id else PERSONAS[0]
    overrides: dict = {}                       # none set: the persona itself is returned (the page matches on it)
    if os.getenv("DEMO_DATA_DAYS"):
        overrides["days"] = int(os.getenv("DEMO_DATA_DAYS"))
    if os.getenv("DEMO_DATA_TARGET"):
        overrides["target"] = float(os.getenv("DEMO_DATA_TARGET"))
    return replace(profile, **overrides).check() if overrides else profile.check()


def generate(user_id: str, today: date, profile: Profile | None = None) -> tuple[list[tuple], float | None, date]:
    """The sample entries for one rider: [(type, amount, category, platform, day_iso)], the target, its start.
    Pure: nothing is written."""
    p = profile or persona_for(user_id)
    rng = random.Random(f"munshi-demo:{user_id}")
    first = today - timedelta(days=p.days)
    last_week_from = today - timedelta(days=7)
    rows: list[tuple] = []
    days = [first + timedelta(days=i) for i in range(p.days)]          # ends yesterday

    rest: set[date] = set()
    for week_start in range(0, p.days, 7):
        week = days[week_start:week_start + 7]
        candidates = [d for d in week if d.weekday() < 5]               # rest on a weekday, not a busy weekend
        for d in rng.sample(candidates, min(p.rest_days_per_week, len(candidates))):
            rest.add(d)

    worked = 0
    for d in days:
        if d not in rest:
            worked += 1
            factor = p.weekday_factor[d.weekday()]
            for name, (lo, hi) in p.platforms.items():
                rows.append(("income", round(rng.uniform(lo, hi) * factor / 10) * 10, "earnings", name, d))
            fuel = rng.uniform(*p.fuel_per_day) * (p.fuel_rise_last_week if d >= last_week_from else 1)
            rows.append(("expense", round(fuel / 10) * 10, "fuel", None, d))
            if rng.random() < p.food_chance:
                rows.append(("expense", round(rng.uniform(*p.food) / 10) * 10, "food", None, d))
            for name, (lo, hi) in p.penalties.items():
                if worked % 10 == 6:
                    rows.append(("expense", round(rng.uniform(lo, hi) / 10) * 10, "penalty", name, d))
        if d.weekday() == 6:
            for name, (lo, hi) in p.weekly_incentive.items():
                rows.append(("income", round(rng.uniform(lo, hi) / 50) * 50, "incentive", name, d))
            if p.weekly_saving:
                rows.append(("saving", p.weekly_saving, "savings", None, d))
    for i, (cat, amount) in enumerate(p.one_off_costs):
        d = days[(i + 1) * len(days) // (len(p.one_off_costs) + 1)]
        rows.append(("expense", amount, cat, None, d))

    for r in rows:   # whatever the profile says, nothing outside what a rider could log
        assert validate.MIN_AMOUNT <= r[1] <= validate.MAX_AMOUNT, r
    target = p.target if p.target else None
    return [(t, a, c, pl, d.isoformat()) for t, a, c, pl, d in rows], target, first


def tag(user_id: str, rows: list[tuple], profile: Profile | None = None) -> list[tuple]:
    """(area, shift) for each row of generate(), as the app would have recorded them. Pure, and uses its own
    random generator, so the amounts are exactly the same as without tags."""
    p = profile or persona_for(user_id)
    rng = random.Random(f"munshi-demo-place:{user_id}")
    day_area: dict[str, str] = {}
    for day in sorted({r[4] for r in rows}):
        busy = p.weekday_factor[date.fromisoformat(day).weekday()] >= 1.2
        weights = [0.7] + [0.3 / (len(p.areas) - 1)] * (len(p.areas) - 1) if busy and len(p.areas) > 1 \
            else [1.0] * len(p.areas)
        day_area[day] = rng.choices(p.areas, weights)[0]
    earning_rank: dict[int, int] = {}
    by_day: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if r[0] == "income" and r[2] == "earnings":
            by_day.setdefault(r[4], []).append(i)
    for idx in by_day.values():
        for rank, i in enumerate(sorted(idx, key=lambda i: -rows[i][1])):
            earning_rank[i] = rank
    earning_shifts = ["Dinner", "Lunch", "Afternoon"]
    cost_shifts = {"fuel": "Morning", "food": "Lunch", "penalty": "Dinner"}
    out = []
    for i, r in enumerate(rows):
        if i in earning_rank:
            out.append((day_area[r[4]], earning_shifts[min(earning_rank[i], len(earning_shifts) - 1)]))
        elif r[0] == "expense" and r[2] in cost_shifts:
            out.append((day_area[r[4]], cost_shifts[r[2]]))
        else:
            out.append((None, None))         # weekly incentive, saving, one-off cost: not earned in one place
    return out


def seed(conn, user_id: str, today: date, profile: Profile | None = None) -> int:
    """Write the sample into the rider's book (once). Returns how many entries were added."""
    if conn.execute("SELECT 1 FROM transactions WHERE user_id = ? AND source = ? LIMIT 1", (user_id, SOURCE)).fetchone():
        return 0
    rows, target, first = generate(user_id, today, profile)
    tags = tag(user_id, rows, profile)
    with conn:
        conn.executemany(
            "INSERT INTO transactions (user_id, type, amount, category, platform, occurred_on, source, area, shift) "
            "VALUES (?,?,?,?,?,?,?,?,?)", [(user_id, *r, SOURCE, *t) for r, t in zip(rows, tags)])
        if target:
            conn.execute("INSERT INTO targets (user_id, amount, effective_from, source) VALUES (?,?,?,?)",
                         (user_id, target, first.isoformat(), SOURCE))
    return len(rows)


def clear(conn, user_id: str) -> int:
    """Remove the rider's sample entries and sample target. Their own entries stay. Returns rows removed."""
    with conn:
        n = conn.execute("DELETE FROM transactions WHERE user_id = ? AND source = ?", (user_id, SOURCE)).rowcount
        conn.execute("DELETE FROM targets WHERE user_id = ? AND source = ?", (user_id, SOURCE))
    return n


def has_sample(conn, user_id: str) -> bool:
    return conn.execute("SELECT 1 FROM transactions WHERE user_id = ? AND source = ? LIMIT 1",
                        (user_id, SOURCE)).fetchone() is not None


def for_new_user(conn, user_id: str, created: bool, today: date) -> int:
    """Fill a just-created rider's book when DEMO_DATA is on. Returns how many entries were added."""
    if not (created and enabled()):
        return 0
    return seed(conn, user_id, today, profile_from_env(user_id))


def describe(profile: Profile) -> dict:
    return asdict(profile)
