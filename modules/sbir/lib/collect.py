"""The month's topics: collected by the clock (``collect``, the tick), or read from an export a person attached
(``from_export``, used by the batch's ``loaded`` edge and its guard), and written on the batch.

The tick is the only place that reaches SBIR.gov, and it runs outside any database transaction (``Engine._module_ticks``):
a workflow's actions run inside one, so none of them calls out. An outside error never raises out of it: a failed read is
counted on the batch and tried again at the next tick, and after three in a row the batch says so in words
(``fetch_error``), which ends its wait and asks the lead for the month's export. What is read so far is kept between ticks
(the ``sbir_collect`` setting), a page at a time."""

import json

ACTOR = {"id": "tick:sbir.collect", "kind": "automation", "name": "SBIR.gov", "status": "active"}
STATE = "sbir_collect"
MAX_FOUND = 400          # topics held between ticks: more than any batch keeps (the table's own limit is 200)


def _lb():
    return lib   # noqa: F821


def _load(hub) -> dict:
    return hub.db.get_setting(STATE, {}) or {}


def _save(hub, state: dict) -> None:
    hub.db.set_setting(STATE, state)


# ------------------------------------------------------------------------------------------------------- what is new
def held_keys(hub, batch_id: str) -> set:
    """The topics earlier batches already hold (a solicitation's number and the topic's), so a month never reviews one twice."""
    out = set()
    for b in hub.records.search("SbirBatch", limit=None):
        if b["id"] == batch_id:
            continue
        for r in b.get("topics") or []:
            out.add((str(r.get("solicitation_number") or ""), str(r.get("topic_number") or "")))
    return out


def build(hub, cfg: dict, batch: dict, solicitations: list[dict], *, by_agency: bool) -> dict:
    """The rows, the snapshot and the counts a batch is written with, from solicitations as they were read: filtered by the
    practice's programs (and, for an export, its agencies) and keywords, without what an earlier batch holds, at most
    ``max_topics``. ``left_out`` counts the topics that matched and were not kept (held already, or past the most)."""
    src = _lb().source
    narrowed = src.narrow(cfg, solicitations, by_agency=by_agency)
    rows = src.rows_of(narrowed)
    held = held_keys(hub, batch["id"])
    fresh = [r for r in rows if (r.get("solicitation_number", ""), r["topic_number"]) not in held]
    left_out = len(rows) - len(fresh)
    if len(fresh) > cfg["max_topics"]:
        left_out += len(fresh) - cfg["max_topics"]
        fresh = fresh[:cfg["max_topics"]]
    kept = {(r.get("solicitation_number", ""), r["topic_number"]) for r in fresh}
    snapshot = []
    for s in narrowed:
        topics = [t for t in s["solicitation_topics"] if src.topic_key(s, t) in kept]
        if topics:
            snapshot.append({**s, "solicitation_topics": topics})
    return {"rows": fresh, "snapshot": snapshot, "left_out": left_out}


def write(hub, actor: dict, ref: str, built: dict) -> dict:
    """Write what was read on the batch: the rows, the counts, and the filtered solicitations as a file (so the month can be
    checked later). Called with the tick's actor, or the workflow's."""
    rec = hub.records.read(*ref.split("/", 1))
    period = str(rec.get("period") or "month")
    att = hub.add_file(actor, "SbirBatch", json.dumps(built["snapshot"], indent=1).encode(),
                       name=f"sbir-{period}-topics.json", content_type="application/json")
    hub.update_record(actor, ref, {**rec, "topics": built["rows"], "topic_count": len(built["rows"]),
                                   "left_out": built["left_out"], "snapshot": att, "fetch_failures": 0})
    return {"topics": len(built["rows"]), "left_out": built["left_out"]}


# -------------------------------------------------------------------------------------------------------- an export
def from_export(hub, batch: dict) -> dict:
    """What the export attached to the batch holds, built as the clock's collection builds it. Raises ValueError, in words a
    lead can act on: nothing attached, not readable, or nothing new in it."""
    att = batch.get("export") if isinstance(batch.get("export"), dict) else None
    if not att or not att.get("blob"):
        raise ValueError("Attach the month's export to this batch first (the Export field on its page), then choose Load the "
                         "export.")
    got = hub.db.get_file(att["blob"])
    if got is None:
        raise ValueError("the attached export cannot be read: attach it again")
    cfg = _lb().config.settings(hub)
    sols = _lb().source.parse_export(got[0], att.get("name") or "")
    built = build(hub, cfg, batch, sols, by_agency=True)
    if not built["rows"]:
        raise ValueError("The export holds no new topics for the agencies, programs and words the practice follows"
                         + (f" ({built['left_out']} matched, and an earlier batch has them or this one is full)" if built["left_out"] else "")
                         + ". Attach another export, or choose Close without topics.")
    return built


def act_load_export(engine, run, step, params, actor):
    """``sbir.load-export``: the batch's ``loaded`` edge. Reads the attached export from the file store (a local read, so it
    is safe inside the transaction) and writes the same rows, counts and snapshot the clock's collection writes."""
    hub, ref = engine.hub, str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if not batch:
        raise ValueError("sbir.load-export: the run is about an SBIR batch")
    out = write(hub, actor, ref, from_export(hub, batch))
    return {**out, "reference": ref, "summary": f"Read the export: {out['topics']} new topic(s)"
                                                f"{', ' + str(out['left_out']) + ' left out' if out['left_out'] else ''}."}


# ----------------------------------------------------------------------------------------------- reading the snapshot
def snapshot_of(hub, batch: dict) -> list[dict]:
    """The solicitations a batch kept (its snapshot file), or nothing when it has none or it cannot be read."""
    att = batch.get("snapshot") if isinstance(batch.get("snapshot"), dict) else None
    got = hub.db.get_file(att["blob"]) if att and att.get("blob") else None
    if got is None:
        return []
    try:
        data = json.loads(got[0].decode("utf-8"))
    except ValueError:
        return []
    return [s for s in data if isinstance(s, dict)] if isinstance(data, list) else []


def snapshot_links(hub, batch: dict) -> set:
    """Every address the batch's solicitations and topics gave (the only ones a review or an application may name)."""
    out = {r.get("link") for r in batch.get("topics") or [] if r.get("link")}
    for s in snapshot_of(hub, batch):
        if s.get("solicitation_agency_url"):
            out.add(s["solicitation_agency_url"])
        for t in s.get("solicitation_topics") or []:
            if t.get("sbir_topic_link"):
                out.add(t["sbir_topic_link"])
    return {x for x in out if x}


# ---------------------------------------------------------------------------------------------------- the clock's work
def why(exc) -> str:
    """A read's failure in words, with nothing the service wrote repeated beyond a few cleaned words."""
    from nova import outside
    cf = _lb().config
    if isinstance(exc, outside.RateLimited):
        return "SBIR.gov is limiting how often Nova may ask"
    if isinstance(exc, outside.Refused):
        status = getattr(exc, "status", "")
        return f"SBIR.gov refused the request ({status})" if status else "SBIR.gov refused the request"
    if isinstance(exc, outside.Blocked):
        return f"Nova may not reach SBIR.gov: {cf.plain(exc, 160)}"
    if isinstance(exc, TypeError):
        return "this server cannot yet make a public call without a key (it needs a newer core)"
    return f"SBIR.gov could not be read: {cf.plain(exc, 160)}"


def too_large(exc) -> bool:
    return "larger than the 2 MB" in str(exc)


def _failed(hub, batch: dict, state: dict, exc) -> dict:
    """A read that failed: halve the page when it was too big (not a failure yet, unless it cannot be smaller), else count it
    on the batch; the third in a row says so in words, which ends the batch's wait."""
    cf, ref = _lb().config, f"SbirBatch/{batch['id']}"
    if too_large(exc) and state["rows"] > cf.MIN_ROWS:
        state["rows"] = max(cf.MIN_ROWS, state["rows"] // 2)
        _save(hub, {**_load(hub), batch["id"]: state})
        return {"batch": ref, "retry": f"asking for {state['rows']} at a time"}
    n = int(batch.get("fetch_failures") or 0) + 1
    rec = hub.records.read("SbirBatch", batch["id"])
    change = {"fetch_failures": n}
    if n >= cf.FAILURES:
        change["fetch_error"] = (f"{why(exc)}. It failed {n} times in a row, so Nova has stopped asking. Attach the month's "
                                 f"export from SBIR.gov to this batch (the Export field), then choose Load the export.")
        _save(hub, {k: v for k, v in _load(hub).items() if k != batch["id"]})
    hub.update_record(ACTOR, ref, {**rec, **change})
    return {"batch": ref, "failed": n}


def _step(hub, cfg: dict, batch: dict) -> dict:
    """One page for one batch: asked, narrowed, kept; the batch is written when every agency has been read."""
    cf, src = _lb().config, _lb().source
    ref = f"SbirBatch/{batch['id']}"
    state = {"agency": 0, "start": 0, "rows": cf.PAGE_ROWS, "pages": 0, "found": [], **(_load(hub).get(batch["id"]) or {})}
    agencies = cfg["agencies"] or [""]
    try:
        page = src.fetch_page(src.connect(hub, cfg, ACTOR), agencies[state["agency"]], state["start"], state["rows"])
    except Exception as exc:  # noqa: BLE001 - an outside error is counted and tried again, never raised
        return _failed(hub, batch, state, exc)
    state["found"] = [*state["found"], *src.narrow(cfg, page, by_agency=False)]
    state["pages"] += 1
    topics = sum(len(s["solicitation_topics"]) for s in state["found"])
    if len(page) >= state["rows"] and state["pages"] < cf.MAX_PAGES and topics < MAX_FOUND:
        state["start"] += state["rows"]
    else:
        state.update(agency=state["agency"] + 1, start=0, pages=0)
    if state["agency"] >= len(agencies) or topics >= MAX_FOUND:
        out = write(hub, ACTOR, ref, build(hub, cfg, batch, state["found"], by_agency=False))
        _save(hub, {k: v for k, v in _load(hub).items() if k != batch["id"]})
        return {"batch": ref, **out}
    _save(hub, {**_load(hub), batch["id"]: state})
    if int(batch.get("fetch_failures") or 0):   # a read that works ends a run of failures
        hub.update_record(ACTOR, ref, {**hub.records.read("SbirBatch", batch["id"]), "fetch_failures": 0})
    return {"batch": ref, "page": state["pages"]}


def collect(hub, now) -> dict:
    """``TICKS["sbir.collect"]``: for the oldest batch that is waiting (pending, nothing read, no error), the next page from
    SBIR.gov, or (a demo's ``stand_in``) the invented topics at once."""
    try:
        cfg = _lb().config.settings(hub)
    except ValueError:
        return {}   # the settings say what is wrong where they are used; a tick with nothing to do stays quiet
    waiting = sorted((b for b in hub.records.search("SbirBatch", limit=None)
                      if b.get("status") == "pending" and not b.get("snapshot") and not b.get("fetch_error")),
                     key=lambda b: (str(b.get("period") or ""), b["id"]))
    if not waiting:
        return {}
    batch = waiting[0]
    if cfg["stand_in"]:
        today = hub.engine.now().date()
        built = build(hub, cfg, batch, _lb().standin.solicitations(today), by_agency=False)
        return {"batch": f"SbirBatch/{batch['id']}", **write(hub, ACTOR, f"SbirBatch/{batch['id']}", built)}
    return _step(hub, cfg, batch)


# ------------------------------------------------------------------------------------------------ opening the month
def act_open_batch(engine, run, step, params, actor):
    """``sbir.open-batch``: the monthly workflow's one automation. Makes this month's batch (owner: the lead the practice's
    settings name, when they hold the lead role; else whoever started the run, when that is a lead; else a lead), and does
    nothing when the month already has one. The batch's own workflow starts with it, and the clock's collection fills it."""
    hub, cf = engine.hub, _lb().config
    cfg = cf.settings(hub)
    period = cf.month_of(hub)
    have = next((b for b in hub.records.search("SbirBatch", limit=None) if b.get("period") == period), None)
    if have:
        ref = f"SbirBatch/{have['id']}"
        return {"reference": ref, "made": False, "summary": f"{cf.month_words(period)} already has its batch: nothing was made."}
    leads = {m["id"] for m in hub.active_holders("sbir-lead") if m.get("kind") == "person"}
    started = str(run.get("started_by") or "")
    owner = next((w for w in (cfg["lead"], started) if w in leads), None) or (sorted(leads)[0] if leads else None)
    if owner is None:
        raise ValueError("no one holds the SBIR lead role, so there is no one to review the month's topics: give someone the "
                         "role (and name them as lead in [practice.sbir])")
    made = hub.create_record(actor, "SbirBatch", {"period": period, "owner": owner}, run_id=run.get("id"))
    ref = f"SbirBatch/{made['id']}"
    return {"reference": ref, "made": True, "summary": f"Opened the batch for {cf.month_words(period)}."}
