"""Where the topics come from: SBIR.gov's public API (a page at a time, no key) and an export a person attaches (JSON in the
API's own shape, or a CSV with a topic on each row), made into the same thing, a list of solicitations with their topics,
then filtered by the practice's settings and made into the rows of a batch.

Everything here is words a stranger wrote: it is cleaned and cut as it comes in (``lib.config.plain`` / ``block``), every
address is kept only if it is an http or https one, and nothing is run or followed."""

import csv
import io
import json
import re
from datetime import date, datetime

DESCRIPTION_CAP = 8000      # characters of one topic's description kept
TITLE_CAP = 300
EXPORT_CAP = 20 * 1024 * 1024   # an export is read whole: it is at most what a file may be
_SKIP = {"of", "and", "the", "for"}


def _lb():
    return lib   # noqa: F821  (the module's own ``lib``: every file of lib/ by name)


# ------------------------------------------------------------------------------------------------------ the API
def connect(hub, cfg: dict, actor: dict | None = None):
    """The hub's outside client for SBIR.gov: public (no key, no Authorization header, never a post)."""
    return hub.outside("sbir-gov", base=cfg["api"], public=True, actor=actor)


def fetch_page(client, agency: str, start: int, rows: int) -> list[dict]:
    """One page of open solicitations: ``rows`` of them from ``start``, for ``agency`` (all, when it is empty). The
    answer is a list of solicitations in the API's own shape; anything else is a failure, said in words."""
    params = {"open": 1, "rows": int(rows), "start": int(start)}
    if agency:
        params["agency"] = agency
    status, _headers, body = client.get("/solicitations", params)
    if status != 200:
        raise RuntimeError(f"SBIR.gov answered {status} for the open solicitations")
    return solicitations_in(body, "SBIR.gov's answer")


def solicitations_in(body, what: str) -> list[dict]:
    """The list of solicitations in a parsed JSON ``body``: a list, or an object holding one under ``solicitations`` or
    ``results``. Anything else is refused, in words."""
    if isinstance(body, dict):
        for key in ("solicitations", "results"):
            if isinstance(body.get(key), list):
                body = body[key]
                break
    if not isinstance(body, list) or not all(isinstance(s, dict) for s in body):
        raise ValueError(f"{what} is not a list of solicitations (a list, or an object with the list under "
                         f"\"solicitations\" or \"results\")")
    return body


# --------------------------------------------------------------------------------------------------- the export
CSV_NEEDS = ("topic_number",)
CSV_FIELDS = ("topic_number", "topic_title", "topic_description", "sbir_topic_link", "solicitation_number",
              "solicitation_title", "agency", "branch", "program", "phase", "close_date")


def parse_export(data: bytes, name: str = "") -> list[dict]:
    """The solicitations an attached export holds. JSON in the API's shape (a list, or an object with a list under
    ``solicitations`` or ``results``), or a CSV with a topic on each row and a header naming its columns
    (``topic_number``, ``topic_title``, ``topic_description``, ``sbir_topic_link``, ``solicitation_number``,
    ``solicitation_title``, ``agency``, ``branch``, ``program``, ``phase``, ``close_date``). Anything else is refused, in words."""
    if not data:
        raise ValueError("the export is empty")
    if len(data) > EXPORT_CAP:
        raise ValueError("the export is too large to read here")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("the export is not text (it is not UTF-8): export JSON or CSV from SBIR.gov") from None
    lead = text.lstrip()[:1]
    if lead in ("[", "{"):
        try:
            body = json.loads(text)
        except (ValueError, RecursionError):   # not JSON, or nested so deep that reading it would not end
            raise ValueError("the export looks like JSON but does not read as JSON: export it again from SBIR.gov") from None
        return solicitations_in(body, "the export")
    reader = csv.DictReader(io.StringIO(text))
    head = [h.strip() for h in (reader.fieldnames or []) if h is not None]
    if not text.strip() or not all(n in head for n in CSV_NEEDS):
        raise ValueError("this is not an SBIR export Nova can read: attach JSON in the shape the SBIR.gov API gives, or a "
                         "CSV with a header row naming the topic_number column (and topic_title, topic_description, "
                         "sbir_topic_link, solicitation_number, solicitation_title, agency, branch, program, phase, "
                         "close_date) and one topic on each row")
    try:
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError(f"the export does not read as CSV ({_lb().config.plain(exc, 100)}): export it again from SBIR.gov") from None
    return _group(rows)


def _group(rows: list[dict]) -> list[dict]:
    """CSV rows (a topic each) as solicitations with topics, by their solicitation number (and title)."""
    out: dict = {}
    for r in rows:
        r = {str(k).strip(): (v or "") for k, v in r.items() if k is not None}
        key = (r.get("solicitation_number", "").strip(), r.get("solicitation_title", "").strip())
        sol = out.setdefault(key, {"solicitation_number": key[0], "solicitation_title": key[1],
                                   "agency": r.get("agency", ""), "branch": r.get("branch", ""),
                                   "program": r.get("program", ""), "phase": r.get("phase", ""),
                                   "close_date": r.get("close_date", ""), "solicitation_topics": []})
        sol["solicitation_topics"].append({"topic_number": r.get("topic_number", ""), "topic_title": r.get("topic_title", ""),
                                           "topic_description": r.get("topic_description", ""),
                                           "sbir_topic_link": r.get("sbir_topic_link", ""),
                                           "branch": r.get("branch", "")})
    return list(out.values())


# ---------------------------------------------------------------------------------------------------- filtering
def _initials(name: str, skip: bool) -> str:
    return "".join(w[0] for w in re.findall(r"[A-Za-z]+", name) if not (skip and w.lower() in _SKIP)).upper()


def agency_matches(wanted: list[str], agency: str) -> bool:
    """Whether an agency (as an export names it: ``Department of Energy`` or ``DOE``) is one the practice follows (``DOE``).
    Nothing listed follows every agency."""
    if not wanted:
        return True
    name = " ".join(str(agency or "").split()).casefold()
    codes = {name, _initials(name, False).casefold(), _initials(name, True).casefold()} - {""}
    return any(w.casefold() in codes or w.casefold() in name.split() for w in wanted)


def topic_matches(keywords: list[str], topic: dict) -> bool:
    if not keywords:
        return True
    text = f"{topic.get('topic_title') or ''} {topic.get('topic_description') or ''}".casefold()
    return any(k.casefold() in text for k in keywords)


def day_of(value) -> str | None:
    """A date as the agency wrote it (2026-01-14, 01/14/2026, Jan 14, 2026, with or without a time) as ``2026-01-14``;
    nothing when it is not one."""
    text = _lb().config.plain(value, 40)
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    try:   # 2026-01-14T09:00:00Z and the like: its day
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def _list(value) -> list:
    """A value as a list of what it holds: anything that is not a list (a stranger's number or text where a list belongs) is none."""
    return value if isinstance(value, list) else []


def narrow(cfg: dict, solicitations: list[dict], *, by_agency: bool) -> list[dict]:
    """The solicitations of the programs the practice follows (and, for an export, its agencies), each with only the topics
    that name one of its keywords, cleaned and cut. A solicitation left with no topic is dropped. The shape stays the API's."""
    cf = _lb().config
    out = []
    for s in solicitations:
        if not isinstance(s, dict):
            continue
        if cfg["programs"] and cf.plain(s.get("program"), 20).upper() not in cfg["programs"]:
            continue
        if by_agency and not agency_matches(cfg["agencies"], cf.plain(s.get("agency"), 120)):
            continue
        topics = []
        for t in _list(s.get("solicitation_topics")):
            if not isinstance(t, dict) or not cf.plain(t.get("topic_number"), 60) or not topic_matches(cfg["keywords"], t):
                continue
            subs = [{"subtopic_number": cf.plain(x.get("subtopic_number"), 60), "subtopic_title": cf.plain(x.get("subtopic_title"), TITLE_CAP),
                     "subtopic_description": cf.block(x.get("subtopic_description"), 2000)}
                    for x in _list(t.get("subtopics")) if isinstance(x, dict)][:20]
            topics.append({"topic_number": cf.plain(t.get("topic_number"), 60), "topic_title": cf.plain(t.get("topic_title"), TITLE_CAP),
                           "branch": cf.plain(t.get("branch"), 120), "topic_description": cf.block(t.get("topic_description"), DESCRIPTION_CAP),
                           "sbir_topic_link": cf.web(t.get("sbir_topic_link")), "subtopics": subs})
        if topics:
            out.append({k: (cf.plain(s.get(k), 300) if k != "solicitation_agency_url" else cf.web(s.get(k)))
                        for k in ("solicitation_title", "solicitation_number", "program", "phase", "agency", "branch",
                                  "solicitation_year", "release_date", "open_date", "close_date", "application_due_date",
                                  "occurrence_number", "solicitation_agency_url", "current_status")} | {"solicitation_topics": topics})
    return out


def topic_key(solicitation: dict, topic: dict) -> tuple[str, str]:
    """What names a topic once: its solicitation's number and its own."""
    cf = _lb().config
    return cf.plain(solicitation.get("solicitation_number"), 80), cf.plain(topic.get("topic_number"), 60)


def row_ids(rows: list[dict]) -> list[str]:
    """What names each row of a batch in a review, parallel to ``rows``: its topic number, or SOLICITATION/TOPIC when another row
    of the batch has the same number (two solicitations may reuse a code), so no assessment is ever copied onto two rows."""
    count: dict = {}
    for r in rows:
        k = str(r.get("topic_number") or "").casefold()
        count[k] = count.get(k, 0) + 1
    return [str(r.get("topic_number") or "") if count[str(r.get("topic_number") or "").casefold()] == 1
            else f"{r.get('solicitation_number') or ''}/{r.get('topic_number') or ''}" for r in rows]


def rows_of(solicitations: list[dict]) -> list[dict]:
    """One row of a batch's topics table for each topic, in order, each once (a topic number repeated in a solicitation is
    one row). ``fit``, ``reason``, ``pursue`` and ``sme`` start empty: the review and the lead fill them."""
    cf, seen, rows = _lb().config, set(), []
    for s in solicitations:
        for t in s.get("solicitation_topics") or []:
            key = topic_key(s, t)
            if key in seen:
                continue
            seen.add(key)
            rows.append({"topic_number": t["topic_number"], "title": t["topic_title"] or t["topic_number"],
                         "solicitation_number": key[0], "agency": cf.plain(s.get("agency"), 80),
                         "branch": cf.plain(t.get("branch") or s.get("branch"), 120), "program": cf.plain(s.get("program"), 20),
                         "phase": cf.plain(s.get("phase"), 40),
                         "close_date": day_of(s.get("close_date") or s.get("application_due_date")),
                         "link": t.get("sbir_topic_link") or cf.web(s.get("solicitation_agency_url")), "pursue": False})
    return [{k: v for k, v in r.items() if v not in (None, "")} for r in rows]
