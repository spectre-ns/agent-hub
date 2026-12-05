"""Fundy Medical Instruments: a small medical device maker's quality system (fictional). What its agent may say, the
stand-in answers its skills give without a model, and the demo: a device on the market and one in design, their
documents, parts, risk file, complaints, equipment and lots, each where that work would have it."""
import re

# The demo makes the modules' records itself, as a device maker keeps them: their own demos (a clinic's supply room,
# a wound care kit, a clinic handbook) are not run beside it. The wiki is not built on: a company on this pack that runs
# it (an overlay's choice) gets the company's pages.
DEMO_REPLACES = ["dms", "qms", "inventory", "plm", "wiki", "wiki-sop"]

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


def summarize(rec):
    t = rec.get("resourceType")
    if t == "Complaint":
        return f"{rec.get('summary')} ({rec.get('status')})"
    if t == "AdverseEventReport":  # its type has no title: it is named here, in words
        kind = REPORT_KINDS.get(rec.get("kind") or "", "Adverse event report")
        return f"{kind}, due {rec['due']}" if rec.get("due") else kind
    if t == "DeviceHistoryRecord":
        return f"lot {rec.get('lot')}, {rec.get('quantity')} built {rec.get('built_on')} ({rec.get('status')})"
    return None  # the core names the rest from their types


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


GUARDS = {"complaint-triage": guard_triage, "mdr-draft": guard_draft}


# ---- checks: what a move needs of records other than the one moved
def check_risk_file_approved(record: dict, hub) -> list[str]:
    """md.risk-file-approved, a check on a design project's transfer submitted for review: the risk management file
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


CHECKS = {"md.risk-file-approved": check_risk_file_approved}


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


STANDINS = {"complaint-triage": standin_triage, "mdr-draft": standin_draft}


# ---- the demo
IMPORTER = {"id": "import:device-maker", "kind": "automation", "name": "Import from the old quality system",
            "status": "active"}


def _quiet(*_):
    pass


def _agents_work(hub):
    """Every agent works its inbox, as `nova agents run` does: with the model its profile names (the hub's
    default when it was added), through the hub's own gateway, so what a demo shows an agent wrote is what the model
    wrote. An answer the pack's guards refuse is asked again, then goes to a person, as the runner does; a model that
    fails or is unsure leaves the work with a person too, and the demo goes on around it. Only where the hub's default
    is the stand-in (tests, an install without a model) does every agent answer from the pack's stand-ins."""
    from nova.agents.runner import run_all_local
    from nova.models import ModelGateway, default_model
    scripted = default_model().partition("/")[0] == "standin"
    run_all_local(hub, ModelGateway(hub, scripted=True) if scripted else hub.models, log=_quiet)


def _status(hub, ref: str) -> str | None:
    rtype, _, rid = ref.partition("/")
    return (hub.records.read(rtype, rid) or {}).get("status")


def _ref(rtype, rec) -> str:
    return f"{rtype}/{rec['id']}"


def _open_item(hub, ref: str, step: str | None = None) -> dict | None:
    """The open work item on a record's run (at one step, if given)."""
    for run in hub.db.runs.find({"record": ref, "status": "running"}):
        for row in hub.db.items.find({"run_id": run["id"], "status": "open"}):
            if step is None or row.get("step_id") == step:
                return row
    return None


def _decide(hub, who: str, ref: str, step: str, outcome: str, comment: str = ""):
    item = _open_item(hub, ref, step)
    if item:
        hub.engine.decide(hub.member(who), item["id"], outcome, comment)


def _complete(hub, who: str, ref: str, step: str, output: dict):
    """A person's task done: the work it sets going goes to everyone who holds its role."""
    item = _open_item(hub, ref, step)
    if item:
        hub.engine.complete(hub.member(who), item["id"], output)


def _today(hub) -> str:
    return hub.engine.now().date().isoformat()


def _days(hub, n: int) -> str:
    from datetime import timedelta
    return (hub.engine.now().date() + timedelta(days=n)).isoformat()


def _years_on(day: str, n: int) -> str:
    """``day`` n years on (back, when n is negative), as a workflow's ``+ 1y`` counts it: dms sets a document's next
    review a year after the day it comes into force."""
    from nova.expr import shift_date
    return shift_date(day, "+" if n >= 0 else "-", abs(n), "y")


# who must read each of the demo's documents (dms: each revision in force asks them, a training record each), and who
# owns each: a document author, so its revision and its periodic review go to them by name (dms gives the work of a
# document whose owner may not write it to every author). June owns the SL-100's design and production documents, as
# she owns its part and its device record, and the Mini's design inputs; Kayla the complaint procedure. Paul, who leads
# the internal audits, owns none: an auditor does not audit his own work.
READERS = {"assembly": ["production"], "test": ["production"], "complaints": ["complaint-handler", "regulatory-affairs"]}
OWNERS = {"spec": "june", "assembly": "june", "test": "june", "label": "june", "complaints": "kayla",
          "inputs-mini": "june"}
READ = "I have read and understood this document"


def demo(hub):
    me = IMPORTER
    year = int(_today(hub)[:4])

    # controlled documents: the released device's master record, and the new one's design inputs
    docs = {}
    for key, title, number, rev, body in (
            ("spec", "SpiroLite SL-100: device specification", "SPEC-201", 4,
             "## Performance\n\nFlow range 0 to 14 L/s; volume accuracy within 3 % or 50 mL, whichever is greater "
             "(ISO 26782).\n\n## Electrical\n\nIEC 60601-1, battery powered."),
            ("assembly", "SpiroLite SL-100: assembly procedure", "WI-210", 3,
             "1. Fit the flow sensor to the main board.\n2. Close the housing; torque the four screws to 0.4 N m.\n"
             "3. Label with the UDI for the lot."),
            ("test", "SpiroLite SL-100: final test procedure", "TP-220", 2,
             "Each unit: volume accuracy at 1, 3 and 7 L on the flow calibrator; display check; battery check."),
            ("label", "SpiroLite SL-100: label and instructions for use", "LBL-230", 5,
             "Single patient use mouthpiece; inspect before each use; do not use a cracked mouthpiece."),
            ("complaints", "Complaint handling", "SOP-110", 3,
             "Every complaint is entered the day it is received, read, decided for reporting by regulatory affairs, "
             "investigated, and closed by quality. The record says what the complainant was told."),
            ("inputs-mini", "SpiroLite Mini SL-200: design inputs", "DI-301", 1,
             "## User needs\n\nA spirometer small enough for a home visit bag.\n\n## Requirements\n\n"
             "- Volume accuracy as SL-100.\n- Weight under 120 g.\n- Wireless link to the clinic's tablet."),
    ):
        # in force since the day the old system approved it, and due for its periodic review a year after
        rec = hub.create_record(me, "Document", {"title": title, "number": number, "revision": rev,
                                                 "status": "released", "keeper": OWNERS[key],
                                                 "effective": f"{year}-01-15",
                                                 "review_by": _years_on(f"{year}-01-15", 1), "body": body,
                                                 **({"trainees": READERS[key]} if key in READERS else {})})
        docs[key] = _ref("Document", rec)
    for key in ("assembly", "test"):  # production read the procedures it builds and tests by (ISO 13485 6.2)
        hub.sign_record(hub.member("ken"), docs[key], READ)

    # its parts: the finished device, built of a sensor, a board and a mouthpiece
    parts = {}
    for code, name, cat, unit, tracking in (("SL-110", "Flow sensor", "component", "each", "lot"),
                                            ("SL-120", "Mouthpiece, single patient", "component", "each", "lot"),
                                            ("SL-130", "Main board", "component", "each", "lot")):
        parts[code] = _ref("Part", hub.create_record(me, "Part", {"code": code, "name": name, "category": cat,
                                                                  "unit": unit, "tracking": tracking,
                                                                  "owner": "ken"}))
    parts["SL-100"] = _ref("Part", hub.create_record(me, "Part", {
        "code": "SL-100", "name": "SpiroLite handheld spirometer", "category": "assembly", "unit": "each",
        "tracking": "lot", "owner": "june", "specs": [docs["spec"]],
        "bom": [{"part": parts["SL-110"], "quantity": 1}, {"part": parts["SL-130"], "quantity": 1},
                {"part": parts["SL-120"], "quantity": 1}]}))
    _supply(hub, parts)

    # the device on the market: imported as released (its design history file is in the old system)
    spiro = _ref("Device", hub.create_record(me, "Device", {
        "name": "SpiroLite", "model_number": "SL-100", "udi_di": "00876500010019", "us_class": "II",
        "us_clearance": "K-DEMO-0201", "ca_class": "II", "ca_licence": "DEMO-104233",
        "intended_use": "Measures lung function (FEV1, FVC) in adults and children over six, in a clinic, by a "
                        "trained health professional.",
        "part": parts["SL-100"], "dmr": [docs["spec"], docs["assembly"], docs["test"], docs["label"]],
        "owner": "june", "design_transferred": True, "status": "released", "released_by": "omar",
        "released_on": f"{year - 2}-03-01"}))

    # its risk file, as it stands: management accepted the residual risk
    risk = _ref("RiskFile", hub.create_record(hub.member("june"), "RiskFile", {
        "title": "SpiroLite SL-100 risk management file", "device": spiro, "opened": f"{year - 3}-05-10",
        "owner": "june", "plan": "Per ISO 14971. Risk = severity x probability (1 to 5 each); 10 or more is not "
                                 "acceptable without a control. Complaints and field data are reviewed quarterly.",
        "hazards": [
            {"hazard": "Cracked mouthpiece", "situation": "Patient blows hard through a damaged mouthpiece",
             "harm": "Cut lip or mouth", "severity": 3, "probability": 4,
             "control": "Inspect before use (LBL-230); mouthpiece wall 1.2 mm", "verified": True,
             "residual_severity": 3, "residual_probability": 2},
            {"hazard": "Volume reads high", "situation": "Drifted sensor overstates FEV1",
             "harm": "Missed diagnosis of obstruction", "severity": 4, "probability": 3,
             "control": "Each unit tested at 1, 3 and 7 L (TP-220); yearly service check", "verified": True,
             "residual_severity": 4, "residual_probability": 1},
            {"hazard": "Battery overheats", "situation": "Charging a damaged battery", "harm": "Burn",
             "severity": 3, "probability": 1}],
        "benefit_risk": "The residual risks are low and the benefit, a spirometry test where there was none, "
                        "outweighs them."}))
    hub.move_record(hub.member("june"), risk, "in-review")
    hub.move_record(hub.member("ruth"), risk, "approved", signature="Residual risk accepted")

    # the device in design: its project walked through planning, its inputs now being written. June has begun its
    # specification (a design output, her draft) and its part (a draft until quality approves it, under the policy)
    june = hub.member("june")
    mini_spec = _ref("Document", hub.create_record(june, "Document", {
        "title": "SpiroLite Mini SL-200: device specification", "number": "SPEC-301", "keeper": "june",
        "body": "## Physical\n\nUnder 120 g with its battery and a mouthpiece fitted: housing 62 g, flow sensor 18 g, "
                "board 14 g, battery 16 g, mouthpiece 8 g (118 g).\n\n## Performance\n\nVolume accuracy as SL-100 "
                "(SPEC-201).\n\n## Link\n\nA wireless link to the clinic's tablet."}))
    mini_part = _ref("Part", hub.create_record(june, "Part", {
        "code": "SL-200", "name": "SpiroLite Mini", "category": "assembly", "unit": "each", "tracking": "lot",
        "owner": "june", "specs": [mini_spec]}))
    mini = _ref("Device", hub.create_record(june, "Device", {
        "name": "SpiroLite Mini", "model_number": "SL-200", "us_class": "II", "ca_class": "II", "owner": "june",
        "part": mini_part,
        "intended_use": "Measures lung function (FEV1, FVC) in adults, at home visits, by a trained health "
                        "professional."}))
    mini_risk = _ref("RiskFile", hub.create_record(hub.member("june"), "RiskFile", {
        "title": "SpiroLite Mini SL-200 risk management file", "device": mini, "opened": _days(hub, -40),
        "owner": "june", "plan": "As SL-100's; the wireless link adds its own hazards."}))
    project = _ref("DesignProject", hub.create_record(hub.member("june"), "DesignProject", {
        "title": "SpiroLite Mini", "device": mini, "lead": "june", "started": _days(hub, -45),
        "plan": "Phases: plan, inputs, outputs, verification, validation, transfer. Each reviewed by an engineer not "
                "on the project (Paul) and, from verification, by quality (Kayla).",
        "risk_file": mini_risk}))
    _agents_work(hub)
    _complete(hub, "june", project, "write-plan", {"summary": "Plan written; risk file opened."})
    _decide(hub, "paul", project, "review-plan", "approve-planning", "The plan covers each phase and its review.")
    hub.update_record(hub.member("june"), project, {"inputs": [docs["inputs-mini"]]})
    reqs = _requirements(hub, project, mini_part, mini_spec)
    _change(hub, reqs["accuracy"], docs)

    # equipment: the flow calibrator falls due in ten days (its calibration is asked for), the torque driver later
    hub.create_record(me, "Equipment", {
        "name": "Flow calibrator", "asset_tag": "FMI-EQ-001", "kind": "3 L calibration syringe",
        "location": "Test bench", "used_for": "TP-220 volume accuracy", "calibration_due": _days(hub, 10),
        "status": "in-service"})
    hub.create_record(me, "Equipment", {
        "name": "Torque driver", "asset_tag": "FMI-EQ-002", "kind": "torque driver, 0.1 to 1 N m",
        "location": "Assembly", "used_for": "WI-210 housing screws", "calibration_due": _days(hub, 200),
        "status": "in-service"})

    # lots built: last month's released, this week's waiting for quality's review
    for lot, built, done in (("SL-2610-001", _days(hub, -30), True), ("SL-2611-002", _days(hub, -2), False)):
        dhr = _ref("DeviceHistoryRecord", hub.create_record(hub.member("ken"), "DeviceHistoryRecord", {
            "device": spiro, "lot": lot, "built_on": built, "quantity": 25, "builder": "ken",
            "documents": [docs["spec"], docs["assembly"], docs["test"], docs["label"]],
            "acceptance": [{"test": "Volume accuracy, 1/3/7 L", "specification": "within 3 % or 50 mL",
                            "result": "25 of 25 within", "equipment": "FMI-EQ-001", "passed": True},
                           {"test": "Display and battery", "specification": "TP-220 3 and 4",
                            "result": "25 of 25", "passed": True}],
            "udi": f"(01)00876500010019(10){lot}", "deviations": "None."}))
        _agents_work(hub)
        _complete(hub, "ken", dhr, "complete", {"summary": f"{lot}: 25 built and tested, no deviations."})
        if done:
            _decide(hub, "kayla", dhr, "release-check", "release", "Record complete; every unit passed.")

    # complaints: a cut lip from a cracked mouthpiece (reportable: decided and its reports opened), and a reading
    # that may be high (triaged, waiting for the decision)
    cut = _ref("Complaint", hub.create_record(me, "Complaint", {
        "summary": "Mouthpiece cracked during a test; patient's lip cut", "device": spiro,
        "received": _days(hub, -4), "source": "clinician", "reporter": "Respiratory therapist, Valley Clinic",
        "lot": "SL-2610-001", "event_date": _days(hub, -5), "patient_involved": True,
        "description": "During a forced exhalation the mouthpiece cracked. The patient's lip was cut and needed "
                       "two stitches at the clinic."}))
    hub.create_record(me, "Complaint", {
        "summary": "FEV1 reads about 5 % higher than the clinic's other spirometer", "device": spiro,
        "received": _days(hub, -1), "source": "customer", "reporter": "Clinic manager, Harbour Lung Clinic",
        "description": "Comparing the two on the same patients, the SpiroLite reads about 5 % higher. No patient "
                       "was harmed; they are checking it."})
    _agents_work(hub)
    if _status(hub, cut) == "reportability":  # triaged; one a model left with a person waits for them
        hub.move_record(hub.member("omar"), cut, "investigation", {
            "us_report": "fda-30", "ca_report": "hc-10",
            "reportability_reason": "The device malfunctioned (the mouthpiece cracked) and contributed to an injury "
                                    "that needed medical intervention (stitches): a serious injury under 803.3 and a "
                                    "serious deterioration in health under the MDR, s. 59."},
                        signature="Reportability decided", assign={"md-complaint/investigate": "kayla"})
        _agents_work(hub)  # the agent drafts both reports
    _contain(hub, cut, parts)
    _audit_and_review(hub, docs)
    _wiki(hub)
    _dated(hub)


def _supply(hub, parts: dict):
    """The mouthpieces' supply chain (inventory, at its regulated level). What was left of the last mouthpiece lot,
    BM-2409, came over from the old system as opening stock (lot SL-2610-001 was built with it). Then Kayla signed the
    regulated policy: from here on each part is approved before it is used (the imported ones were sent for approval
    and Kayla approved them), and stock comes in only on a goods receipt against a placed order, from an approved
    supplier, and waits in inspection until its required tests pass (each measured with equipment in calibration) and
    someone other than its receiver releases it.
    Ken wrote Bay Moulding up for the mouthpieces and Kayla approved it; a flow sensor maker waits for her. Ken's order
    for 500 mouthpieces, approved by Kayla, came in as two lots: BM-2410 tested and released, BM-2411 still in
    inspection (its certificate has not come)."""
    from nova import pdf

    me, ken, kayla = IMPORTER, hub.member("ken"), hub.member("kayla")
    site = hub.create_record(me, "Location", {"name": "Fundy plant", "kind": "site", "structural": True})
    inside = {"within": _ref("Location", site)}
    stores = _ref("Location", hub.create_record(me, "Location", {"name": "Stores", "kind": "room",
                                                                 "purpose": "storage", **inside}))
    hub.create_record(me, "Location", {"name": "Quarantine cage", "kind": "shelf", "purpose": "quarantine", **inside})
    opening = hub.create_record(me, "StockMove", {"kind": "receive", "part": parts["SL-120"], "quantity": 120,
                                                  "location": stores, "lot_number": "BM-2409",
                                                  "reason": "opening stock, from the old system"})
    hub.update_record(me, _ref("StockMove", opening), {"status": "submitted"})
    caliper = _ref("Equipment", hub.create_record(me, "Equipment", {
        "name": "Digital caliper", "asset_tag": "FMI-EQ-003", "kind": "digital caliper, 0 to 150 mm, 0.01 mm",
        "location": "Receiving", "used_for": "SL-120 wall thickness at receiving", "calibration_due": _days(hub, 120),
        "status": "in-service"}))

    policy = _ref("InventoryPolicy", hub.create_record(kayla, "InventoryPolicy", {"level": "regulated"}))
    hub.update_record(kayla, policy, {"status": "in-review"})
    _decide(hub, "kayla", policy, "sign-own", "in-force", "Purchasing, receiving and nonconforming stock to ISO 13485 "
                                                         "7.4, 7.5.8 and 8.3.")

    # the parts came over from the old system in use; the regulated policy approves a part before it is used, so each
    # owner sends theirs for approval under it and Kayla (stock quality, never its author) approves it: revision 1
    for ref in parts.values():
        owner = hub.member(hub.records.read(*ref.split("/", 1))["owner"])
        hub.move_record(owner, ref, "draft", comment="Brought under the regulated inventory policy: approved before "
                                                     "use.")
        hub.move_record(owner, ref, "in-review")
        _decide(hub, "kayla", ref, "approve", "approve", "Matches its drawing and specification; tracked by lot.")

    def supplier(name, scope, code, part, price, **more):
        ref = _ref("Supplier", hub.create_record(ken, "Supplier", {"name": name, "scope": scope,
                                                                   "approved_until": _days(hub, 365), **more}))
        hub.create_record(ken, "SupplierPart", {"part": parts[part], "supplier": ref, "supplier_code": code,
                                                "unit_price": price, "lead_time_days": 21, "primary": True})
        hub.update_record(ken, ref, {"status": "proposed"})
        return ref

    bay = supplier("Bay Moulding Ltd", "Injection-moulded mouthpieces (SL-120), to Fundy's drawing", "BM-MP-22",
                   "SL-120", "0.42", contact="Quality desk", phone="555-0172", change_notification=True,
                   address="14 Wharf Road, Dartmouth, Nova Scotia")
    _decide(hub, "kayla", bay, "approve", "approve", "Quality agreement signed; first articles measured in "
                                                    "tolerance; change notification agreed.")
    supplier("Cobequid Sensors", "Differential pressure flow sensors (SL-110)", "CS-FS-14", "SL-110", "18.50",
             contact="Sales desk", phone="555-0188")   # proposed: waiting for quality

    wall = _ref("TestTemplate", hub.create_record(kayla, "TestTemplate", {
        "part": parts["SL-120"], "name": "Wall thickness", "required": True, "min": "1.1", "max": "1.4", "unit": "mm",
        "method": "Digital caliper (FMI-EQ-003): the thinnest of ten pieces from the lot"}))
    cert = _ref("TestTemplate", hub.create_record(kayla, "TestTemplate", {
        "part": parts["SL-120"], "name": "Certificate of conformance", "required": True, "needs_attachment": True,
        "method": "The supplier's certificate for the lot, checked against the order's requirements"}))

    po = _ref("PurchaseOrder", hub.create_record(ken, "PurchaseOrder", {
        "supplier": bay, "lines": [{"part": parts["SL-120"], "quantity": 500, "unit_price": "0.42"}],
        "requirements": "Moulded to Fundy's SL-120 drawing in medical-grade polypropylene. A certificate of conformance "
                        "with each lot: the lot number, the resin lot and the wall thickness measured. Tell Fundy "
                        "before any change of material, tool or process."}))
    hub.update_record(ken, po, {"status": "in-approval"})
    _decide(hub, "kayla", po, "approve", "approve", "Approved supplier, in its scope; requirements as agreed.")
    _complete(hub, "ken", po, "place", {"supplier_reference": "BM-SO-5521"})

    for lot, quantity, days, thinnest, certified in (("BM-2410", 300, -6, "1.24", True),
                                                     ("BM-2411", 200, -1, "1.27", False)):
        slip = pdf.render("Bay Moulding Ltd: packing slip", f"Ship to: Fundy Medical Instruments, receiving\n\nOrder: "
                          f"BM-SO-5521 (Fundy's purchase order)\n\nSL-120 mouthpiece, single patient (BM-MP-22)\n\n"
                          f"Lot {lot}: {quantity} pieces in {quantity // 100} cartons", "Demo document: fictional")
        coc = None
        if certified:  # the certificate came with the lot; BM-2411's has not come yet
            text = (f"Customer: Fundy Medical Instruments\n\nOrder: BM-SO-5521\n\nPart: SL-120 mouthpiece, single "
                    f"patient (BM-MP-22)\n\nLot: {lot}, {quantity} pieces\n\nResin: medical-grade polypropylene, "
                    f"lot R-7731\n\nWall thickness: 1.22 to 1.31 mm, ten pieces measured\n\nWe certify that this lot "
                    f"was made and inspected to the purchase order's requirements and our quality agreement.")
            coc = pdf.render("Bay Moulding Ltd: certificate of conformance", text, "Demo document: fictional")
        gr = _ref("GoodsReceipt", hub.create_record(ken, "GoodsReceipt", {
            "part": parts["SL-120"], "order": po, "quantity": quantity, "location": stores, "lot_number": lot,
            "received": _days(hub, days), "condition": "Cartons sealed and dry; labels match the packing slip.",
            "packing_slip": hub.add_file(ken, "GoodsReceipt", slip, f"{lot} packing slip.pdf", "application/pdf"),
            **({"certificate": hub.add_file(ken, "GoodsReceipt", coc, f"{lot} certificate.pdf", "application/pdf")}
               if coc else {})}))
        hub.update_record(ken, gr, {"status": "inspection"})
        got = hub.records.read(*gr.split("/", 1))
        hub.create_record(ken, "TestResult", {"lot": got["lot"], "template": wall, "value": thinnest,
                                              "instrument": caliper, "tested_on": _days(hub, days)})
        if certified:
            hub.create_record(ken, "TestResult", {
                "lot": got["lot"], "template": cert, "observed": "pass", "tested_on": _days(hub, days),
                "evidence": hub.add_file(ken, "TestResult", coc, f"{lot} certificate.pdf", "application/pdf")})
            _decide(hub, "kayla", gr, "release", "release", "Identity, quantity and condition checked; both tests "
                                                          "passed.")


def _contain(hub, cut: str, parts: dict):
    """The cut-lip complaint's mouthpiece came from lot BM-2409: Kayla opens a nonconformance on what is left of it,
    found from the complaint, and the lot is held at once. Its disposition waits for stock quality (never Kayla, who
    reported it)."""
    kayla = hub.member("kayla")
    lot = next(x for x in hub.records.search("StockItem", limit=None)
               if x.get("part") == parts["SL-120"] and x.get("lot") == "BM-2409")
    hub.create_record(kayla, "Nonconformance", {
        "part": parts["SL-120"], "lots": [_ref("StockItem", lot)], "found_in": "complaint", "source": cut,
        "description": "Lot SL-2610-001 was built with mouthpieces from BM-2409. One cracked during a forced "
                       "exhalation and cut a patient's lip. The 120 left in stock are held until we know whether the "
                       "lot's walls are under 1.1 mm."})


def _requirements(hub, project: str, part: str, spec: str) -> dict:
    """The Mini's design inputs as requirements (plm) of its part, each derived from the user need: June wrote them,
    Omar (on the change board, and no author of them) approved three; the wireless link is still a draft, so the
    inputs are not yet reviewed. The weight and the accuracy are met by the part and its specification (the trace's
    Satisfied by), and the weighing that will verify the weight is planned (its Verification)."""
    june = hub.member("june")
    common = {"of": project, "owner": "june", "product": part}

    def req(data: dict) -> str:
        return _ref("Requirement", hub.create_record(june, "Requirement", {**common, **data}))

    need = req({"title": "Carried on a home visit", "kind": "need", "method": "demonstration",
                "statement": "The clinician carries it all day in a home visit bag, with the rest of their kit.",
                "acceptance": "Five clinicians carry it on a day of visits and say it fits."})
    weight = req({"title": "Weighs under 120 g", "kind": "product", "parent": need, "method": "inspection",
                  "statement": "The device, with its battery and a mouthpiece fitted, weighs less than 120 g.",
                  "acceptance": "Five prototype units each weigh under 120 g on a calibrated balance.",
                  "satisfied_by": [part, spec]})
    accuracy = req({"title": "Volume accuracy", "kind": "standard", "parent": need, "method": "test",
                    "statement": "Volume within 3 % or 50 mL, whichever is greater, from 0.5 to 8 L (ISO 26782).",
                    "acceptance": "Each prototype within limits at 1, 3 and 7 L on the flow calibrator (TP-220).",
                    "satisfied_by": [spec]})
    req({"title": "Sends each test to the clinic's tablet", "kind": "interface", "parent": need,
         "method": "demonstration", "statement": "Each completed test reaches the clinic's tablet over the wireless "
                                                  "link within 10 s, with the patient's chart number."})
    for ref in (need, weight, accuracy):
        hub.update_record(june, ref, {"status": "in-review"})
        _decide(hub, "omar", ref, "approve", "approve", "Clear, verifiable, and traced to the need.")
    hub.create_record(june, "Verification", {
        "title": "Weigh five SL-200 prototypes", "requirements": [weight], "method": "inspection", "executor": "june",
        "acceptance": "Each of the five weighs under 120 g, battery and mouthpiece fitted.",
        "steps": "1. Fit a battery and a mouthpiece.\n2. Weigh each unit on the balance.\n3. Record each weight."})
    return {"need": need, "weight": weight, "accuracy": accuracy}


def _change(hub, accuracy: str, docs: dict):
    """A design change in progress (ISO 13485 7.3.9): clinics piloting the Mini test to a tighter volume accuracy than
    its approved requirement asks. June raises a change order against the requirement and the design inputs, and sends
    it for review: it waits for the change board (Ruth or Omar, never June). Approved, it would hold the requirement
    in draft for its next revision and open DI-301 for revision."""
    june = hub.member("june")
    eco = _ref("ChangeOrder", hub.create_record(june, "ChangeOrder", {
        "title": "Tighten the Mini's volume accuracy to 2.5 %", "raised": _days(hub, -2), "owner": "june",
        "reason": "Two of the clinics piloting the Mini test to the ATS/ERS 2019 spirometry standard, which allows the "
                  "spirometer 2.5 %. The approved requirement (Volume accuracy) allows 3 %.",
        "requirements": [accuracy], "documents": [docs["inputs-mini"]],
        "impact": "The requirement's statement and acceptance, and DI-301. No stock or builds: the Mini is still in "
                  "design. The flow sensor's bench data shows 2.1 % at worst, so no part changes."}))
    hub.update_record(june, eco, {"status": "review"})


def _audit_and_review(hub, docs):
    """Last quarter's internal audit of complaint handling (ISO 13485 8.2.4): led by Paul, who handles no complaints,
    in Kayla's area, its report signed by him; its minor nonconformity opened a CAPA, and next year's audit of it is
    planned. And this half-year's management review (5.6), its figures counted, being prepared."""
    paul = hub.member("paul")
    audit = _ref("Audit", hub.create_record(paul, "Audit", {
        "title": "Complaint handling", "scope": "Complaint intake, reportability decisions, investigation and close",
        "criteria": [docs["complaints"]], "planned": _days(hub, -60), "lead_auditor": "paul", "auditee": "kayla",
        "next_audit": _days(hub, 300)}))
    hub.update_record(paul, audit, {"status": "in-progress"})
    hub.update_record(paul, audit, {
        "findings": [
            {"number": 1, "clause": "8.2.2", "grade": "minor",
             "finding": "Two of the twelve complaints sampled do not say what the complainant was told "
                        "(SOP-110; 21 CFR 820.35(a))."},
            {"number": 2, "clause": "8.2.2", "grade": "observation",
             "finding": "Lot numbers are written in two formats across the complaints sampled."}],
        "summary": "Twelve complaints sampled: each decided for reporting, with its reasons and signature; the "
                   "reports were filed in time. One minor nonconformity."})
    hub.update_record(paul, audit, {"status": "reporting"})
    _decide(hub, "paul", audit, "report", "close", "Reported to Kayla and Omar.")
    # the finding's correction comes through its CAPA: Kayla, investigating, names the procedure it affects, and the
    # plan agreed opens SOP-110 for revision. She revises it, Omar approves it, and the revision in force asks both of
    # them to read it (Omar has, Kayla has not yet). The CAPA waits for its verification: did the action work?
    kayla, sop = hub.member("kayla"), docs["complaints"]
    (capa,) = [_ref("CAPA", c) for c in hub.records.search("CAPA", limit=None) if c.get("source") == audit]
    hub.update_record(kayla, capa, {"owner": "kayla"})
    _complete(hub, "kayla", capa, "investigate", {
        "root_cause": "SOP-110 says the record tells what the complainant was told, but not when that is written or "
                      "who checks it: two complaints went to investigation without it.",
        "plan": "Revise SOP-110: the reply is written on the complaint before it is investigated, and one with no "
                "reply yet says so.", "documents": [sop]})
    hub.update_record(kayla, sop, {
        "body": "Every complaint is entered the day it is received, read, decided for reporting by regulatory affairs, "
                "investigated, and closed by quality. What the complainant was told, and when, is written on the "
                "complaint before it is investigated; one with no reply yet says so.",
        "change_summary": "The reply to the complainant is recorded on every complaint (internal audit, finding 1)."})
    hub.update_record(kayla, sop, {"status": "review"})
    _decide(hub, "omar", sop, "approve", "approve")
    hub.sign_record(hub.member("omar"), sop, READ)
    today = _today(hub)
    half = "second" if today[5:7] >= "07" else "first"
    hub.create_record(hub.member("omar"), "ManagementReview", {
        "title": f"Management review, {today[:4]} {half} half", "period_through": today,
        "period_from": f"{today[:4]}-{'07' if half == 'second' else '01'}-01", "attendees": ["ruth", "omar", "kayla"]})


def _wiki(hub):
    """With the wiki: the company's own pages, written together and not controlled. The line clearance how-to names
    the procedures at the bench (WI-210, TP-220) and is left unfiled: with wiki-sop, a document author makes it a
    controlled document from its page (**Make a controlled document**)."""
    if not hub.record_type("WikiPage"):
        return
    from nova.hub import member_ref
    owners = [m["id"] for m in hub.members("person") if hub.is_policy_owner(m)]
    hub.authz.write([("role:wiki-owner", "assignee", member_ref(m)) for m in owners]
                    + [("role:wiki-editor", "assignee", member_ref(m["id"])) for m in hub.members("person")
                       if m["status"] == "active"])

    space = hub.create_record(IMPORTER, "WikiSpace", {"name": "Company"})

    def page(title, body, parent=None, status="published", labels=()):
        data = {"title": title, "body": body.strip(), "status": status, "keeper": owners[0], "labels": list(labels)}
        if parent:
            data["parent"] = {"reference": f"WikiPage/{parent['id']}"}
        else:
            data["owned_by"] = {"reference": f"WikiSpace/{space['id']}"}
        return hub.create_record(IMPORTER, "WikiPage", data)

    home = page("Company handbook", """
How the company works, for everyone who works here. Start with [[Onboarding]] if you are new. A wiki page is not
controlled: the quality manual, procedures, specifications and records are in document control, and a page that has
to be approved is filed there (**Make a controlled document** on its page).
""")
    page("Onboarding", """
1. Read the quality policy and the procedures your training plan names; your training is recorded against each.
2. Learn [[Reporting a complaint]]: it is everyone's job.
3. Shadow a colleague on the line for a full lot before you build one yourself.
""", home, labels=["onboarding"])
    page("Reporting a complaint", """
Anyone who hears that a device did not do what it should, or that someone was hurt using one, enters it as a
**complaint** the same day: what happened, to whom, when, and the lot or serial if known.

> [!important]
> Do not decide yourself whether it is reportable. Regulatory affairs decides that, and the deadlines run from the
> day the company first heard of it.
""", home, labels=["complaints"])
    how = page("How we work", "How the line does things day to day, written together.", home, labels=["how-to"])
    page("Line clearance", """
Before the first unit of a lot, and between lots:

1. Remove every part, label and record of the last lot from the bench.
2. Check the flow calibrator's calibration label is in date.
3. Check the work instruction ([[WI-210]]) and test procedure ([[TP-220]]) at the bench are the revisions in force.
4. A second person checks the bench and signs the lot's line clearance.
""", how, labels=["how-to", "production"])


def _dated(hub):
    """What came over from the old system with dates that have already come, so document control's morning checks
    find work the first morning. SOP-120 has been in force a year and a day: its periodic review fell due yesterday
    and goes to Kayla, its owner. QN-031, a quality notice put out after a burn complaint, came into force 31 days ago
    for Production to read in the 30 days dms gives, and Ken has not: his reading was due yesterday, so the morning
    finds it overdue (Kayla is told, Ken reminded). Each is imported as the other documents are, in force from the day
    the old system approved it and due for review a year after; Ken's reading is the request the old system made of
    him, as dms makes one. Made last, so no key the demo gives moves: SOP-120 is DOC-8, QN-031 DOC-9, the reading
    TRN-3."""
    me, ken = IMPORTER, hub.member("ken")
    review_by = _days(hub, -1)
    hub.create_record(me, "Document", {
        "title": "Receiving inspection", "number": "SOP-120", "revision": 2, "status": "released", "keeper": "kayla",
        "effective": _years_on(review_by, -1), "review_by": review_by,
        "body": "Every delivery is checked against its order before it is put away: the part, the lot, the quantity "
                "and the supplier's certificate. Nothing is used until quality has released it."})
    effective = _days(hub, -31)
    notice = {"title": "Quality notice: heat, smoke or a burn", "number": "QN-031", "revision": 1,
              "status": "released", "keeper": "kayla", "effective": effective, "review_by": _years_on(effective, 1),
              "trainees": ["production"],
              "body": "If anyone tells you a SpiroLite got hot, smoked or burned someone, tell quality the same day. "
                      "In force until SOP-110 says so."}
    qn = hub.create_record(me, "Document", notice)
    hub.create_record(me, "TrainingRecord", {
        "document": _ref("Document", qn), "revision": 1, "trainee": "ken",
        "asked_as": hub.db.roles.get("production")["name"], "due_on": _days(hub, -1), "status": "assigned",
        "document_title": f"{notice['number']} {notice['title']}", "trainee_name": ken["name"]})
