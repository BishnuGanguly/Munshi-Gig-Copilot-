""""How far is X, and is it worth it?": the Geoapify client (app/core/maps.py) and the answer (app/core/travel.py).

Geoapify is never called: an httpx MockTransport answers with replies shaped like Geoapify's documented ones
(format=json for geocoding, GeoJSON for routing), and records what was asked.
"""
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import brain, dates, db, maps, places, presence, tools, travel
from app.core.actions import REGISTRY
from app.core.brain import Renderer, Understander
from app.core.registry import Context
from app.main import create_app
from tests.fakes import FakeProvider, rendering

NOW = datetime(2026, 11, 25, 18, 30, tzinfo=dates.IST)
INDIRANAGAR = (12.97194, 77.64121)                 # where the rider is
KORAMANGALA = {"name": "Koramangala", "suburb": "Koramangala", "city": "Bengaluru", "county": "Bangalore South",
               "lat": 12.93521, "lon": 77.62448, "result_type": "suburb",
               "formatted": "Koramangala, Bengaluru - 560034, Karnataka, India",
               "rank": {"importance": 0.6, "confidence": 1, "match_type": "full_match"}}
FORUM_MALL = {"name": "Nexus Koramangala", "street": "Hosur Road", "city": "Bengaluru", "lat": 12.93455,
              "lon": 77.61130, "result_type": "amenity",
              "formatted": "Nexus Koramangala, Hosur Road, Bengaluru - 560029, Karnataka, India",
              "rank": {"confidence": 0.9}}
WHITEFIELD = {"name": "Phoenix Marketcity", "suburb": "Mahadevapura", "city": "Bengaluru", "lat": 12.99569,
              "lon": 77.69614, "formatted": "Phoenix Marketcity, Whitefield Road, Mahadevapura, Bengaluru, India",
              "rank": {"confidence": 0.95}}
ROUTE = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {
    "mode": "drive", "units": "metric", "distance": 6234, "distance_units": "meters", "time": 1032.7}}]}


class FakeGeoapify:
    """Answers like Geoapify. `search` maps the query text to a result (or None); every request is kept."""

    def __init__(self, search=None, route=ROUTE, reverse=None, status=200):
        self.search, self.route, self.reverse, self.status = search or {}, route, reverse, status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"statusCode": self.status, "message": "Invalid apiKey"})
        path, q = request.url.path, request.url.params
        if path == "/v1/geocode/search":
            hits = self.search.get(q["text"]) or []
            hits = hits if isinstance(hits, list) else [hits]
            if q["filter"].startswith("circle:"):                  # like Geoapify: only results inside the circle
                lon, lat, metres = (float(x) for x in q["filter"][7:].split(","))
                hits = [h for h in hits if places.km(lat, lon, h["lat"], h["lon"]) * 1000 <= metres]
            return httpx.Response(200, json={"results": hits[:int(q["limit"])], "query": {"text": q["text"]}})
        if path == "/v1/routing":
            return httpx.Response(200, json=self.route)
        if path == "/v1/geocode/reverse":
            return httpx.Response(200, json={"results": [self.reverse] if self.reverse else []})
        return httpx.Response(404)

    def client(self) -> maps.Geoapify:
        return maps.Geoapify("test-key", transport=httpx.MockTransport(self))


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.ensure_user(c, "u")
    return c


def here(conn, at=NOW, where=INDIRANAGAR):
    presence.record(conn, "u", at, "message", {"lat": where[0], "lon": where[1], "accuracy_m": 25})


def earned(conn, day: int, amount: float, area: str | None):
    tools.add_transaction(conn, "u", "income", amount, "earnings", "Swiggy", f"2026-11-{day:02d}", area, "Dinner")


def ask(conn, place, fake):
    return travel.how_far(Context(conn, "u", NOW), place, fake.client())


# ---------------------------------------------------------------- the Geoapify client
def test_a_search_asks_near_the_rider_in_india_and_keeps_the_key_out_of_errors():
    fake = FakeGeoapify(search={"Koramangala": KORAMANGALA})
    found = fake.client().search("Koramangala", (12.971944, 77.641211))
    assert (found.name, found.city, found.lat, found.lon) == ("Koramangala", "Bengaluru", 12.93521, 77.62448)
    q = fake.requests[0].url.params
    assert q["apiKey"] == "test-key" and q["filter"] == "circle:77.641,12.972,30000" and q["limit"] == "5"
    assert q["bias"] == "proximity:77.641,12.972"          # Geoapify wants lon,lat; rounded to ~110 m
    assert len(fake.requests) == 1                          # found nearby: no second search

    with pytest.raises(maps.MapsError) as e:
        FakeGeoapify(status=401).client().search("Koramangala", INDIRANAGAR)
    assert "401" in str(e.value) and "test-key" not in str(e.value)


def test_a_route_is_road_metres_and_seconds_and_the_rider_is_sent_rounded():
    fake = FakeGeoapify()
    assert fake.client().route(INDIRANAGAR, (12.93521, 77.62448)) == (6234.0, 1032.7)
    q = fake.requests[0].url.params
    assert q["mode"] == "drive" and q["waypoints"] == "12.972,77.641|12.93521,77.62448"
    with pytest.raises(maps.MapsError):
        FakeGeoapify(route={"features": []}).client().route(INDIRANAGAR, (12.9, 77.6))


def test_the_same_question_twice_costs_one_request():
    fake = FakeGeoapify(search={"Koramangala": KORAMANGALA})
    client = fake.client()
    client.search("Koramangala", INDIRANAGAR)
    client.search("Koramangala", (12.97191, 77.64124))      # a few metres away: the same rounded position
    assert len(fake.requests) == 1 and client.requests == 1


@pytest.mark.parametrize("handler", [
    lambda r: (_ for _ in ()).throw(httpx.ConnectError("no network")),
    lambda r: httpx.Response(200, text="<html>oops</html>"),
    lambda r: httpx.Response(429, json={"message": "Too many requests"}),
])
def test_any_failure_is_a_maps_error(handler):
    client = maps.Geoapify("k", transport=httpx.MockTransport(handler))
    with pytest.raises(maps.MapsError):
        client.search("Koramangala", INDIRANAGAR)


def test_without_a_key_there_is_no_map_service(monkeypatch):
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    assert maps.get_maps() is None
    monkeypatch.setenv("GEOAPIFY_API_KEY", "abc")
    assert maps.get_maps() is maps.get_maps() and maps.get_maps().api_key == "abc"


def test_a_label_names_the_place_its_area_and_city_once():
    assert maps.Found("Koramangala", 0, 0, "Koramangala", "Bengaluru").label() == "Koramangala, Bengaluru"
    assert maps.Geoapify._found(WHITEFIELD).label() == "Phoenix Marketcity, Mahadevapura, Bengaluru"


# ---------------------------------------------------------------- the answer
def test_how_far_and_worth_it_from_the_riders_own_book(conn):
    here(conn)
    earned(conn, 20, 1600, "Koramangala")
    earned(conn, 21, 1400, "Koramangala")
    earned(conn, 22, 1000, "Indiranagar")
    earned(conn, 25, 700, "Koramangala")                     # today: still going, not counted
    out = ask(conn, "Koramangala", FakeGeoapify(search={"Koramangala": KORAMANGALA}))
    assert out.reply == ("Koramangala, Bengaluru is about 6.2 km by road from you, around 17 minutes without traffic. "
                         "On the 2 days you worked in Koramangala in the last 30 days, you earned ₹1,500 a day, "
                         "₹167 more than your usual ₹1,333.")
    assert out.intent == "how_far" and out.warnings == []


def test_a_place_inside_an_area_counts_as_that_area(conn):
    """A mall's name does not say "Koramangala"; its position does."""
    here(conn)
    earned(conn, 20, 900, "Koramangala")
    earned(conn, 21, 1500, "Indiranagar")
    out = ask(conn, "Forum mall", FakeGeoapify(search={"Forum mall": FORUM_MALL}))
    assert out.reply.startswith("Nexus Koramangala, Bengaluru is about 6.2 km by road")
    assert "On the one day you worked in Koramangala in the last 30 days, you earned ₹900 a day, ₹300 less than " \
           "your usual ₹1,200. One day is only a rough guide." in out.reply


def test_a_place_the_rider_never_worked_in_says_so_and_names_their_best_area(conn):
    here(conn)
    earned(conn, 20, 900, "Koramangala")
    earned(conn, 21, 1500, "Indiranagar")
    out = ask(conn, "Phoenix mall", FakeGeoapify(search={"Phoenix mall": WHITEFIELD}))
    assert out.reply.endswith("You have no earnings logged there in the last 30 days, so I can't say if it pays "
                              "better. Your best area lately is Indiranagar, ₹1,500 a day.")


def test_without_areas_in_the_book_it_says_how_to_get_them(conn):
    here(conn)
    earned(conn, 20, 900, None)
    out = ask(conn, "Koramangala", FakeGeoapify(search={"Koramangala": KORAMANGALA}))
    assert "Your entries have no areas yet" in out.reply and "₹" not in out.reply


def test_about_the_same_is_said_plainly(conn):
    here(conn)
    earned(conn, 20, 1000, "Koramangala")
    earned(conn, 21, 1020, "Indiranagar")
    out = ask(conn, "Koramangala", FakeGeoapify(search={"Koramangala": KORAMANGALA}))
    assert "you earned ₹1,000 a day, about the same as your usual day." in out.reply


def test_no_shared_location_or_an_old_one_asks_to_turn_it_on(conn):
    fake = FakeGeoapify(search={"Koramangala": KORAMANGALA})
    assert ask(conn, "Koramangala", fake).reply == travel.NO_POSITION
    presence.record(conn, "u", NOW, "message")                              # a message without location
    assert ask(conn, "Koramangala", fake).reply == travel.NO_POSITION
    here(conn, at=NOW - timedelta(minutes=45))                              # shared, but 45 minutes ago
    assert ask(conn, "Koramangala", fake).reply == travel.NO_POSITION
    assert fake.requests == []                                              # nothing sent without a position


def test_without_a_key_it_says_it_is_not_set_up(conn, monkeypatch):
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    here(conn)
    assert travel.how_far(Context(conn, "u", NOW), "Koramangala").reply == travel.NOT_SET_UP


def test_where_am_i_names_the_area(conn):
    here(conn)
    fake = FakeGeoapify(reverse={"name": "12th Main Road", "suburb": "Indiranagar", "city": "Bengaluru",
                                 "lat": 12.9719, "lon": 77.6412, "formatted": "12th Main Road, Indiranagar"})
    assert ask(conn, None, fake).reply == "You are near Indiranagar, Bengaluru."
    assert fake.requests[0].url.params["lat"] == "12.972"


def test_a_failed_route_falls_back_to_a_straight_line(conn):
    here(conn)
    out = ask(conn, "Koramangala", FakeGeoapify(search={"Koramangala": KORAMANGALA}, route={"features": []}))
    assert out.reply.startswith("Koramangala, Bengaluru is about 4.5 km from you in a straight line.")
    assert out.warnings and out.warnings[0].startswith("route_unavailable")


def test_a_match_in_another_city_is_not_given_as_a_distance(conn):
    here(conn)
    far = {**WHITEFIELD, "name": "Orion Mall", "suburb": "", "city": "Kolar", "lat": 13.1367, "lon": 78.1292}
    fake = FakeGeoapify(search={"Orion mall": far})
    out = ask(conn, "Orion mall", fake)
    assert out.reply.startswith("Orion Mall, Kolar is about 56 km from you in a straight line, outside your city.")
    assert "by road" not in out.reply
    assert [r.url.params["filter"] for r in fake.requests[:2]] == ["circle:77.641,12.972,30000", "countrycode:in"]


def test_an_unsure_match_and_no_match_are_said(conn):
    here(conn)
    unsure = {**FORUM_MALL, "rank": {"confidence": 0.3}}                  # weak, but its name is what was said
    assert "If that is not the place you meant" in ask(
        conn, "Nexus Koramangala mall", FakeGeoapify(search={"Nexus Koramangala mall": unsure})).reply
    assert ask(conn, "Forum", FakeGeoapify(search={"Forum": unsure})).reply.startswith(   # weak and unlike it
        "I couldn't find Forum near you.")
    assert ask(conn, "Xyz", FakeGeoapify()).reply.startswith("I couldn't find Xyz near you.")


def test_the_map_service_being_down_is_said_and_logged(conn):
    here(conn)
    out = ask(conn, "Koramangala", FakeGeoapify(status=500))
    assert out.reply == travel.SERVICE_DOWN and out.warnings[0].startswith("maps_unavailable")


# ---------------------------------------------------------------- through the model and the number guard
def test_the_model_routes_the_question_and_the_rewording_keeps_the_figures(conn, monkeypatch):
    here(conn)
    earned(conn, 20, 1600, "Koramangala")
    earned(conn, 22, 1000, "Indiranagar")
    fake = FakeGeoapify(search={"Koramangala": KORAMANGALA})
    monkeypatch.setattr(travel, "get_maps", lambda: fake.client())
    router = FakeProvider(turns=[[("how_far", {"place": "Koramangala"})]])
    english = ("Koramangala, Bengaluru is about 6.2 km by road from you, around 17 minutes without traffic. On the one day you "
               "worked in Koramangala in the last 30 days, you earned ₹1,600 a day, ₹300 more than your usual "
               "₹1,300. One day is only a rough guide.")
    good = Renderer(FakeProvider(text=rendering("hi-Latn", "Koramangala 6.2 km door hai, 17 minute. Wahan ₹1,600 "
                                                "roz, aam din se ₹300 zyada (₹1,300).")))
    r = brain.handle(conn, "u", "Koramangala kitna door hai, jaana worth hai?", NOW,
                     understander=Understander(REGISTRY, router), renderer=good)
    assert r.outcome.reply == english and r.outcome.intent == "how_far"
    assert "6.2 km" in r.reply_user and r.warnings == []
    assert "how_far" in {t["name"] for t in router.requests[0]["tools"]}

    invented = Renderer(FakeProvider(text=rendering("hi-Latn", "Koramangala 8 km door hai.")))
    r = brain.handle(conn, "u", "Koramangala kitna door hai?", NOW, understander=Understander(
        REGISTRY, FakeProvider(turns=[[("how_far", {"place": "Koramangala"})]])), renderer=invented)
    assert r.reply_user == english                       # the made-up 8 km never reaches the rider


def test_end_to_end_the_phone_location_on_the_message_is_used(monkeypatch, tmp_path):
    """/process with the phone's location: the presence row it stores is where the distance is measured from."""
    fake = FakeGeoapify(search={"Koramangala": KORAMANGALA})
    monkeypatch.setattr(travel, "get_maps", lambda: fake.client())
    monkeypatch.setattr(brain, "get_understander",
                        lambda: Understander(REGISTRY, FakeProvider(turns=[[("how_far", {"place": "Koramangala"})]])))
    monkeypatch.setattr(brain, "get_renderer", lambda: None)
    c = TestClient(create_app(str(tmp_path / "m.db")))
    r = c.post("/process", data={"user_id": "u", "text": "Koramangala kitna door hai", "voice": "never",
                                 "lat": str(INDIRANAGAR[0]), "lon": str(INDIRANAGAR[1]), "accuracy_m": "20"})
    assert r.status_code == 200, r.text
    assert r.json()["reply_english"].startswith("Koramangala, Bengaluru is about 6.2 km by road from you")
    assert fake.requests[0].url.params["bias"] == "proximity:77.641,12.972"


def test_the_live_check_script_passes_on_good_answers_and_catches_bad_ones():
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_maps", maps.__file__.replace(
        "app/core/maps.py", "scripts/check_maps.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    me = {"name": "12th Main", "suburb": "Indiranagar", "city": "Bengaluru", "lat": 12.97, "lon": 77.64}
    good = FakeGeoapify(search={"Koramangala": KORAMANGALA}, reverse=me)
    assert script.check(good.client(), out=lambda *_: None) == []
    assert len(good.requests) == 3
    wrong_place = FakeGeoapify(search={"Koramangala": {**KORAMANGALA, "lat": 13.1367, "lon": 78.1292}}, reverse=me)
    assert any("expected 1-15" in p for p in script.check(wrong_place.client(), out=lambda *_: None))
    assert script.check(FakeGeoapify(status=401).client(), out=lambda *_: None) == \
        ["the map service failed: the map service answered 401"]


# ---------------------------------------------------------------- spoken names, as speech-to-text spells them
GACHIBOWLI = (17.4401, 78.3489)
MADHAPUR = {"name": "Madhapur", "suburb": "Madhapur", "city": "Hyderabad", "lat": 17.4485, "lon": 78.3908,
            "rank": {"confidence": 1}}
MADAPUR_VILLAGE = {"name": "Madapur", "county": "Narsapur mandal", "lat": 17.7345, "lon": 78.2851,
                   "rank": {"confidence": 1}}


@pytest.mark.parametrize("spoken,area", [
    ("madapur", "Madhapur"), ("Madhapur", "Madhapur"), ("Nalagandla", "Nallagandla"), ("nala gandla", "Nallagandla"),
    ("hi-tech city", "Hitech City"), ("hitech city", "Hitech City"), ("Hitec City", "Hitech City"),
    ("kondapoor", "Kondapur"), ("gachi bowli", "Gachibowli"), ("kukat palli", "Kukatpally"),
    ("lingam palli", "Lingampally"), ("begum pet", "Begumpet"), ("Financial district", "Financial District"),
    ("towli chowky", "Tolichowki"), ("toli chowki", "Tolichowki"), ("mehdi patnam", "Mehdipatnam"),
    ("mani konda", "Manikonda"), ("chanda nagar", "Chandanagar"), ("dilsukh nagar", "Dilsukhnagar"),
    ("Madhapur metro station", None), ("Inorbit mall", None), ("pur", None), ("Koramangala", None),
    ("Sikh Chowki", None), ("RK beach", None),
])
def test_a_spoken_name_is_matched_to_an_area_of_the_riders_city(spoken, area):
    assert places.match_area(spoken, "Hyderabad") == area


def test_no_two_areas_of_a_city_sound_alike():
    for city, areas in places.AREAS.items():
        for name in areas:
            assert places.match_area(name, city) == name, (city, name)


def test_a_misspelt_area_is_searched_by_its_spelling_not_as_heard(conn):
    """"madapur" is also a real village 32 km away: the rider means Madhapur."""
    here(conn, where=GACHIBOWLI)
    fake = FakeGeoapify(search={"madapur": MADAPUR_VILLAGE, "Madhapur": MADHAPUR})
    out = ask(conn, "madapur", fake)
    assert out.reply.startswith("Madhapur, Hyderabad is about 6.2 km by road")
    assert [r.url.params["text"] for r in fake.requests if r.url.path.endswith("search")] == ["Madhapur"]


def test_when_the_service_puts_an_area_elsewhere_our_centre_is_used(conn):
    here(conn, where=GACHIBOWLI)
    out = ask(conn, "nala gandla", FakeGeoapify(search={"Nallagandla": {**MADAPUR_VILLAGE, "name": "Nalla"}}))
    assert out.reply.startswith("Nallagandla, Hyderabad is about 6.2 km by road")
    out = ask(conn, "nala gandla", FakeGeoapify())                        # or nothing found at all
    assert out.reply.startswith("Nallagandla, Hyderabad is about")


def test_among_nearby_results_the_one_that_sounds_like_the_name_wins(conn):
    """Geoapify's first nearby hit for "hi-tech city" was a shop called "ZARA Hi-Fi"."""
    shop = {"name": "ZARA Hi-Fi", "suburb": "Kondapur", "city": "Hyderabad", "lat": 17.4560, "lon": 78.3700}
    hitec = {"name": "HITEC City", "city": "Hyderabad", "lat": 17.4474, "lon": 78.3762}
    client = FakeGeoapify(search={"hi tech city road": [shop, hitec]}).client()
    assert client.search("hi tech city road", GACHIBOWLI).name == "HITEC City"
    weak = [{**shop, "rank": {"confidence": 0}}, {**hitec, "rank": {"confidence": 0}}]
    assert FakeGeoapify(search={"Sarath City": weak}).client().search("Sarath City", GACHIBOWLI) is None


def test_weak_nearby_matches_are_skipped_for_the_real_place_far_away(conn):
    """Live, from Gachibowli: "RK beach vizag" gave "RK Society road" 7 km away with confidence 0 nearby, and RK
    Beach, Visakhapatnam with confidence 0.67 India-wide."""
    here(conn, where=GACHIBOWLI)
    society = {"name": "RK Society road", "suburb": "Mothinagar", "city": "Hyderabad", "lat": 17.46, "lon": 78.41,
               "rank": {"confidence": 0}}
    beach = {"name": "RK Beach", "street": "Beach Road", "city": "Visakhapatnam", "lat": 17.7142, "lon": 83.3237,
             "rank": {"confidence": 0.67}}
    out = ask(conn, "RK beach vizag", FakeGeoapify(search={"RK beach vizag": [society, beach]}))
    assert out.reply.startswith("RK Beach, Visakhapatnam is about 528 km from you in a straight line, outside your city.")


def test_a_misheard_area_missing_from_the_service_is_found_by_its_sound(conn):
    """Live: "towli chowky" found nothing near Gachibowli but "Sikh Chowki" (confidence 0); Tolichowki is ours."""
    here(conn, where=GACHIBOWLI)
    sikh = {"name": "Sikh Chowki", "city": "Hyderabad", "lat": 17.38, "lon": 78.45, "rank": {"confidence": 0}}
    toli = {"name": "Tolichowki", "suburb": "Tolichowki", "city": "Hyderabad", "lat": 17.4003, "lon": 78.4118,
            "rank": {"confidence": 1}}
    fake = FakeGeoapify(search={"towli chowky": sikh, "Tolichowki": toli})
    assert ask(conn, "towli chowky", fake).reply.startswith("Tolichowki, Hyderabad is about 6.2 km by road")
