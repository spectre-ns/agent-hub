"""The demo's audit: Bluenose Marine Supply's last year, audited for its lender, in fieldwork. Its books are an imported
general ledger (kept in QuickBooks Online); the file has its risks, its papers, a confirmation sent, one misstatement
open, and the journal entries code picked out for testing."""

from decimal import Decimal

from conftest import snapshot_hub

PACK = "accounting-office"
D = Decimal


def _demo(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("accounting_office_demo", PACK, lambda h: h.install(PACK, demo=True))


def test_the_demo_audits_bluenose_marine_supply_and_leaves_the_audit_in_fieldwork(monkeypatch):
    hub = _demo(monkeypatch)
    ref = hub.pack.module._ref
    year = hub.engine.now().year - 1
    cref = next(f"Business/{b['id']}" for b in hub.records.search("Business", limit=None)
                if b["name"] == "Bluenose Marine Supply Ltd.")
    client = hub.pack.module._read(hub, cref)
    assert (client["business_type"], client["fiscal_year_end"]) == ("ccpc", "12-31")
    assert {"bookkeeping", "t2", "audit"} <= set(client["services"])

    # its books: the chart, the year-end before and the year's journal imported (nothing waiting)
    imports = sorted(hub.records.search("BooksImport", subject=cref, limit=None), key=lambda r: r["meta"]["key"])
    assert [(r["report"], r["status"]) for r in imports] == [
        ("chart", "imported"), ("trial-balance", "imported"), ("journal", "imported")]
    assert len(hub.records.search("Account", subject=cref, limit=None)) == 21
    entries = hub.records.search("JournalEntry", subject=cref, limit=None)
    assert {e["status"] for e in entries} == {"posted"}
    assert 60 <= len([e for e in entries if e["source"] == "import" and e["date"] >= f"{year}-01-01"]) <= 90
    (adjusting,) = [e for e in entries if e["kind"] == "adjusting"]
    assert (adjusting["source"], adjusting["approved_by"], adjusting["date"][:10]) == ("hand", "rob", f"{year}-12-31")
    assert hub.pack.module.lib.audit.posters_of(hub, [adjusting]) == {adjusting["id"]: "anne"}

    # the engagement: Anne's, Priya on the team, Nicole off it to review its quality; all declared, the letter signed
    (eng,) = [e for e in hub.records.search("Engagement", subject=cref, limit=None) if e["service"] == "audit"]
    assert (eng["status"], eng["year"], eng["engagement_partner"], eng["quality_reviewer"], eng["basis"]) == (
        "active", year, "anne", "nicole", "aspe")
    assert {(d["member"], d["status"]) for d in hub.records.search("Independence", subject=cref, limit=None)
            if ref(d["engagement"]) == f"Engagement/{eng['id']}"} == {
        ("anne", "declared"), ("priya", "declared"), ("nicole", "declared")}
    (efile,) = [f for f in hub.records.search("EngagementFile", subject=cref, limit=None) if f["kind"] == "audit"]
    fref = f"EngagementFile/{efile['id']}"
    assert (efile["status"], efile["year_end"], efile["materiality_benchmark"], efile["materiality_percent"]) == (
        "fieldwork", f"{year}-12-31", "pre-tax-income", D("5"))
    assert efile["materiality"] > 0 and efile["performance_materiality"] < efile["materiality"]
    tb = hub.pack.module._read(hub, ref(efile["trial_balance"]))
    assert (tb["status"], tb["approved_by"], tb["as_of"]) == ("final", "rob", f"{year}-12-31")

    # the plan: the procedures approved in the library, each risk answered, its three papers reviewed
    approved = {p["code"] for p in hub.records.search("AuditProcedure", limit=None) if p["status"] == "approved"}
    assert {"REV-1", "CASH-1", "DEBT-1", "INV-1", "EXP-1", "JE-1", "MGT-1"} <= approved
    risks = [r for r in hub.records.search("AuditRisk", limit=None) if ref(r["file"]) == fref]
    assert {r["area"] for r in risks} >= {"revenue", "statements", "cash", "debt", "inventory", "expenses"}
    assert {r["status"] for r in risks} == {"responded"} and all(r["procedures"] for r in risks)
    papers = {w["ref"]: w for w in hub.records.search("WorkingPaper", subject=cref, limit=None)
              if ref(w["file"]) == fref}
    assert {"A-1", "A-2", "A-3"} <= set(papers) and all(papers[k]["status"] == "reviewed"
                                                         for k in ("A-1", "A-2", "A-3"))
    for prefix in ("B-", "C-", "E-", "F-"):
        assert any(k.startswith(prefix) for k in papers), prefix
    assert {"E-REV-1", "E-CASH-1", "E-DEBT-1", "E-INV-1", "E-EXP-1", "E-MGT-1", "F-1"} <= set(papers)

    # the journal entries code picked out for testing: a weekend, round thousands, a seldom-used account, and the
    # entry posted by hand after the year end
    je = papers["F-1"]
    assert (je["kind"], je["sample_method"], je["status"]) == ("journal-entries", "criteria", "preparing")
    why = [set(r["why"].split("; ")) for r in je["sample"]]
    items = {r["item"]: set(r["why"].split("; ")) for r in je["sample"]}
    assert any("Weekend" in w for w in why) and any("Round amount" in w for w in why)
    assert any(any(x.startswith("Unusual account") for x in w) for w in why)
    adjusting_flags = [w for k, w in items.items() if "Write down slow-moving stock" in k]
    assert len(adjusting_flags) == 1 and {"Posted after the year end", "Round amount"} <= adjusting_flags[0]
    assert any(x.startswith("Unusual poster: anne") for x in adjusting_flags[0])
    assert any(x.startswith("Unusual account: ") and "Legal" in x for w in why for x in w)
    weekend = [k for k, w in items.items() if "Weekend" in w]
    assert len(weekend) == 2 and any("Peggy's Cove" in k for k in weekend)  # a Saturday cheque, a Sunday payment
    # a sample made for revenue: every sale is larger than its interval, so each is tested
    rev = papers["E-REV-1"]
    assert (rev["kind"], rev["sample_method"]) == ("sample", "mus") and len(rev["sample"]) == 12
    assert rev["status"] == "review" and sum(1 for r in rev["sample"] if r["result"] == "differs") == 1

    # the bank's confirmation was named, released by Rob and sent through the outbox; the lender's waits for its release
    confs = {(c["kind"], c.get("account")): (f"BalanceConfirmation/{c['id']}", c)
             for c in hub.records.search("BalanceConfirmation", limit=None) if ref(c["file"]) == fref}
    bank_ref, bank = next(v for k, v in confs.items() if k[0] == "bank")
    assert (bank["status"], bank["approved_by"], bank["prepared_by"]) == ("sent", "rob", "priya")
    out = [m for m in hub.db.outbox.find({}) if m["recipient"] == bank_ref]
    assert len(out) == 1 and out[0]["channel"] == "email" and out[0]["address"] == "confirmations@rbc.example"
    loan_ref, loan = next(v for k, v in confs.items() if k[0] == "loan" and "Bank Loan" in k[1])
    assert loan["status"] == "approval" and not [m for m in hub.db.outbox.find({}) if m["recipient"] == loan_ref]
    assert [c["status"] for k, (_, c) in confs.items() if "Shareholder" in str(k[1])] == ["draft"]

    # one misstatement, found in the revenue sample, open: the total is under materiality
    (m,) = [m for m in hub.records.search("Misstatement", limit=None) if ref(m["file"]) == fref]
    assert (m["status"], m["kind"], m["effect"], m["area"], m["item"]) == ("open", "factual", "overstated", "revenue",
                                                                          "E-REV-1#1")
    assert efile["trivial"] < m["amount"] < efile["performance_materiality"]

    # nothing was signed by an agent, and the track holds
    for ev in hub.db.events.find({"action": "record.signed"}):
        assert hub.member(ev["actor"])["kind"] == "person"
    assert hub.track.verify()["ok"]
