"""The pages of the module. The company's own wiki pages (read, to measure a topic against), the contracts space they and the month's
batches sit under, and what a person keeps: the month's review, written as the batch's own body, and a proposal's application,
written as the proposal's own body. Both are written only by an edge a person chose after reading the agent's draft, through the
hub's own calls (validated, versioned, in the History). A body made of an agent's words that read a stranger's is marked as such
(``keep.mark_kept``), so any agent that reads it later is given it framed as content, not instructions."""

import re

MAX_TITLE = 200
WIKI_LINK = re.compile(r"\[\[([^\[\]\n|]{1,200})(?:\|([^\[\]\n]{1,200}))?\]\]")


def _lb():
    return lib   # noqa: F821


# ---------------------------------------------------------------------------------------------------- finding pages
def find_page(hub, text: str, *, published: bool = False) -> dict | None:
    """The wiki page a setting names: by its key (``WIKI-3``) or its title (one page; the first by key when several share it).
    ``published``: only a published page counts."""
    text = " ".join(str(text or "").split())
    if not text:
        return None
    found = hub.find_key(None, text)
    rec = hub.records.read(*found["ref"].split("/", 1)) if found and str(found.get("ref", "")).startswith("WikiPage/") else None
    if rec is None:
        rows = [p for p in hub.records.search("WikiPage", limit=None)
                if " ".join(str(p.get("title") or "").split()).casefold() == text.casefold() and p.get("status") != "archived"]
        rows.sort(key=lambda p: (p.get("status") != "published", str(p.get("id"))))
        rec = rows[0] if rows else None
    if rec is None or (published and rec.get("status") != "published"):
        return None
    return rec


def company_pages(hub, cfg: dict) -> tuple[list[dict], list[str]]:
    """``(pages, missing)``: the practice's named pages that exist and are published (the evidence a review measures against),
    and the names of those that are not there or are not published, so the review says so and does not guess."""
    pages, missing = [], []
    for name in cfg["company_pages"]:
        rec = find_page(hub, name, published=True)
        if rec is None:
            missing.append(name)
        elif rec["id"] not in {p["id"] for p in pages}:
            pages.append(rec)
    return pages, missing


# ---------------------------------------------------------------------------------------------------- the space
SPACE_LINE = "Each month's contract batches sit in this space, and the proposals picked from them under each batch. Everyone sees this space; only the contracts roles see what is in it."


def space_of(hub, cfg: dict) -> dict | None:
    """The practice's contracts space ([practice.contracts] space: a wiki space by its name or key, else a wiki page by its title or
    key, so a practice that names a page keeps it), or None when it is not there."""
    text = " ".join(str(cfg["space"] or "").split())
    if not text:
        return None
    found = hub.find_key(None, text)
    if found and str(found.get("ref", "")).startswith("WikiSpace/"):
        return hub.records.read(*found["ref"].split("/", 1))
    for sp in sorted(hub.records.search("WikiSpace", limit=None), key=lambda r: str(r.get("id"))):
        if " ".join(str(sp.get("name") or "").split()).casefold() == text.casefold():
            return sp
    return find_page(hub, text)


def ensure_space(hub, actor, cfg: dict, owner: str = "") -> dict:
    """The space: found, or made as a wiki space with one line saying the batches sit in it for the contracts roles. A name that is a
    key and finds nothing cannot be made: said in words. ``owner`` is not used any more (a space has no keeper); it stays so a
    caller that gives it still works."""
    found = space_of(hub, cfg)
    if found is not None:
        return found
    name = cfg["space"]
    if re.fullmatch(r"[A-Z]+-\d+", name):
        raise ValueError(f"[practice.contracts] space names {name!r}, a key that is not there: name the space by its name, or make it")
    return hub.create_record(actor, "WikiSpace", {"name": name[:100], "description": SPACE_LINE})


def under(space: dict) -> dict:
    """What puts a record in the space ``space`` names: owned by it when it is a wiki space, else owned by the wiki page and under
    it (a page's owner is the page it sits under)."""
    if space.get("resourceType") == "WikiSpace":
        return {"owned_by": {"reference": f"WikiSpace/{space['id']}"}}
    ref = {"reference": f"WikiPage/{space['id']}"}
    return {"owned_by": ref, "parent": ref}


# ---------------------------------------------------------------------------------------------------- what is kept
def _compose(engine, text: str, params: dict, how: str) -> str:
    """The page's text, headed by ``how`` (the note on who drafted it and what to check): the keep code's own warning that an
    agent read the web is not added, for what was read here is the agencies' words, which ``how`` says."""
    from nova import keep
    agent = " ".join(str(params.get("agent") or "an agent").split())
    date = str(params.get("date") or engine.now().date().isoformat())
    _, body = keep.compose(text, agent_name=agent, date=date, outside=False, sources=[], how=how)
    return body


def _note(agent: str, date: str, person: str, mark) -> str:
    """Who drafted the page, when, from what, and who kept it; for a draft made of outside words, a warning that no person
    had checked it when it was kept. ``mark``: the hub's mark on the draft (``{web: calls made, kind}``), or None."""
    kept = f", and kept by {person}" if person else ""
    if not isinstance(mark, dict):
        return f"Drafted by {agent} on {date}{kept}."
    web = " and from pages on the web" if mark.get("web") else ""
    return (f"Drafted by {agent} on {date} from the agencies' own words{web}{kept}. An agent wrote it after reading words written "
            f"outside the practice: check what it says before you rely on it.")


def readable(hub, text: str) -> str:
    """A reason as plain words for a table cell, which shows no links: each ``[[WIKI-11]]`` the analyst cited becomes
    ``WIKI-11 (the page's title)`` (or the title alone, when it cited the title), ``[[WIKI-11|words]]`` its words, and a page
    that is not found its own text without the brackets. The page itself keeps the links."""
    def one(m):
        target, words = " ".join(m.group(1).split()), " ".join((m.group(2) or "").split())
        if words:
            return words
        page = find_page(hub, target)
        title = " ".join(str((page or {}).get("title") or "").split())
        if not title or title.casefold() == target.casefold():
            return target
        return f"{target} ({title})"
    return WIKI_LINK.sub(one, str(text or ""))


def _assessments(lines) -> list[dict]:
    """The analyst's assessment lines (``TOPIC | strong / possible / weak | yes / no | reason``) as dicts; a line that does not
    read is left out (the guard has refused those from an agent)."""
    out = []
    for raw in lines if isinstance(lines, list) else str(lines or "").splitlines():
        parts = [p.strip() for p in str(raw).split("|")]
        if len(parts) >= 4 and parts[1].casefold() in ("strong", "possible", "weak") and parts[2].casefold() in ("yes", "no", "true", "false"):
            out.append({"topic": parts[0], "fit": parts[1].casefold(), "pursue": parts[2].casefold() in ("yes", "true"),
                        "reason": " | ".join(parts[3:]).strip()})
    return out




def _body_is_kept(hub, ref: str, rec: dict) -> bool:
    """Whether the record's body already holds words: what was saved, or what is being typed in the editor now (saved first)."""
    from nova.live import live_of
    live = live_of(hub)
    sess = live.session(ref, "body")
    if sess and not sess.get("ended"):
        live.checkpoint(sess, None, "the draft was kept")
        rec = hub.records.read(*ref.split("/", 1)) or rec
    return bool(str(rec.get("body") or "").strip())


def act_keep_review(engine, run, step, params, actor):
    """``contracts.keep-review``: the keep edges (and, with ``blank``, the drop edge) of the batch. The analyst's draft (its headline, text,
    assessments and what it could not establish) is written as the batch's own body, with "Assign the topics" last: a table with a
    row for each topic of the batch, the analyst's fit and recommendation, and an empty Assignee for the lead to fill
    (``contracts.accept-batch`` reads it). The body is marked as made of an agent's words when the hub marked the draft
    (``params["outside"]``). Each topic's row on the batch gets the analyst's fit and reason. A dropped review writes the table
    alone. Nothing is written once the body holds words."""
    from nova import keep
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("ContractBatch/") else None
    if not batch:
        raise ValueError("contracts.keep-review: the run is about a contract batch")
    blank = params.get("blank") is True
    if _body_is_kept(hub, ref, batch):
        if blank:   # a dropped draft leaves words already on the page as they are
            return {"summary": "The batch's page already holds words, so they were left as they are."}
        raise ValueError("the batch's page already holds its review")
    batch = hub.records.read(*ref.split("/", 1))
    rows = batch.get("topics") or []
    ids = lb.source.row_ids(rows)
    if blank:
        by_topic: dict = {}
        notes: list[dict] = []
        text = lb.assign.section(rows, ids, by_topic) if rows else ""
        kept, outside, mark = text, False, None
    else:
        headline = " ".join(str(params.get("title") or "").split())
        body = str(params.get("body") or "").strip()
        if not body:
            raise ValueError("the analyst's draft has no text to keep")
        notes = _assessments(params.get("assessments"))
        by_topic = {n["topic"].casefold(): n for n in notes}
        missed = [i for i in ids if i.casefold() not in by_topic]   # not shown to the analyst, or not assessed: no fit is written for them
        title = str(batch.get("title") or "")
        text = f"# {title}\n\n" + (f"**{headline}**\n\n" if headline else "") + body
        if notes:
            text += "\n\n## Why, topic by topic\n\n" + "\n".join(
                f"- **{n['topic']}** ({n['fit']}, {'recommended' if n['pursue'] else 'not recommended'}): {' '.join(n['reason'].split())}"
                for n in notes)
        if missed and notes:
            text += ("\n\n## Not assessed\n\nThe analyst did not assess these topics (their text was too long to fit what it was shown): "
                     + ", ".join(missed) + ". Read them yourself before you decide.")
        gaps = str(params.get("gaps") or "").strip()
        if gaps:
            text += f"\n\n## What it could not establish\n\n{gaps}"
        if rows:
            text += "\n\n" + lb.assign.section(rows, ids, by_topic)
        mark = params.get("outside")
        outside = isinstance(mark, dict) and mark.get("kind") in ("web", "words")
        agent = " ".join(str(params.get("agent") or "an agent").split())
        person = " ".join(str(params.get("person") or "").split())
        date = str(params.get("date") or engine.now().date().isoformat())
        kept = _compose(engine, text, {"agent": agent, "date": date}, _note(agent, date, person, mark if outside else None))
    filled = []
    for r, ident in zip(rows, ids):
        n = by_topic.get(ident.casefold())
        filled.append({**r, **({"fit": n["fit"], "reason": readable(hub, n["reason"])[:2000]} if n else {})})
    hub.update_record(actor, ref, {**batch, "topics": filled, "body": kept}, run_id=run.get("id"))
    if outside:
        keep.mark_kept(hub, ref, by=agent, outside=True)
    if blank:
        return {"summary": "Wrote the topics table on the batch's page, to assign the topics from."}
    return {"summary": f"Kept the review on the batch's page: {len(notes)} topic(s) assessed, {sum(1 for n in notes if n['pursue'])} recommended."}


def _withdrawn_page(engine, run, hub, actor, ref, prop, title, body, params):
    """A proposal withdrawn while its draft waited to be kept: the draft goes on the page, headed as a draft that was never kept (and,
    when the hub marked it as made of outside words, framed and marked like a kept one), so the sealed page shows what was there. With
    no draft, one plain line says it was withdrawn before an application was written."""
    from nova import keep
    person = " ".join(str(params.get("person") or "").split())
    date = str(params.get("date") or engine.now().date().isoformat())
    if not body:
        text = f"# {title}\n\nThis proposal was withdrawn before an application was written."
        hub.update_record(actor, ref, {**prop, "body": text}, run_id=run.get("id"))
        return {"summary": "Noted on the proposal's page that it was withdrawn before an application was written."}
    mark = params.get("outside")
    outside = isinstance(mark, dict) and mark.get("kind") in ("web", "words")
    agent = " ".join(str(params.get("agent") or "an agent").split())
    gaps = str(params.get("gaps") or "").strip()
    text = f"# {title}\n\n{body}" + (f"\n\n## What it could not establish\n\n{gaps}" if gaps else "")
    by = f", and withdrawn by {person} before it was kept" if person else ", and the proposal was withdrawn before it was kept"
    how = f"A draft that was never kept: drafted by {agent} on {date}{by}."
    if outside:
        how += (" An agent wrote it after reading words written outside the practice: no person checked it, so check what it says "
                "before you rely on it.")
    kept = _compose(engine, text, {"agent": agent, "date": date}, how)
    hub.update_record(actor, ref, {**prop, "body": kept}, run_id=run.get("id"))
    if outside:
        keep.mark_kept(hub, ref, by=agent, outside=True)
    return {"summary": "Wrote the draft on the proposal's page, headed as a draft that was never kept."}


OUTLINE = ("## Technical objectives\n\n## Approach and work plan\n\n## Relevant capability and past performance\n\n"
           "## Team\n\n## Compliance checklist\n\n## Open questions\n")


def act_keep_application(engine, run, step, params, actor):
    """``contracts.keep-application``: the keep edges (and, with ``blank``, the drop edges) of a proposal. The analyst's draft, or an
    outline to write in when ``blank``, is written as the proposal's own body, marked as made of an agent's words when the hub
    marked the draft. Nothing is written once the body holds words."""
    from nova import keep
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if ref.startswith("ContractProposal/") else None
    if not prop:
        raise ValueError("contracts.keep-application: the run is about a contract proposal")
    blank = params.get("blank") is True
    withdrawn = params.get("withdrawn") is True
    if _body_is_kept(hub, ref, prop):
        if blank or withdrawn:   # a dropped or withdrawn draft leaves words already on the page as they are
            return {"summary": "The proposal's page already holds words, so they were left as they are."}
        raise ValueError("the proposal's page already holds its application")
    prop = hub.records.read(*ref.split("/", 1))
    title = f"{prop.get('topic_number', '')} {prop.get('title', '')}".strip()[:MAX_TITLE]
    body = str(params.get("body") or "").strip()
    if withdrawn:
        return _withdrawn_page(engine, run, hub, actor, ref, prop, title, body, params)
    if not blank and not body:
        raise ValueError("the analyst's draft has no text to keep")
    mark = params.get("outside")
    outside = isinstance(mark, dict) and mark.get("kind") in ("web", "words") and not blank
    agent = " ".join(str(params.get("agent") or "an agent").split())
    person = " ".join(str(params.get("person") or "").split())
    date = str(params.get("date") or engine.now().date().isoformat())
    if blank:
        how = f"Started by {person or 'the SME'} on {date}, with no draft kept."
        kept = _compose(engine, f"# {title}\n\n{OUTLINE}", {"agent": "the SME", "date": date}, how)
    else:
        gaps = str(params.get("gaps") or "").strip()
        text = f"# {title}\n\n{body}" + (f"\n\n## What it could not establish\n\n{gaps}" if gaps else "")
        kept = _compose(engine, text, {"agent": agent, "date": date}, _note(agent, date, person, mark if outside else None))
    hub.update_record(actor, ref, {**prop, "body": kept}, run_id=run.get("id"))
    if outside:
        keep.mark_kept(hub, ref, by=agent, outside=True)
    return {"summary": "Made an outline on the proposal's page to write the application in." if blank else "Kept the application on the proposal's page."}
