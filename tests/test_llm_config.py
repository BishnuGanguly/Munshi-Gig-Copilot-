"""Choosing the model provider by configuration."""
import pytest

from app.errors import LlmUnavailableError
from app.llm import KNOWN, build_provider, get_provider
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.base import ToolCall
from tests.fakes import FakeProvider


# ---------------------------------------------------------------- configuration
def test_off_by_default():
    assert get_provider() is None


@pytest.mark.parametrize("value", ["none", "NONE", "", "  "])
def test_off_spellings(monkeypatch, value):
    monkeypatch.setenv("BRAIN", value)
    assert get_provider() is None


def test_one_provider(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    p = get_provider()
    assert isinstance(p, OpenAICompatProvider) and p.name == "sarvam"
    assert p.url == "https://api.sarvam.ai/v1/chat/completions" and p.model == "sarvam-105b"
    assert p.auth == "header:api-subscription-key"


def test_the_sarvam_key_is_the_one_used_for_speech(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "shared-key")
    assert get_provider().api_key == "shared-key"


def test_providers_are_cached_while_config_is_unchanged(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    assert get_provider() is get_provider()               # one connection pool, reused across messages
    monkeypatch.setenv("BRAIN_MODEL", "other")
    assert get_provider().model == "other"                # a config change is noticed


def test_an_unknown_provider_fails_loudly_and_names_the_choices(monkeypatch):
    monkeypatch.setenv("BRAIN", "skynet")
    with pytest.raises(ValueError, match="Unknown BRAIN provider 'skynet'.*sarvam"):
        get_provider()


# ---------------------------------------------------------------- models and URLs
def test_model_override_precedence(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.setenv("BRAIN_MODEL", "general-model")
    assert get_provider().model == "general-model"
    monkeypatch.setenv("BRAIN_MODEL_SARVAM", "sarvam-special")
    assert get_provider().model == "sarvam-special"        # the specific one wins


def test_base_url_can_be_overridden_per_provider(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.setenv("BRAIN_BASE_URL_SARVAM", "https://api.sarvam.ai/v2")
    assert get_provider().url == "https://api.sarvam.ai/v2/chat/completions"


def test_the_provider_builds_without_a_key():
    """Building is cheap and contacts nothing: a missing key is only an error when a call is made."""
    assert build_provider("sarvam").name == "sarvam" and KNOWN == ["sarvam", "openai"]


@pytest.mark.parametrize("value", ["sarvam,other", "openai_compat", "anthropic"])
def test_only_known_providers_are_accepted(monkeypatch, value):
    monkeypatch.setenv("BRAIN", value)
    with pytest.raises(ValueError, match="Unknown BRAIN provider"):
        get_provider()


def test_toolcall_defaults():
    assert ToolCall("help").args == {}


# ---------------------------------------------------------------- startup
def test_a_misconfigured_provider_stops_the_app_at_startup_not_on_the_first_message(monkeypatch):
    from app.main import create_app
    monkeypatch.setenv("BRAIN", "skynet")
    with pytest.raises(ValueError, match="Unknown BRAIN provider"):
        create_app(":memory:")


def test_the_app_starts_with_a_provider_that_has_no_key_yet(monkeypatch):
    """Building a provider contacts nothing, so a missing key is an error only when a call is made."""
    from app.main import create_app
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert create_app(":memory:") is not None


# ---------------------------------------------------------------- the smoke-test script
def test_check_llm_passes_a_well_behaved_provider_and_fails_a_poor_one(monkeypatch, capsys):
    import importlib.util, json
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("check_llm", Path(__file__).parent.parent / "scripts" / "check_llm.py")
    check_llm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check_llm)

    good = FakeProvider(turns=[[("log_entries", {"entries": [
        {"type": "income", "amount": 1400, "platform": "Swiggy"}, {"type": "expense", "amount": 250, "category": "fuel"}]})],
        [("analyze", {"group_by": "weekday"})], [("suggest", {"topic": "costs"})], [("help", {})]],
        texts=[json.dumps({"language": "hi-Latn", "reply": "Swiggy se ₹1,400 income, petrol ₹250 kharcha. Sahi hai?"}),
               json.dumps({"language": "hi-Latn", "reply": "Save ho gaya. Kharche ke baad ₹1,390 bache, target poora!",
                           "used": ["today_after_costs"]}),
               json.dumps({"language": "hi-Latn", "reply": "Shaniwar sabse accha, average ₹1,900. Somvar sabse kam, ₹800.",
                           "used": ["highest", "highest_value", "lowest", "lowest_value"]}),
               json.dumps({"chose": "rising_cost", "language": "hi-Latn",
                           "reply": "Pichhle 7 din mein petrol kamai ka 18% gaya, pehle 15% tha."}),
               json.dumps({"language": "hi-IN", "reply": "Swiggy से ₹1,400 आय और पेट्रोल ₹250 खर्च। सही है?"}),
               json.dumps({"language": "hi-Latn", "reply": "Petrol ka rate main nahi jaanta. Aap pooch sakte hain: "
                                                            "'is hafte petrol pe kitna kharcha hua'."})])
    assert check_llm.check(good) is True
    out = capsys.readouterr().out
    assert "[ ok ] picked log_entries" in out and "[ ok ] chose an insight from the facts" in out
    assert "facts used: ['today_after_costs']" in out
    assert "[ ok ] picked analyze by weekday" in out and "[ ok ] explained the analysis" in out
    assert "[ ok ] picked suggest" in out and "[ ok ] chose the suggestion about what was asked" in out
    assert "[ ok ] repeated the last question" in out and "[ ok ] answered without an invented number" in out

    plain = FakeProvider(turns=good.turns, texts=good.texts[:4] + [
        "Swiggy se ₹1,400 income aur petrol ₹250 kharcha. Sahi hai?",
        "Mujhe petrol ka aaj ka rate nahi pata. Aap pooch sakte hain: is hafte petrol pe kitna kharcha hua?"])
    assert check_llm.check(plain) is True                         # plain sentences, as Sarvam really answered
    capsys.readouterr()

    priced = FakeProvider(turns=good.turns, texts=good.texts[:5] + [json.dumps(
        {"language": "hi-Latn", "reply": "Aaj petrol ₹105 litre hai."})])
    assert check_llm.check(priced) is False
    assert "the answer was not used" in capsys.readouterr().out

    inventor = FakeProvider(turns=good.turns, texts=[good.texts[0], json.dumps(
        {"language": "hi-Latn", "reply": "Save ho gaya. Aaj ₹1,800 bache!"})])
    assert check_llm.check(inventor) is False
    assert "the model's insight was not used" in capsys.readouterr().out

    off_topic = FakeProvider(turns=good.turns, texts=good.texts[:3] + [json.dumps(
        {"chose": "rest_day", "language": "hi-Latn", "reply": "Somvar ko chhutti lo, ₹1,070 jaata hai."})])
    assert check_llm.check(off_topic) is False
    assert "the model chose 'rest_day' over the fuel suggestion" in capsys.readouterr().out

    no_analyze = FakeProvider(turns=[good.turns[0], [("query_summary", {"kind": "earnings"})]], texts=good.texts)
    assert check_llm.check(no_analyze) is False
    assert "[FAIL] expected analyze with group_by weekday" in capsys.readouterr().out

    wrong = FakeProvider(turns=[[("help", {})]], text="not json")
    wrong.last_response = {"choices": [{"message": {"content": "not json"}}]}
    assert check_llm.check(wrong) is False
    out = capsys.readouterr().out
    assert "[FAIL] expected one log_entries call" in out and "render fell back to English" in out
    assert "why  : no JSON object" in out and "model said: 'not json'" in out      # the next run shows the cause
    assert "the provider's whole reply" in out and '"content": "not json"' in out

    assert check_llm.check(FakeProvider(raises=LlmUnavailableError("401"))) is False


# ---------------------------------------------------------------- reasoning configuration
def test_sarvam_thinks_a_little_to_choose_and_not_at_all_to_reword(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    assert get_provider().reasoning == {"choose": "low", "complete": "off"}


def test_reasoning_can_be_overridden_for_both_calls(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.setenv("BRAIN_REASONING_SARVAM", "medium")
    assert get_provider().reasoning == {"choose": "medium", "complete": "medium"}
    monkeypatch.setenv("BRAIN_REASONING_SARVAM", "omit")
    assert get_provider().reasoning == {"choose": "omit", "complete": "omit"}


def test_the_budgets_are_generous_by_default(monkeypatch):
    """A reasoning model spends part of max_tokens thinking; running out leaves an empty reply. Unused budget
    costs nothing, so the defaults are high, and the interface leaves the choice to the provider."""
    import inspect
    from app.llm.base import LlmProvider
    assert inspect.signature(LlmProvider.choose_actions).parameters["max_tokens"].default is None
    assert inspect.signature(LlmProvider.complete).parameters["max_tokens"].default is None
    monkeypatch.setenv("BRAIN", "sarvam")
    p = get_provider()
    assert (p.max_tokens_choose, p.max_tokens_reply, p.client.timeout.read) == (16384, 8192, 60.0)


def test_the_budgets_and_timeout_are_configurable(monkeypatch):
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.setenv("BRAIN_MAX_TOKENS_CHOOSE", "32000")
    monkeypatch.setenv("BRAIN_MAX_TOKENS_REPLY", "12000")
    monkeypatch.setenv("BRAIN_TIMEOUT", "90")
    p = get_provider()
    assert (p.max_tokens_choose, p.max_tokens_reply, p.client.timeout.read) == (32000, 12000, 90.0)


@pytest.mark.parametrize("bad", ["", "abc", "0", "-5"])
def test_a_bad_budget_setting_falls_back_to_the_default(monkeypatch, bad):
    monkeypatch.setenv("BRAIN", "sarvam")
    monkeypatch.setenv("BRAIN_MAX_TOKENS_CHOOSE", bad)
    assert get_provider().max_tokens_choose == 16384


def test_check_llm_does_not_pass_english_that_was_only_relabelled(capsys):
    """Regression: the live check passed a reply that was our English sentence verbatim, labelled hi-Latn, because
    it checked only the language label. A rider would have read English."""
    import importlib.util, json
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("check_llm2", Path(__file__).parent.parent / "scripts" / "check_llm.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    english = "Please confirm: income ₹1,400 from Swiggy; expense ₹250 on fuel. Is that correct?"
    lazy = FakeProvider(turns=[[("log_entries", {"entries": [
        {"type": "income", "amount": 1400, "platform": "Swiggy"}, {"type": "expense", "amount": 250, "category": "fuel"}]})]],
        text=json.dumps({"language": "hi-Latn", "reply": english}))
    assert mod.check(lazy) is False
    assert "word for word in English" in capsys.readouterr().out


def test_another_model_behind_an_openai_compatible_api(monkeypatch):
    """For comparing models on the live eval: any OpenAI-compatible server, a bearer key, no reasoning field
    unless asked for (not every server accepts it)."""
    monkeypatch.setenv("BRAIN", "openai")
    monkeypatch.setenv("BRAIN_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("BRAIN_MODEL", "some-model")
    monkeypatch.setenv("BRAIN_API_KEY", "k")
    p = get_provider()
    assert (p.name, p.url, p.model, p.auth) == ("openai", "https://api.example.com/v1/chat/completions",
                                                "some-model", "bearer")
    assert p._headers()["Authorization"] == "Bearer k" and p._reasoning_field("choose") == {}


@pytest.mark.parametrize("url, model", [("", "m"), ("http://plain.example.com/v1", "m"), ("https://x.example/v1", "")])
def test_the_openai_compatible_provider_needs_an_https_url_and_a_model(monkeypatch, url, model):
    monkeypatch.setenv("BRAIN", "openai")
    monkeypatch.setenv("BRAIN_BASE_URL", url)
    monkeypatch.setenv("BRAIN_MODEL", model)
    with pytest.raises(ValueError, match="BRAIN_BASE_URL"):
        get_provider()
