"""Approximate area names for Bengaluru points, so a sample rider's places read like a rider would say them.

The dataset has coordinates only. Each point gets the nearest well-known locality centre within 2.5 km, or
"Bengaluru" if none is that close. This is a rough label for demos and tests, not a geocoder.
"""
from .clean import haversine_km

BENGALURU = {
    "Koramangala": (12.9352, 77.6245), "Indiranagar": (12.9719, 77.6412), "HSR Layout": (12.9116, 77.6389),
    "BTM Layout": (12.9166, 77.6101), "Jayanagar": (12.9250, 77.5938), "MG Road": (12.9756, 77.6066),
    "Ulsoor": (12.9817, 77.6200), "Domlur": (12.9610, 77.6387), "Frazer Town": (12.9967, 77.6131),
    "Malleshwaram": (13.0035, 77.5709), "Hebbal": (13.0358, 77.5970), "Marathahalli": (12.9569, 77.7011),
    "Whitefield": (12.9698, 77.7500), "Banashankari": (12.9255, 77.5468), "Rajajinagar": (12.9915, 77.5544),
    "Yeshwanthpur": (13.0285, 77.5409), "RT Nagar": (13.0213, 77.5946), "Kalyan Nagar": (13.0280, 77.6400),
    "CV Raman Nagar": (12.9855, 77.6633), "Bellandur": (12.9304, 77.6784), "Shivajinagar": (12.9857, 77.6057),
    "Basavanagudi": (12.9406, 77.5738), "Sadashivanagar": (13.0068, 77.5813), "Banaswadi": (13.0104, 77.6482),
}


def area_name(lat: float, lon: float, max_km: float = 2.5) -> str:
    name, (alat, alon) = min(BENGALURU.items(), key=lambda kv: haversine_km(lat, lon, *kv[1]))
    return name if haversine_km(lat, lon, alat, alon) <= max_km else "Bengaluru"
