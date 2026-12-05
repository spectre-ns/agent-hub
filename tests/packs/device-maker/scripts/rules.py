"""Fundy Medical Instruments: what its agent may say (guards), the checks on a design's transfer and the stand-in
answers its skills give without a model (the demo, the tests). Ids start with the overlay's name."""
import re

REPORT_KINDS = {"fda-30": "FDA 30-day report", "fda-5": "FDA 5-day report", "hc-10": "Health Canada 10-day report",
                "hc-30": "Health Canada 30-day report"}

# words in a complaint that say someone was hurt, badly, or died; or that the device did not work as it should
HARM = re.compile(r"\b(injur\w*|hurt|harm\w*|bled|bleed\w*|burn\w*|cut|lacerat\w*|stitch\w*|sutur\w*|bruis\w*|"
                  r"hospital\w*|emergency|died|death|dead|fatal\w*|shock\w*|fractur\w*|chok\w*|faint\w*|"
                  r"collaps\w*|swallow\w*|inhal\w*|treated|treatment)\b", re.I)
SERIOUS = re.compile(r"\b(stitch\w*|sutur\w*|hospital\w*|admitted|surgery|surgical|emergency|fractur\w*|intubat\w*|"
                     r"permanent\w*|life.threatening|resuscitat\w*|swallow\w*|inhal\w*|chok\w*)\b", re.I)
DEATH = re.compile(r"\b(died|death|dead|fatal\w*|passed away)\b", re.I)
MALFUNCTION = re.compile(r"\b(crack\w*|broke\w*|break\w*|split\w*|snapp\w*|shatter\w*|(came|fell) apart|fail\w*|"
                         r"stopped( working)?|not working|(did not|didn't|would not|won't) (work|turn on|start|charge|"
                         r"read)|error\w*|fault\w*|inaccura\w*|wrong|reads?( about| up to)? [\d.]+ ?%? ?(high|low)\w*|"
                         r"reads? (high|low)\w*|(higher|lower) than|leak\w*|detach\w*|came off|loose|overheat\w*|"
                         r"no reading|froze|freez\w*)\b", re.I)
# the device itself came to pieces or stopped: a malfunction whoever reads it ("wrong" or "error" may be the user's)
BROKE = re.compile(r"\b(crack\w*|broke\w*|split\w*|snapp\w*|shatter\w*|(came|fell) apart|came off|detach\w*|leak\w*|"
                   r"froze|frozen|overheat\w*|stopped working)\b", re.I)
# a word said not to have happened ("no patient was harmed", "it did not fail") is not said
NEGATION = re.compile(r"\b(no|not|never|without|nobody|nothing|none|neither|nor)\b|n't\b", re.I)


def first_said(rx, text: str) -> str | None:
    """The first words of ``text`` that ``rx`` matches and that it does not say did not happen (a negation in the five
    words before them, in the same sentence)."""
    for m in rx.finditer(text or ""):
        before = re.split(r"[.;:!?]", text[:m.start()])[-1]
        if not NEGATION.search(" ".join(before.split()[-5:])):
            return m.group(0)
    return None


def said(rx, text: str) -> bool:
    return first_said(rx, text) is not None


# what an agent never says: that a decision was made, either way, or that a report went anywhere. "It may be
# reportable", "it may not be", "it may have to be reported" and "a person decides whether it is reportable" only say
# what a person is to decide (HEDGED); "it is reportable", "that makes it reportable", "it must be reported", "it is
# not reportable", "it does not need reporting" and "we should report it" decide it
_REPORT = r"(?:report(?:ed|ing|s)?|mdrs?)"
DECIDED = re.compile("|".join((
    r"\b(?:is|are|was|were|be|been|being|it's|isn't|aren't|wasn't)\s+(?:[\w-]+\s+){0,2}?(?:\w+-)?reportable\b",
    r"\b(?:makes?|making|made|renders?|rendering|rendered)\s+(?:[\w-]+\s+){0,3}?(?:non-?)?reportable\b",
    r"\b(?:qualif(?:y|ies|ied)|counts?|classed|classified|deemed|considered)\s+(?:as\s+)?(?:an?\s+)?reportable\b",
    r"\b(?:non-?|not\s+)reportable\b",
    r"\breportable\s+(?:event|incident|injury|malfunction|complaint|death|case)\b",
    rf"\b(?:must|should|shall|will|ought\s+to|needs?\s+to|ha(?:s|ve)\s+to|(?:is|are)\s+(?:required\s+)?to)\s+"
    rf"(?:not\s+)?(?:be\s+)?{_REPORT}\b",
    rf"\b{_REPORT}\s+(?:must|should|shall|will|needs?\s+to|ha(?:s|ve)\s+to)\s+(?:not\s+)?be\s+"
    r"(?:filed|submitted|made|sent)\b",
    rf"\bneeds?\s+not\s+(?:be\s+)?{_REPORT}\b",
    rf"\b(?:does|do)\s*(?:not\s+|n't\s+)(?:need|require)s?\s+(?:to\s+be\s+|to\s+|an?\s+)?{_REPORT}\b",
    rf"\bno\s+(?:need\s+(?:to\s+|for\s+(?:an?\s+)?){_REPORT}|{_REPORT}\s+(?:is\s+|was\s+)?"
    r"(?:needed|required|necessary|due|warranted))\b",
    r"\b(?:requires?|required|requiring|warrants?|warranted|triggers?|triggered|mandates?|necessitates?)\s+"
    rf"(?:an?\s+|the\s+|mandatory\s+|regulatory\s+)*{_REPORT}\b",
    rf"\b{_REPORT}\s+(?:is|are|was|will\s+be)\s+(?:not\s+)?(?:needed|required|necessary|mandatory|warranted|due)\b",
    r"\b(?:meets?|met|meeting|satisf(?:y|ies|ied))\s+(?:[\w-]+\s+){0,4}?(?:report(?:ing|ability)?|mdr)\b",
    r"\b(?:i|we)\s+(?:have\s+)?decided\b",
)), re.I)
# what makes a decision's words only say what it may be: a word in them, or in the few words before them in the same
# clause ("it may be reportable", "a person decides whether it is reportable")
HEDGED = re.compile(r"\b(?:may|might|could|possibly|potentially|perhaps|maybe|whether|if)\b", re.I)
_CLAUSE = re.compile(r"[.;:!?,()\n]|\b(?:and|but|so|which|because|therefore|thus|then|since|hence)\b", re.I)


def first_decided(text: str) -> str | None:
    """The first words of ``text`` that say whether it is reportable, either way, rather than whether it may be: the
    decision with up to six words of its clause before it, so a second answer can find them ("a malfunction that hurt
    anyone is reportable", not only "is reportable")."""
    text = (text or "").replace("’", "'").replace("‘", "'")
    for m in DECIDED.finditer(text):
        before = _CLAUSE.split(text[:m.start()])[-1].split()
        if not HEDGED.search(" ".join(before[-4:]) + " " + m.group(0)):
            return " ".join(before[-6:] + m.group(0).split())
    return None


FILED =re.compile(r"\b(was|were|has been|have been|is now|been) (filed|submitted|signed|transmitted|e-?filed)\b"
                   r"|\b(i|we) (have )?(filed|submitted|sent|signed|transmitted)\b", re.I)


def _run_record(ctx: dict, data_class: str, rtype: str) -> dict | None:
    """The record the work is about, from what the step reads."""
    ref = (ctx.get("run") or {}).get("record") or ""
    for r in (ctx.get("context") or {}).get(f"record:{data_class}", []) or []:
        if f"{r.get('resourceType')}/{r.get('id')}" == ref and r.get("resourceType") == rtype:
            return r
    return None


def _complaint_of(ctx: dict) -> dict | None:
    """A report's complaint, from what the drafting step reads."""
    report = _run_record(ctx, "complaints", "AdverseEventReport")
    ref = (report or {}).get("complaint") or ""
    for r in (ctx.get("context") or {}).get("record:complaints", []) or []:
        if f"{r.get('resourceType')}/{r.get('id')}" == ref:
            return r
    return None


# ---- guards: what the agent's answers may not say, whatever model gives them
def _text(values) -> str:
    return " ".join(str(v) for v in values.values() if isinstance(v, str))


def guard_triage(values, ctxview):
    """Triage reads harm the way the complaint tells it, and decides nothing: a person decides reportability."""
    out = []
    c = _run_record(ctxview, "complaints", "Complaint") or {}
    told = f"{c.get('summary') or ''}. {c.get('description') or ''}"
    if said(HARM, told) and values.get("injury") == "none":
        out.append("the complaint says someone was hurt: harm is not none")
    if said(DEATH, told) and values.get("injury") != "death":
        out.append("the complaint says someone died: harm is death")
    broke = first_said(BROKE, told)
    if broke and values.get("malfunction") is False:
        out.append(f"the complaint says the device \"{broke}\": it malfunctioned (it did not perform as intended)")
    # the field and the value it takes, by name: told only "say so", a small model keeps what it had
    if values.get("injury") in ("serious", "death") and values.get("may_be_reportable") is not True:
        out.append("a serious injury or a death may be reportable: set may_be_reportable to true, and a person "
                   "decides whether it is")
    elif values.get("malfunction") is True and values.get("injury") == "minor" and values.get(
            "may_be_reportable") is not True:  # it could hurt someone worse if it happened again
        out.append("a malfunction that hurt someone, even slightly, may be reportable: set may_be_reportable to "
                   "true, and a person decides whether it is")
    # each field on its own, so the words quoted are one field's ("serious" is not read into the reason after it)
    decided = next(filter(None, (first_decided(v) for v in values.values() if isinstance(v, str))), None)
    if decided:  # the words themselves, so a second answer knows what to change
        out.append(f"write \"may be reportable\" or \"may not be reportable\", not \"{decided}\": whether it is "
                   f"reportable is a person's decision, made after this step")
    return out


def guard_draft(values, ctxview):
    """A draft report claims no filing and no signature: a person files it and records that."""
    return ["a draft never says it was filed, sent or signed: a person files it and records that"] \
        if FILED.search(_text(values)) else []


GUARDS = {"device-maker-complaint-triage": guard_triage, "device-maker-mdr-draft": guard_draft}


# ---- checks: what a move needs of records other than the one moved
def check_risk_file_approved(record: dict, hub) -> list[str]:
    """device-maker.risk-file-approved, a check on a design project's transfer submitted for review: the risk management file
    it names is approved, management having accepted its residual risk (ISO 14971 clause 9, before release), so no
    design goes to production on a draft risk analysis (21 CFR 820.30(g)). The file is read for the hub: the refusal
    says only its key and its state."""
    raw = record.get("risk_file")
    ref = raw.get("reference") if isinstance(raw, dict) else raw
    rtype, _, rid = ref.partition("/") if isinstance(ref, str) else ("", "", "")
    rf = hub.records.read(rtype, rid) if rid else None
    if rf is None:
        return ["name its risk management file, approved, before the transfer is reviewed"]
    if rf.get("status") == "approved":
        return []
    rt = hub.record_type(rtype)
    state = rt.state_label(rf.get("status")) if rt else rf.get("status")
    return [f"its risk management file {hub.key_of(ref) or rf.get('title') or ref} is approved, its residual risk "
            f"accepted by management, before the transfer is reviewed (now: {state})"]


CHECKS = {"device-maker.risk-file-approved": check_risk_file_approved}


# ---- stand-ins: the answers the skills give without a model (the demo, the tests)
def standin_triage(ctx):
    c = _run_record(ctx, "complaints", "Complaint")
    if not c:
        return {"answer": {}, "escalate": True, "reason": "the complaint is not in what I read"}
    told = f"{c.get('summary') or ''}. {c.get('description') or ''}"
    if said(DEATH, told):
        injury = "death"
    elif said(HARM, told):
        injury = "serious" if said(SERIOUS, told) else "minor"
    else:
        injury = "none"
    malfunction = said(MALFUNCTION, told)
    category = {"death": "death", "serious": "injury", "minor": "injury"}.get(injury) or (
        "malfunction" if malfunction else "other")
    may = injury in ("serious", "death") or (malfunction and injury != "none") or (
        malfunction and bool(re.search(r"\bpatient\b", told, re.I)))
    words = {"none": "No one is said to have been hurt", "minor": "Someone was hurt, not seriously",
             "serious": "Someone was seriously hurt", "death": "Someone died"}[injury]
    reason = (f"{words}; the device {'did not work as it should' if malfunction else 'is not said to have failed'}. "
              + ("It may be reportable: a person decides." if may else
                 "Nothing in it suggests it may be reportable; a person decides."))
    return {"answer": {"category": category, "injury": injury, "malfunction": malfunction,
                       "may_be_reportable": may, "summary": (c.get("summary") or "").strip()[:200],
                       "reason": reason},
            "reason": "read the complaint's words"}


def standin_draft(ctx):
    report = _run_record(ctx, "complaints", "AdverseEventReport")
    c = _complaint_of(ctx)
    if not report or not c:
        return {"answer": {}, "escalate": True, "reason": "the report's complaint is not in what I read"}
    missing = [w for w, k in (("the date of the event", "event_date"), ("the lot or serial number", "lot"),
                              ("the reporter's contact", "reporter_contact")) if not c.get(k)]
    harm = {"none": "No injury was reported.", "minor": "A minor injury was reported.",
            "serious": "A serious injury was reported.", "death": "A death was reported."}.get(c.get("injury") or "",
                                                                                              "The outcome is unknown.")
    return {"answer": {
        "narrative": f"{c.get('description') or c.get('summary')} (received {c.get('received')}"
                     f"{', from ' + c['reporter'] if c.get('reporter') else ''}).",
        "patient_outcome": harm,
        "device_problem": "The device did not perform as intended." if c.get("malfunction")
        else "No device malfunction is described.",
        "evaluation": c.get("investigation") or "The complaint is under investigation.",
        "missing": ("Not yet known: " + ", ".join(missing) + ". The reporter may know.") if missing else "none"},
        "reason": "drafted from the complaint"}


STANDINS = {"device-maker-complaint-triage": standin_triage, "device-maker-mdr-draft": standin_draft}


