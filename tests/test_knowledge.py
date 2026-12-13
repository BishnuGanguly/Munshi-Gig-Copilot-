"""The knowledge base (RAG for general questions): content validation, indexing, hybrid retrieval, the relevance
gate, the checks on generated answers, the service, and how it plugs into Munshi's replies."""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import knowledge
from app.core import brain, dates, db
from app.core.actions import REGISTRY
from app.core.brain import Understander
from app.knowledge import chunking, documents, generation, text as T
from app.knowledge.evaluation import evaluate
from app.knowledge.ingest import CONTENT_DIR, ingest
from app.knowledge.retrieval import Retriever
from app.knowledge.service import ANSWERED, NO_MATCH, NOT_GENERAL, UNANSWERED, KnowledgeService
from app.knowledge.store import KnowledgeStore
from app.main import create_app
from tests.fakes import FakeProvider

TODAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 10, 0, tzinfo=dates.IST)


def article(id_="e-shram", title="e-Shram card", status="published", url="https://eshram.gov.in",
            checked="2026-12-07", review="2027-03-07", questions=("e-Shram card kaise banaye", "ई-श्रम कार्ड कैसे बनाएं"),
            body="## What it is\ne-Shram is the national register of unorganised workers. Registration is free.\n\n"
                 "## Who can register\nWorkers aged 16 to 59 can register."):
    qs = "".join(f"\n  - {q}" for q in questions)
    src = f"source_url: {url}\n" if url else ""
    return (f"---\nid: {id_}\ntitle: {title}\nstatus: {status}\nsource_name: Labour Ministry\n{src}"
            f"checked_on: {checked}\nreview_by: {review}\ntags: [scheme]\nquestions:{qs}\n---\n{body}\n")


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "e-shram.md").write_text(article(), encoding="utf-8")
    (tmp_path / "heat.md").write_text(article(
        "heat-safety", "Riding in a heatwave", url="https://ndma.gov.in", questions=("garmi mein kaise ride karein",),
        body="## Warning signs\nDizziness and headache are signs of heat exhaustion. Drink water and rest in shade."),
        encoding="utf-8")
    (tmp_path / "README.md").write_text("not an article", encoding="utf-8")
    return tmp_path


@pytest.fixture
def store(folder):
    s = KnowledgeStore(":memory:")
    ingest(s, folder)
    return s


def good_answer(text="e-Shram portal ke hisaab se registration free hai.", cites=(1,), language="hi-Latn"):
    return json.dumps({"answerable": True, "language": language, "answer": text, "citations": list(cites)})


# ---------------------------------------------------------------- content
def test_a_valid_article_parses_with_its_metadata():
    d = documents.parse(article())
    assert (d.id, d.status, d.source_url, d.checked_on, d.review_by) == (
        "e-shram", "published", "https://eshram.gov.in", date(2026, 12, 7), date(2027, 3, 7))
    assert d.tags == ["scheme"] and d.questions == ["e-Shram card kaise banaye", "ई-श्रम कार्ड कैसे बनाएं"]


@pytest.mark.parametrize("text,problem", [
    ("no header here", "must start with a header"),
    (article().replace("title: e-Shram card\n", ""), "missing title"),
    (article(id_="E Shram!"), "id must be"),
    (article(status="live"), "status must be"),
    (article(url="http://eshram.gov.in"), "https://"),
    (article(url=None), "source_url is required"),
    (article(checked="2027-01-01", review="2026-12-01"), "review_by is before checked_on"),
    (article(checked="7 Dec"), "must be a date"),
    (article(body=""), "body is empty"),
])
def test_invalid_articles_are_refused_with_the_reason(text, problem):
    with pytest.raises(documents.DocumentError, match=problem):
        documents.parse(text)


def test_munshi_s_own_articles_need_no_outside_link():
    assert documents.parse(article(url=None).replace("source_name: Labour Ministry", "source_name: Munshi")).source_url is None


def test_a_folder_reports_bad_and_duplicate_files_and_skips_the_readme(tmp_path):
    (tmp_path / "a.md").write_text(article(), encoding="utf-8")
    (tmp_path / "b.md").write_text(article(), encoding="utf-8")            # same id
    (tmp_path / "c.md").write_text("broken", encoding="utf-8")
    (tmp_path / "README.md").write_text("docs", encoding="utf-8")
    loaded = documents.load_dir(tmp_path)
    assert [d.path for d in loaded.documents] == ["a.md"]
    assert set(loaded.errors) == {"b.md", "c.md"} and "already used" in loaded.errors["b.md"]


def test_every_shipped_article_is_valid_published_sourced_and_current():
    loaded = documents.load_dir(CONTENT_DIR)
    assert not loaded.errors, loaded.errors
    assert len(loaded.documents) >= 10
    for d in loaded.documents:
        assert d.status == "published" and d.is_servable(d.checked_on), d.id
        assert d.source_name == "Munshi" or d.source_url.startswith("https://"), d.id
        assert d.questions, f"{d.id} has no rider phrasings to search"


# ---------------------------------------------------------------- text and chunking
def test_every_shipped_article_meets_the_quality_bar():
    """Quality over quantity: findable in Hindi and Hinglish, short speakable sections, re-checked yearly, no
    placeholders, and each outside source names the facts its page must still state (scripts/kb_sources.py)."""
    loaded = documents.load_dir(CONTENT_DIR)
    bad = {d.id: documents.quality_problems(d) for d in loaded.documents if documents.quality_problems(d)}
    assert not bad, bad
    assert not documents.duplicate_questions(loaded.documents)


GOOD = article(questions=("e-Shram card kaise banaye", "ई-श्रम कार्ड कैसे बनाएं", "how to register on e-Shram",
                          "e-Shram ke liye kya chahiye")).replace("tags: [scheme]", "tags: [scheme]\nsource_terms: [e-Shram]")


@pytest.mark.parametrize("text,problem", [
    (GOOD, None),
    (article(), "only 2 rider questions"),
    (GOOD.replace("  - ई-श्रम कार्ड कैसे बनाएं\n", "  - e-Shram kya hai\n"), "no question in Devanagari"),
    (GOOD.replace("## What it is\n", "What it is\n").replace("## Who can register\n", "Who can register\n"),
     "must start with a '## ' heading"),
    (GOOD.replace("Registration is free.", "Registration is free. " + "More words here. " * 50), "is over 700"),
    (GOOD.replace("review_by: 2027-03-07", "review_by: 2028-03-07"), "more than 366 days"),
    (GOOD.replace("Registration is free.", "Registration costs Rs XXX. TODO check."), "placeholder"),
    (GOOD.replace("source_terms: [e-Shram]\n", ""), "source_terms missing"),
])
def test_quality_problems_are_named(text, problem):
    found = documents.quality_problems(documents.parse(text))
    assert (found == []) if problem is None else any(problem in f for f in found), found


def test_one_question_under_two_articles_is_reported():
    a, b = documents.parse(GOOD), documents.parse(GOOD.replace("id: e-shram", "id: e-shram-2"))
    assert documents.duplicate_questions([a, b])["e-shram card kaise banaye"] == ["e-shram", "e-shram-2"]


def test_the_source_check_reads_numbers_however_they_are_grouped():
    import scripts.kb_sources as ks
    assert ks.squash("Rs. 3,000  per Month") == "rs. 3000 per month"


def test_words_in_indian_scripts_are_kept_whole():
    assert T.tokens("ई-श्रम कार्ड कैसे बनाएं") == ["ई", "श्रम", "कार्ड", "कैसे", "बनाएं"]
    assert T.content_tokens("e-Shram card kaise banaye?") == ["shram", "card", "banaye"]


def test_greetings_and_fillers_leave_nothing_to_search():
    for q in ("namaste", "thank you", "phir se bolo", "नमस्ते", "kya hai"):
        assert T.content_tokens(q) == [], q


def test_misspelt_and_inflected_words_still_match():
    vocab = {"e", "shram", "registration", "pension", "बनाना"}
    assert T.matches("eshram", vocab) and T.matches("registrations", vocab) and T.matches("pensn", vocab)
    assert not T.matches("cricket", vocab)


def test_passages_carry_their_heading_and_are_split_with_overlap():
    doc = documents.parse(article(body="## Long\n" + "\n\n".join(f"Paragraph {i} " + "x" * 300 for i in range(5))))
    parts = chunking.chunk(doc)
    assert [c.id for c in parts] == [f"e-shram#{i}" for i in range(1, len(parts) + 1)] and len(parts) > 1
    assert all(c.heading == "Long" and len(c.text) <= chunking.MAX_CHARS for c in parts)
    assert parts[1].text.split("\n\n")[0] == parts[0].text.split("\n\n")[-1]       # one paragraph repeated


# ---------------------------------------------------------------- indexing
def test_ingest_is_incremental_and_removes_deleted_articles(folder):
    s = KnowledgeStore(":memory:")
    first = ingest(s, folder)
    assert sorted(first.added) == ["e-shram", "heat-safety"] and first.ok
    assert sorted(ingest(s, folder).unchanged) == ["e-shram", "heat-safety"]
    (folder / "e-shram.md").write_text(article(body="## New\nRegistration is free for every worker."), encoding="utf-8")
    assert ingest(s, folder).updated == ["e-shram"]
    (folder / "heat.md").unlink()
    assert ingest(s, folder).removed == ["heat-safety"]
    assert s.stats()["documents"] == 1
    assert Retriever(s).search("garmi mein kaise ride karein", today=TODAY).hits == []


def test_an_article_that_becomes_invalid_is_taken_out_of_answers(folder, store):
    (folder / "heat.md").write_text("---\nid: heat-safety\n---\nbroken", encoding="utf-8")
    report = ingest(store, folder)
    assert "heat.md" in report.errors and report.removed == ["heat-safety"]


def test_drafts_and_stale_articles_are_never_served(folder):
    (folder / "heat.md").write_text(article("heat-safety", "Heat", status="draft", url="https://ndma.gov.in",
                                            questions=("garmi mein kaise ride karein",)), encoding="utf-8")
    s = KnowledgeStore(":memory:")
    ingest(s, folder)
    assert Retriever(s).search("garmi mein kaise ride karein", today=TODAY).hits == []
    late = date(2027, 4, 1)                                                  # e-Shram's review date has passed
    assert Retriever(s).search("e-Shram card kaise banaye", today=late).hits == []
    assert Retriever(s, serve_stale=True).search("e-Shram card kaise banaye", today=late).hits


def test_the_index_rebuilds_itself_after_a_schema_change(tmp_path, folder):
    path = str(tmp_path / "kb.db")
    s = KnowledgeStore(path)
    ingest(s, folder)
    s.conn.execute("UPDATE kb_meta SET value = 'old' WHERE key = 'schema_version'")
    s.conn.commit()
    s2 = KnowledgeStore(path)
    assert s2.stats()["documents"] == 0                  # derived data dropped ...
    assert ingest(s2, folder).added                       # ... and rebuilt from the articles


# ---------------------------------------------------------------- retrieval
@pytest.mark.parametrize("q", ["e-Shram card kaise banaye", "ई-श्रम कार्ड", "eshram registration", "who can register for e-Shram"])
def test_questions_in_several_languages_find_the_article(store, q):
    hits = Retriever(store).search(q, today=TODAY).hits
    assert hits and hits[0].doc_id == "e-shram", q


def test_the_relevance_gate_refuses_unrelated_questions(store):
    for q in ("cricket score batao", "petrol ka rate", "namaste"):
        r = Retriever(store).search(q, today=TODAY)
        assert r.hits == [], q


def test_a_two_word_question_needs_both_words(store):
    assert Retriever(store).search("shram cricket", today=TODAY).hits == []


def test_the_shipped_knowledge_base_meets_the_retrieval_bar():
    """The golden questions: the regression gate for content and retrieval changes."""
    s = KnowledgeStore(":memory:")
    assert ingest(s).ok
    rep = evaluate(Retriever(s))
    assert rep.hit3 / rep.answerable >= 0.95, rep.lines()
    assert rep.hit1 / rep.answerable >= 0.85, rep.lines()
    assert rep.abstain_ok == rep.abstain_total, rep.lines()


# ---------------------------------------------------------------- checks on the generated answer
@pytest.fixture
def hits(store):
    return Retriever(store).search("e-Shram card kaise banaye", today=TODAY).hits


def test_a_grounded_cited_answer_passes_and_markers_are_removed(hits):
    a = generation.check(good_answer("e-Shram mein 16 se 59 saal ke workers register kar sakte hain [2]."), "q", hits)
    assert a.ok and a.answer == "e-Shram mein 16 se 59 saal ke workers register kar sakte hain." and a.cited == [hits[0]]


@pytest.mark.parametrize("raw,problem", [
    ("I think it is free", "no JSON"),
    (json.dumps({"answerable": False, "answer": ""}), "do not answer"),
    (good_answer(cites=()), "no citations"),
    (good_answer(cites=(9,)), "not given"),
    (good_answer("Registration costs Rs 50."), "numbers not in the sources: 50"),
    (good_answer("x" * 800), "too long"),
])
def test_answers_that_break_a_rule_are_rejected(hits, raw, problem):
    a = generation.check(raw, "e-Shram card kaise banaye", hits)
    assert not a.ok and problem in a.problem


# ---------------------------------------------------------------- the service
def test_the_service_answers_with_sources_and_records_a_trace(store):
    provider = FakeProvider(text=good_answer())
    a = KnowledgeService(store, provider).answer("e-Shram card kaise banaye", TODAY)
    assert a.status == ANSWERED and a.reply.startswith("e-Shram portal") and a.language == "hi-Latn"
    assert a.sources == [{"id": "e-shram", "title": "e-Shram card", "source_name": "Labour Ministry",
                          "source_url": "https://eshram.gov.in", "checked_on": "2026-12-07"}]
    t = store.recent_traces(1)[0]
    assert t["status"] == ANSWERED and json.loads(t["cited"]) == ["e-shram"] and "generate_ms" in json.loads(t["timings"])
    assert "Sources:" in provider.completes[0]["user"] and "[1] e-Shram card" in provider.completes[0]["user"]


TAMIL_ANSWER = good_answer("e-Shram போர்ட்டலின்படி பதிவு இலவசம்.", language="ta-IN")


def test_a_question_in_another_script_is_searched_again_in_english(store):
    provider = FakeProvider(texts=[json.dumps({"general": True, "query": "e-Shram card registration"}), TAMIL_ANSWER])
    a = KnowledgeService(store, provider).answer("இ-ஷ்ரம் கார்டு எப்படி பெறுவது", TODAY)
    assert a.status == ANSWERED and len(provider.completes) == 2
    assert store.recent_traces(1)[0]["search_query"] == "e-Shram card registration"
    assert "Write the reply in Tamil, in Tamil script" in provider.completes[1]["user"]


def test_a_tamil_question_answered_in_hinglish_is_asked_again_in_tamil(store):
    """Live eval: every Indian-language scheme question was answered in Hinglish."""
    provider = FakeProvider(texts=[json.dumps({"general": True, "query": "e-Shram card registration"}),
                                   good_answer(), TAMIL_ANSWER])
    a = KnowledgeService(store, provider).answer("இ-ஷ்ரம் கார்டு எப்படி பெறுவது", TODAY)
    assert a.status == ANSWERED and a.reply == "e-Shram போர்ட்டலின்படி பதிவு இலவசம்."
    assert "not in the rider's script" in provider.completes[2]["user"]


def test_a_question_in_an_indian_script_called_not_general_is_still_searched(store):
    """Live eval: a Gujarati e-Shram question was marked "not general" by the rewrite and went unanswered."""
    provider = FakeProvider(texts=[json.dumps({"general": False, "query": "e-Shram card registration"}),
                                   TAMIL_ANSWER])
    a = KnowledgeService(store, provider).answer("இ-ஷ்ரம் கார்டு எப்படி பெறுவது", TODAY)
    assert a.status == ANSWERED


def test_an_answer_the_rider_cannot_read_is_never_given(store):
    provider = FakeProvider(texts=[json.dumps({"general": True, "query": "e-Shram card registration"}),
                                   good_answer(), good_answer()])
    a = KnowledgeService(store, provider).answer("இ-ஷ்ரம் கார்டு எப்படி பெறுவது", TODAY)
    assert a.status == UNANSWERED and "not in the rider's script" in a.warnings[0]


def test_an_answer_in_prose_instead_of_json_is_asked_for_once_more(store):
    """Live eval: "accident insurance sasta kaun sa hai" got prose back and the rider heard nothing useful."""
    provider = FakeProvider(texts=["e-Shram registration is free.", good_answer()])   # found directly: no rewrite
    a = KnowledgeService(store, provider).answer("e-Shram card kaise banaye", TODAY)
    assert a.status == ANSWERED and "Reply with the JSON object only" in provider.completes[1]["user"]


def test_small_talk_and_unknown_topics_are_left_to_the_usual_reply(store):
    small_talk = FakeProvider(text=json.dumps({"general": False, "query": ""}))
    assert KnowledgeService(store, small_talk).answer("kaise ho bhai sab badhiya", TODAY).status == NOT_GENERAL
    nothing = FakeProvider(text=json.dumps({"general": True, "query": "cricket score today"}))
    assert KnowledgeService(store, nothing).answer("cricket score batao", TODAY).status == NO_MATCH
    assert KnowledgeService(store, None).answer("namaste", TODAY).status == NO_MATCH      # nothing to search


def test_a_rejected_or_failed_answer_never_reaches_the_rider(store):
    invented = KnowledgeService(store, FakeProvider(text=good_answer("Fee is Rs 500."))).answer("e-Shram card kaise banaye", TODAY)
    assert invented.status == UNANSWERED and invented.reply == "" and "numbers not in the sources" in invented.warnings[0]
    down = KnowledgeService(store, FakeProvider(raises=RuntimeError("timeout"))).answer("e-Shram card kaise banaye", TODAY)
    assert down.status == UNANSWERED and down.reply == ""


def test_traces_can_be_kept_without_the_question_text(store):
    KnowledgeService(store, None, trace_questions=False).answer("e-Shram card kaise banaye", TODAY)
    t = store.recent_traces(1)[0]
    assert t["question"] is None and t["search_query"] is None


# ---------------------------------------------------------------- inside Munshi
@pytest.fixture
def kb_on(monkeypatch, store):
    """Munshi with the knowledge base on, backed by the test index and a fake model."""
    def use(provider):
        svc = KnowledgeService(store, provider)
        monkeypatch.setattr(knowledge, "get_service", lambda: svc)
        return svc
    return use


def test_a_general_question_is_answered_from_the_knowledge_base(kb_on):
    kb_on(FakeProvider(text=good_answer()))
    conn = db.connect(":memory:")
    understander = Understander(REGISTRY, FakeProvider(turns=[[("help", {})]]))
    r = brain.handle(conn, "u", "e-Shram card kaise banaye", NOW, understander=understander)
    assert r.reply_user.startswith("e-Shram portal") and r.reply_language == "hi-Latn"
    assert [s["id"] for s in r.sources] == ["e-shram"]
    assert r.outcome.actions[-1]["name"] == "knowledge"


def test_money_questions_never_go_to_the_knowledge_base(kb_on, monkeypatch):
    svc = kb_on(FakeProvider(text=good_answer()))
    asked = []
    monkeypatch.setattr(svc, "answer", lambda q, today=None: asked.append(q))
    conn = db.connect(":memory:")
    understander = Understander(REGISTRY, FakeProvider(turns=[[("query_summary", {"kind": "summary"})]]))
    brain.handle(conn, "u", "aaj ka hisaab", NOW, understander=understander)
    assert asked == []


def test_without_a_match_munshi_gives_its_usual_reply(kb_on):
    kb_on(FakeProvider(text=json.dumps({"general": True, "query": "cricket score"})))
    conn = db.connect(":memory:")
    understander = Understander(REGISTRY, FakeProvider(turns=[[("help", {})]]))
    r = brain.handle(conn, "u", "cricket score batao", NOW, understander=understander)
    assert r.sources == [] and r.outcome.intent == "help" and r.reply_user


def test_switched_off_the_app_behaves_as_before(monkeypatch):
    monkeypatch.setenv("KNOWLEDGE", "off")
    knowledge.reset()
    assert knowledge.get_service() is None
    assert TestClient(create_app(":memory:")).get("/status").json()["knowledge"]["ready"] is False


def test_the_app_indexes_the_articles_and_reports_them(monkeypatch, tmp_path):
    monkeypatch.setenv("KNOWLEDGE", "on")
    monkeypatch.setenv("KNOWLEDGE_DB_PATH", str(tmp_path / "kb.db"))
    knowledge.reset()
    try:
        status = TestClient(create_app(":memory:")).get("/status").json()["knowledge"]
        assert status["ready"] and status["documents"] >= 10
        assert Path(tmp_path / "kb.db").exists()
    finally:
        knowledge.reset()


# ================================================================ follow-ups, time budget, regions
import threading  # noqa: E402
import time  # noqa: E402

from app import pipeline  # noqa: E402
from app.knowledge import regions as R  # noqa: E402
from app.knowledge.service import NOT_GENERAL as _NG, TIMEOUT, Deadline, KnowledgeTimeout  # noqa: E402

HISTORY = [{"rider": "e-Shram card kaise banaye", "munshi": "e-Shram portal par free registration hota hai."}]


def rewrite(query, followup=True, general=True):
    return json.dumps({"general": general, "followup": followup, "query": query})


# ---------------------------------------------------------------- follow-up questions
def test_a_follow_up_is_resolved_with_the_conversation_before_searching(store):
    provider = FakeProvider(texts=[rewrite("who can register for e-Shram age"), good_answer("16 se 59 saal ke workers.")])
    a = KnowledgeService(store, provider).answer("aur kis umar tak?", TODAY, history=HISTORY)
    assert a.status == ANSWERED and [s["id"] for s in a.sources] == ["e-shram"]
    rewrite_call, answer_call = provider.completes
    assert "Rider: e-Shram card kaise banaye" in rewrite_call["user"] and "The rider says: aur kis umar tak?" in rewrite_call["user"]
    assert "Conversation so far" in answer_call["user"] and "this means: who can register for e-Shram age" in answer_call["user"]
    t = store.recent_traces(1)[0]
    assert t["followup"] == 1 and t["search_query"] == "who can register for e-Shram age"


def test_a_new_topic_after_a_general_question_does_not_carry_the_old_one(store):
    provider = FakeProvider(texts=[rewrite("heat stroke riding", followup=False),
                                   good_answer("Chakkar aaye to chhaav mein ruko aur paani piyo.", language="hi-Latn")])
    a = KnowledgeService(store, provider).answer("garmi mein kaise ride karein", TODAY, history=HISTORY)
    assert a.status == ANSWERED and [s["id"] for s in a.sources] == ["heat-safety"]
    assert "Conversation so far" not in provider.completes[1]["user"]
    assert store.recent_traces(1)[0]["followup"] == 0


def test_a_number_from_the_conversation_is_not_proof(store):
    """The earlier reply said 70; only the passages and the current question count as sources of numbers."""
    history = [{"rider": "e-Shram kaise banaye", "munshi": "Fee 70 rupaye hai."}]
    provider = FakeProvider(texts=[rewrite("e-Shram registration fee"), good_answer("Fee 70 rupaye hai.")])
    a = KnowledgeService(store, provider).answer("aur fee kitni?", TODAY, history=history)
    assert a.status == UNANSWERED and "70" in a.warnings[0]


def test_thanks_after_a_general_answer_gets_the_usual_reply(store):
    provider = FakeProvider(text=rewrite("", followup=False, general=False))
    assert KnowledgeService(store, provider).answer("theek hai shukriya", TODAY, history=HISTORY).status == _NG


def test_without_a_model_a_follow_up_is_searched_as_said(store):
    a = KnowledgeService(store, None).answer("e-Shram card kaise banaye", TODAY, history=HISTORY)
    assert a.status == "no_model" and store.recent_traces(1)[0]["search_query"] == "e-Shram card kaise banaye"


def _log(conn, text, intent, reply="ok"):
    db.log_message(conn, "u", normalized_text=text, reply_english=reply, reply_user_language=reply, intent=intent)


def test_the_conversation_reaches_back_past_money_turns_to_a_general_question():
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")
    assert brain.knowledge_history(conn, "u") == []
    _log(conn, "aaj 500 kamaye", "log_entries")
    assert brain.knowledge_history(conn, "u") == []              # money only: no general question to follow up
    _log(conn, "e-Shram kaise banaye", "help", "e-Shram portal par.")
    _log(conn, "aaj ka hisaab", "query_summary")                 # money in between: the topic is still there
    history = brain.knowledge_history(conn, "u")
    assert [h["rider"] for h in history] == ["aaj 500 kamaye", "e-Shram kaise banaye", "aaj ka hisaab"]
    assert history[1]["munshi"] == "e-Shram portal par."
    long_ago = (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("UPDATE messages SET created_at = ?", (long_ago,))
    assert brain.knowledge_history(conn, "u") == []              # too long ago to be a follow-up


def test_munshi_passes_the_conversation_and_the_rider_s_state(kb_on, monkeypatch):
    svc = kb_on(FakeProvider(text=good_answer()))
    seen = {}
    monkeypatch.setattr(svc, "answer", lambda q, today=None, history=None, region=None: seen.update(
        q=q, history=history, region=region))
    conn = db.connect(":memory:")
    db.ensure_user(conn, "u")
    db.set_region(conn, "u", "karnataka")
    _log(conn, "e-Shram kaise banaye", "help", "e-Shram portal par.")
    understander = Understander(REGISTRY, FakeProvider(turns=[[("help", {})]]))
    brain.handle(conn, "u", "aur documents?", NOW, understander=understander)
    assert seen == {"q": "aur documents?", "region": "karnataka",
                    "history": [{"rider": "e-Shram kaise banaye", "munshi": "e-Shram portal par."}]}


# ---------------------------------------------------------------- time budget
class SlowProvider(FakeProvider):
    def __init__(self, delay, **kw):
        super().__init__(**kw)
        self.delay = delay

    def complete(self, system, user, max_tokens=512):
        time.sleep(self.delay)
        return super().complete(system, user, max_tokens)


def test_a_slow_model_gives_up_at_the_budget_and_munshi_replies_as_usual(store):
    svc = KnowledgeService(store, SlowProvider(1.0, text=good_answer()), timeout=0.2)
    t = time.perf_counter()
    a = svc.answer("e-Shram card kaise banaye", TODAY)
    assert time.perf_counter() - t < 0.8
    assert a.status == TIMEOUT and a.reply == "" and a.warnings == ["knowledge_timeout"]
    assert store.recent_traces(1)[0]["status"] == TIMEOUT


def test_a_model_within_the_budget_answers_normally(store):
    a = KnowledgeService(store, SlowProvider(0.05, text=good_answer()), timeout=2).answer("e-Shram card kaise banaye", TODAY)
    assert a.status == ANSWERED


def test_without_a_budget_steps_run_in_the_caller_s_thread():
    assert Deadline(0).run(threading.current_thread) is threading.current_thread()
    with pytest.raises(KnowledgeTimeout):
        Deadline(0.001).run(time.sleep, 0.5)


# ---------------------------------------------------------------- regions
def test_region_names_cities_and_scripts_are_recognised():
    assert R.mentioned("Bengaluru mein gig workers ka kanoon") == {"karnataka"}
    assert R.mentioned("जयपुर में") == {"rajasthan"} and R.mentioned("west bengal") == {"west-bengal"}
    assert R.mentioned("e-Shram card kaise banaye") == set()
    assert R.normalize("Bangalore") == "karnataka" and R.normalize("tamil-nadu") == "tamil-nadu"
    assert R.normalize("Atlantis") is None


def test_an_article_s_regions_must_be_known():
    assert documents.parse(article().replace("tags: [scheme]", "tags: [scheme]\nregions: [karnataka]")).regions == ["karnataka"]
    with pytest.raises(documents.DocumentError, match="unknown regions"):
        documents.parse(article().replace("tags: [scheme]", "tags: [scheme]\nregions: [bangalore]"))


@pytest.fixture
def regional(folder):
    (folder / "ka.md").write_text(article(
        "karnataka-act", "Karnataka gig workers law", url="https://prsindia.org/ka", questions=("welfare board kya hai",),
        body="## Welfare board\nThe welfare board registers platform gig workers in the state.").replace(
        "tags: [scheme]", "tags: [law]\nregions: [karnataka]"), encoding="utf-8")
    s = KnowledgeStore(":memory:")
    ingest(s, folder)
    return s


@pytest.mark.parametrize("question,rider,found", [
    ("welfare board kya hai", None, True),                   # unknown: served, and the answer says where it applies
    ("welfare board kya hai", "karnataka", True),
    ("welfare board kya hai", "delhi", False),               # a rider elsewhere does not get another state's law
    ("Delhi mein welfare board kya hai", None, False),       # the question is about another state
    ("Bengaluru mein welfare board kya hai", "delhi", True),  # the question names the state: it wins
])
def test_state_specific_articles_answer_only_where_they_apply(regional, question, rider, found):
    r = Retriever(regional).search(question, today=TODAY, region=rider)
    assert ("karnataka-act" in [h.doc_id for h in r.hits]) is found
    if not found:
        assert [h.rejected_for for h in r.rejected if h.doc_id == "karnataka-act"][0] == "region"


def test_the_model_is_told_where_an_article_applies(regional):
    hits = Retriever(regional).search("welfare board kya hai", today=TODAY).hits
    assert "applies only in Karnataka" in generation.format_sources(hits)


@pytest.mark.sqlite_only
def test_migration_7_adds_the_rider_s_region():
    conn = db.connect(":memory:")
    assert "region" in {r["name"] for r in conn.execute("PRAGMA table_info(users)")} and db.SCHEMA_VERSION >= 7


def test_traces_survive_an_index_rebuild(tmp_path, folder):
    path = str(tmp_path / "kb.db")
    s = KnowledgeStore(path)
    ingest(s, folder)
    KnowledgeService(s, None).answer("e-Shram card kaise banaye", TODAY)
    s.conn.execute("UPDATE kb_meta SET value = 'old' WHERE key = 'schema_version'")
    s.conn.commit()
    s2 = KnowledgeStore(path)
    assert s2.stats()["documents"] == 0 and s2.stats()["traces"] == 1


def test_no_shipped_case_leaks_another_state_s_law():
    s = KnowledgeStore(":memory:")
    ingest(s)
    assert evaluate(Retriever(s)).leaks == 0


def test_a_source_number_in_the_answer_is_not_spoken_or_taken_for_a_fact(hits):
    """Live eval: "Source 1 ke mutabik ..." was refused because "1" is not a number in the sources."""
    raw = good_answer("Source 1 ke mutabik, e-Shram portal par registration free hai.")
    a = generation.check(raw, "e-Shram kaise banaye", hits)
    assert a.ok and a.answer == "e-Shram portal par registration free hai."


def test_a_scheme_detail_not_found_is_never_called_not_my_job():
    assert "never say it is not your job" in brain.SYSTEM_CONVERSE


# ---------------------------------------------------------------- emergency answers (finale day)
@pytest.fixture(scope="module")
def real_store():
    from app.knowledge.ingest import CONTENT_DIR
    s = KnowledgeStore(":memory:")
    ingest(s, CONTENT_DIR)
    return s


def test_an_emergency_question_puts_who_to_call_first(real_store):
    for q in ("accident ho gaya kya karun", "accident happened what to do", "met with an accident",
              "aksident ho gaya", "heart attack aaya hai", "aag lag gayi"):
        assert Retriever(real_store).search(q, today=TODAY).hits[0].doc_id == "emergency-numbers", q


def test_an_answer_naming_a_scheme_it_was_not_given_is_asked_again(real_store):
    """Live eval: an accident-treatment answer said "e-Shram portal ke hisaab se" (the prompt's own example)."""
    hits = Retriever(real_store).search("hospital ka kharcha kaun dega accident mein", today=TODAY).hits
    assert {h.doc_id for h in hits} >= {"road-accident-treatment"}
    wrong = good_answer("e-Shram portal ke hisaab se 7 din ka cashless ilaaj milta hai.")
    assert "named a scheme" in generation.check(wrong, "hospital ka kharcha", hits).problem
    right = good_answer("PM-RAHAT ke hisaab se 1.5 lakh tak 7 din ka cashless ilaaj milta hai.")
    provider = FakeProvider(texts=[wrong, right])
    a = generation.Answerer(provider).answer("hospital ka kharcha kaun dega accident mein", hits)
    assert a.ok and a.answer.startswith("PM-RAHAT") and len(provider.requests) == 2


def test_a_rejected_emergency_answer_says_the_call_first_passage(real_store):
    """Live: answers that said the source's checked date were refused, and "ambulance ka number" got "I don't know"."""
    dated = good_answer("Home Affairs (checked 2026-12-12) ke hisaab se 112 dial karein.")
    assert generation.check(dated, "aag lag gayi", Retriever(real_store).search("aag lag gayi", today=TODAY).hits).ok
    refused = json.dumps({"answerable": False, "answer": ""})
    service = KnowledgeService(real_store, FakeProvider(texts=[refused, refused]))
    a = service.answer("aag lag gayi", today=TODAY)
    assert a.answered and "112" in a.reply and a.sources[0]["id"] == "emergency-numbers"
    assert "call-first passage" in a.warnings[0]
    # anything else that is refused still gets Munshi's usual reply
    service = KnowledgeService(real_store, FakeProvider(texts=[refused, refused]))
    assert not service.answer("PMSBY ka premium", today=TODAY).answered


def test_an_emergency_read_as_a_tip_request_is_still_answered(monkeypatch, real_store):
    """Live: "accident ho gaya kya karun" was once taken as a request for a tip, and got a reply about entries."""
    svc = KnowledgeService(real_store, FakeProvider(text=good_answer("Turant 112 dial karein.")))
    monkeypatch.setattr(knowledge, "get_service", lambda: svc)
    conn = db.connect(":memory:")
    tip = Understander(REGISTRY, FakeProvider(turns=[[("suggest", {})]]))
    r = brain.handle(conn, "u", "accident ho gaya kya karun", NOW, understander=tip, renderer=None)
    assert "112" in r.reply_user and r.sources and r.sources[0]["id"] == "emergency-numbers"
    # a money question that only sounds like it ("kal 108 kamaye") never goes there
    asked = []
    monkeypatch.setattr(svc, "answer", lambda *a, **k: asked.append(a))
    brain.handle(conn, "u", "kal kitna kamaya", NOW, understander=Understander(
        REGISTRY, FakeProvider(turns=[[("query_summary", {"kind": "summary"})]])), renderer=None)
    assert asked == []


def test_numbered_steps_are_not_numbers_the_sources_must_contain(real_store):
    hits = Retriever(real_store).search("aag lag gayi", today=TODAY).hits
    steps = good_answer("1. Turant 112 dial karein. 2. Ambulance ke liye 108. 3) Surakshit jagah jaayein.")
    assert generation.check(steps, "aag lag gayi", hits).ok
    assert "numbers not in the sources: 5" in generation.check(good_answer("5. Turant 112 aur 5 dial karein."),
                                                               "aag lag gayi", hits).problem


@pytest.mark.parametrize("q", ["accident insurance sasta kaun sa hai?", "sasta bima kaun sa hai",
                               "cheap accident insurance for riders"])
def test_the_accident_insurance_passage_is_given_for_cheap_cover(real_store, q):
    """Live: after the accident articles, "accident insurance sasta kaun sa hai" got "How to join" and "Life cover"
    but not PMSBY itself (two passages per article), and the model said the sources did not answer it."""
    hits = Retriever(real_store).search(q, today=TODAY).hits
    assert "Accident cover: PMSBY" in [h.heading for h in hits]
