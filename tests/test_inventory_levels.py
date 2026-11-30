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


# ------------------------------------------------------------------------------------------- receiving and inspection
def _loc(hub, name="Supply room"):
    return f"Location/{next(x for x in hub.records.search('Location', limit=None) if x['name'] == name)['id']}"


def _test(hub, who, code="GZ-10", name="Seal intact", required=True, **more):
    """A test of the part ``code`` (its received stock is put through it)."""
    t = hub.create_record(who, "TestTemplate", {"part": _pref(hub, code), "name": name, "required": required, **more})
    return f"TestTemplate/{t['id']}"


def _receipt(hub, who, quantity=20, code="GZ-10", receive=True, **more):
    """A goods receipt of ``quantity`` of ``code`` into the supply room, written by ``who`` and received (moved to
    inspection by hand: its workflow posts it, holds it there, or sends it back) when ``receive``."""
    more.setdefault("lot_number", f"GZ{hub.db.next_seq('test.lot'):04d}")
    if code == "GZ-10":
        more.setdefault("expiry", _days(hub, 700))
    gr = hub.create_record(who, "GoodsReceipt", {"part": _pref(hub, code), "quantity": quantity,
                                                 "location": _loc(hub), **more})
    ref = f"GoodsReceipt/{gr['id']}"
    if receive:
        hub.update_record(who, ref, {"status": "inspection"})
    return ref


def _result(hub, who, gr, test, **values):
    """A test result recorded by ``who`` on the lot goods receipt ``gr`` brought in."""
    r = hub.create_record(who, "TestResult", {"lot": _read(hub, gr)["lot"], "template": test, **values})
    return _read(hub, f"TestResult/{r['id']}")


def _placed(hub, rana, amara, lines=(("GZ-10", 20, "1.25"),), **more):
    """At regulated: a supplier approved for gauze (by ``amara``) and an order from it, approved and placed."""
    sup = more.pop("sup", None) or _approved(hub, rana, amara, **more)
    ref = _order(hub, rana, sup, lines=lines, requirements="Certificate of conformance with each lot")
    _sign(hub, amara, ref, "inventory-purchase", "approve", "approve")
    assert _place(hub, rana, ref)["status"] == "placed"
    return sup, ref


def test_at_basic_a_goods_receipt_brings_its_lot_straight_into_use_and_a_move_still_receives(shop):
    hub, rana = shop, M(shop, "rana")
    from test_rules import _move
    plain = _move(hub, rana, "receive", 5, part=_pref(hub, "GL-M"), location=_loc(hub))
    assert plain["status"] == "posted"   # as before: no goods receipt asked for
    ref = _receipt(hub, rana, 12)   # no order, no supplier: none asked for
    gr = _read(hub, ref)
    assert (gr["status"], gr["released_on"], gr["return_reason"]) == ("released", _today(hub), "")
    lot = _read(hub, gr["lot"])
    assert (lot["status"], lot["quantity"], lot["receipt"], lot["lot"]) == ("available", 12, ref, gr["lot_number"])
    move = _read(hub, gr["move"])
    assert (move["kind"], move["status"], move["authority"]) == ("receive", "posted", ref)
    assert gr["lots"] == [gr["lot"]] and gr["part_code"] == "GZ-10"
    assert not _runs(hub, "inventory-receive", ref, "running")   # released: no one's work
    assert _part(hub, "GZ-10")["available"] == 52


def test_at_basic_an_order_counts_what_its_receipts_bring_in_and_completes(shop):
    hub, rana = shop, M(shop, "rana")
    sup = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None))
    po = _order(hub, rana, sup, lines=(("GZ-10", 20, "1.25"), ("GL-M", 2, "8.5")))
    _place(hub, rana, po)
    first = _read(hub, _receipt(hub, rana, 15, order=po))
    assert (first["status"], first["line"], first["supplier_name"]) == ("released", 1, "Northline Medical Supply")
    got = _read(hub, po)
    assert [(float(r["received"]), float(r["accepted"])) for r in got["lines"]] == [(15, 15), (0, 0)]
    assert (got["status"], got["open_lines"]) == ("placed", 2)
    # basic has no over-receipt tolerance: what came is what came
    assert _read(hub, _receipt(hub, rana, 10, order=po))["status"] == "released"
    assert _read(hub, _receipt(hub, rana, 2, code="GL-M", order=po, lot_number=""))["status"] == "released"
    got = _read(hub, po)
    assert (got["status"], got["open_lines"]) == ("complete", 0)
    # a line that orders another part is not the one it delivers
    other = _order(hub, rana, sup, lines=(("GZ-10", 5, "1.25"),))
    _place(hub, rana, other)
    wrong = _read(hub, _receipt(hub, rana, 1, code="GL-M", order=other, lot_number=""))
    assert wrong["status"] == "draft" and "orders no" in wrong["return_reason"]


def test_at_regulated_stock_comes_in_only_on_a_receipt_against_a_placed_order_line_and_never_over_it(shop):
    from test_rules import _move
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    plain = _move(hub, rana, "receive", 5, part=_pref(hub, "GL-M"), location=_loc(hub))
    assert plain["status"] == "rejected" and "only on a goods receipt" in plain["reject_reason"]
    loose = _read(hub, _receipt(hub, rana, 5))
    assert loose["status"] == "draft" and "only against a placed purchase order" in loose["return_reason"]
    assert not loose.get("lot")   # nothing posted
    sup, po = _placed(hub, rana, amara)
    written = _order(hub, rana, sup, requirements="CoC")   # in approval, not placed
    got = _read(hub, _receipt(hub, rana, 5, order=written))
    assert got["status"] == "draft" and "is in-approval" in got["return_reason"]
    other = _supplier(hub, rana, name="Bay Medical", propose=False)
    got = _read(hub, _receipt(hub, rana, 5, order=po, supplier=other))
    assert got["status"] == "draft" and "comes from the same supplier" in got["return_reason"]
    over = _receipt(hub, rana, 25, order=po)
    got = _read(hub, over)
    assert got["status"] == "draft" and "ordered 20" in got["return_reason"] and "nothing over it" in \
        got["return_reason"]
    assert len(_runs(hub, "inventory-receive", over)) == 2   # sent back: the next pass waits with its writer
    hub.update_record(rana, over, {"quantity": 12})
    hub.update_record(rana, over, {"status": "inspection"})
    gr = _read(hub, over)
    assert (gr["status"], gr["supplier_name"], gr["line"], gr["return_reason"]) == \
        ("inspection", "Harbour Surgical", 1, "")
    lot = _read(hub, gr["lot"])
    assert (lot["status"], lot["receipt"]) == ("inspection", over)
    assert _part(hub, "GZ-10")["available"] == 40   # on hand, never available while it waits
    line = _read(hub, po)["lines"][0]
    assert (float(line["received"]), float(line["accepted"])) == (12, 0)
    # every receipt on the line is summed: 12 came in, and 9 more is over the 20 ordered
    got = _read(hub, _receipt(hub, rana, 9, order=po))
    assert "12 came in on earlier receipts" in got["return_reason"]
    assert _read(hub, _receipt(hub, rana, 8, order=po))["status"] == "inspection"
    # nothing in inspection is used, nor released by a move: only its receipt releases it
    issue = _move(hub, rana, "issue", 1, lot=lot)
    assert issue["status"] == "rejected"
    back = _move(hub, rana, "release", lot=_read(hub, gr["lot"]))
    assert back["status"] == "rejected" and "released by its goods receipt" in back["reject_reason"]


def test_at_regulated_a_lot_waits_in_inspection_until_its_required_tests_pass_and_someone_else_releases_it(shop):
    from test_rules import _move
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    seal = _test(hub, rana, name="Seal intact")
    peel = _test(hub, rana, name="Peel strength", min="1.5", max="4", unit="N", needs_attachment=True)
    _test(hub, rana, name="Box label legible", required=False)
    _policy(hub, rana, "regulated")
    sup, po = _placed(hub, rana, amara)
    ref = _receipt(hub, rana, 20, order=po, expiry=_days(hub, 30))   # first to expire: first issued once released
    gr = _read(hub, ref)
    assert gr["status"] == "inspection" and gr["tests_passed"] is False
    assert "Peel strength (required): not yet recorded" in gr["test_summary"]
    run = _run(hub, ref, "inventory-receive")
    assert _step(hub, run, "release-own") == "skipped"
    i = item_for(hub, run, "release")
    assert hub.engine.item(i)["role"] == "stock-quality"
    with pytest.raises(Denied):   # whoever received it does not release it
        hub.engine.claim(rana, i)
    hub.engine.claim(amara, i)
    with pytest.raises(Invalid):   # offered only once every required test has passed
        hub.engine.decide(amara, i, "release")

    blank = _result(hub, rana, ref, peel, equipment="FG-02", evidence={"url": "file:peel-0.pdf"})
    assert blank["status"] == "entered" and "say what was measured for Peel strength (in N)" in blank["return_reason"]
    nothing = _result(hub, rana, ref, peel, equipment="FG-02", value="2.5")
    assert nothing["status"] == "entered" and "asks for its evidence" in nothing["return_reason"]
    hub.update_record(rana, f"TestResult/{nothing['id']}", {"status": "recorded"})   # recorded again: still refused
    assert _read(hub, f"TestResult/{nothing['id']}")["status"] == "entered"
    weak = _result(hub, rana, ref, peel, value="5.2", equipment="FG-02", evidence={"url": "file:peel-1.pdf"})
    assert (weak["status"], weak["result"], weak["test_name"]) == ("recorded", "fail", "Peel strength")
    assert weak["judged"] == "5.2 N: outside 1.5 to 4 N"
    with pytest.raises((Denied, Invalid)):   # recorded: never edited
        hub.update_record(rana, f"TestResult/{weak['id']}", {"value": "3"})
    assert "Peel strength (required): failed" in _read(hub, ref)["test_summary"]
    hub.update_record(amara, f"TestResult/{weak['id']}", {"status": "voided",
                                                          "void_reason": "Fixture slipped; retested."})
    assert _read(hub, f"TestResult/{weak['id']}")["status"] == "voided"
    assert "Peel strength (required): not yet recorded" in _read(hub, ref)["test_summary"]
    good = _result(hub, rana, ref, peel, value="2.5", equipment="FG-02", evidence={"url": "file:peel-2.pdf"})
    assert (good["result"], good["judged"]) == ("pass", "2.5 N: within 1.5 to 4 N")
    unsaid = _result(hub, rana, ref, seal)   # a check with no limits says what was seen
    assert unsaid["status"] == "entered" and "say whether Seal intact passed" in unsaid["return_reason"]
    _result(hub, amara, ref, seal, observed="pass")
    gr = _read(hub, ref)
    assert gr["tests_passed"] is True and _read(hub, gr["lot"])["tests_passed"] is True
    assert "Box label legible: not yet recorded" in gr["test_summary"]   # not required: no bar to release

    hub.engine.decide(amara, i, "release")
    gr = _read(hub, ref)
    assert (gr["status"], gr["released_on"]) == ("released", _today(hub))
    lot = _read(hub, gr["lot"])
    assert lot["status"] == "available"
    release = next(m for m in hub.records.search("StockMove", limit=None) if m["kind"] == "release"
                   and m.get("lot") == gr["lot"])
    assert (release["status"], release["authority"], release["needs_signoff"]) == ("posted", ref, "")
    assert [s["meaning"] for s in hub.signatures(amara, ref)] == [
        "I release this lot for use: its identity, quantity and condition were checked and every required test passed"]
    got = _read(hub, po)
    assert (got["status"], got["open_lines"], float(got["lines"][0]["accepted"])) == ("complete", 0, 20)
    used = _move(hub, rana, "issue", 1, lot=lot)
    assert used["status"] in ("posted", "submitted"), used.get("reject_reason")


def test_at_regulated_a_rejected_lot_is_held_and_is_still_to_come_on_its_order(shop):
    from test_rules import _move
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    sup, po = _placed(hub, rana, amara)
    ref = _receipt(hub, rana, 20, order=po)
    got = _sign(hub, amara, ref, "inventory-receive", "release", "reject", "Pouches crushed in transit.")
    assert (got["status"], got["reject_reason"]) == ("rejected", "Pouches crushed in transit.")
    lot = _read(hub, got["lot"])
    assert lot["status"] == "quarantined"
    hold = next(m for m in hub.records.search("StockMove", limit=None) if m["kind"] == "hold"
                and m.get("lot") == got["lot"])
    assert (hold["status"], hold["authority"]) == ("posted", ref)
    assert [s["meaning"] for s in hub.signatures(amara, ref)] == ["I reject this lot: it does not conform, and it is held"]
    line = _read(hub, po)["lines"][0]
    assert (float(line["received"]), float(line["accepted"]), _read(hub, po)["open_lines"]) == (0, 0, 1)
    back = _move(hub, rana, "release", lot=lot, location=_loc(hub))
    assert back["status"] == "rejected" and "was rejected when it was received" in back["reject_reason"]
    again = _receipt(hub, rana, 20, order=po)   # the replacement: the line has room for it again
    assert _read(hub, again)["status"] == "inspection"


def test_a_receipt_from_a_supplier_whose_approval_lapsed_or_that_was_suspended_is_refused(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    sup, po = _placed(hub, rana, amara, until=10)
    hub.engine._now = hub.engine.now() + timedelta(days=11)
    try:
        got = _read(hub, _receipt(hub, rana, 5, order=po))
        assert got["status"] == "draft" and "approval lapsed on" in got["return_reason"]
    finally:
        hub.engine._now = None
    hub.update_record(amara, sup, {"status": "suspended", "suspend_reason": "Recall of lot HS-1"})
    got = _read(hub, _receipt(hub, rana, 5, order=po))
    assert got["status"] == "draft" and "Harbour Surgical is suspended" in got["return_reason"]
    hub.update_record(rana, f"GoodsReceipt/{got['id']}",
                      {"status": "cancelled", "cancel_reason": "Sent back to the supplier unopened."})
    assert _read(hub, f"GoodsReceipt/{got['id']}")["status"] == "cancelled"


def test_at_tracked_a_receipt_is_in_use_at_once_and_the_over_receipt_tolerance_counts_every_receipt(shop):
    hub, rana = shop, M(shop, "rana")
    _policy(hub, rana, "tracked")
    _test(hub, rana)   # a test written, but nothing inspects at tracked
    sup = _supplier(hub, rana, propose=False)
    po = _order(hub, rana, sup)
    _place(hub, rana, po)
    first = _read(hub, _receipt(hub, rana, 15, order=po))
    assert first["status"] == "released" and _read(hub, first["lot"])["status"] == "available"
    got = _read(hub, _receipt(hub, rana, 7, order=po))   # 22 of 20: over the 5% tracked allows
    assert got["status"] == "draft" and "15 came in on earlier receipts" in got["return_reason"]
    assert "5% over it" in got["return_reason"]
    assert _read(hub, _receipt(hub, rana, 6, order=po))["status"] == "released"   # 21 of 20: within it
    assert _read(hub, po)["status"] == "complete"


def test_a_one_person_shop_inspects_and_releases_its_own_receipt(shop):
    hub, rana = shop, M(shop, "rana")
    _policy(hub, rana, "tracked", signoff="self", inspection=True)
    seal = _test(hub, rana)
    ref = _receipt(hub, rana, 10)   # no order asked for: only inspection is on
    run = _run(hub, ref, "inventory-receive")
    assert _read(hub, ref)["status"] == "inspection" and _step(hub, run, "release") == "skipped"
    _result(hub, rana, ref, seal, observed="pass")
    got = _sign(hub, rana, ref, "inventory-receive", "release-own", "release")
    assert got["status"] == "released" and _read(hub, got["lot"])["status"] == "available"


def test_a_result_is_judged_against_its_own_part_and_a_voided_one_no_longer_counts(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "tracked", signoff="self", inspection=True)
    seal = _test(hub, rana)
    gloves = _test(hub, rana, code="GL-M", name="Box sealed")
    ref = _receipt(hub, rana, 10)
    wrong = _result(hub, rana, ref, gloves, observed="pass")
    assert wrong["status"] == "entered" and "is a test of another part" in wrong["return_reason"]
    seen = _result(hub, rana, ref, seal, observed="pass")
    assert _read(hub, ref)["tests_passed"] is True
    hub.update_record(rana, f"TestResult/{seen['id']}", {"status": "voided", "void_reason": "Wrong lot."})
    gr = _read(hub, ref)
    assert gr["tests_passed"] is False and "not yet recorded" in gr["test_summary"]
    i = item_for(hub, _run(hub, ref, "inventory-receive"), "release-own")
    hub.engine.claim(rana, i)
    with pytest.raises(Invalid):   # no longer offered
        hub.engine.decide(rana, i, "release")
    with pytest.raises((Denied, Invalid)):   # voided: kept as it was
        hub.update_record(rana, f"TestResult/{seen['id']}", {"notes": "x"})
    again = _result(hub, rana, ref, seal, observed="pass")
    assert again["status"] == "recorded" and _read(hub, ref)["tests_passed"] is True
    assert _sign(hub, rana, ref, "inventory-receive", "release-own", "release")["status"] == "released"


def test_the_quality_view_shows_what_waits_in_inspection_and_the_suppliers_due_for_review(shop):
    from practicehub import views
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    sup, po = _placed(hub, rana, amara, until=30)
    _approved(hub, rana, amara, name="Far Off", until=200)
    seal = _test(hub, rana)
    ref = _receipt(hub, rana, 20, order=po)
    _result(hub, rana, ref, _test(hub, rana, name="Peel", min="1", max="2"), value="3")
    _result(hub, rana, ref, seal)   # waits: nothing said
    view = hub.view("inventory-quality")
    rows = {w["title"]: views.rows_for(hub, amara, w)[0] for w in view.widgets}
    assert [r["id"] for r in rows["In inspection"]] == [ref.split("/")[1]]
    run = _run(hub, ref, "inventory-receive")
    assert [(r["run_id"], r["step_id"]) for r in rows["Lots to release or reject"]] == [(run["id"], "release")]
    assert len(rows["Results not yet recorded"]) == 1 and len(rows["Failed results"]) == 1
    assert [r["name"] for r in rows["Suppliers due for review"]] == ["Harbour Surgical"]
    assert rows["Receipts rejected"] == []
