"""The public demo: spending limits, the notice on the page, and the Hugging Face Space package."""
import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.limits import DAILY, HOURLY, Limiter
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent


# ================================================================== the limiter
class Clock:
    def __init__(self):
        self.t, self.day = 0.0, "2026-11-29"

    def __call__(self):
        return self.t


def limiter(per_hour=0, per_day=0):
    c = Clock()
    return Limiter(per_hour, per_day, clock=c, today=lambda: c.day), c


def test_off_by_default_never_blocks():
    lim, _ = limiter()
    assert not lim.active and all(lim.check("a") is None for _ in range(1000))


def test_per_visitor_per_hour():
    lim, clock = limiter(per_hour=3)
    assert [lim.check("a") for _ in range(4)] == [None, None, None, HOURLY]
    assert lim.check("b") is None                       # another visitor is unaffected
    clock.t = 3599
    assert lim.check("a") == HOURLY                     # still within the hour of the first message
    clock.t = 3600
    assert lim.check("a") is None                       # the first message has aged out


def test_a_blocked_message_is_not_counted():
    lim, clock = limiter(per_hour=2)
    lim.check("a"); lim.check("a")
    for _ in range(50):
        assert lim.check("a") == HOURLY
    clock.t = 3600
    assert lim.check("a") is None and lim.check("a") is None


def test_daily_cap_for_everyone_together():
    lim, clock = limiter(per_day=3)
    assert [lim.check(v) for v in "abcd"] == [None, None, None, DAILY]
    clock.day = "2026-11-30"
    assert lim.check("e") is None                       # a new day


def test_spoofed_visitors_still_meet_the_daily_cap():
    lim, _ = limiter(per_hour=1, per_day=5)
    results = [lim.check(f"fake-{i}") for i in range(10)]
    assert results.count(None) == 5 and results[5:] == [DAILY] * 5


def test_memory_is_bounded(monkeypatch):
    monkeypatch.setattr("app.limits.MAX_VISITORS", 100)
    lim, _ = limiter(per_hour=5)
    for i in range(1000):
        lim.check(str(i))
    assert len(lim.visits) == 100


@pytest.mark.parametrize("hour, day, active", [("", "", False), ("20", "", True), ("0", "300", True),
                                               ("abc", "-5", False)])
def test_settings_from_the_environment(monkeypatch, hour, day, active):
    monkeypatch.setenv("DEMO_MAX_PER_HOUR", hour)
    monkeypatch.setenv("DEMO_MAX_PER_DAY", day)
    assert Limiter.from_env().active is active


# ================================================================== through the app
def test_the_app_returns_429_with_a_friendly_message(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_PER_HOUR", "2")
    c = TestClient(create_app(":memory:"))
    codes = [c.post("/process", data={"user_id": "a", "text": "haan"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    r = c.post("/process", data={"user_id": "a", "text": "haan"})
    assert r.json()["detail"] == HOURLY
    other = c.post("/process", data={"user_id": "b", "text": "haan"}, headers={"X-Forwarded-For": "9.9.9.9, 10.0.0.1"})
    assert other.status_code == 200                      # the first forwarded address is the visitor


def test_voice_tests_count_too(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_PER_DAY", "1")
    c = TestClient(create_app(":memory:"))
    assert c.post("/speak", data={"text": "hello"}).status_code == 200
    assert c.post("/speak", data={"text": "hello"}).status_code == 429


def test_the_page_and_status_are_never_limited(monkeypatch):
    monkeypatch.setenv("DEMO_MAX_PER_DAY", "1")
    c = TestClient(create_app(":memory:"))
    c.post("/process", data={"user_id": "a", "text": "haan"})
    assert all(c.get(p).status_code == 200 for p in ("/", "/status", "/health") for _ in range(5))


def test_no_limits_without_settings():
    c = TestClient(create_app(":memory:"))
    assert all(c.post("/process", data={"user_id": "a", "text": "haan"}).status_code == 200 for _ in range(30))


def test_the_notice_is_shown(monkeypatch):
    monkeypatch.setenv("DEMO_NOTICE", "  Public demo.  ")
    c = TestClient(create_app(":memory:"))
    assert c.get("/status").json()["notice"] == "Public demo. Data resets when the app restarts."   # SQLite
    assert "s.notice" in c.get("/").text                 # the page renders it (as text, never HTML)


# ================================================================== the Space package
def load_deploy():
    spec = importlib.util.spec_from_file_location("deploy_space", ROOT / "scripts" / "deploy_space.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built():
    mod = load_deploy()
    return mod, mod.build()


def test_the_space_gets_only_what_it_needs(built):
    _, folder = built
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert {"README.md", "space_app.py", "requirements.txt", "app/main.py", "app/web/index.html"} <= files
    assert not any(f.startswith(("tests/", "scripts/", "data/")) or f.endswith((".env", ".pyc", ".db")) for f in files)
    assert ".env" not in files


def test_the_space_readme_configures_gradio_and_points_at_the_entry_point(built):
    _, folder = built
    head = (folder / "README.md").read_text(encoding="utf-8").split("---")[1]
    assert "sdk: gradio" in head and "app_file: space_app.py" in head and 'python_version: "3.11"' in head
    assert (folder / "space_app.py").exists()


def test_requirements_are_the_direct_dependencies_not_exact_pins(built):
    """Regression: exact pins from uv.lock (made for Python 3.11) failed to install on the Space, which built on
    Python 3.10 ("No matching distribution found for annotated-doc==0.0.7"). The Space now gets the app's direct
    dependencies with minimum versions, and pip resolves them next to its own Gradio."""
    _, folder = built
    lines = [l for l in (folder / "requirements.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    assert lines == ["fastapi>=0.110", "uvicorn[standard]>=0.29", "python-multipart>=0.0.9", "httpx>=0.27",
                     "python-dotenv>=1.0", "imageio-ffmpeg>=0.5", "psycopg[binary]>=3.2", "psycopg-pool>=3.2"]
    assert not any("==" in l for l in lines)


def test_requirements_can_be_read_without_tomllib(monkeypatch):
    """The deploy script also runs on Python older than 3.11, where tomllib does not exist."""
    import builtins
    real = builtins.__import__

    def no_tomllib(name, *args, **kwargs):
        if name == "tomllib":
            raise ImportError("no tomllib")
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", no_tomllib)
    text = load_deploy().space_requirements()
    assert "fastapi>=0.110" in text and "imageio-ffmpeg>=0.5" in text and "==" not in text


def test_the_entry_point_serves_on_the_space_port():
    text = (ROOT / "deploy" / "huggingface" / "space_app.py").read_text()
    assert '"PORT", "7860"' in text and "from app.main import app as munshi" in text


def test_the_entry_point_starts_on_zero_gpu_hardware():
    """Regression: on ZeroGPU the Space was stopped ("No @spaces.GPU function detected during startup"). A
    placeholder is declared when the `spaces` package is present; elsewhere it is skipped."""
    text = (ROOT / "deploy" / "huggingface" / "space_app.py").read_text()
    assert "@spaces.GPU" in text and "except ImportError" in text
    # ZeroGPU waits for a startup report, which Gradio's server sends; Munshi's FastAPI app is wrapped in the
    # middleware that sends it (a decorated function alone was not enough: the Space was still stopped).
    assert "app = ZeroGPUMiddleware(munshi) if ZeroGPUMiddleware else munshi" in text
    assert 'uvicorn.run(app,' in text


def test_the_direct_link():
    assert load_deploy().direct_url("Bishnu/Munshi_Demo") == "https://bishnu-munshi-demo.hf.space"


class FakeApi:
    def __init__(self, exists=False):
        self.calls, self.exists = [], exists

    def repo_exists(self, *a, **kw):
        self.calls.append(("repo_exists", a, kw))
        return self.exists

    def __getattr__(self, name):
        return lambda *a, **kw: self.calls.append((name, a, kw))


def test_deploy_sets_the_key_as_a_secret_and_never_prints_it(monkeypatch, capsys):
    mod = load_deploy()
    monkeypatch.setattr(mod, "read_key", lambda: "sk_live_SECRET_123")
    api = FakeApi()
    assert mod.main(["--space", "me/munshi"], api=api) == 0
    out = capsys.readouterr().out
    assert "sk_live_SECRET_123" not in out and "SARVAM_API_KEY=********" in out
    names = [c[0] for c in api.calls]
    assert names[:2] == ["repo_exists", "create_repo"] and api.calls[1][2]["space_sdk"] == "gradio"
    assert names[-1] == "upload_folder"
    secrets = [c[1] for c in api.calls if c[0] == "add_space_secret"]
    assert secrets == [("me/munshi", "SARVAM_API_KEY", "sk_live_SECRET_123")]
    variables = {c[1][1]: c[1][2] for c in api.calls if c[0] == "add_space_variable"}
    assert variables["BRAIN"] == "sarvam" and variables["DEMO_MAX_PER_HOUR"] == "120" and variables["DEMO_MAX_SAMPLES_PER_HOUR"] == "60" and "SARVAM_API_KEY" not in variables
    assert "https://me-munshi.hf.space" in out


def test_a_dry_run_contacts_nothing(monkeypatch, capsys):
    mod = load_deploy()
    monkeypatch.setattr(mod, "read_key", lambda: None)
    api = FakeApi()
    assert mod.main(["--space", "me/munshi", "--dry-run"], api=api) == 0
    assert api.calls == [] and "dry run: nothing uploaded" in capsys.readouterr().out


def test_a_bad_space_name_is_refused():
    assert load_deploy().main(["--space", "munshi"], api=FakeApi()) == 2


def test_an_existing_space_is_used_not_created(monkeypatch, capsys):
    """A Space made on huggingface.co: nothing is created, and its template app.py is replaced."""
    mod = load_deploy()
    monkeypatch.setattr(mod, "read_key", lambda: "k")
    api = FakeApi(exists=True)
    assert mod.main(["--space", "me/my-space"], api=api) == 0
    names = [c[0] for c in api.calls]
    assert "create_repo" not in names and "using your existing Space me/my-space" in capsys.readouterr().out
    upload = next(c for c in api.calls if c[0] == "upload_folder")[2]
    assert "*.py" in upload["delete_patterns"]           # the template app.py goes; space_app.py is uploaded


@pytest.mark.parametrize("given", ["me/munshi", "https://huggingface.co/spaces/me/munshi", "me/munshi/"])
def test_the_space_can_be_named_or_pasted_as_a_url(monkeypatch, given):
    mod = load_deploy()
    monkeypatch.setattr(mod, "read_key", lambda: None)
    api = FakeApi(exists=True)
    assert mod.main(["--space", given], api=api) == 0
    assert api.calls[0][1] == ("me/munshi",)


def test_the_space_can_come_from_env_file(monkeypatch):
    mod = load_deploy()
    monkeypatch.setattr(mod, "_env", lambda name: {"HF_SPACE": "me/from-env"}.get(name))
    api = FakeApi(exists=True)
    assert mod.main([], api=api) == 0 and api.calls[0][1] == ("me/from-env",)


def test_no_space_named_is_refused(monkeypatch):
    mod = load_deploy()
    monkeypatch.setattr(mod, "_env", lambda name: None)
    assert mod.main([], api=FakeApi()) == 2
