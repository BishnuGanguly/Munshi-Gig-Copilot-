"""Place search and road distance from Geoapify (https://www.geoapify.com), for "how far is X" questions.

Switched on by GEOAPIFY_API_KEY (a Space secret, never in code). Without it `get_maps()` is None and the
question gets a plain "not set up" answer. Three calls, each one plain HTTPS GET:

  search(text, near)   the place the rider named: the best-sounding good match within 30 km of them, else
                       the most confident one in India; weak matches never (see `search`)
  route(a, b)          road distance and time (car routing: the demo does not need two-wheeler modes)
  reverse(lat, lon)    the name of where the rider is, in any city ("where am I")

The rider's position is sent rounded to 3 decimals (about 110 m), and only when they ask such a question.
Answers are cached in memory for a while, so a repeated question costs no request (the free plan allows
3,000 requests a day). Any failure raises MapsError; the caller says so, or falls back to a straight line.
"""
import logging
import os
import threading
import time
from dataclasses import dataclass

import httpx

log = logging.getLogger("munshi.maps")

BASE = "https://api.geoapify.com/v1"
SEARCH_RADIUS_KM = 50            # a rider asks about places in their own city, not another state
CACHE_SECONDS = 6 * 3600
CACHE_MAX = 500


NEARBY_KM = 30                   # first look this close to the rider: their own part of the city
RESULTS = 5
MIN_CONFIDENCE = 0.5             # Geoapify's own 0..1: below this it matched only part of the text...
SURE_NAME = 0.8                  # ...so the result is used only if its name clearly sounds like what was said


def name_match(spoken: str, found: "Found") -> float:
    """How much a result's name sounds like what the rider said, 0..1 (spelling-blind: places.sound_key)."""
    from difflib import SequenceMatcher

    from .places import sound_key
    key = sound_key(spoken)
    best = 0.0
    for name in (found.name, found.suburb):
        other = sound_key(name)
        if not key or not other:
            continue
        if key in other or other in key:
            best = max(best, min(len(key), len(other)) / max(len(key), len(other)) * 0.5 + 0.5)
        best = max(best, SequenceMatcher(None, key, other).ratio())
    return best


class MapsError(RuntimeError):
    """The map service could not answer (no network, refused key, over the daily limit, bad reply)."""


@dataclass(frozen=True)
class Found:
    name: str                    # what to call it: "Koramangala", "Phoenix Marketcity"
    lat: float
    lon: float
    suburb: str = ""
    city: str = ""
    formatted: str = ""          # the full address line
    confidence: float = 1.0      # Geoapify's own 0..1; low means it guessed

    def label(self) -> str:
        """The name with its area and city, without repeating one: "Phoenix Marketcity, Mahadevapura, Bengaluru"."""
        parts = []
        for p in (self.name, self.suburb, self.city):
            if p and p.lower() not in (x.lower() for x in parts):
                parts.append(p)
        return ", ".join(parts) or self.formatted


class Geoapify:
    name = "geoapify"

    def __init__(self, api_key: str | None = None, timeout: float = 6.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.api_key = api_key or os.getenv("GEOAPIFY_API_KEY", "")
        self.client = httpx.Client(timeout=timeout, transport=transport)
        self._cache: dict = {}
        self._lock = threading.Lock()
        self.requests = 0                    # how many calls went out (tests, and the log)

    # ---------------------------------------------------------------- plumbing
    def _get(self, path: str, params: dict) -> dict:
        key = (path, tuple(sorted(params.items())))
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < CACHE_SECONDS:
                return hit[1]
        self.requests += 1
        try:
            r = self.client.get(f"{BASE}/{path}", params={**params, "apiKey": self.api_key})
        except httpx.HTTPError as exc:
            raise MapsError(f"could not reach the map service: {type(exc).__name__}") from None
        if r.status_code != 200:
            # Never log the URL: it carries the key.
            raise MapsError(f"the map service answered {r.status_code}")
        try:
            body = r.json()
        except ValueError:
            raise MapsError("the map service sent something that is not JSON") from None
        with self._lock:
            if len(self._cache) >= CACHE_MAX:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = (now, body)
        return body

    @staticmethod
    def _found(p: dict) -> Found | None:
        try:
            lat, lon = float(p["lat"]), float(p["lon"])
        except (KeyError, TypeError, ValueError):
            return None
        rank = p.get("rank") or {}
        name = p.get("name") or p.get("suburb") or p.get("district") or p.get("address_line1") or ""
        return Found(name=str(name), lat=lat, lon=lon, suburb=str(p.get("suburb") or p.get("district") or ""),
                     city=str(p.get("city") or p.get("county") or ""), formatted=str(p.get("formatted") or ""),
                     confidence=float(rank.get("confidence", 1.0) or 0.0))

    # ---------------------------------------------------------------- the three questions
    def search(self, text: str, near: tuple[float, float]) -> Found | None:
        """The place the rider named: among up to 5 matches within NEARBY_KM of them, the one whose name sounds
        most like what they said ("hi-tech city" is HITEC City, not a shop called "Hi-Fi"); if none is close,
        the most confident match anywhere in India (the caller says how far away it is). A weak match is never
        used: Geoapify gives "RK Society road" nearby for "RK beach vizag", with confidence 0."""
        lat, lon = round(near[0], 3), round(near[1], 3)         # ~100 m: enough, and the cache can hit
        for scope, order in ((f"circle:{lon},{lat},{NEARBY_KM * 1000}", lambda f: (name_match(text, f), f.confidence)),
                             ("countrycode:in", lambda f: (f.confidence, name_match(text, f)))):
            body = self._get("geocode/search", {"text": text, "format": "json", "limit": RESULTS, "lang": "en",
                                                "filter": scope, "bias": f"proximity:{lon},{lat}"})
            found = [f for f in (self._found(p) for p in body.get("results") or [])
                     if f is not None and (f.confidence >= MIN_CONFIDENCE or name_match(text, f) >= SURE_NAME)]
            if found:
                return max(found, key=order)
        return None

    def route(self, a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
        """(metres, seconds) by road."""
        body = self._get("routing", {"waypoints": f"{a[0]:.3f},{a[1]:.3f}|{b[0]:.5f},{b[1]:.5f}", "mode": "drive"})
        try:
            props = body["features"][0]["properties"]
            return float(props["distance"]), float(props["time"])
        except (KeyError, IndexError, TypeError, ValueError):
            raise MapsError("the map service found no road route") from None

    def reverse(self, lat: float, lon: float) -> Found | None:
        body = self._get("geocode/reverse", {"lat": f"{lat:.3f}", "lon": f"{lon:.3f}", "format": "json", "lang": "en"})
        for p in body.get("results") or []:
            p = {**p, "name": p.get("suburb") or p.get("district") or p.get("name")}   # an area, not a shop
            found = self._found(p)
            if found is not None:
                return found
        return None


_maps: Geoapify | None = None
_maps_key = ""


def get_maps() -> Geoapify | None:
    """The configured map service, or None when GEOAPIFY_API_KEY is not set."""
    global _maps, _maps_key
    key = os.getenv("GEOAPIFY_API_KEY", "").strip()
    if not key:
        return None
    if _maps is None or key != _maps_key:
        _maps, _maps_key = Geoapify(key), key
    return _maps
