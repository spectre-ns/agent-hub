"""The wiki pages of the module: the company's own (read, to measure a topic against), and the two it writes when a person
keeps a draft: the month's review and a proposal's application. Both are written only by an edge a person chose after
reading the agent's draft, through the hub's own calls (validated, versioned, in the History), in the keeper's name as the
page's owner, as a draft page nobody has published. A page made of an agent's words that read a stranger's is marked as such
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


# ---------------------------------------------------------------------------------------------------- what is kept
def _keeper(hub, params: dict, fallback: str = "") -> str:
    """The member who keeps it (the person's id), when they are a person; else ``fallback``."""
    who = str(params.get("by") or "").removeprefix("member:")
    m = hub.db.members.get(who) if who else None
    return who if m and m.get("kind") == "person" else fallback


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


def _page(hub, actor, title: str, body: str, owner: str, parent: dict | None, run: dict) -> str:
    data = {"title": title[:MAX_TITLE], "status": "draft", "owner": owner, "body": body}
    if parent:
        data["parent"] = {"reference": f"WikiPage/{parent['id']}"}
    made = hub.create_record(actor, "WikiPage", data, run_id=run.get("id"))
    return f"WikiPage/{made['id']}"


def act_file_review(engine, run, step, params, actor):
    """``sbir.file-review``: the keep edges of the batch. The page "SBIR review: <Month Year>" is made from the analyst's draft
    (its headline, text, assessments and what it could not establish), owned by the lead who kept it, under the practice's
    parent page, marked as made of an agent's words when the hub marked the draft (``params["outside"]``); the batch names it;
    its topics table has a row for each topic of the batch, with the analyst's fit and recommendation and an empty Assignee for the
    lead to fill (``sbir.accept-batch`` reads it); each topic's row on the batch gets the analyst's fit and reason."""
    from nova import keep
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if not batch:
        raise ValueError("sbir.file-review: the run is about an SBIR batch")
    if batch.get("review_page"):
        raise ValueError("the batch already has its review page")
    cfg = lb.config.settings(hub)
    headline = " ".join(str(params.get("title") or "").split())
    body = str(params.get("body") or "").strip()
    if not body:
        raise ValueError("the analyst's draft has no text to keep")
    notes = _assessments(params.get("assessments"))
    rows = batch.get("topics") or []
    ids = lb.source.row_ids(rows)
    by_topic = {n["topic"].casefold(): n for n in notes}
    missed = [i for i in ids if i.casefold() not in by_topic]   # not shown to the analyst, or not assessed: no fit is written for them
    title = f"SBIR review: {lb.config.month_words(batch.get('period'))}"
    text = f"# {title}\n\n" + (f"**{headline}**\n\n" if headline else "") + body
    if rows:
        text += (f"\n\n## Assign the topics\n\n{lb.assign.HOW}\n\n" + lb.assign.table_text(rows, ids, by_topic))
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
    mark = params.get("outside")
    outside = isinstance(mark, dict) and mark.get("kind") in ("web", "words")
    agent = " ".join(str(params.get("agent") or "an agent").split())
    person = " ".join(str(params.get("person") or "").split())
    date = str(params.get("date") or engine.now().date().isoformat())
    owner = _keeper(hub, params, cfg["lead"] or str(batch.get("owner") or ""))
    kept = _compose(engine, text, {"agent": agent, "date": date}, _note(agent, date, person, mark if outside else None))
    page = _page(hub, actor, title, kept, owner, find_page(hub, cfg["parent_page"]), run)
    if outside:
        keep.mark_kept(hub, page, by=agent, outside=True)
    rows = []
    for r, ident in zip(batch.get("topics") or [], ids):
        n = by_topic.get(ident.casefold())
        rows.append({**r, **({"fit": n["fit"], "reason": readable(hub, n["reason"])[:2000]} if n else {})})
    hub.update_record(actor, ref, {**batch, "topics": rows, "review_page": {"reference": page}}, run_id=run.get("id"))
    return {"reference": page, "summary": f"Kept the review as the wiki page “{title}”: {len(notes)} topic(s) assessed, "
                                          f"{sum(1 for n in notes if n['pursue'])} recommended."}


def act_file_application(engine, run, step, params, actor):
    """``sbir.file-application``: the keep edges (and, with ``blank``, the drop edges) of a proposal. The page "SBIR application:
    <topic number> <title>" is made from the analyst's draft, or an outline to write in when ``blank``, owned by the SME, under
    the batch's review page (else the practice's parent page), marked as made of an agent's words when the hub marked the draft."""
    from nova import keep
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirProposal/") else None
    if not prop:
        raise ValueError("sbir.file-application: the run is about an SBIR proposal")
    if prop.get("application_page"):
        raise ValueError("the proposal already has its application page")
    cfg = lb.config.settings(hub)
    title = f"SBIR application: {prop.get('topic_number', '')} {prop.get('title', '')}".strip()[:MAX_TITLE]
    blank = params.get("blank") is True
    body = str(params.get("body") or "").strip()
    if not blank and not body:
        raise ValueError("the analyst's draft has no text to keep")
    mark = params.get("outside")
    outside = isinstance(mark, dict) and mark.get("kind") in ("web", "words") and not blank
    agent = " ".join(str(params.get("agent") or "an agent").split())
    person = " ".join(str(params.get("person") or "").split())
    date = str(params.get("date") or engine.now().date().isoformat())
    owner = _keeper(hub, params, str(prop.get("sme") or ""))
    if blank:
        text = (f"# {title}\n\n## Technical objectives\n\n## Approach and work plan\n\n## Relevant capability and past performance\n\n"
                f"## Team\n\n## Compliance checklist\n\n## Open questions\n")
        how = f"Started by {person or 'the SME'} on {date}, with no draft kept."
        kept = _compose(engine, text, {"agent": "the SME", "date": date}, how)
    else:
        gaps = str(params.get("gaps") or "").strip()
        text = f"# {title}\n\n{body}" + (f"\n\n## What it could not establish\n\n{gaps}" if gaps else "")
        kept = _compose(engine, text, {"agent": agent, "date": date}, _note(agent, date, person, mark if outside else None))
    review = schema_ref(prop, hub)
    page = _page(hub, actor, title, kept, owner, review or find_page(hub, cfg["parent_page"]), run)
    if outside:
        keep.mark_kept(hub, page, by=agent, outside=True)
    hub.update_record(actor, ref, {**prop, "application_page": {"reference": page}}, run_id=run.get("id"))
    return {"reference": page, "summary": f"{'Made an outline to write the application in' if blank else 'Kept the application'} as the wiki page “{title}”."}


def schema_ref(prop: dict, hub) -> dict | None:
    """The batch's review page, the page an application sits under, when the batch has one."""
    from nova import schema
    batch = schema.ref_of(prop.get("batch"))
    b = hub.records.read(*batch.split("/", 1)) if batch and "/" in batch else None
    page = schema.ref_of((b or {}).get("review_page"))
    return hub.records.read(*page.split("/", 1)) if page and "/" in page else None
