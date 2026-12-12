"""Where and when, without asking: a phone's coordinates and the time turned into words a rider uses.

Everything here is offline: no map or geocoding service is called. (Only a "how far is X" question sends the
rider's rounded position to a map service: app/core/maps.py and app/core/travel.py.)

    city      the nearest big city within its radius ("Bengaluru"), and its state (an id from
              app/knowledge/regions.py), so answers about state laws fit where the rider works
    area      the nearest named locality within AREA_KM ("Koramangala"), for the cities listed in AREAS
    cell      a ~1 km grid square ("12.93,77.62"): a stable key for places that have no name here
    shift     the time band of the day, the same for every rider and every day (see SHIFTS)

The coordinates below are APPROXIMATE centres (to about 1 km), good enough to name a neighbourhood, not to
navigate. Add a city's localities by adding a block to AREAS.
"""
from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt

AREA_KM = 2.5            # a point further than this from every named locality has no area name
COORD_DECIMALS = 3       # stored precision: about 110 m. Enough for an area, not for a doorstep
CELL_DECIMALS = 2        # grid square of about 1.1 km

# (name, state id, lat, lon, radius in km)
CITIES: list[tuple[str, str, float, float, float]] = [
    ("Bengaluru", "karnataka", 12.9716, 77.5946, 30), ("Mysuru", "karnataka", 12.2958, 76.6394, 12),
    ("Mangaluru", "karnataka", 12.9141, 74.8560, 12), ("Hubballi", "karnataka", 15.3647, 75.1240, 12),
    ("Delhi", "delhi", 28.6139, 77.2090, 25), ("Gurugram", "haryana", 28.4595, 77.0266, 15),
    ("Faridabad", "haryana", 28.4089, 77.3178, 12), ("Noida", "uttar-pradesh", 28.5355, 77.3910, 12),
    ("Ghaziabad", "uttar-pradesh", 28.6692, 77.4538, 12), ("Mumbai", "maharashtra", 19.0760, 72.8777, 25),
    ("Thane", "maharashtra", 19.2183, 72.9781, 12), ("Navi Mumbai", "maharashtra", 19.0330, 73.0297, 12),
    ("Pune", "maharashtra", 18.5204, 73.8567, 20), ("Nagpur", "maharashtra", 21.1458, 79.0882, 15),
    ("Hyderabad", "telangana", 17.3850, 78.4867, 28), ("Chennai", "tamil-nadu", 13.0827, 80.2707, 30),
    ("Coimbatore", "tamil-nadu", 11.0168, 76.9558, 15), ("Madurai", "tamil-nadu", 9.9252, 78.1198, 12),
    ("Kolkata", "west-bengal", 22.5726, 88.3639, 22), ("Ahmedabad", "gujarat", 23.0225, 72.5714, 20),
    ("Surat", "gujarat", 21.1702, 72.8311, 15), ("Vadodara", "gujarat", 22.3072, 73.1812, 12),
    ("Jaipur", "rajasthan", 26.9124, 75.7873, 18), ("Jodhpur", "rajasthan", 26.2389, 73.0243, 12),
    ("Udaipur", "rajasthan", 24.5854, 73.7125, 10), ("Lucknow", "uttar-pradesh", 26.8467, 80.9462, 18),
    ("Kanpur", "uttar-pradesh", 26.4499, 80.3319, 15), ("Varanasi", "uttar-pradesh", 25.3176, 82.9739, 12),
    ("Agra", "uttar-pradesh", 27.1767, 78.0081, 12), ("Chandigarh", "chandigarh", 30.7333, 76.7794, 12),
    ("Ludhiana", "punjab", 30.9010, 75.8573, 12), ("Amritsar", "punjab", 31.6340, 74.8723, 12),
    ("Indore", "madhya-pradesh", 22.7196, 75.8577, 15), ("Bhopal", "madhya-pradesh", 23.2599, 77.4126, 15),
    ("Patna", "bihar", 25.5941, 85.1376, 15), ("Ranchi", "jharkhand", 23.3441, 85.3096, 12),
    ("Raipur", "chhattisgarh", 21.2514, 81.6296, 12), ("Bhubaneswar", "odisha", 20.2961, 85.8245, 15),
    ("Guwahati", "assam", 26.1445, 91.7362, 15), ("Kochi", "kerala", 9.9312, 76.2673, 15),
    ("Thiruvananthapuram", "kerala", 8.5241, 76.9366, 12), ("Visakhapatnam", "andhra-pradesh", 17.6868, 83.2185, 15),
    ("Vijayawada", "andhra-pradesh", 16.5062, 80.6480, 12), ("Dehradun", "uttarakhand", 30.3165, 78.0322, 12),
    ("Panaji", "goa", 15.4909, 73.8278, 10),
]

# Named localities per city: approximate centres. A rider hears these names, so use the common spelling.
AREAS: dict[str, dict[str, tuple[float, float]]] = {
    "Bengaluru": {
        "Koramangala": (12.9352, 77.6245), "Indiranagar": (12.9719, 77.6412), "HSR Layout": (12.9116, 77.6389),
        "BTM Layout": (12.9166, 77.6101), "Jayanagar": (12.9250, 77.5938), "MG Road": (12.9756, 77.6066),
        "Ulsoor": (12.9817, 77.6200), "Domlur": (12.9610, 77.6387), "Frazer Town": (12.9967, 77.6131),
        "Malleshwaram": (13.0035, 77.5709), "Hebbal": (13.0358, 77.5970), "Marathahalli": (12.9569, 77.7011),
        "Whitefield": (12.9698, 77.7500), "Banashankari": (12.9255, 77.5468), "Rajajinagar": (12.9915, 77.5544),
        "Yeshwanthpur": (13.0285, 77.5409), "RT Nagar": (13.0213, 77.5946), "Kalyan Nagar": (13.0280, 77.6400),
        "CV Raman Nagar": (12.9855, 77.6633), "Bellandur": (12.9304, 77.6784), "Shivajinagar": (12.9857, 77.6057),
        "Basavanagudi": (12.9406, 77.5738), "Sadashivanagar": (13.0068, 77.5813), "Banaswadi": (13.0104, 77.6482),
    },
    "Delhi": {
        "Connaught Place": (28.6315, 77.2167), "Karol Bagh": (28.6519, 77.1909), "Lajpat Nagar": (28.5677, 77.2433),
        "Saket": (28.5245, 77.2066), "Hauz Khas": (28.5494, 77.2001), "Rajouri Garden": (28.6415, 77.1209),
        "Dwarka": (28.5921, 77.0460), "Rohini": (28.7495, 77.0565), "Laxmi Nagar": (28.6304, 77.2777),
        "Mayur Vihar": (28.6047, 77.2949), "Vasant Kunj": (28.5293, 77.1543),
    },
    "Hyderabad": {
        "Hitech City": (17.4435, 78.3772), "Gachibowli": (17.4401, 78.3489), "Madhapur": (17.4483, 78.3915),
        "Kondapur": (17.4700, 78.3570), "Jubilee Hills": (17.4325, 78.4071), "Banjara Hills": (17.4126, 78.4482),
        "Ameerpet": (17.4375, 78.4482), "Begumpet": (17.4447, 78.4664), "Secunderabad": (17.4399, 78.4983),
        "Kukatpally": (17.4948, 78.3996), "Nallagandla": (17.4710, 78.3101), "Lingampally": (17.4867, 78.3172),
        "Miyapur": (17.4968, 78.3614), "Financial District": (17.4140, 78.3420),
        # Centres from Geoapify (confident matches only), December 2026:
        "Tolichowki": (17.4003, 78.4118), "Mehdipatnam": (17.3946, 78.4393), "Manikonda": (17.4135, 78.3744),
        "Narsingi": (17.3928, 78.3594), "Kothaguda": (17.4587, 78.3661), "Nizampet": (17.5044, 78.3874),
        "Tellapur": (17.4633, 78.2868), "Puppalaguda": (17.4000, 78.3862), "Chandanagar": (17.4948, 78.3288),
        "Masab Tank": (17.4044, 78.4559), "Erragadda": (17.4488, 78.4356), "Uppal": (17.4103, 78.5613),
        "Dilsukhnagar": (17.3710, 78.5258), "Charminar": (17.3616, 78.4746), "Abids": (17.3938, 78.4761),
    },
    "Chennai": {
        "T Nagar": (13.0418, 80.2341), "Anna Nagar": (13.0850, 80.2101), "Nungambakkam": (13.0569, 80.2425),
        "Mylapore": (13.0368, 80.2676), "Adyar": (13.0012, 80.2565), "Velachery": (12.9815, 80.2180),
        "Guindy": (13.0067, 80.2206), "Porur": (13.0382, 80.1565), "Sholinganallur": (12.9010, 80.2279),
        "Tambaram": (12.9249, 80.1000),
    },
}

# Shift bands: minutes from midnight, [start, end). Late night wraps past midnight.
SHIFTS: list[tuple[str, int, int]] = [
    ("Morning", 6 * 60, 11 * 60), ("Lunch", 11 * 60, 15 * 60), ("Afternoon", 15 * 60, 18 * 60),
    ("Dinner", 18 * 60, 23 * 60), ("Late night", 23 * 60, 6 * 60),
]
SHIFT_NAMES = [s[0] for s in SHIFTS]


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


@dataclass(frozen=True)
class Place:
    lat: float              # rounded to COORD_DECIMALS
    lon: float
    cell: str
    city: str | None
    region: str | None      # state id
    area: str | None


def valid(lat, lon) -> bool:
    try:
        return -90 <= float(lat) <= 90 and -180 <= float(lon) <= 180 and not (float(lat) == 0 and float(lon) == 0)
    except (TypeError, ValueError):
        return False


def cell_of(lat: float, lon: float) -> str:
    return f"{round(lat, CELL_DECIMALS):.2f},{round(lon, CELL_DECIMALS):.2f}"


def city_of(lat: float, lon: float) -> tuple[str, str] | None:
    """The city whose radius covers the point most centrally (distance / radius), so a big city's edge, such as
    Dwarka in Delhi, is not given to a smaller neighbour whose centre happens to be nearer."""
    best = min(CITIES, key=lambda c: km(lat, lon, c[2], c[3]) / c[4])
    return (best[0], best[1]) if km(lat, lon, best[2], best[3]) <= best[4] else None


def area_of(lat: float, lon: float, city: str | None) -> str | None:
    areas = AREAS.get(city or "")
    if not areas:
        return None
    name, (alat, alon) = min(areas.items(), key=lambda kv: km(lat, lon, *kv[1]))
    return name if km(lat, lon, alat, alon) <= AREA_KM else None


def locate(lat: float, lon: float, accuracy_m: float | None = None) -> Place:
    """Name a point. A fix less precise than 1.5 km gets a city but no area (it could be the next one over)."""
    lat, lon = round(float(lat), COORD_DECIMALS), round(float(lon), COORD_DECIMALS)
    found = city_of(lat, lon)
    city, region = found if found else (None, None)
    area = area_of(lat, lon, city) if accuracy_m is None or accuracy_m <= 1500 else None
    return Place(lat, lon, cell_of(lat, lon), city, region, area)


# ------------------------------------------------------------------ a spoken area name, as speech-to-text spells it
def sound_key(name: str) -> str:
    """A spelling-blind key: 'Madhapur', 'madapur' and 'Madha pur' agree, as do 'Nallagandla' and 'nala gandla',
    'Hitech City' and 'hi-tec city', 'Tolichowki' and 'towli chowky'. Letters only, ee/oo/ow/y/w read as
    i/u/o/i/v, an h after a consonant dropped, doubled letters merged."""
    s = "".join(c for c in name.lower() if c.isalpha())
    for heard, meant in (("ee", "i"), ("oo", "u"), ("ow", "o"), ("y", "i"), ("w", "v")):   # 'chowky' = 'chowki'
        s = s.replace(heard, meant)
    s = "".join(c for i, c in enumerate(s) if not (c == "h" and i > 0 and s[i - 1] not in "aeiou"))
    return "".join(c for i, c in enumerate(s) if i == 0 or c != s[i - 1])


def match_area(spoken: str, city: str | None, cutoff: float = 0.85) -> str | None:
    """The named area of `city` that `spoken` sounds like, or None. Only a whole-name match: "Madhapur metro
    station" is not an area name, and is left to the map service."""
    from difflib import SequenceMatcher
    key = sound_key(spoken)
    if len(key) < 4:
        return None
    best, score = None, 0.0
    for name in AREAS.get(city or "", {}):
        r = SequenceMatcher(None, key, sound_key(name)).ratio()
        if r > score:
            best, score = name, r
    return best if score >= cutoff else None


def shift_of(minute_of_day: int) -> str:
    for name, start, end in SHIFTS:
        if (start <= minute_of_day < end) if start < end else (minute_of_day >= start or minute_of_day < end):
            return name
    raise ValueError(minute_of_day)

