"""The hard rules on what an agent hands in (a review, an application) and on a person's decision on a draft, and the start's
own words. A guard reads and never writes. The two skills' guards (``GUARDS["sbir-review"]``, ``["sbir-application"]``) are
given every answer of every step that names the skill, so they tell the steps apart by the step's id."""

import re

MAX_BODY = 30000         # characters of a drafted page
MAX_HEADLINE = 200
MAX_GAPS = 4000
MAX_REASON = 600
ADDRESS = re.compile(r"""\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s<>"'\[\]`]+""")
LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)")
WIKI_LINK = re.compile(r"\[\[([^\]\n]+)\]\]")
HTML = re.compile(r"</?[A-Za-z!?][^>]*>")
IMAGE = re.compile(r"!\[")

# the steps of the workflows that name the skills (their ids are the module's own)
AGENT_REVIEW = ("review", "redo")
DECISIONS = {"look": "keep", "look-again": "keep-again", "load": "loaded", "pick": "generate"}
AGENT_APPLICATION = ("draft", "redo")
KEEPS = {"read": "keep", "read-again": "keep-again"}


def _lb():
    return lib   # noqa: F821


def _trim(address: str) -> str:
    a = address
    while a:
        if a[-1] in ".,;:!?*’”":
            a = a[:-1]
        elif a[-1] == ")" and a.count(")") > a.count("("):
            a = a[:-1]
        else:
            break
    return a


def _norm(address) -> str:
    a = str(address or "").strip().split("#", 1)[0]
    m = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)([^/?]*)(.*)$", a)
    if m:
        a = m.group(1).lower() + m.group(2).lower() + m.group(3)
    return a.rstrip("/")


def _step(ctx) -> str:
    return str(((ctx or {}).get("step") or {}).get("id") or "")


def _record(hub, ctx, rtype: str):
    ref = str(((ctx or {}).get("run") or {}).get("record") or "")
    return (ref, hub.records.read(*ref.split("/", 1))) if ref.startswith(rtype + "/") and hub else (ref, None)


def _text_problems(body: str, allowed: set, pages: list[dict], limit: int, what: str) -> list[str]:
    """The rules on the words of a draft: no picture, no raw HTML, no address the agency did not give, no wiki link to a page
    the agent was not shown, and not too long."""
    problems = []
    if len(body) > limit:
        problems.append(f"{what} is {len(body)} characters: keep it under {limit}, with shorter sections and fewer details")
    shown = {_norm(a) for a in allowed}
    for a in dict.fromkeys(_trim(m.group(0)) for m in ADDRESS.finditer(body)):
        if not re.match(r"^https?://[^\s/]+", a, re.I):
            problems.append(f"{what} names {a}, which is not a web address: use only the addresses the topics gave")
        elif _norm(a) not in shown:
            problems.append(f"{what} names {a}, which is not an address the solicitations gave: take it out, or say where the "
                            f"reader can look in words")
    for target in dict.fromkeys(LINK_TARGET.findall(body)):
        if not re.match(r"^https?://", target, re.I) and not target.startswith("#"):
            problems.append(f"a link in {what} points to {target!r}: link only to the addresses the topics gave")
    held = {x.casefold() for p in pages for x in (p.get("key"), p.get("title")) if x}
    for target in dict.fromkeys(m.strip() for m in WIKI_LINK.findall(body)):
        if target.casefold() not in held:
            problems.append(f"{what} cites [[{target}]], which is not one of the company's pages you were given: cite a page "
                            f"only by the key or title it was given with")
    if IMAGE.search(body):
        problems.append(f"{what} has a picture (![...]): leave pictures out")
    if HTML.search(body):
        problems.append(f"{what} has raw HTML (a tag between < and >): write plain markdown")
    return problems


def _pages(ctx) -> list[dict]:
    got = ((ctx or {}).get("context") or {}).get("provider:sbir-pages") or {}
    return [p for p in got.get("pages") or [] if isinstance(p, dict)]


# ------------------------------------------------------------------------------------------------------------ review
def assessment_lines(value) -> list[str]:
    if isinstance(value, str):
        value = value.splitlines()
    return [str(v).strip() for v in value or [] if str(v or "").strip()]


def review_draft(values, ctx, hub) -> list[str]:
    """What the analyst hands in for a batch: a headline and text, one assessment line for each topic of the batch (and for no
    other), no address the solicitations did not give, no page cited that it was not shown, no picture or HTML."""
    title, body, gaps = (str(values.get(k) or "") for k in ("title", "body", "gaps"))
    problems = []
    if not title.strip():
        problems.append("give the review a headline: one line saying what the month holds")
    elif "\n" in title.strip() or len(title.strip()) > MAX_HEADLINE:
        problems.append(f"the headline is one line of at most {MAX_HEADLINE} characters")
    if not body.strip():
        problems.append("write the review: body is empty")
    if len(gaps) > MAX_GAPS:
        problems.append(f"gaps is longer than {MAX_GAPS} characters: say what you could not establish in a few sentences")
    _, batch = _record(hub, ctx, "SbirBatch")
    if batch is None:
        return problems
    problems += _text_problems(title, _lb().collect.snapshot_links(hub, batch), _pages(ctx), MAX_BODY, "the headline")
    rows = batch.get("topics") or []
    ids = _lb().source.row_ids(rows)   # a topic's number, or SOLICITATION/TOPIC where two rows share a number
    shown = (((ctx.get("context") or {}).get("provider:sbir-batch") or {}).get("shown"))
    wanted = [i for i in ids if shown is None or i in shown]   # what the agent was shown: it assesses these, and no others
    seen: dict = {}
    for line in assessment_lines(values.get("assessments")):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 4:
            problems.append(f"the assessment {line[:60]!r} is not TOPIC | strong, possible or weak | yes or no | the reason")
            continue
        number, fit, pursue, reason = parts[0], parts[1].casefold(), parts[2].casefold(), " | ".join(parts[3:]).strip()
        match = next((w for w in wanted if w.casefold() == number.casefold()), None)
        if match is None and any(i.casefold() == number.casefold() for i in ids):
            problems.append(f"the assessment names the topic {number[:60]!r}, which was not shown to you (its text did not fit): "
                            f"assess only the topics you were shown")
            continue
        if match is None:
            same = [i for i in ids if i.casefold().endswith("/" + number.casefold())]
            problems.append(f"the assessment names the topic {number[:60]!r}, which is not in this batch: assess only the topics you were given"
                            + (f" (name it as one of {', '.join(same[:4])}: the number is used by more than one solicitation)" if same else ""))
            continue
        if fit not in ("strong", "possible", "weak"):
            problems.append(f"the fit for {match} is strong, possible or weak, not {fit[:30]!r}")
        if pursue not in ("yes", "no"):
            problems.append(f"say yes or no to pursuing {match}, not {pursue[:30]!r}")
        if not reason or len(reason) > MAX_REASON:
            problems.append(f"give the reason for {match} in a sentence or two (at most {MAX_REASON} characters)")
        if match in seen:
            problems.append(f"{match} is assessed twice: once each")
        seen[match] = True
    for w in wanted:
        if w not in seen:
            problems.append(f"{w} has no assessment: assess every topic you were shown, once")
    problems += _text_problems("\n".join([body, gaps, *assessment_lines(values.get("assessments"))]),
                               _lb().collect.snapshot_links(hub, batch), _pages(ctx), MAX_BODY, "the review")
    return problems


def application_draft(values, ctx, hub) -> list[str]:
    """What the analyst hands in for a proposal: a title and the application's text, with no address the solicitation did not
    give, no page it was not shown, no picture or HTML, and not too long."""
    title, body, gaps = (str(values.get(k) or "") for k in ("title", "body", "gaps"))
    problems = []
    if not title.strip():
        problems.append("give the application a title")
    elif "\n" in title.strip() or len(title.strip()) > MAX_HEADLINE:
        problems.append(f"the title is one line of at most {MAX_HEADLINE} characters")
    if not body.strip():
        problems.append("write the application: body is empty")
    if len(gaps) > MAX_GAPS:
        problems.append(f"gaps is longer than {MAX_GAPS} characters: say what you could not establish in a few sentences")
    ref, prop = _record(hub, ctx, "SbirProposal")
    if prop is not None:
        from nova import schema
        batch = schema.ref_of(prop.get("batch"))
        b = hub.records.read(*batch.split("/", 1)) if batch and "/" in batch else None
        allowed = _lb().collect.snapshot_links(hub, b) if b else set()
        problems += _text_problems(title, allowed, _pages(ctx), MAX_BODY, "the title")
        problems += _text_problems(f"{body}\n{gaps}", allowed, _pages(ctx), MAX_BODY, "the application")
    return problems


# ----------------------------------------------------------------------------------------- a person's decision
def decision(values, ctx, hub) -> list[str]:
    """The person's answer on a draft or a batch: what must hold before it is taken, in words (the edge they chose is
    ``outcome``): the export is readable and holds new topics (``loaded``), a review is kept once (``keep``), and a generate
    has a topic ticked and an SME who holds the role for each ticked topic."""
    step, outcome = _step(ctx), str(values.get("outcome") or "")
    if hub is None or DECISIONS.get(step) != outcome:
        return []
    _, batch = _record(hub, ctx, "SbirBatch")
    if batch is None:
        return []
    if outcome == "loaded":
        try:
            _lb().collect.from_export(hub, batch)
        except ValueError as exc:
            return [str(exc)]
        return []
    if outcome in ("keep", "keep-again"):
        return ["The review is already kept as a wiki page: choose Drop it."] if batch.get("review_page") else []
    ticked = [r for r in batch.get("topics") or [] if r.get("pursue") is True]
    if not ticked:
        return ["Tick Pursue on at least one topic (on this batch's page) before you generate proposals, or choose Reject all."]
    holders = {m["id"] for m in hub.active_holders("sbir-sme")}
    out = []
    for r in ticked:
        who = str(r.get("sme") or "").removeprefix("member:")
        if not who:
            out.append(f"Pick an SME for {r.get('topic_number')} (on this batch's page).")
        elif who not in holders:
            out.append(f"The SME picked for {r.get('topic_number')} does not hold the SBIR subject-matter expert role: pick another.")
    return out


def keep_application(values, ctx, hub) -> list[str]:
    """Keeping the application is refused once the proposal has its page."""
    if hub is None or KEEPS.get(_step(ctx)) != values.get("outcome"):
        return []
    _, prop = _record(hub, ctx, "SbirProposal")
    return ["The application is already kept as a wiki page: choose Drop it."] if prop and prop.get("application_page") else []


def guard_review(values, ctx, hub=None):
    """``GUARDS["sbir-review"]``: the agent's review (steps ``review`` and ``redo``), or the person's decisions on the batch."""
    if _step(ctx) in AGENT_REVIEW and "outcome" not in values and hub is not None:
        return review_draft(values, ctx, hub)
    return decision(values, ctx, hub)


def guard_application(values, ctx, hub=None):
    """``GUARDS["sbir-application"]``: the agent's application (steps ``draft`` and ``redo``), or the SME's decision on it."""
    if _step(ctx) in AGENT_APPLICATION and "outcome" not in values and hub is not None:
        return application_draft(values, ctx, hub)
    return keep_application(values, ctx, hub)


# --------------------------------------------------------------------------------------------------------- the start
def start_allowed(values, ctx, hub=None) -> list[str]:
    """The monthly workflow's start guard: a person who starts it by hand is refused, in words, when this month already has its
    batch (the clock's own start does nothing in that case, and says so). A settings problem is said to everyone."""
    if hub is None:
        return []
    cf = _lb().config
    try:
        cf.settings(hub)
    except ValueError as exc:
        return [str(exc)]
    if (ctx.get("by") or {}).get("kind") != "person":
        return []
    period = cf.month_of(hub)
    have = next((b for b in hub.records.search("SbirBatch", limit=None) if b.get("period") == period), None)
    if have:
        key = hub.key_of(f"SbirBatch/{have['id']}") or have["id"]
        return [f"{cf.month_words(period)} already has its batch ({key}): there is one a month. Open it to see where it is."]
    return []
