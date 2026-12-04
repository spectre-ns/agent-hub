"""The module's demo: the company's own sample pages (a capability statement and three past-performance pages, general terms and
invented projects for invented clients, no real agency, contract or award number) and a month's batch collected from the
stand-in. Made only where the practice says ``stand_in = true`` in ``[practice.sbir]`` (nothing is read from SBIR.gov then),
and only for what a practice has: it reaches its people by role and returns when it cannot."""

from nova.hub import member_ref

# the pages' sample text; {who} is the practice's own name (``pages_as``), so the module names no practice
PAGES = {
    "Capability statement": """
{who} builds and maintains open-source software and the cloud infrastructure it runs on. This page is sample text for a
demo: the clients and projects named here are invented.

## What we do

- **Open-source software engineering in Python.** Libraries, command-line tools and services that other teams can read, run and
  improve, released under open licences, with tests and documentation written alongside the code.
- **Scientific computing.** Reproducible analysis workflows: each step recorded with its inputs and the versions of the tools
  used, so a result can be rerun a year later on a laptop or a cluster.
- **Data and machine learning engineering.** Data pipelines, cleaning of noisy sensor and imaging data, and machine learning
  models that are tested on public data and released with their code.
- **Cloud infrastructure.** Storage, scheduling and monitoring on shared cloud infrastructure, with an audit trail of what changed.

## How we work

Small teams of senior engineers, a named lead for each project, and a written plan and status report each month. We release
early and in the open, and we say what a result does not show.
""",
    "Past performance: Open-source data platform": """
Sample text for a demo: the client and the project are invented.

**Client:** a research consortium of university laboratories (invented). **Length:** eighteen months.

We built an open-source data platform in Python that gathers instrument data from several laboratories, checks it, catalogues it
and makes it searchable on shared cloud infrastructure. Every dataset has an audit trail of who changed what. The platform moves
data between instruments, storage and analysis automatically, and its pipelines run on a schedule with alerts when a step fails.

**Results:** laboratories stopped moving files by hand, a new dataset was catalogued within minutes of arriving, and the code was
released under an open licence. The work was finished on time.
""",
    "Past performance: Scientific workflow engine": """
Sample text for a demo: the client and the project are invented.

**Client:** a materials science laboratory (invented). **Length:** twelve months.

We wrote an open-source scientific workflow engine in Python. It records each step of an analysis, its inputs and the versions of
the tools used, and reruns a whole workflow reproducibly on a laptop or on a cluster. Researchers describe a workflow in a short
file; the engine caches finished steps and explains why a step reran.

**Results:** an analysis that had taken a week of manual steps ran from one command, a result from a year earlier was rerun and
matched, and three other laboratories adopted the engine. The code and its documentation are public.
""",
    "Past performance: Machine learning for sensor and image data": """
Sample text for a demo: the client and the project are invented.

**Client:** a regional environmental monitoring network (invented). **Length:** nine months.

We applied machine learning in Python to noisy sensor readings and to archives of images. The sensor work cleaned missing and
noisy readings and flagged faults early; the imaging work searched an archive for faint changes between years and explained each
one it found. Models were tested on public data and released with their code, with a report saying where they fail.

**Results:** faults were found days earlier than by the network's own checks, and the archive became searchable by what it shows.
""",
}


def pages_as(who: str) -> dict:
    """The sample pages as ``who`` (the practice's name; "We" when it has none) would write them."""
    return {title: body.replace("{who}", who) for title, body in PAGES.items()}


def _holders(hub, role: str) -> list[dict]:
    return [m for m in hub.members("person") if m.get("status") == "active" and role in (m.get("roles") or [])]


def _grant(hub, role: str, people: list[dict]) -> None:
    """The role to those who should hold it in a demo, when nobody does (an overlay that gave it to its people keeps its choice)."""
    if not _holders(hub, role):
        hub.authz.write([(f"role:{role}", "assignee", member_ref(m["id"])) for m in people])


def _earlier_batch(hub, cfg: dict, lead: dict) -> None:
    """Last month's batch, closed, holding two topics the stand-in's feed still offers, so this month's batch shows some left out.
    Made the way a real one is: the lead starts the monthly workflow (the engine's clock set a month back while it runs), the
    collection writes the topics the same way, the module's model-free analyst drafts a review the lead drops, and the lead
    rejects the batch ("No topic picked"). It needs the analyst agent a practice with the module has; without one nothing is made."""
    lb, engine = lib, hub.engine   # noqa: F821
    analyst = next((m for m in hub.members("agent") if m.get("status") == "active" and "sbir-analyst" in (m.get("roles") or [])
                    and hub.is_web_agent(m)), None)
    if analyst is None:
        return
    then = engine.now()
    year, month = (int(x) for x in lb.config.month_before(lb.config.month_of(hub)).split("-"))
    was = engine._now
    engine._now = then.replace(year=year, month=month, day=min(then.day, 28))
    try:
        engine.start(lead, "sbir-monthly")
        batch = next(b for b in hub.records.search("SbirBatch", limit=None) if b.get("period") == lb.config.month_of(hub))
        ref = f"SbirBatch/{batch['id']}"
        lb.collect.write(hub, lb.collect.ACTOR, ref, lb.collect.build(hub, cfg, batch, lb.standin.earlier(then.date()), by_agency=False))

        def item(step):
            run = next(r for r in engine.runs(record=ref, limit=10) if r["workflow_id"] == "sbir-batch")
            return hub.db.items.find_one({"run_id": run["id"], "step_id": step, "kind": {"$ne": "notice"},
                                          "status": {"$in": ["open", "claimed"]}}, sort="n")["id"]
        review = item("review")
        engine.claim(analyst, review)
        draft = lb.drafts.review_standin({"context": engine.context(analyst, review)["context"]})["answer"]
        engine.complete(analyst, review, draft)
        engine.complete(lead, item("look"), {"outcome": "drop"})
        engine.complete(lead, item("assign"), {"outcome": "reject-all", "reason": "No topic picked"})
    finally:
        engine._now = was


def make(hub) -> None:
    lb = lib   # noqa: F821
    if "sbir" not in (hub.db.get_setting("modules") or []):
        return
    try:
        cfg = lb.config.settings(hub)
    except ValueError:
        return
    if not cfg["stand_in"] or not hub.record_type("WikiPage"):
        return
    people = [m for m in hub.members("person") if m.get("status") == "active"]
    owners = [m for m in people if hub.is_policy_owner(m)] or people[:1]
    if not owners:
        return
    for role in ("sbir-lead", "sbir-manager", "sbir-sme", "wiki-editor"):
        _grant(hub, role, owners if role != "sbir-sme" else people)
    lead = next((m for m in _holders(hub, "sbir-lead") if m["id"] == cfg["lead"]), None) or _holders(hub, "sbir-lead")[0]
    me = {"id": "pack:sbir", "kind": "automation", "name": "Demo", "status": "active"}
    pages = {p["title"]: p for p in hub.records.search("WikiPage", limit=None)}

    def page(title, body, parent=None):
        if title in pages:
            return pages[title]
        data = {"title": title, "body": body.strip(), "status": "published", "owner": lead["id"]}
        if parent:
            data["parent"] = {"reference": f"WikiPage/{parent['id']}"}
        pages[title] = hub.create_record(me, "WikiPage", data)
        return pages[title]

    home = None
    if cfg["parent_page"]:
        home = page(cfg["parent_page"], "The company's SBIR and STTR work: each month's review of new topics, and the proposals "
                                        "picked from it. The pages under it are made as the work goes on.\n\nSample text for a demo.")
    who = " ".join(str((hub.practice or {}).get("name") or "").split()) or "We"
    for title, body in pages_as(who).items():
        if title in cfg["company_pages"]:
            page(title, body, home)
    if hub.records.search("SbirBatch", limit=1):   # a batch is made already
        return
    _earlier_batch(hub, cfg, lead)
    hub.engine.start(lead, "sbir-monthly")
    lb.collect.collect(hub, hub.engine.now())
