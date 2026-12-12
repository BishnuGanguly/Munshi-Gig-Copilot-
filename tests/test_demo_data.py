"""Sample data for demos: realistic, deterministic, tagged, only for new riders when switched on, clearable
without touching the rider's own entries, and shaped so the summaries and pattern questions have answers."""
import importlib.util
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import analysis, dates, db, demo_data, tools, validate
from app.core.actions import REGISTRY
from app.core.registry import Context
from app.main import create_app

TODAY = date(2026, 11, 29)                  # a Sunday
NOW = datetime(2026, 11, 29, 9, 0, tzinfo=dates.IST)
ROOT = Path(__file__).resolve().parent.parent


def fresh(user="rider"):
    conn = db.connect(":memory:")
    db.ensure_user(conn, user)
    return conn


RAVI = demo_data.PERSONAS[0]          # the shape tests below describe Ravi's book; other riders are tested further down


def seeded(user="rider", profile=None):
    conn = fresh(user)
    demo_data.seed(conn, user, TODAY, profile or RAVI)
    return conn


# ================================================================== the generator
def test_the_sample_covers_the_days_before_today_and_never_today():
    rows, target, first = demo_data.generate("rider", TODAY, RAVI)
    days = sorted({r[4] for r in rows})
    assert first == TODAY - timedelta(days=28) and days[0] == first.isoformat()
    assert days[-1] == (TODAY - timedelta(days=1)).isoformat() and TODAY.isoformat() not in days
    assert target == 1500


def test_every_row_is_something_a_rider_could_log():
    for user in ("a", "b", "c", "web-xyz"):
        rows, _, _ = demo_data.generate(user, TODAY)
        for type_, amount, category, platform, _ in rows:
            assert validate.MIN_AMOUNT <= amount <= validate.MAX_AMOUNT
            assert validate.fit_category(type_, category) == category
            assert platform is None or platform in validate.PLATFORMS


def test_the_same_rider_gets_the_same_sample_and_others_differ():
    assert demo_data.generate("a", TODAY) == demo_data.generate("a", TODAY)
    assert demo_data.generate("a", TODAY)[0] != demo_data.generate("b", TODAY)[0]


def test_a_month_of_numbers_looks_like_a_delivery_riders():
    """About ₹30-45k gross a month, with real costs (fuel, a bike EMI) taking a visible share."""
    for user in ("a", "b", "c", "d"):
        s = tools.get_summary(seeded(user), user, None, None)
        assert 30_000 <= s["income"] <= 45_000, s["income"]
        assert 0.15 <= s["expense"] / s["income"] <= 0.35
        assert {"fuel", "emi", "penalty", "food", "recharge", "repair"} <= set(s["expense_by_category"])


def test_each_week_has_a_day_off():
    rows, _, first = demo_data.generate("rider", TODAY)
    worked = {r[4] for r in rows if r[0] == "income" and r[2] == "earnings"}
    for w in range(4):
        week = {(first + timedelta(days=7 * w + i)).isoformat() for i in range(7)}
        assert len(week - worked) >= 1


# ================================================================== shaped so the features have answers
@pytest.mark.parametrize("user", ["a", "b", "c", "d", "e"])
def test_weekends_pay_most_and_mondays_least(user):
    rows = analysis.analyze(seeded(user), user, "weekday", "income", None, None, today=TODAY)["rows"]
    assert rows[0]["name"] in ("Saturday", "Sunday") and rows[-1]["name"] == "Monday"


@pytest.mark.parametrize("user", ["a", "b", "c"])
def test_swiggy_out_earns_zomato_and_fuel_is_the_biggest_cost(user):
    conn = seeded(user)
    assert analysis.analyze(conn, user, "platform", "income", None, None)["rows"][0]["name"] == "Swiggy"
    assert analysis.analyze(conn, user, "category", "costs", None, None)["rows"][0]["name"] == "fuel"


def test_fuel_rises_in_the_last_week():
    conn = seeded()
    def fuel_per_day(start, end):
        rows = conn.execute("SELECT occurred_on, amount FROM transactions WHERE category = 'fuel' "
                            "AND occurred_on BETWEEN ? AND ?", (start.isoformat(), end.isoformat())).fetchall()
        return sum(r[1] for r in rows) / len(rows)
    recent = fuel_per_day(TODAY - timedelta(days=7), TODAY)
    earlier = fuel_per_day(TODAY - timedelta(days=28), TODAY - timedelta(days=8))
    assert recent > earlier * 1.15


def test_the_target_is_met_on_some_days_and_missed_on_others():
    conn = seeded()
    met = [tools.target_progress(conn, "rider", TODAY - timedelta(days=n))["met"] for n in range(1, 29)]
    assert any(met) and not all(met)


def test_zomato_carries_a_penalty_and_swiggy_pays_weekly_incentives():
    conn = seeded()
    b = tools.platform_breakdown(conn, "rider", None, None)["platforms"]
    assert b["Zomato"]["costs_by_category"].get("penalty", 0) > 0
    incentives = conn.execute("SELECT occurred_on FROM transactions WHERE category = 'incentive'").fetchall()
    assert len(incentives) == 4 and all(date.fromisoformat(r[0]).weekday() == 6 for r in incentives)


def test_questions_have_answers_before_anything_is_logged():
    conn = seeded()
    ctx = Context(conn, "rider", NOW)
    assert REGISTRY.execute("query_summary", {"kind": "summary", "period": "yesterday"}, ctx).reply.startswith("Yesterday:")
    assert REGISTRY.execute("query_summary", {"kind": "summary"}, ctx).reply == "No entries recorded today."
    out = REGISTRY.execute("analyze", {"group_by": "weekday"}, ctx)
    assert out.facts and out.reply.startswith("In the last 30 days, by weekday: highest")
    assert REGISTRY.execute("get_target_progress", {"day": "yesterday"}, ctx).reply.startswith("Yesterday")


def test_logging_today_on_top_of_the_sample_gives_a_usual_day_comparison():
    conn = seeded()
    ctx = Context(conn, "rider", NOW)
    REGISTRY.execute("log_entries", {"entries": [{"type": "income", "amount": 2500, "platform": "Swiggy"}]}, ctx)
    out = REGISTRY.commit(ctx, tools.get_pending(conn, "rider", NOW))
    assert out.facts["usual_working_day_income"] > 0 and "today_above_usual_day_by" in out.facts


# ================================================================== writing, tagging, clearing
def test_seeding_happens_once_and_is_tagged():
    conn = fresh()
    n = demo_data.seed(conn, "rider", TODAY, RAVI)
    assert n > 50 and demo_data.seed(conn, "rider", TODAY, RAVI) == 0
    sources = {r[0] for r in conn.execute("SELECT source FROM transactions")}
    assert sources == {"demo"}
    assert conn.execute("SELECT source, amount FROM targets").fetchall()[0][:] == ("demo", 1500)


def test_clearing_keeps_what_the_rider_logged():
    conn = seeded()
    tools.add_transaction(conn, "rider", "income", 777, "earnings", "Ola", TODAY.isoformat())
    tools.set_target(conn, "rider", 2000, TODAY)
    removed = demo_data.clear(conn, "rider")
    assert removed > 50 and not demo_data.has_sample(conn, "rider")
    assert [tuple(r) for r in conn.execute("SELECT amount, platform FROM transactions")] == [(777, "Ola")]
    assert tools.get_target(conn, "rider", TODAY) == 2000


def test_another_riders_book_is_never_touched():
    conn = seeded("a")
    db.ensure_user(conn, "b")
    tools.add_transaction(conn, "b", "income", 500, "earnings", None, TODAY.isoformat())
    demo_data.clear(conn, "a")
    assert conn.execute("SELECT COUNT(*) FROM transactions WHERE user_id = 'b'").fetchone()[0] == 1


# ================================================================== configuration
def test_off_by_default():
    assert not demo_data.enabled()
    assert demo_data.for_new_user(fresh(), "rider", True, TODAY) == 0


@pytest.mark.parametrize("value, on", [("new_users", True), ("ON", True), ("1", True), ("off", False), ("", False)])
def test_switch_spellings(monkeypatch, value, on):
    monkeypatch.setenv("DEMO_DATA", value)
    assert demo_data.enabled() is on


def test_only_new_riders_get_a_sample(monkeypatch):
    monkeypatch.setenv("DEMO_DATA", "new_users")
    conn = fresh()
    assert demo_data.for_new_user(conn, "rider", False, TODAY) == 0      # an existing rider: never
    assert demo_data.for_new_user(conn, "rider", True, TODAY) > 0


def test_days_and_target_from_the_environment(monkeypatch):
    monkeypatch.setenv("DEMO_DATA_DAYS", "14")
    monkeypatch.setenv("DEMO_DATA_TARGET", "0")
    p = demo_data.profile_from_env()
    rows, target, first = demo_data.generate("rider", TODAY, p)
    assert first == TODAY - timedelta(days=14) and target is None


def test_a_json_profile_overrides_the_defaults(monkeypatch, tmp_path):
    f = tmp_path / "rider.json"
    f.write_text(json.dumps({"platforms": {"Uber": [900, 1200], "Ola": [400, 600]}, "penalties": {},
                             "weekly_incentive": {"Uber": [500, 500]}, "target": 1800}))
    monkeypatch.setenv("DEMO_DATA_PROFILE", str(f))
    p = demo_data.profile_from_env()
    conn = fresh()
    demo_data.seed(conn, "rider", TODAY, p)
    names = {r[0] for r in conn.execute("SELECT DISTINCT platform FROM transactions WHERE platform IS NOT NULL")}
    assert names == {"Uber", "Ola"} and tools.get_target(conn, "rider", TODAY) == 1800


@pytest.mark.parametrize("bad, message", [
    ({"colour": "red"}, "unknown fields"),
    ({"platforms": {"Netflix": [1, 2]}}, "unknown platform"),
    ({"days": 400}, "between 1 and 90"),
    ({"weekday_factor": [1, 1]}, "7 values"),
    ({"one_off_costs": [["lottery", 100]]}, "unknown cost category"),
])
def test_a_bad_profile_is_refused_with_a_reason(monkeypatch, tmp_path, bad, message):
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(bad))
    monkeypatch.setenv("DEMO_DATA_PROFILE", str(f))
    with pytest.raises(ValueError, match=message):
        demo_data.profile_from_env()


# ================================================================== through the app
def client(monkeypatch, on=True, **env):
    if on:
        monkeypatch.setenv("DEMO_DATA", "new_users")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return TestClient(create_app(":memory:"))


def test_the_page_starts_a_new_visitor_with_a_sample(monkeypatch):
    c = client(monkeypatch)
    assert c.get("/status").json()["sample_data"] is True
    r = c.post("/demo/start", data={"user_id": "web-1"}).json()
    assert r["enabled"] and r["sample"] and r["added"] > 50 and r["days"] == 28
    again = c.post("/demo/start", data={"user_id": "web-1"}).json()
    assert again["sample"] and again["added"] == 0                    # a reload does not add more


def test_a_rider_made_on_another_device_can_be_opened_by_its_id(monkeypatch):
    c = client(monkeypatch)
    assert c.get("/rider", params={"user_id": "rider-20261212-143005-k3"}).json() == {"exists": False, "name": None}
    c.post("/demo/start", data={"user_id": "rider-20261212-143005-k3"})
    r = c.get("/rider", params={"user_id": "rider-20261212-143005-k3"}).json()
    assert r["exists"] and r["name"] == demo_data.profile_from_env("rider-20261212-143005-k3").name
    assert c.get("/rider", params={"user_id": "rider-x"}).json()["exists"] is False    # checking does not create


def test_with_sample_data_off_nothing_is_added(monkeypatch):
    c = client(monkeypatch, on=False)
    assert c.post("/demo/start", data={"user_id": "web-1"}).json() == {"enabled": False, "sample": False, "added": 0}
    assert c.app.state.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


def test_a_first_message_also_starts_a_sample(monkeypatch):
    """The API and the terminal chat get the same: a new rider's first message creates the sample first."""
    c = client(monkeypatch)
    c.post("/process", data={"user_id": "api-1", "text": "haan"})
    assert demo_data.has_sample(c.app.state.db, "api-1")
    n = c.app.state.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    c.post("/process", data={"user_id": "api-1", "text": "haan"})
    assert c.app.state.db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == n


def test_clearing_through_the_api(monkeypatch):
    c = client(monkeypatch)
    c.post("/demo/start", data={"user_id": "web-1"})
    assert c.post("/demo/clear", data={"user_id": "web-1"}).json()["removed"] > 50
    assert not demo_data.has_sample(c.app.state.db, "web-1")


def test_only_new_books_count_against_the_sample_limit(monkeypatch):
    c = client(monkeypatch, DEMO_MAX_SAMPLES_PER_HOUR="2")
    assert c.post("/demo/start", data={"user_id": "web-1"}).status_code == 200
    for _ in range(5):                                                  # reloads are free
        assert c.post("/demo/start", data={"user_id": "web-1"}).status_code == 200
    assert c.post("/demo/start", data={"user_id": "web-2"}).status_code == 200
    r = c.post("/demo/start", data={"user_id": "web-3"})
    assert r.status_code == 429 and "new riders" in r.json()["detail"]


def test_many_new_riders_never_use_up_the_message_limit(monkeypatch):
    """Regression: "New rider" was counted as a message, so after 20 clicks the sample disappeared and the
    visitor could not send a message for an hour."""
    c = client(monkeypatch, DEMO_MAX_PER_HOUR="2", DEMO_MAX_SAMPLES_PER_HOUR="60")
    for i in range(30):
        assert c.post("/demo/start", data={"user_id": f"web-{i}"}).json()["rider"]["name"]
    assert c.post("/process", data={"user_id": "web-0", "text": "help"}).status_code == 200


def test_the_page_shows_why_a_sample_could_not_start():
    from pathlib import Path
    page = (Path(__file__).parent.parent / "app" / "web" / "index.html").read_text()
    assert "if (!res.ok)" in page and "r.detail" in page


def test_the_page_asks_for_a_sample_only_when_the_server_offers_one():
    page = (ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'if (s.sample_data) { sampleOn = true; startSample(); }' in page
    assert 'fetch("/demo/start"' in page and 'fetch("/demo/clear"' in page


def test_the_space_turns_it_on():
    spec = importlib.util.spec_from_file_location("deploy_space", ROOT / "scripts" / "deploy_space.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.VARIABLES["DEMO_DATA"] == "new_users"


# ================================================================== the script
def run_script(monkeypatch, capsys, *args):
    spec = importlib.util.spec_from_file_location("seed_demo", ROOT / "scripts" / "seed_demo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "argv", ["seed_demo.py", *args])
    code = mod.main()
    return code, capsys.readouterr().out


def test_the_script_seeds_and_clears_a_chosen_rider(monkeypatch, capsys, tmp_path):
    path = str(tmp_path / "m.db")
    code, out = run_script(monkeypatch, capsys, "--user", "cli", "--db", path, "--days", "21", "--target", "2000")
    assert code == 0 and "sample entries for cli (" in out and "over 21 days" in out and "target ₹2,000" in out
    code, out = run_script(monkeypatch, capsys, "--user", "cli", "--db", path)
    assert code == 1 and "already has sample entries" in out
    code, out = run_script(monkeypatch, capsys, "--user", "cli", "--db", path, "--clear")
    assert code == 0 and "removed" in out


def test_the_script_prints_the_default_profile(monkeypatch, capsys):
    code, out = run_script(monkeypatch, capsys, "--show-profile")
    assert code == 0 and json.loads(out)["platforms"]["Swiggy"] == [700, 1100]


@pytest.mark.sqlite_only
def test_migration_6_adds_the_source_column():
    conn = fresh()
    for table in ("transactions", "targets"):
        assert "source" in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    assert db.SCHEMA_VERSION >= 6



# ================================================================== different riders
def test_new_riders_get_different_people():
    names = {demo_data.persona_for(f"web-{i}").name for i in range(40)}
    assert names == {p.name for p in demo_data.PERSONAS} and len(names) == 4


def test_the_same_rider_is_always_the_same_person():
    assert demo_data.persona_for("web-abc") is demo_data.persona_for("web-abc")


@pytest.mark.parametrize("persona", demo_data.PERSONAS, ids=lambda p: p.name)
def test_every_rider_is_valid_and_their_book_has_something_to_say(persona):
    persona.check()
    conn = fresh("x")
    demo_data.seed(conn, "x", TODAY, persona)
    s = tools.get_summary(conn, "x", None, None)
    assert set(s["income_by_platform"]) == set(persona.platforms)
    assert analysis.analyze(conn, "x", "platform", "income", None, None)["rows"][0]["name"] == list(persona.platforms)[0]
    from app.core import suggestions
    assert len(suggestions.candidates(conn, "x", TODAY)) >= 3
    assert tools.get_target(conn, "x", TODAY) == persona.target


def test_riders_really_differ():
    apps = {tuple(p.platforms) for p in demo_data.PERSONAS}
    assert len(apps) == len(demo_data.PERSONAS)
    assert len({p.target for p in demo_data.PERSONAS}) == len(demo_data.PERSONAS)


def test_the_page_is_told_who_the_rider_is(monkeypatch):
    c = client(monkeypatch)
    r = c.post("/demo/start", data={"user_id": "web-7"}).json()
    rider = demo_data.persona_for("web-7")
    assert r["rider"] == {"name": rider.name, "about": rider.about}
    apps = {row[0] for row in c.app.state.db.execute(
        "SELECT DISTINCT platform FROM transactions WHERE user_id = 'web-7' AND type = 'income'")}
    assert apps == set(rider.platforms)


def test_a_profile_file_still_applies_to_everyone(monkeypatch, tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"name": "Test", "platforms": {"Porter": [500, 900]}, "penalties": {},
                             "weekly_incentive": {}}))
    monkeypatch.setenv("DEMO_DATA_PROFILE", str(f))
    assert demo_data.profile_from_env("web-1").name == demo_data.profile_from_env("web-2").name == "Test"


def test_the_page_can_pick_a_different_rider(monkeypatch):
    """The page's "New rider" skips ids that map to the same person; it mirrors this mapping (SHA-256 of the id,
    modulo the number of riders), so the server reports which rider this is and how many there are."""
    import hashlib
    c = client(monkeypatch)
    r = c.post("/demo/start", data={"user_id": "web-42"}).json()
    expected = int(hashlib.sha256(b"web-42").hexdigest(), 16) % len(demo_data.PERSONAS)
    assert (r["rider_index"], r["rider_count"]) == (expected, 4)
    assert demo_data.PERSONAS[r["rider_index"]].name == r["rider"]["name"]
    page = (ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'crypto.subtle.digest("SHA-256"' in page and "% BigInt(count)" in page
