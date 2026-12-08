"""Location and time from the app: naming places offline, checking what the phone sends, storing it with each
message (and in pings between messages), and the rider's controls."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.core import dates, db, places, presence
from app.main import create_app

NOW = datetime(2026, 12, 8, 19, 30, tzinfo=dates.IST)          # a Tuesday evening: the Dinner shift
KORAMANGALA = {"lat": 12.93521, "lon": 77.62448, "accuracy_m": 30}


def rows(conn, user="u"):
    return [dict(r) for r in conn.execute("SELECT * FROM presence WHERE user_id = ? ORDER BY id", (user,))]


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.ensure_user(c, "u")
    return c


# ---------------------------------------------------------------- naming places, offline
@pytest.mark.parametrize("lat,lon,city,region,area", [
    (12.9352, 77.6245, "Bengaluru", "karnataka", "Koramangala"),
    (28.5921, 77.0460, "Delhi", "delhi", "Dwarka"),               # a big city's edge stays in that city
    (28.4595, 77.0266, "Gurugram", "haryana", None),              # a city with no named localities yet
    (12.9249, 80.1000, "Chennai", "tamil-nadu", "Tambaram"),
    (17.4435, 78.3772, "Hyderabad", "telangana", "Hitech City"),
    (51.5072, -0.1276, None, None, None),                          # outside India: no city, nothing guessed
])
def test_points_are_named_with_city_state_and_area(lat, lon, city, region, area):
    p = places.locate(lat, lon)
    assert (p.city, p.region, p.area) == (city, region, area)


def test_every_named_locality_is_found_where_it_is_listed():
    from app.knowledge import regions
    assert all(c[1] in regions.REGIONS for c in places.CITIES)
    for city, areas in places.AREAS.items():
        for name, (lat, lon) in areas.items():
            assert (places.locate(lat, lon).city, places.locate(lat, lon).area) == (city, name)


def test_a_rough_fix_gets_a_city_but_no_area_and_coordinates_are_rounded():
    p = places.locate(12.935212, 77.624489, accuracy_m=3000)
    assert p.city == "Bengaluru" and p.area is None
    assert (p.lat, p.lon) == (12.935, 77.624)                      # about 110 m: an area, not a doorstep


@pytest.mark.parametrize("hhmm,shift", [("05:59", "Late night"), ("06:00", "Morning"), ("10:59", "Morning"),
                                        ("11:00", "Lunch"), ("15:00", "Afternoon"), ("18:00", "Dinner"),
                                        ("22:59", "Dinner"), ("23:00", "Late night"), ("00:30", "Late night")])
def test_shift_bands(hhmm, shift):
    h, m = map(int, hhmm.split(":"))
    assert places.shift_of(h * 60 + m) == shift


# ---------------------------------------------------------------- what the phone sends
def test_nothing_sent_is_no_location():
    assert presence.parse() is None and presence.parse("", "") is None


@pytest.mark.parametrize("args,problem", [
    (("abc", "77.6"), "must be a number"),
    (("12.9", None), "must both be given"),
    (("95", "77.6"), "real coordinates"),
    (("0", "0"), "real coordinates"),                              # what a broken GPS reports
    (("12.9", "77.6", "9000"), "accuracy_m"),
])
def test_bad_locations_are_refused_with_the_reason(args, problem):
    with pytest.raises(presence.LocationError, match=problem):
        presence.parse(*args)


def test_a_stale_fix_is_refused_by_the_phone_s_own_clock():
    now = datetime(2026, 12, 8, 14, 0, tzinfo=dates.IST)
    old_ms = int((now - timedelta(minutes=20)).timestamp() * 1000)
    with pytest.raises(presence.LocationError, match="too old"):
        presence.parse("12.9", "77.6", "20", str(old_ms), now.isoformat())
    fresh_ms = int((now - timedelta(minutes=2)).timestamp() * 1000)
    assert presence.parse("12.9", "77.6", "20", str(fresh_ms), now.isoformat())["accuracy_m"] == 20


def test_the_phone_s_clock_and_zone_are_read_safely():
    assert presence.parse_device_time("2026-12-08T14:12:10.123Z").utcoffset() == timedelta(0)
    assert presence.parse_device_time("1796731200000").year == 2026          # epoch milliseconds
    assert presence.parse_device_time("yesterday") is None and presence.parse_device_time("2026-12-08T10:00") is None
    assert presence.clean_tz("Asia/Kolkata") == "Asia/Kolkata" and presence.clean_tz("America/Argentina/Buenos_Aires")
    assert presence.clean_tz("<script>") is None and presence.clean_tz("x" * 80) is None


# ---------------------------------------------------------------- storing it
def test_every_message_records_when_even_without_location(conn):
    row_id, place = presence.record(conn, "u", NOW, "message", None, "2026-12-08T14:00:01Z", "Asia/Kolkata")
    r = rows(conn)[0]
    assert row_id and place is None
    assert (r["day"], r["minute"], r["kind"], r["lat"], r["device_tz"]) == ("2026-12-08", 19 * 60 + 30, "message", None, "Asia/Kolkata")
    assert r["device_time"] == "2026-12-08T14:00:01+00:00" and r["at"] == "2026-12-08T19:30:00+05:30"


def test_a_shared_location_is_stored_rounded_and_named_and_sets_the_rider_s_state(conn):
    _, place = presence.record(conn, "u", NOW, "message", KORAMANGALA)
    r = rows(conn)[0]
    assert (r["lat"], r["lon"], r["accuracy_m"], r["cell"]) == (12.935, 77.624, 30, place.cell)
    assert (r["city"], r["area"], r["region"]) == ("Bengaluru", "Koramangala", "karnataka")
    assert db.get_region(conn, "u") == "karnataka"           # state-law answers now fit where they work
    assert presence.now_label(place, NOW) == {"city": "Bengaluru", "area": "Koramangala", "shift": "Dinner"}


def test_pings_are_dropped_until_the_rider_moves_or_time_passes(conn):
    assert presence.record(conn, "u", NOW, "ping", KORAMANGALA)[0]
    assert presence.record(conn, "u", NOW + timedelta(seconds=60), "ping", KORAMANGALA)[0] is None
    moved = {"lat": 12.9719, "lon": 77.6412, "accuracy_m": 30}                     # Indiranagar, ~4 km away
    assert presence.record(conn, "u", NOW + timedelta(seconds=90), "ping", moved)[0]
    assert presence.record(conn, "u", NOW + timedelta(minutes=5), "ping", moved)[0]
    assert presence.record(conn, "u", NOW, "ping", None) == (None, None)            # a ping needs a place
    assert [r["area"] for r in rows(conn)] == ["Koramangala", "Indiranagar", "Indiranagar"]


def test_a_day_is_capped_and_old_rows_are_deleted(conn, monkeypatch):
    presence.record(conn, "u", NOW - timedelta(days=presence.RETENTION_DAYS + 5), "message")
    presence.record(conn, "u", NOW, "message")
    assert [r["day"] for r in rows(conn)] == ["2026-12-08"]
    monkeypatch.setattr(presence, "MAX_ROWS_PER_DAY", 2)
    presence.record(conn, "u", NOW, "message")
    assert presence.record(conn, "u", NOW, "message")[0] is None and len(rows(conn)) == 2


def test_sample_rows_do_not_change_the_rider_s_state(conn):
    presence.record(conn, "u", NOW, "message", KORAMANGALA, source="demo")
    assert db.get_region(conn, "u") is None


def test_forgetting_deletes_places_but_keeps_message_times(conn):
    presence.record(conn, "u", NOW, "ping", KORAMANGALA)
    presence.record(conn, "u", NOW, "message", KORAMANGALA)
    assert presence.forget(conn, "u") == 2
    left = rows(conn)
    assert [(r["kind"], r["lat"], r["area"], r["minute"]) for r in left] == [("message", None, None, 19 * 60 + 30)]


def test_migration_8_adds_presence():
    c = db.connect(":memory:")
    assert db.SCHEMA_VERSION >= 8 and c.execute("SELECT name FROM sqlite_master WHERE name = 'presence'").fetchone()


# ---------------------------------------------------------------- with a message
def test_a_message_carries_its_place_and_time_without_the_rider_saying_it():
    c = db.connect(":memory:")
    r = pipeline.process(c, "u", text="namaste", voice="never", location=KORAMANGALA,
                         device_time="2026-12-08T14:00:00Z", device_tz="Asia/Kolkata")
    assert r.place["city"] == "Bengaluru" and r.place["area"] == "Koramangala" and r.place["shift"] in places.SHIFT_NAMES
    row = rows(c)[0]
    assert row["message_id"] == r.message_id and row["device_tz"] == "Asia/Kolkata"


def test_a_bad_location_never_blocks_the_message():
    c = db.connect(":memory:")
    r = pipeline.process(c, "u", text="namaste", voice="never", location={"lat": "999", "lon": "1"})
    assert r.reply_user_language and any(w.startswith("location_ignored") for w in r.warnings)
    assert rows(c)[0]["lat"] is None                                    # the time is still recorded


def test_the_state_the_app_names_wins_over_the_location():
    c = db.connect(":memory:")
    pipeline.process(c, "u", text="namaste", voice="never", location=KORAMANGALA, region="Delhi")
    assert db.get_region(c, "u") == "delhi"


# ---------------------------------------------------------------- the API
@pytest.fixture
def client():
    return TestClient(create_app(":memory:"))


def test_process_accepts_location_and_time_fields(client):
    r = client.post("/process", data={"user_id": "u", "text": "namaste", "lat": "12.9352", "lon": "77.6245",
                                      "accuracy_m": "25", "device_time": "2026-12-08T14:00:00Z",
                                      "device_tz": "Asia/Kolkata"}).json()
    assert r["place"]["area"] == "Koramangala"
    plain = client.post("/process", data={"user_id": "u", "text": "namaste"}).json()
    assert plain["place"]["city"] is None and plain["place"]["shift"] in places.SHIFT_NAMES


def test_location_pings(client):
    assert client.post("/location", data={"user_id": "nobody", "lat": "12.9", "lon": "77.6"}).json() == \
        {"stored": False, "reason": "unknown rider"}                   # pings cannot create riders
    client.post("/process", data={"user_id": "u", "text": "namaste"})
    first = client.post("/location", data={"user_id": "u", "lat": "12.9352", "lon": "77.6245", "accuracy_m": "20"}).json()
    assert first["stored"] is True and first["area"] == "Koramangala"
    assert client.post("/location", data={"user_id": "u", "lat": "12.9352", "lon": "77.6245"}).json()["stored"] is False
    assert client.post("/location", data={"user_id": "u", "lat": "north", "lon": "77.6"}).status_code == 400
    assert client.post("/location/forget", data={"user_id": "u"}).json()["removed"] == 1


def test_the_page_asks_before_sharing_and_sends_time_with_every_message():
    html = TestClient(create_app(":memory:")).get("/").text
    assert 'id="shareloc" type="checkbox">' in html                     # off until the rider turns it on
    assert 'fetch("/location"' in html and 'fetch("/location/forget"' in html
    assert "addTime(form);" in html and "addFix(form);" in html
    assert "navigator.geolocation.watchPosition" in html and "innerHTML" not in html
