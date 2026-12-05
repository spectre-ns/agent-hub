"""Project management, research of a wiki page (folded in from wiki-research): the action that keeps an agent's drafted page once the person who asked has read it, the hard rule on
what the agent may hand in, and the stand-ins that let tests and the demo run without a model or the network."""

import re

MAX_BODY = 20000    # characters of a drafted page
MAX_GAPS = 4000
MAX_TITLE = 200     # the wiki page's own limit
MAX_SOURCES = 30

# a web address: up to a space, a bracket or a quote; punctuation that ends a sentence is not part of it
ADDRESS = re.compile(r"""\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s<>"'\[\]`]+""")
LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)")
HTML = re.compile(r"</?[A-Za-z!?][^>]*>")
IMAGE = re.compile(r"!\[")
HEADING = re.compile(r"^\s*#\s+(\S.*?)\s*#*\s*$")


def _trim(address: str) -> str:
    """An address as written in a sentence, without what follows it: closing punctuation, emphasis marks, and a closing
    bracket that has no opening one in the address."""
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
    """An address for comparing: scheme and host in lower case, no fragment, no trailing slash."""
    a = str(address or "").strip().split("#", 1)[0]
    m = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)([^/?]*)(.*)$", a)
    if m:
        a = m.group(1).lower() + m.group(2).lower() + m.group(3)
    return a.rstrip("/")


def _web(address) -> bool:
    return bool(re.match(r"^https?://[^\s/]+", str(address or ""), re.I))


def _lines(value) -> list[str]:
    """A list of text (or text with a line each), without blanks."""
    if isinstance(value, str):
        value = value.splitlines()
    return [str(v).strip() for v in value or [] if str(v or "").strip()]


def _addresses(text: str) -> list[str]:
    return [a for a in dict.fromkeys(_trim(m.group(0)) for m in ADDRESS.finditer(str(text or ""))) if a]


# ---------------------------------------------------------------------------------------------------------- action
TOO_LATE_WRITTEN = "Can't keep it: the page has text now. Copy what you want from the draft, then choose Drop it."
TOO_LATE_ARCHIVED = ("Can't keep it: the page was archived while the draft waited. Restore it and ask again, or "
                     "choose Drop it.")


OFF = ("Internet access is off on this server, so an agent cannot research this page. "
       "An owner turns it on (`NOVA_ALLOW_INTERNET`).")


def question_asked(engine, run, step, params, actor):
    """``project-management.research-question``: the question the agent is shown: the one the person asked, else the page's own title
    (read as that person, who asked). Asked of a search outside the practice, so what it is is said back in the run's
    own words. (While the server's internet access is off the start itself is refused: ``start_allowed``.)"""
    given = " ".join(str(params.get("question") or "").split())
    if not given:
        ref, page = str(run.get("record") or ""), None
        if "/" in ref and run.get("started_by"):
            try:
                page = engine.hub.read_record(engine.hub.member(run["started_by"]), ref)
            except Exception:  # noqa: BLE001 - not theirs to read, or gone: they say the question themselves
                page = None
        given = " ".join(str((page or {}).get("title") or "").split())
    if not given:
        raise ValueError("say what the page should answer")
    return {"question": given, "summary": f"The question asked: {given}"}


def _note(agent: str, date: str, person: str, kind: str) -> str:
    """The note that heads a page an agent drafted and a person kept: who drafted it, when, from what, and who kept it
    (nothing here was said in a conversation). ``kind`` is the hub's mark on the draft: ``web``, ``words`` or none."""
    source = {"web": " from the web", "words": " from words written outside the practice"}.get(kind, "")
    kept = f", and kept by {person}" if person else ""
    return f"Drafted by {agent} on {date}{source}{kept}."


def _split_heading(body: str) -> tuple[str, str]:
    """A body that opens with its own ``# Heading`` line: (the heading, the body without it); else ("", the body)."""
    lines = str(body or "").strip().splitlines()
    if lines and (m := HEADING.match(lines[0])):
        return m.group(1).strip(), "\n".join(lines[1:]).strip()
    return "", "\n".join(lines).strip()


def file_page(engine, run, step, params, actor):
    """``project-management.research-file``: the drafted page (``body``, ``sources``, ``gaps``) written on the run's wiki page, with the
    title the person who read it gave (``title``), else the agent's (``draft_title``). The text is built by
    ``keep.compose``: a note naming the agent (``agent``), the date (``date``) and the person who kept it (``person``)
    with a warning that it was written after reading the web (only when the hub marked the draft as read from outside
    words), then the text, what the
    agent could not establish, and a Sources list for any source the text does not name. It is written through the
    core's ``record.update``, so the write is checked, versioned and in the page's History. The page keeps its status:
    it stays a draft, and its owner (or a wiki owner) publishes it with the page's own move. A page made of what an agent
    read outside is marked as such (``keep.mark_kept``); a person's own draft is not. Refused if the page has been
    written, or archived, since the research was asked for."""
    from nova import keep
    from nova.engine import CORE_ACTIONS
    hub = engine.hub
    ref = str(run.get("record") or "")
    if not ref.startswith("WikiPage/"):
        raise ValueError(f"project-management.research-file: the run is about a wiki page, not {ref!r}")
    page = hub.records.read("WikiPage", ref.split("/", 1)[1])
    if not page:
        raise ValueError("the page is gone, so the draft cannot be kept")
    if page.get("status") == "archived":  # the approval's guard says this first; this holds when it is not asked
        raise ValueError(TOO_LATE_ARCHIVED)
    if str(page.get("body") or "").strip():
        raise ValueError(TOO_LATE_WRITTEN)
    heading, body = _split_heading(params.get("body"))
    if not body:
        raise ValueError("the agent's draft has no text to keep")
    title = " ".join(str(params.get("title") or "").split()) or " ".join(str(params.get("draft_title") or "").split()) \
        or " ".join(heading.split())
    if not title:
        raise ValueError("give the page a title")
    title = title[:MAX_TITLE]
    text = f"# {title}\n\n{body}"
    gaps = str(params.get("gaps") or "").strip()
    if gaps:
        text += f"\n\n## What it could not establish\n\n{gaps}"
    sources = [a for a in dict.fromkeys(_lines(params.get("sources"))) if _web(a)]
    # the hub's mark on an agent's draft (``{"web": calls, "kind": "web" | "words"}``): the page says it was written
    # after reading outside words only when the mark says so. A person's own draft has no mark ({{draft.outside}} then
    # renders to nothing), and nothing they wrote is said to come from the web.
    mark = params.get("outside")
    outside = isinstance(mark, dict) and mark.get("kind") in ("web", "words")
    agent = " ".join(str(params.get("agent") or "an agent").split())
    date = str(params.get("date") or engine.now().date().isoformat())
    how = _note(agent, date, " ".join(str(params.get("person") or "").split()), mark.get("kind") if outside else "")
    _, kept = keep.compose(text, agent_name=agent, date=date, outside=outside, sources=sources, how=how)
    CORE_ACTIONS["record.update"](engine, run, step, {"ref": ref, "set": {"title": title, "body": kept}}, actor)
    if outside:  # the hub's own mark: any agent that reads the page later is given its words framed as content
        keep.mark_kept(hub, ref, by=agent, outside=True)
    return {"reference": ref, "title": title, "sources": len(sources),
            "summary": f"Kept the researched page “{title}” on the wiki page, still a draft."}


ACTIONS = {"project-management.research-file": file_page, "project-management.research-question": question_asked}


# ----------------------------------------------------------------------------------------------------------- guard
def start_allowed(values, ctx) -> list[str]:
    """The workflow's start guard (``trigger.start_guard``): while the server's internet access is off
    (``web_access.server_allows``, the one switch) no agent could research the page, so the person is told so when
    they ask, and no run is made."""
    from nova import web_access
    return [] if web_access.server_allows() else [OFF]


def keep_problems(values, ctx, hub) -> list[str]:
    """The person's answer to the draft (the approval step has the skill too, so its answer comes here): keeping it is
    refused, before they are done, once the page has text or is archived. Dropping it is always allowed."""
    if values.get("outcome") != "keep" or hub is None:
        return []
    ref = str((ctx.get("run") or {}).get("record") or "")
    page = hub.records.read("WikiPage", ref.split("/", 1)[1]) if ref.startswith("WikiPage/") else None
    if page is None:
        return []
    if page.get("status") == "archived":
        return [TOO_LATE_ARCHIVED]
    return [TOO_LATE_WRITTEN] if str(page.get("body") or "").strip() else []


def guard_research(values, ctx, hub=None):
    """What the agent hands in: every source is an address the step's searches and fetches returned (the hub records
    them; the model cannot name its own), every address in the text is one of its sources, no picture and no raw HTML,
    a title and a text that are not too long. ``ctx["internet"]["seen"]`` is what was read. A person who takes the step
    over (the agent gave it up, or the server's internet is off) read their sources themselves: for them the text rules
    hold, and a source need only be a web address. The same skill is on the approval step, whose answer has an
    ``outcome``: that answer is held to ``keep_problems`` only."""
    if "outcome" in values:
        return keep_problems(values, ctx, hub)
    agent = (ctx.get("by") or {}).get("kind") != "person"
    seen = {_norm(a) for a in ((ctx.get("internet") or {}).get("seen") or [])}
    title = str(values.get("title") or "")
    body = str(values.get("body") or "")
    sources = _lines(values.get("sources"))
    problems = []
    if not title.strip():
        problems.append("give the page a title")
    elif "\n" in title.strip() or len(title.strip()) > MAX_TITLE:
        problems.append(f"the title is one line of at most {MAX_TITLE} characters")
    if not body.strip():
        problems.append("write the page: body is empty")
    if len(body) > MAX_BODY:
        problems.append(f"the page is {len(body)} characters: keep it under {MAX_BODY}, shorter sections and fewer "
                        f"details")
    if len(str(values.get("gaps") or "")) > MAX_GAPS:
        problems.append(f"gaps is longer than {MAX_GAPS} characters: say what you could not find in a few sentences")
    if not sources and agent:
        problems.append("give at least one source: the address of a page you read, from a search or a fetch")
    if len(sources) > MAX_SOURCES:
        problems.append(f"{len(sources)} sources is too many: list only the pages the text rests on (at most "
                        f"{MAX_SOURCES})")
    for a in sources:
        if not _web(a):
            problems.append(f"source {a!r} is not a web address: give the full address of a page, starting http:// "
                            f"or https://")
        elif agent and _norm(a) not in seen:
            problems.append(f"source {a} is not an address your search or fetch returned: list only pages you "
                            f"read, and take their addresses from the results, never from memory")
    listed = {_norm(a) for a in sources}
    for a in _addresses(body):
        if not _web(a):
            problems.append(f"the page names {a}, which is not a web address: use only http or https addresses of "
                            f"your sources")
        elif _norm(a) not in listed:
            problems.append(f"the page names {a}, which is not one of your sources: list it in sources if you read "
                            f"it, otherwise take it out of the page")
    for target in dict.fromkeys(LINK_TARGET.findall(body)):
        if not _web(target) and not target.startswith("#"):
            problems.append(f"a link in the page points to {target!r}: link only to the addresses of your sources")
    if IMAGE.search(body):
        problems.append("the page has a picture (![...]): leave pictures out, and give an address in words instead")
    if HTML.search(body):
        problems.append("the page has raw HTML (a tag between < and >): write plain markdown, and give an address "
                        "plainly, not between < and >")
    return problems


GUARDS = {"project-management-research": guard_research, "project-management.research-start": start_allowed}


# -------------------------------------------------------------------------------------------------------- stand-ins
def _question(ctx) -> str:
    """The question the step was asked, however the stand-in is shown it: its context, else the last thing said."""
    c = ctx.get("context") or {}
    q = c.get("ask.question") or c.get("input.question") or (ctx.get("input") or {}).get("question")
    if not q:
        said = [m for m in ctx.get("messages") or [] if isinstance(m, dict) and (m.get("text") or m.get("body"))]
        q = (said[-1].get("text") or said[-1].get("body")) if said else ""
    return " ".join(str(q or "").split())[:300] or "wiki page"


def _results(ctx) -> list[str]:
    return [str(r.get("text") or "") for rd in ctx.get("rounds") or [] if rd.get("role") == "results"
            for r in rd.get("results") or []]


def research_standin(ctx):
    """The tool loop, scripted: a search for the question, then a fetch of the first address it returned, then done.
    Called like a chat stand-in (the hub's ``Standin.chat``, for ``research:<skill id>``): ``fn(ctx) -> {text, calls}``,
    ``ctx`` holding the ``rounds`` so far, each ``results`` round with the text the hub framed for each call."""
    from nova import web_access
    got = _results(ctx)
    if not got:
        return {"calls": [{"name": "web_search", "args": {"query": _question(ctx)}}]}
    if len(got) == 1:
        found = [a for a in web_access.addresses(got[0]) if _web(a)]  # the addresses the hub will let it fetch
        if found:
            return {"calls": [{"name": "web_fetch", "args": {"url": found[0]}}]}
    return {"text": "I read what the search found and have what I need."}


def _pages(ctx) -> list[str]:
    """The words of the pages the step fetched, as the runner puts them in the step's context (``web:results``): the
    hub's frame and the page's own address left out."""
    out = []
    for r in (ctx.get("context") or {}).get("web:results") or []:
        if isinstance(r, dict) and r.get("tool") == "web_fetch" and not r.get("error"):
            lines = [ln for ln in str(r.get("text") or "").splitlines() if not ln.startswith(("[UNTRUSTED", "[END OF"))]
            out.append(" ".join(ADDRESS.sub("", " ".join(lines[1:])).split()))
    return [p for p in out if p]


def standin_research(ctx):
    """The stand-in model's page, built from what the step read: the addresses the hub recorded (``ctx["internet"]``,
    the step's own words) and those in the results the runner put in the step's context (``web:results``, which the
    runner reads after it fetched ``internet``), and the words of the pages it fetched. Nothing the pages said is an
    address of its own."""
    from nova import web_access
    results = (ctx.get("context") or {}).get("web:results") or []
    named = [*((ctx.get("internet") or {}).get("seen") or []),
             *(a for r in results if isinstance(r, dict) for a in web_access.addresses(r.get("text")))]
    seen = sorted(dict.fromkeys(a for a in named if _web(a)))[:5]
    if not seen:
        return {"answer": {}, "escalate": True, "reason": "nothing was read from the web, so there is nothing to draft"}
    question = _question(ctx)
    said = " ".join(_pages(ctx))[:600]
    first = seen[0]
    body = (f"## What the pages say\n\n{said or 'The pages found for this question were read.'} ({first})\n\n"
            f"## Where it comes from\n\n" + "\n".join(f"- {a}" for a in seen))
    return {"answer": {"sources": seen, "title": question[:80].rstrip(" ?.") or "Research", "body": body,
                       "gaps": "Only the pages found by one search were read."},
            "reason": "written from the pages the search found"}


STANDINS = {"project-management-research": standin_research, "research:project-management-research": research_standin}
