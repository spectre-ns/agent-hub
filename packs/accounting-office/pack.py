"""Tidewater Chartered Professional Accountants: everything the hub does that is about accounting.

Sectioned like pack.toml, one section per service, each with its own registries, merged at the bottom:

    FOUNDATION   clients, engagements, messages, invoices, the portal's approvals
    T1           personal tax: organizer, slips, the comparison with last year (the risk line), drafting, filing
    BOOKS        monthly bookkeeping: statements placed, a client's books kept here (lib/ledger.py), months closed
    T2           corporate year-end                        (placeholder)
    GST-PAYROLL  GST/HST returns and payroll               (placeholder)

A section adds to its own ``<SECTION>_ACTIONS``, ``_PROVIDERS``, ``_GUARDS``, ``_STANDINS``, ``_SUMMARIES`` (record
type -> summary) and ``ENGAGEMENT_STARTERS`` (service -> what a signed engagement opens); nothing else needs to change
in another section. Everything here is deterministic: the stand-ins answer for the agents in tests and demos. The hub
never calls the CRA and has no EFILE connector: a partner files from the firm's certified tax software and records
the CRA's confirmation number here (``t1.filing_recorded`` checks what was recorded, and sends nothing).

This file and the modules beside it in lib/ are run as the pack's code (the hub checks their digest): each module
is run first, as ``lib.<name>``, seeing this one as ``pack``; it imports nothing else from beside it.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from nova.fields import FOR_A_PERSON  # a check's problem that is a person's to see to, not the model's

# =====================================================================================================================
# FOUNDATION
# =====================================================================================================================
FIRM = "Tidewater CPA"
PROVINCE = "NS"  # where the firm and its clients are: the province whose HST it charges and whose income tax it works out
DEFAULT_FEES = {"t1": 350, "bookkeeping": 400, "t2": 2400, "gst-hst": 300, "payroll": 150, "compilation": 2800,
                "review": 6500, "audit": 15000}
CENT = Decimal("0.01")
SIN = re.compile(r"\b\d{3}[ -]?\d{3}[ -]?\d{3}\b")
BN = re.compile(r"\b\d{9}\s?[A-Z]{2}\s?\d{4}\b")


def _dec(v, default=None):
    """Money as an exact Decimal (the hub keeps amounts so: 12.30, never 12.299999); ``default`` for none."""
    if isinstance(v, Decimal):
        return v
    if v is None or isinstance(v, bool) or v == "":
        return default
    try:
        d = Decimal(str(v).replace(",", "").replace("$", "").strip())
    except InvalidOperation:
        return default
    return d if d.is_finite() else default


def _cents(v) -> Decimal:
    """To the cent, half up: 12.345 is 12.35 (as the hub rounds a two-place amount)."""
    return (_dec(v, Decimal(0)) + 0).quantize(CENT, ROUND_HALF_UP)


def _plain(v) -> str:
    """A number without trailing zeros: 25.00 is 25, 12.50 is 12.5."""
    s = f"{_dec(v, Decimal(0)):f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _money(v) -> str:
    n = _dec(v)
    if n is None:
        return "—"
    n = _cents(n)
    return f"-${abs(n):,.2f}" if n < 0 else f"${n:,.2f}"


def _ref(v) -> str:
    if isinstance(v, dict):
        v = v.get("reference")
    return str(v or "")


def _read(hub, ref):
    ref = _ref(ref)
    if "/" not in ref:
        return None
    return hub.records.read(*ref.split("/", 1))


def _today(engine) -> date:
    return engine.now().date()


def _kind(rec, is_a=None) -> str | None:
    """Which kind of client a record is, Individual or Business, by its type's family (``is_a``, the hub's): an
    overlay's own kind of individual is an individual. Without ``is_a``, by the record's own type alone."""
    t = str((rec or {}).get("resourceType") or "")
    return next((k for k in ("Individual", "Business") if (is_a(t, k) if is_a else t == k)), None)


def _summary_client(rec, is_a=None):
    if _kind(rec, is_a) == "Business":
        what = {"ccpc": "CCPC", "corporation": "corporation", "partnership": "partnership",
                "sole-proprietor": "sole proprietor", "non-profit": "non-profit"}.get(rec.get("business_type"), "business")
        bits = [what, f"year end {rec['fiscal_year_end']}" if rec.get("fiscal_year_end") else ""]
    else:
        bits = ["self-employed" if rec.get("self_employed") else "", rec.get("marital_status") or ""]
    services = ", ".join(str(s).upper() if s in ("t1", "t2") else str(s) for s in rec.get("services") or [])
    return " · ".join(b for b in (*bits, services) if b) or None


def _summary_engagement(rec):
    fee = f"{_money(rec['fee'])} + HST" if rec.get("fee") is not None else ""
    signed = f"signed {rec['client_signed_on']}" if rec.get("client_signed_on") else ""
    return " · ".join(b for b in (fee, rec.get("fee_basis") or "", signed) if b) or None


def _summary_invoice(rec):
    return " · ".join(b for b in (_money(rec.get("total") or rec.get("amount")), rec.get("description") or "",
                                  f"due {rec['due_on']}" if rec.get("due_on") and rec.get("status") == "sent" else "",
                                  f"paid {rec['paid_on']}" if rec.get("paid_on") else "") if b)


def _summary_communication(rec):
    who = {"out": "to the client", "in": "from the client"}.get(rec.get("direction"), "")
    return " · ".join(b for b in (rec.get("channel") or "", who, str(rec.get("at") or "")[:10]) if b) or None


def _summary_relationship(rec):
    return f"{_plain(rec['percent'])}%" if _dec(rec.get("percent")) is not None else None


FOUNDATION_SUMMARIES = {"Client": _summary_client, "Engagement": _summary_engagement, "Invoice": _summary_invoice,
                        "Communication": _summary_communication, "Relationship": _summary_relationship}


def _communication(engine, run, actor, client_ref, *, channel, subject, body, about=None, direction="out",
                   drafted_by=None, step=None, files=None) -> dict:
    """A message on the client's file (a Communication) and, for one the firm sends, the outbox message that delivers
    it: email to the client's address, or the portal (the client's file is the recipient). ``files``: attachments
    the message carries (a statement's PDF)."""
    from nova.engine import act_message_send
    hub = engine.hub
    client = _read(hub, client_ref) or {}
    out = {}
    if direction == "out":
        to = client.get("email") if channel == "email" and client.get("email") else client_ref
        sent = act_message_send(engine, run, step, {"channel": channel, "to": to, "subject": subject, "body": body,
                                                    **({"files": list(files)} if files else {})}, actor)
        out["message_id"] = sent.get("message_id")
    data = {"owned_by": client_ref, "direction": direction, "channel": channel, "subject": subject[:200] or "(no subject)",
            "body": body, "at": engine.now().replace(microsecond=0).isoformat()}
    if about:
        data["about"] = about
    if drafted_by and hub.db.members.get(str(drafted_by)):
        data["drafted_by"] = str(drafted_by)
    if out.get("message_id") is not None:
        data["outbox"] = str(out["message_id"])
    rec = hub.create_record(actor, "Communication", data, run_id=run["id"])
    return {**out, "communication": f"Communication/{rec['id']}"}


def _is_client_ref(hub, ref) -> bool:
    return "/" in str(ref or "") and hub.is_a(str(ref).split("/", 1)[0], "Client")


def _subject_of_run(engine, run) -> str:
    """The client a run is about: its subject, else its record when that is a client (of either kind)."""
    if _is_client_ref(engine.hub, run.get("subject")):
        return run["subject"]
    rec = _read(engine.hub, run.get("record"))
    if rec and _is_client_ref(engine.hub, run.get("record")):
        return run["record"]
    return _ref((rec or {}).get("client"))


def act_client_message(engine, run, step, params, actor):
    """client.message: a message to the run's client, kept on their file. ``channel`` email or portal, ``subject``,
    ``body``; ``drafted_by`` the member who wrote it (an agent's draft says so)."""
    client = _subject_of_run(engine, run)
    if not client:
        raise ValueError("client.message: the work is about no client")
    body = str(params.get("body") or "")
    if SIN.search(body) or BN.search(body):
        raise ValueError("client.message: the message quotes a SIN or business number; it is not sent")
    return _communication(engine, run, actor, client, step=step, channel=str(params.get("channel") or "email"),
                          subject=str(params.get("subject") or ""), body=body, about=run.get("record"),
                          drafted_by=params.get("drafted_by"))


# What a client signs on the portal, by the type of record they chose: the states it waits for them in, the field their
# signature fills (empty until they sign), and what they approved, in words.
CLIENT_SIGNS = {
    "T1Return": (("with-client", "t183-overdue"), "t183_signed_on", "the return and authorised filing (T183)", "return"),
    "Engagement": (("proposed", "overdue"), "client_signed_on", "the engagement letter", "engagement"),
    "FinancialStatements": (("with-client", "approval-overdue"), "client_signed_on", "the financial statements",
                            "financial statements"),
    "RepresentationLetter": (("with-client", "overdue"), "client_signed_on", "the representation letter",
                             "representation letter"),
}


def act_client_sign(engine, run, step, params, actor):
    """client.sign: the client answered on the portal about one record of theirs, the one they read and chose
    (``about``): the return waiting for their T183, the engagement letter waiting for their signature, the
    financial statements waiting for their approval, or management's representation letter waiting for its signature.
    An approval is recorded on that record alone (its date and how),
    which its own workflow, waiting for it, then moves on (client-signed, signed): this run never moves another's
    record. Nothing is written, and the answer is for the office, unless the record is the client's, waits for them now
    and is not signed yet. ``signed`` says whether it was recorded."""
    hub = engine.hub
    client = _subject_of_run(engine, run)
    ref, answer = _ref(params.get("about")), str(params.get("answer") or "")
    rtype = ref.split("/", 1)[0]
    if rtype not in CLIENT_SIGNS:
        raise ValueError(f"client.sign: nothing a client signs is a {rtype or 'record'} ({ref!r})")
    states, field, approved, noun = CLIENT_SIGNS[rtype]
    today = _today(engine).isoformat()
    name = (_read(hub, client) or {}).get("name") or "The client"
    rec = _read(hub, ref) or {}
    theirs = bool(rec) and _ref(rec.get("client")) == client
    if answer != "approve":
        _communication(engine, run, actor, client, channel="portal", direction="in", about=ref if theirs else None,
                       subject=f"Question about my {noun}", body=f"{name} has a question before approving.")
        return {"signed": False, "summary": f"{name} has a question before approving: call them back."}
    if not theirs:
        return {"signed": False, "summary": f"{name} approved {ref} on the portal, but it is not theirs: nothing was "
                                            f"recorded."}
    if rec.get("status") not in states or rec.get(field):
        return {"signed": False, "summary": f"{name} approved {hub.key_of(ref) or ref} on the portal, but it is not "
                                            f"waiting for them ({rec.get('status')}"
                                            f"{', signed already' if rec.get(field) else ''}): nothing was recorded."}
    if rtype == "T1Return":
        values = {"t183_signed_on": today, "t183_how": "portal"}
    else:
        values = {"client_signed_on": today, "client_signed_how": "portal", "signed_by_name": name}
    _set(hub, actor, ref, run, **values)
    _communication(engine, run, actor, client, channel="portal", direction="in", about=ref,
                   subject="Approved on the portal", body=f"{name} approved {approved} on {today}.")
    return {"signed": True, "record": ref, "summary": f"{name} approved {ref} on the portal."}


# ---- engagements: one service, one year
# What a signed engagement opens, by service: fn(engine, run, engagement, actor) -> the reference of the work it
# opened (or None). Each section adds its own.
ENGAGEMENT_STARTERS: dict = {}


def act_engagement_send(engine, run, step, params, actor):
    """engagement.send: the letter on the engagement, and the email asking the client to sign it on the portal."""
    hub, ref = engine.hub, run["record"]
    eng = _read(hub, ref)
    eng["letter"] = str(params.get("letter") or "")
    eng["sent_on"] = _today(engine).isoformat()
    hub.update_record(actor, ref, eng, run_id=run["id"])
    return _communication(engine, run, actor, _ref(eng.get("client")), step=step, channel="email",
                          subject=str(params.get("subject") or "Your engagement letter"),
                          body=str(params.get("body") or ""), about=ref, drafted_by=params.get("drafted_by"))


def act_engagement_activate(engine, run, step, params, actor):
    """engagement.activate: open the work the engagement is for (ENGAGEMENT_STARTERS, by service)."""
    hub, ref = engine.hub, run["record"]
    eng = _read(hub, ref)
    start = ENGAGEMENT_STARTERS.get(eng.get("service"))
    if start is None:
        return {"work": None, "summary": f"Nothing opens itself for {eng.get('service')}: the team starts it."}
    work = start(engine, run, eng, actor)
    if work:
        eng = _read(hub, ref)
        eng["work"] = work
        hub.update_record(actor, ref, eng, run_id=run["id"])
    return {"work": work, "summary": f"Opened {work}." if work else "Nothing to open."}


def act_engagement_close(engine, run, step, params, actor):
    """engagement.close: the work is done; that is recorded on its engagement (``record.engagement``), whose own
    workflow, waiting for it, closes it."""
    hub = engine.hub
    work = _read(hub, run["record"]) or {}
    ref = _ref(work.get("engagement"))
    eng = _read(hub, ref) if ref else None
    if not eng or eng.get("status") != "active":
        return {"closed": False}
    _set(hub, actor, ref, run, completed_on=_today(engine).isoformat())
    return {"closed": True, "engagement": ref}


def act_engagement_renewal_date(engine, run, step, params, actor):
    """engagement.renewal_date: when next year's engagement is proposed: January 15 after the work is done."""
    today = _today(engine)
    return {"on": date(today.year + 1, 1, 15).isoformat()}


def act_engagement_renew(engine, run, step, params, actor):
    """engagement.renew: next year's engagement, as this one was: waiting for a partner to accept it (then its
    workflow sends it), or planned (``status``: its workflow waits for its season, then a partner accepts it)."""
    hub, ref = engine.hub, run["record"]
    eng = _read(hub, ref)
    year = int(eng["year"]) + 1
    have = [r for r in hub.records.search("Engagement", subject=_ref(eng["client"]), limit=None)
            if r.get("service") == eng["service"] and r.get("year") == year]
    if have:
        return {"engagement": f"Engagement/{have[0]['id']}", "new": False}
    new = hub.create_record(actor, "Engagement", {
        "client": eng["client"], "client_name": eng.get("client_name") or "", "service": eng["service"], "year": year,
        "fee": eng.get("fee", DEFAULT_FEES.get(eng["service"], 0)), "fee_basis": eng.get("fee_basis") or "fixed",
        "scope": eng.get("scope") or "", "previous": ref,
        **{k: eng[k] for k in ("engagement_partner", "team", "quality_reviewer", "basis", "intended_use")
           if eng.get(k) is not None},
        "status": "planned" if params.get("status") == "planned" else "acceptance"}, run_id=run["id"])
    return {"engagement": f"Engagement/{new['id']}", "new": True}


def sales_tax_rate(hub, on: date, province: str = PROVINCE) -> Decimal | None:
    """The sales tax (HST) in force in ``province`` on the day ``on``: the TaxRate of the latest day it applies from,
    on or before it. None when none is on file: an invoice is never charged a guessed rate."""
    day = on.isoformat()
    rows = [r for r in hub.records.search("TaxRate", limit=None)
            if r.get("kind") == "sales-tax" and r.get("jurisdiction") == province
            and str(r.get("effective_from") or "") <= day]
    if not rows:
        return None
    return _dec(max(rows, key=lambda r: str(r["effective_from"]))["rate"])


def act_invoice(engine, run, step, params, actor, *, description: str, fee=None) -> dict:
    """An invoice for the run's work, sent: the engagement's fee, one line, plus HST at the rate in force today (a
    TaxRate record), due in 30 days, and the email with it. With no rate on file the step fails, and a person enters
    the rate and runs it again: nothing is invoiced at a guessed rate."""
    hub = engine.hub
    work = _read(hub, run["record"]) or {}
    eng = _read(hub, work.get("engagement")) if work.get("engagement") else None
    client = _ref(work.get("client"))
    amount = _cents(fee if fee is not None else (eng or {}).get("fee") or DEFAULT_FEES.get((eng or {}).get("service"), 0))
    today = _today(engine)
    rate = sales_tax_rate(hub, today)
    if rate is None:
        raise ValueError(f"no HST rate ({PROVINCE}) is on file for {today.isoformat()}: a partner or manager enters it "
                         f"(Tax rates), then this step is run again")
    hst = _cents(amount * rate)
    inv = hub.create_record(actor, "Invoice", {  # numbered by the hub as it is made sent (Invoice.toml [number])
        "client": client, "client_name": work.get("client_name") or "", "description": description,
        "lines": [{"description": description, "amount": amount}], "amount": amount, "hst_rate": rate, "hst": hst,
        "total": amount + hst, "issued_on": today.isoformat(),
        "due_on": (today + timedelta(days=30)).isoformat(), "status": "sent", "about": run["record"],
        **({"engagement": f"Engagement/{eng['id']}"} if eng else {})}, run_id=run["id"])
    ref, number = f"Invoice/{inv['id']}", inv["number"]
    _communication(engine, run, actor, client, step=step, channel="email", about=ref, subject=f"Invoice {number}",
                   body=f"Thank you for choosing {FIRM}. Invoice {number} for {description}: "
                        f"{_money(amount)} plus HST {_money(hst)}, total {_money(amount + hst)}, due "
                        f"{(today + timedelta(days=30)).isoformat()}.")
    return {"invoice": ref, "number": number, "total": amount + hst}


FOUNDATION_ACTIONS = {"client.message": act_client_message, "client.sign": act_client_sign,
                      "engagement.send": act_engagement_send, "engagement.activate": act_engagement_activate,
                      "engagement.close": act_engagement_close, "engagement.renewal_date": act_engagement_renewal_date,
                      "engagement.renew": act_engagement_renew}
FOUNDATION_PROVIDERS: dict = {}


def guard_no_identifiers(values, ctxview):
    """Nothing an agent writes for a client quotes a SIN or a business number."""
    return [f"{k} quotes a SIN or business number; never write one in a message"
            for k, v in values.items() if isinstance(v, str) and (SIN.search(v) or BN.search(v))]


FOUNDATION_GUARDS = {"engagement-letter": guard_no_identifiers}


def _recs(ctx, data_class, rtype=None, is_a=None):
    """The records of ``data_class`` in a step's context; with ``rtype``, those of that type or a type under it."""
    return [r for r in (ctx["context"].get(f"record:{data_class}") or [])
            if not rtype or (is_a(str(r.get("resourceType") or ""), rtype) if is_a else r.get("resourceType") == rtype)]


def _client_in(ctx, is_a=None) -> dict | None:
    """The client a step's context is about: an individual or a business, or a kind of either."""
    return next(iter(_recs(ctx, "profile", "Client", is_a) if is_a else
                     [r for k in ("Individual", "Business") for r in _recs(ctx, "profile", k)]), None)


def _first_name(client: dict, is_a=None) -> str:
    """What a letter calls the client: a business by its name, a person by their first name."""
    name = str(client.get("name") or "")
    return name if _kind(client, is_a) == "Business" else (name.split() or ["there"])[0]


SERVICE_WORDS = {"t1": "prepare and file your personal income tax return (T1)",
                 "bookkeeping": "keep your books each month", "t2": "prepare and file your corporation's year-end "
                 "financial statements and T2 return", "gst-hst": "prepare and file your GST/HST returns",
                 "payroll": "run your payroll and file the remittances, T4s and the T4 summary",
                 "compilation": "compile your year's financial statements (a compilation engagement, CSRS 4200)",
                 "review": "review your year's financial statements (a review engagement, CSRE 2400)",
                 "audit": "audit your year's financial statements (an audit, Canadian Auditing Standards)"}
# what management is responsible for, and what the firm gives, under each kind of assurance engagement
ASSURANCE_TERMS = {
    "compilation": "We compile the statements from the information you give us: we do not audit or review it, and "
                   "we give no assurance on the statements.",
    "review": "We review the statements, by inquiry and analysis, for a conclusion of limited assurance: it is not an "
              "audit.",
    "audit": "We audit the statements for an opinion of reasonable assurance on whether they are presented fairly."}


def standin_engagement_letter(ctx, is_a=None):
    eng = next(iter(_recs(ctx, "engagement", "Engagement")), None)
    client = _client_in(ctx, is_a)
    if not eng or not client:
        return {"answer": {}, "escalate": True, "reason": "the engagement or the client's file is not readable"}
    service, year = eng.get("service"), eng.get("year")
    fee = eng.get("fee") if eng.get("fee") is not None else DEFAULT_FEES.get(service, 0)
    letter = "\n\n".join([
        f"# Engagement letter: {client.get('name')}, {year}",
        f"{FIRM} will {SERVICE_WORDS.get(service, service)} for {year}.",
        "You will give us every slip, receipt and statement we ask for, complete and on time; you are responsible for "
        "the accuracy of what you give us. We file only once you have approved what we prepared.",
        *([ASSURANCE_TERMS[service], "You are responsible for the financial statements, for the information they "
           "are prepared from and for the basis of accounting they use: "
           f"{(eng.get('basis') or 'aspe').replace('aspe', 'ASPE').replace('-', ' ')}."
           + (f" They are for {eng['intended_use'].strip().rstrip('.')}." if eng.get("intended_use") else ""),
           "You will acknowledge that responsibility by approving the final statements before our report is "
           "dated."] if service in ASSURANCE_TERMS else []),
        f"Fee: {_money(fee)} ({eng.get('fee_basis') or 'fixed'}), plus HST.",
        (eng.get("scope") or "").strip()])
    body = (f"Hello {_first_name(client, is_a)},\n\nThis year's engagement letter for {SERVICE_WORDS.get(service, service)} "
            f"({year}) is ready. Please read it and sign it on our client portal so we can start.\n\n{FIRM}")
    return {"letter": letter.strip(), "subject": f"Your {year} engagement letter", "body": body,
            "summary": f"Engagement letter for {service} {year}, fee {_money(fee)}."}


FOUNDATION_STANDINS = {"engagement-letter": standin_engagement_letter}


# =====================================================================================================================
# T1: personal tax
# =====================================================================================================================
RISK_LINE_REFUND = 1000          # a refund that changes by more than this from last year is over the risk line
RISK_LINE_INCOME = Decimal("0.25")  # ...and total income that changes by more than this share (and by $10,000)
INCOME_SLIPS = {"T4", "T4A", "T4A-P", "T4A-OAS", "T4E", "T5", "T3", "T5008", "business-income"}
SLIP_WORDS = {"T4": "employment income", "T4A": "pension or other income", "T4A-P": "CPP benefits",
              "T4A-OAS": "Old Age Security", "T4E": "EI benefits", "T5": "investment income", "T3": "trust income",
              "T5008": "securities sold", "business-income": "self-employment income", "RRSP": "RRSP contribution",
              "donation": "donations", "medical": "medical expenses", "childcare": "childcare", "T2202": "tuition"}
# The year's rates are records (TaxRate, in the rates data class); t1_calculate reads the five a T1 needs, each with
# the year's other amounts it is worked out with (its ``amounts``, by name). A year missing one is not worked out.
T1_RATES = {"federal": ("income-tax", "federal"), "province": ("income-tax", PROVINCE), "cpp": ("cpp", "federal"),
            "cpp2": ("cpp2", "federal"), "ei": ("ei", "federal")}
REQUIRED_AMOUNTS = {
    "federal": ("bpa_min", "age_amount", "age_threshold", "age_rate", "pension_amount", "medical_floor",
                "medical_rate", "donation_first", "donation_high", "donation_top", "donation_limit",
                "gross_up_eligible", "gross_up_other", "dtc_eligible", "dtc_other", "oas_threshold", "oas_rate",
                "ei_repayment_threshold", "ei_repayment_rate", "topup_rate", "childcare_under_7",
                "childcare_7_to_16", "capital_inclusion", "meals_share", "cap_10_1",
                "cwb_base", "cwb_rate", "cwb_phase_rate", "cwb_max_single", "cwb_max_family", "cwb_phase_single",
                "cwb_phase_family", "cwb_secondary_max",
                "amt_exemption", "amt_rate", "amt_credit_share", "amt_donation_share", "amt_deduction_share",
                "amt_dividend_eligible", "amt_dividend_other",
                *(f"{p}_{c}" for p in ("cca", "first_year") for c in ("1", "8", "10", "10_1", "12", "50"))),
    "province": ("bpa_supplement", "supplement_threshold", "supplement_rate", "spouse_base", "spouse_floor",
                 "age_amount", "age_threshold", "age_rate", "age_supplement", "age_supplement_rate",
                 "pension_amount", "medical_floor", "medical_rate", "donation_high", "dtc_eligible", "dtc_other",
                 "young_child_month", "litr_basic", "litr_spouse", "litr_child", "litr_threshold", "litr_rate",
                 "age_tax_credit", "age_tax_credit_income", "amt_share"),
    "cpp": ("base_rate",),
}
FILE_MEANING = "I authorise filing this return with the CRA"
REVIEW_MEANING = "I reviewed this return and it is ready for the client"


def tax_rates(hub, year) -> dict:
    """The rates a T1 for ``year`` is worked out with, by what t1_calculate calls them (T1_RATES): each the TaxRate of
    that kind, place and year, or None when none is on file; and ``sales_tax``, the province's HST rates by the day
    they apply from (a vehicle's cost limit counts its HST)."""
    every = hub.records.search("TaxRate", limit=None)
    rows = [r for r in every if r.get("year") == year]
    return {**{name: next((r for r in rows if (r.get("kind"), r.get("jurisdiction")) == kw), None)
               for name, kw in T1_RATES.items()},
            "sales_tax": sorted((r for r in every if (r.get("kind"), r.get("jurisdiction")) == ("sales-tax", PROVINCE)),
                                key=lambda r: str(r.get("effective_from") or ""))}


# The rates a new firm starts with (seed_rates): federal and Nova Scotia income tax, CPP, CPP2 and EI for 2024 and 2025,
# with the year's other amounts the return is worked out with (t1_calculate), and Nova Scotia's HST since 2010. A
# partner or manager adds the next year's as a TaxRate when it is published.
def _brackets(*rows):
    return [{"over": Decimal(str(over)), "rate": Decimal(rate)} for over, rate in rows]


def _amounts(**named) -> list[dict]:
    return [{"name": k, "value": Decimal(str(v))} for k, v in named.items()]


_FED_RATES = ("0.15", "0.205", "0.26", "0.29", "0.33")
_FED_2025 = ("0.145", "0.205", "0.26", "0.29", "0.33")  # the lowest rate 14% from July 1, 2025: 14.5% for the year
_NS_RATES = ("0.0879", "0.1495", "0.1667", "0.175", "0.21")
# the federal amounts the same both years: the credit rates, the dividend gross-up and credit, the childcare limits
# by age, and the CCA rates of the classes a client's schedules use
_FED_EACH_YEAR = dict(age_rate="0.15", pension_amount=2000, medical_rate="0.03", donation_first=200,
                      donation_high="0.29", donation_top="0.33", donation_limit="0.75", gross_up_eligible="0.38",
                      gross_up_other="0.15", dtc_eligible="0.150198", dtc_other="0.090301", oas_rate="0.15",
                      childcare_under_7=8000, childcare_7_to_16=5000, capital_inclusion="0.5", meals_share="0.5",
                      cca_1="0.04", cca_8="0.20", cca_10="0.30", cca_10_1="0.30", cca_12=1, cca_50="0.55",
                      # EI repayment; the Canada workers benefit (Schedule 6); the minimum tax (T691)
                      ei_repayment_rate="0.30", cwb_base=3000, cwb_rate="0.27", cwb_phase_rate="0.15",
                      amt_rate="0.205", amt_credit_share="0.5", amt_donation_share="0.8", amt_deduction_share="0.5",
                      amt_dividend_eligible="0.275362", amt_dividend_other="0.130435")
FED_AMOUNTS = {
    # 2024: property bought this year has its full rate the first year (no half-year rule, from 2024 to 2027)
    2024: _amounts(**_FED_EACH_YEAR, bpa_min=14156, age_amount=8790, age_threshold=44325, medical_floor=2759,
                   oas_threshold=90997, ei_repayment_threshold=79000, topup_rate=0, amt_exemption=173205,
                   first_year_1="0.04", first_year_8="0.20", first_year_10="0.30", first_year_10_1="0.30",
                   first_year_12=1, first_year_50="0.55", cap_10_1=37000, cwb_max_single=1590, cwb_max_family=2739,
                   cwb_phase_single=26149, cwb_phase_family=29833, cwb_secondary_max=15955),
    # 2025: the lowest rate's cut has a top-up credit (0.5% of the credit amounts over the first bracket), and
    # property bought this year has one and a half times its rate the first year (class 50 and 12 in full)
    2025: _amounts(**_FED_EACH_YEAR, bpa_min=14538, age_amount=9028, age_threshold=45522, medical_floor=2834,
                   oas_threshold=93454, ei_repayment_threshold=82125, topup_rate="0.005", amt_exemption=177882,
                   first_year_1="0.06", first_year_8="0.30", first_year_10="0.45", first_year_10_1="0.45",
                   first_year_12=1, first_year_50=1, cap_10_1=38000, cwb_max_single=1633, cwb_max_family=2813,
                   cwb_phase_single=26855, cwb_phase_family=30639, cwb_secondary_max=16386),
}
_NS_EACH_YEAR = dict(supplement_threshold=25000, supplement_rate="0.06", age_threshold=30828, age_rate="0.15",
                     age_supplement_rate="0.0293", pension_amount=1173, medical_floor=1637, medical_rate="0.03",
                     donation_high="0.21", dtc_eligible="0.0885", young_child_month=100, litr_basic=300,
                     litr_spouse=300, litr_child=165, litr_threshold=15000, litr_rate="0.05", age_tax_credit=1000,
                     age_tax_credit_income=24000, amt_share="0.575")
NS_AMOUNTS = {
    2024: _amounts(**_NS_EACH_YEAR, bpa_supplement=3000, spouse_base=9329, spouse_floor=848, age_amount=4141,
                   age_supplement=1465, dtc_other="0.0299"),
    # 2025: the supplements folded into the basic, spouse and age amounts, indexed
    2025: _amounts(**_NS_EACH_YEAR, bpa_supplement=0, spouse_base=12618, spouse_floor=874, age_amount=5734,
                   age_supplement=0, dtc_other="0.015"),
}
CPP_AMOUNTS = _amounts(base_rate="0.0495")  # the base part of the 5.95% (the rest, 1%, is the enhanced part)
SEED_RATES = [
    {"kind": "income-tax", "jurisdiction": "federal", "year": 2024, "rate": Decimal("0.15"),
     "brackets": _brackets(*zip((0, 55867, 111733, 173205, 246752), _FED_RATES)),
     "basic_amount": Decimal("15705"), "employment_amount": Decimal("1433"), "amounts": FED_AMOUNTS[2024],
     "source": "CRA, 2024 indexation"},
    {"kind": "income-tax", "jurisdiction": "federal", "year": 2025, "rate": Decimal("0.145"),
     "brackets": _brackets(*zip((0, 57375, 114750, 177882, 253414), _FED_2025)),
     "basic_amount": Decimal("16129"), "employment_amount": Decimal("1471"), "amounts": FED_AMOUNTS[2025],
     "source": "CRA, 2025 indexation; the lowest rate 14.5% for 2025 (14% from July 1)"},
    {"kind": "income-tax", "jurisdiction": "NS", "year": 2024, "rate": Decimal("0.0879"),
     "brackets": _brackets(*zip((0, 29590, 59180, 93000, 150000), _NS_RATES)),
     "basic_amount": Decimal("8481"), "amounts": NS_AMOUNTS[2024],
     "source": "Nova Scotia, 2024 (the basic, spouse and age supplements under $25,000 of taxable income)"},
    {"kind": "income-tax", "jurisdiction": "NS", "year": 2025, "rate": Decimal("0.0879"),
     "brackets": _brackets(*zip((0, 30507, 61015, 95883, 154650), _NS_RATES)),
     "basic_amount": Decimal("11744"), "amounts": NS_AMOUNTS[2025], "source": "Nova Scotia budget 2025, indexed"},
    {"kind": "cpp", "jurisdiction": "federal", "year": 2024, "rate": Decimal("0.0595"), "basic_amount": Decimal("3500"),
     "max_earnings": Decimal("68500"), "amounts": CPP_AMOUNTS, "source": "CRA, CPP 2024"},
    {"kind": "cpp", "jurisdiction": "federal", "year": 2025, "rate": Decimal("0.0595"), "basic_amount": Decimal("3500"),
     "max_earnings": Decimal("71300"), "amounts": CPP_AMOUNTS, "source": "CRA, CPP 2025"},
    {"kind": "cpp2", "jurisdiction": "federal", "year": 2024, "rate": Decimal("0.04"), "max_earnings": Decimal("73200"),
     "source": "CRA, CPP2 2024 (4% between $68,500 and $73,200)"},
    {"kind": "cpp2", "jurisdiction": "federal", "year": 2025, "rate": Decimal("0.04"), "max_earnings": Decimal("81200"),
     "source": "CRA, CPP2 2025 (4% between $71,300 and $81,200)"},
    {"kind": "ei", "jurisdiction": "federal", "year": 2024, "rate": Decimal("0.0166"), "max_earnings": Decimal("63200"),
     "source": "CRA, EI 2024"},
    {"kind": "ei", "jurisdiction": "federal", "year": 2025, "rate": Decimal("0.0164"), "max_earnings": Decimal("65700"),
     "source": "CRA, EI 2025"},
    {"kind": "sales-tax", "jurisdiction": "NS", "effective_from": "2010-07-01", "rate": Decimal("0.15"),
     "source": "Nova Scotia HST, 15% from July 1, 2010"},
    {"kind": "sales-tax", "jurisdiction": "NS", "effective_from": "2025-04-01", "rate": Decimal("0.14"),
     "source": "Nova Scotia HST, 14% from April 1, 2025"},
]


def _rate_key(r: dict) -> tuple:
    return r.get("kind"), r.get("jurisdiction"), r.get("year"), str(r.get("effective_from") or "") or None


def seed_rates(hub, actor, kinds=None) -> list[str]:
    """The SEED_RATES not on file yet (of ``kinds``, or every kind), made as TaxRate records by ``actor``: the
    references made. A rate the firm already has (of that kind, place and year or day) is left as the firm has it."""
    have = {_rate_key(r) for r in hub.records.search("TaxRate", limit=None)}
    made = []
    for row in SEED_RATES:
        if _rate_key(row) not in have and (kinds is None or row["kind"] in kinds):
            made.append(f"TaxRate/{hub.create_record(actor, 'TaxRate', dict(row))['id']}")
    return made


def missing_rates(rates: dict) -> list[str]:
    """The rates not on file, as a person would look for them ('income-tax NS'), and those on file without an amount
    the calculation needs ('income-tax federal (amounts: age_amount)')."""
    out = []
    for name, kw in T1_RATES.items():
        r = rates.get(name)
        lacking = [a for a in REQUIRED_AMOUNTS.get(name, ()) if r and _amt(r, a) is None]
        if not r or lacking:
            out.append(" ".join(kw) + (f" (amounts: {', '.join(lacking)})" if r else ""))
    return out


def _amt(rate: dict | None, name: str):
    """One of a TaxRate's other amounts, by name (its ``amounts`` table), as a Decimal; None when it has none so
    named."""
    for row in (rate or {}).get("amounts") or []:
        if str(row.get("name") or "").strip() == name:
            return _dec(row.get("value"))
    return None


def _tax(income: Decimal, rate: dict) -> Decimal:
    """Income tax on ``income`` by a TaxRate's brackets: each bracket's rate on what is over its amount, up to the
    next one's."""
    rows = sorted(((_dec(b["over"]), _dec(b["rate"])) for b in rate.get("brackets") or []), key=lambda b: b[0])
    out = Decimal(0)
    for i, (over, r) in enumerate(rows):
        if income <= over:
            break
        top = rows[i + 1][0] if i + 1 < len(rows) else None
        out += ((income if top is None else min(income, top)) - over) * r
    return out


def slip_key(slip: dict) -> str:
    """How a slip is named in the organizer and the missing list: 'T4 · Harbour Logistics Ltd.'."""
    return " · ".join(b for b in (str(slip.get("slip_type") or "other"), str(slip.get("issuer") or "").strip()) if b)


def _key_matches(key: str, slip: dict) -> bool:
    kind, _, issuer = key.partition(" · ")
    return slip.get("slip_type") == kind and (not issuer or issuer.lower() == str(slip.get("issuer") or "").lower())


# ---------------------------------------------------------------------------------------------------------------------
# T1 CALCULATION: the return worked out line by line, in code, in exact amounts: from the year's slips (their boxes),
# the client's categorised statements (T2125, T776), their answers about their year (on the return) and their file
# (date of birth), with the year's rates and amounts (TaxRate records: tax_rates). Each line keeps its amount (to the
# cent), how it was worked out and the records it came from. What it does not work out it says (``not_worked_out``):
# a person drafts that return. For a Nova Scotia resident all year. It is here, in pack.py, because pack.py is the
# pack's code the hub hashes and runs: a change to how a line is worked out is a reviewed pack upgrade, as a change to
# a rate is a reviewed record.
# ---------------------------------------------------------------------------------------------------------------------
ZERO = Decimal(0)
COUPLE = ("married", "common-law")
ALONE = ("single", "separated", "divorced", "widowed")
FOREIGN_BOXES = {"T5": ("15", "16"), "T3": ("24", "25", "33", "34")}
FORMS = ("T1", "Schedule 1", "NS428", "Schedule 3", "Schedule 6", "Schedule 8", "T691", "T2125", "T776")
# the kind of self-employment a T2125 is for: its gross and net lines on the T1, and their words
SELF_EMPLOYMENT = {"business": ("13499", "13500", "business"), "professional": ("13699", "13700", "professional"),
                   "commission": ("13899", "13900", "commission")}
T2125_LABELS = {"8000": "Sales, commissions or fees", "8230": "Other income", "8299": "Gross business income",
                "8521": "Advertising", "8523": "Meals and entertainment (the deductible part)", "8590": "Bad debts",
                "8690": "Insurance", "8710": "Interest and bank charges",
                "8760": "Business taxes, licences and memberships", "8810": "Office expenses",
                "8811": "Office stationery and supplies", "8860": "Professional fees",
                "8871": "Management and administration fees", "8910": "Rent", "8960": "Repairs and maintenance",
                "9060": "Salaries, wages and benefits", "9200": "Travel expenses", "9220": "Utilities",
                "9224": "Fuel costs (not for vehicles)", "9270": "Other expenses",
                "9275": "Delivery, freight and express", "9281": "Motor vehicle expenses (the business part)",
                "9936": "Capital cost allowance", "9368": "Total business expenses",
                "9369": "Net income before business use of home", "9945": "Business use of home",
                "9946": "Net income (loss)"}
T776_LABELS = {"8141": "Gross rents", "8299": "Gross rental income", "8521": "Advertising", "8690": "Insurance",
               "8710": "Interest and bank charges", "8810": "Office expenses", "8860": "Professional fees",
               "8871": "Management and administration fees", "8960": "Repairs and maintenance",
               "9060": "Salaries, wages and benefits", "9180": "Property taxes", "9220": "Utilities",
               "9270": "Other expenses", "9368": "Total expenses", "9369": "Net income before CCA",
               "9936": "Capital cost allowance", "9946": "Net income (loss)"}
CCA_CLASSES = ("1", "8", "10", "10.1", "12", "50")


class _Lines:
    """A return's lines as they are worked out (each to the cent), and what the calculation says about it: the
    reasons it is over the risk line, notes for the reviewer, and what it left to a person."""

    def __init__(self):
        self.rows, self.at = [], {}
        self.reasons, self.notes, self.not_worked_out = [], [], []

    def put(self, form, line, label, amount, rule, sources=(), keep=False) -> Decimal:
        """Line ``line`` of ``form``: its amount, to the cent (kept with the return when not zero, or ``keep``)."""
        amt = _cents(amount)
        self.at[(form, line)] = amt
        if amt or keep:
            refs = list(dict.fromkeys(s for s in sources if s))
            row = {"schedule": form, "line": line, "label": label, "amount": amt, "rule": str(rule)[:500]}
            if len(refs) == 1:  # one record: a link to it; more, their addresses (a total of several slips)
                row["source"] = refs[0]
            elif refs:
                row["sources"] = _joined(refs, 500)
            self.rows.append(row)
        return amt

    def get(self, form, line) -> Decimal:
        return self.at.get((form, line), ZERO)

    def sum(self, form, *lines) -> Decimal:
        return sum((self.get(form, ln) for ln in lines), ZERO)


def _joined(refs, limit) -> str:
    out = ""
    for i, ref in enumerate(refs):
        more = f" and {len(refs) - i} more"
        nxt = f"{out}, {ref}" if out else ref
        if len(nxt) + len(more) > limit and i < len(refs) - 1:
            return out + more
        out = nxt
    return out[:limit]


def _pct(v) -> str:
    return f"{_plain(_dec(v, ZERO) * 100)}%"


def _num(boxes: dict, box):
    v = boxes.get(box)
    return v if isinstance(v, Decimal) else None


def _slip_ref(s) -> str | None:
    return f"TaxSlip/{s['id']}" if s.get("id") else None


def _calc_slips(slips, year):
    """The slips a return for ``year`` is worked out from (read, of that year, not a notice), and last year's notice
    of assessment (its RRSP limit, tuition and capital losses carried forward), or None."""
    read = [s for s in slips if s.get("resourceType", "TaxSlip") == "TaxSlip"
            and s.get("status", "extracted") == "extracted"]
    now = [s for s in read if s.get("year") == year and s.get("slip_type") not in ("NOA", "receipt")]
    noa = next((s for s in read if s.get("slip_type") == "NOA" and s.get("year") == year - 1), None)
    return now, noa


def _boxes(slips, kind, *boxes):
    """Of the slips of ``kind``: the boxes' amounts added up, and the slips they came from."""
    total, refs = ZERO, []
    for s in slips:
        if s.get("slip_type") != kind:
            continue
        b = slip_boxes(s)
        got = [b[x] for x in boxes if isinstance(b.get(x), Decimal)]
        if got:
            total += sum(got, ZERO)
            refs.append(_slip_ref(s))
    return total, refs


def _receipts(slips, kind):
    """Of the receipts of ``kind`` (RRSP, donation, medical, childcare): their amounts added up (a gift's eligible
    amount: what was given less any advantage), and the receipts."""
    total, refs = ZERO, []
    for s in slips:
        if s.get("slip_type") != kind:
            continue
        b, amt = slip_boxes(s), _dec(s.get("amount"))
        if kind == "donation":
            amt = _num(b, "eligible") if _num(b, "eligible") is not None else \
                None if amt is None else amt - (_num(b, "advantage") or ZERO)
        if kind == "T2202":
            amt = _num(b, "24") if _num(b, "24") is not None else amt
        if amt:
            total += amt
            refs.append(_slip_ref(s))
    return total, refs


RECEIPT_DAYS = (-1, 7)  # a receipt's line is on a statement from the day before it was bought to a week after
RECEIPT_WAITS = ("received", "read", "categorising")  # a receipt not read, or read and not placed yet


def _as_day(v) -> date | None:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _last4(v) -> str:
    return re.sub(r"\D", "", str(v or ""))[-4:]


def receipt_matches(receipts, statements) -> dict[str, tuple[str, int]]:
    """Which statement line each receipt is: ``{receipt id: (statement id, line number)}``. A line is a receipt's when
    it paid out the receipt's total to the cent, dated from the day before it was bought to a week after
    (RECEIPT_DAYS), on the same card or account when both say which (their last four digits). A receipt paid in cash,
    or not read yet, is no line. Each line is one receipt's at most: the receipts are taken in the order they were
    bought, each given the line nearest its day."""
    paid = []
    for st in statements or ():
        if st.get("resourceType", "Statement") != "Statement" or st.get("status") == "rejected":
            continue
        for ln in st.get("lines") or []:
            amt, day = _dec(ln.get("amount")), _as_day(ln.get("date"))
            if amt is not None and amt < 0 and day and ln.get("n") is not None:
                paid.append((day, -amt, _last4(st.get("account")), st.get("id"), int(ln["n"])))
    out: dict[str, tuple[str, int]] = {}
    used: set = set()
    mine = [r for r in receipts or () if r.get("resourceType") == "Receipt" and r.get("status") != "rejected"]
    for rc in sorted(mine, key=lambda r: (str(r.get("date") or ""), str(r.get("id") or ""))):
        total, day, card = _dec(rc.get("total")), _as_day(rc.get("date")), _last4(rc.get("card"))
        if total is None or day is None or rc.get("paid_by") == "cash":
            continue
        near = sorted((abs((d - day).days), d, sid, n) for d, amt, acct, sid, n in paid
                      if amt == total and RECEIPT_DAYS[0] <= (d - day).days <= RECEIPT_DAYS[1]
                      and not (card and acct and card != acct) and (sid, n) not in used)
        if near:
            _, _, sid, n = near[0]
            used.add((sid, n))
            out[rc["id"]] = (sid, n)
    return out


def _receipt_year(rc) -> int | None:
    """The year a receipt is of: the day it was bought; one not read yet, none."""
    day = _as_day(rc.get("date"))
    return day.year if day else rc.get("year")


def _placed(books, year):
    """What a T1 counts of a client's books for ``year``: from the entries posted in them, for a client whose books
    are kept here (:func:`lib.ledger.placed_from_ledger`: their accounts stand for lines of the return); otherwise
    from their statements and receipts (:func:`_placed_books`). Accounts imported from the client's own software
    stand for no line of the return."""
    if any(r.get("resourceType") == "Account" and r.get("category") for r in books or ()):
        return lib.ledger.placed_from_ledger(books, year)
    return _placed_books([r for r in books or () if r.get("resourceType") not in ("JournalEntry", "Account")],
                         year)


def _placed_books(statements, year):
    """The client's statements and receipts of ``year`` (its books): each category's lines added up (money in is
    positive) with the records they are on, the capital lines one by one, the lines asked about, and the records not
    placed yet (``waiting``: a statement not categorised, an unread one among them; a receipt not read or placed).
    A statement set aside with no lines (unread, or read from its export instead) is none of them.

    A receipt placed on the return (categorised) is a line that paid out its total, under its category. One that is a
    statement's line (:func:`receipt_matches`, whatever was done with it) is counted there, and not again; one kept,
    or a statement's when it was read, is not counted. A receipt not read yet is waited for by the returns of the year
    it came in and the year before (a receipt comes during its year, or with the next spring's slips)."""
    totals, capital, asked, waiting = {}, [], 0, []
    books = list(statements or ())
    on_lines = receipt_matches(books, books)

    def add(cat, amt, day, ref):
        nonlocal asked
        asked += cat == "ask"
        got = totals.setdefault(cat, [ZERO, []])
        got[0] += amt
        got[1].append(ref)
        if cat in CAPITAL:
            capital.append((cat, amt, day, ref))

    for st in books:
        if st.get("resourceType") == "Receipt":
            got = _receipt_year(st)
            came = _as_day(st.get("received_on"))
            if got != year and not (got is None and came and year in (came.year, came.year - 1)):
                continue
            if st.get("id") not in on_lines and st.get("status") in (*RECEIPT_WAITS, "matched"):
                waiting.append(st)  # not placed yet; or on a line no statement has now (one rejected since)
            elif st.get("status") == "categorised" and st.get("id") not in on_lines and st.get("category") \
                    and _dec(st.get("total")) is not None:
                add(st["category"], -_dec(st["total"]), str(st.get("date") or ""),
                    f"Receipt/{st['id']}" if st.get("id") else None)
            continue
        if st.get("resourceType", "Statement") != "Statement" or st.get("year") != year:
            continue
        if st.get("status") == "kept" and not st.get("lines"):
            continue
        if st.get("status") != "categorised":
            waiting.append(st)
            continue
        ref = f"Statement/{st['id']}" if st.get("id") else None
        for ln in st.get("lines") or []:
            cat, amt = ln.get("category"), _dec(ln.get("amount"))
            if not cat or amt is None:
                continue
            add(cat, amt, str(ln.get("date") or ""), ref)
    return totals, capital, asked, waiting


def _sales_tax_on(rows, day):
    """The HST rate in force on ``day`` (rows by the day each applies from), or None."""
    got = None
    for r in rows or []:
        if day and str(r.get("effective_from") or "") <= day:
            got = _dec(r.get("rate"))
    return got


def _cca(c, schedule, ret, last, capital, amount, sales_tax, share=Decimal(1)) -> list[dict]:
    """Each class's capital cost allowance on ``schedule``: the UCC at the start (the client's answer, or last year's
    return's UCC at the end), what was bought this year (the statements' capital lines; a passenger vehicle to class
    10.1's limit and its HST), and the claim, at the class's rate on the UCC and its first-year rate on what was
    bought, in full. Each passenger vehicle over the limit is a class 10.1 of its own, so each has its own row. A
    class's property sold is left to a person."""
    def opening_of(rows, field):
        return [(str(r.get("class")), _dec(r.get(field), ZERO)) for r in rows or [] if r.get("schedule") == schedule]

    pools, by_class = [], {}  # each pool: [class, UCC at the start, bought this year, the statements]

    def pool(cls, own=False):
        if not own and cls in by_class:
            return by_class[cls]
        made = [cls, ZERO, ZERO, []]
        pools.append(made)
        if not own:
            by_class[cls] = made
        return made

    for cls, ucc in opening_of(ret.get("opening_ucc"), "ucc") or opening_of((last or {}).get("cca"), "closing_ucc"):
        pool(cls, own=cls == "10.1")[1] += ucc
    vehicle, payments = None, []  # the passenger vehicle bought this year, and the statement lines that paid for it
    for cat, amt, day, ref in capital:
        sched, cls = CAPITAL[cat]
        if sched != schedule:
            continue
        if amt > 0:  # money in on a capital line: property sold
            c.not_worked_out.append(f"Class {cls} property sold ({_money(amt)} on {day or 'a day not read'}): its "
                                    f"proceeds, and any recapture or terminal loss")
            continue
        if cls == "10.1":
            vehicle = vehicle or pool(cls, own=True)
            payments.append((-amt * share, day))
            vehicle[3].append(ref)
            continue
        got = pool(cls)
        got[2] += -amt * share
        got[3].append(ref)
    if vehicle:
        cost, day = sum((v for v, _ in payments), ZERO), min((d for _, d in payments if d), default="")
        if len(payments) > 1:
            c.reasons.append(f"{len(payments)} payments on class 10.1 are counted as one passenger vehicle (one "
                             f"limit): if they are separate vehicles, each is a class 10.1 of its own")
        hst = _sales_tax_on(sales_tax, day)
        cap = amount("cap_10_1") * (1 + (hst or ZERO))
        if hst is None:
            c.notes.append(f"No HST rate on file for {day or 'the day'} a passenger vehicle was bought: class 10.1's "
                           f"limit taken without its HST")
        if cost > cap:
            c.reasons.append(f"A passenger vehicle of {_money(cost)} is over class 10.1's limit: {_money(cap)} "
                             f"counted (the limit and its HST)")
            cost = cap
        vehicle[2] = cost
    rows, vehicles = [], 0
    for cls, o, a, refs in sorted(pools, key=lambda p: (CCA_CLASSES + (p[0],)).index(p[0])):
        key = cls.replace(".", "_")
        rate, first = amount(f"cca_{key}"), amount(f"first_year_{key}")
        claim = _cents(min(o * rate + a * first, o + a))
        rule = f"{_pct(rate)} of the UCC at the start" + (f", {_pct(first)} of what was bought this year" if a else "")
        if cls == "10.1":
            vehicles += 1
            rule = f"passenger vehicle {vehicles}, a class of its own: {rule}"
        rows.append({"schedule": schedule, "class": cls, "opening_ucc": _cents(o), "additions": _cents(a),
                     "claim": claim, "closing_ucc": _cents(o + a) - claim, "rule": rule, "sources": refs})
    bought = [r for r in rows if r["additions"]]
    if bought:
        words = ", ".join(f"class {r['class']} {_money(r['additions'])}" for r in bought)
        c.reasons.append(f"Capital property bought this year ({words}): the reviewer checks it is capital, its "
                         f"class, and that it was ready for use this year")
    return rows


def _t2125(c, ret, now, placed, last, amount, sales_tax) -> tuple[Decimal, Decimal, list] | None:
    """The statement of business activities from the categorised statements' lines: (gross income, net income, the
    statements); None when there is none to work out."""
    totals, capital, _, _ = placed
    cats = SCHEDULE_CATEGORIES["business"]
    fees, frefs = _boxes(now, "T4A", "20", "48")
    biz, brefs = (sum((_dec(s.get("amount"), ZERO) for s in now if s.get("slip_type") == "business-income"), ZERO),
                  [_slip_ref(s) for s in now if s.get("slip_type") == "business-income"])
    if not any(cat in totals for cat in cats):
        if fees or biz:
            c.not_worked_out.append(f"Self-employment income on slips ({_money(fees + biz)}) with no categorised "
                                    f"business statements: the T2125's income and expenses are not worked out")
            return fees + biz, fees + biz, frefs + brefs
        if ret.get("self_employed"):
            c.not_worked_out.append("Self-employed, with no business statements of the year on file: the T2125 is "
                                    "not worked out")
        return None
    B = "T2125"

    def total(*keys):
        amt, refs = ZERO, []
        for k in keys:
            got = totals.get(k)
            if got:
                amt, refs = amt + got[0], refs + got[1]
        return amt, refs

    sales, rs = total("sales")
    other, ro = total("other-income")
    c.put(B, "8000", T2125_LABELS["8000"], sales, "the statements' lines placed on sales (money in)", rs)
    c.put(B, "8230", T2125_LABELS["8230"], other, "the statements' lines placed on other income (money in)", ro)
    gross = c.put(B, "8299", T2125_LABELS["8299"], sales + other, "lines 8000 and 8230", rs + ro, keep=True)
    if fees or biz:
        if sales + other < fees + biz:
            c.not_worked_out.append(f"The business's slips ({_money(fees + biz)}: T4A boxes 20 and 48, business "
                                    f"income) are more than its sales on the statements ({_money(sales + other)}): "
                                    f"some income may not be on the statements")
        else:
            c.notes.append(f"The business's slips ({_money(fees + biz)}) are taken to be in its sales on the "
                           f"statements ({_money(sales + other)}), so not counted again")
    expenses = ZERO
    for line in sorted({v for k, v in T2125_LINES.items() if k not in ("sales", "other-income", "meals", "vehicle")}):
        keys = [k for k, v in T2125_LINES.items() if v == line]
        amt, refs = total(*keys)
        expenses += c.put(B, line, T2125_LABELS[line], -amt,
                          f"the statements' lines placed on {', '.join(keys)} (money out)", refs)
    meals, rm = total("meals")
    share = amount("meals_share")
    expenses += c.put(B, "8523", T2125_LABELS["8523"], -meals * share,
                      f"{_pct(share)} of the lines placed on meals ({_money(-meals)})", rm)
    cca = _cca(c, "business", ret, last, capital, amount, sales_tax)
    vehicle_cca = sum((r["claim"] for r in cca if r["class"] in ("10", "10.1")), ZERO)
    car, rc = total("vehicle")
    km, all_km = _dec(ret.get("vehicle_business_km"), ZERO), _dec(ret.get("vehicle_total_km"), ZERO)
    if car or vehicle_cca:
        if km and all_km:
            use = min(km / all_km, Decimal(1))
            expenses += c.put(B, "9281", T2125_LABELS["9281"], (-car + vehicle_cca) * use,
                              f"the business's share by kilometres ({_plain(km)} of {_plain(all_km)}) of the vehicle "
                              f"lines ({_money(-car)}) and the vehicle's CCA ({_money(vehicle_cca)})", rc)
        else:
            c.reasons.append(f"Vehicle costs of {_money(-car + vehicle_cca)} not claimed: the kilometres driven for "
                             f"the business and in all are not on file")
            for row in cca:  # no CCA claimed on the vehicle: its UCC carries on whole
                if row["class"] in ("10", "10.1"):
                    row["closing_ucc"] += row["claim"]
                    row["claim"] = ZERO
                    row["rule"] += "; not claimed (no kilometres on file)"
    other_cca = sum((r["claim"] for r in cca if r["class"] not in ("10", "10.1")), ZERO)
    expenses += c.put(B, "9936", T2125_LABELS["9936"], other_cca, "the CCA of the business's classes (other than "
                      "vehicles: their CCA is in motor vehicle expenses, by kilometres)")
    expenses = c.put(B, "9368", T2125_LABELS["9368"], expenses, "the expense lines added up", keep=True)
    before = c.put(B, "9369", T2125_LABELS["9369"], gross - expenses, "line 8299 less line 9368", keep=True)
    home, rh = total(*HOME_COSTS)
    if home:
        office, area = _dec(ret.get("office_area"), ZERO), _dec(ret.get("home_area"), ZERO)
        if office and area:
            costs = -home * min(office / area, Decimal(1))
            claim = min(costs, max(before, ZERO))
            if claim < costs:
                c.notes.append(f"Business use of home of {_money(costs - claim)} is not claimed this year (it cannot "
                               f"make a business loss): carried forward to next year")
            c.put(B, "9945", T2125_LABELS["9945"], claim, f"the home's costs ({_money(-home)}) by the office's share "
                  f"of the home ({_plain(office)} of {_plain(area)}), up to line 9369", rh)
        else:
            c.reasons.append(f"Home costs of {_money(-home)} not claimed: the office's and the home's areas are not "
                             f"on file")
    net = c.put(B, "9946", T2125_LABELS["9946"], before - c.get(B, "9945"), "line 9369 less line 9945", keep=True)
    if gross > 30000 or "gst-hst" in totals:
        c.notes.append("GST/HST: sales over $30,000 a year, or GST/HST on the statements: the client may have to be "
                       "registered; the GST/HST return is its own work, and sales here are taken without the tax")
    kind = ret.get("business_income_type")
    if not kind:
        c.notes.append("The kind of self-employment (a business, a profession or commissions) is not answered: worked "
                       "out as a business, on line 13500")
    elif kind == "professional":
        c.reasons.append("A professional: work done and not billed by year end is income too (it cannot be "
                         "deferred), and bank statements do not show it: the reviewer adds it")
    c.reasons.append("Self-employed: the T2125 is worked out from the categorised statements; the reviewer checks how "
                     "the lines were placed")
    c.cca_rows += cca
    return gross, net, rs + ro + frefs + brefs


def _t776(c, ret, placed, last, amount, sales_tax) -> tuple[Decimal, Decimal, list] | None:
    """Rental income (T776) from the categorised statements' lines, at the client's share: (gross rents, net income,
    the statements); None when there is none."""
    totals, capital, _, _ = placed
    if not any(cat in totals for cat in SCHEDULE_CATEGORIES["rental"]):
        if ret.get("rental"):
            c.not_worked_out.append("Rents out property, with no rental statements of the year on file: the T776 is "
                                    "not worked out")
        return None
    R = "T776"
    share = _dec(ret.get("rental_share"), Decimal(100)) / 100
    words = "" if share == 1 else f", at the client's share ({_plain(share * 100)}%)"
    if share != 1:
        c.notes.append(f"The rental is the client's at {_plain(share * 100)}%: its rents, expenses and CCA are their "
                       f"share; a co-owner reports the rest")
    rent, rr = totals.get("rent-received", [ZERO, []])
    c.put(R, "8141", T776_LABELS["8141"], rent * share, "the statements' lines placed on rent received" + words, rr)
    gross = c.put(R, "8299", T776_LABELS["8299"], rent * share, "line 8141", rr, keep=True)
    expenses, refs = ZERO, list(rr)
    for line in sorted({v for k, v in T776_LINES.items() if k != "rent-received"}):
        keys = [k for k, v in T776_LINES.items() if v == line]
        amt = sum((totals[k][0] for k in keys if k in totals), ZERO)
        got = [r for k in keys if k in totals for r in totals[k][1]]
        refs += got
        expenses += c.put(R, line, T776_LABELS[line], -amt * share,
                          f"the statements' lines placed on {', '.join(keys)} (money out){words}", got)
    expenses = c.put(R, "9368", T776_LABELS["9368"], expenses, "the expense lines added up", keep=True)
    before = c.put(R, "9369", T776_LABELS["9369"], gross - expenses, "line 8299 less line 9368", keep=True)
    cca = _cca(c, "rental", ret, last, capital, amount, sales_tax, share)
    room = max(before, ZERO)  # CCA cannot make (or add to) a rental loss
    for row in cca:
        if row["claim"] > room:
            row["closing_ucc"] += row["claim"] - room
            row["claim"] = room
            row["rule"] += ", up to the rental's income before CCA (it cannot make a loss)"
        room -= row["claim"]
    c.put(R, "9936", T776_LABELS["9936"], sum((r["claim"] for r in cca), ZERO),
          "the CCA of the rental's classes, up to its income before CCA")
    net = c.put(R, "9946", T776_LABELS["9946"], before - c.get(R, "9936"), "line 9369 less line 9936", keep=True)
    c.reasons.append("Rental income: the T776 is worked out from the categorised statements; the reviewer checks how "
                     "the lines were placed")
    c.cca_rows += cca
    return gross, net, refs


def _not_worked_out(c, ret, now):
    """What this calculation leaves to a person, from the client's answers and their slips."""
    out = c.not_worked_out
    if ret.get("province_dec31") == "other":
        out.append("Lived outside Nova Scotia on December 31: that province's tax is not worked out here")
    if ret.get("moved_province"):
        out.append("Moved between provinces in the year")
    if ret.get("resident_all_year") is False:
        out.append("Not resident in Canada all year: a part-year or non-resident return")
    if ret.get("deceased_on"):
        out.append(f"A final return: the taxpayer died on {ret['deceased_on']}")
    if ret.get("foreign_income"):
        out.append("Foreign income, and the foreign tax credit on it (T2209)")
    if ret.get("sold_property"):
        out.append("Property sold in the year (other than securities on a T5008): its gain, or the principal "
                   "residence designation (T2091)")
    if ret.get("pension_split"):
        out.append("Pension income split with the spouse (T1032)")
    for s in now:
        b = slip_boxes(s)
        for box in FOREIGN_BOXES.get(s.get("slip_type"), ()):
            if _num(b, box):
                out.append(f"{slip_key(s)} has foreign income or tax (box {box}): the foreign tax credit (T2209)")
                break
        if s.get("slip_type") == "T4E" and _num(b, "30"):
            out.append(f"{slip_key(s)} has EI benefits repaid (box 30): a deduction on line 23200")
        if s.get("slip_type") == "other":
            c.reasons.append(f"A document of no known kind ({slip_key(s)}) is on file for the year: the reviewer "
                             f"checks whether it changes the return")


def _ei_repayment(c, now, before, F) -> tuple[Decimal, list]:
    """The EI benefits to repay (line 23500, worked out before the OAS repayment): on each T4E whose repayment rate (box
    7) is 30%, that share of the less of its regular benefits (box 15) and net income before adjustments over the
    year's threshold; and the slips."""
    over = before - F("ei_repayment_threshold")
    slips = [s for s in now if s.get("slip_type") == "T4E"]
    if over <= 0 or not slips:
        return ZERO, []
    share, regular, refs = F("ei_repayment_rate"), ZERO, []
    for s in slips:
        b = slip_boxes(s)
        rate = _dec(str(b.get("7", "")).replace("%", "").strip())
        if rate == 0:
            continue
        if rate is None or rate != share * 100:
            c.not_worked_out.append(f"{slip_key(s)}: net income is over {_money(F('ei_repayment_threshold'))}, and its "
                                    f"repayment rate (box 7) is not read as {_pct(share)} or 0%: the EI to repay "
                                    f"(line 23500)")
        elif _num(b, "15") is None:
            c.not_worked_out.append(f"{slip_key(s)}: its regular benefits (box 15) are not read: the EI to repay "
                                    f"(line 23500)")
        else:
            regular += _num(b, "15")
            refs.append(_slip_ref(s))
    return _cents(share * min(regular, over)), refs


def _eligible_dependant(c, ret, status, children) -> Decimal | None:
    """The eligible dependant's net income when the amount for one is claimed (line 30400, Nova Scotia's 58160); None
    when it is not. It needs no spouse or partner; one with support paid, custody shared or an impairment is a
    person's."""
    claim = ret.get("eligible_dependant")
    if claim is None and status in ALONE and children:
        c.not_worked_out.append("A single parent: whether a child is claimed as an eligible dependant (line 30400, and "
                                "Nova Scotia's) is not answered")
    if not claim:
        return None
    if status in COUPLE:
        c.notes.append("An eligible dependant (line 30400) needs no spouse or partner living with you or supported by "
                       "you: not claimed")
        return None
    if ret.get("dependant_special"):
        c.not_worked_out.append("An eligible dependant with support paid, custody shared or an impairment: whether "
                                "line 30400 is claimed, and the caregiver amounts")
        return None
    income = _dec(ret.get("dependant_net_income"))
    if income is None:
        c.reasons.append("The eligible dependant's net income is not on file: line 30400 is not claimed")
    return income


def _minimum_tax(c, F, ti, basic_tax, last) -> tuple[Decimal, Decimal]:
    """The alternative minimum tax (T691): the federal tax to pay (the minimum amount when it is more than the basic
    federal tax, else that), and the additional tax it is (carried forward, and Nova Scotia's share is added). Worked
    out when the adjusted taxable income is over the exemption."""
    T, S1, A = "T1", "Schedule 1", "T691"
    if any(r.get("schedule") == A and r.get("line") == "carryover" and _dec(r.get("amount"))
           for r in (last or {}).get("lines") or []):
        c.reasons.append("Last year's return paid minimum tax: its carryover (line 40427) is not claimed here; the "
                         "reviewer claims it")
    interest = c.get("T776", "8710")
    carrying = max(c.get("T776", "9936") + interest - max(c.get("T776", "9369") + interest, ZERO), ZERO)
    untaxed = max(c.get("Schedule 3", "19900"), ZERO) - c.get(T, "12700")
    deducted = c.sum(T, "21200", "21400", "22200", "22215")
    other = c.get(T, "12010")
    gross_up = (c.get(T, "12000") - other) * F("amt_dividend_eligible") + other * F("amt_dividend_other")
    adjusted = _cents(max(ti + carrying + untaxed + deducted * F("amt_deduction_share") - gross_up, ZERO))
    exemption = F("amt_exemption")
    if adjusted <= exemption:
        return basic_tax, ZERO
    if c.get(T, "25300"):
        c.not_worked_out.append("Net capital losses of other years claimed where the minimum tax (T691) may apply: "
                                "only part of them counts for it")
    c.put(A, "adjusted", "Adjusted taxable income", adjusted,
          f"line 26000, with the untaxed part of capital gains ({_money(untaxed)}), "
          f"{_pct(F('amt_deduction_share'))} of lines 21200 to 22215 ({_money(deducted)}) and a rental's loss from "
          f"CCA and interest ({_money(carrying)}), less the dividend gross-up ({_money(gross_up)})", keep=True)
    c.put(A, "exemption", "Basic exemption", exemption, "the year's exemption", keep=True)
    gross = c.put(A, "gross", "Gross minimum amount", (adjusted - exemption) * F("amt_rate"),
                  f"{_pct(F('amt_rate'))} of the adjusted taxable income over the exemption", keep=True)
    credits = c.put(A, "credits", "Credits allowed against it",
                    c.get(S1, "33800") * F("amt_credit_share") + c.get(S1, "34900") * F("amt_donation_share"),
                    f"{_pct(F('amt_credit_share'))} of line 33800 and {_pct(F('amt_donation_share'))} of line 34900")
    minimum = c.put(A, "minimum", "Minimum amount", max(gross - credits, ZERO), "the gross amount less the credits",
                    keep=True)
    c.put(A, "basic-tax", "Basic federal tax", basic_tax, "line 40400 less lines 35000 and 40425", keep=True)
    if minimum <= basic_tax:
        return basic_tax, ZERO
    extra = c.put(A, "carryover", "Additional tax for the minimum tax", minimum - basic_tax,
                  "the minimum amount less the basic federal tax: it can be carried forward seven years")
    c.reasons.append(f"The alternative minimum tax applies ({_money(extra)} more federal tax, carried forward seven "
                     f"years): the reviewer checks T691")
    return minimum, extra


def _workers_benefit(c, ret, now, F, status, birth, year, has_child, ni, spouse_ni) -> None:
    """The basic Canada workers benefit (Schedule 6, line 45300) for a resident of 19 or older (or with a spouse or a
    child), not a full-time student unless with a child. A couple's needs the spouse's net and working income."""
    T, S6 = "T1", "Schedule 6"
    own = c.get(T, "10100") + sum((max(c.get(T, ln), ZERO) for ln in ("13500", "13700", "13900")), ZERO)
    couple = status in COUPLE
    young = birth[:4].isdigit() and year - int(birth[:4]) < 19
    if ret.get("resident_all_year") is False or (young and not couple and not has_child):
        return
    student = ret.get("full_time_student")
    if student is None:  # full-time months on a T2202: more than 13 weeks is more than three
        student = sum((_num(slip_boxes(s), "26") or ZERO for s in now if s.get("slip_type") == "T2202"), ZERO) > 3
    if student and not has_child:
        return
    family = couple or has_child
    maximum, start = (F("cwb_max_family"), F("cwb_phase_family")) if family else \
        (F("cwb_max_single"), F("cwb_phase_single"))
    spouse_work = _dec(ret.get("spouse_working_income"))
    if couple and (spouse_ni is None or spouse_work is None):
        out_at = start + maximum / F("cwb_phase_rate") if F("cwb_phase_rate") else start
        if own and ni - F("cwb_secondary_max") < out_at:
            c.reasons.append("Canada workers benefit: the spouse's working income and net income are not both on file; "
                             "it is not worked out")
        return
    working = own + (spouse_work if couple else ZERO)
    if working <= F("cwb_base"):
        return
    exempt = ZERO
    if couple:  # the spouse who works for less: some of their working income is not counted
        lower = (own, ni) if own <= spouse_work else (spouse_work, spouse_ni)
        exempt = max(min(lower[0], lower[1], F("cwb_secondary_max")), ZERO)
    adjusted = max(max(ni, ZERO) + (spouse_ni if couple else ZERO) - exempt, ZERO)
    benefit = max(min(F("cwb_rate") * (working - F("cwb_base")), maximum)
                  - F("cwb_phase_rate") * max(adjusted - start, ZERO), ZERO)
    if not _cents(benefit):
        return
    c.put(S6, "working-income", "Family working income", working,
          "employment and self-employment income" + (", with the spouse's" if couple else ""), keep=True)
    if exempt:
        c.put(S6, "secondary", "Secondary earner exemption", exempt,
              f"the lower working spouse's working or net income, up to {_money(F('cwb_secondary_max'))}")
    c.put(S6, "family-net", "Adjusted family net income", adjusted,
          "net income" + (", with the spouse's, less the secondary earner exemption" if couple else ""), keep=True)
    c.put(S6, "benefit", "Basic Canada workers benefit", benefit,
          f"{_pct(F('cwb_rate'))} of working income over {_money(F('cwb_base'))}, up to {_money(maximum)}, less "
          f"{_pct(F('cwb_phase_rate'))} of adjusted net income over {_money(start)} "
          f"({'family' if family else 'single'} amounts)", keep=True)
    c.put(T, "45300", "Canada workers benefit", benefit, "Schedule 6")
    c.notes.append("Canada workers benefit: check CRA's account for advance payments (RC210), added back on line "
                   "41500, and for the disability tax credit, which adds the disability supplement")
    if couple:
        c.notes.append("Canada workers benefit: the spouse is taken not to have been a full-time student or in prison, "
                       "and only one of the couple claims it")


def t1_calculate(ret: dict, slips: list[dict], statements=(), client: dict | None = None, rates: dict | None = None,
                 last: dict | None = None) -> dict:
    """The return worked out line by line (see T1 CALCULATION): ``lines`` (each form's lines, its amount, how and
    from what), ``cca`` (each class), ``figures`` (total, net and taxable income, tax deducted, total payable and the
    refund: negative, a balance owing), the ``reasons`` it is over the risk line, ``notes`` for the reviewer, and what
    it did not work out (``not_worked_out``: a person drafts it). ``rates`` are the year's (tax_rates), each on file
    (estimate checks); ``last`` is last year's return (its UCC)."""
    year = int(ret.get("year") or 0)
    rates, client = rates or {}, client or {}
    fed, prov, cpp, cpp2, ei = (rates.get(n) or {} for n in ("federal", "province", "cpp", "cpp2", "ei"))

    def F(name):  # one of the year's federal amounts (every one is on file: missing_rates)
        return _amt(fed, name) or ZERO

    def P(name):  # ...and Nova Scotia's
        return _amt(prov, name) or ZERO

    c = _Lines()
    c.cca_rows = []
    now, noa = _calc_slips(slips, year)
    noa_boxes = slip_boxes(noa) if noa else {}
    status = ret.get("marital_status") or client.get("marital_status")
    couple = status in COUPLE
    spouse_ni = _dec(ret.get("spouse_net_income"))
    under7, older = int(ret.get("children_under_7") or 0), int(ret.get("children_7_to_16") or 0)
    birth = str(client.get("birth_date") or "")
    senior = birth[:4].isdigit() and year - int(birth[:4]) >= 65
    _not_worked_out(c, ret, now)
    dependant = _eligible_dependant(c, ret, status, under7 + older)
    if not ret.get("questions_answered_on"):
        c.notes.append(f"The client has not answered the questions about their year: worked out as "
                       f"{status or 'single'}, living in Nova Scotia all year, resident in Canada, with no children")
    placed = _placed(statements, year)
    totals, _, asked, waiting = placed
    schedules = [s for s, on in (("business", ret.get("self_employed") or client.get("self_employed")),
                                 ("rental", ret.get("rental"))) if on]
    receipts = [r for r in waiting if r.get("resourceType") == "Receipt"]
    entries = [r for r in waiting if r.get("resourceType") == "JournalEntry"]
    waiting = [st for st in waiting if st.get("resourceType") not in ("Receipt", "JournalEntry")]
    unread = [st for st in waiting if st.get("status") == "unread"]
    if schedules and entries:
        c.not_worked_out.append(f"{len(entries)} journal entr{'y' if len(entries) == 1 else 'ies'} of the year not "
                                f"posted yet: the schedules wait for them")
    if schedules and len(waiting) > len(unread):
        c.not_worked_out.append(f"{len(waiting) - len(unread)} statement(s) of the year not categorised yet: the "
                                f"schedules wait for them")
    if schedules and unread:
        c.not_worked_out.append(f"{len(unread)} statement(s) of the year could not be read here (a PDF whose lines do "
                                f"not add up to its balances, or cannot be told apart): the schedules wait for the "
                                f"bank's export of each (a CSV or OFX file), or a person sets it aside")
    if schedules and receipts:
        c.not_worked_out.append(f"{len(receipts)} receipt(s) of the year not read or placed yet: the schedules wait "
                                f"for them")
    if asked:
        c.not_worked_out.append(f"{asked} statement line(s) or receipt(s) asked about and not placed yet: a "
                                f"bookkeeper places them")
    business = _t2125(c, ret, now, placed, last, F, rates.get("sales_tax"))
    rental = _t776(c, ret, placed, last, F, rates.get("sales_tax"))

    # ---- income (T1, step 2)
    T = "T1"
    emp, re_ = _boxes(now, "T4", "14")
    c.put(T, "10100", "Employment income", emp, "T4 box 14", re_)
    v, r_ = _boxes(now, "T4A-OAS", "18")
    c.put(T, "11300", "Old age security pension", v, "T4A(OAS) box 18", r_)
    v, r_ = _boxes(now, "T4A-P", "20")
    c.put(T, "11400", "CPP benefits", v, "T4A(P) box 20", r_)
    a, ra = _boxes(now, "T4A", "16", "24")
    b, rb = _boxes(now, "T3", "31")
    c.put(T, "11500", "Other pensions and superannuation", a + b, "T4A boxes 16 and 24, T3 box 31", ra + rb)
    v, r_ = _boxes(now, "T4E", "14")
    c.put(T, "11900", "Employment insurance benefits", v, "T4E box 14", r_)
    up_e, up_o = 1 + F("gross_up_eligible"), 1 + F("gross_up_other")
    elig = other = ZERO
    drefs = []
    for s in now:
        if s.get("slip_type") not in ("T5", "T3"):
            continue
        bx = slip_boxes(s)
        te, ae, to, ao = ("25", "24", "11", "10") if s["slip_type"] == "T5" else ("50", "49", "32", "23")
        e = _num(bx, te) if _num(bx, te) is not None else (_num(bx, ae) or ZERO) * up_e
        o = _num(bx, to) if _num(bx, to) is not None else (_num(bx, ao) or ZERO) * up_o
        if e or o:
            elig, other = elig + e, other + o
            drefs.append(_slip_ref(s))
    c.put(T, "12000", "Taxable dividends (eligible and other)", elig + other,
          f"T5 boxes 25 and 11, T3 boxes 50 and 32 (the actual dividends grossed up by {_pct(up_e - 1)} and "
          f"{_pct(up_o - 1)} when only they are read)", drefs)
    c.put(T, "12010", "Taxable dividends other than eligible", other, "T5 box 11, T3 box 32", drefs)
    v, r_ = _boxes(now, "T5", "13", "14", "17")
    c.put(T, "12100", "Interest and other investment income", v, "T5 boxes 13, 14 and 17", r_)
    if rental:
        c.put(T, "12599", "Gross rental income", rental[0], "T776 line 8299", rental[2])
        c.put(T, "12600", "Net rental income (loss)", rental[1], "T776 line 9946", rental[2])
    # Schedule 3: capital gains
    S3 = "Schedule 3"
    gain, grefs = ZERO, []
    for s in now:
        if s.get("slip_type") != "T5008":
            continue
        bx = slip_boxes(s)
        proceeds, cost = _num(bx, "21"), _num(bx, "20")
        if proceeds is None:
            continue
        if cost is None:
            c.not_worked_out.append(f"{slip_key(s)} has no cost (box 20): the shares' adjusted cost base comes from "
                                    f"the client's records")
            continue
        gain += proceeds - cost
        grefs.append(_slip_ref(s))
    if grefs:
        c.notes.append("Each T5008's cost (box 20) is taken as the adjusted cost base of what was sold: the reviewer "
                       "checks it against the client's records")
    c.put(S3, "13200", "Publicly traded shares and units: gain (or loss)", gain,
          "T5008 box 21 (proceeds) less box 20 (cost)", grefs)
    a, ra = _boxes(now, "T5", "18")
    b, rb = _boxes(now, "T3", "21")
    c.put(S3, "17400", "Capital gains from T3 and T5 slips", a + b, "T5 box 18, T3 box 21", ra + rb)
    gains = c.put(S3, "19900", "Total capital gains (or losses)", gain + a + b, "lines 13200 and 17400",
                  grefs + ra + rb, keep=bool(grefs or ra or rb))
    incl = F("capital_inclusion")
    if gains < 0:
        c.notes.append(f"A net capital loss of {_money(-gains)} this year: not claimed against other income; it is "
                       f"carried back or forward")
    c.put(T, "12700", "Taxable capital gains", max(gains, ZERO) * incl,
          f"{_pct(incl)} of Schedule 3 line 19900 (none when a loss)", grefs + ra + rb)
    a, ra = _boxes(now, "T4A", "18", "26", "27", "28", "40", "42")
    b, rb = _boxes(now, "T3", "22", "26")
    c.put(T, "13000", "Other income", a + b, "T4A boxes 18, 26, 27, 28, 40 and 42; T3 boxes 22 and 26", ra + rb)
    gross_line, net_line, what = SELF_EMPLOYMENT[ret.get("business_income_type") or "business"]
    if business:
        c.put(T, gross_line, f"Gross {what} income", business[0], "T2125 line 8299", business[2])
        c.put(T, net_line, f"Net {what} income (loss)", business[1], "T2125 line 9946", business[2])
    v, r_ = _boxes(now, "T4A-OAS", "21")
    c.put(T, "14600", "Net federal supplements paid", v, "T4A(OAS) box 21", r_)
    total = c.put(T, "15000", "Total income", c.sum(T, "10100", "11300", "11400", "11500", "11900", "12000", "12100",
                                                    "12600", "12700", "13000", "13500", "13700", "13900", "14600"),
                  "lines 10100 to 14600 added up", keep=True)

    # ---- CPP and EI (Schedule 8): what the slips' employers deducted, to what was owed, and on self-employment
    S8 = "Schedule 8"
    ympe, ybe = _dec(cpp.get("max_earnings"), ZERO), _dec(cpp.get("basic_amount"), ZERO)
    rate = _dec(cpp.get("rate"), ZERO)
    base = _amt(cpp, "base_rate") or ZERO
    yampe, rate2 = _dec(cpp2.get("max_earnings"), ZERO), _dec(cpp2.get("rate"), ZERO)
    mie, ei_rate = _dec(ei.get("max_earnings"), ZERO), _dec(ei.get("rate"), ZERO)
    pens = ins = paid = paid2 = paid_ei = ZERO
    worked = []
    for s in now:
        if s.get("slip_type") != "T4":
            continue
        bx = slip_boxes(s)
        e14 = _num(bx, "14") or ZERO
        p = _num(bx, "26") if _num(bx, "26") is not None else e14
        i = _num(bx, "24") if _num(bx, "24") is not None else e14
        got = {k: _num(bx, k) for k in ("16", "16A", "18")}
        owed = {"16": max(min(p, ympe) - ybe, ZERO) * rate, "16A": max(min(p, yampe) - ympe, ZERO) * rate2,
                "18": min(i, mie) * ei_rate}
        for k, v in got.items():
            if v is None and owed[k]:
                got[k] = owed[k]
                worked.append(f"{slip_key(s)} box {k}")
        pens, ins = pens + p, ins + i
        paid, paid2, paid_ei = paid + (got["16"] or ZERO), paid2 + (got["16A"] or ZERO), paid_ei + (got["18"] or ZERO)
    if worked:
        c.notes.append(f"Not read from the slip, worked out from box 14 as the employer deducts it: "
                       f"{', '.join(worked)}")
    owed_cpp = max(min(pens, ympe) - ybe, ZERO) * rate
    owed_cpp2 = max(min(pens, yampe) - ympe, ZERO) * rate2
    owed_ei = min(ins, mie) * ei_rate
    cpp_emp, cpp2_emp, ei_emp = min(paid, owed_cpp), min(paid2, owed_cpp2), min(paid_ei, owed_ei)
    if pens:
        c.put(S8, "earnings", "CPP pensionable earnings (T4 box 26, or 14)", pens, "the T4s added up", re_)
        c.put(S8, "cpp-owed", "CPP contributions owed on them", owed_cpp,
              f"{_pct(rate)} of the earnings up to {_money(ympe)}, less the {_money(ybe)} exemption")
        c.put(S8, "cpp2-owed", "CPP2 contributions owed on them", owed_cpp2,
              f"{_pct(rate2)} of the earnings between {_money(ympe)} and {_money(yampe)}")
    se = max(c.sum(T, "13500", "13700", "13900"), ZERO)
    contributory = se2 = ZERO
    if se and rate:
        contributory = max(min(pens + se, ympe) - ybe - cpp_emp / rate, ZERO)
        se2 = max(max(min(pens + se, yampe) - ympe, ZERO) - (cpp2_emp / rate2 if rate2 else ZERO), ZERO)
        c.put(S8, "se-earnings", f"Self-employed earnings (T1 line {net_line})", se, f"T1 line {net_line}", keep=True)
        c.put(S8, "se-cpp", "CPP on self-employed earnings (both halves)", contributory * 2 * rate,
              f"{_pct(rate * 2)} of {_money(contributory)} (the earnings not covered by the T4s, up to "
              f"{_money(ympe)}, less the exemption)")
        c.put(S8, "se-cpp2", "CPP2 on self-employed earnings (both halves)", se2 * 2 * rate2,
              f"{_pct(rate2 * 2)} of {_money(se2)} (between {_money(ympe)} and {_money(yampe)})")

    # ---- deductions (T1, step 3)
    a, ra = _boxes(now, "T4", "20")
    b, rb = _boxes(now, "T4A", "32")
    c.put(T, "20700", "Registered pension plan deduction", a + b, "T4 box 20, T4A box 32", ra + rb)
    put_in, rr = _receipts(now, "RRSP")
    limit = _dec(ret.get("rrsp_limit"))
    limit = limit if limit is not None else _num(noa_boxes, "rrsp_limit")
    if put_in:
        if limit is None:
            c.reasons.append(f"RRSP contributions of {_money(put_in)} not deducted: the deduction limit is not on "
                             f"file (the client's answer, or last year's notice of assessment)")
        else:
            if put_in > limit:
                c.notes.append(f"RRSP contributions are {_money(put_in - limit)} over the deduction limit "
                               f"({_money(limit)}): the rest is not deducted this year (over by more than $2,000, a "
                               f"penalty tax: T1-OVP)")
            c.put(T, "20800", "RRSP deduction", min(put_in, limit),
                  f"the receipts ({_money(put_in)}), up to the deduction limit ({_money(limit)})", rr)
    v, r_ = _boxes(now, "T4", "44")
    c.put(T, "21200", "Union and professional dues", v, "T4 box 44", r_)
    care, rcare = _receipts(now, "childcare")
    if care:
        if not under7 + older:
            c.not_worked_out.append(f"Childcare of {_money(care)} with no children's ages on file: Form T778 limits "
                                    f"it by each child's age")
        else:
            earned = c.get(T, "10100") + se
            claim = min(care, F("childcare_under_7") * under7 + F("childcare_7_to_16") * older,
                        earned * 2 / 3)
            mine = total - c.sum(T, "20700", "20800", "21200")
            if couple and spouse_ni is None:
                c.reasons.append("Childcare: the spouse's net income is not on file; the spouse with the lower net "
                                 "income claims it (T778)")
            elif couple and spouse_ni < mine:
                c.notes.append(f"Childcare of {_money(care)} is the spouse's to claim: their net income "
                               f"({_money(spouse_ni)}) is the lower")
                claim = ZERO
            c.put(T, "21400", "Child care expenses", claim,
                  f"the least of the receipts ({_money(care)}), {_money(F('childcare_under_7'))} a child under 7 and "
                  f"{_money(F('childcare_7_to_16'))} a child 7 to 16, and two thirds of earned income", rcare)
    c.put(T, "22200", "CPP on self-employment: the employer's half", contributory * rate + se2 * rate2,
          "Schedule 8: the half of CPP and CPP2 on self-employed earnings an employer would pay")
    c.put(T, "22215", "Enhanced CPP contributions",
          (cpp_emp * (rate - base) / rate if rate else ZERO) + cpp2_emp + contributory * (rate - base) + se2 * rate2,
          f"Schedule 8: the enhanced part ({_pct(rate - base)} of {_pct(rate)}) of the CPP contributions, and CPP2",
          re_)
    c.put(T, "23300", "Total deductions", c.sum(T, "20700", "20800", "21200", "21400", "22200", "22215"),
          "lines 20700 to 23200 added up", keep=True)
    before = c.put(T, "23400", "Net income before adjustments", total - c.get(T, "23300"),
                   "line 15000 less line 23300", keep=True)
    ei_back, ei_refs = _ei_repayment(c, now, before, F)
    supplements = c.get(T, "14600")
    _, oas_refs = _boxes(now, "T4A-OAS", "18", "21")
    recovered = _boxes(now, "T4A-OAS", "20")[0]
    room = max(c.get(T, "11300") + supplements - recovered, ZERO)
    oas_back = _cents(min(max(before - ei_back - F("oas_threshold"), ZERO) * F("oas_rate"), room))
    how = []
    if ei_back:
        how.append(f"EI {_money(ei_back)}: {_pct(F('ei_repayment_rate'))} of the less of the regular benefits and net "
                   f"income over {_money(F('ei_repayment_threshold'))}")
    if oas_back:
        how.append(f"OAS {_money(oas_back)}: {_pct(F('oas_rate'))} of net income, less the EI repayment, over "
                   f"{_money(F('oas_threshold'))}, up to the OAS and supplements not already recovered")
    repaid = c.put(T, "23500", "Social benefits repayment", ei_back + oas_back, "; ".join(how) or "nothing to repay",
                   ei_refs + (oas_refs if oas_back else []))
    ni = c.put(T, "23600", "Net income", before - repaid, "line 23400 less line 23500", keep=True)
    if supplements and before > F("oas_threshold"):
        c.not_worked_out.append(f"Net federal supplements of {_money(supplements)} with net income over "
                                f"{_money(F('oas_threshold'))}: line 25000 allows only part of them")
    c.put(T, "25000", "Other payments deduction", supplements, "line 14600 (net federal supplements)")
    losses = _num(noa_boxes, "capital_losses")
    if c.get(T, "12700"):
        if losses is None:
            c.notes.append("No notice of assessment of last year on file with net capital losses: none of other "
                           "years are claimed against this year's gains")
        else:
            c.put(T, "25300", "Net capital losses of other years", min(losses, c.get(T, "12700")),
                  f"the notice of assessment's losses carried forward ({_money(losses)}), up to line 12700",
                  [_slip_ref(noa)])
    ti = c.put(T, "26000", "Taxable income", max(ni - c.sum(T, "25000", "25300"), ZERO),
               "line 23600 less lines 24400 to 25600", keep=True)

    # ---- federal credits (Schedule 1)
    S1 = "Schedule 1"
    fr = sorted(_dec(b["over"], ZERO) for b in fed.get("brackets") or [])
    low = _dec(fed.get("rate"), ZERO)
    bmax, bmin = _dec(fed.get("basic_amount"), ZERO), F("bpa_min")
    bpa = bmax
    if len(fr) >= 5 and fr[4] > fr[3]:
        bpa = bmax - (bmax - bmin) * min(max(ni - fr[3], ZERO), fr[4] - fr[3]) / (fr[4] - fr[3])
    bpa = c.put(S1, "30000", "Basic personal amount", bpa,
                f"{_money(bmax)}, less by net income from {_money(fr[3] if len(fr) > 3 else 0)} to "
                f"{_money(fr[4] if len(fr) > 4 else 0)} down to {_money(bmin)}", keep=True)
    if senior:
        c.put(S1, "30100", "Age amount",
              max(F("age_amount") - F("age_rate") * max(ni - F("age_threshold"), ZERO), ZERO),
              f"{_money(F('age_amount'))} less {_pct(F('age_rate'))} of net income over {_money(F('age_threshold'))} "
              f"(65 or older at the end of the year)")
    if couple:
        if spouse_ni is None:
            c.notes.append("The spouse's net income is not on file: no spouse or common-law partner amount (line "
                           "30300) is claimed")
        else:
            c.put(S1, "30300", "Spouse or common-law partner amount", max(bpa - spouse_ni, ZERO),
                  f"the basic personal amount less the spouse's net income ({_money(spouse_ni)})")
    if dependant is not None:
        c.put(S1, "30400", "Amount for an eligible dependant", max(bpa - dependant, ZERO),
              f"the basic personal amount less the dependant's net income ({_money(dependant)})")
    c.put(S1, "30800", "CPP contributions through employment (base)", cpp_emp * base / rate if rate else ZERO,
          f"the base part ({_pct(base)} of {_pct(rate)}) of the T4s' CPP, up to what was owed", re_)
    c.put(S1, "31000", "CPP on self-employment (base)", contributory * base,
          f"{_pct(base)} of the self-employed earnings CPP is paid on ({_money(contributory)})")
    c.put(S1, "31200", "EI premiums through employment", ei_emp,
          f"the T4s' EI premiums (box 18), up to {_pct(ei_rate)} of {_money(mie)}", re_)
    c.put(S1, "31260", "Canada employment amount", min(_dec(fed.get("employment_amount"), ZERO), c.get(T, "10100")),
          f"the lesser of {_money(fed.get('employment_amount'))} and line 10100")
    a, ra = _boxes(now, "T4A", "16")
    b, rb = _boxes(now, "T3", "31")
    annuity, ran = _boxes(now, "T4A", "24") if senior else (ZERO, [])
    eligible_pension = a + b + annuity
    c.put(S1, "31400", "Pension income amount", min(F("pension_amount"), eligible_pension),
          f"the lesser of {_money(F('pension_amount'))} and eligible pension income (T4A box 16, T3 box 31"
          f"{', T4A box 24 at 65 or older' if senior else ''}; not OAS or CPP)", ra + rb + ran)
    fed_tax = _tax(ti, fed)
    dtc = elig * F("dtc_eligible") + other * F("dtc_other")
    others = c.sum(S1, "30000", "30100", "30300", "30400", "30800", "31000", "31200", "31260", "31400")
    fees, rt = _receipts(now, "T2202")
    carried = _num(noa_boxes, "tuition_carryforward") or ZERO
    if fees + carried:  # as much as taxable income is over the other credit amounts (Schedule 11)
        claim = min(fees + carried, max(ti - others, ZERO))
        if claim < fees + carried:
            c.notes.append(f"Tuition of {_money(fees + carried - claim)} not needed this year: carried forward "
                           f"(Schedule 11), or up to $5,000 of this year's transferred to a parent")
        c.put(S1, "32300", "Tuition amount", claim, f"this year's tuition (T2202 box 24: {_money(fees)}) and last "
              f"year's carried forward ({_money(carried)}), up to taxable income less lines 30000 to 32200",
              rt + ([_slip_ref(noa)] if carried else []))
    med, rmed = _receipts(now, "medical")
    if med:
        c.put(S1, "33099", "Medical expenses", max(med - min(F("medical_rate") * ni, F("medical_floor")), ZERO),
              f"the receipts ({_money(med)}) less the lesser of {_pct(F('medical_rate'))} of net income and "
              f"{_money(F('medical_floor'))}", rmed)
    amounts = c.put(S1, "33500", "Federal non-refundable credit amounts",
                    others + c.sum(S1, "32300", "33099"), "lines 30000 to 33400 added up", keep=True)
    c.put(S1, "33800", "Credits at the lowest rate", amounts * low, f"{_pct(low)} of line 33500", keep=True)
    gifts, rg = _receipts(now, "donation")
    for kind, box in (("T4", "46"), ("T4A", "46"), ("T3", "48")):
        v, r_ = _boxes(now, kind, box)
        gifts, rg = gifts + v, rg + r_
    given = ZERO
    if gifts:
        given = min(gifts, F("donation_limit") * ni)
        if given < gifts:
            c.notes.append(f"Gifts of {_money(gifts - given)} are over {_pct(F('donation_limit'))} of net income: "
                           f"carried forward (up to five years)")
        first = min(given, F("donation_first"))
        top = min(given - first, max(ti - (fr[4] if len(fr) > 4 else ti), ZERO))
        c.put(S1, "34900", "Donations and gifts (Schedule 9)",
              first * low + (given - first - top) * F("donation_high") + top * F("donation_top"),
              f"{_pct(low)} of the first {_money(F('donation_first'))}, {_pct(F('donation_high'))} of the rest "
              f"({_pct(F('donation_top'))} of what is matched by taxable income in the top bracket); the gifts "
              f"({_money(given)}) up to {_pct(F('donation_limit'))} of net income", rg)
    if F("topup_rate") and len(fr) > 1:
        c.put(S1, "34990", "Top-up tax credit",
              F("topup_rate") * max(amounts + min(given, F("donation_first")) - fr[1], ZERO),
              f"{_pct(F('topup_rate'))} of the credit amounts (and the first {_money(F('donation_first'))} of "
              f"gifts) over {_money(fr[1])}")
    credits = c.put(S1, "35000", "Total federal non-refundable tax credits", c.sum(S1, "33800", "34900", "34990"),
                    "lines 33800, 34900 and 34990", keep=True)
    c.put(S1, "40400", "Federal tax on taxable income", fed_tax, "the year's federal brackets on line 26000",
          keep=True)
    c.put(S1, "40425", "Federal dividend tax credit", dtc,
          f"{_pct(F('dtc_eligible'))} of eligible and {_pct(F('dtc_other'))} of other taxable dividends", drefs)
    basic_tax = max(c.get(S1, "40400") - credits - c.get(S1, "40425"), ZERO)
    federal, minimum_extra = _minimum_tax(c, F, ti, basic_tax, last)
    if minimum_extra:
        c.put(T, "41700", "Federal tax: the minimum amount", federal, "T691: more than the basic federal tax")
    c.put(T, "42000", "Net federal tax", federal,
          "line 41700, the minimum amount (T691)" if minimum_extra
          else "line 40400 less lines 35000 and 40425 (not below nil)", keep=True)

    # ---- Nova Scotia (NS428)
    N = "NS428"
    p_low = _dec(prov.get("rate"), ZERO)
    supplement = max(P("bpa_supplement") - P("supplement_rate") * max(ti - P("supplement_threshold"), ZERO), ZERO)
    c.put(N, "58040", "Basic personal amount", _dec(prov.get("basic_amount"), ZERO) + supplement,
          f"{_money(prov.get('basic_amount'))}, and up to {_money(P('bpa_supplement'))} more, less "
          f"{_pct(P('supplement_rate'))} of taxable income over {_money(P('supplement_threshold'))}", keep=True)
    if senior:
        c.put(N, "58080", "Age amount",
              max(P("age_amount") - P("age_rate") * max(ni - P("age_threshold"), ZERO), ZERO)
              + max(P("age_supplement") - P("age_supplement_rate") * max(ti - P("supplement_threshold"), ZERO), ZERO),
              f"{_money(P('age_amount'))} less {_pct(P('age_rate'))} of net income over "
              f"{_money(P('age_threshold'))}, and the age supplement")
    if couple and spouse_ni is not None:
        c.put(N, "58120", "Spouse or common-law partner amount",
              max(P("spouse_base") + supplement - max(spouse_ni, P("spouse_floor")), ZERO),
              f"{_money(P('spouse_base'))} (and the supplement) less the spouse's net income")
    if dependant is not None:
        c.put(N, "58160", "Amount for an eligible dependant",
              max(P("spouse_base") + supplement - max(dependant, P("spouse_floor")), ZERO),
              f"{_money(P('spouse_base'))} (and the supplement) less the dependant's net income")
    months = int(ret.get("young_child_months") or 0)
    c.put(N, "58230", "Amount for young children", P("young_child_month") * months,
          f"{_money(P('young_child_month'))} a month a child was under 6 ({months})")
    c.put(N, "58240", "CPP contributions through employment (base)", c.get(S1, "30800"), "Schedule 1 line 30800")
    c.put(N, "58280", "CPP on self-employment (base)", c.get(S1, "31000"), "Schedule 1 line 31000")
    c.put(N, "58300", "EI premiums through employment", c.get(S1, "31200"), "Schedule 1 line 31200")
    c.put(N, "58360", "Pension income amount", min(P("pension_amount"), eligible_pension),
          f"the lesser of {_money(P('pension_amount'))} and eligible pension income", ra + rb + ran)
    if med:
        c.put(N, "58689", "Medical expenses", max(med - min(P("medical_rate") * ni, P("medical_floor")), ZERO),
              f"the receipts less the lesser of {_pct(P('medical_rate'))} of net income and "
              f"{_money(P('medical_floor'))}", rmed)
    p_amounts = c.put(N, "58800", "Nova Scotia non-refundable credit amounts",
                      c.sum(N, "58040", "58080", "58120", "58160", "58230", "58240", "58280", "58300", "58360",
                            "58689"),
                      "lines 58040 to 58689 added up", keep=True)
    c.put(N, "58840", "Credits at the lowest rate", p_amounts * p_low, f"{_pct(p_low)} of line 58800", keep=True)
    if given:
        first = min(given, F("donation_first"))
        c.put(N, "58969", "Donations and gifts", first * p_low + (given - first) * P("donation_high"),
              f"{_pct(p_low)} of the first {_money(F('donation_first'))}, {_pct(P('donation_high'))} of the rest",
              rg)
    p_credits = c.put(N, "61500", "Total Nova Scotia non-refundable tax credits", c.sum(N, "58840", "58969"),
                      "lines 58840 and 58969", keep=True)
    c.put(N, "61520", "Nova Scotia dividend tax credit", elig * P("dtc_eligible") + other * P("dtc_other"),
          f"{_pct(P('dtc_eligible'))} of eligible and {_pct(P('dtc_other'))} of other taxable dividends", drefs)
    c.put(N, "tax", "Nova Scotia tax on taxable income", _tax(ti, prov), "the year's Nova Scotia brackets on line "
          "26000", keep=True)
    c.put(N, "minimum-tax", "Additional tax for the minimum tax", minimum_extra * P("amt_share"),
          f"{_pct(P('amt_share'))} of the federal additional tax (T691)")
    after = c.put(N, "after-credits", "Nova Scotia tax after credits",
                  max(c.get(N, "tax") - p_credits - c.get(N, "61520"), ZERO) + c.get(N, "minimum-tax"),
                  "less lines 61500 and 61520, with the additional tax for the minimum tax", keep=True)
    depends = c.get(N, "58160") > 0  # claimed: the child it is for is not counted among the others
    children = max(under7 + older - 1, 0) if depends else under7 + older
    family = ni + ((spouse_ni or ZERO) if couple else ZERO)
    litr = P("litr_basic") + (P("litr_spouse") if couple or depends else ZERO) + P("litr_child") * children \
        - P("litr_rate") * max(family - P("litr_threshold"), ZERO)
    litr = c.put(N, "litr", "Low-income tax reduction", min(max(litr, ZERO), after),
                 f"{_money(P('litr_basic'))}, {_money(P('litr_spouse'))} for a spouse or eligible dependant and "
                 f"{_money(P('litr_child'))} for each other child, less {_pct(P('litr_rate'))} of family net income "
                 f"over {_money(P('litr_threshold'))}")
    if litr and couple:
        c.notes.append("Nova Scotia's low-income tax reduction is claimed here: only one of the couple claims it")
    if couple and spouse_ni is None:
        c.notes.append("The spouse's net income is not on file: Nova Scotia's low-income tax reduction is worked out "
                       "on the client's alone")
    aged = P("age_tax_credit") if senior and ti < P("age_tax_credit_income") else ZERO
    aged = c.put(N, "age-credit", "Age tax credit", min(aged, after - litr),
                 f"{_money(P('age_tax_credit'))} at 65 or older with taxable income under "
                 f"{_money(P('age_tax_credit_income'))}")
    c.put(T, "42800", "Nova Scotia tax", after - litr - aged, "NS428: after credits, the low-income tax reduction "
          "and the age tax credit", keep=True)

    # ---- refund or balance owing (T1, steps 6 and 7)
    c.put(T, "42100", "CPP on self-employment", c.get(S8, "se-cpp") + c.get(S8, "se-cpp2"), "Schedule 8")
    c.put(T, "42200", "Social benefits repayment", repaid, "line 23500")
    payable = c.put(T, "43500", "Total payable", c.sum(T, "42000", "42100", "42200", "42800"),
                    "lines 42000, 42100, 42200 and 42800", keep=True)
    deducted, rd = ZERO, []
    for s in now:
        if _dec(s.get("tax_deducted")):
            deducted += _dec(s["tax_deducted"])
            rd.append(_slip_ref(s))
    c.put(T, "43700", "Total income tax deducted", deducted, "the slips' income tax deducted (box 22)", rd, keep=True)
    c.put(T, "44800", "CPP overpayment", max(paid - owed_cpp, ZERO) + max(paid2 - owed_cpp2, ZERO),
          "the T4s' CPP and CPP2 over what was owed (Schedule 8)", re_)
    c.put(T, "45000", "EI overpayment", max(paid_ei - owed_ei, ZERO), "the T4s' EI over what was owed", re_)
    _workers_benefit(c, ret, now, F, status, birth, year, under7 + older > 0, ni, spouse_ni)
    c.put(T, "47600", "Tax paid by instalments", _dec(ret.get("instalments_paid"), ZERO), "the client's answer")
    paid_in = c.put(T, "48200", "Total credits", c.sum(T, "43700", "44800", "45000", "45300", "47600"),
                    "lines 43700 to 47900 added up", keep=True)
    refund = paid_in - payable
    if refund >= 0:
        c.put(T, "48400", "Refund", refund, "line 48200 less line 43500", keep=True)
    else:
        c.put(T, "48500", "Balance owing", -refund, "line 43500 less line 48200", keep=True)

    # ---- what a person looks at
    if ret.get("foreign_property"):
        c.reasons.append("Foreign property costing over $100,000 (T1135): filed with the return, by a person")
    if c.cca_rows:
        c.notes.append("CCA is claimed in full for each class (a rental's up to its income): a lower claim keeps more "
                       "UCC for later years")
    order = {f: i for i, f in enumerate(FORMS)}
    lines = sorted(c.rows, key=lambda r: order.get(r["schedule"], len(FORMS)))
    cca = [{**{k: v for k, v in r.items() if k != "sources"}} for r in c.cca_rows]
    figures = {"total_income": total, "net_income": ni, "taxable_income": ti, "tax_deducted": c.get(T, "43700"),
               "tax": payable, "total_payable": payable, "net_refund": refund}
    return {"figures": figures, "lines": lines, "cca": cca, "reasons": list(dict.fromkeys(c.reasons)),
            "notes": list(dict.fromkeys(c.notes)), "not_worked_out": list(dict.fromkeys(c.not_worked_out))}


def estimate(slips: list[dict], year: int, rates: dict, ret: dict | None = None, statements=(),
             client: dict | None = None, last: dict | None = None) -> dict:
    """The return's figures (t1_calculate's: total, net and taxable income, tax deducted, total payable, the refund)
    from the year's slips (and, with ``ret``, the client's answers and statements), worked out with that year's rates
    (tax_rates). Rates of another year, or missing, are refused: an estimate never borrows a year's rates."""
    missing = missing_rates(rates)
    if missing or any((rates.get(n) or {}).get("year") != year for n in T1_RATES):
        raise ValueError(f"no {year} rates on file for {', '.join(missing) or 'every kind'}: nothing is estimated")
    return t1_calculate({**(ret or {}), "year": year}, slips, statements, client, rates, last)["figures"]


# ------------------------------------------------------------------------------------------------ the export
FORM_TITLES = {"T1": "T1 General", "Schedule 1": "Schedule 1: federal tax", "NS428": "NS428: Nova Scotia tax",
               "Schedule 3": "Schedule 3: capital gains", "Schedule 6": "Schedule 6: Canada workers benefit",
               "Schedule 8": "Schedule 8: CPP on self-employment", "T691": "T691: alternative minimum tax",
               "T2125": "T2125: business income", "T776": "T776: rental income"}
CCA_FORMS = {"business": "T2125 Area A", "rental": "T776 Area A"}
CCA_COLUMNS = (("opening_ucc", "UCC at the start"), ("additions", "Bought this year"), ("claim", "CCA claimed"),
               ("closing_ucc", "UCC at the end"))
SUMMARY_LINES = (("T1", "15000", "Total income"), ("T1", "23600", "Net income"), ("T1", "26000", "Taxable income"),
                 ("T1", "43500", "Total payable"), ("T1", "43700", "Tax deducted"), ("T1", "48400", "Refund"),
                 ("T1", "48500", "Balance owing"))


def _cell(v) -> str:
    """Text for a spreadsheet's cell, kept as text: one that starts as a formula would (=, +, -, @) starts with '.
    A slip's issuer is what a client sent, read by a model: it is never a formula on the partner's machine."""
    s = re.sub(r"[\r\n\t]+", " ", "" if v is None else str(v))
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def _titled(refs: str, titles: dict) -> str:
    """A line's records, by their titles (``TaxSlip/x`` is ``T4 · Harbour Logistics Ltd. · 2025``)."""
    return ", ".join(titles.get(r.strip(), r.strip()) for r in (refs or "").split(", ") if r.strip())


def t1_export(ret: dict, client_name: str = "", titles: dict | None = None) -> tuple[bytes, str, str]:
    """The return as the hub worked it out, for the partner to key into the firm's certified tax software (the hub
    files nothing): a CSV of every line and each class's CCA (form, line, what, amount, how, from), and a summary's
    title and text for :func:`nova.pdf.render`. ``titles`` names each record a line came from. The same return
    always makes the same bytes, so the review signature covers the export it was given."""
    import csv
    import io
    titles = titles or {}
    lines, cca = ret.get("lines") or [], ret.get("cca") or []
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\r\n")
    out.writerow(["Form", "Line", "What", "Amount", "How", "From"])
    for r in lines:
        out.writerow([_cell(r.get("schedule")), _cell(r.get("line")), _cell(r.get("label")), f"{_cents(r['amount'])}",
                      _cell(r.get("rule")), _cell(_titled(r.get("sources") or r.get("source") or "", titles))])
    for r in cca:
        for col, what in CCA_COLUMNS:
            out.writerow([CCA_FORMS.get(r.get("schedule"), r.get("schedule")), _cell(f"Class {r.get('class')}"),
                          what, f"{_cents(r.get(col))}", _cell(r.get("rule") if col == "claim" else ""), ""])
    at = {(r.get("schedule"), r.get("line")): _cents(r["amount"]) for r in lines}
    who = client_name or "the client"
    title = f"T1 {ret.get('year') or ''} · {who}".strip()
    text = [f"# {title}", f"The return as Nova worked it out from the slips, statements and answers on file, line "
                          f"by line, for keying into the firm's certified tax software: Nova sends nothing to the "
                          f"CRA. {len(lines)} lines; each one's rule and the records it came from are in the CSV "
                          f"with it."]
    def code(rows):
        return "```\n" + "\n".join(rows) + "\n```"

    if ret.get("not_worked_out"):
        text += ["## Not worked out here: a person's",
                 "\n".join(f"- {n}" for n in str(ret["not_worked_out"]).splitlines() if n.strip())]
    text += ["## Summary", code([f"{ln:<7}{what:<52}{_money(at.get((f, ln), 0)):>20}"
                                 for f, ln, what in SUMMARY_LINES if (f, ln) in at or ln in ("15000", "26000")])]
    for form in [*FORM_TITLES, *sorted({r.get("schedule") for r in lines} - set(FORM_TITLES))]:
        rows = [r for r in lines if r.get("schedule") == form]
        if rows:  # a line named, not numbered (NS428's "after-credits") widens the column; the label gives way
            w = min(max(len(str(r.get("line"))) for r in rows), 14) + 1
            w = max(w, 7)
            text += [f"## {FORM_TITLES.get(form, form)}",
                     code([f"{str(r.get('line'))[:w - 1]:<{w}}{str(r.get('label') or '')[:59 - w]:<{59 - w}}"
                           f"{_money(r['amount']):>20}" for r in rows])]
    if cca:
        text += ["## Capital cost allowance",
                 code([f"{'Class':<14}{'At the start':>16}{'Bought':>16}{'Claimed':>16}{'At the end':>16}",
                       *(f"{(CCA_FORMS.get(r.get('schedule'), '')[:5] + ' ' + str(r.get('class')))[:13]:<14}"
                         + "".join(f"{_money(r.get(col)):>16}" for col, _ in CCA_COLUMNS) for r in cca)])]
    return buf.getvalue().encode("utf-8-sig"), title, "\n\n".join(text)


# The T1's states while its slips are gathered (organizer to the call about what is missing), and before it is drafted.
T1_GATHERING = ("organizer", "gathering", "chasing", "reminded", "slips-missing")
T1_BEFORE_DRAFT = (*T1_GATHERING, "comparing", "preparing")
# ...drafted and not filed yet (in review, or reviewed and with the client or the partner): a slip that comes now
# sends it back to be compared and drafted again.
T1_DRAFTED = ("in-review", "client-approval", "with-client", "t183-overdue", "client-signed")
T1_ASSESSED = ("assessment-differs", "assessed")


def _year_slips(slips, year):
    return [s for s in slips if s.get("resourceType") == "TaxSlip" and s.get("year") == year
            and s.get("status") == "extracted" and s.get("slip_type") not in ("NOA", "receipt")]


def _client_records(hub, client_ref, rtype):
    return hub.records.search(rtype, subject=client_ref, limit=None)


def _books(hub, client_ref):
    """The client's statements and receipts, and their chart of accounts and entries when their books are kept here:
    what their schedules are worked out from (:func:`_placed`)."""
    return [*_client_records(hub, client_ref, "Statement"), *_client_records(hub, client_ref, "Receipt"),
            *_client_records(hub, client_ref, "Account"), *_client_records(hub, client_ref, "JournalEntry")]


def _last_return(returns, year):
    return next((r for r in returns if r.get("resourceType") == "T1Return" and r.get("year") == year - 1
                 and r.get("status") in ("filed", *T1_ASSESSED)), None)


def compare(ret: dict, slips: list[dict], returns: list[dict], rates: dict, statements=(),
            client: dict | None = None) -> dict:
    """This year against last year: the risk line. Over it when a kind of income is new, a slip that came last year
    did not come, the refund changes by more than RISK_LINE_REFUND, or income by more than RISK_LINE_INCOME (and
    $10,000); for a client with no return of last year to compare with; for what the calculation itself flags
    (t1_calculate: self-employment, a rental, capital property, a deduction it could not take); and for a year whose
    rates (``rates``, tax_rates) are not all on file, when nothing is estimated (``estimate`` None) and a person works
    it out. With the return worked out: its ``lines``, ``cca``, ``notes`` for the reviewer and what it did not work
    out (``not_worked_out``: a person drafts it)."""
    year = ret.get("year")
    now, before = _year_slips(slips, year), _year_slips(slips, (year or 0) - 1)
    missing = missing_rates(rates)
    last = _last_return(returns, year or 0)
    calc = None
    if not missing:
        estimate([], year, rates)  # refuses rates of another year
        calc = t1_calculate(ret, slips, statements, client, rates, last)
    est = calc["figures"] if calc else None
    reasons = []
    if missing:
        reasons.append(f"No {year} rates on file ({', '.join(missing)}): nothing was estimated; a partner or manager "
                       f"enters them (Tax rates)")
    if last is None:
        reasons.append("No return of last year to compare with")
    kinds_before = {s.get("slip_type") for s in before}
    for kind in sorted({s.get("slip_type") for s in now if s.get("slip_type") in INCOME_SLIPS} - kinds_before):
        if last is not None:
            reasons.append(f"New income: {SLIP_WORDS.get(kind, kind)} ({kind})")
    for s in before:
        if not any(_key_matches(slip_key(s), n) for n in now):
            reasons.append(f"Last year's {slip_key(s)} did not come")
    last_refund = (last or {}).get("assessed_refund", (last or {}).get("net_refund"))
    if est and _dec(last_refund) is not None and abs(est["net_refund"] - _dec(last_refund)) > RISK_LINE_REFUND:
        reasons.append(f"Refund changes by {_money(abs(est['net_refund'] - _dec(last_refund)))} from last year "
                       f"({_money(last_refund)} to {_money(est['net_refund'])})")
    last_income = (last or {}).get("total_income")
    if est and _dec(last_income):
        change = est["total_income"] - _dec(last_income)
        if abs(change) > 10000 and abs(change) / _dec(last_income) > RISK_LINE_INCOME:
            reasons.append(f"Total income changes by {_money(change)} ({change / _dec(last_income):+.0%})")
    reasons += (calc or {}).get("reasons") or []
    if calc and calc["not_worked_out"]:
        reasons.append("Not worked out here, so a person drafts it: " + "; ".join(calc["not_worked_out"]))
    return {"over_line": bool(reasons), "reasons": reasons, "estimate": est, "slips": len(now),
            "counted": [f"TaxSlip/{s['id']}" for s in now if s.get("id")],
            "last_year": f"T1Return/{last['id']}" if last else None, "last_year_refund": last_refund,
            "last_year_income": last_income, "lines": (calc or {}).get("lines") or [],
            "cca": (calc or {}).get("cca") or [], "notes": (calc or {}).get("notes") or [],
            "not_worked_out": (calc or {}).get("not_worked_out") or []}


def _due_dates(pack, year: int, self_employed: bool) -> dict:
    """The return's deadlines from [[calendar.deadlines]] (T1 ones): filing, and the balance owing."""
    out = {}
    for d in (pack.calendar or {}).get("deadlines", []) if pack else []:
        if d.get("service") != "t1":
            continue
        when = date(year + 1, int(d["month"]), int(d["day"])).isoformat()
        if d["id"] == "t1-balance":
            out["balance_due_date"] = when
        elif d["id"] == "t1-filing-self-employed" and self_employed:
            out["due_date"] = when
        elif d["id"] == "t1-filing" and not (self_employed and "due_date" in out):
            out.setdefault("due_date", when)
    return out


def start_t1(engine, run, eng, actor) -> str:
    """A signed T1 engagement opens the year's T1 return (gathering), which its workflow then walks. A T1 is an
    individual's: a business's engagement for one opens nothing, and says why."""
    hub = engine.hub
    client_ref = _ref(eng["client"])
    if not hub.is_a(str(client_ref).split("/", 1)[0], "Individual"):
        raise ValueError(f"a T1 return is an individual's personal tax: {client_ref} is not an individual")
    have = [r for r in _client_records(hub, client_ref, "T1Return")
            if r.get("year") == eng["year"] and r.get("status") != "withdrawn"]
    if have:
        return f"T1Return/{have[0]['id']}"
    client = _read(hub, client_ref) or {}
    se = bool(client.get("self_employed"))
    rec = hub.create_record(actor, "T1Return", {
        "client": client_ref, "client_name": client.get("name") or "", "year": int(eng["year"]),
        "engagement": f"Engagement/{eng['id']}", "status": "gathering", "self_employed": se,
        **_due_dates(hub.pack, int(eng["year"]), se)}, run_id=run["id"])
    return f"T1Return/{rec['id']}"


ENGAGEMENT_STARTERS["t1"] = start_t1


def _set(hub, actor, ref, run, **values) -> dict:
    rec = _read(hub, ref)
    for k, v in values.items():
        rec[k] = v  # None clears the field
    return hub.update_record(actor, ref, rec, run_id=run["id"])


def act_t1_organizer_sent(engine, run, step, params, actor):
    """t1.organizer_sent: the organizer goes to the client; the return keeps what it expects and what is missing."""
    hub, ref = engine.hub, run["record"]
    expected = [str(x) for x in params.get("expected") or []]
    missing = [str(x) for x in params.get("missing") or []]
    _set(hub, actor, ref, run, expected_slips=expected, missing_slips=missing,
         slips_complete=bool(expected) and not missing)
    refresh_still_needed(hub, actor, run, ref)
    out = act_client_message(engine, run, step, {"channel": "email", "subject": params.get("subject"),
                                                 "body": params.get("body"), "drafted_by": params.get("drafted_by")},
                             actor)
    return {**out, "expected": len(expected), "missing": len(missing)}


def act_t1_slip_filed(engine, run, step, params, actor):
    """t1.slip_filed (a slip's run): the slip counts on the client's return for its year. A slip it was waiting for
    is no longer missing (all in: slips_complete); a notice of assessment is recorded on the return it assesses.

    A slip read after the return was drafted (one that came late, or one read again), and before it is filed,
    reopens it: the return goes back to be
    compared and drafted again with the slip in it (the slip is its review point, which the next draft answers
    first), the client's authorisation (T183) is cleared, and it is reviewed
    and authorised again before it can be filed. It is never left as a flag on a return someone could still file.
    One that comes after the filing was recorded is flagged for a person (the return may need an adjustment)."""
    hub = engine.hub
    slip = _read(hub, run["record"])
    client, year = _ref(slip.get("client")), slip.get("year")
    if slip.get("slip_type") == "receipt":
        return _slip_to_receipt(engine, run, actor, slip)
    returns = [r for r in _client_records(hub, client, "T1Return") if r.get("year") == year
               and r.get("status") != "withdrawn"]
    if not returns:
        return {"return": None, "summary": f"No {year} return is open for this client: kept on file."}
    ret = returns[0]
    ref = f"T1Return/{ret['id']}"
    if slip.get("slip_type") == "NOA":
        boxes = parse_boxes(slip.get("boxes"))
        _set(hub, actor, ref, run, noa_received=True, noa_date=str(boxes.get("date") or slip.get("received_on")
                                                                     or _today(engine).isoformat()),
             assessed_refund=_dec(slip.get("amount"), Decimal(0)),
             assessed_taxable_income=_dec(boxes.get("26000")))
        return {"return": ref, "notice": True, "summary": f"Notice of assessment recorded on {ref}."}
    slips = _year_slips(_client_records(hub, client, "TaxSlip"), year)
    if ret.get("status") in T1_BEFORE_DRAFT:
        expected = ret.get("expected_slips") or []
        missing = [k for k in expected if not any(_key_matches(k, s) for s in slips)]
        income_in = any(s.get("slip_type") in INCOME_SLIPS for s in slips)
        complete = (not missing) if expected else income_in
        # staff were to call the client about what was missing, and it came: the return goes on to be compared,
        # as it would have from waiting (the call's ``moves`` lets this through, and the call is withdrawn)
        on = {"status": "comparing"} if complete and ret.get("status") == "slips-missing" else {}
        _set(hub, actor, ref, run, missing_slips=missing, slips_complete=complete, **on)
        refresh_still_needed(hub, actor, run, ref)
        return {"return": ref, "missing": missing, "summary": f"{slip_key(slip)} counted on {ref}; "
                + (f"still missing: {', '.join(missing)}." if missing else "nothing expected is missing.")
                + (" It goes on to be compared and drafted." if on else "")}
    if ret.get("status") in T1_DRAFTED:
        why = f"a slip was read after the return was drafted: {slip_key(slip)}"  # a late slip, or one read again
        note = "\n".join(b for b in (str(ret.get("note") or "").strip(),
                                     f"Reopened {_today(engine).isoformat()}: {why}.") if b)
        # the return's own workflow lets this move through (its open work's ``moves``, its wait's ``until``): this
        # pass ends, and the next one compares and drafts it again (t1.reopen)
        _set(hub, actor, ref, run, status="comparing", t183_signed_on=None, t183_how=None, note=note,
             attention=f"Reopened: {why}", review_points=f"Count the slip read after the draft: {slip_key(slip)}.")
        return {"return": ref, "late": True, "reopened": True,
                "summary": f"{slip_key(slip)} came after {ref} was drafted: reopened, to be drafted, reviewed and "
                           f"authorised again."}
    _set(hub, actor, ref, run, attention=f"A slip came after the return was filed: {slip_key(slip)}. It may need "
                                         f"an adjustment (T1-ADJ).")
    return {"return": ref, "late": True, "reopened": False,
            "summary": f"{slip_key(slip)} came after {ref} was filed: flagged for a person."}


def _slip_to_receipt(engine, run, actor, slip) -> dict:
    """A slip read as a store's or a supplier's receipt (a photo sent on its own) is no slip: it becomes a Receipt of
    the client (its file and its words, the slip it was), which receipt-intake reads and places on the books. The slip
    counts on no return, and says what it became. One already a receipt is not made again."""
    hub = engine.hub
    sref = f"TaxSlip/{slip['id']}"
    had = next((r for r in _client_records(hub, _ref(slip.get("client")), "Receipt")
                if _ref(r.get("slip")) == sref and r.get("status") != "rejected"), None)
    if had:
        rref = f"Receipt/{had['id']}"
        return {"return": None, "receipt": rref, "summary": f"A receipt: already {hub.key_of(rref) or rref}."}
    rc = hub.create_record(actor, "Receipt", {
        "client": slip["client"], "status": "received", "source": slip.get("source") or "upload",
        "received_on": slip.get("received_on") or _today(engine).isoformat(), "file": slip.get("file"),
        "text": slip.get("text") or None, "document": slip.get("document") or None, "slip": sref,
        "note": f"Sent as {hub.key_of(sref) or sref}, read as a receipt."}, run_id=run["id"])
    rref = f"Receipt/{rc['id']}"
    note = "\n".join(b for b in (str(slip.get("note") or "").strip(),
                                 f"A receipt: kept as {hub.key_of(rref) or rref}, for the books.") if b)
    _set(hub, actor, sref, run, note=note)
    return {"return": None, "receipt": rref,
            "summary": f"A receipt, not a slip: kept as {hub.key_of(rref) or rref}, for the books."}


def act_t1_reopen(engine, run, step, params, actor):
    """t1.reopen: the return is back to be compared and drafted (a person reopened it for changes, or a slip came
    after it was drafted). What the client authorised was the return as it was: the T183 is cleared, so the return
    is reviewed, and authorised by the client, again before it can be filed. A return never drafted is here because
    its last slip came while staff were to call about it: it is drafted for the first time, and nothing is cleared."""
    hub, ref = engine.hub, run["record"]
    ret = _read(hub, ref)
    if not ret.get("draft_summary") and not ret.get("t183_signed_on"):
        return {"reopened": False, "cleared_t183": False,
                "summary": "The slips are in: it is compared with last year and drafted."}
    had = ret.get("t183_signed_on")
    _set(hub, actor, ref, run, t183_signed_on=None, t183_how=None)
    return {"reopened": True, "cleared_t183": bool(had),
            "summary": "Reopened for changes: it is drafted, reviewed and authorised by the client again."
                       + (f" The authorisation of {had} no longer stands." if had else "")}


def _export_files(hub, actor, ret: dict) -> dict:
    """The return's export (t1_export) as files on it: a CSV of its lines and a PDF summary, for the partner to key
    into the firm's tax software. Made with the lines, before the review, so the review signature covers them; none
    without lines (no rates, or nothing read yet)."""
    if not ret.get("lines"):
        return {"export_csv": None, "export_pdf": None}
    from nova import pdf
    refs = {s.strip() for r in ret["lines"] for s in (r.get("sources") or r.get("source") or "").split(", ")
            if re.fullmatch(r"[A-Za-z]\w*/[\w.:-]+", s.strip())}
    titles = {r: hub.title(rec) for r in sorted(refs) if (rec := _read(hub, r))}
    client = _read(hub, _ref(ret.get("client"))) or {}
    data, title, text = t1_export(ret, client.get("name") or (hub.title(client) if client else ""), titles)
    stem = f"T1-{ret.get('year')}-{re.sub(r'[^A-Za-z0-9]+', '-', client.get('name') or 'client').strip('-')}"
    return {"export_csv": hub.add_file(actor, "T1Return", data, f"{stem}.csv", "text/csv"),
            "export_pdf": hub.add_file(actor, "T1Return", pdf.render(title, text, "For keying into the firm's "
                                       "certified tax software: not a filed return"), f"{stem}.pdf",
                                       "application/pdf")}


def act_t1_compare(engine, run, step, params, actor):
    """t1.compare: this year against last year, and whether the draft is over the risk line (``over_line``). The
    return keeps the slips it counted (``slips``), each pinned as it is now: a signature on the return covers them,
    so a slip read again since leaves it not current."""
    hub, ref = engine.hub, run["record"]
    ret = _read(hub, ref)
    client = _ref(ret.get("client"))
    out = compare(ret, _client_records(hub, client, "TaxSlip"), _client_records(hub, client, "T1Return"),
                  tax_rates(hub, ret.get("year")), _books(hub, client), _read(hub, client))
    est = out["estimate"] or {}
    worked = {"lines": out.pop("lines") or None, "cca": out.pop("cca") or None,
              "not_worked_out": "\n".join(out["not_worked_out"]) or None}
    _set(hub, actor, ref, run, last_year_refund=out["last_year_refund"], slips=out["counted"],
         attention=("Over the risk line: " + "; ".join(out["reasons"]))[:2000] if out["over_line"] else None,
         net_income=est.get("net_income"), total_payable=est.get("total_payable"), **worked,
         **_export_files(hub, actor, {**ret, **worked}))
    if hub.pins_behind(hub.record_type("T1Return"), _read(hub, ref)):  # a slip kept from the last pass, read again
        hub.repin(actor, ref, "slips", run_id=run["id"])
    out["summary"] = ("Over the risk line: " + "; ".join(out["reasons"]) + ".") if out["over_line"] else \
        "Within the risk line: like last year."
    return out


def act_t1_filing_recorded(engine, run, step, params, actor):
    """t1.filing_recorded: check the filing a partner recorded. Nothing is sent to the CRA: the hub has no EFILE
    connector, and the return was filed from the firm's certified tax software. The step runs as the workflow; it
    refuses unless the last signature on the return is a person's, a partner's, saying it authorises filing, the
    client's authorisation (T183) is on the return, and the CRA's confirmation number and the date filed were
    recorded (the lifecycle already asks for all of these; this checks they were given). It writes neither: a
    confirmation number is never made up here. Dates that do not agree are flagged for a person, since the filing
    itself is done."""
    hub, ref = engine.hub, run["record"]
    ret = _read(hub, ref)
    signed = hub.db.events.find_one({"action": "record.signed", "subject": ref}, sort=[("seq", -1)])
    meaning = (((signed or {}).get("data") or {}).get("signed") or {}).get("meaning")
    signer = hub.member(signed["actor"]) if signed and hub.db.members.get(str(signed["actor"])) else {}
    if meaning != FILE_MEANING or signer.get("kind") != "person" or "partner" not in (signer.get("roles") or []):
        raise ValueError("t1.filing_recorded: the return is not signed for filing by a partner")
    if not ret.get("t183_signed_on"):
        raise ValueError("t1.filing_recorded: no T183 authorisation on the return")
    confirmation, filed_on = str(ret.get("efile_confirmation") or "").strip(), str(ret.get("filed_on") or "")
    if not confirmation or not filed_on:
        raise ValueError("t1.filing_recorded: the EFILE confirmation number and the date filed are not recorded")
    odd = []
    if filed_on > _today(engine).isoformat():
        odd.append(f"it is recorded as filed on {filed_on}, a day that has not come")
    if filed_on < str(ret["t183_signed_on"]):
        odd.append(f"it is recorded as filed on {filed_on}, before the client authorised it "
                   f"({ret['t183_signed_on']})")
    if odd:
        _set(hub, actor, ref, run, attention=("Check the filing dates: " + "; ".join(odd))[:2000])
    return {"confirmation": confirmation, "filed_on": filed_on, "signed_by": signer.get("id"),
            "summary": f"Filed on {filed_on} from the firm's tax software, as {signer.get('name') or 'a partner'} "
                       f"recorded: EFILE confirmation {confirmation}."
                       + (" Check the dates: " + "; ".join(odd) + "." if odd else "")}


def act_t1_invoice(engine, run, step, params, actor):
    ret = _read(engine.hub, run["record"]) or {}
    return act_invoice(engine, run, step, params, actor, description=f"Personal tax return (T1) {ret.get('year')}")


def act_t1_compare_noa(engine, run, step, params, actor):
    """t1.compare_noa: the assessment against the return as filed. A difference of a dollar or more goes to a
    person (``differs``)."""
    hub, ref = engine.hub, run["record"]
    ret = _read(hub, ref)
    diffs = []
    for mine, theirs, what in (("net_refund", "assessed_refund", "refund"),
                               ("taxable_income", "assessed_taxable_income", "taxable income")):
        if _dec(ret.get(mine)) is not None and _dec(ret.get(theirs)) is not None \
                and abs(_dec(ret[mine]) - _dec(ret[theirs])) >= 1:
            diffs.append(f"{what}: filed {_money(ret[mine])}, assessed {_money(ret[theirs])}")
    if diffs:
        _set(hub, actor, ref, run, attention=("The assessment differs: " + "; ".join(diffs))[:2000])
    else:
        _set(hub, actor, ref, run, attention=None, assessment_notes="Assessed as filed.")
    return {"differs": bool(diffs), "differences": diffs,
            "summary": ("Assessed differently: " + "; ".join(diffs) + ".") if diffs else "Assessed as filed."}


def prov_t1_last_year(engine, run, step, member):
    """provider t1-last-year: last year's return figures, for the draft and the review."""
    hub = engine.hub
    ret = _read(hub, run["record"]) or {}
    last = _last_return(_client_records(hub, _ref(ret.get("client")), "T1Return"), ret.get("year") or 0)
    if not last:
        return {}
    return {k: last.get(k) for k in ("year", "total_income", "taxable_income", "net_refund", "assessed_refund",
                                     "status", "filed_on")}


T1_ACTIONS = {"t1.organizer_sent": act_t1_organizer_sent, "t1.slip_filed": act_t1_slip_filed,
              "t1.compare": act_t1_compare, "t1.reopen": act_t1_reopen, "t1.filing_recorded": act_t1_filing_recorded,
              "t1.invoice": act_t1_invoice, "t1.compare_noa": act_t1_compare_noa}
T1_PROVIDERS = {"t1-last-year": prov_t1_last_year}

FINAL = re.compile(r"\b(filed|final|signed|approved by)\b", re.I)


DRAFT_FIGURES = ("total_income", "taxable_income", "tax_deducted", "net_refund")


def guard_t1_draft(values, ctxview):
    """Every reason the comparison gave is in the flags (the reviewer sees each), and a draft never says it is filed,
    final or signed. An agent's figures are the comparison's estimate, worked out from the slips read so far: it copies
    them, as it copies a slip's amount, and never adds up a document's text itself, so a document not read yet is not
    counted. With nothing estimated (no rates for the year), an agent does not draft. A person drafts from the firm's
    tax software, and may differ."""
    cmp = (ctxview.get("context") or {}).get("compare") or {}
    flags = str(values.get("flags") or "")
    problems = [f"flags must name: {r}" for r in cmp.get("reasons") or [] if r not in flags]
    problems += [f"{k} calls the draft filed, final or signed; it is a draft for review"
                 for k in ("draft_summary", "summary") if FINAL.search(str(values.get(k) or ""))]
    if (ctxview.get("by") or {}).get("kind") == "agent":
        est = cmp.get("estimate")
        if not est:
            problems.append("nothing was estimated (no rates on file for the year): escalate; a person drafts it")
        elif cmp.get("not_worked_out"):
            problems.append("the calculation left part of the return to a person (compare.not_worked_out: "
                            + "; ".join(cmp["not_worked_out"])[:300] + "): escalate; a person drafts it")
        else:
            problems += [f"{k} is {_money(values.get(k))}; the slips read so far give {_money(est.get(k))} "
                         f"(compare.estimate): copy that figure; a document not read yet is not counted"
                         for k in DRAFT_FIGURES if _dec(values.get(k)) != _dec(est.get(k))]
    return problems + guard_no_identifiers(values, ctxview)


# words an agent writing a picture's words uses about what it saw, never printed on a slip: a transcription that says
# the picture was hard to read is not a reading anyone can check, and goes to a person (a scan's [page N] lines are
# the hub's, where its pages begin)
UNSURE = re.compile(r"\[(?!page \d+\])[^\]\n]*\]|"
                    r"\b(?:blurr(?:y|ed)|unclear|illegible|unreadable|faded|smudged|legible enough|"
                    r"hard to (?:read|make out|see)|difficult to (?:read|make out|see)|can(?:not|'t) (?:read|make out|see)|"
                    r"partly|partially|not (?:sure|certain)|uncertain|possibly|probably|appears? to (?:be|read|say)|"
                    r"seems? to (?:be|read|say)|i think)\b", re.I)

# a reading's own field names, never printed on a document: in what an agent wrote of a picture, they are its own words
OWN_FIELD = re.compile(r"^[ \t]*(?:slip_type|tax_deducted|summary)[ \t]*:", re.I | re.M)


def guard_slip_extract(values, ctxview, hub=None):
    """The amount read is in the document's words, as printed: an agent copies numbers, never computes them. The words
    are the slip's text, read from its file when it was attached (a PDF's text); a photo has none, and its words are
    read first (the agent's model for reading documents writes them, and the hub puts them in ``text``) or the agent,
    shown it, writes them, as printed, before reading the slip from them: what it read is checked against those words,
    and words it wrote hold nothing of its own (a note that the picture was blurred, a guess): a picture it could not
    read clearly is escalated, and the fields it read are in their own fields, never in what it wrote. An agent reads
    only the words, so its slip and year are in them too: a document that does not say which slip it is, or for which
    year, goes to a person, who sees the document itself. Who issued it is always read (the skill asks for it), as a
    return's expected slips are named by it ('T5 · Scotiabank'). A T4 read from a photo is checked box by box against
    its words and its own arithmetic (:func:`t4_read_problems`)."""
    ctx = ctxview.get("context") or {}
    slip = next(iter(ctx.get("record:client-documents") or []), {})
    own, typed = str(slip.get("text") or "").strip(), str(values.get("text") or "").strip()
    agent = (ctxview.get("by") or {}).get("kind") == "agent"
    problems = []
    if agent and own and typed:
        problems.append("the slip's text was read from its file; leave text empty")
    if agent and not own and not typed and (ctx.get("file:file") or {}).get("picture"):
        problems.append("the slip is a picture: write its words in text, as printed, line by line, or escalate")
    unsure = UNSURE.search(typed) if agent and typed and not own else None
    if unsure:
        problems.append(f"text is the document's words as printed, nothing of your own, and you wrote "
                        f"{unsure.group(0)!r}: a picture you cannot read clearly is escalated, and a person reads it")
    dump = OWN_FIELD.search(typed) if agent and typed and not own else None
    if dump:
        problems.append(f"text is the document's words as printed, and you wrote {dump.group(0).strip()!r}, the name "
                        f"of a field: put what you read in its own field (slip_type, year, issuer, amount, "
                        f"tax_deducted, boxes), never in text")
    text = (own if agent and own else typed or own).replace(",", "")
    amt = values.get("amount")
    if text and _dec(amt) is not None:  # as printed: 1234.50 or 1234.5, never a sum of other boxes
        forms = {f"{abs(_dec(amt)):.2f}", _plain(abs(_dec(amt)))}
        if not any(f in text for f in forms):
            problems.append(f"the amount {amt} is not in the document's text; copy it as printed")
    if text and agent:
        kind, year = values.get("slip_type"), values.get("year")
        said = dict(SLIP_PATTERNS).get(kind) or (RECEIPT if kind == "receipt" else None)
        if said and not said.search(text) and not (kind == "receipt" and re.search(r"\btotal\b", text, re.I)):
            problems.append(f"the document's text does not say it is a {kind}; a document you cannot place is "
                            f"escalated to a person")
        if kind == "receipt" and TAX_RECEIPT.search(text):
            problems.append("a receipt for income tax purposes is a tax receipt (RRSP, donation, medical, childcare), "
                            "not a store's: read which, or escalate")
        if kind == "other" and _page_kind(text) == "receipt":
            problems.append("the document is a store's or a supplier's receipt (a total paid, its GST/HST): its "
                            "slip_type is receipt")
        if year is not None and not re.search(rf"\b{int(year)}\b", text) and not (
                kind == "receipt" and re.search(rf"\b\d{{1,2}}[/.-]\d{{1,2}}[/.-]{int(year) % 100:02d}\b", text)):
            problems.append(f"the year {year} is not in the document's text; copy it as printed, or escalate")
    kind = values.get("slip_type")  # the main and tax boxes are the amount and the tax deducted, not other boxes
    boxes = {box_id(k): v for k, v in parse_boxes(values.get("boxes")).items()}
    photo_t4 = agent and kind == "T4" and typed and not own  # checked box by box below, against its words
    problems += box_problems(kind, values.get("boxes"), "" if photo_t4 else text)
    tax = _dec(values.get("tax_deducted"))
    if text and tax and not photo_t4 and not any(f in text for f in (f"{abs(tax):.2f}", _plain(abs(tax)))):
        problems.append(f"the income tax deducted {values.get('tax_deducted')} is not in the document's text; copy "
                        f"it as printed")
    for box, field, what in ((MAIN_BOX.get(kind), "amount", "its amount"),
                             (TAX_BOX.get(kind), "tax_deducted", "the income tax deducted")):
        if box in boxes and _dec(values.get(field)) != _dec(boxes[box]):
            have = _money(values.get(field)) if _dec(values.get(field)) is not None else "empty"
            problems.append(f"box {box} of a {kind} is {what}: {field} is {have} but box {box} reads "
                            f"{_money(boxes[box])}; put it in {field}")
    if photo_t4:
        got = t4_read_problems(values, typed, hub)
        if got and _read_for_it(hub, ctxview):  # its boxes were read for it: asked again, it has nothing to change
            got = [p if p.startswith(FOR_A_PERSON) else FOR_A_PERSON + p for p in got]
        problems += got
    elif kind == "T4" and text:  # read from its own words: an amount over the year's maximum is the slip's, for a person
        problems += [FOR_A_PERSON + p for p in t4_limit_problems(
            {b: v for b, v in slip_boxes({**values, "boxes": values.get("boxes")}).items() if isinstance(v, Decimal)},
            t4_rates(hub, values.get("year")), values.get("year"),
            "a person checks the slip (with its employer if it is wrong)")]
    if agent and hub is not None and not problems:
        problems += slip_person_problems(values, slip, text, hub)
    return problems


# What an agent's reading of a slip is held to that is not the reading's to fix: whose the slip is, whether the client
# already has it, and whether it is for a year the firm is doing. Each is for a person (FOR_A_PERSON): asked again, a
# model would only change what it read to get past it. A slip issued to a person names them (a receipt for medical
# care or a donation may be a family member's, and is not checked); a year is checked on a slip that is the year's
# income or its notice (a receipt is claimed in another year often: an RRSP's first 60 days, a donation carried): it
# is the year just ended (whose slips come before its return is open), or one the firm has a return for.
ISSUED = {"T4", "T4A", "T4A-P", "T4A-OAS", "T4E", "T5", "T3", "T5008", "T2202", "NOA"}
NAMED = ISSUED | {"RRSP"}
FAMILY = {"spouse", "common-law-partner", "dependant"}


def _family(hub, client_ref) -> list[dict]:
    """The client and the people of their family the firm has on file (spouse, partner, dependants), as clients."""
    out, seen = [], {client_ref}
    for r in hub.records.search("Relationship", limit=None):
        if r.get("kind") not in FAMILY or r.get("ended"):
            continue
        ends = {_ref(r.get("client")), _ref(r.get("other"))}
        if client_ref in ends:
            for other in ends - seen:
                seen.add(other)
                rec = _read(hub, other)
                if rec:
                    out.append(rec)
    return [c for c in [_read(hub, client_ref)] if c] + out


def _named(words: str, name: str) -> bool:
    toks = [t for t in re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", name) if len(t) > 1]
    found = [bool(re.search(rf"(?<![^\W\d_]){re.escape(t)}(?![^\W\d_])", words, re.I)) for t in toks]
    return bool(toks) and (found[-1] or all(found))  # the surname, or every part of the name


def slip_person_problems(values, slip, words, hub) -> list[str]:
    """Whose the slip is, whether it is on file already, and its year (see :data:`ISSUED`): [] when nothing is for a
    person."""
    client_ref, kind, year = _ref(slip.get("client")), values.get("slip_type"), values.get("year")
    client = _read(hub, client_ref)
    if not client or _kind(client, hub.is_a) == "Business":
        return []
    problems = []
    family = _family(hub, client_ref)
    if kind in NAMED and words and not any(_named(words, str(c.get("name") or "")) for c in family):
        problems.append(f"{FOR_A_PERSON}the {kind} does not name {client.get('name')} (or their family on file): it "
                        f"may be someone else's; a person sees whose it is")
    sins = {re.sub(r"\D", "", str(c.get("sin") or "")) for c in family} - {""}
    if sins and words and re.search(r"social insurance|\bSIN\b", words, re.I):
        bns = [m.span() for m in BN.finditer(words)]
        for m in SIN.finditer(words):
            digits = re.sub(r"\D", "", m.group(0))
            if _luhn(digits) and digits not in sins and not any(a <= m.start() < b for a, b in bns):
                problems.append(f"{FOR_A_PERSON}the {kind or 'slip'} carries a social insurance number that is not "
                                f"{client.get('name')}'s (nor their family's on file): a person sees whose it is")
                break
    try:
        this_year = hub.engine.now().year
    except Exception:  # noqa: BLE001 - no clock to say what is the future
        this_year = None
    if year is not None and this_year is not None and int(year) > this_year:
        problems.append(f"{FOR_A_PERSON}the slip is for {year}, which has not ended: a person sees what it is")
    elif year is not None and kind in ISSUED and (this_year is None or int(year) != this_year - 1):
        years = sorted({r.get("year") for r in _client_records(hub, client_ref, "T1Return")
                        if r.get("status") != "withdrawn" and r.get("year") is not None})
        if years and int(year) not in years:
            problems.append(f"{FOR_A_PERSON}the {kind} is for {year}, and the firm has no {year} return for "
                            f"{client.get('name')} (it has {', '.join(map(str, years))}): a person sees to it")
    if kind in ISSUED and year is not None and _dec(values.get("amount")) is not None:
        issuer = str(values.get("issuer") or "").strip().casefold()
        for s in _client_records(hub, client_ref, "TaxSlip"):
            if s.get("id") != slip.get("id") and s.get("status") == "extracted" and s.get("slip_type") == kind \
                    and s.get("year") == year and str(s.get("issuer") or "").strip().casefold() == issuer \
                    and _dec(s.get("amount")) == _dec(values.get("amount")):
                other = f"TaxSlip/{s['id']}"
                problems.append(f"{FOR_A_PERSON}the client already has this {kind} on file: "
                                f"{hub.key_of(other) or other} ({slip_key(s)} {year}, {_money(s.get('amount'))}); a "
                                f"person sees whether it is the same slip sent twice")
                break
    return problems


# A T4 read from a photo holds together. Every amount read is one printed in its words, with its cents, and every
# amount printed is in some box; its CPP, CPP2 and EI are what the year's rates give from its own earnings boxes, none
# is over the year's maximum, and its other boxes are as a T4's usually are (none of them more than its income); a SIN
# printed on it passes its check digit. A misread digit or an amount read into another box seldom leaves all of that
# true: a slip that breaks any of it was misread and goes to a person, who reads the picture. Nothing here works a box
# out; the rates are the firm's TaxRate records for the slip's year, and a year with none is checked by a person. The
# arithmetic is the rest of Canada's: a Quebec T4 (QPP, box 17, and PPIP) goes to a person. A practice whose T4s are
# all full years of regular pay can hold them to it ([practice.slips] t4_full_year).
T4_NOT_MONEY = {"10", "28", "29", "50"}  # the province, the exemptions, the employment code, the RPP number
UNMARKED = {"", "0", "N", "NO", "NONE", "FALSE", "-", "☐"}  # a box 28 line read for a plan not marked exempt
T4_EARNINGS = {"14": "employment income", "24": "EI insurable earnings", "26": "CPP pensionable earnings"}
MONEY = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+)\s?[.,]\s?(\d{2})(?!\d)")
T4_TOLERANCE = Decimal(1)  # the slip's own rounding, pay period by pay period


def _luhn(digits: str) -> bool:
    d = [int(c) for c in digits]
    return len(d) == 9 and sum(x if i % 2 == 0 else (2 * x - 9 if x > 4 else 2 * x) for i, x in enumerate(d)) % 10 == 0


def t4_rates(hub, year) -> dict | None:
    """The year's federal CPP, CPP2 and EI (TaxRate records) a T4's arithmetic is checked with, or None when one is not
    on file."""
    if hub is None or year is None:
        return None
    rows = {r.get("kind"): r for r in hub.records.search("TaxRate", limit=None)
            if r.get("year") == year and r.get("jurisdiction") == "federal" and r.get("kind") in ("cpp", "cpp2", "ei")}
    if len(rows) < 3 or any(_dec(rows[k].get(f)) is None for k in rows for f in ("rate", "max_earnings")):
        return None
    return rows


def t4_read_problems(values, words, hub=None) -> list[str]:
    """What is wrong with a T4 an agent read from a photo, by the words read from it (``words``) and its own
    arithmetic: [] when it holds together."""
    misread = "a box was misread or read into another box: escalate, and a person reads the picture"
    raw = {re.sub(r"(?i)^box\s*", "", k.strip()).upper(): v.strip() for k, sep, v in
           (line.partition(":") for line in str(values.get("boxes") or "").splitlines()) if sep and k.strip()}
    money = {k: v for k, v in raw.items() if (k.split() or [k])[0] not in T4_NOT_MONEY}
    problems = [f"box {k} reads {v!r}: an amount on a T4 is printed with its cents; {misread}"
                for k, v in money.items() if v and not re.fullmatch(r"\$?-?[\d,]*\d[.,]\d{2}", v)]
    b = {k: _dec(v) for k, v in money.items() if _dec(v) is not None}
    for box, field in (("14", "amount"), ("22", "tax_deducted")):
        if _dec(values.get(field)) is not None:
            b[box] = _dec(values[field])
    printed = {_dec(f"{whole.replace(',', '')}.{cents}") for whole, cents in MONEY.findall(words)}
    printed.discard(Decimal(0))
    for box, v in sorted(b.items()):
        if v and v not in printed:
            problems.append(f"box {box} is read as {v:.2f}, which is not an amount in the slip's words; {misread}")
    read = {v for v in b.values() if v}
    for v in sorted(printed - read):
        problems.append(f"{v:.2f} is printed on the slip but is in no box read; {misread}")
    for m in SIN.finditer(words):
        if not _luhn(re.sub(r"\D", "", m.group(0))):
            problems.append("a SIN in the slip's words fails its check digit, so it was misread: escalate, and a "
                            "person reads the picture")
    for box, what in T4_EARNINGS.items():
        if b.get(box) is None:
            problems.append(f"box {box} ({what}) is empty, and a T4 always has it (0 when there is none): it was not "
                            f"read; escalate")
    if str(raw.get("10", "")).upper().strip() == "QC":
        return problems + ["box 10 says the slip is from Quebec, which has its own pension plan and parental "
                           "insurance: a person checks it; escalate"]
    rates = t4_rates(hub, values.get("year"))
    if rates is None:
        return problems + [f"the firm has no CPP, CPP2 and EI rates for {values.get('year')} to check this T4 "
                           f"with: escalate, and a person checks it"]
    exempt = " ".join([str(raw.get("28", "")).upper()]  # 28: CPP EI, or a line a plan: 28 CPP: X
                      + [k[2:] for k, v in raw.items() if k[:3] == "28 " and v.upper() not in UNMARKED])
    g = lambda box: b.get(box) or Decimal(0)  # noqa: E731
    tol = T4_TOLERANCE
    cpp, cpp2, ei = rates["cpp"], rates["cpp2"], rates["ei"]
    ympe, yampe, mie = _dec(cpp["max_earnings"]), _dec(cpp2["max_earnings"]), _dec(ei["max_earnings"])
    exemption, rate = _dec(cpp.get("basic_amount"), Decimal(0)), _dec(cpp["rate"])
    cpp_max, cpp2_max = rate * (ympe - exemption), _dec(cpp2["rate"]) * (yampe - ympe)
    ei_max = _dec(ei["rate"]) * mie
    year = values.get("year")
    if re.search(r"\b(?:CPP|QPP)\b", exempt):
        if g("16") or g("16A"):
            problems.append(f"box 28 marks the employee exempt from CPP, but boxes 16 and 16A have contributions; "
                            f"{misread}")
    elif b.get("26") is not None:
        top = min(b["26"], ympe)
        low = min(rate * max(top - exemption, Decimal(0)), cpp_max)  # a full year: the whole exemption
        high = min(rate * top, cpp_max)  # part of a year: less of it
        if not low - tol <= g("16") <= high + tol:
            problems.append(f"box 16 (CPP) is {g('16'):.2f}, but box 26 ({b['26']:.2f}) gives {_cents(low):.2f} "
                            f"to {_cents(high):.2f} at {year}'s rate; {misread}")
        want2 = _dec(cpp2["rate"]) * max(min(b["26"], yampe) - ympe, Decimal(0))
        if abs(g("16A") - want2) > tol:
            problems.append(f"box 16A (CPP2) is {g('16A'):.2f}, but box 26 ({b['26']:.2f}) gives "
                            f"{_cents(want2):.2f} at {year}'s rate; {misread}")
        if _practice_slips(hub).get("t4_full_year"):
            full = min(rate * max(top - exemption, Decimal(0)), cpp_max)
            if abs(g("16") - full) > Decimal("0.5"):
                problems.append(f"box 16 (CPP) is {g('16'):.2f}, not a full year's on box 26 ({_cents(full):.2f}), "
                                f"and the firm's T4s are full years of regular pay; {misread}")
            if b.get("14") is not None and b["26"] != min(b["14"], yampe):
                problems.append(f"box 26 ({b['26']:.2f}) is not box 14 ({b['14']:.2f}) up to {year}'s maximum, "
                                f"and the firm's T4s are full years of regular pay; {misread}")
    if re.search(r"\bEI\b", exempt):
        if g("18"):
            problems.append(f"box 28 marks the employee exempt from EI, but box 18 has premiums; {misread}")
    elif b.get("24") is not None:
        want = min(_dec(ei["rate"]) * min(b["24"], mie), ei_max)
        if abs(g("18") - want) > tol:
            problems.append(f"box 18 (EI) is {g('18'):.2f}, but box 24 ({b['24']:.2f}) gives {_cents(want):.2f} "
                            f"at {year}'s rate; {misread}")
    problems += t4_limit_problems(b, rates, year, misread)
    if b.get("14") is not None:  # what a T4 usually is; one that is not goes to a person, who may find it right
        for box in ("24", "26"):
            if g(box) > b["14"] + tol:
                problems.append(f"box {box} ({g(box):.2f}) is more than box 14 ({b['14']:.2f}); {misread}")
        for box in ("20", "22", "40", "44", "46"):
            if g(box) > b["14"]:
                problems.append(f"box {box} ({g(box):.2f}) is more than box 14 ({b['14']:.2f}); {misread}")
        if g("52") > Decimal("0.18") * b["14"] + tol:
            problems.append(f"box 52 ({g('52'):.2f}) is more than 18% of box 14; {misread}")
    if g("20") and not g("52"):
        problems.append(f"box 20 has pension plan contributions but box 52 has no pension adjustment; {misread}")
    elif g("20") > g("52") + tol:
        problems.append(f"box 20 ({g('20'):.2f}) is more than box 52 ({g('52'):.2f}); {misread}")
    return problems


def t4_limit_problems(b: dict, rates, year, then: str) -> list[str]:
    """A T4's boxes (``b``: box -> Decimal) over the year's maxima (CPP, CPP2, EI, and their earnings), by the firm's
    rates (none on file: nothing to check here). ``then``: what to do about one."""
    if not rates:
        return []
    cpp, cpp2, ei = rates["cpp"], rates["cpp2"], rates["ei"]
    ympe, yampe, mie = _dec(cpp["max_earnings"]), _dec(cpp2["max_earnings"]), _dec(ei["max_earnings"])
    cpp_max = _dec(cpp["rate"]) * (ympe - _dec(cpp.get("basic_amount"), Decimal(0)))
    caps = (("16", cpp_max), ("16A", _dec(cpp2["rate"]) * (yampe - ympe)), ("18", _dec(ei["rate"]) * mie),
            ("24", mie), ("26", yampe))
    return [f"box {box} is {b[box]:.2f}, over {year}'s maximum of {_cents(cap):.2f}; {then}"
            for box, cap in caps if (b.get(box) or Decimal(0)) > _cents(cap) + CENT / 2]


def _read_for_it(hub, ctxview) -> bool:
    """Whether the answering agent's boxes were read for it, by its model for reading documents (a photo's T4 boxes
    are filled from that reading, as read): asked again, it would have nothing of its own to change."""
    by = (ctxview.get("by") or {}).get("id")
    file = ((ctxview.get("context") or {}).get("file:file") or {})
    if hub is None or not by or not file.get("picture"):
        return False
    try:
        return bool(((hub.member(by) or {}).get("profile") or {}).get("reading_model"))
    except Exception:  # noqa: BLE001 - not a member here
        return False


def _practice_slips(hub) -> dict:
    return ((hub.practice if hub is not None else {}) or {}).get("slips") or {}


def guard_t1_client_letter(values, ctxview):
    """The letter quotes the reviewed refund (or balance owing) exactly, and never a SIN."""
    ret = next(iter((ctxview.get("context") or {}).get("record:tax") or []), {})
    body = str(values.get("body") or "")
    problems = guard_no_identifiers(values, ctxview)
    if _dec(ret.get("net_refund")) is not None and _money(abs(_dec(ret["net_refund"]))) not in body:
        problems.append(f"the letter must give the reviewed figure, {_money(abs(_dec(ret['net_refund'])))}")
    if re.search(r"\b(has been|was|is) filed\b", body, re.I):
        problems.append("the letter says the return is filed; it is filed only after the client approves")
    return problems


def guard_t1_organizer(values, ctxview):
    """The organizer expects only what came last year: each slip it lists is one of the client's slips on file for
    last year, by its type and issuer (an example in the instructions is no client's slip), and each one still missing
    is one it expects. One is missing exactly when this year's has not come (last year's is not this year's: a
    return drafted without it would leave it out). Never a SIN or a business number."""
    problems = guard_no_identifiers(values, ctxview)
    view = {"context": ctxview.get("context") or {}}
    year = (_the_return(view) or {}).get("year")
    slips = _recs(view, "client-documents", "TaxSlip")
    last = _year_slips(slips, int(year) - 1) if year else []
    have = _year_slips(slips, int(year)) if year else []
    expected = [str(k) for k in values.get("expected_slips") or []]
    missing = [str(k) for k in values.get("missing_slips") or []]
    for k in expected:
        if not any(_key_matches(k, s) for s in last):
            problems.append(f"{k} is not one of the client's slips on file for last year; list only those, as "
                            f"'<slip type> · <issuer>'")
        elif any(_key_matches(k, s) for s in have):
            if k in missing:
                problems.append(f"{k} for {year} is on file: it is not missing")
        elif k not in missing:
            problems.append(f"{k} for {year} has not come (the one on file is last year's): list it as missing")
    for k in missing:
        if k not in expected:
            problems.append(f"{k} is listed as missing but not as expected; a missing slip is one expected")
    return problems


T1_GUARDS = {"t1-draft": guard_t1_draft, "slip-extract": guard_slip_extract, "t1-client-letter": guard_t1_client_letter,
             "t1-organizer": guard_t1_organizer, "slip-chase": guard_no_identifiers}


def _the_return(ctx):
    return next(iter(_recs(ctx, "tax", "T1Return")), None)


def standin_t1_organizer(ctx, is_a=None):
    ret, client = _the_return(ctx), _client_in(ctx, is_a)
    if not ret or not client:
        return {"answer": {}, "escalate": True, "reason": "the return or the client's file is not readable"}
    year = ret.get("year")
    slips = _recs(ctx, "client-documents", "TaxSlip")
    expected = list(dict.fromkeys(slip_key(s) for s in _year_slips(slips, year - 1)))
    have = _year_slips(slips, year)
    missing = [k for k in expected if not any(_key_matches(k, s) for s in have)]
    lines = "\n".join(f"- {k}" for k in expected) or "- every slip and receipt you received for the year"
    body = (f"Hello {_first_name(client, is_a)},\n\nIt is time to prepare your {year} return. Last year we had:\n{lines}\n\n"
            "Please send this year's, and anything new: a new job, investments, a property sold, RRSP contributions, "
            "childcare, medical expenses or donations, and your bank and investment statements. Send them all on "
            "our client portal, as PDFs or photos (several scanned together in one PDF are fine: we sort them), or "
            "bring them to the office.\n\n"
            f"Your filing deadline is {ret.get('due_date') or 'April 30'}.\n\n{FIRM}")
    return {"expected_slips": expected, "missing_slips": missing, "subject": f"Your {year} tax organizer",
            "body": body, "summary": f"Organizer for {year}: {len(expected)} slip(s) expected from last year, "
                                     f"{len(missing)} not in yet."}


def standin_slip_chase(ctx, is_a=None):
    ret, client = _the_return(ctx), _client_in(ctx, is_a)
    missing = list((ret or {}).get("missing_slips") or [])
    if not ret or not client:
        return {"answer": {}, "escalate": True, "reason": "the return or the client's file is not readable"}
    if not missing:
        return {"answer": {}, "escalate": True, "reason": "nothing is listed as missing, yet the slips are not complete"}
    lines = "\n".join(f"- {k}" for k in missing)
    body = (f"Hello {_first_name(client, is_a)},\n\nWe are still waiting for these for your {ret.get('year')} return:\n"
            f"{lines}\n\nIf one of them does not exist this year (a job that ended, an account closed), just tell us. "
            f"Your filing deadline is {ret.get('due_date') or 'April 30'}.\n\n{FIRM}")
    return {"missing_slips": missing, "subject": f"Still needed for your {ret.get('year')} return", "body": body,
            "summary": f"Reminded the client of {len(missing)} missing slip(s)."}


SLIP_PATTERNS = [
    ("NOA", re.compile(r"notice of assessment", re.I)), ("T4A-OAS", re.compile(r"T4A\s*\(OAS\)", re.I)),
    ("T4A-P", re.compile(r"T4A\s*\(P\)", re.I)), ("T4E", re.compile(r"\bT4E\b")), ("T4A", re.compile(r"\bT4A\b")),
    ("T4", re.compile(r"\bT4\b")), ("T5008", re.compile(r"\bT5008\b")), ("T5", re.compile(r"\bT5\b")),
    ("T3", re.compile(r"\bT3\b")), ("T2202", re.compile(r"\bT2202\b")),
    ("RRSP", re.compile(r"RRSP", re.I)), ("donation", re.compile(r"donation", re.I)),
    ("medical", re.compile(r"medical", re.I)), ("childcare", re.compile(r"child ?care", re.I)),
    ("business-income", re.compile(r"business income|statement of business", re.I))]
MAIN_BOX = {"T4": "14", "T5": "13", "T4A": "16", "T4A-P": "20", "T4A-OAS": "18", "T4E": "14", "T3": "26",
            "T5008": "21"}
TAX_BOX = {k: "22" for k in ("T4", "T4A", "T4E", "T4A-P", "T4A-OAS")}  # income tax deducted

# The boxes each slip has, by number (a receipt's and a notice's by name too), what each holds and how it is written:
# an amount ("money", as printed, with its cents), a count of months, a date (YYYY-MM-DD) or words ("text": a
# province, a code, a registration number). A reading of a closed slip names only the boxes it has; an open one (a
# trust's T3, a notice) may print others, read as amounts when they are numbers. A type not here (business income,
# other) has whatever boxes it prints. A box is named without its leading zeros (a T4A's 016 is box 16), and any slip
# may carry its date. The return is worked out from these (T1 CALCULATION), never from the words.
M, MONTHS, DATED, WORDS = "money", "months", "date", "text"


def _money_boxes(**named):
    return {k.removeprefix("b"): (v, M) for k, v in named.items()}


SLIP_BOXES = {
    "T4": {"open": False, "boxes": {
        **{str(c): (f"other information, code {c}", M) for c in range(30, 90)},
        **_money_boxes(b14="employment income", b16="CPP contributions", b16A="CPP2 contributions",
                       b17="QPP contributions", b17A="second QPP contributions", b18="EI premiums",
                       b20="RPP contributions", b22="income tax deducted", b24="EI insurable earnings",
                       b26="CPP or QPP pensionable earnings", b44="union dues", b46="charitable donations",
                       b52="pension adjustment", b55="PPIP premiums", b56="PPIP insurable earnings"),
        "10": ("province of employment", WORDS), "28": ("exempt from CPP or QPP, EI, PPIP", WORDS),
        "29": ("employment code", WORDS), "45": ("employer-offered dental benefits", WORDS),
        "50": ("RPP or DPSP registration number", WORDS)}},
    "T4A": {"open": False, "boxes": {
        **{str(c): (f"other information, code {c:03d}", M) for c in range(100, 211)},
        **_money_boxes(b16="pension or superannuation", b18="lump-sum payments", b20="self-employed commissions",
                       b22="income tax deducted", b24="annuities", b26="eligible retiring allowances",
                       b27="non-eligible retiring allowances", b28="other income", b30="patronage allocations",
                       b32="RPP contributions (past service)", b34="pension adjustment",
                       b40="RESP accumulated income payments", b42="RESP educational assistance payments",
                       b46="charitable donations", b48="fees for services"),
        "36": ("plan registration number", WORDS)}},
    "T4A-P": {"open": True, "boxes": {
        **_money_boxes(b16="retirement benefit", b17="survivor benefit", b18="child benefit", b19="disability benefit",
                       b20="taxable CPP benefits", b22="income tax deducted", b23="lump-sum benefit",
                       b25="child benefit for a child in your care"),
        "14": ("date of entitlement", WORDS), "15": ("type of benefit", WORDS),
        "21": ("months of disability benefits", MONTHS), "24": ("year of the lump-sum benefit", WORDS)}},
    "T4A-OAS": {"open": False, "boxes": _money_boxes(
        b18="taxable pension paid", b19="gross pension paid", b20="overpayment recovered", b21="net supplements paid",
        b22="income tax deducted")},
    "T4E": {"open": True, "boxes": _money_boxes(
        b14="total benefits paid", b15="regular and other benefits paid", b17="employment benefits and support "
        "measures", b18="tax-exempt benefits", b20="taxable tuition assistance", b21="non-taxable tuition assistance",
        b22="income tax deducted", b23="Quebec income tax deducted", b30="benefits repaid")
        | {"7": ("repayment rate (30% or 0%)", WORDS)}},
    "T5": {"open": False, "boxes": {
        **_money_boxes(b10="actual dividends other than eligible", b11="taxable dividends other than eligible",
                       b12="dividend tax credit, other than eligible", b13="interest from Canadian sources",
                       b14="other income from Canadian sources", b15="foreign income", b16="foreign tax paid",
                       b17="royalties from Canadian sources", b18="capital gains dividends",
                       b19="accrued income: annuities", b24="actual eligible dividends",
                       b25="taxable eligible dividends", b26="dividend tax credit, eligible"),
        "21": ("report code", WORDS), "22": ("recipient identification number", WORDS),
        "23": ("recipient type", WORDS), "27": ("foreign currency", WORDS)}},
    "T3": {"open": True, "boxes": _money_boxes(
        b21="capital gains", b22="lump-sum pension benefits", b23="actual dividends other than eligible",
        b24="foreign business income", b25="foreign non-business income", b26="other income",
        b30="capital gains eligible for deduction", b31="qualifying pension income",
        b32="taxable dividends other than eligible", b33="foreign business income tax paid",
        b34="foreign non-business income tax paid", b39="dividend tax credit, other than eligible",
        b42="amount resulting in cost base adjustment", b48="eligible charitable donations",
        b49="actual eligible dividends", b50="taxable eligible dividends", b51="dividend tax credit, eligible")},
    "T5008": {"open": True, "boxes": {
        **_money_boxes(b20="cost or book value", b21="proceeds of disposition or settlement amount"),
        "15": ("type code of securities", WORDS), "16": ("quantity of securities", WORDS),
        "17": ("identification of securities", WORDS), "18": ("ISIN or CUSIP number", WORDS)}},
    "T2202": {"open": True, "boxes": {"24": ("eligible tuition fees", M), "25": ("months part-time", MONTHS),
                                      "26": ("months full-time", MONTHS)}},
    "RRSP": {"open": True, "boxes": {"spousal": ("a spousal plan: the spouse's name", WORDS)}},
    "donation": {"open": True, "boxes": {"eligible": ("eligible amount of the gift", M),
                                         "advantage": ("advantage received", M),
                                         "registration": ("charity registration number", WORDS)}},
    "medical": {"open": True, "boxes": {"patient": ("whose care it was", WORDS)}},
    "childcare": {"open": True, "boxes": {"child": ("the child cared for", WORDS),
                                          "weeks": ("weeks of care", WORDS)}},
    "NOA": {"open": True, "boxes": {
        **_money_boxes(b15000="total income", b26000="taxable income", b43500="total payable",
                       b48400="refund", b48500="balance owing"),
        "rrsp_limit": ("RRSP deduction limit for the year after", M),
        "unused_rrsp": ("unused RRSP contributions", M),
        "tuition_carryforward": ("unused tuition amount carried forward", M),
        "capital_losses": ("net capital losses carried forward", M)}},
}


def box_id(key) -> str:
    """A box as a reading names it, plainly: ``Box 016`` is ``16``, ``16a`` is ``16A``, ``28 CPP`` is ``28`` (its plan
    marked), a receipt's ``Eligible`` is ``eligible``."""
    tok = (re.sub(r"(?i)^box\s*", "", str(key).strip()).split() or [""])[0]
    if re.fullmatch(r"\d+[A-Za-z]?", tok):
        num = re.match(r"\d+", tok).group(0)
        return (num.lstrip("0") or "0") + tok[len(num):].upper()
    return tok.lower()


def slip_boxes(slip: dict) -> dict:
    """A slip's boxes by :func:`box_id`: an amount (money, months) as a Decimal, words as they are; its main box and
    income tax deducted are its amount and tax_deducted (:data:`MAIN_BOX`, :data:`TAX_BOX`)."""
    out = {box_id(k): v for k, v in parse_boxes(slip.get("boxes")).items()}
    kind = slip.get("slip_type")
    for box, field in ((MAIN_BOX.get(kind), "amount"), (TAX_BOX.get(kind), "tax_deducted")):
        if box and _dec(slip.get(field)) is not None:
            out[box] = _dec(slip[field])
    return out


def box_problems(kind, boxes, text="") -> list[str]:
    """What is wrong with a reading's other boxes for its slip (:data:`SLIP_BOXES`): a box the slip does not have,
    one not written as it holds, and (``text``: the document's words, read here) an amount not printed in them."""
    spec = SLIP_BOXES.get(kind)
    out = []
    words = str(text or "").replace(",", "")
    for key, sep, v in (line.partition(":") for line in str(boxes or "").splitlines()):
        key, v = key.strip(), v.strip()
        if not sep or not key:
            continue
        box = box_id(key)
        label, how = (spec or {}).get("boxes", {}).get(box) or (("its date", DATED) if box == "date" else (None, None))
        if spec and label is None and not spec["open"]:
            named = ", ".join(sorted((b for b, (what, _) in spec["boxes"].items()
                                      if not what.startswith("other information")), key=_box_order))
            out.append(f"box {key} is not a box of a {kind} (its boxes: {named}, and the codes of other "
                       f"information); read only the boxes printed on it")
            continue
        plain = v.replace(",", "").replace("$", "").replace(" ", "")
        if how is None:
            how = M if re.fullmatch(r"-?\d+(\.\d+)?", plain) else WORDS
        if how == M and not re.fullmatch(r"-?\d+(\.\d{1,2})?", plain):
            out.append(f"box {key} of a {kind} is an amount ({label or 'as printed'}): write its digits as printed, "
                       f"with its cents, not {v!r}")
        elif how == MONTHS and not (plain.isdigit() and int(plain) <= 12):
            out.append(f"box {key} of a {kind} is a number of months ({label}), 0 to 12, not {v!r}")
        elif how == DATED and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            out.append(f"box {key} of a {kind} is a date: write it YYYY-MM-DD, not {v!r}")
        elif how == M and words and _dec(plain) and not any(
                f in words for f in (f"{abs(_dec(plain)):.2f}", _plain(abs(_dec(plain))))):
            out.append(f"box {key} of a {kind} reads {v}, which is not in the document's text; copy it as printed")
    return out


def _box_order(b: str):
    m = re.match(r"\d+", b)
    return (0, int(m.group(0)), b) if m else (1, 0, b)


def parse_boxes(text) -> dict:
    """A slip's other boxes, written one a line as ``box: amount`` (a ``date: YYYY-MM-DD`` line too): by box."""
    out = {}
    for line in str(text or "").splitlines():
        k, sep, v = line.partition(":")
        k, v = k.strip(), v.strip().replace(",", "").lstrip("$")
        if not sep or not k:
            continue
        d = _dec(v) if re.fullmatch(r"-?\d+(\.\d+)?", v) else None
        out[k] = d if d is not None else v
    return out


def boxes_text(boxes: dict) -> str:
    return "\n".join(f"{k}: {_cents(v):.2f}" if isinstance(v, (float, Decimal)) else f"{k}: {v}"
                     for k, v in boxes.items())


def read_slip(text: str) -> dict | None:
    """What a slip's text says, read the way a clerk reads it: its type, year, issuer, boxes. None if unreadable."""
    kind = next((k for k, rx in SLIP_PATTERNS if rx.search(text)), None)
    year = re.search(r"\b(?:tax year|year|for)\s*:?\s*(20\d\d)\b", text, re.I) or re.search(r"\b(20\d\d)\b", text)
    if not kind or not year:
        return None
    issuer = re.search(r"(?:issuer|employer|payer|from|issued by)\s*:\s*(.+)", text, re.I)
    boxes = {m.group(1): _dec(m.group(2))
             # a box of one digit (a T4E's 7) only with its ":" or "=": "P.O. Box 7, Halifax" is an address
             for m in re.finditer(r"box\s*(\d{2,5}|\d(?=\s*[:=]))\s*[:=]?\s*\$?(-?[\d,]+(?:\.\d+)?)", text, re.I)}
    amount = re.search(r"(?:amount|refund|total)\s*:?\s*\$?(-?[\d,]+(?:\.\d+)?)", text, re.I)
    owing = re.search(r"balance owing\s*:?\s*\$?([\d,]+(?:\.\d+)?)", text, re.I)
    out = {"slip_type": kind, "year": int(year.group(1)), "issuer": issuer.group(1).strip() if issuer else ""}
    main = MAIN_BOX.get(kind)
    if main and main in boxes:
        out["amount"] = boxes.pop(main)
    elif owing:
        out["amount"] = -_dec(owing.group(1))
    elif amount:
        out["amount"] = _dec(amount.group(1))
    else:
        return None
    if TAX_BOX.get(kind) in boxes:
        out["tax_deducted"] = boxes.pop(TAX_BOX[kind])
    elif "28" in boxes and kind == "T4A":
        out["tax_deducted"] = boxes.pop("28")
    dated = re.search(r"date\s*:?\s*(20\d\d-\d\d-\d\d)", text, re.I)
    if dated:
        boxes = {**boxes, "date": dated.group(1)}
    if boxes:
        out["boxes"] = boxes_text(boxes)
    return out


def standin_slip_extract(ctx):
    slip = next(iter(_recs(ctx, "client-documents", "TaxSlip")), None)
    text = str((slip or {}).get("text") or "")
    got = read_slip(text)
    bought = read_receipt(text) if not got and _page_kind(text) == "receipt" else {}
    if bought:  # a store's receipt, sent as a photo on its own: read as one, it becomes a Receipt (t1.slip_filed)
        return {"slip_type": "receipt", "year": int(bought["date"][:4]), "issuer": bought["vendor"],
                "amount": bought["total"], "summary": f"A receipt from {bought['vendor']}: {_money(bought['total'])}."}
    if not got and (ctx["context"].get("file:file") or {}).get("picture"):  # the stand-in sees no picture
        return {"answer": {}, "escalate": True, "reason": "the slip is a picture, with no words to read: a person "
                                                          "(or a model that can see it) reads it"}
    if not got:
        return {"answer": {}, "escalate": True, "reason": "the document could not be read: a person must look at it"}
    return {**got, "summary": f"{slip_key(got)} {got['year']}: {_money(got['amount'])}."}


def standin_t1_draft(ctx):
    ret = _the_return(ctx)
    if not ret:
        return {"answer": {}, "escalate": True, "reason": "the return is not readable"}
    cmp = ctx["context"].get("compare") or {}
    slips = _year_slips(_recs(ctx, "client-documents", "TaxSlip"), ret.get("year"))
    est = cmp.get("estimate")  # worked out by the comparison with the year's rates, from the slips on file now
    if not est:
        return {"answer": {}, "escalate": True,
                "reason": f"No {ret.get('year')} rates are on file, so nothing was estimated: a person drafts it"}
    if cmp.get("not_worked_out"):
        return {"answer": {}, "escalate": True,
                "reason": "Not worked out by Nova, so a person drafts it: " + "; ".join(cmp["not_worked_out"])}
    est = {k: _dec(v) for k, v in est.items()}
    flags = "\n".join([*(cmp.get("reasons") or []), *(cmp.get("notes") or [])])
    refund = est["net_refund"]
    # sent back with review points: the draft answers them first (the standin redrafts from the slips on file now)
    answered = (f"Review points answered first: redrafted from the {len(slips)} slip(s) on file now. "
                if str(ret.get("review_points") or "").strip() else "")
    summary = (answered + f"Total income {_money(est['total_income'])}, taxable {_money(est['taxable_income'])}; "
               f"{'refund' if refund >= 0 else 'balance owing'} {_money(abs(refund))} "
               f"(last year {_money(cmp.get('last_year_refund'))}). "
               + ("Over the risk line: see the flags." if cmp.get("over_line") else "Like last year."))
    return {**{k: est[k] for k in ("total_income", "taxable_income", "tax_deducted", "net_refund")},
            "flags": flags, "draft_summary": summary, "summary": summary}


def standin_t1_client_letter(ctx, is_a=None):
    ret, client = _the_return(ctx), _client_in(ctx, is_a)
    if not ret or not client or ret.get("net_refund") is None:
        return {"answer": {}, "escalate": True, "reason": "the reviewed return is not readable"}
    refund = _dec(ret["net_refund"])
    what = (f"a refund of {_money(refund)}" if refund >= 0 else
            f"a balance owing of {_money(-refund)}, due {ret.get('balance_due_date') or 'April 30'}")
    body = (f"Hello {_first_name(client, is_a)},\n\nYour {ret.get('year')} return is ready for your approval. Your total "
            f"income is {_money(ret.get('total_income'))}, and the return shows {what}.\n\n"
            + (f"What changed from last year: {ret.get('flags')}\n\n" if ret.get("flags") else "")
            + "Please review it and approve it on our client portal: approving authorises us to file it "
              f"electronically for you (form T183).\n\n{FIRM}")
    return {"subject": f"Your {ret.get('year')} return is ready for your approval", "body": body,
            "summary": f"Summary sent for approval: {what}."}


T1_STANDINS = {"t1-organizer": standin_t1_organizer, "slip-chase": standin_slip_chase,
               "slip-extract": standin_slip_extract, "t1-draft": standin_t1_draft,
               "t1-client-letter": standin_t1_client_letter}


def _summary_t1(rec):
    bits = []
    if rec.get("net_refund") is not None:
        r = _dec(rec["net_refund"], Decimal(0))
        bits.append(f"refund {_money(r)}" if r >= 0 else f"owing {_money(-r)}")
    if rec.get("missing_slips") and rec.get("status") in T1_GATHERING:
        bits.append(f"{len(rec['missing_slips'])} slip(s) missing")
    if rec.get("due_date") and rec.get("status") not in ("filed", *T1_ASSESSED, "withdrawn"):
        bits.append(f"due {rec['due_date']}")
    if rec.get("efile_confirmation"):
        bits.append(f"EFILE {rec['efile_confirmation']}")
    return " · ".join(bits) or None


def _summary_slip(rec):
    if rec.get("amount") is None:
        return "not read yet" if rec.get("status") == "received" else None
    bits = [_money(rec["amount"])]
    if rec.get("tax_deducted"):
        bits.append(f"tax deducted {_money(rec['tax_deducted'])}")
    return " · ".join(bits)


T1_SUMMARIES = {"T1Return": _summary_t1, "TaxSlip": _summary_slip}


# =====================================================================================================================
# DOCUMENTS: a file a client sent, sorted by its pages into the slips in it (document-intake)
# =====================================================================================================================
# What a part of a document can be: a slip, receipt or notice (a TaxSlip of that kind), or a statement (a bank or card
# statement, read line by line into Statements; an investment statement, kept on the document; never a slip).
# ``document``: a part the hub did not sort (a photo, a page of one), read as a slip, whose reading says what it is.
SORT_KINDS = ("T4", "T4A", "T4A-P", "T4A-OAS", "T4E", "T5", "T3", "T5008", "T2202", "RRSP", "donation", "medical",
              "childcare", "business-income", "NOA", "statement", "receipt", "other")
PART_KINDS = (*SORT_KINDS, "document")
STATEMENT = re.compile(r"\b(?:opening|closing|previous|new|ending|beginning) balance\b|\bbalance forward\b|"
                       r"\bstatement period\b|\baccount statement\b|\bstatement of account\b", re.I)
CONTINUES = {"statement", "NOA", "business-income"}  # kinds whose next page, of the same kind, is more of the same
# A store's or a supplier's receipt, by its words (a tax receipt, for an RRSP, a gift, medical care or childcare, is a
# slip: SLIP_PATTERNS, read first; one "for income tax purposes" that names none of these is left to the agent).
RECEIPT = re.compile(r"\breceipt\b|\bsub-?\s?total\b|\bchange due\b|\b(?:total|amount|balance) (?:due|paid)\b|"
                     r"\b(?:hst|gst)\b[^\n]*\n?[^\n]*\btotal\b|\btotal\b[^\n]*\n?[^\n]*\b(?:hst|gst)\b|"
                     r"\btotal\b[^\n]*\n?[^\n]*\b(?:debit|visa|mastercard|amex|interac|cash|tendered)\b", re.I)
TAX_RECEIPT = re.compile(r"income tax purposes", re.I)
PART = re.compile(r"^\s*(\d+)(?:\s*-\s*(\d+))?\s*:\s*([A-Za-z0-9-]+)\s*$")


def parse_parts(parts) -> tuple[list[tuple[int, int, str]], list[str]]:
    """``(parts, problems)``: a document's parts, each ``first-last: kind`` (or ``page: kind``) as
    ``(first, last, kind)``, and what is wrong with how they are written."""
    lines = parts if isinstance(parts, list) else str(parts or "").splitlines()
    out, problems = [], []
    for line in (str(x).strip() for x in lines):
        if not line:
            continue
        m = PART.match(line.split("→", 1)[0])
        kind = next((k for k in PART_KINDS if m and k.lower() == m.group(3).lower()), None)
        if not m:
            problems.append(f"{line!r} is not a part: write its pages, then what they are (1: T4, 2-3: statement)")
        elif not kind:
            problems.append(f"{line!r}: {m.group(3)!r} is not a kind of part; it is one of {', '.join(SORT_KINDS)}")
        else:
            first, last = int(m.group(1)), int(m.group(2) or m.group(1))
            if last < first:
                problems.append(f"{line!r}: its pages run backwards")
            else:
                out.append((first, last, kind))
    return out, problems


def parts_problems(parts: list[tuple[int, int, str]], pages: int | None) -> list[str]:
    """What is wrong with how a document's pages are parted: every page in one part, in order, from 1 to the last."""
    if not parts:
        return ["say what is on which pages: one part a line (1: T4)"]
    problems, at = [], 1
    for first, last, kind in parts:
        if first > at:
            problems.append(f"{_page_word(at, first - 1)} in no part: every page is in one")
        elif first < at:
            problems.append(f"page {first} is in two parts: each page is in one, in order")
        at = max(at, last + 1)
    if pages and at - 1 > pages:
        problems.append(f"the document has {pages} page(s), and the parts go to page {at - 1}")
    elif pages and at - 1 < pages:
        problems.append(f"{_page_word(at, pages)} in no part: every page is in one, to the last")
    return problems


def _pages(first, last) -> str:
    return f"{first}" if first == last else f"{first}-{last}"


def _page_word(first, last) -> str:
    return f"page {first} is" if first == last else f"pages {first}-{last} are"


def _page_kind(words: str) -> str | None:
    """What a page is by its words alone: a notice of assessment, a statement, a slip or tax receipt, a store's or a
    supplier's receipt, or None."""
    if SLIP_PATTERNS[0][1].search(words):  # a notice of assessment speaks of balances too
        return "NOA"
    if STATEMENT.search(words):
        return "statement"
    slip = next((k for k, rx in SLIP_PATTERNS if rx.search(words)), None)
    if slip or TAX_RECEIPT.search(words):
        return slip
    return "receipt" if RECEIPT.search(words) else None


def sort_by_words(pages: list[str]) -> list[tuple[int, int, str]] | None:
    """The parts of a PDF whose pages have words, from those words, or None when a page leaves it unsure (a page
    with amounts on it that says nothing of what it is), for the documents agent to sort. A page that says what it is
    starts a part, unless it is more of a part of its kind (a statement's next page, a slip's back, with no amounts);
    a page that says nothing, and has no amounts on it (instructions, a blank back), goes on from the one before."""
    parts: list[list] = []
    for n, words in enumerate(pages, 1):
        kind, amounts = _page_kind(words), bool(MONEY.search(words))
        if parts and (kind is None and not amounts or kind == parts[-1][2] and (kind in CONTINUES or not amounts)):
            parts[-1][1] = n  # more of the part before
        elif kind is None:
            return None  # a first page that says nothing, or amounts that say nothing of what they are
        else:
            parts.append([n, n, kind])
    return [tuple(p) for p in parts] or None


# --------------------------------------------------------------------------------------- statements: CSV and OFX
# A bank's own export of a statement (a CSV or an OFX/QFX file) is read here, in code, line by line: no model reads
# it. A statement whose lines do not hold together with its balances, or whose columns cannot be told, is not read
# (it goes to a person). Its account number is kept as its last four digits only.
STATEMENT_PART = 100  # lines of one Statement record: a longer export is kept as several, each placed on its own
STATEMENT_MOST = 5000  # lines of one export read here
HEADINGS = {
    "date": ("date", "transaction date", "trans date", "trans. date", "posted date", "posting date", "date posted",
             "value date", "transaction posted date"),
    "description": ("description", "description 1", "description 2", "details", "transaction details",
                    "transaction", "memo", "payee", "name", "merchant", "merchant name", "narrative"),
    "amount": ("cad$", "amount", "transaction amount", "amount (cad)", "cad", "amount ($)"),
    "debit": ("debit", "debits", "withdrawal", "withdrawals", "withdrawals ($)", "money out", "paid out",
              "debit amount", "charges"),
    "credit": ("credit", "credits", "deposit", "deposits", "deposits ($)", "money in", "paid in", "credit amount",
               "payments"),
    "balance": ("balance", "running balance", "balance ($)", "account balance"),
    "account": ("account number", "account", "card number", "account #", "card #"),
    "foreign": ("usd$", "usd", "amount (usd)"),
}
MONTH_NUMBERS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                             "nov", "dec"), 1)}


def _statement_amount(raw: str, comma_cents: bool = False) -> Decimal | None:
    """An amount as a bank writes it: $1,250.00, (182.40) or 182.40 DR for money out, -182.40, 182.40 CR; with
    ``comma_cents`` (a file whose values are split by semicolons or tabs), 2150,00. None for an empty cell; a cell
    that is not an amount raises ValueError."""
    s = str(raw or "").strip().replace("−", "-")
    if not s:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    m = re.fullmatch(r"(.*?)\s*\b(DR|CR)\.?", s, re.I)
    if m:
        s, neg = m.group(1), neg or m.group(2).upper() == "DR"
    s = s.replace("$", "").replace(" ", "").replace(" ", "").replace("CAD", "")
    if s.startswith("-"):
        neg, s = not neg, s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if comma_cents and re.fullmatch(r"\d{1,3}(?:[.\s]\d{3})*,\d{2}|\d+,\d{2}", s):
        s = s.replace(".", "").replace(",", ".")
    s = s.replace(",", "")
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?|\.\d{1,2}", s):
        raise ValueError(f"{raw!r} is not an amount")
    v = Decimal(s)
    return -v if neg else v


def _statement_date(raw: str, order: str = "mdy") -> date:
    """A date as a bank writes it: 2025-01-03, 2025/01/03, 20250103, 01/03/2025 (``order`` says month or day
    first), Jan 3, 2025, 03-Jan-2025, 3 Jan 2025; a time after it is let go."""
    s = str(raw or "").strip().split("T")[0]
    s = re.sub(r"\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?$", "", s, flags=re.I).strip()
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s):
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m := re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:\d{6})?(?:\.\d+)?(?:\[.*\])?", s):
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})", s):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        return date(y, a, b) if order == "mdy" else date(y, b, a)
    if m := re.fullmatch(r"([A-Za-z]{3})[A-Za-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", s):
        return date(int(m.group(3)), MONTH_NUMBERS[m.group(1).lower()], int(m.group(2)))
    if m := re.fullmatch(r"(\d{1,2})[-\s]([A-Za-z]{3})[A-Za-z]*\.?[-\s,]+(\d{2}|\d{4})", s):
        y = int(m.group(3))
        return date(y + 2000 if y < 100 else y, MONTH_NUMBERS[m.group(2).lower()], int(m.group(1)))
    raise ValueError(f"{raw!r} is not a date")


def _date_order(cells: list[str]) -> tuple[str, bool]:
    """Whether dates written a/b/year are month first or day first, by the ones that can only be read one way:
    ``(order, sure)``. None says which: month first (as Canadian banks export them), and not sure."""
    firsts = seconds = 0
    for c in cells:
        m = re.fullmatch(r"\s*(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}.*", str(c or ""))
        if m:
            firsts = max(firsts, int(m.group(1)))
            seconds = max(seconds, int(m.group(2)))
    if firsts > 12:
        return "dmy", True
    return "mdy", seconds > 12 or not firsts


def _last_four(raw) -> str | None:
    digits = re.sub(r"\D", "", str(raw or ""))
    return f"…{digits[-4:]}" if len(digits) >= 4 else None


def _csv_rows(text: str) -> tuple[list[list[str]], str]:
    import csv
    rows = [r for r in text.splitlines() if r.strip()]
    best = (",", -1)
    for sep in (",", ";", "\t"):
        widths = [len(r) for r in csv.reader(rows[:200], delimiter=sep)]
        same = sum(w == widths[0] for w in widths) if widths and widths[0] >= 2 else -1
        if same > best[1]:
            best = (sep, same)
    return [[c.strip() for c in r] for r in csv.reader(rows, delimiter=best[0])], best[0]


def _headings(row: list[str]) -> dict[str, list[int]] | None:
    """Which column is which, by a first row of headings; None when the row is not headings (its first cell a date)."""
    cols: dict[str, list[int]] = {}
    for i, cell in enumerate(row):
        name = re.sub(r"\s+", " ", cell.strip().strip('"').lower())
        for what, words in HEADINGS.items():
            if name in words:
                cols.setdefault(what, []).append(i)
                break
    return cols if "date" in cols and ({"amount", "debit", "credit"} & set(cols)) else None


def _no_headings(rows: list[list[str]]) -> dict[str, list[int]] | None:
    """The columns of a bank's export with no headings, by its width: date, description, then money out, money in
    and the balance (TD, five), or a card's number after them (CIBC, five with no balance), or money out and in
    (four), or one amount (three)."""
    width = len(rows[0])
    try:
        _statement_date(rows[0][0])
    except ValueError:
        return None
    last = [r[-1] for r in rows if len(r) == width]
    card = width == 5 and all(re.fullmatch(r"[\d*xX\s-]{8,}", c or "") for c in last)
    return {3: {"date": [0], "description": [1], "amount": [2]},
            4: {"date": [0], "description": [1], "debit": [2], "credit": [3]},
            5: {"date": [0], "description": [1], "debit": [2], "credit": [3],
                **({"account": [4]} if card else {"balance": [4]})}}.get(width)


def _read_csv_statement(text: str) -> dict:
    rows, sep = _csv_rows(text)
    cols = _headings(rows[0])
    body = rows[1:] if cols else rows
    cols = cols or _no_headings(rows)
    if not cols:
        raise ValueError("its columns cannot be told: none is headed as a date and an amount, and it is not laid "
                         "out as a bank's export with no headings is")
    order, sure = _date_order([r[cols["date"][0]] for r in body if len(r) > cols["date"][0]])
    comma = sep != ","
    out, account, foreign = [], None, 0
    for n, r in enumerate(body, 1 if body is rows else 2):
        def cell(what, r=r):
            return " ".join(r[i] for i in cols.get(what, []) if i < len(r) and r[i]).strip()
        if not any(c.strip() for c in r):
            continue
        try:
            when = _statement_date(cell("date"), order)
            if "amount" in cols and cell("amount"):
                amount = _statement_amount(cell("amount"), comma)
            else:
                out_, in_ = _statement_amount(cell("debit"), comma), _statement_amount(cell("credit"), comma)
                if out_ is None and in_ is None and cols.get("foreign") and cell("foreign"):
                    foreign += 1
                    continue
                amount = (in_ or 0) - abs(out_ or 0)
            if amount is None:
                if cols.get("foreign") and cell("foreign"):
                    foreign += 1
                    continue
                raise ValueError("it has no amount")
            bal = _statement_amount(cell("balance"), comma) if "balance" in cols else None
        except (ValueError, KeyError) as exc:
            raise ValueError(f"row {n}: {exc}") from None
        account = account or _last_four(cell("account"))
        out.append({"date": when, "description": cell("description")[:200], "amount": amount, "balance": bal})
    return {"lines": out, "account": account, "order_sure": sure, "order": order, "foreign": foreign}


OFX_TAG = re.compile(r"<([A-Z0-9.]+)>([^<\r\n]*)", re.I)


def _read_ofx_statement(text: str) -> dict:
    """An OFX (or QFX) file's transactions, its account (last four digits), bank and ledger balance. Its SGML or
    XML is read by its tags, in code: nothing in it is followed or run."""
    card = bool(re.search(r"<CREDITCARDMSGSRSV1>|<CCSTMTRS>", text, re.I))
    out = []
    for n, block in enumerate(re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|</BANKTRANLIST>)", text,
                                         re.S | re.I), 1):
        tags = {k.upper(): v.strip() for k, v in OFX_TAG.findall(block)}
        try:
            when = _statement_date(tags.get("DTPOSTED", "")[:8])
            amount = _statement_amount(tags.get("TRNAMT", ""))
        except ValueError as exc:
            raise ValueError(f"transaction {n}: {exc}") from None
        if amount is None:
            raise ValueError(f"transaction {n}: it has no amount")
        name, memo = tags.get("NAME") or "", tags.get("MEMO") or ""
        words = f"{name} {memo}".strip() if memo and memo != name else name or memo
        out.append({"date": when, "description": words[:200], "amount": amount, "balance": None})
    tags = {k.upper(): v.strip() for k, v in OFX_TAG.findall(text)}
    ledger = re.search(r"<LEDGERBAL>(.*?)(?:</LEDGERBAL>|<AVAILBAL>|$)", text, re.S | re.I)
    closing = None
    if ledger:
        lt = {k.upper(): v.strip() for k, v in OFX_TAG.findall(ledger.group(1))}
        closing = _statement_amount(lt.get("BALAMT", "")) if lt.get("BALAMT") else None
    return {"lines": out, "account": _last_four(tags.get("ACCTID")), "institution": tags.get("ORG") or None,
            "card": card, "closing": closing, "start": tags.get("DTSTART"), "end": tags.get("DTEND")}


def _balances(lines: list[dict]) -> tuple[str | None, str | None]:
    """How the balances run: ``("bank", None)`` when each line's is the one before plus its amount, ``("card",
    None)`` when it is the one before less it (what is owed on a card), ``(None, None)`` with no balances; ``(None,
    why)`` when they do not hold together."""
    bals = [ln["balance"] for ln in lines]
    if not lines or all(b is None for b in bals):
        return None, None
    if any(b is None for b in bals):
        return None, "some lines have a balance and some do not"
    for kind, sign in (("bank", 1), ("card", -1)):
        if all(bals[i] == bals[i - 1] + sign * lines[i]["amount"] for i in range(1, len(lines))):
            return kind, None
    bad = next(i for i in range(1, len(lines)) if bals[i] != bals[i - 1] + lines[i]["amount"])
    return None, (f"line {bad + 1} ({lines[bad]['date']}, {_money(lines[bad]['amount'])}) does not take the balance "
                  f"from {_money(bals[bad - 1])} to {_money(bals[bad])}")


def parse_statement(data: bytes, name: str = "") -> dict:
    """A bank's export of a statement, read line by line: ``{institution, account, account_kind, period_from,
    period_to, opening_balance, closing_balance, year, lines, checked, problems}``. ``lines``: oldest first, each
    ``{n, date, description, amount, balance}``, money in positive and money out negative (a card's charges are
    negative). ``problems``: why it cannot be read (then nothing else is to be relied on)."""
    from nova import filetext
    text = filetext._plain_text(data)
    if text is None:
        return {"problems": ["it is not a statement's text (a CSV or OFX file)"], "lines": []}
    is_ofx = bool(filetext.ofx_type(data))
    try:
        got = _read_ofx_statement(text) if is_ofx else _read_csv_statement(text)
    except ValueError as exc:
        return {"problems": [str(exc)], "lines": []}
    lines = got["lines"]
    if not lines:
        return {"problems": ["it has no lines"], "lines": []}
    if len(lines) > STATEMENT_MOST:
        return {"problems": [f"it has {len(lines)} lines, more than the {STATEMENT_MOST} read here: send it as "
                             f"several, a few months each"], "lines": []}
    if lines[0]["date"] > lines[-1]["date"]:
        lines = lines[::-1]  # newest first, as many banks export them
    kind, why = _balances(lines)  # in the bank's own order: its balances run in it
    if not kind:
        lines = sorted(lines, key=lambda ln: ln["date"])  # no balances to keep the order of: by date
    if why:
        return {"problems": [f"its lines do not hold together with its balances: {why}"], "lines": []}
    card = got.get("card") or kind == "card"
    checked = []
    opening = closing = None
    if kind:
        sign = 1 if kind == "bank" else -1
        opening, closing = lines[0]["balance"] - sign * lines[0]["amount"], lines[-1]["balance"]
        checked.append(f"Each of its {len(lines)} lines takes the balance from the one before"
                       + (" (what is owed on the card)" if kind == "card" else "")
                       + f": from {_money(opening)} to {_money(closing)}.")
    elif is_ofx and got.get("closing") is not None:
        closing = got["closing"]
        checked.append(f"Its {len(lines)} lines, and the bank's closing balance {_money(closing)}; an OFX file gives "
                       f"no opening balance to add them up from.")
    else:
        checked.append(f"Its {len(lines)} lines as the bank gave them: it has no balances to check them against.")
    if not is_ofx and not got.get("order_sure"):
        checked.append("Its dates were read month first: none of them says which comes first.")
    if got.get("foreign"):
        checked.append(f"{got['foreign']} line(s) in US dollars only were left out: a person enters them.")
    span = [_statement_date(str(got.get(k) or "")[:8]) for k in ("start", "end") if got.get(k)]
    years: dict[int, int] = {}
    for ln in lines:
        years[ln["date"].year] = years.get(ln["date"].year, 0) + 1
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name or "")
    bank = got.get("institution") or next((b for b in ("TD", "RBC", "Scotiabank", "BMO", "CIBC", "Tangerine",
                                                       "Desjardins", "National Bank", "Simplii", "EQ Bank", "Amex")
                                          if re.search(rf"\b{re.escape(b)}\b", stem, re.I)), None)
    return {"institution": bank, "account": got.get("account"), "account_kind": "card" if card else "bank",
            "period_from": (span[0] if len(span) == 2 else lines[0]["date"]).isoformat(),
            "period_to": (span[1] if len(span) == 2 else lines[-1]["date"]).isoformat(),
            "opening_balance": opening, "closing_balance": closing, "year": max(years, key=years.get),
            "lines": [{"n": n, "date": ln["date"].isoformat(), "description": ln["description"],
                       "amount": ln["amount"], "balance": ln["balance"]} for n, ln in enumerate(lines, 1)],
            "checked": "\n".join(checked), "problems": []}


def statement_file(data: bytes) -> bool:
    """Whether a document's file is a bank's export of a statement (a CSV or an OFX/QFX file), by its bytes."""
    from nova import filetext
    return bool(filetext.ofx_type(data) or filetext.csv_type(data))


# --------------------------------------------------------------------------------------- statements: PDF
# A bank's PDF of a statement is read here too, in code: from the words printed on it, where they stand (pypdf's
# layout keeps the gaps between its columns), or, for a scan, from the words its pages were read as, on the premises.
# No model places a line or an amount. A PDF is read only when it holds together to the cent: it gives an opening and
# a closing balance, and its lines take the one to the other through every balance it prints. A line whose money is
# not marked in or out is told by those balances, when only one way adds up. Any other is kept unread: the client is
# asked for the bank's export of it, or a person sets it aside.
MONTH_WORDS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
               "november", "december")
PDF_AMOUNT = re.compile(r"(\()?([-−+])?\$?((?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})(\))?\s?(-|CR|DR|OD)?", re.I)
PDF_HEADS = (
    ("date", r"(?:transaction |trans\.? |posting |posted |post |value )?date"),
    ("description", r"transaction details|description|details|particulars|activity|transactions?"),
    ("debit", r"cheques? ?(?:&|and|/) ?debits?|withdrawals?|debits?|money out|paid out|amounts? withdrawn|charges"),
    ("credit", r"deposits? ?(?:&|and|/) ?credits?|payments? ?(?:&|and|/) ?credits?|deposits?|credits?|money in|"
               r"paid in|amounts? deposited"),
    ("amount", r"(?:transaction )?amount"),
    ("balance", r"(?:running |account )?balance"))
PDF_OPENING = re.compile(r"\b(?:opening|beginning|starting|previous(?: statement)?|last statement(?:'s)?)\s+balance\b",
                         re.I)
PDF_CLOSING = re.compile(r"\b(?:closing|ending|new|statement)\s+balance\b", re.I)
PDF_FORWARD = re.compile(r"\bbalance\s+(?:brought\s+|carried\s+)?forward\b|\b(?:brought|carried)\s+forward\b", re.I)
PDF_SUMMARY = re.compile(r"\b(?:sub)?totals?\b|\bminimum (?:amount|payment)|\bpayment due\b|\bcredit limit\b|"
                         r"\bavailable credit\b|\binterest rate\b|\bannual rate\b|\bstatement (?:period|date)\b|"
                         r"\bcontinued\b|\bpage \d+\b", re.I)
PDF_DATELESS = re.compile(r"\bpayments? (?:&|and) credits\b|\bpurchases (?:&|and)\b|\binterest\b|\bfees\b|"
                          r"\bcash advances?\b|\bbalance transfers?\b|\bother (?:charges|credits)\b", re.I)
PDF_INVESTMENT = re.compile(r"\b(?:market value|book value|holdings|portfolio|securities|units held|"
                            r"investment account|unrealized)\b", re.I)
PDF_FOREIGN = re.compile(r"\b(?:USD|EUR|GBP|US\$|exchange rate|foreign currency)\b|@\s*\d", re.I)
PDF_DATE = (r"(?:[A-Za-z]{3,9}\.? ?\d{1,2}/\d{2,4}|[A-Za-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2} [A-Za-z]{3,9}\.?,? \d{4}|"
            r"\d{4}-\d{2}-\d{2}|"
            r"\d{1,2}/\d{1,2}/\d{2,4}|[A-Za-z]{3,9}\.? \d{1,2}|\d{1,2} [A-Za-z]{3,9})")
PDF_PERIOD = re.compile(rf"({PDF_DATE})\s*(?:to|-|–|—|through|thru)\s*({PDF_DATE})", re.I)
BANKS = (("RBC", r"\bRBC\b|Royal Bank"), ("TD", r"\bTD\b|Toronto-Dominion"), ("Scotiabank", r"Scotiabank|Bank of Nova"
         r" Scotia"), ("BMO", r"\bBMO\b|Bank of Montreal"), ("CIBC", r"\bCIBC\b|Canadian Imperial"),
         ("Tangerine", r"\bTangerine\b"), ("Desjardins", r"\bDesjardins\b"), ("National Bank", r"National Bank|"
         r"Banque Nationale"), ("Simplii", r"\bSimplii\b"), ("EQ Bank", r"\bEQ Bank\b"),
         ("Amex", r"\bAmex\b|American Express"))
PDF_UNKNOWN = 14  # the most lines between two balances whose money in or out is told by those balances


def _pdf_amount(text: str) -> tuple[Decimal, str | None] | None:
    """An amount printed on a statement and how it is marked: ``-`` (a minus, brackets), ``+``, ``cr``, ``dr``,
    ``od`` (overdrawn), or None; None for words that are not an amount (one with no cents, a rate)."""
    m = PDF_AMOUNT.fullmatch(text.strip())
    if not m or bool(m.group(1)) != bool(m.group(4)):
        return None
    mark = ("-" if m.group(1) or m.group(2) in ("-", "−") or m.group(5) == "-" else
            "+" if m.group(2) == "+" else (m.group(5) or "").lower() or None)
    return Decimal(m.group(3).replace(",", "")), mark


def _pdf_tokens(line: str) -> list[list]:
    """A printed line's words, each ``[start, end, text]`` (where it stands on the line): a $ apart from its amount,
    and a CR, DR, OD or minus after one, are taken with it."""
    out: list[list] = []
    for m in re.finditer(r"\S+", line):
        t = [m.start(), m.end(), m.group()]
        if out and out[-1][2] == "$" and _pdf_amount(t[2]):
            out[-1] = [out[-1][0], t[1], "$" + t[2]]
        elif out and t[2].upper() in ("CR", "DR", "OD", "-") and _pdf_amount(out[-1][2]) and \
                not re.search(r"(?:CR|DR|OD|-)$", out[-1][2], re.I):
            out[-1] = [out[-1][0], t[1], f"{out[-1][2]} {t[2]}"]
        else:
            out.append(t)
    return out


def _pdf_month(word: str) -> int | None:
    w = word.lower().rstrip(".")
    return next((i for i, n in enumerate(MONTH_WORDS, 1) if w in (n, n[:3]) or w == "sept" and i == 9), None)


def _pdf_date(text: str, order: str = "mdy") -> tuple[int | None, int, int] | None:
    """A date as a statement prints it, ``(year or None, month, day)``: 2025-01-03, 01/03(/2025), Jan 3(, 2025),
    JAN03, JAN 03/25, January 3, 3 Jan(uary)( 2025), 03JAN, 3-Jan-25. ``order``: whether a/b is month first."""
    s = text.strip().rstrip(",").lower()
    y = None
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        y, mo, d = (int(g) for g in m.groups())
    elif m := re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?", s):
        a, b = int(m.group(1)), int(m.group(2))
        mo, d = (a, b) if order == "mdy" else (b, a)
        y = int(m.group(3)) if m.group(3) else None
    elif m := re.fullmatch(r"([a-z]{3,9})\.? ?(\d{1,2})(?:,? (\d{4})|/(\d{4}|\d{2}))?", s):
        mo, d = _pdf_month(m.group(1)), int(m.group(2))
        y = int(m.group(3) or m.group(4)) if m.group(3) or m.group(4) else None
    elif m := re.fullmatch(r"(\d{1,2})[ -]?([a-z]{3,9})\.?(?:[ ,-]+(\d{4})|-(\d{2}))?", s):
        mo, d = _pdf_month(m.group(2)), int(m.group(1))
        y = int(m.group(3) or m.group(4)) if m.group(3) or m.group(4) else None
    else:
        return None
    y = y + 2000 if y is not None and y < 100 else y
    return (y, mo, d) if mo and 1 <= d <= 31 else None


def _pdf_lead_date(toks: list[list], order: str) -> tuple[tuple | None, int]:
    """The date a line starts with, and how many of its words it is."""
    for k in (3, 2, 1):
        if len(toks) >= k and (got := _pdf_date(" ".join(t[2] for t in toks[:k]), order)):
            return got, k
    return None, 0


def _pdf_headings(line: str, toks: list[list]) -> list[tuple[str, int, int]] | None:
    """A table's row of headings (Date, Description, Withdrawals, Deposits, Balance), each ``(what, start, end)``;
    None for any other line."""
    if any(_pdf_amount(t[2]) for t in toks):
        return None
    low, found = line.lower(), []
    for what, rx in PDF_HEADS:
        for m in re.finditer(rf"(?<![a-z])(?:{rx})(?:\s*\(\$\))?(?![a-z])", low):
            found.append((what, m.start(), m.end()))
    found.sort(key=lambda h: h[1] - h[2])  # the longest first: "transaction date" over "transaction"
    heads: list[tuple[str, int, int]] = []
    for h in found:
        if all(h[2] <= o[1] or h[1] >= o[2] for o in heads):
            heads.append(h)
    kinds = {h[0] for h in heads}
    covered = sum(len(line[h[1]:h[2]].replace(" ", "")) for h in heads)
    if len(kinds) < 2 or not kinds & {"debit", "credit", "amount", "balance"} or \
            covered < 0.7 * len(line.replace(" ", "")):
        return None
    return sorted(heads, key=lambda h: h[1])


def _pdf_column(tok: list, cols) -> str | None:
    """Under which heading a word stands: the one it overlaps most, else the nearest by its edges or middle."""
    if not cols:
        return None

    def near(h):
        overlap = min(tok[1], h[2]) - max(tok[0], h[1])
        return (-overlap, 0) if overlap > 0 else (0, min(abs(tok[0] - h[1]), abs(tok[1] - h[2]),
                                                          abs(tok[0] + tok[1] - h[1] - h[2]) / 2))
    return min(cols, key=near)[0]


def _pdf_table_text(page: str) -> str:
    """A page's words with any table written as one (in HTML, or Markdown's | cells |) set out in columns, as a
    printed page's are: each cell in a place of its own on its line."""
    import html
    if re.search(r"<t[dh]\b", page, re.I):
        page = re.sub(r"</t[dh]\s*>", "|", page, flags=re.I)
        page = re.sub(r"</tr\s*>|<br\s*/?>|</p\s*>|</div\s*>|</h\d\s*>", "\n", page, flags=re.I)
        page = html.unescape(re.sub(r"<[^>]*>", " ", page))
    out = []
    for line in page.splitlines():
        if line.count("|") < 1 or not re.search(r"\|", line):
            out.append(line)
            continue
        cells = line.strip().strip("|").split("|")
        if all(re.fullmatch(r"\s*:?-{3,}:?\s*", c) for c in cells):
            continue
        out.append("".join(c.strip()[:78].ljust(80) for c in cells).rstrip())
    return "\n".join(out)


def _pdf_period(text: str, order: str) -> tuple[date | None, date | None]:
    """The period a statement says it is of (from ... to ...), or the day it is of (Statement date ...)."""
    def day(raw, year=None):
        got = _pdf_date(re.sub(r"\s+", " ", raw), order)
        if not got:
            return None
        try:
            return date(got[0] or year, got[1], got[2]) if got[0] or year else None
        except (ValueError, TypeError):
            return None
    for m in PDF_PERIOD.finditer(text):
        end = day(m.group(2))
        bare = _pdf_date(re.sub(r"\s+", " ", m.group(1)), order)
        if end and bare:
            year = bare[0] or (end.year - 1 if (bare[1], bare[2]) > (end.month, end.day) else end.year)
            start = day(m.group(1), year)
            if start and start <= end <= start + timedelta(days=400):
                return start, end
    m = re.search(rf"statement (?:date|as of)\s*:?\s*({PDF_DATE})", text, re.I)
    return None, (day(m.group(1)) if m else None)


def _pdf_institution(text: str, name: str) -> str | None:
    head = "\n".join(text.splitlines()[:20]) + "\n" + re.sub(r"\.[A-Za-z0-9]{1,5}$", "", name or "")
    return next((bank for bank, rx in BANKS if re.search(rx, head, re.I)), None)


def _pdf_account(text: str) -> str | None:
    m = (re.search(r"ending in\s*(\d{4})\b", text, re.I) or
         re.search(r"(?:account|card)(?:\s+(?:number|no\.?|#))?\s*[:#]?\s*((?:[\dXx*•]{2,}[ -]?){2,}\d)", text, re.I))
    return _last_four(m.group(1)) if m else None


def _pdf_solve(lines: list[dict], opening: Decimal, closing: Decimal, step: int) -> str | None:
    """Each line's money in or out (``flow``) where it is not marked, and every line's balance after it, from the
    balances: from the opening, through each one printed, to the closing. ``step``: 1 for a bank (a line adds to
    its balance), -1 for a card (its balance is what is owed). Why they do not hold together, or None."""
    marks = [(i, ln["balance"]) for i, ln in enumerate(lines) if ln["balance"] is not None]
    spans, before, at = [], -1, opening
    for i, bal in marks:
        spans.append((range(before + 1, i + 1), at, bal))
        before, at = i, bal
    spans.append((range(before + 1, len(lines)), at, closing))
    for idx, start, end in spans:
        need = (end - start) * step
        known = sum((lines[j]["flow"] for j in idx if lines[j]["flow"] is not None), ZERO)
        unknown = [j for j in idx if lines[j]["flow"] is None]
        first, final = (lines[idx[0]]["date"], lines[idx[-1]]["date"]) if len(idx) else (None, None)
        where = (f"its lines of {first}" if first == final else f"its lines from {first} to {final}") if first else \
            "after its last line"
        if not unknown:
            if known != need:
                return f"{where} do not take the balance from {_money(start)} to {_money(end)}"
            continue
        if len(unknown) > PDF_UNKNOWN:
            return (f"{where} are {len(unknown)} lines that do not say whether they are money in or out, between "
                    f"two balances: more than the {PDF_UNKNOWN} told by its balances")
        found = []
        for bits in range(1 << len(unknown)):
            if known + sum((lines[j]["value"] if bits >> k & 1 else -lines[j]["value"]
                            for k, j in enumerate(unknown)), ZERO) == need:
                found.append(bits)
                if len(found) > 1:
                    break
        if len(found) != 1:
            return (f"{where} do not take the balance from {_money(start)} to {_money(end)}" if not found else
                    f"{where} do not say which are money in and which out, and more than one way adds up")
        for k, j in enumerate(unknown):
            lines[j]["flow"] = lines[j]["value"] if found[0] >> k & 1 else -lines[j]["value"]
            lines[j]["told"] = True
    bal = opening
    for ln in lines:
        bal += step * ln["flow"]
        ln["running"] = bal
    return None


def parse_pdf_statement(pages: list[str], name: str = "", scanned: bool = False) -> dict:
    """A bank's PDF of a statement, read from the words of its pages (as printed, in columns; ``scanned``: as a scan's
    pages were read, where nothing stands under its heading), in the shape :func:`parse_statement` gives. Every line
    with a date and an amount is one of its lines; the balances it prints must hold together with them, to the
    cent, or it is not read (``problems``: why, with what could be told of it: its bank, account and period)."""
    pages = [_pdf_table_text(p or "") for p in pages]
    text = "\n".join(pages)
    card = bool(re.search(r"credit limit|minimum payment|available credit|minimum (?:amount )?due", text, re.I))
    order = "dmy" if any(int(a) > 12 for a, _ in re.findall(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/\d{2,4})?(?![\d/])",
                                                              text)) else "mdy"
    lo, hi = _pdf_period(text, order)
    about = {"institution": _pdf_institution(pages[0] if pages else "", name), "account": _pdf_account(text),
             "account_kind": "card" if card else "bank", "period_from": lo and lo.isoformat(),
             "period_to": hi and hi.isoformat()}

    def bad(why):
        return {**about, "problems": [why], "lines": []}

    def balance(money):  # a printed balance: a card's is what is owed (a credit balance, CR, is below nothing)
        v, mark = money
        return -v if mark in (("-", "cr") if card else ("-", "dr", "od")) else v

    lines: list[dict] = []
    opening, closing = set(), set()
    cols = day = pending = None
    for page in pages:
        rows = page.splitlines()
        table, last, taken = False, None, -1  # last: the line a following line of words goes on from
        for r, row in enumerate(rows):
            toks = _pdf_tokens(row)
            if r == taken:  # the amount of the balance named on the line above
                continue
            if not toks:
                last = None
                continue
            head = _pdf_headings(row, toks)
            if head:
                cols, table, last, pending = head, True, None, None
                continue
            when, k = _pdf_lead_date(toks, order)
            if when:  # a second date (the day it was posted) is let go
                k += _pdf_lead_date(toks[k:], order)[1]
            money, j, tail = [], len(toks), None
            while j > k:
                t = toks[j - 1]
                got = _pdf_amount(t[2])
                where = _pdf_column(t, cols) if not scanned else None
                if got and where not in ("date", "description"):
                    money.insert(0, (got, where, t))
                    j -= 1
                    continue
                if not when and tail is None and (money or where == "date") and (d := _pdf_date(t[2], order)):
                    tail = d  # a date printed in a column of its own, after the description (as TD does)
                    j -= 1
                    continue
                break
            words = re.sub(r"\s+", " ", " ".join(t[2] for t in toks[k:j])).strip()
            whole = re.sub(r"\s+", " ", row).strip()
            named = PDF_OPENING.search(row) or PDF_CLOSING.search(row) or PDF_FORWARD.search(row)
            if named:  # its amount: the first after its words (a card's prints its limit beside it), or the line below
                value = next((got for t in toks if t[0] >= named.end() and (got := _pdf_amount(t[2]))), None)
                if value is None and r + 1 < len(rows):
                    below = _pdf_tokens(rows[r + 1])
                    value = _pdf_amount(below[0][2]) if len(below) == 1 else None
                    taken = r + 1 if value is not None else taken
                if value is not None:
                    if PDF_OPENING.search(whole) or PDF_FORWARD.search(whole) and not lines:
                        opening.add(balance(value))
                    elif PDF_CLOSING.search(whole):
                        closing.add(balance(value))
                    elif lines[-1]["balance"] is None:  # a balance carried forward: the line before's
                        lines[-1]["balance"] = balance(value)
                    elif lines[-1]["balance"] != balance(value):
                        return bad(f"the balance it carries forward ({_money(balance(value))}) is not the one before "
                                   f"it ({_money(lines[-1]['balance'])})")
                last = pending = None
                continue
            dateless = not when and not tail
            if PDF_SUMMARY.search(whole) or dateless and not money and not pending and PDF_DATELESS.search(words):
                last = pending = None  # a total, or the heading of a kind of lines (Payments & credits)
                continue
            if not money:
                if when and not words:
                    day, pending, last = when, None, None  # a day printed once, over its lines
                elif when:
                    day, pending, last = when, {"date": when, "words": words}, None  # its amounts on the next line
                elif (pending or last is not None) and table and len(words) <= 200:
                    if not cols or scanned or not any(h[0] == "description" for h in cols) or \
                            toks[0][0] >= next(h[1] for h in cols if h[0] == "description") - 2:
                        held = pending if pending else last
                        held["words" if pending else "description"] = \
                            (held["words" if pending else "description"] + " " + words).strip()[:200]
                continue
            if dateless and PDF_FOREIGN.search(words) and last is not None:
                last["description"] = (last["description"] + " " + words).strip()[:200]  # the amount abroad
                continue
            if card and dateless and not pending:  # a card prints each line's date: an amount with none is a total
                last = None
                continue
            if pending and dateless:
                when, words = pending["date"], (pending["words"] + " " + words).strip()
            pending = None
            at = when or tail or (day if table else None)
            if at is None:
                last = None
                continue  # an amount outside the table of lines: a summary
            bal = None
            if len(money) >= 2 and (money[-1][1] == "balance" or not cols or scanned):
                bal = balance(money.pop()[0])
            if len(money) == 1 and money[0][1] == "balance" and cols and not scanned:
                if words or not lines or lines[-1]["balance"] is not None:
                    return bad(f"its line {words or _pdf_shown(at)} has a balance and no amount")
                lines[-1]["balance"] = balance(money[0][0])
                continue
            if len(money) != 1:
                count = len(money) + (bal is not None)
                return bad(f"its line on {_pdf_shown(at)} ({words or 'no description'}) has {count} amounts")
            (value, mark), where, _ = money[0]
            if card:
                flow = value if mark in ("-", "cr") or mark is None and where == "credit" else -value
            else:
                flow = (-value if mark in ("-", "dr") else value if mark in ("cr", "+") else
                        -value if where == "debit" else value if where == "credit" else None)
            last = {"when": at, "description": words[:200], "value": value, "mark": mark, "flow": flow,
                    "balance": bal}
            lines.append(last)
            day, table = at, True
    if not lines:
        return bad("no line of it has both a date and an amount")
    if len(lines) > STATEMENT_MOST:
        return bad(f"it has {len(lines)} lines, more than the {STATEMENT_MOST} read here")
    ends = ""
    if not closing and lines[-1]["balance"] is not None and len(opening) == 1:  # the last line's balance
        closing.add(lines[-1]["balance"])
        ends = " (it prints no closing balance: its last line's is taken as it)"
    if len(opening) != 1 or len(closing) != 1:
        which = "an opening" if len(opening) != 1 else "a closing"
        return bad(f"it gives {'no' if not (opening if which == 'an opening' else closing) else 'more than one'} "
                   f"{which[3 if which.startswith('an') else 2:]} balance")
    if not card and any(ln["mark"] in ("-", "dr") for ln in lines):  # it marks money out: the rest is in
        for ln in lines:
            ln["flow"] = ln["value"] if ln["flow"] is None else ln["flow"]
    yearless = False
    for ln in lines:
        y, mo, d = ln["when"]
        if y is None:
            yearless = True
            picks = []
            for year in sorted({lo.year, hi.year} if lo and hi else {hi.year, hi.year - 1} if hi else set()):
                try:
                    dt = date(year, mo, d)
                except ValueError:
                    continue
                if (lo or hi - timedelta(days=62)) - timedelta(days=10) <= dt <= hi + timedelta(days=10):
                    picks.append(dt)
            if len(picks) != 1:
                return bad(f"its line {ln['description'] or ''} is dated {_pdf_shown(ln['when'])}, with no year, "
                           f"and its period does not say which")
            ln["date"] = picks[0]
        else:
            try:
                ln["date"] = date(y, mo, d)
            except ValueError:
                return bad(f"{_pdf_shown(ln['when'])} is not a date")
            if lo and hi and not lo - timedelta(days=10) <= ln["date"] <= hi + timedelta(days=10):
                return bad(f"its line {ln['description']} is dated {ln['date']}, outside its period")
        ln["date"] = ln["date"].isoformat()
    opening_v, closing_v = opening.pop(), closing.pop()
    step = -1 if card else 1
    why = _pdf_solve(lines, opening_v, closing_v, step)
    if why and lines[0]["date"] > lines[-1]["date"]:  # newest first
        lines = [{**ln, "flow": None if ln.get("told") else ln["flow"]} for ln in lines[::-1]]
        why = _pdf_solve(lines, opening_v, closing_v, step)
    if why:
        return bad(f"its lines do not hold together with its balances: {why}")
    printed = sum(ln["balance"] is not None for ln in lines)
    told = sum(bool(ln.get("told")) for ln in lines)
    source = "the words its scanned pages were read as, on the premises" if scanned else "its printed words"
    checked = [f"Read from {source}, in code: its {len(lines)} lines take the balance from {_money(opening_v)} to "
               f"{_money(closing_v)}"
               + (" (what is owed on the card)" if card else "") + ends
               + (f", through each of the {printed} balances it prints" if printed else "") + ", to the cent."]
    if told:
        checked.append(f"Whether {'its one line' if told == 1 else f'{told} of its lines'} took money in or out "
                       f"was told by its balances, which it does not mark: only one way adds up.")
    if yearless:
        checked.append("Its lines' dates give no year: each has the year its period gives it.")
    if scanned:
        checked.append("A scan's words can be misread: its lines are kept because they add up to its balances.")
    years: dict[int, int] = {}
    for ln in lines:
        years[int(ln["date"][:4])] = years.get(int(ln["date"][:4]), 0) + 1
    return {**about, "period_from": (lo.isoformat() if lo else lines[0]["date"]),
            "period_to": (hi.isoformat() if hi else lines[-1]["date"]),
            "opening_balance": opening_v, "closing_balance": closing_v, "year": max(years, key=years.get),
            "lines": [{"n": n, "date": ln["date"], "description": ln["description"], "amount": ln["flow"],
                       "balance": ln["running"]} for n, ln in enumerate(lines, 1)],
            "checked": "\n".join(checked), "problems": []}


def _day_shown(iso) -> str:
    """A day as a client reads it: 2025-01-31 is January 31, 2025."""
    try:
        day = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    return f"{MONTH_WORDS[day.month - 1].title()} {day.day}, {day.year}"


def _pdf_shown(when) -> str:
    y, mo, d = when
    return f"{MONTH_WORDS[mo - 1][:3].title()} {d}" + (f", {y}" if y else "")


def _doc_file(hub, doc) -> tuple[bytes, dict] | None:
    att = doc.get("file") if isinstance(doc.get("file"), dict) else None
    got = hub.db.get_file(att["blob"]) if att and att.get("blob") else None
    return (got[0], att) if got else None


def act_t1_document_check(engine, run, step, params, actor):
    """t1.document_check (a document's run, as it is received): whether it is new, how many pages it has, and what is
    on which, when its words say so. A file the client already sent (the same bytes, on another of their documents
    or slips) is a duplicate (``duplicate_of``), and goes no further. A photo, or a single page, is one part, read as
    a slip. A PDF whose every page has words is sorted from them, here (:func:`sort_by_words`); when they leave it
    unsure, its words are written on the document page by page, each after [page N], and the documents agent sorts it.
    A scan of several pages is sorted by the documents agent, whose models read its pages on the premises. One with
    pages of words and pages that are pictures, or one too long or locked to read here, is sorted by a person
    (``by_hand``: why)."""
    from nova import filetext
    hub, ref = engine.hub, run["record"]
    doc = _read(hub, ref)
    got = _doc_file(hub, doc)
    if got is None:
        raise ValueError(f"{hub.key_of(ref) or ref} has no file to sort")
    data, att = got
    client = _ref(doc.get("client"))
    for rtype in ("ReceivedDocument", "TaxSlip", "Receipt"):  # the same bytes, sent before
        for r in _client_records(hub, client, rtype):
            other = f"{rtype}/{r['id']}"
            if other != ref and r.get("status") != "rejected" and (r.get("file") or {}).get("blob") == att["blob"]:
                note = f"The same file as {hub.key_of(other) or other}, already on file: not sorted again."
                _set(hub, actor, ref, run, duplicate_of=other, note=note)
                return {"duplicate_of": other, "parts": None, "by_hand": None, "pages": None, "summary": note}
    if data[:5] != b"%PDF-" and statement_file(data):  # a bank's own export: read here, in code, line by line
        read = parse_statement(data, att.get("name") or "")
        if read["problems"]:
            by_hand = (f"it is a bank's export of a statement whose lines cannot be read here ({read['problems'][0]}): "
                       f"a person sorts it")
            _set(hub, actor, ref, run, pages=1, note=f"To sort by hand: {by_hand}.")
            return {"duplicate_of": None, "parts": None, "by_hand": by_hand, "pages": 1,
                    "summary": f"To sort by hand: {by_hand}."}
        _set(hub, actor, ref, run, pages=1)
        return {"duplicate_of": None, "parts": ["1: statement"], "by_hand": None, "pages": 1,
                "summary": f"A bank's export of a statement: {len(read['lines'])} lines, read here."}
    words = filetext.pdf_pages(data)
    pages = filetext.pdf_page_count(data) or 1
    parts = by_hand = None
    if words is None:  # a photo, or a file of words that is not a PDF: one part
        if data[:5] == b"%PDF-":
            by_hand = "the PDF cannot be read here (locked or broken): a person sorts it"
        else:
            kind = _page_kind(filetext.text_of(data, att.get("name") or "", att.get("contentType") or "") or "")
            parts = [f"1: {kind or 'document'}"]
    elif pages > filetext.MAX_PAGES:
        by_hand = f"it has {pages} pages, more than the {filetext.MAX_PAGES} read here: a person sorts it"
    elif all(not w for w in words):  # a scan
        parts = ["1: document"] if pages == 1 else None
    elif any(not w for w in words) and filetext.scanned_pages(data):
        scans = [str(n) for n, w in enumerate(words, 1) if not w]
        by_hand = (f"page{'s' if len(scans) > 1 else ''} {', '.join(scans)} {'are' if len(scans) > 1 else 'is a'} "
                   f"picture{'s' if len(scans) > 1 else ''}, and the rest have words: a person sorts it")
    else:
        sorted_ = [(1, 1, _page_kind(words[0]) or "document")] if pages == 1 else sort_by_words(words)
        parts = [f"{_pages(a, b)}: {k}" for a, b, k in sorted_] if sorted_ else None
    extra = {}
    if parts is None and not by_hand and words and any(words):  # the agent sorts it from its words, page by page
        extra["text"] = "\n\n".join(f"[page {n}]\n{w}" for n, w in enumerate(words, 1))
    if by_hand:
        extra["note"] = f"To sort by hand: {by_hand}."
    _set(hub, actor, ref, run, pages=pages, **extra)  # the edge out moves it on: the workflow says where
    summary = (f"To sort by hand: {by_hand}." if by_hand else
               f"{pages} page(s): " + ", ".join(parts) + "." if parts else
               f"{pages} pages, for the documents agent to sort.")
    return {"duplicate_of": None, "parts": parts, "by_hand": by_hand, "pages": pages, "summary": summary}


def act_t1_document_split(engine, run, step, params, actor):
    """t1.document_split: each part of a sorted document that is a slip, tax receipt or notice becomes a slip of its own
    (a TaxSlip of the client, of those pages of the file, ``document`` naming where it came from), which slip-intake
    reads; a store's or a supplier's receipt becomes a Receipt, which receipt-intake reads. A bank or card statement is
    read into Statement records (:func:`_statement_read`, :func:`_statements_of`): a bank's export of it, or its PDF,
    from the words printed on its pages or those its scanned pages were read as. A PDF of one that cannot be read is an
    unread Statement (:func:`_unread_statement`), for which the client is asked for the bank's export; any other
    statement (an investment account's) is kept on the document, for the books. The document then says what is in it,
    and which slip was made of which pages (``parts``, ``slips``). ``words``: what was read of a scan's pages, kept on
    the document."""
    from nova import filetext
    hub, ref = engine.hub, run["record"]
    doc = _read(hub, ref)
    got = _doc_file(hub, doc)
    parts, problems = parse_parts(params.get("parts"))
    problems += parts_problems(parts, doc.get("pages")) if not problems else []
    if got is None or problems:
        raise ValueError(f"{hub.key_of(ref) or ref} cannot be split: " + ("; ".join(problems) or "it has no file"))
    data, att = got
    key = hub.key_of(ref) or ref
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", att.get("name") or "document")
    whole = len(parts) == 1
    lines, slips, receipts = [], [], []
    made, held, unread = [], 0, 0
    words = str(params.get("words") or "").strip()
    for first, last, kind in parts:
        pages = _pages(first, last)
        if kind == "statement":
            read = _statement_read(data, att, first, last, whole, words or str(doc.get("text") or ""))
            srefs = [] if read["problems"] else _statements_of(hub, actor, run, doc, ref, read)
            if read["problems"] and read.get("bank"):
                srefs = [_unread_statement(engine, actor, run, doc, ref, read)]
                unread += 1
            made += srefs
            held += not srefs
            shown = ", ".join(hub.key_of(s) or s for s in srefs)
            lines.append(f"{pages}: statement, not read ({read['problems'][0]}) → {shown}" if read["problems"] and srefs
                         else f"{pages}: statement → {shown}" if srefs else
                         f"{pages}: statement, every line already on file" if not read["problems"] else
                         f"{pages}: statement (kept for the books)")
            continue
        what = "The whole of" if whole else f"Page{'s' if first != last else ''} {pages} of"
        rtype = "Receipt" if kind == "receipt" else "TaxSlip"
        if whole:
            part = att
        else:
            part = hub.add_file(actor, rtype, filetext.pdf_part(data, first, last), f"{stem} p{pages}.pdf",
                                "application/pdf")
        if kind == "receipt":
            rc = hub.create_record(actor, "Receipt", {
                "client": doc["client"], "status": "received", "source": doc.get("source") or "upload",
                "received_on": doc.get("received_on") or _today(engine).isoformat(), "file": part, "document": ref,
                "note": f"{what} {key}, sorted as a receipt."}, run_id=run["id"])
            rref = f"Receipt/{rc['id']}"
            receipts.append(rref)
            lines.append(f"{pages}: receipt → {hub.key_of(rref) or rref}")
            continue
        slip = hub.create_record(actor, "TaxSlip", {
            "client": doc["client"], "status": "received", "source": doc.get("source") or "upload",
            "received_on": doc.get("received_on") or _today(engine).isoformat(), "file": part, "document": ref,
            "note": f"{what} {key}, sorted as {kind}."}, run_id=run["id"])
        sref = f"TaxSlip/{slip['id']}"
        slips.append(sref)
        lines.append(f"{pages}: {kind} → {hub.key_of(sref) or sref}")
    extra = {}
    if words and not str(doc.get("text") or "").strip():
        extra["text"] = words
    _set(hub, actor, ref, run, parts="\n".join(lines), slips=slips, **({"statements": made} if made else {}),
         **({"receipts": receipts} if receipts else {}), **extra)
    return {"slips": slips, "statements": made, "receipts": receipts,
            "summary": f"{len(slips)} slip(s) made of {key}"
                       + (f"; {len(receipts)} receipt(s), for the books" if receipts else "")
                       + (f"; {len(made) - unread} statement(s) read line by line" if len(made) > unread else "")
                       + (f"; {unread} statement(s) that could not be read, asked for as the bank exports them"
                          if unread else "")
                       + (f"; {held} statement(s) kept for the books" if held else "") + "."}


def _statement_read(data, att, first, last, whole, words) -> dict:
    """What pages ``first`` to ``last`` of a document read as, as a statement (:func:`parse_statement`'s shape): a
    bank's export of it (a CSV or OFX file, the whole document), or a PDF, from the words printed on those pages
    (:func:`parse_pdf_statement`) or, for a scan, those its pages were read as on the premises (``words``, each page's
    after [page N]). ``problems``: why it is not read; ``bank``: whether its words say it is a bank or card statement
    (an investment account's is not one, kept for the books)."""
    from nova import filetext
    name = att.get("name") or ""
    if data[:5] != b"%PDF-":
        if whole and statement_file(data):
            got = parse_statement(data, name)
            return {**got, "bank": True}
        return {"problems": ["it is not a PDF, or a bank's export of a statement"], "lines": []}
    printed = filetext.pdf_layout_pages(data)
    printed = printed[first - 1:last] if printed else []
    scanned = not any(p.strip() for p in printed)
    if scanned:
        sections = dict(re.findall(r"^\[page (\d+)\]\n(.*?)(?=^\[page \d+\]$|\Z)", words, re.M | re.S))
        printed = [sections.get(str(n), "") for n in range(first, last + 1)]
    if not any(p.strip() for p in printed):  # sorted by a person, from the file: what it is, it does not say here
        return {"problems": ["its pages' words could not be read here"], "lines": []}
    got = parse_pdf_statement(printed, name, scanned=scanned)
    text = "\n".join(printed)
    bank = bool(PDF_OPENING.search(text) or PDF_CLOSING.search(text) or PDF_FORWARD.search(text) or
                got.get("account_kind") == "card") and not PDF_INVESTMENT.search(text)
    return {**got, "bank": bank or not got["problems"]}


def _unread_statement(engine, actor, run, doc, ref, read) -> str:
    """An unread Statement of a client's PDF statement whose lines could not be read here: what could be told of it
    (its bank, account and period) and why not, with no lines. Its lines are not on the return, which waits for it:
    the client is asked for the bank's export of it (a CSV or OFX file), whose lines then set it aside, or a person
    sets it aside. The year's return asks the client for it, or, drafted, is drafted again (it waits for it)."""
    hub = engine.hub
    lo, hi = read.get("period_from"), read.get("period_to")
    if lo and hi:
        mid = date.fromisoformat(lo) + (date.fromisoformat(hi) - date.fromisoformat(lo)) / 2
        year = mid.year
    elif hi:
        year = int(hi[:4])
    else:
        year = int(str(doc.get("received_on") or _today(engine).isoformat())[:4]) - 1
    rec = hub.create_record(actor, "Statement", {
        "client": doc["client"], "status": "unread", "document": ref, "year": year,
        "period_from": lo, "period_to": hi, "institution": read.get("institution"), "account": read.get("account"),
        "account_kind": read.get("account_kind") or "bank",
        "checked": f"Not read: {read['problems'][0]}. Its lines are not on the return: the client is asked for the "
                   f"bank's export of it (a CSV or OFX file), or a person sets it aside.",
        "lines": []}, run_id=run["id"])
    sref = f"Statement/{rec['id']}"
    schedules, ret = _schedules(hub, _ref(doc.get("client")), year)
    if schedules and ret and not _reopen_drafted(engine, hub, actor, run, ret, f"a statement came that could not be "
                                                                              f"read here: {hub.key_of(sref) or sref}"):
        if ret.get("status") in T1_GATHERING:
            refresh_still_needed(hub, actor, run, f"T1Return/{ret['id']}")
    return sref


def _statements_of(hub, actor, run, doc, ref, read) -> list[str]:
    """The Statements a statement read here is kept as (of the client, :func:`_statement_read`): a long one as
    several, at most STATEMENT_PART lines each and each of one calendar year (a return counts a statement in its
    year), with the balances before and after each one's lines. A line already on another of the client's statements
    of the same account (the same day, amount and words: statements sent that overlap) is left out, and the statement
    says so. An unread statement of the same account whose period this one's overlaps is set aside: its lines are
    these."""
    client = _ref(doc.get("client"))
    seen: dict[tuple, int] = {}
    for other in _client_records(hub, client, "Statement"):
        if read["account"] and other.get("account") == read["account"]:
            for ln in other.get("lines") or []:
                k = (str(ln.get("date")), _cents(ln.get("amount")), str(ln.get("description") or ""))
                seen[k] = seen.get(k, 0) + 1
    years: dict[str, list] = {}  # each year's lines not on file yet, each with its place in the export
    dropped = 0
    for i, ln in enumerate(read["lines"]):
        k = (ln["date"], _cents(ln["amount"]), ln["description"])
        if seen.get(k):
            seen[k] -= 1
            dropped += 1
            continue
        years.setdefault(ln["date"][:4], []).append((i, ln))
    pieces = [rows[n:n + STATEMENT_PART] for rows in years.values() for n in range(0, len(rows), STATEMENT_PART)]
    whole, made = read["lines"], []
    for number, piece in enumerate(pieces, 1):
        checked = [read["checked"]]
        if len(pieces) == 1:
            at = {k: read[k] for k in ("year", "period_from", "period_to", "opening_balance", "closing_balance")}
        else:
            first, last = piece[0][0], piece[-1][0]
            at = {"year": int(piece[0][1]["date"][:4]), "period_from": piece[0][1]["date"],
                  "period_to": piece[-1][1]["date"],
                  "opening_balance": whole[first - 1]["balance"] if first else read["opening_balance"],
                  "closing_balance": read["closing_balance"] if last == len(whole) - 1 else whole[last]["balance"]}
            checked.append(f"Part {number} of {len(pieces)}: from lines {first + 1} to {last + 1} of the {len(whole)} "
                           f"in the export (a long one, or one of two years, is kept in parts).")
        if dropped and number == 1:
            checked.append(f"{dropped} line(s) already on another statement of this account (the same day, amount and "
                           f"words) were left out.")
        rec = hub.create_record(actor, "Statement", {
            "client": doc["client"], "status": "received", "document": ref, **at,
            "institution": read["institution"], "account": read["account"], "account_kind": read["account_kind"],
            "checked": "\n".join(checked),
            "lines": [{**ln, "n": n} for n, (_, ln) in enumerate(piece, 1)]}, run_id=run["id"])
        made.append(f"Statement/{rec['id']}")
    lo, hi = read["period_from"], read["period_to"]
    for other in _client_records(hub, client, "Statement") if made and read["account"] else ():
        if other.get("status") == "unread" and other.get("account") == read["account"] and \
                (other.get("institution") or read["institution"]) == read["institution"] and \
                str(other.get("period_from") or other.get("period_to") or "") <= hi and \
                str(other.get("period_to") or "9999") >= lo:
            shown = ", ".join(hub.key_of(m) or m for m in made)
            _set(hub, actor, f"Statement/{other['id']}", run, status="kept",
                 note=f"Its lines came from {shown}, of the same account and period, read here.")
    return made


def guard_document_sort(values, ctxview, hub=None):
    """The parts are written as parts (``1: T4``, ``2-3: statement``), each of a kind a part is, and every page of the
    document is in one, in order, to the last. An agent sorts what it read: each page of a scan was read (its words
    are after [page N]); a page that was not is for a person, who sees the file."""
    ctx = ctxview.get("context") or {}
    doc = next(iter(ctx.get("record:client-documents") or []), {})
    pages = doc.get("pages")
    parts, problems = parse_parts(values.get("parts"))
    agent = (ctxview.get("by") or {}).get("kind") == "agent"
    if agent:
        problems += [f"{k!r} is Nova's word for a part it did not sort; say what it is ({', '.join(SORT_KINDS)})"
                     for _, _, k in parts if k == "document"]
    if not problems:
        problems += parts_problems(parts, pages)
    words = str(values.get("text") or "") + "\n" + str(doc.get("text") or "")
    if agent and pages:
        unread = [str(n) for n in range(1, int(pages) + 1) if not re.search(rf"^\[page {n}\]$", words, re.M)]
        if unread:
            problems.append(f"{FOR_A_PERSON}page{'s' if len(unread) > 1 else ''} {', '.join(unread)} of "
                            f"{pages} could not be read here, so the document is sorted by a person, who sees the file")
    return problems


def standin_document_sort(ctx):
    """Stands in for the documents agent sorting a document: by each page's words, as the hub would."""
    doc = next(iter(_recs(ctx, "client-documents", "ReceivedDocument")), None) or {}
    text = str(doc.get("text") or "")
    pages = re.split(r"^\[page \d+\]\n?", text, flags=re.M)[1:]
    got = sort_by_words([p.strip() for p in pages]) if pages else None
    if not got:
        return {"answer": {}, "escalate": True, "reason": "what is on which page is not clear from its words: a "
                                                          "person sorts it, from the file"}
    parts = [f"{_pages(a, b)}: {k}" for a, b, k in got]
    return {"parts": parts, "summary": f"{len(parts)} part(s): {', '.join(parts)}."}


def _summary_doc(rec):
    if rec.get("status") == "rejected":
        return "already on file" if rec.get("duplicate_of") else None
    n = len(rec.get("slips") or [])
    return f"{n} slip(s) made of it" if rec.get("status") == "sorted" else None


DOC_ACTIONS = {"t1.document_check": act_t1_document_check, "t1.document_split": act_t1_document_split}
DOC_GUARDS = {"document-sort": guard_document_sort}  # receipt-read's is in BOOKS_GUARDS, with its receipt's code
DOC_STANDINS = {"document-sort": standin_document_sort}
DOC_SUMMARIES = {"ReceivedDocument": _summary_doc}


# =====================================================================================================================
# BOOKS: a client's statements, each line placed on their return
# =====================================================================================================================
# Where a statement's line goes, by its category (the Statement's ``category`` column): a line of the statement of
# business activities (T2125), of rental income (T776), the home the business is run from (business use of home,
# its share by area), a class of capital property (CCA), or nothing on the return.
T2125_LINES = {"sales": "8000", "other-income": "8230", "advertising": "8521", "meals": "8523", "bad-debts": "8590",
               "insurance": "8690", "interest": "8710", "bank-charges": "8710", "business-taxes": "8760",
               "office": "8810", "supplies": "8811", "professional": "8860", "management": "8871", "rent": "8910",
               "repairs": "8960", "salaries": "9060", "travel": "9200", "utilities": "9220", "fuel": "9224",
               "delivery": "9275", "vehicle": "9281", "other": "9270"}
HOME_COSTS = ("home-heat", "home-utilities", "home-insurance", "home-maintenance", "home-mortgage-interest",
              "home-property-tax")
T776_LINES = {"rent-received": "8141", "rental-advertising": "8521", "rental-insurance": "8690",
              "rental-interest": "8710", "rental-office": "8810", "rental-professional": "8860",
              "rental-management": "8871", "rental-repairs": "8960", "rental-property-tax": "9180",
              "rental-utilities": "9220", "rental-salaries": "9060", "rental-other": "9270"}
CAPITAL = {"capital-8": ("business", "8"), "capital-10": ("business", "10"), "capital-10.1": ("business", "10.1"),
           "capital-12": ("business", "12"), "capital-50": ("business", "50"), "rental-capital-1": ("rental", "1"),
           "rental-capital-8": ("rental", "8")}
NOT_ON_RETURN = ("gst-hst", "transfer", "personal", "ask")
SCHEDULE_CATEGORIES = {
    "business": (*T2125_LINES, *HOME_COSTS, *(c for c, (s, _) in CAPITAL.items() if s == "business")),
    "rental": (*T776_LINES, *(c for c, (s, _) in CAPITAL.items() if s == "rental")),
}
CATEGORIES = (*SCHEDULE_CATEGORIES["business"], *SCHEDULE_CATEGORIES["rental"], *NOT_ON_RETURN)
SCHEDULE_WORDS = {"business": "self-employed (T2125)", "rental": "a rental (T776)"}

PLACED = re.compile(r"^\s*#?(\d+)\s*[:.)\-–]\s*([A-Za-z][A-Za-z0-9.\-]*)\s*(.*)$", re.S)
MONEY_WRITTEN = re.compile(r"\$\s?\d|\b\d[\d,]*\.\d{2}\b")
LONG_NUMBER = re.compile(r"\b\d{7,}\b")


def _rows(v) -> list[str]:
    """A list output as its rows (a model may give them as one text, a line each)."""
    if isinstance(v, str):
        v = v.splitlines()
    return [str(x).strip() for x in v or [] if str(x).strip()]


def parse_categories(rows) -> tuple[dict[int, tuple[str, str]], list[str]]:
    """``12: office (printer paper)`` a row: each line's number to its category and why; and what is not so."""
    out: dict[int, tuple[str, str]] = {}
    problems = []
    for raw in _rows(rows):
        m = PLACED.match(raw)
        if not m:
            problems.append(f"{raw[:80]!r} is not a line's number, its category and why (12: office (paper))")
            continue
        n, cat, why = int(m[1]), m[2].lower(), m[3].strip()
        why = why[1:-1].strip() if why.startswith("(") and why.endswith(")") else why.lstrip("-–—: ").strip()
        if n in out:
            problems.append(f"line {n} is placed twice")
        out[n] = (cat, why)
    return out, problems


def parse_questions(rows) -> tuple[dict[int, str], list[str]]:
    """``12: what was this for?`` a row: each line's number to the question asked about it."""
    out: dict[int, str] = {}
    problems = []
    for raw in _rows(rows):
        m = re.match(r"^\s*#?(\d+)\s*[:.)\-–]\s*(.+)$", raw, re.S)
        if not m:
            problems.append(f"{raw[:80]!r} is not a line's number and its question (12: what was this for?)")
            continue
        out[int(m[1])] = m[2].strip()
    return out, problems


def _schedules(hub, client_ref, year) -> tuple[list[str], dict | None]:
    """The schedules a client's return for ``year`` has (business, rental), from their file and that return, and the
    return (None when none is open)."""
    client = _read(hub, client_ref) or {}
    ret = next((r for r in _client_records(hub, client_ref, "T1Return")
                if r.get("year") == year and r.get("status") != "withdrawn"), None)
    out = []
    if client.get("self_employed") or (ret or {}).get("self_employed"):
        out.append("business")
    if (ret or {}).get("rental"):
        out.append("rental")
    return out, ret


def act_t1_statement_check(engine, run, step, params, actor):
    """t1.statement_check: what the client's return needs of a statement (``schedules``): a client who is
    self-employed or has a rental has its lines placed; one with neither keeps it (``keep``), read, for nothing on
    their return. A line a receipt of theirs is (:func:`receipt_matches`) says what was bought (``receipts``: the
    line's number, the shop and what was bought, as read: of a receipt, only these reach whoever places the lines)."""
    hub = engine.hub
    st = _read(hub, run["record"])
    client = _ref(st.get("client"))
    schedules, ret = _schedules(hub, client, st.get("year"))
    categories = _book_categories(hub, client)
    if categories:
        schedules = schedules or [s for s in ("business", "rental")
                                  if any(c in SCHEDULE_CATEGORIES[s] for c in categories)]
    words = " and ".join(SCHEDULE_WORDS[s] for s in schedules)
    if ret and ret.get("status") in T1_GATHERING:
        refresh_still_needed(hub, actor, run, f"T1Return/{ret['id']}")
    receipts = _client_records(hub, client, "Receipt") if schedules else []
    on = receipt_matches(receipts, [*_client_records(hub, client, "Statement")]) if receipts else {}
    bought = sorted((n, rc) for rc in receipts for sid, n in [on.get(rc["id"], (None, None))] if sid == st["id"])
    n = len(st.get("lines") or [])
    return {"keep": not schedules and not categories, "schedules": schedules, "lines": n,
            **({"categories": categories} if categories else {}),
            "receipts": [f"{n}: {_receipt_words(rc)}" for n, rc in bought],
            "return": f"T1Return/{ret['id']}" if ret else None,
            "business": str((ret or {}).get("business_kind") or "") or None,
            "summary": (f"The client's books are kept here: each of its {n} lines is placed on an account of theirs."
                        if categories else f"The client is {words}: each of its {n} lines is placed."
                        if schedules else "The client is neither self-employed nor has a rental: kept, read.")}


def _book_categories(hub, client_ref) -> list[str]:
    """For a client whose books are kept here, what a line of theirs may be placed on: each category one of their
    accounts in use stands for, and those not on a return (a transfer, GST/HST, personal, ask). None otherwise."""
    accounts = lib.ledger.accounts_of(hub, client_ref) if client_ref else []
    if not lib.ledger.keeps_books(hub, client_ref, accounts):
        return []
    have = {a["category"] for a in accounts if a.get("category") and a.get("status") == "active"}
    return [c for c in CATEGORIES if c in have or c in NOT_ON_RETURN]


def _statement_in(ctxview) -> dict:
    return next((r for r in (ctxview.get("context") or {}).get("record:books") or []
                 if r.get("resourceType") == "Statement"), {})


def _allowed_categories(check) -> set:
    """What the statement check says a line may be placed on: the categories of the client's books (``categories``),
    for a client whose books are kept here; otherwise those of their schedules, and those not on a return."""
    if check.get("categories"):
        return set(check["categories"])
    return {c for s in check.get("schedules") or [] for c in SCHEDULE_CATEGORIES.get(s, ())} | set(NOT_ON_RETURN)


def guard_statement_categorise(values, ctxview, hub=None):
    """Every line of the statement is placed once, on a category of the client's schedules (``check.schedules``), and
    each line put on ``ask`` has its question, and no other. What an agent writes names no amount (the code adds each
    line's date and amount to its question), no account or card number and no SIN."""
    ctx = ctxview.get("context") or {}
    st = _statement_in(ctxview)
    numbers = [int(ln["n"]) for ln in st.get("lines") or [] if ln.get("n") is not None]
    placed, problems = parse_categories(values.get("categories"))
    asked, more = parse_questions(values.get("questions"))
    problems += more
    allowed = _allowed_categories(ctx.get("check") or {})
    books = bool((ctx.get("check") or {}).get("categories"))
    for n, (cat, _) in sorted(placed.items()):
        if n not in numbers:
            problems.append(f"line {n} is not on the statement (its lines are 1 to {len(numbers)})")
        elif cat not in CATEGORIES:
            problems.append(f"line {n}: {cat!r} is not a category ({', '.join(CATEGORIES)})")
        elif cat not in allowed and books:
            problems.append(f"line {n}: no account in this client's books stands for {cat}: use one of "
                            f"{', '.join(sorted(allowed))}")
        elif cat not in allowed:
            theirs = " and ".join(SCHEDULE_WORDS[s] for s in (ctx.get("check") or {}).get("schedules") or [])
            problems.append(f"line {n}: {cat} is not on this client's return (they are {theirs or 'neither'}): use "
                            f"one of {', '.join(sorted(allowed))}")
    unplaced = [str(n) for n in numbers if n not in placed]
    if unplaced:
        problems.append(f"line{'s' if len(unplaced) > 1 else ''} {', '.join(unplaced[:20])}"
                        f"{' …' if len(unplaced) > 20 else ''} {'are' if len(unplaced) > 1 else 'is'} not placed: "
                        f"place every line once")
    for n, (cat, _) in sorted(placed.items()):
        if cat == "ask" and not asked.get(n):
            problems.append(f"line {n} is put on ask: write its question in questions ({n}: what was this for?)")
    problems += [f"question {n} is about a line not put on ask" for n in sorted(asked)
                 if placed.get(n, ("",))[0] != "ask"]
    if (ctxview.get("by") or {}).get("kind") == "agent":
        written = [*(w for _, w in placed.values()), *asked.values()]
        if any(MONEY_WRITTEN.search(w) for w in written):
            problems.append("write no amounts: each line's date and amount are added to its question here")
        if any(LONG_NUMBER.search(w) for w in written):
            problems.append("write no account or card numbers")
    return problems + guard_no_identifiers({"categories": "\n".join(_rows(values.get("categories"))),
                                            "questions": "\n".join(_rows(values.get("questions")))}, ctxview)


PLACED_BEFORE = 150  # earlier lines shown with a statement to categorise: each payee as last placed, newest first


def prov_t1_placed_before(engine, run, step, member):
    """provider t1-placed-before: how the lines of the client's other categorised statements were placed, so the same
    payee is placed the same way: each description once (its numbers aside, a store's or a reference's), as last
    placed, the newest first, without amounts; an "ask" line is not placed yet and is left out. Of these statements
    a step reads only this (its own statement is in record:books)."""
    hub = engine.hub
    st = _read(hub, run["record"]) or {}
    others = [r for r in _client_records(hub, _ref(st.get("client")), "Statement")
              if r["id"] != st.get("id") and r.get("status") == "categorised"]
    seen, lines = set(), []
    for r in hub.redact_all(member, others):
        if r.get("lines"):
            hub.note_view(member, f"Statement/{r['id']}", how=f"earlier lines for {run['id']}")
        for ln in r.get("lines") or []:
            if ln.get("category") and ln["category"] != "ask":
                lines.append((str(ln.get("date") or ""), str(ln.get("description") or ""), ln["category"]))
    out = []
    for _, description, category in sorted(lines, reverse=True):
        payee = " ".join(re.sub(r"[\d#*]+", " ", description.lower()).split())
        if payee and payee not in seen and len(out) < PLACED_BEFORE:
            seen.add(payee)
            out.append(f"{description[:80]}: {category}")
    return {"as_placed": out} if out else {}


# What the stand-in puts a line on from its words (the first rule whose words are in it, for a schedule the client
# has): a model places lines in earnest, from the client's earlier statements too.
STANDIN_RULES = [
    (("payment - thank you", "payment thank you", "transfer to", "transfer from", "tfr", "online banking transfer",
      "visa payment", "mastercard payment", "credit card payment"), {"*": "transfer"}),
    (("gst", "hst"), {"*": "gst-hst"}),
    (("rent from", "tenant", "rent received", "rent payment from"), {"rental": "rent-received"}),
    (("stripe", "square", "shopify", "invoice", "e-transfer from", "client payment", "deposit from"),
     {"business": "sales"}),
    (("service charge", "monthly fee", "account fee", "bank fee", "nsf", "overdraft"), {"business": "bank-charges"}),
    (("staples", "grand & toy", "office depot", "adobe", "microsoft", "google workspace", "dropbox", "zoom.us"),
     {"business": "office", "rental": "rental-office"}),
    (("home depot", "kent building", "rona", "plumbing", "electric ltd", "handyman"),
     {"rental": "rental-repairs", "business": "repairs"}),
    (("insurance", "intact", "aviva", "wawanesa"), {"rental": "rental-insurance", "business": "insurance"}),
    (("property tax", "hrm tax", "municipal tax", "tax bill"), {"rental": "rental-property-tax"}),
    (("property management", "management fee"), {"rental": "rental-management", "business": "management"}),
    (("nova scotia power", "ns power", "halifax water", "heritage gas"), {"rental": "rental-utilities"}),
    (("bell", "rogers", "telus", "eastlink", "fido", "koodo"), {"business": "utilities"}),
    (("esso", "irving", "shell", "petro-canada", "petro canada", "ultramar", "parking", "car wash"),
     {"business": "vehicle"}),
    (("restaurant", "tim hortons", "starbucks", "cafe", "café", "pub", "grill", "bistro"), {"business": "meals"}),
    (("air canada", "westjet", "porter", "via rail", "hotel", "marriott", "hilton", "airbnb"), {"business": "travel"}),
    (("canada post", "purolator", "fedex", "ups store"), {"business": "delivery"}),
    (("cpa", "accounting", "law office", "barristers", "legal"), {"business": "professional",
                                                                 "rental": "rental-professional"}),
    (("google ads", "facebook ads", "meta ads", "linkedin ads"), {"business": "advertising"}),
    (("sysco", "gordon food", "flour mill", "wholesale", "packaging"), {"business": "supplies"}),
    (("wagepoint", "ceridian", "payworks", "adp payroll", "payroll run"), {"business": "salaries"}),
    (("sobeys", "superstore", "loblaws", "walmart", "costco", "netflix", "spotify", "nslc", "pharmacy", "shoppers",
      "payroll deposit", "pay deposit", "salary"), {"*": "personal"}),
]


def rule_category(words: str, schedules, never=()) -> str:
    """What the stand-in puts a line or a receipt on from its words: the first rule whose words are in them with a
    category for a schedule the client has (STANDIN_RULES), none of ``never``; ask when none fits."""
    words = words.lower()
    for keys, rule in STANDIN_RULES:
        if any(k in words for k in keys):
            cat = rule.get("*") or next((rule[s] for s in schedules if s in rule), None)
            if cat and cat not in never:
                return cat
    return "ask"


RECEIPT_TOTAL = re.compile(r"^(?!.*\bsub-?\s?total\b).*\b(?:total|amount paid|total paid)\b[^\d\n]*"
                           r"(\d[\d,]*\.\d{2})", re.I | re.M)
RECEIPT_TAX = re.compile(r"^.*\b(?:hst|gst)\b[^\d\n]*(?:\d{1,2}(?:\.\d+)?\s?%[^\d\n]*)?(\d[\d,]*\.\d{2})\s*$",
                         re.I | re.M)
RECEIPT_NOT_ITEM = re.compile(r"\d\.\d{2}\b|\b\d{1,2}:\d{2}\b|\b\d{4}-\d{1,2}-\d{1,2}\b|\b(?:total|hst|gst|visa|debit|"
                              r"mastercard|amex|cash|change|approved|thank|receipt|store|tel|phone)\b"
                              r"|\bpage \d+ of \d+\b", re.I)


def read_receipt(text: str) -> dict:
    """A receipt read from its words alone, as the stand-in reads it: who it is from (its first line of words), the
    day (written YYYY-MM-DD, or with its month's name), the total (the last line saying total that is not a subtotal)
    and the GST/HST in it, how it was paid and the card's last four digits. {} when no total or day is printed."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip() and not ln.startswith("[page ")]
    totals = RECEIPT_TOTAL.findall(text or "")
    day = None
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text or "")
    if m:
        day = _as_day(f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}")
    m = None if day else re.search(r"\b([A-Za-z]{3})[A-Za-z]*\.? (\d{1,2}),? (\d{4})\b", text or "")
    if m and m[1].lower() in MONTH_NUMBERS:
        day = _as_day(f"{m[3]}-{MONTH_NUMBERS[m[1].lower()]:02d}-{int(m[2]):02d}")
    m = None if day else re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text or "")
    if m and (int(m[1]) > 12) != (int(m[2]) > 12):  # a day of the month past 12 says which is the month
        month, dom = (m[2], m[1]) if int(m[1]) > 12 else (m[1], m[2])
        day = _as_day(f"{m[3]}-{int(month):02d}-{int(dom):02d}")
    vendor = next((ln for ln in lines if re.search(r"[A-Za-z]{2}", ln)), "")
    if not totals or not day or not vendor:
        return {}
    words = (text or "").lower()
    paid = next((how for keys, how in ((("visa", "mastercard", "amex", "credit"), "card"),
                                        (("debit", "interac"), "debit"), (("cash", "change due"), "cash"))
                 if any(k in words for k in keys)), None)
    card = re.search(r"(?:\*{2,}|x{2,}|#{2,})\s?(\d{4})\b", text or "", re.I)
    tax = RECEIPT_TAX.findall(text or "")
    return {"vendor": vendor[:120], "date": day.isoformat(), "total": totals[-1].replace(",", ""),
            "sales_tax": tax[-1].replace(",", "") if tax else None, "paid_by": paid,
            "card": card[1] if card else None,
            "items": "\n".join(ln for ln in lines
                               if ln != vendor and not RECEIPT_NOT_ITEM.search(ln))[:1000] or None}


def standin_receipt_read(ctx):
    """Stands in for the documents agent: a receipt's words read in code (:func:`read_receipt`); a picture, or a
    receipt whose total or day it cannot find, goes to a person."""
    rc = next(iter(_recs(ctx, "client-documents", "Receipt")), None)
    got = read_receipt(str((rc or {}).get("text") or ""))
    if not got and (ctx["context"].get("file:file") or {}).get("picture"):
        return {"answer": {}, "escalate": True, "reason": "the receipt is a picture, with no words to read: a person "
                                                          "(or a model that can see it) reads it"}
    if not got:
        return {"answer": {}, "escalate": True, "reason": "the receipt's total or day could not be read: a person "
                                                          "must look at it"}
    return {**{k: v for k, v in got.items() if v is not None},
            "summary": f"{got['vendor']}, {got['date']}: {_money(got['total'])}."}


def standin_receipt_categorise(ctx):
    """Stands in for the bookkeeping agent: a receipt by its shop's and its items' words (STANDIN_RULES), never as money
    in; ask when none fits."""
    c = ctx["context"]
    schedules = c.get("check.schedules") or []
    vendor = str(c.get("check.vendor") or "").strip()
    cat = rule_category(f"{vendor} {c.get('check.items') or ''}", schedules, never=RECEIPT_NEVER)
    if cat == "ask":
        mine = " or ".join({"business": "business", "rental": "rental"}[s] for s in schedules) or "work"
        return {"category": "ask", "why": "not clear from the receipt",
                "question": f"What was this purchase at {vendor or 'the shop'} for, and was it for your {mine}?",
                "summary": "Not clear from the receipt: the client is asked."}
    return {"category": cat, "why": "from the shop and what was bought", "summary": f"Placed on {cat}."}


def standin_statement_categorise(ctx):
    """Stands in for the bookkeeping agent: each line by the words in its description (STANDIN_RULES), and ask when
    none fits."""
    st = next(iter(_recs(ctx, "books", "Statement")), None)
    check = ctx["context"].get("check") or {}
    schedules = check.get("schedules") or []
    never = set(CATEGORIES) - _allowed_categories(check)
    if not st or not st.get("lines"):
        return {"answer": {}, "escalate": True, "reason": "the statement's lines are not readable"}
    cats, questions = [], []
    for ln in st["lines"]:
        cat = rule_category(str(ln.get("description") or ""), schedules, never=never)
        why = "from its description" if cat != "ask" else "not clear from its description"
        cats.append(f"{ln['n']}: {cat} ({why})")
        if cat == "ask":
            what = "deposit" if _dec(ln.get("amount"), Decimal(0)) > 0 else "payment"
            questions.append(f"{ln['n']}: what was this {what} for, and was it for your "
                             f"{' or '.join({'business': 'business', 'rental': 'rental'}[s] for s in schedules)}?")
    n_ask = len(questions)
    return {"categories": cats, "questions": questions,
            "summary": f"{len(cats)} line(s) placed; {n_ask} to ask the client about." if n_ask else
                       f"{len(cats)} line(s) placed."}


def _reopen_drafted(engine, hub, actor, run, ret: dict, why: str) -> bool:
    """A return drafted and not filed yet is sent back to be compared and drafted again (``why`` its review point),
    its client's authorisation (T183) cleared; one filed is flagged for a person. False for one not drafted yet."""
    ref = f"T1Return/{ret['id']}"
    if ret.get("status") in T1_DRAFTED:
        note = "\n".join(b for b in (str(ret.get("note") or "").strip(),
                                     f"Reopened {_today(engine).isoformat()}: {why}.") if b)
        _set(hub, actor, ref, run, status="comparing", t183_signed_on=None, t183_how=None, note=note,
             attention=f"Reopened: {why}", review_points=f"Count what came after the draft: {why}.")
        return True
    if ret.get("status") not in T1_BEFORE_DRAFT:
        _set(hub, actor, ref, run, attention=f"{why[:1].upper()}{why[1:]}, after the return was filed. It may need "
                                             f"an adjustment (T1-ADJ).")
    return False


def act_t1_statement_categorised(engine, run, step, params, actor):
    """t1.statement_categorised: where each line goes is written on the statement (its ``category`` and why), and
    the client is asked, on the portal, about each line no one could place (its date, words and amount, added here,
    and the question). A return of the year already drafted is drafted again with the statement in it."""
    hub, ref = engine.hub, run["record"]
    st = _read(hub, ref)
    placed, _ = parse_categories(params.get("categories"))
    asked, _ = parse_questions(params.get("questions"))
    lines, counts, qs = [], {}, []
    for ln in st.get("lines") or []:
        cat, why = placed.get(int(ln["n"]), ("ask", "not placed"))
        lines.append({**ln, "category": cat, "note": why[:200] or None})
        counts[cat] = counts.get(cat, 0) + 1
        if cat == "ask":
            qs.append(f"{ln['date']} · {ln.get('description') or ''} · {_money(ln.get('amount'))}: "
                      f"{asked.get(int(ln['n'])) or 'what was this for?'}")
    _set(hub, actor, ref, run, lines=lines, questions="\n".join(qs) or None)
    client = _ref(st.get("client"))
    out = {"placed": len(lines) - counts.get("ask", 0), "asked": len(qs)}
    if qs:
        what = " ".join(b for b in (st.get("institution") or "", st.get("account") or "") if b) or "bank"
        body = (f"Hello,\n\nWe went through your {what} statement"
                + (f" to {st['period_to']}" if st.get("period_to") else "")
                + ". We could not tell what these were for. Please reply here with a word on each (and whether it was "
                  "for your business or rental, or personal):\n\n" + "\n".join(f"- {q}" for q in qs)
                + f"\n\n{FIRM}")
        sent = _communication(engine, run, actor, client, step=step, channel="portal", about=ref,
                              subject=f"A few questions about your {what} statement", body=body,
                              drafted_by=params.get("drafted_by"))
        out["communication"] = sent["communication"]
    books = lib.ledger.draft_from_statement(hub, actor, run, ref, drafted_by=params.get("drafted_by"))
    if books is not None:
        out["entries"] = [*books["drafted"], *books["redrafted"]]
        out["to_reverse"] = books["differs"]
        out["months_closed"] = books["closed"]
        out["months"] = lib.ledger.refresh_closes(hub, actor, run, client, st.get("period_from"))
    _, ret = _schedules(hub, client, st.get("year"))
    reopened = bool(ret) and _reopen_drafted(engine, hub, actor, run, ret, f"a statement was categorised: "
                                                                          f"{hub.key_of(ref) or ref}")
    if ret and ret.get("status") in T1_GATHERING:
        refresh_still_needed(hub, actor, run, f"T1Return/{ret['id']}")
    out["reopened"] = reopened
    books_words = ""
    if books is not None:
        n = len(out["entries"])
        books_words = "".join((
            f"; {n} entr{'y' if n == 1 else 'ies'} drafted in the client's books" if n else "",
            f"; {len(books['differs'])} posted entr{'y' if len(books['differs']) == 1 else 'ies'} no longer agree "
            f"with it: reverse {'it' if len(books['differs']) == 1 else 'them'}" if books["differs"] else "",
            f"; not written in a closed month ({', '.join(books['closed'])}): reopen it" if books["closed"] else ""))
    out["summary"] = (f"{out['placed']} line(s) placed" + (f"; the client was asked about {len(qs)}" if qs else "")
                      + books_words + ("; the return goes back to be drafted with it" if reopened else "") + ".")
    return out


# ---- a receipt the client sent: a statement's line, or placed on their return (receipt-intake)
RECEIPT_NEVER = ("sales", "other-income", "rent-received", "gst-hst", "transfer")  # money in, or not an expense


def _receipt_words(rc, width=120) -> str:
    """A receipt as whoever places it is shown it: the shop and what was bought, on one line."""
    items = "; ".join(ln.strip() for ln in str(rc.get("items") or "").splitlines() if ln.strip())
    return " — ".join(b for b in (str(rc.get("vendor") or "").strip(), items) if b)[:width]


def act_t1_receipt_check(engine, run, step, params, actor):
    """t1.receipt_check: a receipt read is matched to the client's statements (:func:`receipt_matches`). One a line of
    a statement already is (``matched``) is counted there, under that line's category, and the receipt names it
    (``statement``, ``statement_line``); a client neither self-employed nor with a rental keeps it (``keep``), read,
    for nothing on their return. Otherwise it is placed on the return from what was read of it (its ``vendor``,
    ``date``, ``total``, ``sales_tax``, ``paid_by`` and ``items``, each named to whoever places it: never its card or
    its words)."""
    hub, ref = engine.hub, run["record"]
    rc = _read(hub, ref)
    client, year = _ref(rc.get("client")), _receipt_year(rc)
    schedules, ret = _schedules(hub, client, year)
    categories = [c for c in _book_categories(hub, client) if c not in RECEIPT_NEVER]
    if categories:
        schedules = schedules or [s for s in ("business", "rental")
                                  if any(c in SCHEDULE_CATEGORIES[s] for c in categories)]
    others = [r for r in _client_records(hub, client, "Receipt") if r["id"] != rc["id"]]
    sid, n = receipt_matches([*others, rc], _client_records(hub, client, "Statement")).get(rc["id"], (None, None))
    _set(hub, actor, ref, run, year=year, statement=f"Statement/{sid}" if sid else None, statement_line=n)
    if ret and ret.get("status") in T1_GATHERING:
        refresh_still_needed(hub, actor, run, f"T1Return/{ret['id']}")
    sref = f"Statement/{sid}" if sid else None
    words = " and ".join(SCHEDULE_WORDS[s] for s in schedules)
    summary = ("The client is neither self-employed nor has a rental: kept, read." if not schedules else
               f"Line {n} of {hub.key_of(sref) or sref} is this receipt: it counts there." if sid else
               f"No statement of the client has it, and they are {words}: it is placed on the return.")
    return {"keep": not schedules and not categories, "matched": bool(sid), "schedules": schedules,
            **({"categories": categories} if categories else {}),
            "business": str((ret or {}).get("business_kind") or "") or None,
            "vendor": rc.get("vendor"), "date": str(rc.get("date") or "") or None,
            "total": _plain(_dec(rc.get("total"))) if _dec(rc.get("total")) is not None else None,
            "sales_tax": _plain(_dec(rc.get("sales_tax"))) if _dec(rc.get("sales_tax")) is not None else None,
            "paid_by": rc.get("paid_by"), "items": rc.get("items"), "statement": sref, "statement_line": n,
            "return": f"T1Return/{ret['id']}" if ret else None, "summary": summary}


def act_t1_receipt_categorised(engine, run, step, params, actor):
    """t1.receipt_categorised: a receipt placed on the return (its category, written on it by the move) is counted
    there (:func:`_placed`); one no one could place (``ask``) is asked about, on the client's portal (the shop, the
    day and the total, added here, and the question). A return of the year already drafted is drafted again with it;
    one placed as personal changes nothing on it."""
    hub, ref = engine.hub, run["record"]
    rc = _read(hub, ref)
    cat = rc.get("category") or params.get("category") or "ask"
    client, year = _ref(rc.get("client")), _receipt_year(rc)
    out = {"category": cat, "asked": cat == "ask"}
    if cat == "ask":
        vendor = str(rc.get("vendor") or "").strip() or "a shop"
        question = str(rc.get("question") or params.get("question") or "").strip() or "what was this purchase for?"
        when = f"{_day_shown(rc['date'])}, " if rc.get("date") else ""
        body = (f"Hello,\n\nWe went through the receipt you sent from {vendor} ({when}{_money(rc.get('total'))}). "
                f"We could not tell what it was for: {question}\n\nPlease reply here with a word on it, and whether it "
                f"was for your business or rental, or personal.\n\n{FIRM}")
        sent = _communication(engine, run, actor, client, step=step, channel="portal", about=ref,
                              subject=f"A question about your receipt from {vendor}"[:200], body=body,
                              drafted_by=params.get("drafted_by"))
        out["communication"] = sent["communication"]
    entry = lib.ledger.draft_from_receipt(hub, actor, run, ref, drafted_by=params.get("drafted_by"))
    if entry:
        out["entry"] = entry
    _, ret = _schedules(hub, client, year)
    reopened = bool(ret) and cat != "personal" and _reopen_drafted(
        engine, hub, actor, run, ret, f"a receipt was placed on the return: {hub.key_of(ref) or ref}")
    if ret and ret.get("status") in T1_GATHERING:
        refresh_still_needed(hub, actor, run, f"T1Return/{ret['id']}")
    out["reopened"] = reopened
    out["summary"] = ((f"The client was asked what it was for" if cat == "ask" else f"Placed on {cat}")
                      + ("; drafted in the client's books, paid personally, for a manager's approval" if entry else "")
                      + ("; the return goes back to be drafted with it" if reopened else "") + ".")
    return out


def _receipt_in(ctxview) -> dict:
    return next((r for r in (ctxview.get("context") or {}).get("record:client-documents") or []
                 if r.get("resourceType") == "Receipt"), {})


RECEIPT_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b|\b\d{1,2}[/.-]\d{1,2}[/.-](\d{2}|\d{4})\b|"
                          r"\b[A-Za-z]{3,9}\.? \d{1,2},? (\d{4})\b|\b\d{1,2} [A-Za-z]{3,9}\.? (\d{4})\b")


def guard_receipt_read(values, ctxview, hub=None):
    """What an agent read of a receipt is in its words, as printed: the total (never a subtotal it added up), the
    GST/HST and the card's last four digits, and the year it was bought on, in four digits or two; a card is its last
    four digits only, never more of it. The words are the receipt's text, read from its file (a PDF's), or, for a photo,
    read first or written by the agent, as printed: words it wrote hold nothing of its own (a note that the picture was
    blurred, a guess), and a picture it could not read clearly is escalated. A tax receipt (for an RRSP, a gift, medical
    care) is no store's receipt, and goes to a person."""
    rc = _receipt_in(ctxview)
    own, typed = str(rc.get("text") or "").strip(), str(values.get("text") or "").strip()
    agent = (ctxview.get("by") or {}).get("kind") == "agent"
    problems = []
    if agent and own and typed:
        problems.append("the receipt's words were read already (its text); leave text empty")
    if agent and not own and not typed and ((ctxview.get("context") or {}).get("file:file") or {}).get("picture"):
        problems.append("the receipt is a picture: write its words in text, as printed, line by line, or escalate")
    unsure = UNSURE.search(typed) if agent and typed and not own else None
    if unsure:
        problems.append(f"text is the receipt's words as printed, nothing of your own, and you wrote "
                        f"{unsure.group(0)!r}: a picture you cannot read clearly is escalated, and a person reads it")
    text = (own if agent and own else typed or own).replace(",", "")
    total, tax = _dec(values.get("total")), _dec(values.get("sales_tax"))
    if total is not None and total <= 0:
        problems.append(f"the total {values.get('total')} is what was paid: more than nothing")
    if tax is not None and total is not None and not (0 <= tax < total):
        problems.append(f"the GST/HST {values.get('sales_tax')} is a part of the total {values.get('total')}")
    for name, v in (("total", total), ("GST/HST", tax)):
        if text and v is not None and not any(f in text for f in {f"{abs(v):.2f}", _plain(abs(v))}):
            problems.append(f"the {name} {_plain(v)} is not in the receipt's text; copy it as printed")
    card = str(values.get("card") or "").strip()
    if card and not re.fullmatch(r"\d{4}", card):
        problems.append("card is the card's last four digits only, as 1234: no stars or Xs, never more of its "
                        "number")
    elif card and text and card not in text:
        problems.append(f"the card's last four digits {card} are not in the receipt's text; leave card empty")
    day = _as_day(values.get("date"))
    today = _as_day((ctxview.get("run") or {}).get("today"))
    if values.get("date") and day is None:
        problems.append(f"the date {values.get('date')!r} is not a day (YYYY-MM-DD)")
    elif day and today and day > today:
        problems.append(f"the receipt is dated {day.isoformat()}, after today: read its date as printed, or escalate")
    elif day and text and agent and not any(m.group(1) == str(day.year) or str(day.year) in m.group(0) or
                                            m.group(0).endswith(f"{day.year % 100:02d}")
                                            for m in RECEIPT_DATE.finditer(text)):
        problems.append(f"the year {day.year} is not in a date of the receipt's text; read its date as printed, or "
                        f"escalate")
    if text and agent and TAX_RECEIPT.search(text):
        problems.append("a receipt for income tax purposes is a tax receipt (an RRSP's, a gift's, medical care's), not "
                        "a store's: escalate, and a person sends it to be read as a slip")
    return problems + guard_no_identifiers({k: values.get(k) for k in ("vendor", "items", "summary")}, ctxview)


def guard_receipt_categorise(values, ctxview, hub=None):
    """A receipt is placed on one category of the client's schedules (``check.schedules``), or personal, or ask with
    its question: never money in, a transfer or GST/HST (RECEIPT_NEVER). What an agent writes names no amount (the
    code adds the receipt's day and total to its question), no card or account number and no SIN."""
    ctx = ctxview.get("context") or {}
    schedules = ctx.get("check.schedules") or []
    cat, question = str(values.get("category") or ""), str(values.get("question") or "").strip()
    allowed = set(ctx.get("check.categories") or ()) or \
        {c for s in schedules for c in SCHEDULE_CATEGORIES.get(s, ())} | {"personal", "ask"}
    allowed -= set(RECEIPT_NEVER)
    problems = []
    if cat not in CATEGORIES:
        problems.append(f"{cat!r} is not a category ({', '.join(CATEGORIES)})")
    elif cat in RECEIPT_NEVER:
        problems.append(f"a receipt is money the client paid out: never {cat}; use an expense, personal or ask")
    elif cat not in allowed:
        theirs = " and ".join(SCHEDULE_WORDS[s] for s in schedules)
        problems.append(f"{cat} is not on this client's return (they are {theirs or 'neither'}): use one of "
                        f"{', '.join(sorted(allowed))}")
    if cat == "ask" and not question:
        problems.append("the receipt is put on ask: write the question for the client in question")
    if question and cat != "ask":
        problems.append("question is for a receipt put on ask; leave it empty")
    if (ctxview.get("by") or {}).get("kind") == "agent":
        written = [str(values.get(k) or "") for k in ("why", "question")]
        if any(MONEY_WRITTEN.search(w) for w in written):
            problems.append("write no amounts: the receipt's day and total are added to its question")
        if any(LONG_NUMBER.search(w) for w in written):
            problems.append("write no card or account numbers")
    return problems + guard_no_identifiers({k: values.get(k) for k in ("why", "question", "summary")}, ctxview)


# ---- what the client tells us about their year (t1-questions), and what their return still needs from them
YES_NO = {"yes": True, "no": False}
# each question's input, the return's field it fills, and how its answer is kept
QUESTIONS = (("marital_status", "marital_status", str), ("spouse_net_income", "spouse_net_income", "decimal"),
             ("spouse_working_income", "spouse_working_income", "decimal"),
             ("eligible_dependant", "eligible_dependant", "yes"),
             ("dependant_net_income", "dependant_net_income", "decimal"),
             ("dependant_special", "dependant_special", "yes"), ("full_time_student", "full_time_student", "yes"),
             ("business_income_type", "business_income_type", str),
             ("children_under_7", "children_under_7", int), ("children_7_to_16", "children_7_to_16", int),
             ("young_child_months", "young_child_months", int), ("province", "province_dec31", str),
             ("moved", "moved_province", "yes"), ("resident", "resident_all_year", "yes"),
             ("home_office", "home_office", "yes"), ("office_area", "office_area", "decimal"),
             ("home_area", "home_area", "decimal"), ("vehicle_business_km", "vehicle_business_km", int),
             ("vehicle_total_km", "vehicle_total_km", int), ("rental", "rental", "yes"),
             ("rental_share", "rental_share", "decimal"), ("rrsp_limit", "rrsp_limit", "decimal"),
             ("instalments_paid", "instalments_paid", "decimal"), ("foreign_property", "foreign_property", "yes"),
             ("foreign_income", "foreign_income", "yes"), ("sold_property", "sold_property", "yes"),
             ("pension_split", "pension_split", "yes"))


def _answer(raw, how):
    """One answer as the return keeps it, or None for one left blank."""
    if raw is None or str(raw).strip() == "":
        return None
    if how == "yes":
        return YES_NO.get(str(raw).strip().lower())
    if how == "decimal":
        return _dec(str(raw).replace("$", "").replace(",", "").strip())
    if how is int:
        return int(_dec(str(raw).replace(",", "").strip()))
    return str(raw).strip()


def act_t1_questions(engine, run, step, params, actor):
    """t1.questions: the client's answers about their year (marital status, children, where they lived, a business,
    a rental, a home office, a vehicle, foreign property), written on the one return of theirs they answered for
    (``about``), if it is theirs and still gathering; otherwise nothing is written (``written`` false), and the
    answers go to the office. An answer left blank leaves the field as it was. A client who says they are
    self-employed has a business schedule, and the later filing deadline. The return then lists what it still needs
    from them (refresh_still_needed)."""
    hub = engine.hub
    client = _subject_of_run(engine, run)
    ref = _ref(params.get("about"))
    if ref.split("/", 1)[0] != "T1Return":
        raise ValueError(f"t1.questions: the questions are about a T1 return, not {ref!r}")
    name = (_read(hub, client) or {}).get("name") or "The client"
    rec = _read(hub, ref) or {}
    if not rec or _ref(rec.get("client")) != client:
        return {"written": False, "summary": f"{name} answered the questions for {ref}, which is not theirs: nothing "
                                             f"was written."}
    if rec.get("status") not in T1_GATHERING:
        return {"written": False, "summary": f"{name} answered the questions for {hub.key_of(ref) or ref}, which is "
                                             f"not gathering any more ({rec.get('status')}): nothing was written."}
    values = {}
    for name_in, field, how in QUESTIONS:
        got = _answer(params.get(name_in), how)
        if got is not None:
            values[field] = got
    if values.get("rental") and values.get("rental_share") is None and rec.get("rental_share") is None:
        values["rental_share"] = Decimal(100)
    said = _answer(params.get("self_employed"), "yes")
    notes = []
    if said:
        values["self_employed"] = True
        if not rec.get("self_employed"):
            values.update(_due_dates(hub.pack, int(rec["year"]), True))
    elif said is False and rec.get("self_employed"):
        notes.append("the client said they were not self-employed, but the return is kept as self-employed: check "
                     "with them")
    today = _today(engine).isoformat()
    _set(hub, actor, ref, run, questions_answered_on=today, **values,
         **({"attention": "; ".join(notes)[:2000]} if notes else {}))
    _communication(engine, run, actor, client, channel="portal", direction="in", about=ref,
                   subject="Answered the questions about my year",
                   body=f"{name} answered the questions about their {rec.get('year')} year on {today}.")
    needed = refresh_still_needed(hub, actor, run, ref)
    return {"written": True, "record": ref, "still_needed": needed,
            "summary": f"{name}'s answers are on {hub.key_of(ref) or ref}"
                       + (f"; still needed: {'; '.join(needed)}." if needed else "; nothing more is needed from them.")}


def _slip_words(key: str) -> str:
    kind, _, issuer = key.partition(" · ")
    return f"Your {kind} slip" + (f" from {issuer}" if issuer else "") + \
        (f" ({SLIP_WORDS[kind]})" if kind in SLIP_WORDS else "")


def still_needed(hub, ret: dict) -> list[str]:
    """What a return still needs from its client, in their words, for their portal page: each slip it expects and
    has not got, answers to the questions about their year, statements for a business or rental, last year's notice
    of assessment when an RRSP contribution came and the limit is not known, and answers about statement lines no one
    could place."""
    client, year = _ref(ret.get("client")), ret.get("year")
    out = [_slip_words(k) for k in ret.get("missing_slips") or []]
    if not ret.get("questions_answered_on"):
        out.append("Answers to the questions about your year")
    schedules, _ = _schedules(hub, client, year)
    statements = [s for s in _client_records(hub, client, "Statement") if s.get("year") == year]
    if "business" in schedules and not statements:
        out.append(f"Your business's bank and credit card statements for {year} (the PDFs your bank gives you, or "
                   f"CSV or OFX files downloaded from its website)")
    if "rental" in schedules and not statements:
        out.append(f"The bank statements your rental's rent and expenses go through for {year} (PDFs, or CSV or OFX "
                   f"files)")
    for st in statements if schedules else ():
        if st.get("status") == "unread":
            what = " ".join(b for b in (st.get("institution") or "", st.get("account") or "") if b) or "bank"
            when = f" for {_day_shown(st['period_from'])} to {_day_shown(st['period_to'])}" if \
                st.get("period_from") and st.get("period_to") else ""
            out.append(f"Your {what} statement{when} as your bank exports it (a CSV or OFX file from its website): "
                       f"the PDF could not be read here")
    slips = _client_records(hub, client, "TaxSlip")
    if ret.get("rrsp_limit") is None and any(s.get("slip_type") == "RRSP" for s in _year_slips(slips, year)) \
            and not _noa_limit(slips, year):
        out.append(f"Your notice of assessment for {(year or 0) - 1} (it gives your RRSP deduction limit)")
    asked: dict[str, int] = {}  # by account: a long statement is several records
    for st in statements:
        what = " ".join(b for b in (st.get("institution") or "", st.get("account") or "") if b) or "bank"
        asked[what] = asked.get(what, 0) + sum(1 for ln in st.get("lines") or [] if ln.get("category") == "ask")
    out += [f"Answers about {n} line{'s' if n > 1 else ''} of your {what} statement (see your messages)"
            for what, n in asked.items() if n]
    receipts = sum(1 for r in _client_records(hub, client, "Receipt") if r.get("category") == "ask"
                   and r.get("status") == "categorised" and _receipt_year(r) == year) if schedules else 0
    if receipts:
        out.append(f"Answers about {receipts} receipt{'s' if receipts > 1 else ''} you sent (see your messages)")
    return out


def _noa_limit(slips, year):
    """The RRSP deduction limit on the notice of assessment for the year before ``year``, or None."""
    for s in slips:
        if s.get("resourceType") == "TaxSlip" and s.get("slip_type") == "NOA" and s.get("year") == (year or 0) - 1 \
                and s.get("status") == "extracted":
            got = _dec(slip_boxes(s).get("rrsp_limit"))
            if got is not None:
                return got
    return None


def refresh_still_needed(hub, actor, run, ret_ref: str) -> list[str]:
    """The return's ``still_needed`` brought up to date (while it is gathering), as its slips, statements and the
    client's answers come in: the list on the client's portal page."""
    ret = _read(hub, ret_ref) or {}
    if ret.get("status") not in T1_GATHERING:
        return []
    needed = still_needed(hub, ret)
    if list(ret.get("still_needed") or []) != needed:
        _set(hub, actor, ret_ref, run, still_needed=needed or None)
    return needed


def _summary_statement(rec):
    lines = rec.get("lines") or []
    if not lines:
        return None
    asked = sum(1 for ln in lines if ln.get("category") == "ask")
    bits = [f"{len(lines)} lines", _money(rec.get("closing_balance")) if rec.get("closing_balance") is not None else "",
            f"{asked} asked" if asked else ""]
    return " · ".join(b for b in bits if b)


def _summary_receipt(rec):
    if rec.get("total") is None:
        return "not read yet" if rec.get("status") == "received" else None
    bits = [_money(rec["total"]), {"matched": "on a statement", "kept": "kept"}.get(rec.get("status"))
            or rec.get("category") or ""]
    return " · ".join(b for b in bits if b)


BOOKS_ACTIONS = {"t1.statement_check": act_t1_statement_check,
                 "t1.statement_categorised": act_t1_statement_categorised, "t1.questions": act_t1_questions,
                 "t1.receipt_check": act_t1_receipt_check, "t1.receipt_categorised": act_t1_receipt_categorised,
                 "books.entry_check": lib.ledger.act_entry_check, "books.entry_returned": lib.ledger.act_entry_returned,
                 "books.entry_posted": lib.ledger.act_entry_posted, "books.month_open": lib.ledger.act_month_open,
                 "books.month_gather": lib.ledger.act_month_gather, "books.month_post": lib.ledger.act_month_post,
                 "books.month_again": lib.ledger.act_month_again,
                 "books.import_read": lib.importing.act_import_read,
                 "books.import_mapped": lib.importing.act_import_mapped,
                 "books.import_write": lib.importing.act_import_write,
                 "books.export_make": lib.importing.act_export_make}
BOOKS_PROVIDERS = {"t1-placed-before": prov_t1_placed_before}
BOOKS_GUARDS = {"statement-categorise": guard_statement_categorise, "receipt-read": guard_receipt_read,
                "receipt-categorise": guard_receipt_categorise, "account-map": lib.importing.guard_account_map}
BOOKS_STANDINS = {"statement-categorise": standin_statement_categorise, "receipt-read": standin_receipt_read,
                  "receipt-categorise": standin_receipt_categorise, "account-map": lib.importing.standin_account_map}
BOOKS_SUMMARIES = {"Statement": _summary_statement, "Receipt": _summary_receipt,
                   "JournalEntry": lib.ledger.summary_entry, "BankReconciliation": lib.ledger.summary_reconciliation,
                   "PeriodClose": lib.ledger.summary_close, "BooksImport": lib.importing.summary_import,
                   "BooksExport": lib.importing.summary_export}
ENGAGEMENT_STARTERS["bookkeeping"] = lib.ledger.start_bookkeeping


# =====================================================================================================================
# REPORTS: the year-end trial balance, financial statements, management reports and tax figures (lib/reports.py)
# =====================================================================================================================
REPORTS_ACTIONS = dict(lib.reports.ACTIONS)
REPORTS_GUARDS = dict(lib.reports.GUARDS)
REPORTS_STANDINS = dict(lib.reports.STANDINS)
REPORTS_SUMMARIES = dict(lib.reports.SUMMARIES)


# =====================================================================================================================
# ASSURANCE: the engagement file of a compilation, a review or an audit (lib/assurance.py, lib/audit.py)
# =====================================================================================================================
ASSURANCE_ACTIONS = {**lib.assurance.ACTIONS, **lib.audit.ACTIONS}
ASSURANCE_GUARDS = dict(lib.assurance.GUARDS)
ASSURANCE_STANDINS = dict(lib.assurance.STANDINS)
ASSURANCE_SUMMARIES = {**lib.assurance.SUMMARIES, **lib.audit.SUMMARIES}
ASSURANCE_CHECKS = dict(lib.audit.CHECKS)
for _service in lib.assurance.ASSURANCE:
    ENGAGEMENT_STARTERS[_service] = lib.assurance.start_assurance


# =====================================================================================================================
# T2: corporate year-end (placeholder)
# =====================================================================================================================
T2_ACTIONS: dict = {}
T2_PROVIDERS: dict = {}
T2_GUARDS: dict = {}
T2_STANDINS: dict = {}
T2_SUMMARIES: dict = {}


# =====================================================================================================================
# GST-PAYROLL: GST/HST returns and payroll (placeholder)
# =====================================================================================================================
GST_PAYROLL_ACTIONS: dict = {}
GST_PAYROLL_PROVIDERS: dict = {}
GST_PAYROLL_GUARDS: dict = {}
GST_PAYROLL_STANDINS: dict = {}
GST_PAYROLL_SUMMARIES: dict = {}


# =====================================================================================================================
# What the hub reads: every section's registries, merged
# =====================================================================================================================
ACTIONS = {**FOUNDATION_ACTIONS, **T1_ACTIONS, **DOC_ACTIONS, **BOOKS_ACTIONS, **REPORTS_ACTIONS, **ASSURANCE_ACTIONS,
           **T2_ACTIONS, **GST_PAYROLL_ACTIONS}
PROVIDERS = {**FOUNDATION_PROVIDERS, **T1_PROVIDERS, **BOOKS_PROVIDERS, **T2_PROVIDERS, **GST_PAYROLL_PROVIDERS}
GUARDS = {**FOUNDATION_GUARDS, **T1_GUARDS, **DOC_GUARDS, **BOOKS_GUARDS, **REPORTS_GUARDS, **ASSURANCE_GUARDS,
          **T2_GUARDS, **GST_PAYROLL_GUARDS}
STANDINS = {**FOUNDATION_STANDINS, **T1_STANDINS, **DOC_STANDINS, **BOOKS_STANDINS, **REPORTS_STANDINS,
            **ASSURANCE_STANDINS, **T2_STANDINS, **GST_PAYROLL_STANDINS}
SUMMARIES = {**FOUNDATION_SUMMARIES, **T1_SUMMARIES, **DOC_SUMMARIES, **BOOKS_SUMMARIES, **REPORTS_SUMMARIES,
             **ASSURANCE_SUMMARIES, **T2_SUMMARIES, **GST_PAYROLL_SUMMARIES}
# rules a condition cannot say, which read the practice's settings or the records around one (a move's check that
# names code)
CHECKS = {**ASSURANCE_CHECKS}
# fields a move writes, worked out from the records around it (a move that names code)
WRITES = dict(lib.audit.WRITES)



def upgrade_rates_are_records(hub, actor):
    """1.7: the rates the pack had in its code (the 2025 brackets, CPP, EI and HST) are TaxRate records, so a hub the
    pack upgrades has the rates its returns and invoices are worked out with. None until the TaxRate type is in
    force."""
    if hub.record_type("TaxRate") is None:
        return None
    return {"rates_made": seed_rates(hub, actor)}


def upgrade_clients_by_kind(hub, actor):
    """1.8: each client an older version left (a Client, a person or a business by its ``kind``) becomes an Individual
    or a Business, keeping its id, its CLI key and its TW client number, and everything that named it (returns,
    engagements, invoices, messages, open work) names it. It keeps the fields its kind has; ``kind``, and anything it
    held of the other kind's, go (``fields_dropped``); a client that cannot move stays a Client, read as it was, until
    a person moves it (``clients_not_moved``). None until Client's 1.8 version (abstract) is in force;
    then ``hub.UPGRADE_BATCH`` clients a call, in id order from where the call before stopped."""
    rt = hub.record_type("Client")
    kinds = {k: hub.record_type(k) for k in ("Individual", "Business")}
    if rt is None or not rt.abstract or None in kinds.values():
        return None
    rows = hub.db.records.find({"type": "Client", "_id": {"$gt": hub.upgrade_state.get("after") or ""}},
                               sort="_id", limit=hub.UPGRADE_BATCH, fields=["_id"])
    moved, dropped, kept, refs = [], [], [], {}
    for row in rows:
        hub.upgrade_state["after"] = row["_id"]
        rec = hub.records.read(*row["_id"].split("/", 1)) or {}
        into = "Business" if rec.get("kind") == "business" else "Individual"
        names = {f["name"] for f in kinds[into].fields}
        data = {k: v for k, v in rec.items() if k in names}
        gone = sorted(k for k, v in rec.items() if k not in names and k not in ("resourceType", "id", "meta", "kind")
                      and v not in (None, "", []))
        try:
            hub.convert_record(actor, row["_id"], into, data, repoint=False)
        except Exception as exc:  # it stays a Client, read as it was, and is named: a person moves it
            kept.append(f"{row['_id']}: {exc}")
            continue
        new = f"{into}/{row['_id'].split('/', 1)[1]}"
        moved.append(new)
        refs[row["_id"]] = new
        if gone:
            dropped.append(f"{new}: {', '.join(gone)}")
    hub.repoint_work(refs)
    return {"clients_moved": moved, **({"fields_dropped": dropped} if dropped else {}),
            **({"clients_not_moved": kept} if kept else {}), "more": len(rows) == hub.UPGRADE_BATCH}


def _propose_documents_model(hub, actor, key: str, why: str) -> int:
    """The documents agent's model for pictures of one kind (``key`` of its profile, as the pack names it), proposed
    for a hub whose agent has none: a policy owner approves it, as any change to what an agent may do; a model shown
    clients' documents is never put in force by the pack alone. A proposal already waiting keeps what it changes.
    Nothing to propose (0) when the agent is not here or has one."""
    want = next(((m.get("profile") or {}).get(key) for m in hub.pack.members if m.get("id") == "documents-agent"), None)
    row = hub.db.members.get("documents-agent")
    if not want or row is None or (row.get("profile") or {}).get(key):
        return 0
    waiting = (hub.agent_profile_proposal("documents-agent") or {}).get("profile") or {}
    if waiting.get(key):
        return 0
    hub.propose_agent_profile(actor, "documents-agent", {**waiting, key: want}, why)
    return 1


def upgrade_documents_agent_sees(hub, actor):
    """1.9: the documents agent reads a slip that is a photo with a model that can see it (its profile's
    ``vision_model``): proposed for a hub whose agent has none."""
    return {"profiles_proposed": _propose_documents_model(
        hub, actor, "vision_model", "Accounting office 1.9: a slip that is a photo is read by a model that can see it")}


def upgrade_documents_agent_reads(hub, actor):
    """1.10: a slip that is a photo is read first by a model made to read documents (the documents agent's
    ``reading_model``), which reads its words and a T4's boxes one by one, and a T4's arithmetic is checked with the
    year's CPP2 as well: the model is proposed for a policy owner to approve, and the CPP2 rates the pack knows are
    entered where the firm has none for their year."""
    if hub.record_type("TaxRate") is None:
        return None
    return {"profiles_proposed": _propose_documents_model(
        hub, actor, "reading_model", "Accounting office 1.10: a slip that is a photo is read first by a model made to "
                                     "read documents, and a T4's boxes are checked against what it read"),
            "rates_made": seed_rates(hub, actor, kinds={"cpp2"})}


# 1.12: the models the firm's agents move to, off the premises (the pack's [[models.hosted]] lists them for these
# agents): the tax and bookkeeping agents work with Opus, from the figures the documents agent reads here (it keeps
# its models on the premises: a document never leaves). Proposed, never put in force by the pack alone.
CLAUDE_PROFILES = {
    "tax-agent": {"model": "anthropic/claude-opus-5-5"},
    "bookkeeping-agent": {"model": "anthropic/claude-opus-5-5"},
}


def upgrade_agents_work_with_claude(hub, actor):
    """1.12: each agent ``CLAUDE_PROFILES`` names is proposed its model off the premises, for a policy owner to
    approve (another than whoever accepts the upgrade may, as for any profile): only where the firm's pinned
    settings list it for that agent, the agent is here, and neither its profile nor a proposal waiting has it already.
    A proposal waiting keeps what else it changes. Nothing is sent anywhere until the hub's server allows it too."""
    proposed, unlisted = [], []
    for mid, change in CLAUDE_PROFILES.items():
        row = hub.db.members.get(mid)
        if row is None:
            continue
        listed = hub.hosted_models(mid)
        if any(v and v not in listed for v in change.values()):
            unlisted.append(mid)
            continue
        have = row.get("profile") or {}
        waiting = (hub.agent_profile_proposal(mid) or {}).get("profile") or {}
        if all((waiting or have).get(k, "") == v for k, v in change.items()):
            continue
        hub.propose_agent_profile(actor, mid, {**waiting, **change},
                                  "Accounting office 1.12: returns and books are worked with Anthropic's Claude, "
                                  "outside Canada, from the figures read here from the documents (which stay here); "
                                  "people review and a partner signs every return, as before")
        proposed.append(mid)
    return {"profiles_proposed": len(proposed), **({"not_listed": unlisted} if unlisted else {})}


def upgrade_documents_agent_sorts(hub, actor):
    """1.13: the documents agent sorts the pages of a document a client sent (``document-sort``): the skill is
    proposed for a policy owner to approve, beside the skills it has (or a proposal waiting gives it), where the agent
    is here and has it in neither. A document it cannot sort goes to a person until then."""
    row = hub.db.members.get("documents-agent")
    if row is None or hub.pack.skills.get("document-sort") is None:
        return {"profiles_proposed": 0}
    waiting = (hub.agent_profile_proposal("documents-agent") or {}).get("profile") or {}
    skills = list(waiting.get("skills") or (row.get("profile") or {}).get("skills") or [])
    if "document-sort" in skills:
        return {"profiles_proposed": 0}
    hub.propose_agent_profile(actor, "documents-agent", {**waiting, "skills": [*skills, "document-sort"]},
                              "Accounting office 1.13: the documents agent sorts the pages of a document a client "
                              "sent into the slips in it, from the words read from them here")
    return {"profiles_proposed": 1}


def upgrade_senior_sponsors_tax_agent(hub, actor):
    """1.14: the tax agent's sponsor is the senior accountant (who would draft the return by hand), not the manager:
    whoever approves its draft over the risk line answers for the draft and does not review the return, and the
    manager is the one who reviews. Moved only where the firm kept the pack's sponsor (the manager, ``rob``) and the
    senior (``priya``) is here, active and reaches what the agent does; otherwise kept, and named."""
    row, senior = hub.db.members.get("tax-agent"), hub.db.members.get("priya")
    if row is None or row.get("sponsor") != "rob":
        return {"sponsor_moved": 0}
    if senior is None or senior.get("status") != "active" or actor.get("id") == "priya" or hub.reach_beyond(
            hub.member("priya"), "tax-agent"):
        return {"sponsor_moved": 0, "sponsor_kept": "the senior accountant cannot sponsor the tax agent here: "
                                                   "a member admin names another sponsor than its reviewer"}
    hub._move_sponsor(actor, "tax-agent", "priya", "Accounting office 1.14: whoever approves the agent's draft over "
                                                   "the risk line does not review the return, so the manager is free to")
    return {"sponsor_moved": 1}


def upgrade_bookkeeping_agent_categorises(hub, actor):
    """1.15: the bookkeeping agent puts each line of a client's bank or card statement on their return
    (``statement-categorise``): proposed for a policy owner to approve, beside the skills it has (or a proposal
    waiting gives it), where the agent is here and has it in neither. Until then a bookkeeper places the lines."""
    row = hub.db.members.get("bookkeeping-agent")
    if row is None or hub.pack.skills.get("statement-categorise") is None:
        return {"profiles_proposed": 0}
    waiting = (hub.agent_profile_proposal("bookkeeping-agent") or {}).get("profile") or {}
    skills = list(waiting.get("skills") or (row.get("profile") or {}).get("skills") or [])
    if "statement-categorise" in skills:
        return {"profiles_proposed": 0}
    hub.propose_agent_profile(actor, "bookkeeping-agent", {**waiting, "skills": [*skills, "statement-categorise"]},
                              "Accounting office 1.15: the bookkeeping agent puts each line of a client's bank or "
                              "card statement on their business or rental schedule, checked in code")
    return {"profiles_proposed": 1}


def upgrade_agents_read_receipts(hub, actor):
    """1.16: a store's or a supplier's receipt is a Receipt of its own (receipt-intake): the documents agent reads it
    (``receipt-read``) and the bookkeeping agent places one no statement has on the return (``receipt-categorise``).
    Each skill is proposed for a policy owner to approve, beside the skills its agent has (or a proposal waiting gives
    it), where the agent is here and has it in neither. Until then a person reads and places receipts."""
    proposed = 0
    for agent, skill, why in (("documents-agent", "receipt-read", "reads a receipt a client sent: the shop, the day, "
                                                                  "the total and its GST/HST, what was bought"),
                              ("bookkeeping-agent", "receipt-categorise", "puts a receipt no statement has on the "
                                                                          "client's business or rental schedule, "
                                                                          "checked in code")):
        row = hub.db.members.get(agent)
        if row is None or hub.pack.skills.get(skill) is None:
            continue
        waiting = (hub.agent_profile_proposal(agent) or {}).get("profile") or {}
        skills = list(waiting.get("skills") or (row.get("profile") or {}).get("skills") or [])
        if skill in skills:
            continue
        hub.propose_agent_profile(actor, agent, {**waiting, "skills": [*skills, skill]},
                                  f"Accounting office 1.16: the {agent.replace('-', ' ')} {why}")
        proposed += 1
    return {"profiles_proposed": proposed}


def upgrade_rates_amounts(hub, actor):
    """1.15 and 1.16: each rate of 2024 and 2025 the pack seeds (SEED_RATES) has the year's other amounts a return is
    worked out with (its ``amounts``: the age amount, the medical floor, the dividend credits, the CCA rates...; from
    1.16 also the Canada workers benefit's, the minimum tax's and the EI repayment rate): each one a rate the firm has
    lacks is added, and none it has is changed. The federal lowest rate of 2025 is 14.5% (14% from July 1): where the
    firm kept the pack's 15%, it is corrected, with its first bracket. None until TaxRate has its amounts."""
    rt = hub.record_type("TaxRate")
    if rt is None or "amounts" not in {f["name"] for f in rt.fields}:
        return None
    seeded = {_rate_key(r): r for r in SEED_RATES if r.get("amounts")}
    added = corrected = 0
    for rec in hub.records.search("TaxRate", limit=None):
        row = seeded.get(_rate_key(rec))
        if row is None:
            continue
        have = list(rec.get("amounts") or [])
        named = {str(a.get("name") or "").strip() for a in have}
        more = [dict(a) for a in row["amounts"] if a["name"] not in named]
        values = {}
        if more:
            values["amounts"] = have + more
            added += len(more)
        if _rate_key(rec) == ("income-tax", "federal", 2025, None) and _dec(rec.get("rate")) == Decimal("0.15"):
            values["rate"] = row["rate"]
            values["brackets"] = [{**b, "rate": row["rate"]} if _dec(b.get("over")) == 0 else b
                                  for b in rec.get("brackets") or []]
            values["source"] = row["source"]
            corrected += 1
        if values:
            hub.update_record(actor, f"TaxRate/{rec['id']}", {**rec, **values})
    return {"amounts_added": added, "rates_corrected": corrected, "rates_made": seed_rates(hub, actor)}


def upgrade_books_in_the_hub(hub, actor):
    """1.17: a client's books are kept here. The firm's standard charts of accounts (a corporation's, a sole
    proprietor's, a landlord's) are made, for it to review; a client's own is copied from them when their bookkeeping
    engagement is signed, or their next month is opened."""
    return {"charts_made": lib.ledger.seed_charts(hub, actor)}


def upgrade_bookkeeping_agent_maps_accounts(hub, actor):
    """1.18: a client's books kept in their own software come in from its files (BooksImport). The bookkeeping agent
    says where each of their accounts the client's chart does not have goes (``account-map``): proposed for a policy
    owner to approve, beside the skills it has (or a proposal waiting gives it), where the agent is here and has it in
    neither. Until then a bookkeeper maps them."""
    row = hub.db.members.get("bookkeeping-agent")
    if row is None or hub.pack.skills.get("account-map") is None:
        return {"profiles_proposed": 0}
    waiting = (hub.agent_profile_proposal("bookkeeping-agent") or {}).get("profile") or {}
    skills = list(waiting.get("skills") or (row.get("profile") or {}).get("skills") or [])
    if "account-map" in skills:
        return {"profiles_proposed": 0}
    hub.propose_agent_profile(actor, "bookkeeping-agent", {**waiting, "skills": [*skills, "account-map"]},
                              "Accounting office 1.18: the bookkeeping agent says where each account from a client's "
                              "own software goes in their chart (its group, and a corporation's GIFI code), checked "
                              "in code")
    return {"profiles_proposed": 1}


def upgrade_bookkeeping_agent_reports(hub, actor):
    """1.19: a client's statements and month's reports are worked out in code from their books; the bookkeeping agent
    drafts the words that go with them, with no figure in them: two notes to the financial statements
    (``statement-notes``) and the commentary on a month (``management-commentary``). Proposed for a policy owner to
    approve, beside the skills it has (or a proposal waiting gives it), where the agent is here and lacks them. Until
    then a manager writes them."""
    row = hub.db.members.get("bookkeeping-agent")
    want = [k for k in ("statement-notes", "management-commentary") if hub.pack.skills.get(k) is not None]
    if row is None or not want:
        return {"profiles_proposed": 0}
    waiting = (hub.agent_profile_proposal("bookkeeping-agent") or {}).get("profile") or {}
    skills = list(waiting.get("skills") or (row.get("profile") or {}).get("skills") or [])
    missing = [k for k in want if k not in skills]
    if not missing:
        return {"profiles_proposed": 0}
    hub.propose_agent_profile(actor, "bookkeeping-agent", {**waiting, "skills": [*skills, *missing]},
                              "Accounting office 1.19: the bookkeeping agent drafts the words for two notes to a "
                              "client's financial statements and the commentary on their month, with no figure in "
                              "them (code writes every amount)")
    return {"profiles_proposed": 1}


def upgrade_assurance_agent(hub, actor):
    """1.20: the assurance agent drafts the memos on an engagement file (``assurance-memo``: its words, with no figure
    in them). Added where it is not here, on the hub's own model, doing nothing yet (sponsored by the senior, who would
    write a memo by hand, or the manager); its skill is proposed for a policy owner to approve. Until then a person
    on the team writes the memo."""
    if hub.db.members.get("assurance-agent") is not None or hub.pack.skills.get("assurance-memo") is None:
        return {"agents_added": 0}
    if hub.db.roles.get("assurance-assistant") is None:
        return None  # the role comes with the reviewed pack: wait for it
    sponsor = next((m for m in ("priya", "rob", "anne") if (hub.db.members.get(m) or {}).get("status") == "active"),
                   None)
    if sponsor is None:
        return {"agents_added": 0,
                "agent_kept_out": "no senior, manager or partner here to sponsor the assurance agent"}
    hub._create_member(actor, {"id": "assurance-agent", "kind": "agent", "name": "Assurance agent",
                               "title": "Drafts the memos on an engagement file", "sponsor": sponsor,
                               "roles": ["assurance-assistant"], "profile": {"max_risk": "low", "skills": []}})
    hub.propose_agent_profile(actor, "assurance-agent", {"max_risk": "low", "skills": ["assurance-memo"]},
                              "Accounting office 1.20: the assurance agent drafts the memos on an engagement file, "
                              "with no figure in them (code puts every figure there); a person completes and another "
                              "reviews each")
    return {"agents_added": 1, "profiles_proposed": 1}


def upgrade_assurance_agent_asks(hub, actor):
    """1.23: on a review, the assurance agent words a question for management about each flag code's analytical
    procedures raised (``assurance-inquiries``: no figure in them; code adds each flag's figures when they are sent).
    Proposed for a policy owner to approve, beside the skills it has (or a proposal waiting gives it), where the agent
    is here and lacks it. Until then the questions go in code's own words."""
    row = hub.db.members.get("assurance-agent")
    if row is None or hub.pack.skills.get("assurance-inquiries") is None:
        return {"profiles_proposed": 0}
    waiting = (hub.agent_profile_proposal("assurance-agent") or {}).get("profile") or {}
    skills = list(waiting.get("skills") or (row.get("profile") or {}).get("skills") or [])
    if "assurance-inquiries" in skills:
        return {"profiles_proposed": 0}
    hub.propose_agent_profile(actor, "assurance-agent", {**waiting, "skills": [*skills, "assurance-inquiries"]},
                              "Accounting office 1.23: on a review, the assurance agent words a question for "
                              "management about each flag of the analytical procedures, with no figure in it (code "
                              "adds the figures); a person records the answers and decides whether they explain it")
    return {"profiles_proposed": 1}


def upgrade_audit_library(hub, actor):
    """1.25: an audit (CAS) has its library of procedures (AuditProcedure) the audit plan links each risk to. The pack's
    are made, as drafts: a partner or manager who did not write them approves each, signed, before a plan may link it. An
    audit's engagement names its quality reviewer, a partner off the team, under the firm's policy (every audit,
    ``[practice.assurance] quality_review``); nobody is added here to be one."""
    return {"procedures_made": lib.audit.seed_procedures(hub, actor)}


UPGRADES = {"1.7-rates-are-records": upgrade_rates_are_records, "1.8-clients-by-kind": upgrade_clients_by_kind,
            "1.9-documents-agent-sees": upgrade_documents_agent_sees,
            "1.10-documents-agent-reads": upgrade_documents_agent_reads,
            "1.12-agents-work-with-claude": upgrade_agents_work_with_claude,
            "1.13-documents-agent-sorts": upgrade_documents_agent_sorts,
            "1.14-senior-sponsors-tax-agent": upgrade_senior_sponsors_tax_agent,
            "1.15-bookkeeping-agent-categorises": upgrade_bookkeeping_agent_categorises,
            "1.15-rates-amounts": upgrade_rates_amounts, "1.16-rates-amounts": upgrade_rates_amounts,
            "1.16-agents-read-receipts": upgrade_agents_read_receipts,
            "1.17-books-in-the-hub": upgrade_books_in_the_hub,
            "1.18-bookkeeping-agent-maps-accounts": upgrade_bookkeeping_agent_maps_accounts,
            "1.19-bookkeeping-agent-reports": upgrade_bookkeeping_agent_reports,
            "1.20-assurance-agent": upgrade_assurance_agent,
            "1.23-assurance-agent-asks": upgrade_assurance_agent_asks,
            "1.25-audit-library": upgrade_audit_library}


def summarize(rec: dict, is_a=None) -> str | None:
    """A record's summary, by its type or the nearest type above it the pack summarizes (an overlay's own kind of
    individual is summarized as a client)."""
    t = str(rec.get("resourceType") or "")
    fn = SUMMARIES.get(t) or next((f for k, f in SUMMARIES.items() if is_a and is_a(t, k)), None)
    if fn is _summary_client:
        return fn(rec, is_a)
    return fn(rec) if fn else None


def facts(rec: dict, today: date | None = None, is_a=None) -> dict | None:
    """What an individual's file says at a glance: their age. A business's, or an individual's with no date of birth,
    is the core's (its type's ``fact = true`` fields)."""
    if _kind(rec, is_a) != "Individual" or not rec.get("birth_date") or len(str(rec["birth_date"])) != 10:
        return None
    b, t = date.fromisoformat(rec["birth_date"]), today or date.today()
    return {"age": t.year - b.year - ((t.month, t.day) < (b.month, b.day))}

# =====================================================================================================================
# Demo (init --demo): each section's step, run in order (DEMO_STEPS). The foundation makes the clients and keeps
# them in DEMO_CLIENTS (name -> reference), for the sections after it to give work to.
# =====================================================================================================================
IMPORTER = {"id": "import:accounting-office", "kind": "automation", "name": "Import from the old practice system",
            "status": "active"}
DEMO_CLIENTS: dict = {}


def _quiet(*_):
    pass


def _agents_work(hub):
    """Every agent works its inbox, as `nova agents run` would, but answered by the pack's stand-ins whatever
    model it names: the demo's past is built without a model, and the same every time."""
    from nova.agents.runner import run_all_local
    from nova.models import ModelGateway
    run_all_local(hub, ModelGateway(hub, scripted=True), log=_quiet)


# name, birth date, email, extra fields: each an Individual
DEMO_PEOPLE = [
    ("Margaret Doucette", "1951-07-19", "margaret.doucette@example.ca", {"marital_status": "widowed"}),
    ("Sarah MacNeil", "1980-02-03", "sarah.macneil@example.ca", {"marital_status": "single"}),
    ("Liam Chen", "1987-10-11", "liam@chenphoto.example.ca", {"marital_status": "married", "self_employed": True}),
    ("Mei Chen", "1989-04-27", "mei@chendesign.example.ca", {"marital_status": "married"}),
    ("James Okafor", "1975-12-02", "james.okafor@example.ca", {"marital_status": "married"}),
    ("Aisha Okafor", "1978-06-14", "aisha.okafor@example.ca", {"marital_status": "married"}),
    ("Kevin Thibodeau", "1992-03-08", "kevin.thibodeau@example.ca", {"marital_status": "single"}),
    ("Fatima Haddad", "1984-09-30", "fatima.haddad@example.ca", {"marital_status": "single"}),
    ("Daniel Boudreau", "1996-01-22", "daniel.boudreau@example.ca", {"marital_status": "single"}),
    ("Robert Langille", "1960-05-05", "bob.langille@example.ca", {"marital_status": "divorced"}),
    ("Brian Chiasson", "1968-09-14", "brian.chiasson@example.ca", {"marital_status": "married"}),
]
# name, year end, email, services: each a Business
DEMO_BUSINESSES = [
    ("Harbourview Bakery Ltd.", "12-31", "accounts@harbourviewbakery.example.ca",
     ["bookkeeping", "t2", "gst-hst", "payroll", "compilation"]),
    ("Chen Design Inc.", "06-30", "studio@chendesign.example.ca", ["bookkeeping", "t2", "gst-hst", "review"]),
    ("Bluenose Marine Supply Ltd.", "12-31", "accounts@bluenosemarine.example.ca", ["bookkeeping", "t2", "audit"]),
]
DEMO_OWNERS = [("Sarah MacNeil", "Harbourview Bakery Ltd.", "owner", 100), ("Mei Chen", "Chen Design Inc.", "owner", 100),
               ("Liam Chen", "Chen Design Inc.", "director", None), ("Liam Chen", "Mei Chen", "spouse", None),
               ("James Okafor", "Aisha Okafor", "spouse", None),
               ("Brian Chiasson", "Bluenose Marine Supply Ltd.", "owner", 100)]


def demo_foundation(hub):
    """The firm's rates (seed_rates), and its clients: people (Individual) and their companies (Business), imported
    from the practice's old system. Each is given the next client number as it is made (Client.toml [number]: TW-0001
    on), one series for both kinds."""
    DEMO_CLIENTS.clear()
    seed_rates(hub, IMPORTER)
    lib.ledger.seed_charts(hub, IMPORTER)
    n = 0
    for name, born, email, extra in DEMO_PEOPLE:
        n += 1
        rec = hub.create_record(IMPORTER, "Individual", {
            "name": name, "email": email, "birth_date": born,
            "phone": f"902-555-{140 + n:04d}", "address": f"{10 + 7 * n} Spring Garden Road, Halifax NS",
            "services": ["t1"], "partner_in_charge": "anne", "active": True, **extra})
        DEMO_CLIENTS[name] = f"Individual/{rec['id']}"
    for name, year_end, email, services in DEMO_BUSINESSES:
        n += 1
        rec = hub.create_record(IMPORTER, "Business", {
            "name": name, "email": email,
            "business_type": "ccpc", "fiscal_year_end": year_end, "services": services,
            "phone": f"902-555-{140 + n:04d}", "address": f"{100 + n} Hollis Street, Halifax NS",
            "partner_in_charge": "anne", "active": True})
        DEMO_CLIENTS[name] = f"Business/{rec['id']}"
    for who, of, kind, pct in DEMO_OWNERS:
        hub.create_record(IMPORTER, "Relationship", {"client": DEMO_CLIENTS[who], "other": DEMO_CLIENTS[of],
                                                     "kind": kind, **({"percent": pct} if pct else {})})


# ---- T1: last year filed and assessed; this year in every state the T1 goes through
def slip_pdf(text: str) -> bytes:
    """A slip as the bank or employer sends it: a PDF of its words, its first line the title, one line a paragraph.
    The hub reads its text when the slip is attached (the slip's ``text`` is ``from_file``)."""
    from nova import pdf
    head, *rest = text.split("\n")
    return pdf.render(head, "\n\n".join(rest))


def blurred_photo(w: int = 96, h: int = 64) -> bytes:
    """A photo of a slip too blurred to read (demo data): a PNG of soft grey, as a phone out of focus takes one."""
    import struct
    import zlib
    rows = b"".join(b"\x00" + bytes(200 - (x * 7 + y * 3) % 40 for x in range(w)) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def slip_text(kind: str, year: int, issuer: str, amount: float, tax: float = 0.0, name: str = "") -> str:
    """The text of a slip as a scanner reads it (what the documents agent reads); ``name``: whom it was issued to."""
    head = {"T4": ("T4 Statement of Remuneration Paid", "Employer", "14", "Employee"),
            "T5": ("T5 Statement of Investment Income", "Payer", "13", "Recipient"),
            "T4A-P": ("T4A(P) Statement of Canada Pension Plan Benefits", "Issued by", "20", "Recipient"),
            "T4A-OAS": ("T4A(OAS) Statement of Old Age Security", "Issued by", "18", "Recipient"),
            "T4E": ("T4E Statement of Employment Insurance Benefits", "Issued by", "14", "Recipient"),
            "T5008": ("T5008 Statement of Securities Transactions", "Payer", "21", "Recipient")}
    if kind in head:
        title, who, box, to = head[kind]
        lines = [title, f"Year: {year}", f"{who}: {issuer}", *([f"{to}: {name}"] if name else []),
                 f"Box {box}: {amount:,.2f}"]
        if tax:
            lines.append(f"Box 22: {tax:,.2f}")
        return "\n".join(lines)
    title = {"RRSP": "RRSP contribution receipt", "donation": "Official receipt for income tax purposes (donation)",
             "medical": "Pharmacy receipt for medical expenses", "childcare": "Child care receipt",
             "business-income": "Statement of business activities (T2125)"}[kind]
    return "\n".join([title, f"Year: {year}", f"Issued by: {issuer}", *([f"Issued to: {name}"] if name else []),
                      f"Amount: {amount:,.2f}"])


# client -> [(slip type, issuer, amount last year, tax last year, amount this year (None: did not come), tax)]
DEMO_SLIPS = {
    "Margaret Doucette": [("T4A-P", "Service Canada", 9480.0, 0.0, 9760.0, 0.0),
                          ("T4A-OAS", "Service Canada", 8560.0, 860.0, 8720.0, 870.0),
                          ("T5", "Bluenose Credit Union", 1210.0, 0.0, 1340.0, 0.0),
                          ("donation", "IWK Foundation", 400.0, 0.0, 450.0, 0.0)],
    "Sarah MacNeil": [("T4", "Harbourview Bakery Ltd.", 58000.0, 9100.0, 61000.0, 9600.0),
                      ("T5", "Scotiabank", 640.0, 0.0, 700.0, 0.0),
                      ("T5008", "Wealthsimple", None, None, 24000.0, 0.0)],
    "Liam Chen": [("business-income", "Chen Photography", 41000.0, 0.0, 46500.0, 0.0),
                  ("RRSP", "Tangerine", 3000.0, 0.0, 3500.0, 0.0)],
    "Mei Chen": [("T4", "Chen Design Inc.", 72000.0, 14100.0, 74000.0, 14500.0)],
    "James Okafor": [("T4", "Nova Scotia Health", 88000.0, 19800.0, 90500.0, 20300.0),
                     ("RRSP", "RBC Royal Bank", 6000.0, 0.0, 6000.0, 0.0)],
    "Aisha Okafor": [("T4", "Halifax Regional Centre for Education", 67000.0, 13000.0, 69000.0, 13400.0),
                     ("childcare", "Little Lighthouse Daycare", 7200.0, 0.0, 7400.0, 0.0)],
    "Kevin Thibodeau": [("T4", "Irving Shipbuilding", 76000.0, 15600.0, 79000.0, 16300.0),
                        ("T5", "Scotiabank", 310.0, 0.0, None, None)],
    "Fatima Haddad": [("T4", "Dalhousie University", 54000.0, 9400.0, 41000.0, 7100.0),
                      ("T4E", "Service Canada", None, None, 6200.0, 620.0)],
}


def _prior_year(hub, name, year, slips):
    """Last year, as the old system had it: the slips read, the return filed and assessed, the engagement done."""
    cref = DEMO_CLIENTS[name]
    made = []
    for kind, issuer, amount, tax, *_ in slips:
        if amount is None:
            continue
        s = {"client": cref, "year": year, "status": "extracted", "slip_type": kind, "issuer": issuer,
             "amount": amount, "tax_deducted": tax or 0.0, "source": "portal",
             "text": slip_text(kind, year, issuer, amount, tax or 0.0, name),
             "received_on": f"{year + 1}-03-0{1 + len(made) % 8}", "resourceType": "TaxSlip"}
        hub.create_record(IMPORTER, "TaxSlip", {k: v for k, v in s.items() if k != "resourceType"})
        made.append(s)
    est = estimate(made, year, tax_rates(hub, year))
    se = bool((_read(hub, cref) or {}).get("self_employed"))
    eng = hub.create_record(IMPORTER, "Engagement", {
        "client": cref, "client_name": name, "service": "t1", "year": year, "fee": 350 if not se else 650,
        "fee_basis": "fixed", "status": "closed", "client_signed_on": f"{year + 1}-01-20", "client_signed_how": "portal",
        "completed_on": f"{year + 1}-05-28"})
    ret = hub.create_record(IMPORTER, "T1Return", {
        "client": cref, "client_name": name, "year": year, "engagement": f"Engagement/{eng['id']}",
        "status": "assessed", "self_employed": se, **_due_dates(hub.pack, year, se),
        **{k: est[k] for k in ("total_income", "taxable_income", "tax_deducted", "net_refund")},
        "t183_signed_on": f"{year + 1}-04-0{3 + len(name) % 5}", "t183_how": "portal",
        "efile_confirmation": _demo_confirmation(name, year),
        "filed_on": f"{year + 1}-04-1{len(name) % 9}", "noa_received": True, "noa_date": f"{year + 1}-05-2{len(name) % 9}",
        "assessed_refund": est["net_refund"], "assessed_taxable_income": est["taxable_income"],
        "assessment_notes": "Assessed as filed."})
    hub.update_record(IMPORTER, f"Engagement/{eng['id']}",
                      {**_read(hub, f"Engagement/{eng['id']}"), "work": f"T1Return/{ret['id']}"})
    return f"Engagement/{eng['id']}"


ACCEPT_MEANING = "I accept this engagement for the firm"
BOOKS_IMPORT_MEANING = "I checked where each of their accounts goes, and import this file into the client's books"


def _engage(hub, name, year, previous=None, *, sign=True, answer="approve"):
    """This year's T1 engagement: Anne (partner) accepts it for the firm, signed; the agent writes and sends the
    letter; the client signs on the portal, and the hub opens the year's return. The return's reference (None if not
    signed)."""
    sophie, portal = hub.member("sophie"), hub.member("client-portal")
    cref = DEMO_CLIENTS[name]
    se = bool((_read(hub, cref) or {}).get("self_employed"))
    eng = hub.create_record(sophie, "Engagement", {"client": cref, "client_name": name, "service": "t1", "year": year,
                                                   "fee": 350 if not se else 650, "fee_basis": "fixed",
                                                   **({"previous": previous} if previous else {}),
                                                   "status": "acceptance"})
    eref = f"Engagement/{eng['id']}"
    hub.move_record(hub.member("anne"), eref, "drafting",
                    {"acceptance_note": "Returning client, no conflicts; the same work as last year."
                     if previous else "New client: identity checked, no conflicts; a T1 we do every season."},
                    signature=ACCEPT_MEANING)
    _agents_work(hub)
    if not sign:
        if answer != "approve":
            hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": answer})
            _agents_work(hub)
        return None
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    got = [r for r in hub.records.search("T1Return", subject=cref, limit=None) if r.get("year") == year]
    return f"T1Return/{got[0]['id']}" if got else None


def _upload(hub, name, year, slips, *, only=None):
    """The client sends this year's slips on the portal (Send us your documents), having read what is done with
    them (the upload's notice); the documents agent reads each."""
    from nova.portal import Portal
    portal = Portal(hub)
    # what the organizer did not expect first: the return is drafted as soon as the expected ones are all in
    for kind, issuer, _, _, amount, tax in sorted(slips, key=lambda s: s[2] is not None):
        if amount is None or (only is not None and kind not in only):
            continue
        portal.upload(DEMO_CLIENTS[name], "slips",
                      [(f"{kind.lower()}-{year}.pdf",
                        slip_pdf(slip_text(kind, year, issuer, amount, tax or 0.0, name)))],
                      noticed=True)
    _agents_work(hub)


DEMO_ANSWERS = {"province": "NS", "moved": "no", "resident": "yes", "rental": "no", "foreign_property": "no",
                "foreign_income": "no", "sold_property": "no"}


def _answers(hub, ref, **answers):
    """The client answers the questions about their year on the portal (t1-questions), for their return."""
    hub.engine.start(hub.member("client-portal"), "t1-questions", record=_ref((_read(hub, ref) or {}).get("client")),
                     inputs={"about": ref, **DEMO_ANSWERS, **answers})
    _agents_work(hub)


def _approve_holds(hub, ref):
    """The agent's sponsor (the senior, for the tax agent) approves what it drafted over the risk line (they read the
    flags); the manager, who reviews the return, did not."""
    for row in hub.db.items.find({"kind": "hold", "status": "open"}):
        held = hub.db.items.get(row["output"]["holds"]) or {}
        run = hub.engine.run(held.get("run_id")) if held.get("run_id") else None
        if run and run.get("record") == ref:
            hub.engine.decide(hub.member(row["assignee"]), row["id"], "approve",
                              "Read the flags; the draft explains each.")
    _agents_work(hub)


def _review(hub, ref, notes):
    hub.move_record(hub.member("rob"), ref, "client-approval", {"review_notes": notes}, signature=REVIEW_MEANING)
    _agents_work(hub)


def _client_approves(hub, ref):
    """The client authorises the return they read (T183), on the portal."""
    hub.engine.start(hub.member("client-portal"), "client-sign", record=_ref((_read(hub, ref) or {}).get("client")),
                     inputs={"about": ref, "answer": "approve"})
    _agents_work(hub)


def _demo_confirmation(name: str, year) -> str:
    """Demo data, marked as such: the number a partner would copy from the firm's tax software. The hub files
    nothing and never makes a confirmation number of its own."""
    return "DEMO-" + hashlib.sha256(f"{name}{year}".encode()).hexdigest()[:6].upper()


def _file(hub, ref):
    """Anne (partner) records the filing she made from the tax software: its confirmation number (demo data) and the
    date, signed."""
    ret = _read(hub, ref) or {}
    hub.move_record(hub.member("anne"), ref, "filing",
                    {"efile_confirmation": _demo_confirmation(ret.get("client_name") or "", ret.get("year")),
                     "filed_on": hub.engine.now().date().isoformat()}, signature=FILE_MEANING)
    _agents_work(hub)


def _notice(hub, name, year, refund, taxable, date_on):
    portal = hub.member("client-portal")
    text = "\n".join(["Notice of Assessment", f"Tax year: {year}", "Issued by: Canada Revenue Agency",
                      f"Taxpayer: {name}", f"Date: {date_on}",
                      f"Refund: {refund:.2f}" if refund >= 0 else f"Balance owing: {-refund:.2f}",
                      f"Box 26000: {taxable:.2f}"])
    f = hub.add_file(portal, "TaxSlip", slip_pdf(text), f"notice-of-assessment-{year}.pdf", "application/pdf")
    hub.create_record(portal, "TaxSlip", {"client": DEMO_CLIENTS[name], "status": "received", "source": "portal",
                                          "received_on": date_on, "file": f})
    _agents_work(hub)


def demo_t1(hub):
    """Last year's returns, filed and assessed; this year's in every state the T1 goes through, the agents having
    done what they do: letters, organizers, reading slips, chasing, drafting."""
    from datetime import timezone
    year = hub.engine.now().year - 1
    prev = {name: _prior_year(hub, name, year - 1, slips) for name, slips in DEMO_SLIPS.items()}

    # Kevin: one slip came, last year's T5 did not; the agent chased it, and three weeks on it still had not come:
    # Ethan (staff) is to call him. Time is moved on for his return alone, before anyone else's work starts.
    kevin = _engage(hub, "Kevin Thibodeau", year, prev["Kevin Thibodeau"])
    _upload(hub, "Kevin Thibodeau", year, DEMO_SLIPS["Kevin Thibodeau"])
    now = datetime.now(timezone.utc)
    hub.engine.tick(now + timedelta(days=22))
    _agents_work(hub)
    hub.engine.tick(now + timedelta(days=37))
    _agents_work(hub)

    # Margaret: every slip in, like last year: the agent drafted it, within the risk line; Rob reviews it.
    margaret = _engage(hub, "Margaret Doucette", year, prev["Margaret Doucette"])
    _upload(hub, "Margaret Doucette", year, DEMO_SLIPS["Margaret Doucette"])

    # Sarah: sold shares this year (a T5008): over the risk line, the draft is held for Rob, the agent's sponsor.
    sarah = _engage(hub, "Sarah MacNeil", year, prev["Sarah MacNeil"])
    _upload(hub, "Sarah MacNeil", year, DEMO_SLIPS["Sarah MacNeil"])

    # Liam: self-employed (due June 15): the agent will not draft business income; Priya (senior) prepares it.
    liam = _engage(hub, "Liam Chen", year, prev["Liam Chen"])
    _upload(hub, "Liam Chen", year, DEMO_SLIPS["Liam Chen"])

    # Mei: reviewed; the summary is on the portal, waiting for her to approve (T183).
    mei = _engage(hub, "Mei Chen", year, prev["Mei Chen"])
    _upload(hub, "Mei Chen", year, DEMO_SLIPS["Mei Chen"])
    _approve_holds(hub, mei)
    _review(hub, mei, "T4 agrees with Chen Design's payroll. No changes.")

    # James: reviewed and approved by him on the portal: Anne (partner) is to file it and record that here.
    james = _engage(hub, "James Okafor", year, prev["James Okafor"])
    _answers(hub, james, marital_status="married", spouse_net_income="60945.00", children_under_7="1",
             children_7_to_16="1", rrsp_limit="15840.00", self_employed="no")
    _upload(hub, "James Okafor", year, DEMO_SLIPS["James Okafor"])
    _approve_holds(hub, james)
    _review(hub, james, "RRSP receipt matches the contribution room on last year's NOA.")
    _client_approves(hub, james)

    # Aisha: filed from the tax software and recorded here (a demo confirmation number), invoiced, waiting for the
    # notice of assessment.
    aisha = _engage(hub, "Aisha Okafor", year, prev["Aisha Okafor"])
    # her answers give the children's ages the childcare limit (T778) is worked out with, and James's net income
    _answers(hub, aisha, marital_status="married", spouse_net_income="89426.00", children_under_7="1",
             children_7_to_16="1", self_employed="no")
    _upload(hub, "Aisha Okafor", year, DEMO_SLIPS["Aisha Okafor"])
    _approve_holds(hub, aisha)
    _review(hub, aisha, "Childcare claimed by the lower-income spouse, as last year.")
    _client_approves(hub, aisha)
    _file(hub, aisha)

    # Fatima: lost her job in the year (EI): filed; the CRA assessed a different refund: Rob looks into it.
    fatima = _engage(hub, "Fatima Haddad", year, prev["Fatima Haddad"])
    _upload(hub, "Fatima Haddad", year, DEMO_SLIPS["Fatima Haddad"])
    _approve_holds(hub, fatima)
    _review(hub, fatima, "EI repayment threshold checked: none owing.")
    _client_approves(hub, fatima)
    _file(hub, fatima)
    filed = _read(hub, fatima)
    _notice(hub, "Fatima Haddad", year, _dec(filed["net_refund"]) - 412,
            _dec(filed["taxable_income"]) + 1800, hub.engine.now().date().isoformat())

    # Daniel: a new client: the letter is out, not signed yet; he uploaded a photo the agent could not read
    # (Ethan types it in). Robert asked a question on the portal instead of signing (Sophie calls him back).
    _engage(hub, "Daniel Boudreau", year, sign=False)
    portal = hub.member("client-portal")
    hub.create_record(portal, "TaxSlip", {
        "client": DEMO_CLIENTS["Daniel Boudreau"], "status": "received", "source": "portal",
        "received_on": hub.engine.now().date().isoformat(),
        "file": hub.add_file(portal, "TaxSlip", blurred_photo(), "IMG_2291.png", "image/png")})
    _agents_work(hub)
    _engage(hub, "Robert Langille", year, sign=False, answer="question")
    return {"kevin": kevin, "margaret": margaret, "sarah": sarah, "liam": liam, "mei": mei, "james": james,
            "aisha": aisha, "fatima": fatima}


# Harbourview Bakery's chequing account at TD on the first of last year, and how far each month's sales and food
# costs were off the usual (the summer's tourists, December's orders)
DEMO_BAKERY_OPENING = Decimal("8412.37")
DEMO_BAKERY_SEASON = (0, -800, -400, 300, 900, 1600, 2400, 2600, 1200, 500, 900, 3100)


def bakery_month(year, month, opening) -> tuple[bytes, Decimal]:
    """The bakery's month at its bank as TD exports it (no headings: date, words, money out, money in, balance): its
    sales paid out by Stripe and Square, its food and packaging suppliers, two payroll runs, the phone, insurance and
    the bank's fee; HST remitted at the start of each quarter. The export, and the balance at the month's end."""
    import calendar
    cent, s = Decimal("0.01"), Decimal(DEMO_BAKERY_SEASON[month - 1])
    last = calendar.monthrange(year, month)[1]
    rows = [(1, "STRIPE PAYOUT", Decimal("10840.15") + s), (3, "SQUARE DEPOSIT", Decimal("3010.40") + s / 4),
            (6, "SYSCO FOOD SERVICES", -(Decimal("3105.62") + s / 5)), (10, "ATLANTIC FLOUR MILL", -(1290 + s / 10)),
            (15, "WAGEPOINT PAYROLL RUN", Decimal("-4180.00")), (18, "EASTLINK BUSINESS", Decimal("-189.95")),
            (20, "INTACT INSURANCE", Decimal("-312.40")), (24, "PACKAGING PLUS WHOLESALE", Decimal("-286.15")),
            *([(26, "CRA HST PAYMENT", Decimal("-2140.00"))] if month in (1, 4, 7, 10) else []),
            (28, "WAGEPOINT PAYROLL RUN", Decimal("-4180.00")), (last, "MONTHLY FEE", Decimal("-24.95"))]
    bal, out = opening, []
    for day, words, amount in rows:
        amount = amount.quantize(cent)
        bal += amount
        out.append(f"{month:02d}/{day:02d}/{year},{words},{-amount if amount < 0 else ''},"
                   f"{amount if amount > 0 else ''},{bal}")
    return ("\n".join(out) + "\n").encode(), bal


def demo_books(hub):
    """Harbourview Bakery's books, kept here: last year's bookkeeping engagement accepted and signed (its chart of
    accounts copied); the bakery sent its bank's export each month, and each month was posted, reconciled by Colleen
    (bookkeeper) and closed by Rob (manager), signed. Rob approved the opening balance. December is in review: Rob is
    to close it."""
    import calendar
    year = hub.engine.now().year - 1
    name, today = "Harbourview Bakery Ltd.", hub.engine.now().date()
    cref = DEMO_CLIENTS[name]
    sophie, anne, rob, colleen, portal = (hub.member(m) for m in ("sophie", "anne", "rob", "colleen", "client-portal"))
    eng = hub.create_record(sophie, "Engagement", {"client": cref, "client_name": name, "service": "bookkeeping",
                                                   "year": year, "fee": 450, "fee_basis": "monthly",
                                                   "status": "acceptance"})
    eref = f"Engagement/{eng['id']}"
    hub.move_record(anne, eref, "drafting", {"acceptance_note": "Monthly bookkeeping for the bakery, its bank and"
                                             " payroll; no conflicts."}, signature=ACCEPT_MEANING)
    _agents_work(hub)
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    balance = DEMO_BAKERY_OPENING
    for month in range(1, 13):
        last = date(year, month, calendar.monthrange(year, month)[1])
        data, balance = bakery_month(year, month, balance)
        f = hub.add_file(portal, "ReceivedDocument", data, f"td-chequing-{year}-{month:02d}.csv", "text/csv")
        hub.create_record(portal, "ReceivedDocument", {
            "client": cref, "status": "received", "source": "portal", "file": f,
            "received_on": min(last + timedelta(days=3), today).isoformat()})
        _agents_work(hub)
        for je in _client_records(hub, cref, "JournalEntry"):
            if je.get("kind") == "opening" and je.get("status") == "approval":
                hub.move_record(rob, f"JournalEntry/{je['id']}", "posted", signature="I approve this entry")
        close = hub.create_record(colleen, "PeriodClose", {"client": cref, "through": last.isoformat(),
                                                           "period_from": last.replace(day=1).isoformat(),
                                                           "status": "gathering"})
        cl = f"PeriodClose/{close['id']}"
        _agents_work(hub)
        for rec in _client_records(hub, cref, "BankReconciliation"):
            if _ref(rec.get("close")) == cl and rec.get("status") == "draft":
                hub.move_record(colleen, f"BankReconciliation/{rec['id']}", "reconciled",
                                signature="I reconciled this account to its statement")
        hub.move_record(colleen, cl, "review")
        _agents_work(hub)
        if month < 12:
            hub.move_record(rob, cl, "closed", signature="I reviewed this month's books and close them")
            _agents_work(hub)
    return {"books": cref}


# Chen Design's books, kept in QuickBooks Online: their chart, the trial balances of their last two year-ends (June
# 30) and July's journal, as QuickBooks exports them. Each year's trial balance: (their account, debit or -credit).
DEMO_CHEN_CHART = """Chen Design Inc.
Account List

Full name,Type,Detail type,Description,Total balance
RBC Chequing,Bank,Chequing,,
Accounts Receivable (A/R),Accounts receivable (A/R),Accounts Receivable (A/R),,
Computer Equipment,Fixed Assets,Machinery & Equipment,,
Visa,Credit Card,Credit Card,,
Accounts Payable (A/P),Accounts payable (A/P),Accounts Payable (A/P),,
GST/HST Payable,Other Current Liabilities,GST/HST Payable,,
Due to Shareholder,Other Current Liabilities,Other Current Liabilities,,
Common Shares,Equity,Share capital,,
Retained Earnings,Equity,Retained Earnings,,
Sales,Income,Service/Fee Income,,
Rent Expense,Expenses,Rent or Lease of Buildings,,
Office Expenses:Software,Expenses,Office/General Administrative Expenses,,
Wages,Expenses,Payroll Expenses,,
Legal & Professional Fees,Expenses,Legal & Professional Fees,,
Bank Charges,Expenses,Bank Charges,,
"""
DEMO_CHEN_TBS = [
    ((6, 30, 1), [("RBC Chequing", "28400.00"), ("Accounts Receivable (A/R)", "9600.00"),
                  ("Computer Equipment", "7200.00"), ("Accounts Payable (A/P)", "-1850.00"),
                  ("GST/HST Payable", "-2310.00"), ("Due to Shareholder", "-5000.00"), ("Common Shares", "-100.00"),
                  ("Retained Earnings", "-4940.00"), ("Sales", "-128000.00"), ("Rent Expense", "18000.00"),
                  ("Office Expenses:Software", "5200.00"), ("Wages", "71000.00"),
                  ("Legal & Professional Fees", "2400.00"), ("Bank Charges", "400.00")]),
    ((6, 30, 0), [("RBC Chequing", "66020.00"), ("Accounts Receivable (A/R)", "12400.00"),
                  ("Computer Equipment", "7200.00"), ("Accounts Payable (A/P)", "-2080.00"),
                  ("GST/HST Payable", "-2620.00"), ("Due to Shareholder", "-3000.00"), ("Common Shares", "-100.00"),
                  ("Retained Earnings", "-35940.00"), ("Sales", "-141500.00"), ("Rent Expense", "18000.00"),
                  ("Office Expenses:Software", "5600.00"), ("Wages", "73000.00"),
                  ("Legal & Professional Fees", "2600.00"), ("Bank Charges", "420.00")])]
# July's transactions: day, type, number, name, memo, [(account, debit or -credit)]
DEMO_CHEN_JULY = [
    (6, "Invoice", "1102", "Maple Leaf Studios", "Brand refresh",
     [("Accounts Receivable (A/R)", "5650.00"), ("Sales", "-5000.00"), ("GST/HST Payable", "-650.00")]),
    (15, "Expense", "", "Figma", "Design seats", [("Office Expenses:Software", "75.00"), ("Visa", "-75.00")]),
    (20, "Payment", "", "Harbour Ferries", "Invoice 1094", [("RBC Chequing", "6200.00"),
                                                            ("Accounts Receivable (A/R)", "-6200.00")]),
    (31, "Expense", "", "Spring Garden Properties", "July rent", [("Rent Expense", "1500.00"),
                                                                  ("RBC Chequing", "-1500.00")]),
    (31, "Payroll Check", "", "Mei Chen", "July wages", [("Wages", "6100.00"), ("RBC Chequing", "-6100.00")])]


def qbo_trial_balance(company: str, as_of: date, rows) -> bytes:
    """A trial balance as QuickBooks Online exports it: the company, the report and its day, then each account with
    its balance on its side, and the total."""
    cells = [company, "Trial Balance", f"As of {as_of:%B} {as_of.day}, {as_of.year}", "", ",Debit,Credit"]
    dr = cr = Decimal(0)
    for name, value in rows:
        v = Decimal(value)
        dr, cr = dr + max(v, Decimal(0)), cr + max(-v, Decimal(0))
        cells.append(f"{name},{v if v > 0 else ''},{-v if v < 0 else ''}")
    cells.append(f"TOTAL,{dr},{cr}")
    return ("\n".join(cells) + "\n").encode()


def _csv_cell(text: str) -> str:
    """A cell of a CSV file: in quotes when it holds a comma or a quote."""
    return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',"\n') else text


def qbo_journal(company: str, period: str, transactions) -> bytes:
    """Transactions as QuickBooks Online's Journal report exports them: a transaction's first line carries its day, type,
    number and name; each of its lines an account and a debit or a credit; a total line closes it. Each transaction is
    ``(day, type, number, name, memo, [(account, debit or -credit)])``."""
    cells = [company, "Journal", f'"{period}"', "",
             "Date,Transaction Type,Num,Name,Memo/Description,Account,Debit,Credit"]
    for day, kind, num, name, memo, lines in transactions:
        total = Decimal(0)
        for i, (account, value) in enumerate(lines):
            v = Decimal(value)
            total += max(v, Decimal(0))
            head = f"{day:%m/%d/%Y},{kind},{num},{_csv_cell(name)}" if i == 0 else ",,,"
            cells.append(f"{head},{_csv_cell(memo)},{_csv_cell(account)},{v if v > 0 else ''},{-v if v < 0 else ''}")
        cells.append(f",,,,,,{total},{total}")
    return ("\n".join(cells) + "\n").encode()


def chen_trial_balance(as_of: date, rows) -> bytes:
    return qbo_trial_balance("Chen Design Inc.", as_of, rows)


def chen_journal(year: int) -> bytes:
    """July's transactions as QuickBooks Online's Journal report exports them."""
    return qbo_journal("Chen Design Inc.", f"July 1-31, {year}",
                       [(date(year, 7, day), *rest) for day, *rest in DEMO_CHEN_JULY])


def demo_books_import(hub):
    """Chen Design's books, kept in QuickBooks Online: this year's bookkeeping engagement accepted and signed (no chart
    copied, no month closed here). Colleen (bookkeeper) imported their chart (the bookkeeping agent said where each
    account goes) and the trial balances of their last two year-ends, each confirmed and signed. July's journal is
    read and mapped: Colleen is to confirm it."""
    year = hub.engine.now().year
    name = "Chen Design Inc."
    cref = DEMO_CLIENTS[name]
    sophie, anne, colleen, portal = (hub.member(m) for m in ("sophie", "anne", "colleen", "client-portal"))
    eng = hub.create_record(sophie, "Engagement", {"client": cref, "client_name": name, "service": "bookkeeping",
                                                   "year": year, "fee": 1200, "status": "acceptance",
                                                   "books_kept": "quickbooks-online"})
    eref = f"Engagement/{eng['id']}"
    hub.move_record(anne, eref, "drafting", {"acceptance_note": "Year-end and quarterly review of the books Mei keeps"
                                             " in QuickBooks Online; no conflicts."}, signature=ACCEPT_MEANING)
    _agents_work(hub)
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    files = [("Chen Design Inc_Account List.csv", DEMO_CHEN_CHART.encode())]
    for (m, d, back), rows in DEMO_CHEN_TBS:
        day = date(year - back, m, d)
        files.append((f"Chen Design Inc_Trial Balance_{day:%Y-%m-%d}.csv", chen_trial_balance(day, rows)))
    files.append((f"Chen Design Inc_Journal_{year}-07.csv", chen_journal(year)))
    refs = []
    for fname, data in files:
        f = hub.add_file(colleen, "BooksImport", data, fname, "text/csv")
        refs.append("BooksImport/" + hub.create_record(colleen, "BooksImport", {
            "client": cref, "file": f, "status": "received"})["id"])
        _agents_work(hub)
        if fname != files[-1][0]:
            hub.move_record(colleen, refs[-1], "importing", signature=BOOKS_IMPORT_MEANING)
            _agents_work(hub)
    return {"books_import": refs}


def demo_assurance(hub):
    """Harbourview Bakery's last year, compiled (CSRS 4200) for its bank. Sophie (admin) made the engagement, Anne
    (partner) its engagement partner, with Priya (senior) on the team; Anne asked the team for their independence,
    each declared, signed, and Anne accepted it. Sarah signed the letter on the portal, and the file opened: the
    assurance agent drafted the understanding memo, Priya prepared it and Anne reviewed it, and Rob (manager) moved
    the file on to the work. Once the year is final, the file takes it (``demo_reports``)."""
    year = hub.engine.now().year - 1
    name = "Harbourview Bakery Ltd."
    cref = DEMO_CLIENTS[name]
    sophie, anne, priya, rob, portal = (hub.member(m) for m in ("sophie", "anne", "priya", "rob", "client-portal"))
    eref = "Engagement/" + hub.create_record(sophie, "Engagement", {
        "client": cref, "client_name": name, "service": "compilation", "year": year, "status": "acceptance",
        "engagement_partner": "anne", "team": ["anne", "priya"], "basis": "aspe",
        "intended_use": "The bakery's bank, for its line of credit, and the T2"})["id"]
    hub.move_record(anne, eref, "independence")
    _agents_work(hub)
    for d in _client_records(hub, cref, "Independence"):
        if _ref(d.get("engagement")) == eref:
            hub.move_record(hub.member(d["member"]), f"Independence/{d['id']}", "declared",
                            signature="I declare that I am independent of this client")
    hub.move_record(anne, eref, "drafting", {"acceptance_note": "A compilation for the bakery's bank; we keep its "
                                             "books, which the report says. The team declared their independence."},
                    signature=ACCEPT_MEANING)
    _agents_work(hub)
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    fref = _ref(_read(hub, eref).get("work"))
    memo = next(w for w in _client_records(hub, cref, "WorkingPaper")
                if _ref(w.get("file")) == fref and w.get("ref") == "A-1")
    a1 = f"WorkingPaper/{memo['id']}"
    hub.move_record(priya, a1, "review", {"conclusion": "Understood: a compilation of the bakery's year, on ASPE, "
                                                        "for its bank."})
    _agents_work(hub)
    hub.move_record(anne, a1, "reviewed", signature="I reviewed this working paper")
    _agents_work(hub)
    hub.move_record(rob, fref, "fieldwork")
    _agents_work(hub)
    return {"engagement_file": fref}


def demo_reports(hub):
    """Harbourview Bakery's last year, reported on. The quarterly GST/HST returns its first three quarters' closes
    brought were signed by Rob (manager) and filed by Colleen (bookkeeper) from the firm's tax software (their
    confirmations demo data). In December the bakery bought a deck oven, paid for by Sarah (owed to her); Colleen
    put it on the fixed-asset register and opened the year's trial balance: code drafted the oven's amortization, Rob
    approved it and closed December (bringing the last quarter's return, for him to sign), and made the year final.
    From it the financial statements (the notes' words the bookkeeping agent's) wait for Anne (partner)
    to sign, and the T2's figures for Rob to check; the compilation's file took the year, and its lead sheet and
    checklist wait for Priya to prepare."""
    year = hub.engine.now().year - 1
    cref = DEMO_CLIENTS["Harbourview Bakery Ltd."]
    rob, colleen = hub.member("rob"), hub.member("colleen")
    for gst in sorted(_client_records(hub, cref, "SalesTaxReturn"), key=lambda r: str(r.get("through"))):
        ref, through = f"SalesTaxReturn/{gst['id']}", _as_day(gst.get("through"))
        hub.move_record(rob, ref, "ready", signature="I reviewed this GST/HST return and it is ready to file")
        filed = min((through + timedelta(days=32)).replace(day=1) + timedelta(days=20), hub.engine.now().date())
        hub.move_record(colleen, ref, "filed", {"confirmation": _demo_confirmation(ref, through),
                                                "filed_on": filed.isoformat()})
    _agents_work(hub)
    accounts = {a.get("number"): f"Account/{a['id']}" for a in _client_records(hub, cref, "Account")}
    hub.create_record(colleen, "JournalEntry", {
        "client": cref, "date": f"{year}-12-01", "kind": "entry", "source": "hand", "status": "draft",
        "description": "Deck oven, paid for by Sarah MacNeil",
        "lines": [{"account": accounts["1740"], "debit": Decimal("18000")},
                  {"account": accounts["2300"], "credit": Decimal("18000")}]})
    hub.create_record(colleen, "FixedAsset", {
        "client": cref, "name": "Deck oven", "asset_account": accounts["1740"], "acquired_on": f"{year}-12-01",
        "cost": Decimal("18000"), "cca_class": "8", "method": "straight-line", "life_years": Decimal("15")})
    _agents_work(hub)
    tb = "TrialBalance/" + hub.create_record(colleen, "TrialBalance", {
        "client": cref, "as_of": f"{year}-12-31", "year_from": f"{year}-01-01", "status": "adjusting"})["id"]
    _agents_work(hub)
    for je in _client_records(hub, cref, "JournalEntry"):
        if je.get("kind") == "adjusting" and je.get("status") == "approval":
            hub.move_record(rob, f"JournalEntry/{je['id']}", "posted", signature="I approve this entry")
    _agents_work(hub)
    december = next(c for c in _client_records(hub, cref, "PeriodClose")
                    if str(c.get("through"))[:10] == f"{year}-12-31")
    hub.move_record(rob, f"PeriodClose/{december['id']}", "closed",
                    signature="I reviewed this month's books and close them")
    _agents_work(hub)
    hub.move_record(colleen, tb, "taking")
    _agents_work(hub)
    hub.move_record(rob, tb, "final", signature="I reviewed the year's trial balance and make it final")
    _agents_work(hub)
    return {"trial_balance": tb}


def demo_review(hub):
    """Chen Design's year to June, reviewed (CSRE 2400) for its bank. Sophie (admin) made the engagement, Anne
    (partner) its engagement partner, with Priya (senior) on the team; each declared their independence, Anne accepted
    it, and Mei signed the letter on the portal. The assurance agent drafted the understanding memo, Priya prepared it
    and Anne reviewed it; Rob (manager) planned materiality at five per cent of income before taxes and moved the file
    on to the work. Colleen made the year's trial balance from the books imported from QuickBooks Online, and Rob made
    it final: the file took it, code made the lead sheets and the analytical procedures, and the questions the agent
    worded about each flag went to Mei on the portal. The inquiries of management wait for Priya."""
    year = hub.engine.now().year
    name = "Chen Design Inc."
    cref = DEMO_CLIENTS[name]
    sophie, anne, priya, rob, colleen, portal = (hub.member(m) for m in ("sophie", "anne", "priya", "rob", "colleen",
                                                                          "client-portal"))
    eref = "Engagement/" + hub.create_record(sophie, "Engagement", {
        "client": cref, "client_name": name, "service": "review", "year": year, "status": "acceptance",
        "engagement_partner": "anne", "team": ["anne", "priya"], "basis": "aspe",
        "intended_use": "Its bank, which asks for reviewed statements for its operating line"})["id"]
    hub.move_record(anne, eref, "independence")
    _agents_work(hub)
    for d in _client_records(hub, cref, "Independence"):
        if _ref(d.get("engagement")) == eref:
            hub.move_record(hub.member(d["member"]), f"Independence/{d['id']}", "declared",
                            signature="I declare that I am independent of this client")
    hub.move_record(anne, eref, "drafting", {"acceptance_note": "A review for Chen Design's bank. We keep no books for "
                                             "it beyond the year-end review; the team declared their independence."},
                    signature=ACCEPT_MEANING)
    _agents_work(hub)
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    fref = _ref(_read(hub, eref).get("work"))
    memo = next(w for w in _client_records(hub, cref, "WorkingPaper")
                if _ref(w.get("file")) == fref and w.get("ref") == "A-1")
    a1 = f"WorkingPaper/{memo['id']}"
    hub.move_record(priya, a1, "review", {"conclusion": "Understood: a review of the studio's year, on ASPE, for its "
                                                        "bank. Revenue cut-off and the shareholder loan to ask about."})
    _agents_work(hub)
    hub.move_record(anne, a1, "reviewed", signature="I reviewed this working paper")
    _agents_work(hub)
    hub.update_record(rob, fref, {**_read(hub, fref), "materiality_benchmark": "pre-tax-income",
                                  "materiality_percent": Decimal("5")})
    hub.move_record(rob, fref, "fieldwork")
    _agents_work(hub)
    tb = "TrialBalance/" + hub.create_record(colleen, "TrialBalance", {
        "client": cref, "as_of": f"{year}-06-30", "year_from": f"{year - 1}-07-01", "status": "adjusting"})["id"]
    _agents_work(hub)
    hub.move_record(colleen, tb, "taking")
    _agents_work(hub)
    hub.move_record(rob, tb, "final", signature="I reviewed the year's trial balance and make it final")
    _agents_work(hub)
    return {"engagement_file": fref, "trial_balance": tb}


# Bluenose Marine Supply's books, kept in QuickBooks Online (an audit client: its lender asks for audited statements).
# Their chart, the trial balance of the year-end before the audited year and the audited year's journal, all as
# QuickBooks exports them, made in code from the numbers here (Decimal, the same every time).
DEMO_BLUENOSE = "Bluenose Marine Supply Ltd."
DEMO_BLUENOSE_CHART = """Bluenose Marine Supply Ltd.
Account List

Full name,Type,Detail type,Description,Total balance
RBC Chequing,Bank,Chequing,,
Accounts Receivable (A/R),Accounts receivable (A/R),Accounts Receivable (A/R),,
Inventory Asset,Other Current Assets,Inventory,,
Warehouse Equipment,Fixed Assets,Machinery & Equipment,,
Accumulated Amortization,Fixed Assets,Accumulated Depreciation,,
Accounts Payable (A/P),Accounts payable (A/P),Accounts Payable (A/P),,
GST/HST Payable,Other Current Liabilities,GST/HST Payable,,
Payroll Liabilities,Other Current Liabilities,Other Current Liabilities,,
Bank Loan,Long Term Liabilities,Notes Payable,,
Due to Shareholder,Other Current Liabilities,Other Current Liabilities,,
Share Capital,Equity,Share capital,,
Retained Earnings,Equity,Retained Earnings,,
Dividends,Equity,Dividend disbursed,,
Sales,Income,Sales of Product Income,,
Cost of Goods Sold,Cost of Goods Sold,Supplies & Materials - COGS,,
Wages,Expenses,Payroll Expenses,,
Rent Expense,Expenses,Rent or Lease of Buildings,,
Insurance Expense,Expenses,Insurance,,
Interest Expense,Expenses,Interest Paid,,
Amortization Expense,Expenses,Depreciation,,
Legal & Professional Fees,Expenses,Legal & Professional Fees,,
"""
# the year-end before the audited year, each account's balance (debit, or -credit); retained earnings balances it
DEMO_BLUENOSE_OPENING = [
    ("RBC Chequing", "41250.00"), ("Accounts Receivable (A/R)", "58300.00"), ("Inventory Asset", "112400.00"),
    ("Warehouse Equipment", "84000.00"), ("Accumulated Amortization", "-31200.00"),
    ("Accounts Payable (A/P)", "-36800.00"), ("GST/HST Payable", "-9150.00"), ("Payroll Liabilities", "-3420.00"),
    ("Bank Loan", "-96000.00"), ("Due to Shareholder", "-20000.00"), ("Share Capital", "-100.00"),
    ("Sales", "-642000.00"), ("Cost of Goods Sold", "396000.00"), ("Wages", "118000.00"),
    ("Rent Expense", "36000.00"), ("Insurance Expense", "4200.00"), ("Interest Expense", "6700.00"),
    ("Amortization Expense", "10400.00")]
BLUENOSE_HST = Decimal("0.15")
# the audited year's sales invoices on account: (month, day, number, customer, amount before tax)
DEMO_BLUENOSE_SALES = [
    (1, 14, "1801", "Peggy's Cove Boat Works", "38420.00"), (2, 11, "1802", "Lunenburg Fisheries Co-op", "41750.00"),
    (3, 13, "1803", "Halifax Harbour Pilots", "49300.00"), (4, 15, "1804", "Digby Scallop Co.", "52860.00"),
    (5, 13, "1805", "Sambro Boatyard", "58240.00"), (6, 11, "1806", "Lunenburg Fisheries Co-op", "61900.00"),
    (7, 15, "1807", "Peggy's Cove Boat Works", "57480.00"), (8, 12, "1808", "Cape Breton Charters", "48150.00"),
    (9, 16, "1809", "Digby Scallop Co.", "56720.00"), (10, 14, "1810", "Sambro Boatyard", "47310.00"),
    (11, 12, "1811", "Lunenburg Fisheries Co-op", "45980.00"), (12, 10, "1812", "Halifax Harbour Pilots", "51640.00")]
# when each is paid: invoice number -> (month, day); 1807's is a cheque banked at the branch on a Saturday
DEMO_BLUENOSE_PAID = {"1801": (2, 24), "1802": (3, 20), "1803": (4, 22), "1804": (5, 22), "1805": (6, 24),
                      "1806": (7, 24), "1807": (8, 16), "1808": (9, 18), "1809": (10, 21), "1810": (11, 18),
                      "1811": (12, 16)}
# inventory bought on account: (month, day, number, supplier, amount before tax)
DEMO_BLUENOSE_BILLS = [
    (1, 8, "B-3301", "Atlantic Marine Wholesale", "61400.00"), (2, 18, "B-3302", "Bluewater Rope & Chain", "22850.00"),
    (4, 8, "B-3303", "Atlantic Marine Wholesale", "74200.00"), (6, 17, "B-3304", "Maritime Paint Co.", "18640.00"),
    (7, 8, "B-3305", "Atlantic Marine Wholesale", "69300.00"), (9, 23, "B-3306", "Bluewater Rope & Chain", "27380.00"),
    (10, 7, "B-3307", "Atlantic Marine Wholesale", "71550.00")]
# the cost of what was sold, from the stock system, at each quarter's end
DEMO_BLUENOSE_COST = ("91382.60", "99641.15", "95226.80", "88953.40")
# wages before deductions, each month
DEMO_BLUENOSE_WAGES = ("8460.00", "8460.00", "8460.00", "8460.00", "8460.00", "8910.00", "9240.00", "9180.00",
                       "8460.00", "8460.00", "8460.00", "11380.00")
BLUENOSE_DEDUCTIONS = Decimal("0.24")   # CPP, EI and tax withheld
BLUENOSE_LOAN_RATE = Decimal("0.0675")
BLUENOSE_LOAN_PRINCIPAL = Decimal("1500.00")


def _business_day(day: date) -> date:
    """The day, or the Friday before it when it is a Saturday or a Sunday: what the books are dated by."""
    return day - timedelta(days=max(day.weekday() - 4, 0))


def _on_or_after(day: date, weekday: int) -> date:
    """The first day on or after ``day`` that is that day of the week (Monday is 0)."""
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def _month_end(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def _round_cents(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), ROUND_HALF_UP)


def bluenose_opening() -> list:
    """The year-end trial balance's rows: retained earnings is what balances the others."""
    rows = [(a, Decimal(v)) for a, v in DEMO_BLUENOSE_OPENING]
    return rows + [("Retained Earnings", -sum((v for _, v in rows), Decimal(0)))]


def bluenose_journal_entries(year: int) -> list:
    """The audited year's transactions, as ``(day, type, number, name, memo, [(account, debit or -credit)])``, in date
    order. Dates fall on business days, but two are a Saturday and a Sunday on purpose (a cheque banked at the branch,
    an online payment), and a few amounts are round thousands (a shareholder's advance, the dividend, a part payment)."""
    t: list = []

    def add(day, kind, num, name, memo, lines):
        assert sum((v for _, v in lines), Decimal(0)) == 0, (day, memo)
        t.append((day, kind, num, name, memo, lines))

    gross: dict = {}
    for month, day, num, who, net in DEMO_BLUENOSE_SALES:
        net = Decimal(net)
        tax = _round_cents(net * BLUENOSE_HST)
        gross[num] = (who, net + tax)
        add(_business_day(date(year, month, day)), "Invoice", num, who, f"Marine supplies, invoice {num}",
            [("Accounts Receivable (A/R)", net + tax), ("Sales", -net), ("GST/HST Payable", -tax)])
    add(_business_day(date(year, 1, 22)), "Payment", "", "Various customers", "Invoices of the year before",
        [("RBC Chequing", Decimal("58300.00")), ("Accounts Receivable (A/R)", Decimal("-58300.00"))])
    for num, (month, day) in DEMO_BLUENOSE_PAID.items():
        who, amount = gross[num]
        paid = date(year, month, day)
        paid = _on_or_after(paid, 5) if num == "1807" else _business_day(paid)
        add(paid, "Payment", "", who, f"Invoice {num}",
            [("RBC Chequing", amount), ("Accounts Receivable (A/R)", -amount)])
    owed: dict = {}
    for month, day, num, who, net in DEMO_BLUENOSE_BILLS:
        net = Decimal(net)
        tax = _round_cents(net * BLUENOSE_HST)
        owed[num] = (who, net + tax)
        add(_business_day(date(year, month, day)), "Bill", num, who, "Stock for the warehouse",
            [("Inventory Asset", net), ("GST/HST Payable", tax), ("Accounts Payable (A/P)", -(net + tax))])
    pays = [((1, 24), "Atlantic Marine Wholesale", Decimal("36800.00"), "Bills of the year before"),
            ((2, 7), "Atlantic Marine Wholesale", Decimal("8000.00"), "On account, B-3301"),
            ((3, 7), "Atlantic Marine Wholesale", owed["B-3301"][1] - Decimal("8000.00"), "B-3301, the rest"),
            ((3, 25), *owed["B-3302"], "B-3302"), ((5, 8), *owed["B-3303"], "B-3303"),
            ((7, 28), *owed["B-3304"], "B-3304"), ((8, 5), *owed["B-3305"], "B-3305"),
            ((11, 21), *owed["B-3306"], "B-3306")]
    for (month, day), who, amount, memo in pays:
        paid = date(year, month, day)
        paid = _on_or_after(paid, 6) if memo == "B-3305" else _business_day(paid)  # an online payment, on a Sunday
        add(paid, "Bill Payment", "", who, memo, [("Accounts Payable (A/P)", amount), ("RBC Chequing", -amount)])
    for q, cost in enumerate(DEMO_BLUENOSE_COST):
        day = _business_day(_month_end(year, 3 * q + 3))
        add(day, "Journal Entry", "", "", f"Cost of goods sold, quarter {q + 1}",
            [("Cost of Goods Sold", Decimal(cost)), ("Inventory Asset", -Decimal(cost))])
        add(day, "Journal Entry", "", "", f"Amortization, quarter {q + 1}",
            [("Amortization Expense", Decimal("2600.00")), ("Accumulated Amortization", Decimal("-2600.00"))])
    withheld: dict = {}
    for m, wages in enumerate(DEMO_BLUENOSE_WAGES, 1):
        wages = Decimal(wages)
        held = _round_cents(wages * BLUENOSE_DEDUCTIONS)
        withheld[m] = held
        add(_business_day(_month_end(year, m)), "Payroll Check", "", "Bluenose staff", f"{date(year, m, 1):%B} payroll",
            [("Wages", wages), ("Payroll Liabilities", -held), ("RBC Chequing", -(wages - held))])
    for month, amount, memo in [(1, Decimal("3420.00"), "December's withholdings"),
                                (4, sum(withheld[m] for m in (1, 2, 3)), "First quarter's withholdings"),
                                (7, sum(withheld[m] for m in (4, 5, 6)), "Second quarter's withholdings"),
                                (10, sum(withheld[m] for m in (7, 8, 9)), "Third quarter's withholdings")]:
        add(_business_day(date(year, month, 15)), "Payment", "", "Receiver General", memo,
            [("Payroll Liabilities", amount), ("RBC Chequing", -amount)])
    for month in (1, 4, 7, 10):
        add(_business_day(date(year, month, 5)), "Expense", "", "Harbourfront Properties", "Rent for the quarter",
            [("Rent Expense", Decimal("9225.00")), ("RBC Chequing", Decimal("-9225.00"))])
    for month in (2, 8):
        add(_business_day(date(year, month, 4)), "Expense", "", "Maritime Mutual Insurance", "Premium, half a year",
            [("Insurance Expense", Decimal("2148.00")), ("RBC Chequing", Decimal("-2148.00"))])
    add(_business_day(date(year, 6, 4)), "Expense", "", "Harbour Law Office", "Lease review",
        [("Legal & Professional Fees", Decimal("1850.00")), ("RBC Chequing", Decimal("-1850.00"))])
    balance = Decimal("96000.00")
    for month in range(1, 13):
        interest = _round_cents(balance * BLUENOSE_LOAN_RATE / 12)
        add(_business_day(date(year, month, 28)), "Expense", "", "RBC", "Term loan payment",
            [("Bank Loan", BLUENOSE_LOAN_PRINCIPAL), ("Interest Expense", interest),
             ("RBC Chequing", -(BLUENOSE_LOAN_PRINCIPAL + interest))])
        balance -= BLUENOSE_LOAN_PRINCIPAL
    # the tax collected less the tax paid on stock, each quarter, is sent in the month after it; December's is not yet
    owing = {1: Decimal("9150.00")}
    for q in (1, 2, 3):
        got = sum(_round_cents(Decimal(net) * BLUENOSE_HST) for month, _, _, _, net in DEMO_BLUENOSE_SALES
                  if (month - 1) // 3 == q - 1)
        spent = sum(_round_cents(Decimal(net) * BLUENOSE_HST) for month, _, _, _, net in DEMO_BLUENOSE_BILLS
                    if (month - 1) // 3 == q - 1)
        owing[3 * q + 1] = got - spent
    for month, amount in owing.items():
        add(_business_day(date(year, month, 30 if month != 1 else 31)), "Payment", "", "Receiver General",
            "GST/HST for the quarter", [("GST/HST Payable", amount), ("RBC Chequing", -amount)])
    add(_business_day(date(year, 3, 17)), "Deposit", "", "Brian Chiasson", "Advance from the shareholder",
        [("RBC Chequing", Decimal("25000.00")), ("Due to Shareholder", Decimal("-25000.00"))])
    add(_business_day(date(year, 8, 12)), "Expense", "", "Brian Chiasson", "Repayment to the shareholder",
        [("Due to Shareholder", Decimal("7500.00")), ("RBC Chequing", Decimal("-7500.00"))])
    add(_business_day(date(year, 12, 12)), "Expense", "", "Brian Chiasson", "Dividend",
        [("Dividends", Decimal("15000.00")), ("RBC Chequing", Decimal("-15000.00"))])
    return sorted(t, key=lambda e: (e[0], e[1], e[2], e[4]))

# The record types the audit's demo works on (their names in one place)
DEMO_RISK, DEMO_CONFIRMATION = "AuditRisk", "BalanceConfirmation"
APPROVE_PROCEDURE_MEANING = "I reviewed this audit procedure and approve it for the library"
RELEASE_CONFIRMATION_MEANING = "I approve sending this confirmation"
PAPER_REVIEWED_MEANING = "I reviewed this working paper"


def _paper_reviewed(hub, ref, conclusion):
    """A working paper its preparer sends for review, and the reviewer (someone else) signs reviewed."""
    wp = _read(hub, ref)
    hub.move_record(hub.member(wp["preparer"]), ref, "review", {"conclusion": conclusion})
    _agents_work(hub)
    hub.move_record(hub.member(wp["reviewer"]), ref, "reviewed", signature=PAPER_REVIEWED_MEANING)
    _agents_work(hub)


def _paper_of(hub, fref, code):
    got = [w for w in hub.records.search("WorkingPaper", limit=None) if _ref(w.get("file")) == fref
           and w.get("ref") == code]
    return (f"WorkingPaper/{got[0]['id']}", got[0]) if got else (None, None)


def demo_audit(hub):
    """Bluenose Marine Supply's last year, audited (CAS) for its lender: its books are kept in QuickBooks Online, and
    Colleen (bookkeeper) imported its chart, the trial balance of the year-end before and the year's journal, each
    signed. Anne (partner) wrote an adjusting entry after the year end, and Rob (manager) approved it. Sophie (admin)
    made the engagement, Anne its engagement partner, Priya (senior) on the team, and Nicole (a second partner, off
    the team) its quality reviewer; each declared their independence, Anne accepted it and Brian signed the letter on
    the portal. The assurance agent drafted the understanding memo and the memo on internal control; Rob and Nicole
    approved the library's procedures the plan links, Priya answered each risk with them, and the plan papers were
    reviewed. Rob planned materiality at five per cent of income before taxes, and moved the file to the work; Colleen
    made the year's trial balance and Rob made it final. The file took the year: code made the sample for each
    procedure that selects one, the paper of journal entries it picked out, and the requests to confirm the bank and
    the loan. The bank's was named, approved and released, signed by Rob, and sent through the outbox; the lender's
    waits for Rob's release. Priya tested the revenue sample and one item differed: the misstatement is open, and the
    paper waits for its review. The reply and the rest of the work wait for people."""
    year = hub.engine.now().year - 1
    name = DEMO_BLUENOSE
    cref = DEMO_CLIENTS[name]
    sophie, anne, rob, priya, colleen, nicole, portal = (hub.member(m) for m in (
        "sophie", "anne", "rob", "priya", "colleen", "nicole", "client-portal"))

    # the books, kept in QuickBooks Online: their chart, the year-end before and the year's journal imported
    eng = hub.create_record(sophie, "Engagement", {"client": cref, "client_name": name, "service": "bookkeeping",
                                                   "year": year + 1, "fee": 2400, "status": "acceptance",
                                                   "books_kept": "quickbooks-online"})
    eref = f"Engagement/{eng['id']}"
    hub.move_record(anne, eref, "drafting", {"acceptance_note": "Year-end review of the books they keep in "
                                             "QuickBooks Online, which the audit reads; no conflicts."},
                    signature=ACCEPT_MEANING)
    _agents_work(hub)
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    before = date(year - 1, 12, 31)
    files = [(f"{name[:-1]}_Account List.csv", DEMO_BLUENOSE_CHART.encode()),
             (f"{name[:-1]}_Trial Balance_{before:%Y-%m-%d}.csv", qbo_trial_balance(name, before, bluenose_opening())),
             (f"{name[:-1]}_Journal_{year}.csv", qbo_journal(name, f"January 1-December 31, {year}",
                                                             bluenose_journal_entries(year)))]
    for fname, data in files:
        f = hub.add_file(colleen, "BooksImport", data, fname, "text/csv")
        ref = "BooksImport/" + hub.create_record(colleen, "BooksImport", {
            "client": cref, "file": f, "status": "received"})["id"]
        _agents_work(hub)
        hub.move_record(colleen, ref, "importing", signature=BOOKS_IMPORT_MEANING)
        _agents_work(hub)

    # after the year end Anne wrote an adjusting entry (stock written down); Rob, who did not write it, approved it
    accounts = {a.get("name"): f"Account/{a['id']}" for a in _client_records(hub, cref, "Account")}
    adj = "JournalEntry/" + hub.create_record(anne, "JournalEntry", {
        "client": cref, "date": f"{year}-12-31", "kind": "adjusting", "source": "hand", "status": "draft",
        "description": "Write down slow-moving stock to what it will sell for (the year-end count)",
        "lines": [{"account": accounts["Cost of Goods Sold"], "debit": Decimal("3000.00")},
                  {"account": accounts["Inventory Asset"], "credit": Decimal("3000.00")}]})["id"]
    _agents_work(hub)
    hub.move_record(rob, adj, "posted", signature="I approve this entry")
    _agents_work(hub)

    # the audit engagement: its team and quality reviewer declare, Anne accepts it, the client signs, the file opens
    eref = "Engagement/" + hub.create_record(sophie, "Engagement", {
        "client": cref, "client_name": name, "service": "audit", "year": year, "status": "acceptance",
        "fee": 14500, "engagement_partner": "anne", "team": ["anne", "priya"], "quality_reviewer": "nicole",
        "basis": "aspe", "intended_use": "Its lender, which asks for audited statements under the term loan"})["id"]
    hub.move_record(anne, eref, "independence")
    _agents_work(hub)
    for d in _client_records(hub, cref, "Independence"):
        if _ref(d.get("engagement")) == eref:
            hub.move_record(hub.member(d["member"]), f"Independence/{d['id']}", "declared",
                            signature="I declare that I am independent of this client")
    hub.move_record(anne, eref, "drafting", {"acceptance_note": "An audit for the lender. We review their books but "
                                             "do not keep them; the team and the quality reviewer declared their "
                                             "independence."}, signature=ACCEPT_MEANING)
    _agents_work(hub)
    hub.engine.start(portal, "client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
    _agents_work(hub)
    fref = _ref(_read(hub, eref).get("work"))

    # planning: the library's procedures approved, each risk answered, the papers reviewed
    code = {p["code"]: f"AuditProcedure/{p['id']}" for p in hub.records.search("AuditProcedure", limit=None)}
    for who, codes in ((rob, ("REV-1", "CASH-1", "DEBT-1", "INV-1", "EXP-1")), (nicole, ("JE-1", "MGT-1"))):
        for c in codes:
            hub.move_record(who, code[c], "approved", signature=APPROVE_PROCEDURE_MEANING)
    risks = {r.get("presumed"): f"{DEMO_RISK}/{r['id']}" for r in hub.records.search(DEMO_RISK, limit=None)
             if _ref(r.get("file")) == fref and r.get("presumed")}
    hub.move_record(priya, risks["revenue"], "responded", {
        "response": "Vouch every sale to its invoice and the cash received, and test cut-off at the year end.",
        "procedures": [code["REV-1"]]})
    hub.move_record(priya, risks["override"], "responded", {
        "response": "Test the journal entries code picks out, and review estimates and unusual transactions for bias.",
        "procedures": [code["JE-1"], code["MGT-1"]]})
    _agents_work(hub)
    for area, assertions, text, inherent, response, proc in [
            ("cash", ["existence"], "The bank balance is overstated.", "moderate",
             "Confirm the balance with the bank.", "CASH-1"),
            ("debt", ["existence", "presentation"], "The term loan and its covenants are not as the lender has them.",
             "moderate", "Confirm the loan with the lender, and test the covenants.", "DEBT-1"),
            ("inventory", ["existence", "valuation"], "Stock is overstated: slow-moving items are carried at cost.",
             "high", "Attend the count, and test the costing and the write-down.", "INV-1"),
            ("expenses", ["occurrence", "accuracy"], "Expenses are recorded that are not the business's.", "low",
             "Vouch a sample of expenses to invoices.", "EXP-1")]:
        r = hub.create_record(priya, DEMO_RISK, {"file": fref, "area": area, "assertions": assertions,
                                                 "description": text, "inherent": inherent, "status": "identified"})
        hub.move_record(priya, f"{DEMO_RISK}/{r['id']}", "responded", {"response": response,
                                                                      "procedures": [code[proc]]})
    _agents_work(hub)
    for paper, words in (("A-1", "Understood: an audit of the year on ASPE, for the lender under its term loan."),
                         ("A-2", "Read their controls over sales, stock and payroll: those over journal entries and "
                                 "the stock count are weak."),
                         ("A-3", "The plan lists each risk and the procedures we answer it with.")):
        _paper_reviewed(hub, _paper_of(hub, fref, paper)[0], words)
    hub.update_record(rob, fref, {**_read(hub, fref), "materiality_benchmark": "pre-tax-income",
                                  "materiality_percent": Decimal("5")})
    hub.move_record(rob, fref, "fieldwork")
    _agents_work(hub)

    # the year's trial balance, made from the books imported, and final: the file takes it
    tb = "TrialBalance/" + hub.create_record(colleen, "TrialBalance", {
        "client": cref, "as_of": f"{year}-12-31", "year_from": f"{year}-01-01", "status": "adjusting"})["id"]
    _agents_work(hub)
    hub.move_record(colleen, tb, "taking")
    _agents_work(hub)
    hub.move_record(rob, tb, "final", signature="I reviewed the year's trial balance and make it final")
    _agents_work(hub)

    # the requests to confirm: the bank's named and approved by Priya, and released signed by Rob; the lender's waits
    bank = loan = None
    for c in hub.records.search(DEMO_CONFIRMATION, limit=None):
        if _ref(c.get("file")) == fref:  # the shareholder's loan has a request drafted too: the team will see to it
            ref = f"{DEMO_CONFIRMATION}/{c['id']}"
            if c.get("kind") == "bank":
                bank = ref
            elif "Bank Loan" in str(c.get("account")):
                loan = ref
    hub.move_record(priya, bank, "approval", {"send_how": "email", "email": "confirmations@rbc.example"})
    hub.move_record(priya, loan, "approval", {"send_how": "paper"})
    _agents_work(hub)
    hub.move_record(rob, bank, "sent", signature=RELEASE_CONFIRMATION_MEANING)
    _agents_work(hub)

    # Priya tested each sale: one differs (two units were back-ordered and shipped in January): a misstatement
    rev, paper = _paper_of(hub, fref, "E-REV-1")
    rows = []
    for i, row in enumerate(paper["sample"]):
        if i == 0:
            amount = _dec(row["amount"])
            rows.append({**row, "result": "differs", "difference": (amount / 50).quantize(Decimal("0.01")),
                         "comment": "Two of the units invoiced were back-ordered and shipped in January: the sale is "
                                    "overstated by their price."})
        else:
            rows.append({**row, "result": "agrees"})
    hub.update_record(priya, rev, {**_read(hub, rev), "sample": rows})
    hub.move_record(priya, rev, "review", {"conclusion": "One exception: a part of the first invoice was not shipped "
                                                         "in the year."})
    _agents_work(hub)
    return {"engagement_file": fref, "trial_balance": tb}


DEMO_STEPS = [demo_foundation, demo_t1, demo_books, demo_books_import, demo_assurance, demo_reports, demo_review,
              demo_audit]


def demo(hub):
    for step in DEMO_STEPS:
        step(hub)
