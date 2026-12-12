"""Signing a new rider up by voice: reading each answer, the steps, the rider and sample book it makes."""
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.core import db, demo_data, tools
from app.core import registration as reg
from app.main import create_app

TODAY = date(2026, 12, 12)


# ------------------------------------------------------------------ reading answers
@pytest.mark.parametrize("text, name", [
    ("Mera naam Ravi hai", "Ravi"), ("my name is suresh kumar", "Suresh Kumar"), ("Imran", "Imran"),
    ("मेरा नाम लक्ष्मी है", "लक्ष्मी"), ("main Ramesh hoon ji", "Ramesh"), ("hai", None), ("123", None),
])
def test_a_name_is_read_from_what_is_said(text, name):
    assert reg.read_name(text) == name


@pytest.mark.parametrize("text, city", [
    ("Bangalore", "Bengaluru"), ("main Bengaluru mein kaam karta hoon", "Bengaluru"), ("dilli", "Delhi"),
    ("I work in Bombay", "Mumbai"), ("मैं दिल्ली में काम करता हूँ", "Delhi"), ("Gurgaon", "Gurugram"),
    ("pune mein", "Pune"), ("Hyderbad", "Hyderabad"), ("new delhi", "Delhi"), ("Navi Mumbai", "Navi Mumbai"),
    ("chennai", "Chennai"), ("kahin nahi", None), ("London", None),
])
def test_a_city_is_read_with_old_and_hindi_names_and_small_misspellings(text, city):
    assert reg.read_city(text) == city


@pytest.mark.parametrize("text, apps", [
    ("Swiggy aur Zomato dono", ["Swiggy", "Zomato"]), ("zomato, swiggy", ["Zomato", "Swiggy"]),
    ("main rapido chalata hoon", ["Rapido"]), ("उबर और ओला", ["Uber", "Ola"]), ("swigy", ["Swiggy"]),
    ("Blinkit Blinkit", ["Blinkit"]), ("koi nahi", []),
])
def test_apps_are_read_in_the_order_said(text, apps):
    assert reg.read_platforms(text) == apps


@pytest.mark.parametrize("text, choice", [
    ("haan", True), ("haan bana do", True), ("yes please", True), ("हाँ", True), ("ok", True),
    ("nahi", False), ("no thanks", False), ("nahi, khali rakho", False), ("pata nahi haan", None), ("hmm", None),
])
def test_the_sample_answer_is_a_yes_or_a_no(text, choice):
    assert reg.read_yes_no(text) == choice


@pytest.mark.parametrize("text, way", [("Mera naam Ravi hai", "hinglish"), ("my name is Ravi", "en"),
                                       ("मेरा नाम रवि है", "hi"), ("Ravi", "hinglish")])
def test_the_questions_follow_the_way_the_rider_speaks(text, way):
    assert reg.style(text) == way


# ------------------------------------------------------------------ the steps
def walk(*answers, way="hinglish"):
    out = reg.start(way)
    for a in answers:
        out = reg.answer(out["state"], a)
    return out


def test_four_answers_complete_a_sign_up():
    out = walk("Mera naam Ravi hai", "Bangalore", "Swiggy aur Zomato", "haan")
    assert out["done"] and out["state"] == {"step": "done", "tries": 0, "way": "hinglish", "name": "Ravi",
                                            "city": "Bengaluru", "platforms": ["Swiggy", "Zomato"], "sample": True}


def test_each_question_names_what_was_heard_before_it():
    assert "Ravi ji" in walk("Mera naam Ravi hai")["say"]
    assert walk("Ravi", "Pune")["say"].startswith("Pune")
    assert "Rapido, note kar liya" in walk("Ravi", "Pune", "rapido")["say"]
    assert "Which apps" in walk("my name is Ravi", "I work in Pune")["say"]


def test_an_answer_that_cannot_be_read_is_asked_again_never_guessed():
    out = walk("Ravi", "London")
    assert out["state"]["step"] == "city" and "samajh nahi aaya" in out["say"] and "city" not in out["state"]
    out = reg.answer(out["state"], "Chennai")
    assert out["state"]["city"] == "Chennai" and out["state"]["step"] == "platforms"


def test_a_name_can_be_skipped_and_an_unclear_one_is_not_asked_for_ever():
    assert walk("skip")["state"] == {"step": "city", "tries": 0, "way": "hinglish", "name": None}
    out = walk("hai", "hai", "hai")
    assert out["state"]["step"] == "city" and out["state"]["name"] is None


def test_the_city_is_asked_until_it_is_known():
    out = walk("Ravi", "x", "y", "z", "w")
    assert out["state"]["step"] == "city"


def test_no_app_and_no_sample_are_answers_too():
    out = walk("Ravi", "Delhi", "koi nahi", "nahi")
    assert out["done"] and out["state"]["platforms"] == [] and out["state"]["sample"] is False


def test_a_state_from_the_browser_is_checked():
    for bad in ("[]", "{", "x" * 3000):
        with pytest.raises(ValueError):
            reg.load_state(bad)
    with pytest.raises(ValueError):
        reg.answer({"step": "drop tables"}, "x")
    assert reg.load_state("") == {}


# ------------------------------------------------------------------ the rider and their sample book
def test_finishing_makes_the_rider_with_a_sample_from_their_city_and_apps():
    conn = db.connect(":memory:")
    out = walk("Mera naam Suresh hai", "Hyderabad", "Rapido aur Uber", "haan")
    made = reg.finish(conn, "rider-x", out["state"], TODAY)
    assert made["rider"] == {"name": "Suresh", "about": "Rapido and Uber bike-taxi · petrol bike · Hyderabad",
                             "city": "Hyderabad", "platforms": ["Rapido", "Uber"]}
    assert made["added"] > 50 and "Suresh ji" in made["say"] and "Rapido" in made["say"]
    assert db.get_profile(conn, "rider-x") == {"name": "Suresh", "city": "Hyderabad", "platforms": ["Rapido", "Uber"]}
    assert db.get_region(conn, "rider-x") == "telangana"
    apps = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM transactions WHERE platform IS NOT NULL")}
    assert apps == {"Rapido", "Uber"}
    areas = {r[0] for r in conn.execute("SELECT DISTINCT area FROM transactions WHERE area IS NOT NULL")}
    assert areas and areas <= set(__import__("app.core.places", fromlist=["AREAS"]).AREAS["Hyderabad"])
    assert tools.get_target(conn, "rider-x", TODAY) == 1400              # with Rapido, Uber is Uber Moto: a bike
    assert demo_data.profile_for("Chennai", ["Uber", "Ola"]).target == 2800   # cab apps alone: a car


def test_a_city_without_named_localities_gets_a_sample_without_areas():
    conn = db.connect(":memory:")
    made = reg.finish(conn, "r", walk("Ravi", "Pune", "Swiggy", "haan")["state"], TODAY)
    assert made["added"] > 0
    assert conn.execute("SELECT count(*) FROM transactions WHERE area IS NOT NULL").fetchone()[0] == 0


def test_no_sample_means_an_empty_book():
    conn = db.connect(":memory:")
    made = reg.finish(conn, "r", walk("Ravi", "Delhi", "Zepto", "nahi")["state"], TODAY)
    assert made["added"] == 0 and not demo_data.has_sample(conn, "r")
    assert demo_data.profile_of(conn, "r").platforms == {"Zepto": [550, 950]}


def test_an_existing_rider_id_is_not_taken_over():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "taken")
    with pytest.raises(ValueError, match="already taken"):
        reg.finish(conn, "taken", walk("Ravi", "Delhi", "Zepto", "nahi")["state"], TODAY)


def test_an_unfinished_or_forged_state_makes_no_rider():
    conn = db.connect(":memory:")
    with pytest.raises(ValueError):
        reg.finish(conn, "r", {"step": "sample", "city": "Delhi"}, TODAY)
    with pytest.raises(ValueError):
        reg.finish(conn, "r", {"step": "done", "city": "Atlantis"}, TODAY)
    assert conn.execute("SELECT count(*) FROM users").fetchone()[0] == 0


@pytest.mark.parametrize("apps, kind", [(["Swiggy"], "food delivery"), (["Blinkit", "Zepto"], "quick-commerce"),
                                        (["Porter"], "parcel delivery"), ([], "food delivery")])
def test_a_sample_profile_fits_the_apps(apps, kind):
    p = demo_data.profile_for("Delhi", apps, None)
    assert kind in p.about and p.target == 1400 and "petrol bike" in p.about


# ------------------------------------------------------------------ through the app
def test_the_whole_sign_up_through_the_api(monkeypatch):
    c = TestClient(create_app(":memory:"))
    r = c.post("/register", data={"user_id": "rider-1", "way": "en"}).json()
    assert r["say"].startswith("Hello! I am Munshi") and r["language"] == "en-IN"
    for said in ("my name is Imran", "I work in Delhi", "Blinkit and Zepto"):
        r = c.post("/register", data={"user_id": "rider-1", "state": json.dumps(r["state"]), "text": said}).json()
        assert not r["done"] and r["transcript"] == said
    r = c.post("/register", data={"user_id": "rider-1", "state": json.dumps(r["state"]), "text": "yes"}).json()
    assert r["done"] and r["user_id"] == "rider-1" and r["rider"]["name"] == "Imran" and r["added"] > 0
    assert c.get("/rider", params={"user_id": "rider-1"}).json() == {"exists": True, "name": "Imran"}
    monkeypatch.setenv("DEMO_DATA", "new_users")
    start = c.post("/demo/start", data={"user_id": "rider-1"}).json()
    assert start["sample"] and start["added"] == 0 and start["rider"]["name"] == "Imran"
    assert start["rider"]["about"] == "Blinkit and Zepto quick-commerce · petrol bike · Delhi"
    taken = c.post("/register", data={"user_id": "rider-1", "state": json.dumps(r["state"]), "text": "yes"})
    assert taken.status_code == 400 or taken.status_code == 409


def test_an_empty_or_forged_answer_is_refused(monkeypatch):
    c = TestClient(create_app(":memory:"))
    state = c.post("/register", data={"user_id": "r"}).json()["state"]
    assert c.post("/register", data={"user_id": "r", "state": json.dumps(state)}).status_code == 400
    assert c.post("/register", data={"user_id": "r", "state": "{bad", "text": "x"}).status_code == 400
