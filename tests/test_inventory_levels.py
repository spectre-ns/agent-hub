"""Inventory at its three levels: purchasing, receiving and inspection, and nonconformance.

A corner store (basic) and a small clinic (tracked) list their suppliers and place orders as written: nothing asks
for a supplier's approval, an order's approval, an inspection or a nonconformance unless the practice's own policy
turns it on. Under the regulated level (ISO 13485 7.4, 7.5, 8.2.6, 8.3) quality approves each supplier for a scope,
the parts listed and a date; an order is approved by someone other than its author before it is placed; and so on.
A one-person shop is never stopped by a second-person rule: its policy's sign-off says ``self`` and the same person
signs."""

import re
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


def test_an_order_s_received_and_accepted_are_counted_by_the_hub_never_typed(shop):
    """What came in against an order's line (Received) and what of it was released (Accepted) are the goods
    receipts' count, written by the order's workflow (``by = "workflow"`` on their columns): the order's form has no
    input for them, and a person's write of them is refused; submitting the order writes them, at nothing."""
    from practicehub.web.server import App
    hub, rana = shop, M(shop, "rana")
    sref = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None)
                if s["name"] == "Northline Medical Supply")
    grid = App(hub, dev=False)._table_grid(hub.record_type("PurchaseOrder").field("lines"), [], rana)
    assert re.findall(r"<th scope='col'>([^<]*)", grid) == ["Part", "Ordered", "Unit price", "Line note"], grid
    with pytest.raises(Denied, match="Lines: Received and Accepted change only through a workflow"):
        hub.create_record(rana, "PurchaseOrder", {"supplier": sref, "lines": [
            {"part": _pref(hub, "GZ-10"), "quantity": 10, "received": 50, "accepted": 50}]})
    ref = _order(hub, rana, sref)
    assert [(str(r["received"]), str(r["accepted"])) for r in _read(hub, ref)["lines"]] == [("0.000", "0.000")]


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
    assert gr["received_by"] == "rana" and not gr.get("supplier")   # its Receive move names who received it
    assert not _runs(hub, "inventory-receive", ref, "running")   # released: no one's work
    assert _part(hub, "GZ-10")["available"] == 52


def test_at_basic_an_order_counts_what_its_receipts_bring_in_and_completes(shop):
    hub, rana = shop, M(shop, "rana")
    sup = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None))
    po = _order(hub, rana, sup, lines=(("GZ-10", 20, "1.25"), ("GL-M", 2, "8.5")))
    _place(hub, rana, po)
    first = _read(hub, _receipt(hub, rana, 15, order=po))
    assert (first["status"], first["line"], first["supplier_name"]) == ("released", 1, "Northline Medical Supply")
    assert first["supplier"] == sup   # the order's supplier, written on it: the record names it, not only its words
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


def test_an_order_s_approval_covers_its_lines_not_what_its_receipts_count_on_them(shop):
    """Rule (``schema.unnoted``, ``Hub._own_digest``): what the receipts count on an approved order (each line's
    Received and Accepted, and its Lines still to come: notes) is not what was approved, so the approval stays on
    this version through every receipt to complete; a line's price changed after it leaves it on an earlier one."""
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    approval = "I approve this order"

    def reads(ref):
        sigs = [s for s in hub.signatures(rana, ref) if s["meaning"].startswith(approval)]
        assert len(sigs) == 1, hub.signatures(rana, ref)
        return sigs[0]["current"], hub.signed_covers(rana, ref, sigs[0])

    sup, po = _placed(hub, rana, amara)
    assert reads(po) == (True, "This version")
    first = _receipt(hub, rana, 12, order=po)
    line = _read(hub, po)["lines"][0]
    assert (float(line["received"]), float(line["accepted"]), _read(hub, po)["open_lines"]) == (12, 0, 1)
    assert reads(po) == (True, "This version")   # a lot waiting in inspection
    _sign(hub, amara, first, "inventory-receive", "release", "release")
    assert float(_read(hub, po)["lines"][0]["accepted"]) == 12 and reads(po) == (True, "This version")
    _sign(hub, amara, _receipt(hub, rana, 8, order=po), "inventory-receive", "release", "release")
    got = _read(hub, po)
    assert (got["status"], got["open_lines"], float(got["lines"][0]["accepted"])) == ("complete", 0, 20)
    assert reads(po) == (True, "This version")   # complete, and still what was approved

    _, other = _placed(hub, rana, amara, sup=sup)
    gr = _receipt(hub, rana, 5, order=other)
    run = _run(hub, gr, "inventory-receive")
    lines = [{**row, "unit_price": "1.50"} for row in _read(hub, other)["lines"]]
    hub.update_record(hub.engine.automation_actor(run), other, {"lines": lines}, run_id=run["id"])
    current, covers = reads(other)
    assert not current and covers.startswith("Signed version") and "Lines changed" in covers, covers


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


# ------------------------------------------------------------------------------------------- nonconformance
NCW = "inventory-nonconformance"


def _lot_of(hub, code="GZ-10", status="available"):
    return next(x for x in _inv(hub).lots_of(hub, _pref(hub, code), live=True) if x["status"] == status)


def _lref(lot):
    return f"StockItem/{lot['id']}"


def _nc(hub, who, lots, code="GZ-10", found_in="production", description="Pouch seals open on the shelf.", **more):
    """A nonconformance reported by ``who`` about ``lots`` (StockItem records) of the part ``code``."""
    rec = hub.create_record(who, "Nonconformance", {"part": _pref(hub, code), "lots": [_lref(x) for x in lots],
                                                    "found_in": found_in, "description": description, **more})
    return f"Nonconformance/{rec['id']}"


def _propose(hub, who, ref, disposition, investigation="The sealer ran cold on one shift.", **more):
    """Its disposition proposed by ``who`` (the hand move from open)."""
    hub.update_record(who, ref, {"status": "disposition", "investigation": investigation,
                                 "disposition": disposition, **more})
    return _read(hub, ref)


def _ncs(hub, **where):
    return [x for x in hub.records.search("Nonconformance", limit=None) if all(x.get(k) == v for k, v in where.items())]


def test_at_regulated_a_nonconformance_holds_its_stock_at_once_and_quality_signs_its_disposition_never_its_reporter(
        shop):
    from test_rules import _move
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    lot = _lot_of(hub)
    ref = _nc(hub, rana, [lot])
    nc = _read(hub, ref)
    key = nc["meta"]["key"]
    assert key.startswith("NC-") and hub.title(nc) == "Nonconformance of GZ-10, found in production"
    assert (nc["status"], nc["reported_by"], nc["held"], nc["holds_stock"], nc["found_on"]) == \
        ("open", "rana", [_lref(lot)], True, _today(hub))
    held = _read(hub, _lref(lot))
    assert (held["status"], held["location"]) == ("quarantined", lot["location"])   # held where it stands, at once
    hold = _read(hub, nc["moves"][0])
    assert (hold["kind"], hold["status"], hold["authority"], hold["needs_signoff"]) == ("hold", "posted", ref, "")
    contained = nc["containment"]
    assert contained == f"GZ-10 lot GZ2291: held at once on {_today(hub)} by hold move {hold['meta']['key']}, where " \
        f"it stands in {_read(hub, lot['location'])['name']}"
    # nothing but its disposition moves it out of quarantine: not a release, a write-off or a return, nor a split
    for kind in ("release", "scrap", "return"):
        got = _move(hub, rana, kind, lot=_read(hub, _lref(lot)))
        assert got["status"] == "rejected" and f"is held by {key}" in got["reject_reason"], (kind, got)
    split = _move(hub, rana, "transfer", 5, lot=_read(hub, _lref(lot)), location=_loc(hub, "Quarantine shelf"))
    assert split["status"] == "rejected" and "moves whole" in split["reject_reason"]
    with pytest.raises(Invalid):   # holding stock: never voided
        hub.update_record(rana, ref, {"status": "void", "void_reason": "Opened in error."})
    with pytest.raises(Invalid, match="still holds stock"):   # nor its work cancelled
        hub.engine.cancel(amara, _run(hub, ref, NCW)["id"], "not needed")
    with pytest.raises(Invalid, match="written concession"):   # used as is only under a written concession
        _propose(hub, rana, ref, "use-as-is")
    nc = _propose(hub, rana, ref, "use-as-is",
                  concession="Every pouch resealed by hand and checked; accepted for non-sterile dressing changes.")
    assert (nc["status"], nc["return_reason"], nc["containment"]) == ("disposition", "", contained)  # checked: kept
    run = _run(hub, ref, NCW)
    assert _step(hub, run, "dispose-own") == "skipped"
    with pytest.raises(Denied):   # whoever reported it never signs its disposition
        _sign(hub, rana, ref, NCW, "dispose", "dispose")
    nc = _sign(hub, amara, ref, NCW, "dispose", "dispose")
    assert (nc["status"], nc["disposed"], nc["disposed_on"], nc["holds_stock"]) == \
        ("verification", "use-as-is", _today(hub), False)
    assert _read(hub, _lref(lot))["status"] == "available"
    release = _read(hub, nc["moves"][-1])
    assert (release["kind"], release["status"], release["authority"], release["needs_signoff"]) == \
        ("release", "posted", ref, "")
    assert [s["meaning"] for s in hub.signatures(amara, ref)] == [
        "I approve this disposition of the nonconforming stock"]
    with pytest.raises((Invalid, Denied)):   # what was signed stays what was signed
        hub.update_record(rana, ref, {"disposition": "scrap"})
    # closed with its corrective action only once one is linked (any record a practice keeps one in)
    i = item_for(hub, _run(hub, ref, NCW), "verify")
    hub.engine.claim(amara, i)
    with pytest.raises(Invalid):
        hub.engine.decide(amara, i, "close-with-ca")
    sup = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None))
    hub.link(rana, ref, "corrective-action", sup)
    hub.engine.decide(amara, i, "close-with-ca")
    nc = _read(hub, ref)
    assert (nc["status"], nc["closed_on"], nc["holds_stock"]) == ("closed", _today(hub), False)
    assert hub.signatures(amara, ref)[0]["meaning"] == \
        "I verified this nonconformance and its corrective action is opened"
    assert _inv(hub).ledger_problems(hub, _lref(lot)) == []
    assert not _runs(hub, NCW, ref, "running")
    # a nonconformance disposes only of the stock it holds
    inv, flu = _inv(hub), _lot_of(hub, "VX-FLU")
    assert _move(hub, rana, "hold", lot=flu)["status"] == "posted"
    for kind in ("release", "scrap"):
        with pytest.raises(inv.Refused, match=f"is not held by {key}"):
            inv.plan(hub, {"kind": kind, "lot": _lref(flu), "part": flu["part"], "moved": _today(hub),
                           "authority": ref}, inv.policy_in_force(hub), _today(hub))


def test_what_to_link_first_is_said_of_the_decisions_that_need_it_not_of_every_way_out(shop):
    """A nonconformance in verification needs its corrective action linked only to be closed with one: its page says
    that of “Close with corrective action” alone, not "before this is done" of the work, which a plain close or a
    reopen ends without one. Once it is linked, the page asks for nothing."""
    import html
    import re
    from practicehub.web.server import App
    hub, rana = shop, M(shop, "rana")
    ref = _nc(hub, rana, [_lot_of(hub)])
    _propose(hub, rana, ref, "not-nonconforming", investigation="The seal was intact: a crease, not a tear.")
    assert _sign(hub, rana, ref, NCW, "dispose-own", "dispose")["status"] == "verification"
    i = item_for(hub, _run(hub, ref, NCW), "verify-own")

    def asked():
        page = str(App(hub, dev=False).page_record({"me": hub.member("rana"), "query": {}, "path": f"/records/{ref}"},
                                                   *ref.split("/", 1)))
        return [html.unescape(re.sub(r"<[^>]+>", "", p)) for p in re.findall(r"<p>(.*?)</p>", page) if "needs:" in p]
    step = hub.engine.context(rana, i)["step"]
    assert (step["needs"], step["needs_for"]) == ([], {"close-with-ca": ["corrective action"]})
    assert asked() == ["Before “Close with corrective action” is decided, the record needs: corrective action. "
                       "Link it on the record."]
    sup = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None))
    hub.link(rana, ref, "corrective-action", sup)   # any record a practice keeps one in
    step = hub.engine.context(rana, i)["step"]
    assert (step["needs"], step["needs_for"], asked()) == ([], {}, [])


def test_reworked_stock_stays_held_until_someone_other_than_its_reworker_verifies_it(shop):
    from test_rules import _move
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    lot = _lot_of(hub)
    shelf = _loc(hub, "Quarantine shelf")
    assert _move(hub, rana, "hold", lot=lot, location=shelf)["status"] == "posted"
    ref = _nc(hub, amara, [_read(hub, _lref(lot))])
    nc = _read(hub, ref)
    assert "already held, now held for it" in nc["containment"] and len(nc["moves"]) == 0
    # released stock goes somewhere: it sits on the quarantine shelf, so the disposition is sent back to say where
    nc = _propose(hub, amara, ref, "rework")
    assert nc["status"] == "open" and "say where it is released into" in nc["return_reason"]
    nc = _propose(hub, amara, ref, "rework", release_to=_loc(hub))
    assert (nc["status"], nc["return_reason"]) == ("disposition", "")
    nc = _sign(hub, rana, ref, NCW, "dispose", "dispose")
    assert (nc["status"], nc["disposed"], nc["holds_stock"]) == ("rework", "rework", True)
    assert _read(hub, _lref(lot))["status"] == "quarantined"   # held until the rework is verified
    i = item_for(hub, _run(hub, ref, NCW), "rework-stock")
    hub.engine.claim(rana, i)
    hub.engine.complete(rana, i, {"note": "Every pouch resealed at the right temperature."})
    nc = _read(hub, ref)
    assert (nc["status"], nc["rework_note"]) == ("verification", "Every pouch resealed at the right temperature.")
    with pytest.raises(Denied):   # whoever reworked it does not verify it
        _sign(hub, rana, ref, NCW, "verify", "close")
    nc = _sign(hub, amara, ref, NCW, "verify", "reopen", "Two pouches still open.")
    assert (nc["status"], nc["return_reason"], nc["holds_stock"]) == ("open", "Two pouches still open.", True)
    assert _read(hub, _lref(lot))["status"] == "quarantined"
    _propose(hub, amara, ref, "rework", release_to=_loc(hub))
    _sign(hub, rana, ref, NCW, "dispose", "dispose")
    i = item_for(hub, _run(hub, ref, NCW), "rework-stock")
    hub.engine.claim(rana, i)
    hub.engine.complete(rana, i, {"note": "The two resealed."})
    nc = _sign(hub, amara, ref, NCW, "verify", "close")
    assert (nc["status"], nc["holds_stock"]) == ("closed", False)
    back = _read(hub, _lref(lot))
    assert (back["status"], back["location"]) == ("available", _loc(hub))
    release = _read(hub, nc["moves"][-1])
    assert (release["kind"], release["authority"], release["reason"]) == \
        ("release", ref, f"reworked and verified on {nc['meta']['key']}")


def _after(hub, who, ref, label):
    """What the record's latest move along ``label`` ran, as the block after it lists it: each automation's title and
    how it went."""
    move = [m for m in hub.record_activity(who, ref) if m["label"] == label][-1]
    return [(r["title"], r["state"]) for r in move["ran"]]


def test_closing_a_nonconformance_says_what_closing_did_for_its_disposition(shop):
    """Closing releases stock only when it was reworked: stock released, returned or written off at its disposition
    has only the day it closed recorded, and its block and its Close dialog say so, never "Release reworked stock".
    Reworked stock is released on closing, and one that can no longer be (it expired meanwhile) stays in
    verification."""
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    # written off at its disposition, closed with its corrective action
    pads = _lot_of(hub, "PAD-5")
    ref = _nc(hub, rana, [pads], code="PAD-5", description="Pouches torn in the carton.")
    _propose(hub, rana, ref, "scrap")
    _sign(hub, amara, ref, NCW, "dispose", "dispose")
    assert _read(hub, _lref(pads))["status"] == "scrapped"
    run, i = _run(hub, ref, NCW), item_for(hub, _run(hub, ref, NCW), "verify")
    verify = hub.workflow(NCW, run["version"])[0].step("verify")
    for outcome in ("close", "close-with-ca"):
        assert [s.title for s in hub.engine.outcome_follows(run, verify, outcome)] == \
            ["Record the day it was closed", "Move to Closed"], outcome
    sup = next(f"Supplier/{s['id']}" for s in hub.records.search("Supplier", limit=None))
    hub.link(rana, ref, "corrective-action", sup)
    hub.engine.claim(amara, i)
    hub.engine.decide(amara, i, "close-with-ca")
    assert _read(hub, ref)["status"] == "closed"
    assert _after(hub, amara, ref, "Close with corrective action") == [("Record the day it was closed", "done")]
    # reworked: released as it closes
    gauze = _lot_of(hub)
    ref = _nc(hub, rana, [gauze])
    _propose(hub, rana, ref, "rework", release_to=_loc(hub))
    _sign(hub, amara, ref, NCW, "dispose", "dispose")
    i = item_for(hub, _run(hub, ref, NCW), "rework-stock")
    hub.engine.claim(rana, i)
    hub.engine.complete(rana, i, {"note": "Every pouch resealed."})
    assert _sign(hub, amara, ref, NCW, "verify", "close")["status"] == "closed"
    assert _read(hub, _lref(gauze))["status"] == "available"
    assert _after(hub, amara, ref, "Close") == [("Release reworked stock and close it", "done")]
    # reworked, but expired before it was verified: not released, so not closed
    flu = min(_inv(hub).lots_of(hub, _pref(hub, "VX-FLU"), live=True), key=lambda x: x["expiry"])
    ref = _nc(hub, rana, [flu], code="VX-FLU", description="Labels smudged.")
    _propose(hub, rana, ref, "rework")
    _sign(hub, amara, ref, NCW, "dispose", "dispose")
    i = item_for(hub, _run(hub, ref, NCW), "rework-stock")
    hub.engine.claim(rana, i)
    hub.engine.complete(rana, i, {"note": "Relabelled."})
    hub.engine._now = datetime(int(flu["expiry"][:4]) + 1, 1, 5, 7, 0)
    try:
        nc = _sign(hub, amara, ref, NCW, "verify", "close")
    finally:
        hub.engine._now = None
    assert (nc["status"], nc["holds_stock"], _read(hub, _lref(flu))["status"]) == ("verification", True, "quarantined")
    assert "expired stock is not released" in nc["return_reason"]
    assert _after(hub, amara, ref, "Close") == [
        ("Release reworked stock and close it", "done"),
        ("Keep it in verification: the reworked stock cannot be released", "done")]


def test_a_return_needs_its_rma_a_scrap_writes_stock_off_and_one_holding_nothing_is_voided(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    lot = _lot_of(hub)
    ref = _nc(hub, rana, [lot], found_in="receiving", description="Wrong size delivered.")
    with pytest.raises(Invalid, match="RMA"):
        _propose(hub, rana, ref, "return")
    _propose(hub, rana, ref, "return", rma="RMA-77120")
    nc = _sign(hub, amara, ref, NCW, "dispose", "dispose")
    gone = _read(hub, _lref(lot))
    assert (gone["status"], gone["quantity"], nc["status"]) == ("returned", 0, "verification")
    move = _read(hub, nc["moves"][-1])
    assert (move["kind"], move["status"], move["needs_signoff"]) == ("return", "posted", "")
    assert "RMA RMA-77120" in move["reason"]
    assert _sign(hub, amara, ref, NCW, "verify", "close")["status"] == "closed"
    # scrapped: written off whole
    flu = _lot_of(hub, "VX-FLU")
    ref = _nc(hub, rana, [flu], code="VX-FLU", description="Fridge alarm overnight: 11 C for 3 hours.")
    _propose(hub, rana, ref, "scrap")
    nc = _sign(hub, amara, ref, NCW, "dispose", "dispose")
    assert _read(hub, _lref(flu))["status"] == "scrapped" and _read(hub, nc["moves"][-1])["kind"] == "scrap"
    # one another module opens in open from a complaint, about stock used up: it holds nothing, and may be voided
    used = _read(hub, _lref(lot))
    ref = _nc(hub, rana, [used, _lot_of(hub, "VX-FLU")], found_in="complaint", description="Patient reported a tear.",
              status="open")
    nc = _read(hub, ref)
    assert (nc["holds_stock"], nc["held"]) == (False, [])
    assert "is returned: nothing of it is left to hold" in nc["containment"]
    assert "is of another part: not held for it" in nc["containment"]
    hub.update_record(rana, ref, {"status": "void", "void_reason": "Duplicate of an earlier report."})
    assert _read(hub, ref)["status"] == "void" and not _runs(hub, NCW, ref, "running")


def test_stock_quality_lists_under_held_only_the_stock_a_nonconformance_still_holds(shop):
    """What a nonconformance holds (``held``) is the stock still held for it: what its disposition wrote off,
    returned or released leaves it, and reworked stock stays until the rework is verified. So Stock quality's Open
    nonconformances never lists a scrapped lot under Held; its containment and its moves still say what it held."""
    from practicehub import views
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    w = next(x for x in hub.view("inventory-quality").widgets if x["title"] == "Open nonconformances")
    value = views._words_value(hub, amara, w["type"])

    def held_cell(ref):   # what its row in Open nonconformances says under Held
        [row] = [r for r in views.rows_for(hub, amara, w)[0] if r["id"] == ref.split("/")[1]]
        return value(row, "held")

    flu = _lot_of(hub, "VX-FLU")
    ref = _nc(hub, rana, [flu], code="VX-FLU", description="Fridge alarm overnight: 11 C for 3 hours.")
    key = _read(hub, _lref(flu))["meta"]["key"]
    assert key in held_cell(ref)
    _propose(hub, rana, ref, "scrap")
    nc = _sign(hub, amara, ref, NCW, "dispose", "dispose")
    assert (nc["status"], nc["held"], nc["holds_stock"]) == ("verification", [], False)
    assert _read(hub, _lref(flu))["status"] == "scrapped" and held_cell(ref) in (None, "")
    assert "held at once" in nc["containment"] and [_read(hub, m)["kind"] for m in nc["moves"]] == ["hold", "scrap"]
    # reworked: still held, and listed so, until the rework is verified and it is closed
    gloves = _lot_of(hub, "GL-M")
    ref = _nc(hub, rana, [gloves], code="GL-M", description="Box crushed: some gloves torn.")
    _propose(hub, rana, ref, "rework")
    nc = _sign(hub, amara, ref, NCW, "dispose", "dispose")
    assert (nc["status"], nc["held"], nc["holds_stock"]) == ("rework", [_lref(gloves)], True)
    assert _read(hub, _lref(gloves))["meta"]["key"] in held_cell(ref)
    i = item_for(hub, _run(hub, ref, NCW), "rework-stock")
    hub.engine.claim(rana, i)
    hub.engine.complete(rana, i, {"note": "Torn gloves taken out; the rest inspected."})
    nc = _sign(hub, amara, ref, NCW, "verify", "close")
    assert (nc["status"], nc["held"], nc["holds_stock"]) == ("closed", [], False)
    assert _read(hub, _lref(gloves))["status"] == "available"


def test_at_regulated_held_stock_leaves_quarantine_only_by_a_nonconformance_and_a_rejected_receipt_opens_one(shop):
    from test_rules import _move
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    gloves = _lot_of(hub, "GL-M")
    assert _move(hub, rana, "hold", lot=gloves)["status"] == "posted"   # a hold is free and immediate
    for kind in ("release", "scrap"):
        got = _move(hub, rana, kind, lot=_read(hub, _lref(gloves)))
        assert got["status"] == "rejected" and "only by a nonconformance's disposition" in got["reject_reason"]
    sup, po = _placed(hub, rana, amara)
    gr = _receipt(hub, rana, 20, order=po)
    got = _sign(hub, amara, gr, "inventory-receive", "release", "reject", "Pouches crushed in transit.")
    [nc] = _ncs(hub, receipt=gr)
    ref = f"Nonconformance/{nc['id']}"
    assert (nc["found_in"], nc["status"], nc["reported_by"], nc["held"], nc["holds_stock"], nc["part_code"]) == \
        ("receiving", "open", "dr-amara", [got["lot"]], True, "GZ-10")
    assert nc["description"] == f"Rejected at receiving inspection on {got['meta']['key']}: Pouches crushed in transit."
    _propose(hub, rana, ref, "use-as-is", concession="Inner pouches intact; accepted for non-sterile use only.")
    with pytest.raises(Denied):   # whoever rejected it reported it
        _sign(hub, amara, ref, NCW, "dispose", "dispose")
    nc = _sign(hub, rana, ref, NCW, "dispose", "dispose")
    assert nc["status"] == "verification" and _read(hub, got["lot"])["status"] == "available"
    assert _read(hub, gr)["status"] == "rejected"   # the receipt stays rejected: its line is still to come
    # the views list what is open
    from practicehub import views
    other = _nc(hub, rana, [_lot_of(hub, "VX-FLU")], code="VX-FLU", description="Label smudged.")
    rows = {w["title"]: views.rows_for(hub, amara, w)[0] for w in hub.view("inventory-quality").widgets}
    assert {r["id"] for r in rows["Open nonconformances"]} == {nc["id"], other.split("/")[1]}
    assert [r["step_id"] for r in rows["Nonconformances waiting on someone"]] == ["verify"]   # a wait is no one's


def test_at_regulated_the_morning_check_opens_a_nonconformance_for_stock_it_holds_as_expired(shop):
    hub, rana, amara = shop, M(shop, "rana"), M(shop, "dr-amara")
    _policy(hub, rana, "regulated")
    early = min((x for x in _inv(hub).lots_of(hub, _pref(hub, "VX-FLU"), live=True)), key=lambda x: x["expiry"])
    year = int(early["expiry"][:4])
    hub.engine._now = datetime(year + 1, 1, 5, 7, 0)
    try:
        hub.engine.tick(hub.engine._now)
        [nc] = _ncs(hub, lots=[_lref(early)])
        ref = f"Nonconformance/{nc['id']}"
        assert (nc["found_in"], nc["status"], nc.get("reported_by"), nc["held"], nc["holds_stock"]) == \
            ("other", "open", None, [_lref(early)], True)
        assert nc["description"] == f"VX-FLU lot FL4410 expired on {early['expiry']}: held by the daily expiry check"
        # opened by the clock: nobody reported it, so any quality person signs it; expired stock is never used as is
        nc = _propose(hub, rana, ref, "use-as-is", concession="Still potent.")
        assert nc["status"] == "open" and "expired" in nc["return_reason"]
        _propose(hub, rana, ref, "scrap")
        nc = _sign(hub, rana, ref, NCW, "dispose", "dispose")
        assert nc["status"] == "verification" and _read(hub, _lref(early))["status"] == "scrapped"
    finally:
        hub.engine._now = None


def test_at_basic_nothing_opens_a_nonconformance_and_held_stock_is_released_as_before(shop):
    from test_rules import _move
    hub, rana = shop, M(shop, "rana")
    early = min((x for x in _inv(hub).lots_of(hub, _pref(hub, "VX-FLU"), live=True)), key=lambda x: x["expiry"])
    year = int(early["expiry"][:4])
    hub.engine._now = datetime(year + 1, 1, 5, 7, 0)
    try:
        hub.engine.tick(hub.engine._now)
        assert _read(hub, _lref(early))["status"] == "quarantined"
    finally:
        hub.engine._now = None
    gloves = _lot_of(hub, "GL-M")
    assert _move(hub, rana, "hold", lot=gloves)["status"] == "posted"
    assert _move(hub, rana, "release", lot=_read(hub, _lref(gloves)))["status"] == "posted"
    assert _move(hub, rana, "scrap", 1, lot=_read(hub, _lref(gloves)))["status"] == "posted"
    assert _ncs(hub) == []
    # one opened by hand still works at basic: its own reporter signs (no second person asked for)
    ref = _nc(hub, rana, [_lot_of(hub)])
    _propose(hub, rana, ref, "not-nonconforming", investigation="The seal was intact: a crease, not a tear.")
    nc = _sign(hub, rana, ref, NCW, "dispose-own", "dispose")
    assert nc["status"] == "verification" and _read(hub, nc["lots"][0])["status"] == "available"
    assert _sign(hub, rana, ref, NCW, "verify-own", "close")["status"] == "closed"


def test_a_one_person_shop_rejects_a_receipt_and_disposes_of_it_alone(shop):
    hub, rana = shop, M(shop, "rana")
    _policy(hub, rana, "tracked", signoff="self", inspection=True, nc_required=True)
    ref = _receipt(hub, rana, 10)
    got = _sign(hub, rana, ref, "inventory-receive", "release-own", "reject", "Box wet.")
    [nc] = _ncs(hub, receipt=ref)
    nref = f"Nonconformance/{nc['id']}"
    assert (nc["reported_by"], nc["holds_stock"]) == ("rana", True)
    _propose(hub, rana, nref, "scrap")
    run = _run(hub, nref, NCW)
    assert _step(hub, run, "dispose") == "skipped"
    nc = _sign(hub, rana, nref, NCW, "dispose-own", "dispose")
    assert nc["status"] == "verification" and _read(hub, got["lot"])["status"] == "scrapped"
    assert _sign(hub, rana, nref, NCW, "verify-own", "close")["status"] == "closed"
