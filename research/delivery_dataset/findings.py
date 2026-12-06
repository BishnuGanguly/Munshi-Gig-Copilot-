"""What the dataset really captures: realism checks, then the insights it can support. Prints Markdown.

    python -m research.delivery_dataset.findings                 # uses data/Zomato Dataset.csv
    python -m research.delivery_dataset.findings path/to.csv

The numbers in REPORT.md come from this script; run it again if the data changes.
"""
import sys
from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean

from . import clean
from .areas import area_name

TRAFFIC = ["Low", "Medium", "High", "Jam"]


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}%" if d else "-"


def _strat_effect(orders, group, base, target) -> float | None:
    """Mean extra minutes of `target` over `base` within each traffic level (hour of day decides traffic in this
    dataset, so this compares like with like), averaged over levels weighted by the target's count."""
    diffs, weights = [], []
    for t in TRAFFIC:
        a = [o.minutes for o in orders if o.traffic == t and group(o) == base and o.minutes]
        b = [o.minutes for o in orders if o.traffic == t and group(o) == target and o.minutes]
        if len(a) >= 30 and len(b) >= 30:
            diffs.append(mean(b) - mean(a))
            weights.append(len(b))
    return sum(d * w for d, w in zip(diffs, weights)) / sum(weights) if weights else None


def realism(orders) -> list[str]:
    out = ["## Realism checks", ""]
    days = {o.day for o in orders if o.day}
    riders = {o.rider for o in orders}
    out.append(f"- {len(orders):,} orders, {len(riders):,} rider ids, {len({o.city for o in orders if o.city})} cities, "
               f"{len(days)} dates from {min(days)} to {max(days)}.")

    by_city_day = defaultdict(set)
    for o in orders:
        if o.weather and o.city and o.day:
            by_city_day[(o.city, o.day)].add(o.weather)
    all_six = sum(1 for w in by_city_day.values() if len(w) == 6)
    kochi_sand = sum(1 for o in orders if o.city == "Kochi" and o.weather == "Sandstorms")
    out.append(f"- **Weather is random:** {_pct(all_six, len(by_city_day))} of city-days have all six weather types on "
               f"the same day; Kochi has {kochi_sand} 'Sandstorms' orders.")

    hour_traffic = defaultdict(Counter)
    for o in orders:
        if o.ordered and o.traffic:
            hour_traffic[o.ordered.hour][o.traffic] += 1
    single = sum(1 for c in hour_traffic.values() if max(c.values()) / sum(c.values()) > 0.99)
    out.append(f"- **Traffic is fixed by the hour:** in {single} of {len(hour_traffic)} hours one traffic level covers "
               f"over 99% of orders, so traffic adds nothing beyond the time of day.")

    same = [o for o in orders if o.rest_lat and o.drop_lat]
    equal = sum(1 for o in same if round(o.drop_lat - o.rest_lat, 6) == round(o.drop_lon - o.rest_lon, 6))
    out.append(f"- **Drop-off points are generated:** {_pct(equal, len(same))} sit at the restaurant plus the same "
               f"offset north and east, so delivery distances are not real.")

    per_day = Counter((o.rider, o.day) for o in orders)
    per_rider = Counter(o.rider for o in orders)
    out.append(f"- **Each rider is thin:** at most {max(per_day.values())} orders per rider per day and at most "
               f"{max(per_rider.values())} in total, so a rider's full shift or waiting time cannot be rebuilt.")

    vehicles = defaultdict(set)
    for o in orders:
        if o.vehicle:
            vehicles[o.rider].add(o.vehicle)
    multi = sum(1 for v in vehicles.values() if len(v) > 1)
    out.append(f"- **Vehicle changes order to order:** {_pct(multi, len(vehicles))} of riders use more than one vehicle type.")

    odd = sum(1 for o in orders if o.day and o.day.day % 2)
    out.append(f"- **Odd dates carry more orders** ({odd:,} vs {len(orders) - odd:,} on even dates), a sampling "
               f"artefact, so the weekday pattern can't be trusted.")

    fest_days = {o.day for o in orders if o.festival}
    out.append(f"- **Festival is a per-order flag:** it appears on {len(fest_days)} different dates, not on real "
               f"festival days only.")

    waits = Counter(_minutes_between(o.ordered, o.picked) for o in orders if o.ordered and o.picked)
    top = ", ".join(f"{k} min" for k, _ in waits.most_common(3))
    out.append(f"- **Restaurant wait is one of three values** ({top}), in near-equal shares.")

    good = [o for o in orders if o.rest_lat]
    out.append(f"- **What looks real:** restaurant coordinates fall inside the right cities "
               f"({len(good):,} rows with usable coordinates, {len({(o.rest_lat, o.rest_lon) for o in good})} restaurant "
               f"points), and the order times have a believable shape.")
    return out


def _minutes_between(a, b) -> int:
    d = (b.hour * 60 + b.minute) - (a.hour * 60 + a.minute)
    return d % (24 * 60)


def insights(orders) -> list[str]:
    out = ["", "## What the data can say (with the caveats above)", ""]
    timed = [o for o in orders if o.ordered]
    hours = Counter(o.ordered.hour for o in timed)
    dinner = sum(n for h, n in hours.items() if 17 <= h <= 23)
    morning = sum(n for h, n in hours.items() if 8 <= h <= 11)
    out.append(f"1. **When orders come:** {_pct(dinner, len(timed))} between 5pm and midnight, "
               f"{_pct(morning, len(timed))} between 8 and 11am, and only {_pct(len(timed) - dinner - morning, len(timed))} "
               f"from noon to 5pm. Busiest hours: "
               + ", ".join(f"{h}:00" for h, _ in hours.most_common(3)) + ".")

    by_traffic = {t: mean([o.minutes for o in orders if o.traffic == t and o.minutes]) for t in TRAFFIC}
    out.append("2. **Evening jams cost time:** average delivery takes "
               + ", ".join(f"{by_traffic[t]:.0f} min ({t})" for t in TRAFFIC)
               + ". Jam is 7pm to 9pm in this data, so the busiest hours are also the slowest.")

    stack = {}
    for k in range(4):
        m = [o.minutes for o in orders if o.stacked == k and o.minutes]
        stack[k] = (mean(m), len(m))
    out.append("3. **Carrying orders together:** trips marked with " + ", ".join(
        f"{k} multiple deliveries take {stack[k][0]:.0f} min" for k in range(4)) + ". The column is undocumented "
        "(it is unclear whether the count includes the order itself), so the time per order can't be pinned down; "
        "the jump from 1 to 2 is the clear signal.")

    vc = _strat_effect(orders, lambda o: o.vehicle_condition, 2, 0)
    out.append(f"4. **Vehicle upkeep:** a vehicle in the worst condition (0) takes {vc:+.1f} min per order compared "
               f"with condition 2 at the same traffic level. Over 15 orders that is about {15 * vc:.0f} minutes a day.")

    fest = _strat_effect(orders, lambda o: o.festival, False, True)
    out.append(f"5. **Festival orders:** {fest:+.1f} min per order at the same traffic level.")

    by_vehicle = {v: mean([o.minutes for o in orders if o.vehicle == v and o.minutes])
                  for v in ("motorcycle", "scooter", "electric_scooter")}
    out.append("6. **Vehicle type:** " + ", ".join(f"{v.replace('_', ' ')} {m:.1f} min" for v, m in by_vehicle.items()) + ".")

    bands = {"below 4.5": lambda r: r < 4.5, "4.5-4.8": lambda r: 4.5 <= r < 4.8, "4.8 and up": lambda r: r >= 4.8}
    rating = {b: mean([o.minutes for o in orders if o.rating and f(o.rating) and o.minutes]) for b, f in bands.items()}
    out.append("7. **Ratings and speed:** average minutes by rider rating: "
               + ", ".join(f"{b}: {m:.0f}" for b, m in rating.items()) + ".")

    waits = [_minutes_between(o.ordered, o.picked) for o in orders if o.ordered and o.picked]
    out.append(f"8. **Waiting at the restaurant:** {mean(waits):.0f} min on average from order to pickup; over 15 orders "
               f"that is about {15 * mean(waits) / 60:.1f} hours a day.")

    blr = [o for o in orders if o.city == "Bengaluru" and o.rest_lat]
    areas = Counter(area_name(o.rest_lat, o.rest_lon) for o in blr)
    out.append(f"9. **Bengaluru restaurant areas** ({len(blr):,} orders, {len({o.restaurant for o in blr})} restaurants): "
               + ", ".join(f"{a} {_pct(n, len(blr))}" for a, n in areas.most_common(6)) + ".")
    return out


def main(argv: list[str]) -> int:
    orders = clean.load(argv[1]) if len(argv) > 1 else clean.load()
    print(f"# Zomato delivery dataset: findings ({datetime.now():%d %b %Y})\n")
    print("\n".join(realism(orders) + insights(orders)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
