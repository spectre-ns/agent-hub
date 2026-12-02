"""Relationships (CRM). Business data only: nothing here reads or writes health information. The consent rule for
commercial messages is the hub's (``Hub.consent_problem``), not this module's: the module only declares where a
contact's consent is kept (``[consent]`` in types/Person.toml and types/Enquiry.toml).

What a practice sets for it is in its pack or overlay, under ``[practice.crm]`` (it names no other part's types):

- ``services``: the services an enquiry may be about, as ``{value, label}`` tables (or plain values). The agent that
  reads an enquiry picks one of them, or ``other``; with none set, every enquiry is about ``other``.
- ``[[practice.crm.won]]``: what a won enquiry opens, in order. Each is ``id`` (what later ones call it), ``type`` (a
  record type of the practice), ``when`` (an expression over ``record``, the enquiry; optional) and ``values`` (the new
  record's fields by name, with placeholders: ``{{record.<field>}}``, ``{{enquiry.who}}``, ``{{enquiry.consent}}``,
  ``{{enquiry.services}}``, ``{{enquiry.year}}``, ``{{enquiry.reference}}``, ``{{run.today}}`` and each earlier one's
  ``{{<id>.reference}}``). Of several with the same ``id`` the first whose ``when`` holds is opened. Became points at
  the first opened. With none set, a won enquiry opens nothing, and its Became is picked by hand."""

import re

from nova import expr, schema
from nova.fields import FOR_A_PERSON  # a check's problem that is a person's to see to, not the model's
from nova import workflows as wfmod


def summarize(rec: dict) -> str:
    t = rec.get("resourceType")
    if t == "Organization":
        kind = schema.first(rec, "type.0.text") or "organisation"
        return f"{rec.get('name', '')} ({kind}, {rec.get('crm_status', '')})"
    if t == "Person":
        return f"Contact: {schema.first(rec, 'name.0.text') or ''}" + (
            f", {rec['job_title']}" if rec.get("job_title") else "")
    if t == "Interaction":
        due = f"; follow up {rec['follow_up']}" if rec.get("follow_up") else ""
        return f"{(rec.get('kind') or '').capitalize()} {str(rec.get('at') or '')[:10]}: {rec.get('summary', '')}{due}"
    if t == "Enquiry":
        who = rec.get("organisation") or rec.get("name")
        return f"Enquiry: {rec.get('title', '')}{f' from {who}' if who else ''} ({rec.get('status', '')})"
    return ""


def _read(hub, ref):
    ref = schema.ref_of(ref) if ref else None
    if not ref or "/" not in ref:
        return None, None
    rtype, rid = ref.split("/", 1)
    return ref, hub.records.read(rtype, rid)


def follow_up_who(engine, run, step, params, actor):
    """Who follows an interaction up (the owner of what it was with, else who logged it) and whom they write to (the
    person spoken with, else the contact it was with). An organisation has no consent of its own, so a commercial
    message to one is refused by the hub. ``summary`` says what it found, as its sentence on the record's page (the
    owner by name, whom they write to by reference, so each reader sees it named as far as they may read it);
    ``interaction_summary`` is what the interaction's summary says, for the draft."""
    hub = engine.hub
    _, it = _read(hub, run["record"])
    if it is None:
        raise ValueError("crm.follow-up-who: the interaction is gone")
    with_ref, with_rec = _read(hub, it.get("with"))
    contact_ref, contact = _read(hub, it.get("contact"))
    if contact is None and with_rec is not None and with_rec.get("resourceType") == "Person":
        contact_ref, contact = with_ref, with_rec
    owner = (with_rec or {}).get("account_owner") or (contact or {}).get("account_owner") or it.get("logged_by") or ""
    to = contact_ref or with_ref or ""
    m = hub.db.members.get(owner) if owner else None
    name = (m or {}).get("name") or owner
    said = (f"{name} follows it up" if name else "Nobody owns it: a relationship manager follows it up") + \
        (f" with {to}." if to else ", with nobody on file to write to.")
    return {"owner": owner, "to": to,
            "to_name": hub.title(contact) if contact else (hub.title(with_rec) if with_rec else ""),
            "with": hub.title(with_rec) if with_rec else "", "kind": it.get("kind", ""),
            "at": str(it.get("at") or "")[:10], "interaction_summary": it.get("summary", ""), "summary": said}


# ---------------------------------------------------------------------------------------------- the practice's setting
def settings(hub) -> dict:
    """``[practice.crm]``: what this practice set for the module (nothing is a valid answer)."""
    got = (getattr(hub, "practice", None) or {}).get("crm") or {}
    return got if isinstance(got, dict) else {}


def services(hub) -> list[dict]:
    """The services an enquiry may be about, as ``{value, label}``, then ``other``."""
    out = []
    for s in settings(hub).get("services") or []:
        if isinstance(s, dict) and s.get("value"):
            out.append({"value": str(s["value"]), "label": str(s.get("label") or s["value"])})
        elif isinstance(s, str) and s.strip():
            out.append({"value": s.strip(), "label": s.strip()})
    if not any(s["value"] == "other" for s in out):
        out.append({"value": "other", "label": "Something else"})
    return out


WON_KEYS = {"id", "type", "when", "values"}


def won_problems(hub) -> list[str]:
    """What is wrong with ``[[practice.crm.won]]``, in words: an empty list when it is right (or not set)."""
    rules = settings(hub).get("won")
    if rules is None:
        return []
    if not isinstance(rules, list) or not all(isinstance(r, dict) for r in rules):
        return ["[practice.crm] won is a list of tables: [[practice.crm.won]] with id, type, when and values"]
    problems = []
    for i, r in enumerate(rules, 1):
        where = f"[[practice.crm.won]] {r.get('id') or i}"
        extra = set(r) - WON_KEYS
        if extra:
            problems.append(f"{where}: it takes id, type, when and values, not {', '.join(sorted(extra))}")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(r.get("id") or "")):
            problems.append(f"{where}: its id is lower_case letters, digits and underscores (what later ones call it)")
        elif r["id"] in ("run", "record", "enquiry"):
            problems.append(f"{where}: its id {r['id']!r} is a placeholder's own name; call it something else")
        rt = hub.record_type(str(r.get("type") or "")) if r.get("type") else None
        if rt is None:
            problems.append(f"{where}: {r.get('type')!r} is not a record type of this practice")
        elif getattr(rt, "abstract", False):
            problems.append(f"{where}: {rt.id} is only a kind of record; name one of its types")
        if r.get("when") is not None:
            try:
                expr.check(str(r["when"]))
            except Exception as exc:  # noqa: BLE001 - said in words
                problems.append(f"{where}: its when does not read: {exc}")
        values = r.get("values")
        if not isinstance(values, dict) or not values:
            problems.append(f"{where}: values is a table of the new record's fields by name")
        elif rt is not None:
            unknown = [n for n in values if rt.field(n) is None]
            if unknown:
                problems.append(f"{where}: {rt.label} has no field {', '.join(unknown)}")
    return problems


def _consent_words(hub, enq: dict) -> str:
    """The enquirer's consent to messages, in words for the record it becomes."""
    rt = hub.record_type("Enquiry")
    f = rt.field("consent") if rt else None
    kind = enq.get("consent")
    if not kind:
        return "none recorded"
    said = ((f or {}).get("labels") or {}).get(kind, kind)
    bits = [f"{said} ({kind})"]
    if enq.get("consent_date"):
        bits.append(f"given {str(enq['consent_date'])[:10]}")
    if enq.get("consent_source"):
        bits.append(f"by {enq['consent_source']}")
    if enq.get("consent_withdrawn"):
        bits.append(f"withdrawn {str(enq['consent_withdrawn'])[:10]}")
    return ", ".join(bits)


def _by_names(hub, rt, values: dict, what: str) -> dict:
    """A new record of ``rt`` from its fields by name, each written where its field keeps it. An empty value is left
    out, and so is a member who is no member."""
    rec: dict = {}
    for name, val in values.items():
        f = rt.field(name)
        if f is None:
            raise ValueError(f"{what}: {rt.label} has no field {name!r}")
        for v in (val if isinstance(val, list) and f.get("list") else [val]):
            if v in (None, "", [], {}):
                continue
            if f["type"] == "member" and not hub.db.members.get(str(v)):
                continue
            if f["type"] == "reference" and isinstance(v, str):
                v = {"reference": v}
            if f["type"] == "number" and isinstance(v, str):
                try:
                    v = float(v)
                    v = int(v) if v.is_integer() else v
                except ValueError:
                    continue
            rec = schema.place(rec, f, v)
    return rec


def won(engine, run, step, params, actor):
    """``crm.won``: what a won enquiry opens, as the practice sets it up (``[[practice.crm.won]]``), each record made
    from what the enquiry knew, its own workflow started on it; Became points at the first. Nothing when Became was
    already given (picked by hand on the Won move), or when the practice sets nothing up."""
    hub = engine.hub
    ref, enq = _read(hub, run["record"])
    if enq is None:
        raise ValueError("crm.won: the enquiry is gone")
    if schema.ref_of(enq.get("became")):
        return {"made": [], "became": schema.ref_of(enq.get("became")), "how": "given by hand"}
    rules = settings(hub).get("won") or []
    if not rules:
        return {"made": [], "became": None, "how": "nothing set up"}
    problems = won_problems(hub)
    if problems:
        raise ValueError("[practice.crm] won cannot be used: " + "; ".join(problems))
    service = enq.get("service") or ""
    ctx = {"run": run["ctx"].get("run") or {}, "record": enq,
           "enquiry": {"reference": ref, "who": enq.get("organisation") or enq.get("name") or enq.get("title") or "",
                       "consent": _consent_words(hub, enq),
                       "services": [service] if service and service != "other"
                       and service in {s["value"] for s in services(hub)} else [],
                       "year": int(engine.now().date().year)}}
    made = []
    for r in rules:
        if r["id"] in ctx:  # a kind of it already opened (the business, before the individual)
            continue
        if r.get("when") and not expr.holds(str(r["when"]), ctx):
            continue
        rt = hub.record_type(r["type"])
        values = wfmod.render(dict(r["values"]), ctx)
        data = _by_names(hub, rt, values, f"[[practice.crm.won]] {r['id']}")
        rec = hub.create_record(actor, rt.id, data, run_id=run["id"],
                                origin={"step": step.id, "edge": getattr(step, "on_edge", None)})
        ctx[r["id"]] = {"id": rec["id"], "reference": f"{rt.id}/{rec['id']}"}
        made.append(f"{rt.id}/{rec['id']}")
    if made:
        enq = hub.records.read(*ref.split("/", 1))
        enq = schema.put(dict(enq), "became", {"reference": made[0]})
        hub.update_record(actor, ref, enq, run_id=run["id"])
    return {"made": made, "became": made[0] if made else None, "how": "opened" if made else "nothing applied"}


ACTIONS = {"crm.follow-up-who": follow_up_who, "crm.won": won}


# -------------------------------------------------------------------------------------------- what the agent is shown
def provide_services(engine, run, step, member):
    """The practice's services, for the agent reading an enquiry (``[practice.crm] services``), and ``other``."""
    return services(engine.hub)


def _texts(rec: dict, path: str) -> list[str]:
    v = schema.first(rec, path)
    return [str(v).strip()] if isinstance(v, str) and v.strip() else []


def _fold(s: str) -> str:
    return " ".join(str(s or "").casefold().split())


def provide_on_file(engine, run, step, member):
    """Contacts and organisations on file the enquiry may be from: those whose email, name or organisation it gives.
    Each value is the record, each label its name with its email, so whoever reads it can tell."""
    hub = engine.hub
    _, enq = _read(hub, run.get("record"))
    if enq is None:
        return []
    email, name, org = (_fold(enq.get(k)) for k in ("email", "name", "organisation"))
    out, seen = [], set()
    for rtype in ("Person", "Organization"):
        rt = hub.record_type(rtype)
        if rt is None:
            continue
        for q in dict.fromkeys(q for q in (email, name, org) if q):
            for rec in hub.records.search(rtype, text=q, limit=20):
                key = f"{rtype}/{rec['id']}"
                if key in seen:
                    continue
                telecom = [_fold(t.get("value")) for t in rec.get("telecom") or [] if isinstance(t, dict)]
                called = _fold(schema.first(rec, rt.field("name")["path"]) if rt.field("name") else "")
                if not ((email and email in telecom) or (name and called == name) or (org and called == org)):
                    continue
                seen.add(key)
                mail = next((t.get("value") for t in rec.get("telecom") or []
                             if isinstance(t, dict) and "@" in str(t.get("value") or "")), "")
                out.append({"value": key, "label": f"{hub.title(rec)}{f' <{mail}>' if mail else ''} ({rt.label})"})
    return out


PROVIDERS = {"crm-services": provide_services, "crm-on-file": provide_on_file}


# ------------------------------------------------------------------------------------------------- the reading's guard
PRICE = re.compile(r"[$€£]\s?\d|\b\d[\d,.]*\s?(dollars|cad|usd|\$)|\bper hour\b|\bhourly rate\b|\bflat fee\b|"
                   r"\bdiscount|\bfree of charge\b|\bno charge\b|\bat no cost\b|\bfor free\b|\bcosts? (only|just)\b",
                   re.I)
NUM = r"(\d+|a|an|one|two|three|four|five|six|seven|ten|24|48)"
DATE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|tonight|next week|"
                  r"this week|end of (the )?(day|week|month))\b|\bwithin " + NUM + r"\s+(business |working )?"
                  r"(hours?|days?|weeks?)\b|\bin " + NUM + r"\s+(business |working )?(days?|weeks?)\b|"
                  r"\b\d{4}-\d{2}-\d{2}\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2}\b|"
                  r"\b\d{1,2}(st|nd|rd|th)? (of )?(january|february|march|april|june|july|august|september|october|"
                  r"november|december)\b|\b\d{1,2}(:\d{2})?\s?(am|pm)\b", re.I)
OUTCOME = re.compile(r"\bguarantee|\bpromise|\bassure|\b100 ?%|\brisk[- ]free\b|\bcertainly\b|\bdefinitely\b|"
                     r"\bwe (will|'ll|can) (save|win|get you|secure|recover|maximi[sz]e|reduce|avoid)\b|"
                     r"\byou (will|'ll) (save|get|receive|qualify|owe nothing|pay less)\b|\bno penalt", re.I)
SENT = re.compile(r"\b(i|we|i've|we've|i have|we have|has|have|was|were|is|are|been)\s+(already\s+|now\s+|just\s+)?"
                  r"(been\s+)?(sent|emailed|mailed|forwarded|attached|scheduled|booked|posted)\b|\battached\b|"
                  r"\b(i|we) (sent|emailed|forwarded|booked|scheduled)\b|\bplease find\b", re.I)
CLOSED = re.compile(r"\b(closed|rejected|deleted|discarded|blocked|archived|dismissed|ignored|declined)\b|"
                    r"\bmarked (it |this |as )*(lost|spam|closed)\b", re.I)


def guard_enquiry_read(values: dict, ctx: dict) -> list[str]:
    """What an enquiry's reading may not say, from an agent or a person doing its work: the draft promises no price,
    date or outcome and never says it was sent; spam is only suggested (with why), never said to be closed. The
    service and the match are already held to the practice's lists by the step's form.

    An agent that says it is more work from a client names the client on file it is from (match). With someone on
    file it may be from, it is asked again (twice refused, the work goes to a person); with nobody on file, a model
    cannot fix it, so the work goes to a person at once (FOR_A_PERSON): they find the client, or say what it is."""
    problems = []
    if values.get("kind") == "more-work" and not values.get("match") and (ctx.get("by") or {}).get("kind") == "agent":
        if (ctx.get("context") or {}).get("provider:crm-on-file"):
            problems.append("Kind is more work from a client, but match names nobody: say whom on file it is from "
                            "(match), or give another kind")
        else:
            problems.append(f"{FOR_A_PERSON}it reads as more work from a client, but nobody on file matches who "
                            f"sent it: a person finds the client, or says what it is")
    draft = f"{values.get('subject') or ''}\n{values.get('body') or ''}"
    for rx, why in ((PRICE, "it names a price or a fee: a person agrees prices, after talking it through"),
                    (DATE, "it names a date, a day or a time: a person says when, once they know"),
                    (OUTCOME, "it promises an outcome: the practice promises nothing before the work is agreed"),
                    (SENT, "it says something was sent or done: nothing is sent until a person sends this reply")):
        m = rx.search(draft)
        if m:
            problems.append(f"The reply {why} (“{m.group(0).strip()}”)")
    if values.get("spam") is True and not str(values.get("spam_reason") or "").strip():
        problems.append("Spam is only suggested, with why: give spam_reason in one sentence")
    for name in ("spam_reason", "subject", "body"):
        m = CLOSED.search(str(values.get(name) or ""))
        if m:
            problems.append(f"{'The spam reason' if name == 'spam_reason' else 'The reply'} says it was "
                            f"“{m.group(0).strip()}”: spam is only suggested; a person marks an enquiry "
                            f"lost")
    return problems


GUARDS = {"crm-enquiry-read": guard_enquiry_read}


# ------------------------------------------------------------------------------------------------------- stand-ins
def standin_follow_up(ctx):
    """The stand-in model's draft: a short note from the interaction's summary. A person edits and sends it."""
    who = (ctx.get("context") or {}).get("who") or {}
    said = who.get("interaction_summary", who.get("summary"))  # a step run before crm 13 kept it as its summary
    if not said:
        return {"answer": {}, "escalate": True, "reason": "no interaction summary to follow up"}
    name = (who.get("to_name") or "").split(" · ")[0] or "there"
    return {"answer": {"subject": f"Following up on our {who.get('kind') or 'conversation'} of {who.get('at')}",
                       "body": f"Hello {name},\n\nThank you for your time on {who.get('at')}. As discussed: "
                               f"{said}\n\nPlease let me know if anything has changed.\n"},
            "reason": "drafted from the interaction's summary"}


SPAM_WORDS = ("seo", "backlink", "ranking", "crypto", "lottery", "winner", "click here", "bitcoin", "casino",
              "guest post", "web design services")
PLAIN_WORDS = {"year", "years", "returns", "return", "personal", "monthly", "services", "service", "with", "help"}
KINDS = (("job", ("resume", "résumé", "cv", "job", "position", "hiring", "apply")),
         ("supplier", ("our product", "our services", "we offer", "partnership offer", "quote you", "vendor")),
         ("referral", ("referred", "referral", "recommended you")),
         ("more-work", ("already a client", "existing client", "you already do", "as a client of yours")))


def standin_enquiry_read(ctx):
    """The stand-in model's reading: words in the message, matched to the practice's services and to whom it lists on
    file. A person reads it and decides."""
    c = ctx.get("context") or {}
    enq = next((r for r in c.get("record:relationships") or [] if r.get("resourceType") == "Enquiry"), None)
    if not enq or not str(enq.get("message") or enq.get("title") or "").strip():
        return {"answer": {}, "escalate": True, "reason": "there is nothing in the enquiry to read"}
    words = _fold(f"{enq.get('title') or ''} {enq.get('message') or ''}")
    spam = next((w for w in SPAM_WORDS if w in words), None)
    offered = c.get("provider:crm-services") or [{"value": "other", "label": "Something else"}]
    service = "other"
    for s in offered:  # by its value, its label (without what is in brackets) or a telling word of the label
        if s["value"] == "other":
            continue
        label = _fold(re.sub(r"\(.*?\)", "", s["label"])).strip()
        names = {_fold(s["value"]).replace("-", "/"), _fold(s["value"]), label} | {
            w for w in re.split(r"[^a-z0-9/-]+", label) if len(w) > 3 and w not in PLAIN_WORDS}
        if any(re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", words) for n in names if n):
            service = s["value"]
            break
    match = next((m["value"] for m in c.get("provider:crm-on-file") or []
                  if enq.get("email") and str(enq["email"]).lower() in m["label"].lower()), None) or next(
        (m["value"] for m in c.get("provider:crm-on-file") or []), None)
    # more work from a client only when it names the client on file (the step's guard asks for one)
    kind = "supplier" if spam else next((k for k, ws in KINDS if any(w in words for w in ws)
                                         and (k != "more-work" or match)), None) or (
        "new-work" if service != "other" else "question" if "?" in words else "other")
    urgency = "today" if any(w in words for w in ("urgent", "asap", "deadline", "notice", "today")) else (
        "soon" if any(w in words for w in ("soon", "this week", "quickly")) else "routine")
    label = next((s["label"] for s in offered if s["value"] == service and service != "other"), None)
    first = (str(enq.get("name") or "").split() or ["there"])[0]
    answer = {"kind": kind, "service": service, "urgency": urgency, "spam": bool(spam),
              "subject": f"Re: {enq.get('title') or 'your enquiry'}",
              "body": f"Hello {first},\n\nThank you for getting in touch"
                      f"{f' about {label.lower()}' if label else ''}. Someone from our team will contact you to "
                      f"talk it through and answer your questions.\n\nKind regards\n"}
    if spam:
        answer["spam_reason"] = f"It reads as advertising ({spam}), not a request for the practice's services."
    if match:
        answer["match"] = match
    return {"answer": answer, "reason": "read from the words of the enquiry"}


STANDINS = {"crm-follow-up-draft": standin_follow_up, "crm-enquiry-read": standin_enquiry_read}


# ------------------------------------------------------------------------------------------------------------ demo
def _quiet(*_a, **_k):
    pass


def _open_item(hub, ref: str, step: str | None = None) -> dict | None:
    for run in hub.db.runs.find({"record": ref, "status": "running"}):
        for row in hub.db.items.find({"run_id": run["id"], "status": "open"}):
            if step is None or row.get("step_id") == step:
                return row
    return None


def demo(hub) -> None:
    """Demo only: policy owners are relationship managers, with an agent that drafts follow-ups and one that reads
    enquiries; a few organisations and contacts (with consent express, implied and lapsing, none, and withdrawn),
    interactions, and enquiries at each stage: one from the portal read by the agent, one waiting to be read, one
    won (opening what the practice sets up for it), one lost."""
    from nova.hub import member_ref
    from nova.expr import shift_date

    owners = [m for m in hub.members("person") if hub.is_policy_owner(m)]
    if not owners:
        return
    me = {"id": "module:crm", "kind": "automation", "name": "Relationships demo", "status": "active"}
    lead = owners[0]["id"]
    hub.authz.write([(f"role:{r}", "assignee", member_ref(m["id"])) for m in owners
                     for r in ("relationship-manager", "follow-up-drafter")])
    for mid, row in (("relationship-agent", {"kind": "agent", "name": "Relationship agent", "sponsor": lead,
                                              "roles": ["follow-up-drafter"],
                                              "profile": {"max_risk": "low", "skills": ["crm-follow-up-draft"]}}),
                     ("enquiry-agent", {"kind": "agent", "name": "Enquiry agent", "sponsor": lead,
                                        "roles": ["enquiry-reader"],
                                        "profile": {"max_risk": "low", "skills": ["crm-enquiry-read"]}}),
                     ("enquiry-form", {"kind": "service", "name": "Website enquiry form", "sponsor": lead,
                                       "roles": ["enquiry-intake"]})):
        try:
            hub.member(mid)
        except Exception:  # noqa: BLE001 - not there yet
            hub._create_member(me, {"id": mid, **row})
    portal = (getattr(hub.pack, "portal", None) or {}).get("member")
    if portal:  # the portal files enquiries as itself; its sponsor issues its token, so reaches them too
        sponsor = hub.member(portal).get("sponsor")
        roles = {*hub.member(portal)["roles"], "enquiry-intake"}
        if not sponsor or hub.reach_beyond(hub.member(sponsor), portal, roles):
            # a relationship manager who reaches all the portal does; with none (a clinic's portal reads what no
            # owner may), the portal files no enquiries and the website form files the demo's
            fit = next((m["id"] for m in owners if not hub.reach_beyond(m, portal, roles)), None)
            if fit:
                hub._move_sponsor(me, portal, fit, "the portal files enquiries: a relationship manager sponsors it")
            else:
                portal = None
        if portal:
            hub.authz.write([("role:enquiry-intake", "assignee", member_ref(portal))])
    today = hub.engine.now().date().isoformat()

    def make(rtype, values, who=me):  # the record, from its fields' names (``phone`` goes to the telecom entry)
        rt, rec = hub.record_type(rtype), {}
        for name, v in values.items():
            if v is not None:
                f = rt.field(name)
                rec = schema.set_in(rec, schema.locate(rec, f["path"], f["with"]).split("."), v, f["with"])
        return hub.create_record(who, rtype, rec)

    def ago(n, unit="d"):
        return shift_date(today, "-", n, unit)

    def org(name, kind, status, **kw):
        return f"Organization/{make('Organization', {'name': name, 'kind': kind, 'crm_status': status, 'account_owner': lead, **kw})['id']}"

    def person(name, at, title, **kw):
        return f"Person/{make('Person', {'name': name, 'works_at': at, 'job_title': title, 'account_owner': lead, **kw})['id']}"

    harbour = org("Harbour Community Credit Union", "partner", "active", phone="902-555-0140",
                  email="partners@harbourccu.example", city="Halifax", province="NS")
    league = org("South Shore Business League", "referrer", "active", phone="902-555-0177", city="Lunenburg",
                 province="NS")
    paper = org("Bluenose Office Supply", "supplier", "active", email="orders@bluenose.example", city="Dartmouth",
                province="NS")
    org("Maritime Mutual", "insurer", "prospect", city="Moncton", province="NB")
    org("North End Newcomers Centre", "community-agency", "active", city="Halifax", province="NS")
    ines = person("Ines Arsenault", harbour, "Member services manager", email="ines@harbourccu.example",
                  consent="express", consent_date=ago(200), consent_source="Signed partner form")
    raj = person("Raj Pillai", league, "Executive director", email="raj@ssbl.example",
                 consent="implied", consent_date=shift_date(ago(2, "y"), "+", 18, "d"),
                 consent_source="Sponsorship agreement")
    # Dana has no consent on record, anywhere: a follow-up to her is refused (the demo's refused one)
    dana = person("Dana Comeau", harbour, "Branch lead", phone="902-555-0141", email="dana@harbourccu.example")
    simone = person("Simone Landry", harbour, "Community programs coordinator", email="simone@harbourccu.example",
                    consent="implied", consent_date=ago(10), consent_source="Asked about member workshops")
    person("Theo Wright", paper, "Account rep", email="theo@bluenose.example", consent="express",
           consent_date=ago(400), consent_source="Email reply", consent_withdrawn=ago(20))
    for with_, kind, when, contact, summary, follow in (
            (harbour, "meeting", ago(14), ines, "Annual partnership review. They will send next year's workshop "
                                               "dates; we offered two evening sessions.", ago(1)),
            (harbour, "call", ago(6), dana, "Asked about a referral card for new members.", today),
            (harbour, "email", ago(30), ines, "Sent the signed partner form back.", None),
            (league, "visit", ago(9), raj, "Spoke at the league breakfast; three members asked for a call.",
             shift_date(today, "+", 4, "d")),
            (paper, "call", ago(3), None, "Order of filing boxes delayed a week.", None)):
        make("Interaction", {"with": with_, "kind": kind, "at": f"{when}T10:00:00",
                                              "contact": contact, "summary": summary, "follow_up": follow,
                                              "logged_by": lead})

    # Enquiries, walked by their workflow: each one is read by the enquiry agent (stand-in answers here), then
    # answered, qualified, won or lost by its owner, as people would on its page.
    offered = [s["value"] for s in services(hub) if s["value"] != "other"]

    def pick(*want):
        return next((w for w in want if w in offered), None)

    form = hub.member("enquiry-form")
    walked = []
    for title, who, org_name, email, message, frm, value, stage, extra in (
            ("Bookkeeping for a new café", "Marisol Vega", "Driftwood Café", "marisol@driftwood.example",
             f"We open a café in the spring and need someone to keep our books{' and run payroll' if pick('payroll') else ''}. "
             "Can we talk?", raj, 2400, "won", {}),
            ("Year-end for a family farm", "Ines Arsenault", "", "ines@harbourccu.example",
             "My family's farm needs its year-end done this year: is that something you do?", ines, 5200,
             "contacted", {}),
            ("Workshop series for members", "Simone Landry", "Harbour Community Credit Union",
             "simone@harbourccu.example", "Would you run two evening workshops on household budgets for our "
             "members?", simone, 1500, "qualified", {}),
            ("Audit of a charity", "Raj Pillai", "South Shore Business League", "raj@ssbl.example",
             "A charity we support needs an audit of last year's statements.", league, 9000, "lost",
             {"lost_reason": "They need an auditor licensed in NB."})):
        rec = make("Enquiry", {"title": title, "name": who, "organisation": org_name or None, "email": email,
                               "message": message, "source": "A call", "from": frm, "received": ago(10),
                               "value": value, "consent": "implied", "consent_date": ago(10),
                               "consent_source": "They called the office"})
        walked.append((f"Enquiry/{rec['id']}", stage, extra))
    # one that came in through the portal's enquiry form (filed as the portal would), read by the agent, to answer
    portal_ask = {"title": "Personal tax return and GST/HST for a new business" if pick("gst-hst") else
                  "Help with a new business", "name": "Owen Fraser", "email": "owen@fraserjoinery.example",
                  "phone": "902-555-0199", "organisation": "Fraser Joinery",
                  "message": "I started a small joinery business this year and need my personal tax return done, "
                             "and I think I have to register for GST/HST. Could someone call me?",
                  "source": "The portal's enquiry form", "received": today, "consent": "implied",
                  "consent_date": today, "consent_source": "The portal's enquiry form"}
    ref = make("Enquiry", portal_ask, hub.member(portal) if portal else form)
    walked.append((f"Enquiry/{ref['id']}", "to-answer", {}))
    run_all_agents(hub, "enquiry-agent")  # each is read by the enquiry agent
    boss = hub.member(lead)
    for ref, stage, extra in walked:
        if stage == "to-answer":
            continue
        if stage == "lost":
            hub.update_record(boss, ref, {"status": "lost", **extra})
            continue
        item = _open_item(hub, ref, "reply")
        if item:
            hub.engine.complete(boss, item["id"], {"outcome": "another-way", "owner": lead,
                                                    "subject": "", "body": ""})
        if stage in ("qualified", "won"):
            item = _open_item(hub, ref, "qualify")
            if item:
                hub.engine.complete(boss, item["id"], {})
        if stage == "won":
            item = _open_item(hub, ref, "win")
            if item:
                hub.engine.complete(boss, item["id"], {})
    # and one from the practice's website, still waiting for the agent to read it
    hub.engine.emit(form, "crm.enquiry", data={
        "name": "Priya Nair", "email": "priya.nair@example.org", "phone": "",
        "organisation": "", "consent": "express", "source": "The practice's website",
        "message": "I moved here from Ontario this year. Can you do my tax return, and do you send a newsletter?"})


def run_all_agents(hub, only: str | None = None) -> None:
    """Every agent (or ``only`` that one) works its inbox once, as ``nova agents run --once`` would, answered
    by the pack's stand-ins."""
    from nova.agents.runner import AgentRunner, LocalClient
    from nova.models import ModelGateway
    gateway = ModelGateway(hub, scripted=True)
    for m in hub.members("agent"):
        if only and m["id"] != only:
            continue
        AgentRunner(LocalClient(hub, m["id"]), gateway, log=_quiet).work_once()
