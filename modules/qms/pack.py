"""Quality. Its workflows link a CAPA to document control, and an audit's findings to the CAPAs they open, by
themselves (``for_each``); the actions here count the quality records a management review covers and lay out the
inputs the practice has every review cover, and its one check holds a review to those inputs as it is held. Its
provider offers a CAPA's investigation the controlled documents to name as affected."""

from datetime import date, datetime

from practicehub import expr

SUMMARIES = {"Audit": "Internal audit", "ManagementReview": "Management review"}


def summarize(rec: dict) -> str:
    kind = rec.get("resourceType")
    if kind == "CAPA":
        return f"{rec.get('kind', '').capitalize()} action: {rec.get('title', '')}"
    if kind in SUMMARIES:
        title = str(rec.get("title") or "")
        # a title that already says what it is ("Management review, 2026 second half") does not say it twice
        return title if title.lower().startswith(SUMMARIES[kind].lower()) else f"{SUMMARIES[kind]}: {title}"
    return ""


# ------------------------------------------------------------------------------- a management review's figures
def _ref(v) -> str:
    """A reference as stored ("Audit/7", or ``{"reference": "Audit/7"}``), as its text."""
    return str(v.get("reference") or "") if isinstance(v, dict) else str(v or "")


def _day(at, tz) -> str | None:
    """The practice's date of a time the hub kept (an instant, ``...Z``), as ``YYYY-MM-DD``."""
    from practicehub import clock
    if isinstance(at, str):
        try:
            at = datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            return None
    return clock.local(at, tz).date().isoformat() if isinstance(at, datetime) else None


def _iso(v) -> str | None:
    """A date field's value as ``YYYY-MM-DD`` (the date of a date and time), or None."""
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    return str(v)[:10] if isinstance(v, str) and len(v) >= 10 else None


def _histories(hub, rtype: str, tz) -> list[tuple[dict, str | None, dict]]:
    """Each record of ``rtype``'s family, as it is now: (the record, the day it was made, {state: the first day it was
    in that state}), read from its versions."""
    out = []
    for t in hub.family(rtype):
        rt = hub.record_type(t)
        if rt is None or rt.abstract:
            continue
        path = (rt.lifecycle or {}).get("path")
        seen: dict = {}
        for v in hub.db.record_versions.find({"type": t}, sort=[("id", 1), ("version", 1)],
                                             fields=["id", "version", "at", "data"]):
            made, states = seen.setdefault(v["id"], [_day(v.get("at"), tz), {}])
            st = expr.lookup(v.get("data") or {}, path) if path else None
            if st and st not in states:
                states[st] = _day(v.get("at"), tz)
        for rec in hub.records.search(t, limit=None):
            made, states = seen.get(rec["id"], [None, {}])
            out.append((rec, made, states))
    return out


def _within(day: str | None, start: str, end: str) -> bool:
    return bool(day) and start <= day <= end


def _capa_rows(hub, tz, start: str, end: str) -> list[dict]:
    rows = []
    every = _histories(hub, "CAPA", tz)
    for kind, topic in (("corrective", "corrective-action"), ("preventive", "preventive-action")):
        mine = [(r, _iso(r.get("opened")) or made, states) for r, made, states in every if r.get("kind") == kind]
        opened = [r for r, on, _ in mine if _within(on, start, end)]
        ended = lambda states: min([d for s, d in states.items() if s in ("closed", "cancelled") and d] or [None],
                                   key=lambda d: d or "9999")
        rows += [
            {"topic": topic, "measure": f"{kind} actions opened in the period", "count": len(opened)},
            {"topic": topic, "measure": f"{kind} actions opened in the period from an internal audit",
             "count": sum(1 for r in opened if _ref(r.get("source")).startswith("Audit/"))},
            {"topic": topic, "measure": f"{kind} actions closed in the period",
             "count": sum(1 for _, _, states in mine if _within(states.get("closed"), start, end))},
            {"topic": topic, "measure": f"{kind} actions open at the end of the period",
             "count": sum(1 for _, on, states in mine
                          if on and on <= end and not (ended(states) and ended(states) <= end))},
        ]
    return rows


GRADES = (("major", "major nonconformities found"), ("minor", "minor nonconformities found"),
          ("observation", "observations made"), ("opportunity", "opportunities for improvement found"))


def _audit_rows(hub, tz, start: str, end: str) -> list[dict]:
    every = _histories(hub, "Audit", tz)
    closed = [r for r, _, states in every if _within(states.get("closed"), start, end)]
    planned = [r for r, _, _ in every if _within(_iso(r.get("planned")), start, end) and r.get("status") != "cancelled"]
    findings = [f for r in closed for f in r.get("findings") or [] if isinstance(f, dict)]
    return [{"topic": "audits", "measure": "internal audits planned in the period", "count": len(planned)},
            {"topic": "audits", "measure": "internal audits closed in the period", "count": len(closed)},
            *({"topic": "audits", "measure": f"{words} by the audits closed in the period",
               "count": sum(1 for f in findings if f.get("grade") == grade)} for grade, words in GRADES)]


def _previous_rows(hub, rec: dict) -> list[dict]:
    ref = _ref(rec.get("previous"))
    prev = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not prev:
        return []
    outs = [o for o in prev.get("outputs") or [] if isinstance(o, dict)]
    return [{"topic": "previous-reviews", "measure": f"actions decided by the previous review ({hub.key_of(ref) or ref})",
             "count": len(outs)}]


COUNT_KEYS = ("type", "topic", "measure", "date", "by")


def _settings(hub) -> dict:
    """This practice's settings for the quality module: ``[practice.qms]`` in its pack."""
    mine = (hub.practice or {}).get("qms") or {}
    if not isinstance(mine, dict):
        raise ValueError("[practice.qms] is a table of the quality module's settings, such as review_figures")
    return mine


def _practice_counts(hub) -> list:
    """What this practice has its reviews count besides: ``[[practice.qms.review_figures]]`` in its pack."""
    return _settings(hub).get("review_figures") or []


def _other_rows(hub, tz, start: str, end: str, asked, topics: list[str],
                where: str = "qms.review-figures: count") -> list[dict]:
    """Records of other types counted too (complaints, nonconforming product), each only when that type is installed:
    those of the period, and of them how many there are of each value of the fields it is counted by. Each one names
    its ``type`` and ``topic``; ``measure``, what is counted (else the type's plural); ``date``, the date field that
    puts a record in the period (else the type's own date, or the day it was made: a record without the date named is
    not counted); ``by``, the choice fields to count them by (else its state, in its words: "now: Investigation")."""
    if not isinstance(asked, list):
        raise ValueError(f"{where} is a list of {{type, topic}}")
    rows = []
    for one in asked:
        if not isinstance(one, dict) or not one.get("type"):
            raise ValueError(f"{where}: each one names a type (and a topic)")
        extra = sorted(set(one) - set(COUNT_KEYS))
        if extra:
            raise ValueError(f"{where}: {', '.join(extra)} is not one of {', '.join(COUNT_KEYS)}")
        rt = hub.record_type(str(one["type"]))
        if rt is None:  # not installed in this practice: nothing to count
            continue
        topic = str(one.get("topic") or "other")
        if topic not in topics:
            raise ValueError(f"{where}: {topic!r} is not a topic of a review's figures (one of {', '.join(topics)})")
        noun = str(one.get("measure") or rt.plural.lower())
        if one.get("date"):  # the date named, and only it
            f = rt.field(str(one["date"]))
            if not f or f["type"] not in ("date", "datetime") or f.get("list"):
                raise ValueError(f"{where}: {rt.id} has no date field {one['date']!r} to count its records by")
            dated, made_on = f["path"], False
        else:  # its own date, else the day it was made
            dated, made_on = (rt.field(rt.date) or {}).get("path") if rt.date else None, True
        made = [r for r, on, _ in _histories(hub, rt.id, tz)
                if _within((_iso(expr.lookup(r, dated)) if dated else None) or (on if made_on else None), start, end)]
        rows.append({"topic": topic, "measure": f"{noun} in the period", "count": len(made)})
        state = (rt.lifecycle or {}).get("path")
        by = one.get("by")
        if by is None:
            fields = [rt.field(rt.lifecycle["field"]) or {"path": state}] if state else []
        elif isinstance(by, list) and all(isinstance(b, str) for b in by):
            fields = [rt.field(b) for b in by]
            bad = [b for b, f in zip(by, fields) if not f or f["type"] != "choice" or f.get("list")]
            if bad:
                raise ValueError(f"{where}: {rt.id} has no choice field {bad[0]!r} to count its records by")
        else:
            raise ValueError(f"{where}: by is a list of the choice fields to count by, such as [\"status\"]")
        for f in fields:
            seen: dict = {}
            for r in made:
                v = expr.lookup(r, f["path"])
                if isinstance(v, str) and v:
                    seen[v] = seen.get(v, 0) + 1
            if f["path"] == state:  # its state now, as it always was: in the type's words for it, in its order
                rows += [{"topic": topic, "measure": f"{noun} in the period, now: {rt.state_label(st)}",
                          "count": seen[st]} for st in [*rt.states(), *sorted(set(seen) - set(rt.states()))]
                         if st in seen]
            else:  # by the field's words for each value, in its order
                words = f["label"][:1].lower() + f["label"][1:]
                rows += [{"topic": topic, "measure": f"{noun} in the period, {words}: "
                          f"{(f.get('labels') or {}).get(v) or v}", "count": seen[v]}
                         for v in [*f["choices"], *sorted(set(seen) - set(f["choices"]))] if v in seen]
    return rows


def act_review_figures(engine, run, step, params, actor):
    """qms.review-figures: count, for the period a management review covers, the quality records this practice has
    (CAPAs opened, closed and open at its end, each kind; internal audits planned and closed, and what those closed
    found, by grade; the actions the previous review decided), and write them on the review as its figures, so its
    inputs are written from them. A type that is not installed is not counted. More types are counted the same way
    when they are (complaints received, reports filed with a regulator): those the workflow names (``count``), then
    those the practice names (``[[practice.qms.review_figures]]``), each ``{type, topic}`` and, if wanted,
    ``measure``, ``date`` and ``by``. Output: ``figures``, how many rows were written."""
    hub = engine.hub
    ref = str(params.get("review") or run["record"] or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    rt = hub.record_type(ref.split("/", 1)[0]) if rec else None
    if rec is None or rt is None or not rt.is_a("ManagementReview"):
        raise ValueError(f"there is no management review {ref or '(none named)'} to count the figures of")
    start, end = _iso(rec.get("period_from")), _iso(rec.get("period_through"))
    if not start or not end or end < start:
        raise ValueError("the review's period is not set: give it a period from and through (through on or after "
                         "from), then count again")
    tz = engine.zone()
    rows = []
    if hub.record_type("CAPA"):
        rows += _capa_rows(hub, tz, start, end)
    if hub.record_type("Audit"):
        rows += _audit_rows(hub, tz, start, end)
    rows += _previous_rows(hub, rec)
    topics = next((c["choices"] for c in (rt.field("figures") or {}).get("columns") or [] if c["name"] == "topic"), [])
    rows += _other_rows(hub, tz, start, end, params.get("count") or [], topics)
    rows += _other_rows(hub, tz, start, end, _practice_counts(hub), topics, "[[practice.qms.review_figures]]")
    hub.update_record(actor, ref, {"figures": rows}, run_id=run["id"])
    return {"figures": len(rows)}


# ------------------------------------------------------------------------------- a management review's inputs
def _topics(rt) -> tuple[list[str], dict]:
    """The topics a review's inputs may be about (the inputs table's topic choices), and their words."""
    col = next((c for c in (rt.field("inputs") or {}).get("columns") or [] if c["name"] == "topic"), {})
    return list(col.get("choices") or []), dict(col.get("labels") or {})


def _required_inputs(hub, rt) -> list[str]:
    """The inputs this practice has every management review cover (``review_inputs_required`` in ``[practice.qms]``:
    topics of the review's inputs, such as "complaints"), in its order; [] when it names none."""
    named = _settings(hub).get("review_inputs_required") or []
    where = "[practice.qms] review_inputs_required"
    if not isinstance(named, list) or not all(isinstance(t, str) for t in named):
        raise ValueError(f"{where} is a list of the topics every review covers, such as [\"complaints\", \"audits\"]")
    topics, _ = _topics(rt)
    bad = [t for t in named if t not in topics]
    if bad:
        raise ValueError(f"{where}: {bad[0]!r} is not a topic of a review's inputs (one of {', '.join(topics)})")
    return list(dict.fromkeys(named))


def _said(row) -> bool:
    return isinstance(row, dict) and bool(str(row.get("summary") or "").strip())


def check_review_inputs(record: dict, hub, record_type) -> list[str]:
    """qms.review-inputs, a check on the move that records a management review as held: each input it reviewed says
    what it showed, and each input the practice has every review cover (``review_inputs_required`` in
    ``[practice.qms]``) is one of them. The refusal names, in words, each one not yet written. A practice that names
    none is held to its rows alone."""
    try:
        named = _required_inputs(hub, record_type)
    except ValueError as exc:  # a setting it cannot read: the move is not made unchecked
        return [str(exc)]
    rows = [r for r in record.get("inputs") or [] if isinstance(r, dict)]
    done = {r.get("topic") for r in rows if _said(r)}
    missing = [t for t in named if t not in done] + [r.get("topic") or "other" for r in rows if not _said(r)]
    if not missing:
        return []
    _, words = _topics(record_type)
    return [f"each input the review covers says what it showed (not yet: "
            f"{', '.join(words.get(t) or t for t in dict.fromkeys(missing))})"]


def act_review_inputs(engine, run, step, params, actor):
    """qms.review-inputs: lay out a management review's inputs as it is prepared, one row for each input the practice
    has every review cover (``review_inputs_required`` in ``[practice.qms]``) that it has no row for yet, its topic
    set and what it showed left to write. A practice that names none gets none. Output: ``inputs``, how many rows were
    added."""
    hub = engine.hub
    ref = str(params.get("review") or run["record"] or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    rt = hub.record_type(ref.split("/", 1)[0]) if rec else None
    if rec is None or rt is None or not rt.is_a("ManagementReview"):
        raise ValueError(f"there is no management review {ref or '(none named)'} to lay out the inputs of")
    rows = list(rec.get("inputs") or [])
    have = {r.get("topic") for r in rows if isinstance(r, dict)}
    more = [{"topic": t} for t in _required_inputs(hub, rt) if t not in have]
    if more:
        hub.update_record(actor, ref, {"inputs": rows + more}, run_id=run["id"])
    return {"inputs": len(more)}


ACTIONS = {"qms.review-figures": act_review_figures, "qms.review-inputs": act_review_inputs}
CHECKS = {"qms.review-inputs": check_review_inputs}


# ------------------------------------------------------------------------------------------- a CAPA's documents
def provide_documents(engine, run, step, member):
    """The controlled documents a CAPA's investigation may name as affected: each one the member reads, by its title,
    but one taken out of use (obsolete). Those the CAPA names already are always offered, so none is dropped."""
    hub = engine.hub
    rtype, _, rid = str(run.get("record") or "").partition("/")
    named = [_ref(v) for v in ((hub.records.read(rtype, rid) if rid else None) or {}).get("documents") or []]
    out = []
    for t in hub.concrete(["Document"]):
        if hub.may_read(member, t):
            out += [{"value": f"{t}/{d['id']}", "label": hub.title(d)}
                    for d in sorted(hub.records.search(t, limit=None), key=hub.title)
                    if d.get("status") != "obsolete" or f"{t}/{d['id']}" in named]
    have = {c["value"] for c in out}
    return out + [{"value": r, "label": r} for r in named if r and r not in have]


PROVIDERS = {"controlled-documents": provide_documents}


# ------------------------------------------------------------------------------------------------------------ demo
def demo(hub) -> None:
    """Demo only: the practice's policy owners hold the module's roles. No audit is planned here: a planned audit is
    work under way (its lead auditor prepares it), and a module is not taken out while its work is."""
    from practicehub.hub import member_ref

    owners = [m for m in hub.members("person") if hub.is_policy_owner(m)]
    hub.authz.write([(f"role:{r}", "assignee", member_ref(m["id"])) for m in owners
                     for r in ("quality-manager", "internal-auditor", "top-management")])
