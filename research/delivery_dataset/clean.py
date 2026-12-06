"""Read and clean the Zomato delivery dataset (data/Zomato Dataset.csv). Standard library only.

Research code: the app never imports anything under research/, and data/ is left out of the Docker image and
the Space upload, so nothing here reaches riders.

What cleaning does, and why (see REPORT.md for the evidence):
  * trims spaces and turns the text "NaN" into a real missing value;
  * reads order times written as a fraction of a day (0.791666667 = 19:00, a spreadsheet export slip);
  * takes the restaurant coordinates as absolute values (431 rows have a minus sign) and drops zeros;
  * takes the city from the rider id (BANGRES07DEL02 = Bengaluru, restaurant 07, rider 02), because the City
    column only says Metropolitian / Urban / Semi-Urban;
  * drops ratings above 5.
Rows are kept even when a field is missing; each use decides what it needs.
"""
import csv
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CSV = ROOT / "data" / "Zomato Dataset.csv"

CITY_CODES = {
    "AGR": "Agra", "ALH": "Prayagraj", "AURG": "Aurangabad", "BANG": "Bengaluru", "BHP": "Bhopal",
    "CHEN": "Chennai", "COIMB": "Coimbatore", "DEH": "Dehradun", "GOA": "Goa", "HYD": "Hyderabad",
    "INDO": "Indore", "JAP": "Jaipur", "KNP": "Kanpur", "KOC": "Kochi", "KOL": "Kolkata", "LUDH": "Ludhiana",
    "MUM": "Mumbai", "MYS": "Mysuru", "PUNE": "Pune", "RANCHI": "Ranchi", "SUR": "Surat", "VAD": "Vadodara",
}
_RIDER_ID = re.compile(r"^([A-Z]+?)RES(\d+)DEL(\d+)$")


@dataclass
class Order:
    id: str
    rider: str
    city: str | None
    restaurant: str | None          # "<CITY>-<restaurant number>", from the rider id
    age: int | None
    rating: float | None
    rest_lat: float | None
    rest_lon: float | None
    drop_lat: float | None
    drop_lon: float | None
    day: date | None
    ordered: time | None
    picked: time | None
    weather: str | None
    traffic: str | None
    vehicle_condition: int | None
    order_type: str | None
    vehicle: str | None
    stacked: int | None             # multiple_deliveries: other orders carried at the same time
    festival: bool | None
    city_type: str | None
    minutes: int | None             # Time_taken (min)

    @property
    def distance_km(self) -> float | None:
        if None in (self.rest_lat, self.rest_lon, self.drop_lat, self.drop_lon):
            return None
        return haversine_km(self.rest_lat, self.rest_lon, self.drop_lat, self.drop_lon)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def _text(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if v in ("", "NaN", "nan") else v


def _int(v):
    v = _text(v)
    try:
        return int(float(v)) if v is not None else None
    except ValueError:
        return None


def _float(v):
    v = _text(v)
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def parse_time(v: str | None) -> time | None:
    """'19:05' or a fraction of a day ('0.791666667' = 19:00; '1' = midnight)."""
    v = _text(v)
    if v is None:
        return None
    if ":" in v:
        try:
            return datetime.strptime(v, "%H:%M").time()
        except ValueError:
            return None
    try:
        frac = float(v)
    except ValueError:
        return None
    if not 0 <= frac <= 1:
        return None
    minutes = round(frac * 24 * 60) % (24 * 60)
    return time(minutes // 60, minutes % 60)


def parse_day(v: str | None) -> date | None:
    v = _text(v)
    try:
        return datetime.strptime(v, "%d-%m-%Y").date() if v else None
    except ValueError:
        return None


def _coord(v) -> float | None:
    f = _float(v)
    return None if f is None or abs(f) < 1 else abs(f)


def parse_row(row: dict) -> Order:
    rider = _text(row["Delivery_person_ID"]) or ""
    m = _RIDER_ID.match(rider)
    code = m.group(1) if m else None
    rating = _float(row["Delivery_person_Ratings"])
    festival = _text(row["Festival"])
    rest_lat, rest_lon = _coord(row["Restaurant_latitude"]), _coord(row["Restaurant_longitude"])
    return Order(
        id=_text(row["ID"]) or "", rider=rider, city=CITY_CODES.get(code) if code else None,
        restaurant=f"{code}-{m.group(2)}" if m else None,
        age=_int(row["Delivery_person_Age"]), rating=rating if rating is not None and rating <= 5 else None,
        rest_lat=rest_lat, rest_lon=rest_lon,
        drop_lat=_coord(row["Delivery_location_latitude"]) if rest_lat else None,
        drop_lon=_coord(row["Delivery_location_longitude"]) if rest_lon else None,
        day=parse_day(row["Order_Date"]), ordered=parse_time(row["Time_Orderd"]),
        picked=parse_time(row["Time_Order_picked"]),
        weather=_text(row["Weather_conditions"]), traffic=_text(row["Road_traffic_density"]),
        vehicle_condition=_int(row["Vehicle_condition"]), order_type=_text(row["Type_of_order"]),
        vehicle=_text(row["Type_of_vehicle"]), stacked=_int(row["multiple_deliveries"]),
        festival=None if festival is None else festival == "Yes", city_type=_text(row["City"]),
        minutes=_int(row["Time_taken (min)"]),
    )


def load(path: str | Path = DEFAULT_CSV) -> list[Order]:
    with open(path, newline="", encoding="utf-8") as f:
        return [parse_row(r) for r in csv.DictReader(f)]
