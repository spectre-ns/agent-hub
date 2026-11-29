"""Inventory at its three levels: purchasing, receiving and inspection, and nonconformance.

A corner store (basic) and a small clinic (tracked) list their suppliers and place orders as written: nothing asks
for a supplier's approval, an order's approval, an inspection or a nonconformance unless the practice's own policy
turns it on. Under the regulated level (ISO 13485 7.4, 7.5, 8.2.6, 8.3) quality approves each supplier for a scope,
the parts listed and a date; an order is approved by someone other than its author before it is placed; and so on.
A one-person shop is never stopped by a second-person rule: its policy's sign-off says ``self`` and the same person
signs."""

from datetime import datetime, timedelta

import pytest

from conftest import M, item_for, snapshot_onto
from practicehub.hub import Denied, Invalid
from test_rules import _inv, _part, _policy, _run, _sign


def install(hub, name, by="rana"):
    hub.approve_module_code(M(hub, "dr-amara" if by != "dr-amara" else "rana"), name)
    return hub.install_module(M(hub, by), name)


@pytest.fixture
def shop(hub):
    """The demo practice with inventory alone and its demo data (a supplier listed, its sources of gloves and gauze,
    an order written), under the module's own basic policy."""
    def build(h):
        install(h, "inventory")
        for m in h.pack.modules:
            m.module.demo(h)
    snapshot_onto(hub, "levels:shop", build, modules=["inventory"])
    return hub


def _today(hub):
    return _inv(hub)._today(hub)


def _days(hub, n):
    return (datetime.fromisoformat(_today(hub)) + timedelta(days=n)).date().isoformat()


def _runs(hub, wid, ref, status=None):
    q = {"workflow_id": wid, "record": ref, **({"status": status} if status else {})}
    return sorted(hub.db.runs.find(q), key=lambda r: r["created_at"])


def _step(hub, run, sid):
    return hub.engine.run(run["id"])["steps"][sid]["state"]


def _read(hub, ref):
    return hub.records.read(*ref.split("/", 1))


def _pref(hub, code):
    return f"Part/{_part(hub, code)['id']}"


def _supplier(hub, who, name="Harbour Surgical", until=365, scope="Sterile dressings", codes=("GZ-10",), propose=True):
    """A supplier written by ``who`` with a source for each part code, proposed for approval when ``propose``."""
    s = hub.create_record(who, "Supplier", {"name": name, "scope": scope,
                                            **({"approved_until": _days(hub, until)} if until is not None else {})})
    ref = f"Supplier/{s['id']}"
    for i, code in enumerate(codes):
        hub.create_record(who, "SupplierPart", {"part": _pref(hub, code), "supplier": ref,
                                                "supplier_code": f"{name[:3].upper()}-{i + 1}"})
    if propose:
        hub.update_record(who, ref, {"status": "proposed"})
    return ref


def _approved(hub, writer, signer, **more):
    """A supplier written and proposed by ``writer`` and approved by ``signer``."""
    ref = _supplier(hub, writer, **more)
    step = "approve-own" if signer is writer else "approve"
    got = _sign(hub, signer, ref, "inventory-supplier", step, "approve")
    assert got["status"] == "approved", got.get("return_reason")
    return ref


def _order(hub, who, sup, lines=(("GZ-10", 20, "1.25"),), submit=True, **more):
    """A purchase order written by ``who`` from ``sup`` (part code, quantity, unit price per line), submitted."""
    po = hub.create_record(who, "PurchaseOrder", {"supplier": sup, **more, "lines": [
        {"part": _pref(hub, code), "quantity": q, **({"unit_price": p} if p is not None else {})}
        for code, q, p in lines]})
    ref = f"PurchaseOrder/{po['id']}"
    if submit:
        hub.update_record(who, ref, {"status": "in-approval"})
    return ref


def _place(hub, who, ref, reference="SO-1"):
    i = item_for(hub, _run(hub, ref, "inventory-purchase"), "place")
    hub.engine.claim(who, i)
    hub.engine.complete(who, i, {"supplier_reference": reference})
    return _read(hub, ref)


# ------------------------------------------------------------------------------------------- purchasing
def test_at_basic_a_supplier_is_only_listed_and_an_order_is_placed_as_written(shop):
    hub, rana = shop, M(shop, "rana")
    assert _inv(hub).policy_in_force(hub)["level"] == "basic"
    demo = next(s for s in hub.records.search("Supplier", limit=None) if s["name"] == "Northline Medical Supply")
    sref = f"Supplier/{demo['id']}"
    assert demo["status"] == "listed" and not _runs(hub, "inventory-supplier", sref)   # nothing approves it
    sources = [r for r in hub.records.search("SupplierPart", limit=None) if r["supplier"] == sref]
    assert sorted(_read(hub, r["part"])["code"] for r in sources) == ["GL-M", "GZ-10"]
    draft = next(iter(hub.records.search("PurchaseOrder", limit=None)))
    assert draft["status"] == "draft" and _runs(hub, "inventory-purchase", f"PurchaseOrder/{draft['id']}", "running")

    ref = _order(hub, rana, sref, lines=(("GZ-10", 20, "1.25"), ("GL-M", 3, None)))   # no requirements: none asked
    po = _read(hub, ref)
    assert po["status"] == "approved" and po["return_reason"] == ""   # checked, and no approval asked for
    assert (po["supplier_name"], po["open_lines"], str(po["total"])) == ("Northline Medical Supply", 2, "25.00")
    assert [str(r["received"]) for r in po["lines"]] == ["0.000", "0.000"]
    run = _run(hub, ref, "inventory-purchase")
    assert _step(hub, run, "approve") == "skipped" and _step(hub, run, "approve-own") == "skipped"
    with pytest.raises(Denied):   # its workflow places it, nobody by hand
        hub.update_record(rana, ref, {"status": "placed"})
    po = _place(hub, rana, ref, "NL-88812")
    assert (po["status"], po["ordered"], po["supplier_reference"]) == ("placed", _today(hub), "NL-88812")
    hub.update_record(rana, ref, {"status": "closed-short", "close_reason": "The gloves were discontinued."})
    assert _read(hub, ref)["status"] == "closed-short"
    assert hub.engine.run(run["id"])["status"] == "completed" and _step(hub, run, "close-short--to") == "done"
    # a supplier suspended is never ordered from, at any level
    hub.update_record(rana, sref, {"status": "suspended", "suspend_reason": "Shipped the wrong lot twice."})
    refused = _read(hub, _order(hub, rana, sref))
    assert refused["status"] == "draft" and "Northline Medical Supply is suspended" in refused["return_reason"]


def test_at_regulated_quality_approves_a_supplier_for_its_scope_parts_and_date_never_its_writer(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    with pytest.raises(Invalid):   # proposed, it says until when
        _supplier(hub, rana, name="No Date", until=None)
    late = _supplier(hub, rana, name="Past Date", until=-1)
    got = _read(hub, late)
    assert got["status"] == "listed" and "which has passed" in got["return_reason"]   # back with its writer
    ref = _supplier(hub, rana, codes=("GZ-10", "PAD-5"))
    sup = _read(hub, ref)
    assert sup["status"] == "proposed"
    assert [(_read(hub, r["part"])["code"], r["supplier_code"]) for r in sup["approved_parts"]] == \
        [("GZ-10", "HAR-1"), ("PAD-5", "HAR-2")]
    run = _run(hub, ref, "inventory-supplier")
    assert _step(hub, run, "approve-own") == "skipped"
    i = item_for(hub, run, "approve")
    assert hub.engine.item(i)["role"] == "stock-quality"
    with pytest.raises(Denied):   # whoever wrote it does not approve it
        hub.engine.claim(rana, i)
    with pytest.raises(Denied):   # nor does anyone by hand
        hub.update_record(amara, ref, {"status": "approved"})
    hub.engine.claim(amara, i)
    hub.engine.decide(amara, i, "approve")
    sup = _read(hub, ref)
    assert (sup["status"], sup["approved_on"]) == ("approved", _today(hub))
    assert [s["meaning"] for s in hub.signatures(amara, ref)] == \
        ["I approve this supplier for the scope and parts listed, until the date given"]
    # sent back: listed again with the reason, and proposed again the next run walks it
    other = _supplier(hub, rana, name="Bay Medical")
    got = _sign(hub, amara, other, "inventory-supplier", "approve", "send-back", "No quality agreement attached")
    assert (got["status"], got["return_reason"]) == ("listed", "No quality agreement attached")
    hub.update_record(rana, other, {"status": "proposed"})
    assert len(_runs(hub, "inventory-supplier", other)) == 2 and _read(hub, other)["status"] == "proposed"


def test_at_regulated_an_order_goes_only_to_an_approved_supplier_in_date_and_another_person_approves_it(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    listed = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None))
    got = _read(hub, _order(hub, rana, listed, requirements="CoC with each lot"))
    assert got["status"] == "draft" and "is not an approved supplier" in got["return_reason"]
    sup = _approved(hub, rana, amara)
    got = _read(hub, _order(hub, rana, sup, lines=(("GL-M", 2, "8"),), requirements="CoC with each lot"))
    assert "is not approved to supply GL-M" in got["return_reason"]   # approved for its parts only
    got = _read(hub, _order(hub, rana, sup))
    assert "purchasing requirements" in got["return_reason"]   # what the supplier must meet is written
    ref = _order(hub, rana, sup, requirements="Certificate of conformance with each lot; sterile, in date.")
    po = _read(hub, ref)
    assert (po["status"], po["return_reason"], po["open_lines"]) == ("in-approval", "", 1)
    run = _run(hub, ref, "inventory-purchase")
    i = item_for(hub, run, "approve")
    assert hub.engine.item(i)["role"] == "inventory-manager" and _step(hub, run, "approve-own") == "skipped"
    with pytest.raises(Denied):   # never by its author
        hub.engine.claim(rana, i)
    with pytest.raises(Invalid):   # its lines are frozen while it is approved
        hub.update_record(rana, ref, {"requirements": "Anything"})
    _sign(hub, amara, ref, "inventory-purchase", "approve", "send-back", "Order 30: the clinic is busier in winter")
    po = _read(hub, ref)
    assert (po["status"], po["return_reason"]) == ("draft", "Order 30: the clinic is busier in winter")
    assert hub.engine.run(run["id"])["status"] == "completed"
    hub.update_record(rana, ref, {"lines": [{"part": _pref(hub, "GZ-10"), "quantity": 30, "unit_price": "1.25"}]})
    hub.update_record(rana, ref, {"status": "in-approval"})
    _sign(hub, amara, ref, "inventory-purchase", "approve", "approve")
    po = _place(hub, rana, ref)
    assert (po["status"], str(po["total"])) == ("placed", "37.50")
    # approved, but its supplier suspended before it was placed: it goes back, never to the supplier
    late = _order(hub, rana, sup, requirements="CoC")
    _sign(hub, amara, late, "inventory-purchase", "approve", "approve")
    hub.update_record(amara, sup, {"status": "suspended", "suspend_reason": "Recall of lot HS-1"})
    got = _place(hub, rana, late)
    assert got["status"] == "draft" and "Harbour Surgical is suspended" in got["return_reason"]
    assert not got.get("ordered")


def test_a_supplier_is_reviewed_before_its_approval_lapses_and_renewed_or_suspended(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    keep = _approved(hub, rana, amara, until=30)
    drop = _approved(hub, rana, amara, name="Bay Medical", until=50)
    far = _approved(hub, rana, amara, name="Far Off", until=200)
    until = _read(hub, keep)["approved_until"]
    now = hub.engine.now()
    hub.engine._now = now.replace(hour=7, minute=30)
    try:
        hub.engine.tick(hub.engine._now)
        assert not _runs(hub, "inventory-supplier-review", far)   # not due yet
        run = _runs(hub, "inventory-supplier-review", keep, "running")[0]
        assert _read(hub, keep)["review_asked"] == until
        i = item_for(hub, run, "evaluate")
        assert hub.engine.item(i)["role"] == "purchaser"
        hub.engine.claim(rana, i)
        hub.engine.complete(rana, i, {"evaluation": "Every delivery on time; nothing rejected."})
        assert _read(hub, keep)["evaluation"] == "Every delivery on time; nothing rejected."
        g = item_for(hub, run, "renew")
        with pytest.raises(Denied):   # whoever evaluated it does not renew it
            hub.engine.claim(rana, g)
        hub.engine.claim(amara, g)
        hub.engine.decide(amara, g, "renew")
        got = _read(hub, keep)
        assert (got["status"], got["approved_until"]) == ("approved", f"{int(until[:4]) + 1}{until[4:]}")
        assert hub.engine.run(run["id"])["status"] == "completed"
        assert _read(hub, keep)["status"] == "approved" and not _runs(hub, "inventory-supplier", keep, "running")

        other = _runs(hub, "inventory-supplier-review", drop, "running")[0]
        i = item_for(hub, other, "evaluate")
        hub.engine.claim(amara, i)
        hub.engine.complete(amara, i, {"evaluation": "Two lots short; no certificate this year."})
        _board = item_for(hub, other, "renew")
        hub.engine.claim(rana, _board)
        hub.engine.decide(rana, _board, "suspend", "Certificate lapsed.")
        got = _read(hub, drop)
        assert got["status"] == "suspended" and got["suspend_reason"].startswith("Not renewed at its periodic review.")
        assert "Certificate lapsed." in got["suspend_reason"]

        hub.engine._now = hub.engine._now + timedelta(days=1)
        hub.engine.tick(hub.engine._now)   # each approval is reviewed once
        assert len(_runs(hub, "inventory-supplier-review", keep)) == 1
        assert len(_runs(hub, "inventory-supplier-review", drop)) == 1
    finally:
        hub.engine._now = None


def test_an_order_from_a_supplier_whose_approval_lapsed_is_refused(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    sup = _approved(hub, rana, amara, until=10)
    hub.engine._now = hub.engine.now() + timedelta(days=11)
    try:
        got = _read(hub, _order(hub, rana, sup, requirements="CoC"))
        assert got["status"] == "draft" and "approval lapsed on" in got["return_reason"]
    finally:
        hub.engine._now = None
    # revised (listed again to change it): still bought from as it was last approved, until that lapses
    hub.update_record(amara, sup, {"status": "listed"})
    assert _inv(hub).supplier_in_use(hub, _read(hub, sup))["status"] == "approved"
    got = _read(hub, _order(hub, rana, sup, requirements="CoC"))
    assert got["status"] == "in-approval"


def test_a_one_person_shop_approves_its_own_supplier_and_its_own_order(shop):
    hub, rana = shop, M(shop, "rana")
    pol = _policy(hub, rana, "tracked", signoff="self", approved_suppliers_only=True, po_required=True)
    assert pol["status"] == "in-force"
    sup = _approved(hub, rana, rana)   # approve-own: the one person signs
    ref = _order(hub, rana, sup, requirements="CoC with each lot")
    run = _run(hub, ref, "inventory-purchase")
    assert _step(hub, run, "approve") == "skipped"
    _sign(hub, rana, ref, "inventory-purchase", "approve-own", "approve")
    assert _place(hub, rana, ref)["status"] == "placed"


def test_at_tracked_an_order_needs_no_approval_and_any_listed_supplier_will_do(shop):
    hub, rana = shop, M(shop, "rana")
    _policy(hub, rana, "tracked")
    sup = _supplier(hub, rana, propose=False)
    ref = _order(hub, rana, sup, lines=(("GL-M", 1, "9"),))   # not one of its sources, and no requirements
    assert _read(hub, ref)["status"] == "approved"
    assert _place(hub, rana, ref)["status"] == "placed"


def test_the_purchasing_view_shows_orders_suppliers_and_the_work_waiting(shop):
    from practicehub import views
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    sup = _approved(hub, rana, amara)
    ref = _order(hub, rana, sup, requirements="CoC with each lot")
    view = hub.view("inventory-purchasing")
    rows = {w["title"]: views.rows_for(hub, amara, w)[0] for w in view.widgets}
    assert {r["status"] for r in rows["Orders"]} == {"draft", "in-approval"}
    assert {r["name"] for r in rows["Suppliers"]} == {"Northline Medical Supply", "Harbour Surgical"}
    assert {r["supplier_code"] for r in rows["Sources"]} >= {"NL-44120", "NL-20310", "HAR-1"}
    run = _run(hub, ref, "inventory-purchase")
    assert [(r["run_id"], r["step_id"]) for r in rows["Orders waiting on someone"]] == [(run["id"], "approve")]
    assert rows["Supplier approvals waiting"] == [] and rows["Supplier reviews waiting"] == []
