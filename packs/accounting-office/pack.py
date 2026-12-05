"""Tidewater Chartered Professional Accountants: the demo. The firm, its people and its clients are fictional.

The trade (T1, bookkeeping, T2, GST/HST, payroll, assurance) is the accounting module's: this file only makes the demo
records of one fictional firm with it (a firm's own clients, slips and statements), by reaching the module's code (its
helpers, ``lib.ledger``) as the hub loaded it.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# the demo is for the practice's own modules: crm's, written for any practice, is not run beside it
DEMO_REPLACES = ["crm"]

# what the demo takes of the accounting module's code, by the names it has there
FROM_MODULE = ("FILE_MEANING", "REVIEW_MEANING", "_as_day", "_client_records", "_dec", "_due_dates", "_read", "_ref",
               "estimate", "seed_rates", "tax_rates", "slip_pdf", "blurred_photo")


def _bind(hub) -> None:
    """The accounting module's helpers, under the names this demo uses, and its ``lib`` (``lib.ledger``)."""
    code = next(m.module for m in hub.pack.modules if m.id == "accounting")
    globals().update({name: getattr(code, name) for name in FROM_MODULE}, lib=code.lib)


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
            "services": ["t1"], "responsible": "anne", "active": True, **extra})
        DEMO_CLIENTS[name] = f"Individual/{rec['id']}"
    for name, year_end, email, services in DEMO_BUSINESSES:
        n += 1
        rec = hub.create_record(IMPORTER, "Business", {
            "name": name, "email": email,
            "business_type": "ccpc", "fiscal_year_end": year_end, "services": services,
            "phone": f"902-555-{140 + n:04d}", "address": f"{100 + n} Hollis Street, Halifax NS",
            "responsible": "anne", "active": True})
        DEMO_CLIENTS[name] = f"Business/{rec['id']}"
    for who, of, kind, pct in DEMO_OWNERS:
        hub.create_record(IMPORTER, "Relationship", {"client": DEMO_CLIENTS[who], "other": DEMO_CLIENTS[of],
                                                     "kind": kind, **({"percent": pct} if pct else {})})


# ---- T1: last year filed and assessed; this year in every state the T1 goes through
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
            hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": answer})
            _agents_work(hub)
        return None
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    hub.engine.start(hub.member("client-portal"), "accounting-t1-questions", record=_ref((_read(hub, ref) or {}).get("client")),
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
    hub.engine.start(hub.member("client-portal"), "accounting-client-sign", record=_ref((_read(hub, ref) or {}).get("client")),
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
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    hub.engine.start(portal, "accounting-client-sign", record=cref, inputs={"about": eref, "answer": "approve"})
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
    _bind(hub)
    for step in DEMO_STEPS:
        step(hub)
