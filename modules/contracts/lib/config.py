"""What the practice says about its contracts (``[practice.contracts]``), checked, and the small clean-ups every other part uses.

The practice's table, as an overlay sets it::

    [practice.contracts]
    name = "SBIR"                                     # what the practice calls these contracts: begins each batch's title ("SBIR topics: December 2026"); "Contract" when none
    stand_in = false                                  # true in a demo: no network, invented topics
    api = "https://api.www.sbir.gov/public/api"       # SBIR.gov's public API (no key)
    agencies = ["DOE", "NSF", "NASA"]                 # asked of the API one at a time; an export is kept to them too
    programs = ["SBIR", "STTR"]                       # empty: both
    keywords = ["open-source", "python", "machine learning"]   # a topic must name one of them; empty: every topic
    max_topics = 30                                   # the most a batch holds
    lead = "priya"                                    # the member who leads each month's review (a person who holds contracts-lead)
    space = "SBIR opportunities"                      # the wiki page (title or key) each month's batch goes under; made, published, when not there
    company_pages = ["Capability statement", "Past performance: ..."]   # the published wiki pages (titles or keys) the review measures against

Nothing here reads the network or the database beyond ``hub.practice``."""

import re
import unicodedata
from urllib.parse import urlsplit

DEFAULT_API = "https://api.www.sbir.gov/public/api"
MAX_TOPICS = 200            # the topics table holds at most this many rows
DEFAULT_TOPICS = 30
NAME = "Contract"           # what the practice calls its contracts, when it names none
SPACE = "{name} opportunities"   # the wiki page the batches sit under, when the practice names none
PAGE_ROWS = 25              # solicitations asked for at a time (the API allows up to 50)
MIN_ROWS = 5
MAX_PAGES = 40              # pages read for one agency: a loop that never ends is no month's work
FAILURES = 3                # reads that fail in a row before the batch says so and waits for an export
# what is dropped from words that come from outside: every control character and every format character (Unicode
# category Cf: bidi marks and overrides, zero-width spaces, soft hyphens, tag characters, ...), which reorder, hide or
# smuggle what is read. A new line and a tab are kept by ``block``; ``plain`` makes all white space single spaces.
_DROP = ("Cc", "Cf")
PERIOD = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def plain(text, cap: int) -> str:
    """Words from outside, made safe to keep and show: no control characters or format characters (category Cc or Cf),
    white space as single spaces, cut at ``cap`` characters."""
    out = "".join(" " if c in "\t\r\n  " else c for c in str(text if text is not None else "")
                  if c in "\t\r\n  " or unicodedata.category(c) not in _DROP)
    return " ".join(out.split())[:cap]


def block(text, cap: int) -> str:
    """The same for a longer text that keeps its lines: no control or format characters but a new line and a tab, cut at
    ``cap`` characters."""
    return "".join(c for c in str(text if text is not None else "").replace("\r\n", "\n").replace("\r", "\n")
                   if c in "\n\t" or unicodedata.category(c) not in _DROP)[:cap]


def web(address, cap: int = 400) -> str:
    """An address as the agency gave it, kept only when it is an http or https one with a host; else nothing."""
    text = plain(address, cap + 1)
    if len(text) > cap or " " in text:
        return ""
    parts = urlsplit(text)
    return text if parts.scheme in ("http", "https") and parts.hostname and not parts.username and not parts.password else ""


def _words(raw, key: str) -> list[str]:
    rows = raw.get(key) or []
    if isinstance(rows, str):
        rows = [rows]
    if not isinstance(rows, list) or not all(isinstance(r, str) for r in rows):
        raise ValueError(f"[practice.contracts] {key} is a list of words, such as [\"DOE\", \"NSF\"]")
    return [" ".join(r.split()) for r in rows if r.strip()]


def settings(hub) -> dict:
    """The practice's contract settings, checked and filled in. Raises ValueError, in words, for one that cannot work."""
    raw = (hub.practice or {}).get("contracts") or {}
    if not isinstance(raw, dict):
        raise ValueError("[practice.contracts] is a table")
    api = str(raw.get("api") or DEFAULT_API).strip().rstrip("/")
    parts = urlsplit(api)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query:
        raise ValueError(f"[practice.contracts] api is the https address of SBIR.gov's public API, such as {DEFAULT_API}, "
                         f"with no credentials or query in it, not {api[:60]!r}")
    try:
        most = int(DEFAULT_TOPICS if raw.get("max_topics") is None else raw.get("max_topics"))
    except (TypeError, ValueError):
        raise ValueError("[practice.contracts] max_topics is a whole number, from 1") from None
    if not 1 <= most <= MAX_TOPICS:
        raise ValueError(f"[practice.contracts] max_topics is a whole number from 1 to {MAX_TOPICS}")
    lead = str(raw.get("lead") or "").strip()
    name = " ".join(str(raw.get("name") or NAME).split())[:40] or NAME
    return {"name": name, "api": api, "stand_in": raw.get("stand_in") is True, "agencies": _words(raw, "agencies"),
            "programs": [p.upper() for p in _words(raw, "programs")], "keywords": _words(raw, "keywords"),
            "max_topics": most, "lead": lead, "space": " ".join(str(raw.get("space") or SPACE.format(name=name)).split()),
            "company_pages": _words(raw, "company_pages")}


def month_of(hub) -> str:
    """The practice's month now, as ``2026-12``."""
    return hub.engine.now().date().isoformat()[:7]


def month_before(period: str) -> str:
    """``2026-01`` as ``2025-12``."""
    year, month = (int(x) for x in str(period).split("-"))
    return f"{year - 1}-12" if month == 1 else f"{year}-{month - 1:02d}"


def month_words(period: str) -> str:
    """``2026-12`` as ``December 2026``."""
    import calendar
    if not PERIOD.fullmatch(str(period or "")):
        return str(period or "")
    year, month = str(period).split("-")
    return f"{calendar.month_name[int(month)]} {year}"
