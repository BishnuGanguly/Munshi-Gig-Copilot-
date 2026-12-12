"""Knowledge documents: Markdown files with a small header, validated before anything is indexed.

    ---
    id: e-shram                         # stable, lowercase, letters/digits/hyphens; the citation key
    title: e-Shram card
    status: published                   # draft | published | retired; only published is served
    source_name: Ministry of Labour and Employment
    source_url: https://eshram.gov.in   # required unless source_name is "Munshi"
    checked_on: 2026-12-07              # when a person last checked it against the source
    review_by: 2027-03-07               # after this it is stale and not served
    tags: [scheme, registration]
    regions: [karnataka]                # optional: the states it applies in (see regions.py); none = all of India
    source_terms: [16, 59, Aadhaar]     # optional: words the source page must contain (scripts/kb_sources.py)
    questions:                          # how riders ask it, in their languages; indexed for search
      - e-Shram card kaise banaye
      - ई-श्रम कार्ड कैसे बनाएं
    ---
    ## A heading
    Short paragraphs ...

The header is a deliberately small YAML subset (scalars, [a, b] lists and "- item" lists), parsed here, so
the app needs no YAML library.
"""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import regions as R

STATUSES = ("draft", "published", "retired")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
REQUIRED = ("id", "title", "status", "source_name", "checked_on", "review_by")
MAX_BODY_CHARS = 12_000


class DocumentError(ValueError):
    pass


@dataclass
class Document:
    id: str
    title: str
    status: str
    source_name: str
    source_url: str | None
    checked_on: date
    review_by: date
    body: str
    path: str = ""
    tags: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    regions: list[str] = field(default_factory=list)
    source_terms: list[str] = field(default_factory=list)

    @property
    def content_hash(self) -> str:
        """Changes whenever anything that affects search or answers changes."""
        parts = [self.id, self.title, self.status, self.source_name, self.source_url or "", self.checked_on.isoformat(),
                 self.review_by.isoformat(), "|".join(self.tags), "|".join(self.questions), "|".join(self.regions), self.body]
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()

    def is_servable(self, today: date) -> bool:
        return self.status == "published" and today <= self.review_by


def _scalar(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return v


def parse_header(text: str) -> dict:
    data: dict = {}
    key = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split(" #")[0].rstrip() if " #" in raw and not raw.strip().startswith("- ") else raw.rstrip()
        if not line.strip():
            continue
        if line.lstrip().startswith("- "):
            if key is None or not isinstance(data.get(key), list):
                raise DocumentError(f"header line {n}: a list item with no list above it")
            data[key].append(_scalar(line.lstrip()[2:]))
            continue
        if ":" not in line or line.startswith(" "):
            raise DocumentError(f"header line {n}: expected 'name: value'")
        key, value = line.split(":", 1)
        key, value = key.strip(), value.strip()
        if not value:
            data[key] = []
        elif value.startswith("[") and value.endswith("]"):
            data[key] = [_scalar(x) for x in value[1:-1].split(",") if x.strip()]
        else:
            data[key] = _scalar(value)
    return data


def _date(data: dict, name: str) -> date:
    try:
        return date.fromisoformat(str(data[name]))
    except ValueError:
        raise DocumentError(f"{name} must be a date like 2026-12-07") from None


def parse(text: str, path: str = "") -> Document:
    """One document from its file text. Raises DocumentError with every problem found."""
    m = re.match(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", text, re.S)
    if not m:
        raise DocumentError("must start with a header between two '---' lines")
    data, body = parse_header(m.group(1)), m.group(2).strip()
    problems = [f"missing {k}" for k in REQUIRED if not data.get(k)]
    if problems:
        raise DocumentError("; ".join(problems))
    if not _ID.match(str(data["id"])):
        problems.append("id must be lowercase letters, digits and hyphens")
    if data["status"] not in STATUSES:
        problems.append(f"status must be one of {', '.join(STATUSES)}")
    url = data.get("source_url") or None
    if url and not str(url).startswith("https://"):
        problems.append("source_url must start with https://")
    if not url and data["source_name"] != "Munshi":
        problems.append("source_url is required for an outside source")
    for list_field in ("tags", "questions", "regions", "source_terms"):
        if list_field in data and not isinstance(data[list_field], list):
            problems.append(f"{list_field} must be a list")
    if isinstance(data.get("regions"), list):
        unknown = [r for r in data["regions"] if r not in R.REGIONS]
        if unknown:
            problems.append(f"unknown regions {unknown}: use the ids in app/knowledge/regions.py")
    if not body:
        problems.append("the body is empty")
    if len(body) > MAX_BODY_CHARS:
        problems.append(f"the body is over {MAX_BODY_CHARS} characters; split it into smaller documents")
    checked, review = _date(data, "checked_on"), _date(data, "review_by")
    if review < checked:
        problems.append("review_by is before checked_on")
    if problems:
        raise DocumentError("; ".join(problems))
    return Document(id=data["id"], title=data["title"], status=data["status"], source_name=data["source_name"],
                    source_url=url, checked_on=checked, review_by=review, body=body, path=path,
                    tags=list(data.get("tags") or []), questions=list(data.get("questions") or []),
                    regions=list(data.get("regions") or []),
                    source_terms=list(data.get("source_terms") or []))


# ---------------------------------------------------------------- quality (stricter than parsing)
MIN_QUESTIONS = 4
MAX_SECTION_CHARS = 700         # one section is what an answer is built from: short enough to speak
MAX_REVIEW_DAYS = 366           # a published fact must be re-checked at least once a year
_PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|lorem ipsum)\b|\[(citation needed|source)\]|XX+", re.IGNORECASE)
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_LATIN = re.compile(r"[A-Za-z]")


def quality_problems(doc: Document) -> list[str]:
    """What keeps a parsable article from being a good one. Shipped articles must have none (a test checks
    them all): the rule is a few accurate, findable, speakable articles, not many."""
    problems = []
    if len(doc.questions) < MIN_QUESTIONS:
        problems.append(f"only {len(doc.questions)} rider questions; give at least {MIN_QUESTIONS}")
    if not any(_DEVANAGARI.search(q) for q in doc.questions):
        problems.append("no question in Devanagari: a Hindi question could miss it")
    if not any(_LATIN.search(q) and not _DEVANAGARI.search(q) for q in doc.questions):
        problems.append("no question in Roman letters (Hinglish or English)")
    sections = re.split(r"(?m)^## ", doc.body)
    if not doc.body.lstrip().startswith("## "):
        problems.append("the body must start with a '## ' heading")
    for sec in sections[1:]:
        heading, _, text = sec.partition("\n")
        if not text.strip():
            problems.append(f"section {heading.strip()!r} is empty")
        elif len(text.strip()) > MAX_SECTION_CHARS:
            problems.append(f"section {heading.strip()!r} is over {MAX_SECTION_CHARS} characters; split it")
    if (doc.review_by - doc.checked_on).days > MAX_REVIEW_DAYS:
        problems.append(f"review_by is more than {MAX_REVIEW_DAYS} days after checked_on")
    if _PLACEHOLDER.search(doc.body) or _PLACEHOLDER.search(doc.title):
        problems.append("placeholder text left in")
    if doc.source_url and not doc.source_terms:
        problems.append("source_terms missing: name a few words the source page must contain, so a changed or "
                        "moved source is noticed")
    return problems


def duplicate_questions(docs: list[Document]) -> dict[str, list[str]]:
    """The same rider question listed under two articles: search could not tell them apart."""
    seen: dict[str, list[str]] = {}
    for d in docs:
        for q in d.questions:
            seen.setdefault(" ".join(q.lower().split()), []).append(d.id)
    return {q: ids for q, ids in seen.items() if len(set(ids)) > 1}


@dataclass
class LoadResult:
    documents: list[Document]
    errors: dict[str, str]          # file name -> what is wrong with it


def load_dir(folder: str | Path) -> LoadResult:
    """Every *.md document in a folder (README.md excluded). A bad file is reported, never half-loaded."""
    docs, errors, seen = [], {}, {}
    for path in sorted(Path(folder).glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        try:
            doc = parse(path.read_text(encoding="utf-8"), path.name)
        except (DocumentError, UnicodeDecodeError) as exc:
            errors[path.name] = str(exc)
            continue
        if doc.id in seen:
            errors[path.name] = f"id {doc.id!r} is already used by {seen[doc.id]}"
            continue
        seen[doc.id] = path.name
        docs.append(doc)
    return LoadResult(docs, errors)
