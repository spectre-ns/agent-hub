"""Document control: what a document says about itself in a list, the actions that keep its training records, and demo
data.

Training (ISO 13485 6.2): a document says who must read it (``trainees``: roles, or people by member id). When a
revision comes into force, each active person it names, or who holds a role it names, and has not signed that
revision is asked to read it: one TrainingRecord per person per revision, walked by the dms-training workflow and
done by their own signature. Agents and services are never asked. A revision replaced, or a document superseded,
before someone read it withdraws their record; they are asked to read the new revision instead."""

from __future__ import annotations

from datetime import date, timedelta

READ = "I have read and understood this document"   # the document's signature, and the training record's move
DAYS = 30                                            # how long a person has to read a revision, unless it says
OPEN = ("assigned", "overdue")                       # a training record still waiting to be read


def summarize(rec: dict) -> str:
    if rec.get("resourceType") != "Document":
        return ""
    num = f"{rec['number']} " if rec.get("number") else ""
    return f"{num}{rec.get('title', '')}".strip()


def _ref(v) -> str:
    """A reference as stored ("Document/7", or ``{"reference": "Document/7"}``), as its text."""
    return str(v.get("reference") or "") if isinstance(v, dict) else str(v or "")


def _today(engine) -> date:
    """The practice's date now: the clock's own day while a tick runs (the morning that found it overdue)."""
    from nova import clock
    return clock.local(engine.instant(), engine.zone()).date()


def _revision(doc: dict) -> int:
    try:
        return int(doc.get("revision") or 0)
    except (TypeError, ValueError):
        return 0


def _trainings(hub, doc_ref: str) -> list[tuple[str, dict]]:
    """Every training record on the document, as (reference, record): found by the links their document field makes."""
    refs = [r["from_ref"] for r in hub.db.links.find({"to_ref": doc_ref, "rel": "document"})
            if hub.is_a(r["from_ref"].split("/", 1)[0], "TrainingRecord")]
    found = hub.records.read_many(refs)
    return [(r, found[r]) for r in sorted(found)]


def _asked(hub, doc: dict) -> dict[str, str]:
    """{member id: why they are asked} for the active people the document names: by a role it lists they hold (the
    role's name), or by name. An agent or a service is never asked; a name or role the hub does not know asks nobody."""
    out: dict[str, str] = {}
    for entry in [str(x).strip() for x in (doc.get("trainees") or []) if str(x).strip()]:
        role = hub.db.roles.get(entry)
        if role is not None or entry == "everyone":
            why = (role or {}).get("name") or "Everyone"
            for m in hub.active_holders(entry, persons_only=True):
                out.setdefault(m["id"], why)
            continue
        m = hub.db.members.get(entry)
        if m and m.get("kind") == "person" and m.get("status") == "active":
            out.setdefault(entry, "Named on the document")
    return out


def _signed(hub, doc_ref: str, mid: str, revision: int) -> bool:
    """Whether the member signed that they read and understood this revision of the document, on the document."""
    for e in hub.db.events.find({"action": "record.signed", "subject": doc_ref, "actor": mid}):
        sg = (e.get("data") or {}).get("signed") or {}
        if not e.get("signature") or sg.get("meaning") != READ:
            continue
        at = hub.db.record_versions.get(f"{doc_ref}@{sg.get('version')}")
        if at is not None and _revision(at.get("data") or {}) == revision:
            return True
    return False


def _withdraw(hub, actor, run, ref: str, rec: dict, why: str) -> None:
    hub.update_record(actor, ref, {**rec, "status": "withdrawn", "withdrawn_because": why}, run_id=run["id"])


def ask(hub, engine, run, actor, doc_ref: str, doc: dict, days: int) -> dict:
    """The document's revision in force (or coming into force: approved on this run's edge) asks each person it names
    to read it, once. Open records of an earlier revision are withdrawn first: that revision was replaced before
    they read it. ``days``: how long they have, unless the document says (``training_days``)."""
    revision, title = _revision(doc), summarize({**doc, "resourceType": "Document"}) or doc_ref
    mine = _trainings(hub, doc_ref)
    withdrawn = 0
    for ref, rec in mine:
        if rec.get("status") in OPEN and _revision(rec) != revision:
            _withdraw(hub, actor, run, ref, rec, f"revision {revision} came into force before revision "
                                                 f"{_revision(rec)} was read")
            withdrawn += 1
    have = {str(rec.get("trainee")) for _, rec in mine
            if _revision(rec) == revision and rec.get("status") != "withdrawn"}
    try:
        allowed = int(doc.get("training_days") or days or DAYS)
    except (TypeError, ValueError):
        allowed = DAYS
    due = (_today(engine) + timedelta(days=max(1, allowed))).isoformat()
    asked, people = [], {}
    for mid, why in sorted(_asked(hub, doc).items()):
        if mid in have or _signed(hub, doc_ref, mid, revision):
            continue
        who = hub.db.members.get(mid) or {}
        made = hub.create_record(actor, "TrainingRecord", {
            "document": doc_ref, "revision": revision, "trainee": mid, "asked_as": why, "due_on": due,
            "status": "assigned", "document_title": title, "trainee_name": who.get("name") or mid},
            run_id=run["id"])
        asked.append(f"TrainingRecord/{made['id']}")
        people[mid] = who.get("name") or mid
    return {"asked": asked, "withdrawn": withdrawn, "people": people}


def _asked_words(people: dict[str, str], documents: int, readings: int, withdrawn: int, one: bool) -> str:
    """What the asking did, as it was: whom it asked (by name when one person) to read what ("it", the document being
    approved; else how many documents it asked anyone to read, and how many readings when it asked more than one
    person to read more than one), and how many readings it withdrew. A document that asked nobody is not counted."""
    who = "nobody" if not people else (next(iter(people.values())) if len(people) == 1 else f"{len(people)} people")
    if one:
        what = "it"
    elif not readings:
        what = "a document in force"
    else:
        what = f"{documents} document{'' if documents == 1 else 's'} in force"
        if len(people) > 1 and documents > 1:
            what += f": {readings} readings"
    words = f"Asked {who} to read {what}"
    if withdrawn:
        words += (f"; withdrew {withdrawn} reading{'' if withdrawn == 1 else 's'} whose revision was replaced before "
                  f"{'it was' if withdrawn == 1 else 'they were'} read")
    return words + "."


def act_ask_trainees(engine, run, step, params, actor):
    """dms.ask-trainees: ask the people a document names to read its revision in force (``document``: the run's own
    record when it is a document, as on dms-document's approve edge, where it is still in review until the edge's move);
    with no document (dms-training-ask, each morning), every document in force that names anyone, so a person given
    a role since is asked too. ``days``: the module's time to read one (30), unless a document says otherwise. The
    output lists the training records made and says how many were withdrawn (a revision replaced before it was read);
    its summary says whom it asked to read what (``_asked_words``), never the documents that asked nobody."""
    hub = engine.hub
    try:
        days = int(params.get("days") or DAYS)
    except (TypeError, ValueError):
        raise ValueError(f"dms.ask-trainees: days is a whole number of days, not {params.get('days')!r}") from None
    one = _ref(params.get("document")) or (run.get("record") if str(run.get("record") or "").startswith("Document/")
                                          else "")
    if one:
        doc = hub.records.read(*one.split("/", 1)) if "/" in one else None
        if doc is None:
            raise ValueError(f"dms.ask-trainees: there is no document {one}")
        if doc.get("status") not in ("review", "released"):
            return {"asked": [], "withdrawn": 0, "summary": "The document is not in force: nobody was asked."}
        docs = [(one, doc)]
    else:
        docs = [(f"{d['resourceType']}/{d['id']}", d) for d in hub.records.search(hub.family("Document"), limit=None)
                if d.get("status") == "released" and d.get("trainees")]
    asked, withdrawn, people, read = [], 0, {}, 0
    for ref, doc in docs:
        got = ask(hub, engine, run, actor, ref, doc, days)
        asked += got["asked"]
        withdrawn += got["withdrawn"]
        people.update(got["people"])
        read += bool(got["asked"])
    return {"asked": asked, "withdrawn": withdrawn,
            "summary": _asked_words(people, read, len(asked), withdrawn, bool(one))}


def act_withdraw_training(engine, run, step, params, actor):
    """dms.withdraw-training: withdraw every training record on the document that is still waiting to be read
    (``document``: the run's record), saying ``reason`` (the document was superseded)."""
    hub = engine.hub
    one = _ref(params.get("document")) or str(run.get("record") or "")
    why = str(params.get("reason") or "").strip() or "the document is no longer in force"
    done = 0
    for ref, rec in _trainings(hub, one):
        if rec.get("status") in OPEN:
            _withdraw(hub, actor, run, ref, rec, why)
            done += 1
    return {"withdrawn": done, "summary": f"Withdrew {done} training record{'' if done == 1 else 's'}."}


def act_training_overdue(engine, run, step, params, actor):
    """dms.training-overdue: a training record not read by its due date is overdue (the run's record, chosen by the
    morning's clock). The document's owner is told, or, when they are the one late or are not on duty, a document
    controller; the trainee is reminded. Both notices are about the training record, so they are done once it is read
    or withdrawn. Nothing when it was read or withdrawn since the clock chose it."""
    hub = engine.hub
    ref = _ref(params.get("training")) or str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if rec is None:
        raise ValueError(f"dms.training-overdue: there is no training record {ref}")
    today = _today(engine).isoformat()
    if rec.get("status") != "assigned" or not rec.get("due_on") or str(rec["due_on"]) >= today:
        return {"overdue": False, "summary": "Not overdue: nothing to do."}
    hub.update_record(actor, ref, {**rec, "status": "overdue"}, run_id=run["id"])
    doc_ref = _ref(rec.get("document"))
    doc = (hub.records.read(*doc_ref.split("/", 1)) if "/" in doc_ref else None) or {}
    what = f"{rec.get('document_title') or doc_ref}, revision {_revision(rec)}"
    who = rec.get("trainee_name") or rec.get("trainee")
    trainee = str(rec.get("trainee") or "")
    engine.alert(run, step, f"Training overdue: {who} has not read {what} (due {rec['due_on']})",
                 assignee=str(doc.get("keeper") or "") or None, role="document-controller", besides=trainee or None,
                 about=ref)
    m = hub.db.members.get(trainee) if trainee else None
    if m and m.get("kind") == "person" and m.get("status") == "active":  # their reading is still theirs: reminded
        engine.alert(run, step, f"Overdue: read {what} and sign that you understood it (it was due {rec['due_on']})",
                     assignee=trainee, about=ref)
    return {"overdue": True, "summary": f"{who} has not read {what}: overdue, and the document's owner was told."}


def act_open_training(engine, run, step, params, actor):
    """dms.open-training: the training record a person's signature on a document completes (dms-read-signed: the
    signature that started this run): theirs, still waiting, for the revision they signed. ``training`` is its
    reference, or "" when they were not asked to read that revision (anyone may sign that they read a document)."""
    hub = engine.hub
    root = hub.db.events.get(run.get("root_event")) or {}
    sig = hub.db.events.get(root["cause"]) if root.get("cause") is not None else None
    sg = ((sig or {}).get("data") or {}).get("signed") or {}
    if not sig or sig.get("action") != "record.signed" or sg.get("meaning") != READ:
        return {"training": "", "summary": "No signature that the document was read started this."}
    doc_ref = sg.get("record") or sig.get("subject")
    at = hub.db.record_versions.get(f"{doc_ref}@{sg.get('version')}")
    revision = _revision((at or {}).get("data") or {})
    for ref, rec in _trainings(hub, doc_ref):
        if rec.get("status") in OPEN and str(rec.get("trainee")) == sig["actor"] and _revision(rec) == revision:
            return {"training": ref, "summary": f"Their training record for revision {revision}: {ref}."}
    return {"training": "", "summary": f"They had no training record waiting for revision {revision}."}


# What a Document held before module 11, and what it holds now: its status words (it is a Page now, with a keeper)
STATUS_WORDS = {"in-review": "review", "approved": "released", "obsolete": "superseded"}


def upgrade_documents_to_pages(hub, actor):
    """Module 11: a controlled document is a Page. Each stored document's status is renamed (in-review is review,
    approved is released, obsolete is superseded) and its own ``owner`` member field is the page's ``keeper``; the
    document's workflow, now dms-document, takes it up where it is (the workflow it replaces, dms-review, had its
    runs stopped). Idempotent: a document already as the module has it is left alone. None until the Document type
    and the workflow are in force (the owner approves the changed definitions), then a batch of documents a call,
    in id order from where the last stopped."""
    doc = hub.record_type("Document")
    if doc is None or hub._active_workflow("dms-document") is None or not doc.lifecycle \
            or (doc.workflow or {}).get("id") != "dms-document" or doc.field("keeper") is None \
            or "released" not in set((doc.field("status") or {}).get("choices") or []):
        return None
    kinds = [t for t in hub.record_types() if hub.is_a(t, "Document")]
    rows = hub.db.records.find({"type": {"$in": kinds}, "_id": {"$gt": hub.upgrade_state.get("after") or ""}},
                               sort="_id", limit=hub.UPGRADE_BATCH, fields=["_id"])
    moved, taken = [], []
    for row in rows:
        hub.upgrade_state["after"] = row["_id"]
        ref = row["_id"]
        rec = hub.records.read(*ref.split("/", 1)) or {}
        was, to = rec.get("status"), STATUS_WORDS.get(rec.get("status"), rec.get("status"))
        converted = was != to or "owner" in rec   # one an older version left; any other is as the module has it
        if converted:
            new = {k: v for k, v in rec.items() if k != "owner"}
            if rec.get("owner") and not rec.get("keeper"):
                new["keeper"] = rec["owner"]
            new["status"] = to
            why = "The dms module 11 made a document a page: its status words and its keeper changed"
            rt = hub.type_for(hub.record_type(rec["resourceType"]), rec)
            new = hub.records.update(rec["resourceType"], rec["id"], new)
            hub._write_version(rt, new, actor, None, comment=why)
            ev = hub.track.append(actor, "record.updated", ref, data={"changed": ["status", "keeper"], "comment": why})
            if was != to:
                hub.track.append(actor, "record.transitioned", ref, cause=ev, data={"from": was, "to": to, "comment": why})
            moved.append(f"{ref}: {to}")
        if converted and to in ("draft", "review", "released", "retiring") and not hub.db.runs.find_one(
                {"record": ref, "workflow_id": "dms-document", "status": "running"}):
            hub.engine.start(actor, "dms-document", record=ref, via_automation=True, on_create=True, at_state=to)
            taken.append(ref)
    return {"documents_moved": moved, "documents_taken_up": taken, "more": len(rows) == hub.UPGRADE_BATCH}


UPGRADES = {"dms-documents-are-pages": upgrade_documents_to_pages}

ACTIONS = {"dms.ask-trainees": act_ask_trainees, "dms.withdraw-training": act_withdraw_training,
           "dms.training-overdue": act_training_overdue, "dms.open-training": act_open_training}


def demo(hub) -> None:
    """Demo only: the practice's policy owners hold the module's roles, and there is one released procedure."""
    from nova.hub import member_ref

    owners = [m for m in hub.members("person") if hub.is_policy_owner(m)]
    if not owners:
        return
    hub.authz.write([(f"role:{r}", "assignee", member_ref(m["id"])) for m in owners
                     for r in ("document-controller", "document-author")])
    installer = {"id": "module:dms", "kind": "automation", "name": "Document control demo", "status": "active"}
    hub.create_record(installer, "Document", {
        "title": "Handling a critical lab result", "number": "SOP-014", "revision": 3, "status": "released",
        "keeper": owners[0]["id"], "effective": "2026-09-01",
        "body": "Call the patient the same day. If the physician is away, the covering physician decides."})
