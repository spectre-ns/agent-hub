"""Inventory: parts and their bills of materials, the lots that hold them, where they are kept, and the ledger of
stock moves and builds (after InvenTree).

A lot (``StockItem``: one quantity of one part in one place) is never written by a person. Only ``inventory.post``
changes one, in the step that posts a stock move or a build, and it writes on the move or build what it changed
(``entries``: each lot's quantity, status and place before and after). So a lot's quantity is always what its posted
moves left it, and the part's totals are summed from its lots in that same step. A build takes its assembly's bill of
materials from component lots and makes the assembly's lot or serials, each knowing what went into it.

What needs a signature first is the inventory policy in force (``inventory.policy``): basic (a corner store: nothing
is signed), tracked (a small clinic: adjustments, write-offs and releases are signed) or regulated (ISO 13485). What is
tracked (lots, serials, expiry) is each part's own choice. With no policy signed, the module's own basic policy holds.

A move is checked before anyone signs it (``inventory.check`` writes the plan onto it), and posted after
(``inventory.post`` plans it again and refuses when the stock changed since: a signature covers only what was checked).
A refusal is a result, not an error: the move goes back to its author with the reason in words."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

LEVELS = ("basic", "tracked", "regulated")
SIGNOFF = ("none", "self", "second")
FEFO = ("off", "suggest", "enforce")
# Each level's switches. A policy may set a switch stricter than its level, never looser (FLOORS): a tracked clinic
# run by one person signs its own changes (``self``); a regulated one never does.
PRESETS = {
    "basic": {"signoff": "none", "part_approval": False, "po_required": False, "approved_suppliers_only": False,
              "inspection": False, "nc_required": False, "fefo": "off", "count_tolerance_pct": None,
              "over_receipt_pct": None, "default_tracking": "none", "exact_genealogy": False},
    "tracked": {"signoff": "second", "part_approval": False, "po_required": False, "approved_suppliers_only": False,
                "inspection": False, "nc_required": False, "fefo": "suggest", "count_tolerance_pct": 2,
                "over_receipt_pct": 5, "default_tracking": "lot", "exact_genealogy": False},
    "regulated": {"signoff": "second", "part_approval": True, "po_required": True, "approved_suppliers_only": True,
                  "inspection": True, "nc_required": True, "fefo": "enforce", "count_tolerance_pct": 0,
                  "over_receipt_pct": 0, "default_tracking": "lot", "exact_genealogy": True},
}
FLOORS = {**PRESETS, "tracked": {**PRESETS["tracked"], "signoff": "self"}}
SWITCHES = tuple(PRESETS["basic"])
SWITCH_WORDS = {"signoff": "sign-off", "part_approval": "part approval", "po_required": "a purchase order for every "
                "receipt", "approved_suppliers_only": "approved suppliers only", "inspection": "receiving inspection",
                "nc_required": "a nonconformance for held stock", "fefo": "first expiry, first out",
                "count_tolerance_pct": "the count tolerance", "over_receipt_pct": "the over-receipt tolerance",
                "exact_genealogy": "exact genealogy (each serial a build makes names the serials in it)"}

KINDS = ("receive", "issue", "transfer", "count", "adjust", "hold", "release", "scrap", "return")
LIVE = ("available", "quarantined", "inspection")  # a lot with stock in it
GONE = {"depleted", "scrapped", "returned", "built-in"}  # nothing of it left to move
HOLDING = {"quarantine", "reject"}                 # locations that hold stock nobody may use


class Refused(Exception):
    """A move the ledger will not post; the message says why, in words, to the move's author."""


# ------------------------------------------------------------------ the policy in force
def effective(rec: dict | None) -> dict:
    """A policy record's switches: its level's, with what it sets itself over them."""
    rec = rec or {}
    level = rec.get("level") if rec.get("level") in LEVELS else "basic"
    out = {**PRESETS[level], "level": level}
    out.update({k: rec[k] for k in SWITCHES if rec.get(k) not in (None, "")})
    return out


def _looser(k: str, a, b) -> bool:
    """Whether switch ``k`` set to ``a`` asks less than ``b``."""
    if k == "signoff":
        return SIGNOFF.index(a) < SIGNOFF.index(b)
    if k == "fefo":
        return FEFO.index(a) < FEFO.index(b)
    if k in ("count_tolerance_pct", "over_receipt_pct"):
        return b is not None and (a is None or _dec(a) > _dec(b))
    if k == "default_tracking":
        return False
    return bool(b) and not a


def policy_problems(rec: dict) -> list[str]:
    """Why a policy cannot come into force: a switch looser than its level allows."""
    level = rec.get("level")
    if level not in LEVELS:
        return [f"say which level it is: {', '.join(LEVELS)}"]
    pol, floor = effective(rec), FLOORS[level]
    out = []
    for k in SWITCHES:
        if _looser(k, pol[k], floor[k]):
            out.append(f"{level} needs {SWITCH_WORDS[k]} at least {_show(floor[k])}; this policy says {_show(pol[k])}")
    return out


def loosens(new: dict, old: dict) -> bool:
    return any(_looser(k, new[k], old[k]) for k in SWITCHES)


def _show(v) -> str:
    if v is True:
        return "on"
    if v is False:
        return "off"
    return "none" if v is None else (f"{_say(v)}%" if isinstance(v, (int, float, Decimal)) else str(v))


def policy_in_force(hub) -> dict:
    """The switches in force: the signed policy (while it is being revised, its last signed version), else basic.
    ``ref`` says which policy, empty for the module's own."""
    for rec in hub.records.search("InventoryPolicy", limit=None):
        ref = f"InventoryPolicy/{rec['id']}"
        if rec.get("status") == "in-force":
            return {**effective(rec), "ref": ref}
        if rec.get("status") in ("draft", "in-review"):
            prior = _last_in_force(hub, ref)
            if prior:
                return {**effective(prior), "ref": ref}
    return {**effective(None), "ref": ""}


def _last_in_force(hub, ref: str) -> dict | None:
    return next((v for v in _versions(hub, ref) if v.get("status") == "in-force"), None)


# ------------------------------------------------------------------ records the ledger reads
PLACES = Decimal("0.001")  # a quantity's places: the types keep 3
ZERO = Decimal("0.000")


def _dec(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _qty(x) -> Decimal:
    """A quantity, exact to its 3 places (nothing is 0)."""
    if x in (None, ""):
        return ZERO
    try:
        d = _dec(x)
    except (InvalidOperation, ValueError):
        raise Refused(f"{x!r} is not a quantity") from None
    if not d.is_finite():
        raise Refused(f"{x!r} is not a quantity")
    return d.quantize(PLACES, rounding=ROUND_HALF_UP) + 0


def _say(x) -> str:
    """A quantity in words: 25, 2.5 (no trailing zeros)."""
    try:
        return f"{_qty(x).normalize():f}"
    except Refused:
        return str(x)


def _line(lot, part, quantity, status, location, baseline, **more) -> dict:
    """One ledger line: a lot's quantity, status, place and count baseline, each (before, after)."""
    (qb, qa), (sb, sa), (lb, la), (bb, ba) = quantity, status, location, baseline
    return {"lot": lot, "part": part, "quantity_before": qb, "quantity_after": qa, "status_before": sb,
            "status_after": sa, "location_before": lb, "location_after": la, "baseline_before": bb,
            "baseline_after": ba, **more}


def _ref(v):
    """What a line's value says, for comparing: a reference by what it names, a blank as None."""
    from practicehub.schema import ref_of
    if v in (None, ""):
        return None
    return ref_of(v) or v if isinstance(v, dict) else v


def _read(hub, ref, rtype: str, what: str) -> dict:
    ref = str(ref or "")
    if not ref.startswith(rtype + "/"):
        raise Refused(f"say which {what}")
    rec = hub.records.read(rtype, ref.split("/", 1)[1])
    if rec is None:
        raise Refused(f"there is no {what} {ref}")
    return rec


def _label(hub, entries: list[dict]) -> str:
    """What a move moves, in a few words for its title: the part's code and its lot or serial numbers."""
    def of(e):  # (part code, lot number, serial) of one ledger line
        if e.get("lot"):
            rec = _location(hub, e["lot"]) or {}
            return rec.get("part_code") or "", rec.get("lot") or "", rec.get("serial") or ""
        return (_location(hub, e["part"]) or {}).get("code") or "", e.get("lot_number") or "", e.get("serial") or ""
    code, number, _ = of(entries[0])
    serials = [serial for _, _, serial in map(of, entries) if serial]
    if serials:
        more = f" and {len(serials) - 3} more" if len(serials) > 3 else ""
        return f"{code} serial{'s' if len(serials) > 1 else ''} {', '.join(serials[:3])}{more}".strip()
    return f"{code} lot {number}".strip() if number else code


def _name(rec: dict) -> str:
    t = rec.get("resourceType")
    if t == "Part":
        return f"{rec.get('code', '')} {rec.get('name', '')}".strip()
    if t == "StockItem":
        tag = rec.get("serial") and f"serial {rec['serial']}" or rec.get("lot") and f"lot {rec['lot']}" or "untracked"
        return f"the {tag} stock"
    return str(rec.get("name") or rec.get("id"))


def _stock_name(lot: dict) -> str:
    """A lot or serial as a person names it: GZ-10 lot GZ2291, MON-1 serial M1."""
    tag = lot.get("serial") and f"serial {lot['serial']}" or lot.get("lot") and f"lot {lot['lot']}" or "(untracked)"
    return f"{lot.get('part_code') or lot.get('part')} {tag}"


def part_in_use(hub, part: dict) -> dict | None:
    """The part as it may be used now: active, or its last active version while it is revised. None when it may not
    be stocked (a draft never approved, or obsolete)."""
    if part.get("status") == "active":
        return part
    if part.get("status") in ("draft", "in-review"):
        last = next((v for v in _versions(hub, f"Part/{part['id']}") if v.get("status") == "active"), None)
        return {**last, "id": part["id"]} if last else None
    return None


def _versions(hub, ref: str) -> list[dict]:
    """A record's versions, newest first (what it said each time it was written)."""
    rtype, rid = ref.split("/", 1)
    from practicehub.store import DESC
    return [r.get("data") or {} for r in hub.db.record_versions.find({"type": rtype, "id": rid},
                                                                    sort=[("version", DESC)])]


def lots_of(hub, part_ref: str, live: bool = False, cache: dict | None = None) -> list[dict]:
    """A part's lots and serials, read in one go (``live``: only those with stock in it). ``cache``: one planning's
    reads, so a build of many lines reads each part's lots once."""
    key = (part_ref, live)
    if cache is not None and key in cache:
        return cache[key]
    refs = [row["from_ref"] for row in hub.db.links.find({"to_ref": part_ref, "rel": "lot-of"}, fields=["from_ref"])]
    got = hub.records.read_many(refs)
    out = [got[r] for r in refs if r in got and (not live or got[r].get("status") in LIVE)]
    if cache is not None:
        cache[key] = out
    return out


def expired(lot: dict, today: str) -> bool:
    return bool(lot.get("expiry")) and str(lot["expiry"]) < today


def _place(hub, ref) -> dict:
    loc = _read(hub, ref, "Location", "location")
    if loc.get("structural"):
        raise Refused(f"{loc.get('name')} groups other locations and holds no stock: choose one inside it")
    return loc


def _purpose(loc: dict | None) -> str:
    return (loc or {}).get("purpose") or "storage"


# ------------------------------------------------------------------ the plan
def plan(hub, move: dict, pol: dict, today: str) -> dict:
    """What posting ``move`` would do, or Refused. ``entries``: its ledger lines (``_line``), one per lot it touches,
    each with its quantity, status, place and count baseline before and after (``lot`` empty for a lot it makes).
    ``signoff``: why it needs a signature first, in words ("" when it posts at once)."""
    kind = move.get("kind")
    if kind not in KINDS:
        raise Refused(f"say what kind of move it is: {', '.join(KINDS)}")
    q = move.get("quantity")
    some = q not in (None, "")
    signoff, note = "", ""
    if kind == "receive":
        return _plan_receive(hub, move, pol, today)
    lot = _read(hub, move.get("lot"), "StockItem", "stock (the lot or serial)")
    ref = f"StockItem/{lot['id']}"
    part = _read(hub, lot.get("part"), "Part", "part")
    st, have, here = lot.get("status"), _qty(lot.get("quantity")), lot.get("location") or ""
    base = _qty(lot.get("count_baseline") if lot.get("count_baseline") is not None else have)
    name = _name(lot)
    if st in GONE:
        raise Refused(f"{name} of {_name(part)} is {st}: nothing of it is left to move")
    whole = not some or _qty(q) == have
    if kind != "count" and kind != "adjust":
        if some and _qty(q) <= 0:
            raise Refused("the quantity must be more than nothing")
        if some and _qty(q) > have:
            raise Refused(f"only {_say(have)} of {_name(part)} is in {name}; this moves {_say(q)}")
    take = _qty(q) if some else have
    entry = _line(ref, lot["part"], (have, have), (st, st), (here, here), (base, base))
    entries = [entry]

    def split(status: str, where: str) -> None:
        if lot.get("serial"):
            raise Refused(f"{name} is one serial number: it moves whole")
        share = _qty(take * base / have) if have else ZERO
        entry["quantity_after"] = _qty(have - take)
        entry["baseline_after"] = _qty(base - share)
        entries.append(_line("", lot["part"], (ZERO, take), ("", status), ("", where), (ZERO, share), parent=ref,
                             lot_number=lot.get("lot") or "", supplier_lot=lot.get("supplier_lot") or "",
                             expiry=lot.get("expiry") or "", part_revision=lot.get("part_revision")))

    if kind == "issue":
        if st != "available":
            raise Refused(f"{name} is {st}: only available stock is issued")
        if expired(lot, today):
            raise Refused(f"{name} expired on {lot['expiry']}: expired stock is not issued; hold it or write it off")
        first = _earlier(hub, lot, today)
        if first and pol["fefo"] == "enforce":
            raise Refused(f"{_name(first)} of {_name(part)} expires first ({first['expiry']}): issue that first")
        if first and pol["fefo"] == "suggest":
            note = f"{_name(first)} expires first ({first['expiry']})"
        entry["quantity_after"] = _qty(have - take)
        entry["baseline_after"] = max(base - take, ZERO)  # what was issued is not missing at the next count
        entry["status_after"] = "depleted" if have - take <= 0 else st
    elif kind == "transfer":
        to = _place(hub, move.get("location"))
        to_ref = f"Location/{to['id']}"
        if to_ref == here:
            raise Refused(f"{name} is already in {to.get('name')}")
        if st == "quarantined" and _purpose(to) not in HOLDING:
            raise Refused(f"{name} is held: it leaves quarantine only by a signed release")
        if st != "quarantined" and _purpose(to) in HOLDING:
            raise Refused(f"{to.get('name')} keeps held stock: hold {name} instead (a hold may name where it goes)")
        if st == "available" and expired(lot, today):
            raise Refused(f"{name} expired on {lot['expiry']}: expired stock is not moved to storage; hold it")
        if whole:
            entry["location_after"] = to_ref
        else:
            holders = _holding_ncs(hub, ref) if st == "quarantined" else []
            if holders:
                raise Refused(f"{name} is held by {_key(holders[0])}: it moves whole until that nonconformance "
                              "disposes of it")
            split(st, to_ref)
    elif kind in ("count", "adjust"):
        if not some or _qty(q) < 0:
            raise Refused("say how many there are (0 or more)")
        after = _qty(q)
        if lot.get("serial") and after not in (0, 1):
            raise Refused(f"{name} is one serial number: it counts 1 or 0")
        entry["quantity_after"] = after
        if after <= 0 and st == "available":
            entry["status_after"] = "depleted"
        if kind == "adjust":
            entry["baseline_after"] = after
            signoff = "an adjustment changes stock without a count"
        else:
            tol = pol["count_tolerance_pct"]
            drift = abs(after - base) / base * 100 if base else Decimal(0 if after == 0 else 100)
            if pol["signoff"] != "none" and tol is not None and drift > _dec(tol):
                since = "" if base == have else \
                    f" (the counts since it was last set to {_say(base)} share one tolerance)"
                signoff = (f"counted {_say(after)} against {_say(base)}: {drift:.1f}% off{since}, beyond the "
                           f"{_say(tol)}% a count may change without a signature")
                entry["baseline_after"] = after  # a signed count is the new baseline
    elif kind == "hold":
        if st not in ("available", "inspection"):
            raise Refused(f"{name} is {st}: only stock in use or in inspection is held")
        where = here
        if move.get("location"):
            to = _place(hub, move.get("location"))
            if _purpose(to) not in HOLDING:
                raise Refused(f"{to.get('name')} is not a quarantine location: leave it empty to hold the stock where "
                              "it is")
            where = f"Location/{to['id']}"
        if whole:
            entry["status_after"], entry["location_after"] = "quarantined", where
        else:
            split("quarantined", where)
    elif kind == "release":
        receipt, authority = _ref_text(lot.get("receipt")), _ref_text(move.get("authority"))
        by_receipt = bool(receipt) and authority == receipt
        by_nc = _is_nc(hub, authority)
        if st == "inspection" and not by_receipt:
            raise Refused(f"{name} is in inspection: it is released by its goods receipt, once every required test "
                          "has passed")
        if st not in ("quarantined", "inspection"):
            raise Refused(f"{name} is {st}: only held stock is released")
        if expired(lot, today):
            raise Refused(f"{name} expired on {lot['expiry']}: expired stock is not released; write it off")
        if not whole:
            raise Refused(f"{name} is released whole; hold the rest apart first")
        if receipt and not by_receipt:
            why = _receipt_holds(hub, receipt, name, by_nc)
            if why:
                raise Refused(why)
        _nc_guard(hub, ref, name, authority, pol, st)
        where = here
        if move.get("location"):
            to = _place(hub, move.get("location"))
            if _purpose(to) in HOLDING:
                raise Refused(f"{to.get('name')} keeps held stock: release {name} into storage")
            where = f"Location/{to['id']}"
        elif _purpose(_location(hub, here)) in HOLDING:
            raise Refused(f"{name} is in a quarantine location: say where it goes once released")
        entry["status_after"], entry["location_after"] = "available", where
        signoff = "" if by_receipt or by_nc else "a release puts held stock back into use"   # signed on its record
    elif kind in ("scrap", "return"):
        authority = _ref_text(move.get("authority"))
        by_nc = _is_nc(hub, authority)
        if st == "quarantined" or by_nc:
            _nc_guard(hub, ref, name, authority, pol, st)
        gone = "scrapped" if kind == "scrap" else "returned"
        entry["quantity_after"] = _qty(have - take)
        entry["baseline_after"] = max(base - take, ZERO)
        if have - take <= 0:
            entry["status_after"] = gone
        signoff = "" if by_nc else "a write-off takes stock away without an issue" if kind == "scrap" else \
            "a return sends stock back to its supplier"   # a nonconformance's disposition is signed on it
    if pol["signoff"] == "none":
        signoff = ""
    return {"kind": kind, "entries": entries, "signoff": signoff, "note": note}


def _location(hub, ref) -> dict | None:
    """The record ``ref`` names (a location, a lot, a part), or None."""
    return hub.records.read(*str(ref).split("/", 1)) if ref and "/" in str(ref) else None


def _earlier(hub, lot: dict, today: str, taken: dict | None = None, cache: dict | None = None) -> dict | None:
    """An available, unexpired lot of the same part that expires before this one: the one to issue first.
    ``taken``: what the same posting takes from each lot (a lot it empties is not one to use first)."""
    if not lot.get("expiry"):
        return None
    best = None
    for other in lots_of(hub, lot["part"], live=True, cache=cache):
        if other["id"] == lot["id"] or other.get("status") != "available" or not other.get("expiry"):
            continue
        left = _qty(other.get("quantity")) - (taken or {}).get(f"StockItem/{other['id']}", ZERO)
        if expired(other, today) or left <= 0:
            continue
        if str(other["expiry"]) < str(lot["expiry"]) and (best is None or other["expiry"] < best["expiry"]):
            best = other
    return best


def _plan_receive(hub, move: dict, pol: dict, today: str) -> dict:
    """A delivery: one lot (or a line per serial). On a goods receipt (the move's ``authority``) the receipt is
    checked as the policy asks (``receipt_check``) and, when the policy inspects what comes in, the stock waits in
    inspection. Without one it comes in only under a policy that asks for none of that."""
    part = _read(hub, move.get("part"), "Part", "part")
    use = part_in_use(hub, part)
    if use is None:
        raise Refused(f"{_name(part)} is {part.get('status')}: only a part in use is received")
    entries = _new_stock(hub, part, use, move, today, "received", "receive into storage or receiving, then hold it")
    by, note = _ref_text(move.get("authority")), ""
    if by.startswith("GoodsReceipt/"):
        gr = _read(hub, by, "GoodsReceipt", "goods receipt")
        receipt_check(hub, gr, part, pol, today)
        if pol["inspection"]:
            for e in entries:
                e["status_after"] = "inspection"
            note = "it waits in inspection until its goods receipt releases it"
    else:
        asks = [words for k, words in (("po_required", "against a placed purchase order"),
                                       ("approved_suppliers_only", "from an approved supplier"),
                                       ("inspection", "inspected before it is used")) if pol.get(k)]
        if asks:
            raise Refused(f"under the policy in force a delivery comes in only on a goods receipt ({'; '.join(asks)}): "
                          "receive it on one")
    return {"kind": "receive", "entries": entries, "signoff": "", "note": note}


def _new_stock(hub, part: dict, use: dict, rec: dict, today: str, verb: str, instead: str) -> list[dict]:
    """The ledger lines for the stock a delivery or a build brings in (``rec``'s quantity, location, lot number,
    serials and expiry): one lot, or one line per serial number. ``use`` is the part as it may be used now."""
    q = rec.get("quantity")
    if q in (None, "") or _qty(q) <= 0:
        raise Refused("the quantity must be more than nothing")
    q = _qty(q)
    to = _place(hub, rec.get("location"))
    if _purpose(to) in HOLDING:
        raise Refused(f"{to.get('name')} keeps held stock: {instead}")
    tracking = use.get("tracking") or "none"
    serials = [s.strip() for s in str(rec.get("serials") or "").replace(",", "\n").splitlines() if s.strip()]
    lot_number = str(rec.get("lot_number") or "").strip()
    if tracking == "serial":
        if q != q.to_integral_value() or len(serials) != int(q):
            raise Refused(f"{_name(part)} is tracked by serial number: give one for each of the {_say(q)} {verb} "
                          f"({len(serials)} given)")
        if len(set(serials)) != len(serials):
            raise Refused("a serial number is given twice")
        taken = sorted({lot.get("serial") for lot in lots_of(hub, f"Part/{part['id']}")} & set(serials))
        if taken:
            raise Refused(f"{_name(part)} already has serial number {', '.join(taken)}")
    elif serials:
        raise Refused(f"{_name(part)} is not tracked by serial number: leave the serial numbers empty")
    expiry = str(rec.get("expiry") or "")
    if use.get("shelf_life_days") and not expiry:
        raise Refused(f"{_name(part)} has a shelf life: give the expiry date on the label")
    if expiry and expiry < today:
        raise Refused(f"it expired on {expiry}: expired stock is not taken into use")
    part_ref, where, status = f"Part/{part['id']}", f"Location/{to['id']}", "available"
    one = {"parent": "", "lot_number": lot_number, "supplier_lot": str(rec.get("supplier_lot") or ""),
           "expiry": expiry, "part_revision": use.get("revision")}
    if tracking == "serial":
        return [_line("", part_ref, (ZERO, _qty(1)), ("", status), ("", where), (ZERO, _qty(1)), serial=s, **one)
                for s in serials]
    return [_line("", part_ref, (ZERO, q), ("", status), ("", where), (ZERO, q), **one)]


# ------------------------------------------------------------------ builds
def _ref_text(v) -> str:
    """A reference as stored ("Part/7", or ``{"reference": "Part/7"}``), as its text ("" for none)."""
    r = _ref(v)
    return r if isinstance(r, str) else ""


def _code(rec: dict | None) -> str:
    rec = rec or {}
    return rec.get("code") or rec.get("part_code") or str(rec.get("id") or "")


def _fefo_key(lot: dict) -> tuple:
    """The order a build takes a part's lots in: the first to expire first (lots with no expiry last), then the
    oldest."""
    return (str(lot.get("expiry") or "9999-12-31"), str(lot.get("received") or ""), lot["id"])


def plan_build(hub, build: dict, pol: dict, today: str) -> dict:
    """What posting a build would do, or Refused with every reason at once. Each line of the assembly's bill of
    materials (as last approved: ``part_in_use``) needs its quantity times the build's. The lots the build names
    (``consume``) are used as named; the rest of each part comes from its available lots, the first to expire first,
    a serial whole. ``entries``: the ledger lines (``_line``) of the lots it makes (a receipt's), then of each
    component lot it takes from (an issue's); ``contains``: for each lot it makes, the component lots in it. What it
    makes expires no later than the first of what went into it (that date, when the build gives none). ``signoff``:
    why it is signed first ("" when it posts at once): when the policy inspects what comes into stock, the build's
    record is that inspection."""
    part = _read(hub, build.get("part"), "Part", "assembly (the part it makes)")
    use = part_in_use(hub, part)
    if use is None:
        raise Refused(f"{_name(part)} is {part.get('status')}: only a part in use is built")
    lines = [r for r in use.get("bom") or [] if isinstance(r, dict) and _ref_text(r.get("part"))]
    if not lines:
        raise Refused(f"{_name(part)} has no approved bill of materials: say what goes into it on its page")
    problems: list[str] = []
    cache: dict = {}
    if build.get("quantity") in (None, ""):
        raise Refused("say how many it makes")
    n = _qty(build.get("quantity"))
    if n <= 0:
        raise Refused("the quantity must be more than nothing")
    need: dict[str, Decimal] = {}
    for r in lines:
        cref = _ref_text(r.get("part"))
        each = _qty(r.get("quantity"))
        if each <= 0:
            problems.append(f"its bill of materials gives no quantity of {cref}")
        need[cref] = need.get(cref, ZERO) + _qty(each * n)
    comps: dict[str, dict] = {}
    for cref in need:
        comp = _location(hub, cref)
        if comp is None:
            problems.append(f"{cref} in its bill of materials no longer exists")
            continue
        cuse = part_in_use(hub, comp)
        if cuse is None:
            problems.append(f"{_name(comp)} is {comp.get('status')}: only a part in use goes into a build")
        elif (cuse.get("tracking") or "none") == "serial" and need[cref] != need[cref].to_integral_value():
            problems.append(f"{_name(comp)} is tracked by serial number: the build needs {_say(need[cref])} of it")
        comps[cref] = comp

    # the serials it makes, as the build gives them (what a row's ``into`` may name)
    made = [x.strip() for x in str(build.get("serials") or "").replace(",", "\n").splitlines() if x.strip()] \
        if (use.get("tracking") or "none") == "serial" else []
    lots: dict[str, dict] = {}
    taken: dict[str, Decimal] = {}
    named: dict[str, Decimal] = {}
    uses: list[tuple[str, Decimal, str]] = []    # (lot, quantity, the serial it goes into or "")
    chosen: list[str] = []                       # the lots it names
    note = ""
    for i, row in enumerate(build.get("consume") or [], 1):
        lref = _ref_text((row or {}).get("lot"))
        lot = _location(hub, lref) if lref.startswith("StockItem/") else None
        if lot is None:
            problems.append(f"row {i} of the stock to use: say which lot or serial")
            continue
        lots[lref] = lot
        what = _stock_name(lot)
        if lot.get("part") not in need:
            problems.append(f"{what} is not in the bill of materials of {_code(part)}")
            continue
        st, have = lot.get("status"), _qty(lot.get("quantity"))
        if st != "available":
            problems.append(f"{what} is {st}: only available stock goes into a build")
            continue
        if expired(lot, today):
            problems.append(f"{what} expired on {lot['expiry']}: expired stock is not used")
            continue
        q = row.get("quantity")
        if lot.get("serial"):
            if q not in (None, "") and _qty(q) != 1:
                problems.append(f"{what} is one serial number: it goes in whole")
                continue
            q = _qty(1)
        elif q in (None, ""):
            q = min(have - taken.get(lref, ZERO), need[lot["part"]] - named.get(lot["part"], ZERO))
        q = _qty(q)
        if q <= 0:
            continue
        into = str(row.get("into") or "").strip()
        if into and into not in made:
            problems.append(f"{into} is not a serial number this build makes"
                            + (f" ({', '.join(made)})" if made else " (it makes no serial numbers)"))
            continue
        taken[lref] = taken.get(lref, ZERO) + q
        named[lot["part"]] = named.get(lot["part"], ZERO) + q
        if taken[lref] > have:
            problems.append(f"only {_say(have)} is in {what}; this build takes {_say(taken[lref])}")
        uses.append((lref, q, into))
        chosen.append(lref)
    for cref, got in named.items():
        if got > need[cref]:
            problems.append(f"it names {_say(got)} of {_code(comps.get(cref))}; the build needs {_say(need[cref])}")

    # the rest, from the lots that expire first
    short = []
    for cref, want in need.items():
        rest = want - named.get(cref, ZERO)
        if rest <= 0 or cref not in comps:
            continue
        for lot in sorted(lots_of(hub, cref, live=True, cache=cache), key=_fefo_key):
            lref = f"StockItem/{lot['id']}"
            left = _qty(lot.get("quantity")) - taken.get(lref, ZERO)
            if lot.get("status") != "available" or expired(lot, today) or left <= 0:
                continue
            if lot.get("serial") and rest < 1:
                break
            q = _qty(1) if lot.get("serial") else min(left, rest)
            lots[lref] = lot
            taken[lref] = taken.get(lref, ZERO) + q
            uses.append((lref, q, ""))
            rest -= q
            if rest <= 0:
                break
        if rest > 0:
            short.append(f"{_say(want)} × {_code(comps[cref])} ({_say(want - rest)} available)")
    if short:
        problems.append("short: " + ", ".join(short))

    # first expiry, first out: a named lot passes over one that expires first only if this build empties that one
    for lref in dict.fromkeys(chosen):
        first = _earlier(hub, lots[lref], today, taken, cache)
        if first and pol["fefo"] == "enforce":
            problems.append(f"{_stock_name(first)} expires first ({first['expiry']}): use that first")
        elif first and pol["fefo"] == "suggest" and not note:
            note = f"{_stock_name(first)} expires first ({first['expiry']})"

    # a serial goes into one unit: with several made, exact genealogy says which
    if len(made) > 1:
        loose = [_stock_name(lots[lref]) for lref, _, into in uses if not into and lots[lref].get("serial")]
        if loose and pol.get("exact_genealogy"):
            problems.append(f"{', '.join(loose)} {'is one serial' if len(loose) == 1 else 'are serials'} and this "
                            f"build makes {len(made)} ({', '.join(made)}): say which each goes into (the stock to "
                            f"use, per row), or build one at a time")

    # what it makes expires no later than the first of what goes into it
    dates = sorted((str(lots[lref]["expiry"]), lref) for lref in taken if lots[lref].get("expiry"))
    data = {**build, "location": build.get("location") or use.get("default_location")}
    if dates:
        first_date, first_ref = dates[0]
        if not data.get("expiry"):
            data["expiry"] = first_date
        elif str(data["expiry"]) > first_date:
            problems.append(f"{_stock_name(lots[first_ref])} in it expires on {first_date}: give that date or earlier "
                            f"as its expiry")
    try:
        outputs = _new_stock(hub, part, use, data, today, "made", "build into storage, then hold it")
    except Refused as exc:      # what it would make is wrong: say so with the rest
        outputs = []
        problems.insert(0, str(exc))
    if problems:
        raise Refused("; ".join(problems))

    issues = []
    for lref, q in taken.items():
        lot = lots[lref]
        st, have, here = lot.get("status"), _qty(lot.get("quantity")), lot.get("location") or ""
        base = _qty(lot.get("count_baseline") if lot.get("count_baseline") is not None else have)
        after = _qty(have - q)
        to = "built-in" if lot.get("serial") else ("depleted" if after <= 0 else st)
        issues.append(_line(lref, lot["part"], (have, after), (st, to), (here, here), (base, max(base - q, ZERO))))
    contains = []
    for e in outputs:   # what went into each: a row tied to a serial goes into that one only, the rest into each
        rows: dict[str, Decimal | None] = {}
        for lref, q, into in uses:
            if into and into != e.get("serial"):
                continue
            share = q if (into or len(outputs) == 1) else None
            if share is None or (lref in rows and rows[lref] is None):
                rows[lref] = None       # shared among those it makes: how much went into each is not known
            else:
                rows[lref] = rows.get(lref, ZERO) + share
        contains.append([{"lot": lref, **({"quantity": q} if q is not None else {})} for lref, q in rows.items()])
    bom = [{"part": _ref_text(r.get("part")), "code": _code(comps.get(_ref_text(r.get("part")))),
            "quantity": _qty(r.get("quantity")), **({"designators": r["designators"]} if r.get("designators") else {})}
           for r in lines]
    signoff = "" if pol["signoff"] == "none" or not pol["inspection"] else \
        "the policy inspects what comes into stock: a build is signed before what it makes is used"
    return {"kind": "build", "entries": outputs + issues, "contains": contains, "signoff": signoff, "note": note,
            "revision": use.get("revision"), "bom": bom, "outputs": len(outputs)}


def plan_any(hub, ref: str, rec: dict, pol: dict, today: str) -> dict:
    """The plan for what a run walks: a build or a stock move."""
    return plan_build(hub, rec, pol, today) if ref.startswith("Build/") else plan(hub, rec, pol, today)


# ------------------------------------------------------------------ posting
def _same(planned: list[dict], checked: list[dict]) -> bool:
    """Whether the stock is as it was when the move was checked: each lot's quantity, status and place before, and
    what the move does to them."""
    keys = ("lot", "quantity_before", "quantity_after", "status_before", "status_after", "location_before",
            "location_after", "baseline_before", "baseline_after")
    return [{k: _ref(e.get(k)) for k in keys} for e in planned] == \
        [{k: _ref(e.get(k)) for k in keys} for e in (checked or [])]


def post(hub, actor: dict, run_id: str, ref: str, move: dict, p: dict, pol: dict, authority: str = "") -> list[str]:
    """Write the plan: the lots, the move's (or build's) ledger lines with its place in the ledger, and the parts'
    totals. A lot a build makes knows the build and what went into it; a lot split from one a build made knows that
    build too. Returns the lots written."""
    lots, parts, today, new = [], set(), _today(hub), []
    build = p["kind"] == "build"
    for i, e in enumerate(p["entries"]):
        values = {"quantity": e["quantity_after"], "status": e["status_after"], "location": e["location_after"],
                  "count_baseline": e["baseline_after"]}
        parts.add(e["part"])
        if e["lot"]:
            hub.update_record(actor, e["lot"], values, run_id=run_id)
        else:
            part = _read(hub, e["part"], "Part", "part")
            tracking = (part_in_use(hub, part) or part).get("tracking") or "none"
            number = e.get("lot_number") or ("" if tracking == "none" or e.get("serial") else
                                              f"LOT-{hub.db.next_seq('inventory.lot'):05d}")
            whole = _location(hub, e["parent"]) if e.get("parent") else None
            made = hub.create_record(actor, "StockItem", {
                **values, "part": e["part"], "part_code": part.get("code") or "", "lot": number,
                "serial": e.get("serial") or "",
                "supplier_lot": e.get("supplier_lot") or "", "expiry": e.get("expiry") or None,
                "part_revision": e.get("part_revision"), "parent": e.get("parent") or None,
                **({"built_by": ref, "contains": p["contains"][i]} if build else
                   {"built_by": whole["built_by"]} if (whole or {}).get("built_by") else {}),
                **({"receipt": authority} if authority.startswith("GoodsReceipt/") and not whole else
                   {"receipt": whole["receipt"]} if (whole or {}).get("receipt") else {}),
                "received": move.get("moved") or move.get("built") or today}, run_id=run_id, start_workflow=False)
            e["lot"], e["lot_number"] = f"StockItem/{made['id']}", number
            new.append(e["lot"])
        lots.append(e["lot"])
    first = p["entries"][0]
    done = {"policy": pol.get("ref") or f"module default ({pol['level']})", "level": pol["level"],
            **({"authority": authority} if authority else {}), "reject_reason": "",
            "posted_seq": hub.db.next_seq("inventory.posted")}
    if build:
        hub.update_record(actor, ref, {
            **({} if move.get("built") else {"built": today}),  # the day it posted, when it gave none
            "entries": p["entries"], "made": new, "makes": _label(hub, p["entries"][:p["outputs"]]),
            "part_revision": p["revision"], "bom_used": p["bom"], **done}, run_id=run_id)
    else:
        hub.update_record(actor, ref, {
            "entries": p["entries"], "lot": move.get("lot") or first["lot"], "stock": _label(hub, p["entries"]),
            "before_quantity": first["quantity_before"], "after_quantity": first["quantity_after"], **done},
            run_id=run_id)
    for part in sorted(parts):
        hub.update_record(actor, part, totals(hub, part, today), run_id=run_id)
    return lots


def totals(hub, part_ref: str, today: str) -> dict:
    """A part's stock, summed from its lots: on hand (every lot with stock in it), available (in use: not held, not
    waiting for inspection, not expired) and held."""
    on_hand = available = held = ZERO
    for lot in lots_of(hub, part_ref):
        q, st = _qty(lot.get("quantity")), lot.get("status")
        if st in LIVE:
            on_hand += q
        if st == "quarantined":
            held += q
        if st == "available" and not expired(lot, today):
            available += q
    return {"on_hand": on_hand, "available": available, "quarantined": held}


def ledger_problems(hub, lot_ref: str) -> list[str]:
    """Where a lot's history does not add up: its posted moves and builds, in order, must take it from nothing to what
    it holds now, each starting where the one before left it. Empty when it adds up. The moves and builds are found by
    their lines' links to the lot."""
    lines = []
    for mref in sorted({row["from_ref"] for row in hub.db.links.find({"to_ref": lot_ref, "rel": "entry-lot"})}):
        m = hub.records.read(*mref.split("/", 1))
        if m is None or m.get("status") != "posted":
            continue
        for e in m.get("entries") or []:
            if _ref(e.get("lot")) == lot_ref:
                lines.append((int(m.get("posted_seq") or 0), mref, e))
    lines.sort(key=lambda x: (x[0], x[1]))
    lot = hub.records.read(*lot_ref.split("/", 1)) or {}
    at, out = ZERO, []
    for _, mid, e in lines:
        if _qty(e.get("quantity_before")) != at:
            out.append(f"{mid} starts from {_say(e.get('quantity_before'))}, not {_say(at)}")
        at = _qty(e.get("quantity_after"))
    if at != _qty(lot.get("quantity")):
        out.append(f"its posted moves leave {_say(at)}; it holds {_say(lot.get('quantity'))}")
    return out


def _today(hub) -> str:
    eng = getattr(hub, "engine", None)
    return eng.now().date().isoformat() if eng else date.today().isoformat()


# ------------------------------------------------------------------ actions
def act_policy(engine, run, step, params, actor):
    """inventory.policy: the switches in force, for the run's conditions (``policy.signoff == 'second'``)."""
    return policy_in_force(engine.hub)


def _walked(hub, run, params) -> tuple[str, dict]:
    """The stock move or build a run posts: the one its parameters name, else its own record."""
    ref = str(params.get("move") or params.get("build") or run["record"])
    if ref.startswith("Build/"):
        return ref, _read(hub, ref, "Build", "build")
    return ref, _read(hub, ref, "StockMove", "stock move")


def act_check(engine, run, step, params, actor):
    """inventory.check: plan the move or build and write the plan onto it, before anyone signs. ``ok``; ``problem``
    (why it is refused, also written on it); ``signoff`` (why it needs a signature, "" when it posts at once);
    ``self`` and ``second`` (who may sign: its author too, or only someone else)."""
    hub = engine.hub
    ref, rec = _walked(hub, run, params)
    pol = policy_in_force(hub)
    try:
        p = plan_any(hub, ref, rec, pol, _today(hub))
    except Refused as r:
        hub.update_record(actor, ref, {"reject_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r), "signoff": "", "self": False, "second": False, "note": ""}
    if p["kind"] == "build":
        hub.update_record(actor, ref, {"entries": p["entries"], "makes": _label(hub, p["entries"][:p["outputs"]]),
                                       "part_revision": p["revision"], "bom_used": p["bom"],
                                       "needs_signoff": p["signoff"], "reject_reason": ""}, run_id=run["id"])
    else:
        first = p["entries"][0]
        hub.update_record(actor, ref, {"entries": p["entries"], "stock": _label(hub, p["entries"]),
                                       "before_quantity": first["quantity_before"],
                                       "after_quantity": first["quantity_after"], "needs_signoff": p["signoff"],
                                       "reject_reason": ""}, run_id=run["id"])
    signed = bool(p["signoff"])
    return {"ok": True, "problem": "", "signoff": p["signoff"], "self": signed and pol["signoff"] == "self",
            "second": signed and pol["signoff"] == "second", "note": p["note"]}


def act_post(engine, run, step, params, actor):
    """inventory.post: plan the move or build again and write it, the only way a lot changes. Refused when the stock
    changed since it was checked (a signature covers only what was checked), or when it no longer may post. ``ok``,
    ``problem``, ``lots`` (the lots it wrote). ``authority``: the record whose signed step posts it (a goods receipt,
    a nonconformance), kept on the move."""
    hub = engine.hub
    ref, rec = _walked(hub, run, params)
    pol = policy_in_force(hub)
    what = "build" if ref.startswith("Build/") else "move"
    try:
        p = plan_any(hub, ref, rec, pol, _today(hub))
        if not _same(p["entries"], rec.get("entries")) or p["signoff"] != (rec.get("needs_signoff") or ""):
            raise Refused(f"the stock changed after this {what} was checked, so what was signed no longer holds: "
                          "revise it and submit it again")
    except Refused as r:
        hub.update_record(actor, ref, {"reject_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r), "lots": []}
    lots = post(hub, actor, run["id"], ref, rec, p, pol, str(params.get("authority") or ""))
    return {"ok": True, "problem": "", "lots": lots}


def act_policy_check(engine, run, step, params, actor):
    """inventory.policy-check: whether the policy being signed may come into force (``ok``, ``problem``) and whether
    someone other than its author must sign it (``second``: it loosens a control, and the policy in force or this one
    asks for a second person)."""
    hub = engine.hub
    ref = str(params.get("policy") or run["record"])
    rec = _read(hub, ref, "InventoryPolicy", "inventory policy")
    problems = policy_problems(rec)
    if problems:
        return {"ok": False, "problem": "; ".join(problems), "second": False}
    new, old = effective(rec), policy_in_force(hub)
    second = loosens(new, old) and "second" in (new["signoff"], old["signoff"])
    return {"ok": True, "problem": "", "second": second}


def act_policy_fill(engine, run, step, params, actor):
    """inventory.policy-fill: write the level's own setting into each switch the policy leaves empty, as it is sent
    for signing, so what is signed (and shown on its page) is every control in force, not only the ones its author
    set. ``effective`` reads a switch set to its level's own value as it reads one left empty, so this changes
    nothing in force; ``from_level`` keeps which switches came from the level, so a revision takes its level's
    settings again (``act_policy_unfill``) rather than keeping the old level's."""
    hub = engine.hub
    ref = str(params.get("policy") or run["record"])
    rec = _read(hub, ref, "InventoryPolicy", "inventory policy")
    if rec.get("level") not in LEVELS:
        return {"filled": []}
    preset = PRESETS[rec["level"]]
    fill = {k: (str(v) if k in ("count_tolerance_pct", "over_receipt_pct") else v) for k, v in preset.items()
            if rec.get(k) in (None, "") and v is not None}
    if fill:
        hub.update_record(actor, ref, {**fill, "from_level": [*(rec.get("from_level") or []), *fill]},
                          run_id=run["id"])
    return {"filled": list(fill)}


def act_policy_unfill(engine, run, step, params, actor):
    """inventory.policy-unfill: a policy back in draft (revised, sent back) empties the switches its level filled in
    (``act_policy_fill``), so they take its level's settings again, whichever level it is given now; the switches its
    author set stay as they were set."""
    hub = engine.hub
    ref = str(params.get("policy") or run["record"])
    rec = _read(hub, ref, "InventoryPolicy", "inventory policy")
    filled = [k for k in (rec.get("from_level") or []) if k in SWITCHES]
    if rec.get("status") != "draft" or not (filled or rec.get("from_level")):
        return {"emptied": []}
    hub.update_record(actor, ref, {**{k: None for k in filled}, "from_level": []}, run_id=run["id"])
    return {"emptied": filled}


def act_policy_in_force(engine, run, step, params, actor):
    """inventory.policy-in-force: the policy just signed is the one in force; any other is retired."""
    hub = engine.hub
    ref = str(params.get("policy") or run["record"])
    retired = []
    for rec in hub.records.search("InventoryPolicy", limit=None):
        other = f"InventoryPolicy/{rec['id']}"
        if other != ref and rec.get("status") == "in-force":
            hub.update_record(actor, other, {"status": "retired"}, run_id=run["id"])
            retired.append(other)
    return {"retired": retired}


def act_expire(engine, run, step, params, actor):
    """inventory.expire: hold a lot that is past its expiry, where it stands, by a posted hold move (a hold is free
    and immediate at every level). Nothing when it is no longer available or not expired (held or issued since the
    clock chose it). Under a policy that asks for one (``nc_required``), a nonconformance is opened for it, whose
    disposition decides it (returned or written off). ``move``: the hold it posted, or ""; ``nc``: the
    nonconformance, or ""."""
    hub = engine.hub
    ref = str(params.get("lot") or run["record"])
    lot, today = _read(hub, ref, "StockItem", "stock (the lot or serial)"), _today(hub)
    if lot.get("status") != "available" or not expired(lot, today):
        return {"move": ""}
    pol = policy_in_force(hub)
    move = {"kind": "hold", "lot": ref, "part": lot.get("part"), "moved": today,
            "reason": f"expired on {lot['expiry']}: held by the daily expiry check"}
    p = plan(hub, move, pol, today)
    made = hub.create_record(actor, "StockMove", {**move, "status": "posted", "needs_signoff": ""}, run_id=run["id"],
                             start_workflow=False)
    mref = f"StockMove/{made['id']}"
    post(hub, actor, run["id"], mref, move, p, pol)
    nc = open_nc(hub, actor, run["id"], _ref_text(lot.get("part")), [ref], "other",
                 f"{_stock_name(lot)} expired on {lot['expiry']}: held by the daily expiry check") if pol["nc_required"] \
        else ""
    return {"move": mref, "nc": nc}


# ------------------------------------------------------------------ purchasing
def supplier_in_use(hub, sup: dict) -> dict | None:
    """The supplier as it is approved now: approved, or (while it is revised: listed or proposed again) its last
    approved version, unless it was suspended or disqualified since. None when it is not approved (under a policy that
    buys from approved suppliers only, nothing is ordered or received from it)."""
    st = sup.get("status")
    if st == "approved":
        return sup
    if st in ("listed", "proposed"):
        for v in _versions(hub, f"Supplier/{sup['id']}"):
            if v.get("status") in ("suspended", "disqualified"):
                return None
            if v.get("status") == "approved":
                return {**v, "id": sup["id"]}
    return None


def supplier_problem(hub, sup: dict, parts: list[dict], pol: dict, today: str, done: str) -> str | None:
    """Why stock may not be ``done`` (ordered, received) from ``sup`` for ``parts`` now, or None. A supplier
    suspended or disqualified never; under a policy that buys from approved suppliers only, only one approved, in
    date, for each of the parts."""
    name, st = sup.get("name") or "the supplier", sup.get("status")
    if st in ("suspended", "disqualified"):
        return f"{name} is {st}: nothing is {done} from it"
    if not pol.get("approved_suppliers_only"):
        return None
    use = supplier_in_use(hub, sup)
    if use is None:
        return (f"{name} is not an approved supplier: under the policy in force stock is {done} only from a supplier "
                "quality has approved")
    until = str(use.get("approved_until") or "")
    if not until or until < today:
        return (f"{name}'s approval lapsed{' on ' + until if until else ''}: it is reviewed and approved again before "
                f"more is {done} from it")
    listed = {_ref_text(r.get("part")) for r in use.get("approved_parts") or []}
    for part in parts:
        if f"Part/{part['id']}" not in listed:
            return (f"{name} is not approved to supply {_name(part)}: add it as a source of the part and propose the "
                    "supplier for approval again")
    return None


def _sources(hub, sup_ref: str) -> list[dict]:
    """The active sources (supplier parts) that name a supplier."""
    refs = [row["from_ref"] for row in hub.db.links.find({"to_ref": sup_ref, "rel": "sourced-from"},
                                                         fields=["from_ref"])]
    got = hub.records.read_many(refs)
    return [got[r] for r in refs if r in got and got[r].get("status", "active") == "active"]


def act_supplier_check(engine, run, step, params, actor):
    """inventory.supplier-check: whether a supplier proposed for approval may be approved as it is (it says what it is
    approved for and until when, a day not yet past), and the parts its sources list written on it, for whoever signs
    to read. ``ok``, ``problem`` (also written on it), ``parts`` (how many)."""
    hub = engine.hub
    ref = str(params.get("supplier") or run["record"])
    sup, today = _read(hub, ref, "Supplier", "supplier"), _today(hub)
    problems = []
    if not str(sup.get("scope") or "").strip():
        problems.append("say what it is approved for (its scope)")
    until = str(sup.get("approved_until") or "")
    if not until:
        problems.append("say until when it is approved")
    elif until < today:
        problems.append(f"it would be approved until {until}, which has passed")
    if problems:
        why = "; ".join(problems)
        hub.update_record(actor, ref, {"return_reason": why}, run_id=run["id"])
        return {"ok": False, "problem": why, "parts": 0}
    rows, seen = [], set()
    for src in sorted(_sources(hub, ref), key=lambda r: (str(r.get("supplier_code") or ""), r["id"])):
        part = _ref_text(src.get("part"))
        if part and part not in seen:
            seen.add(part)
            rows.append({"part": part, "supplier_code": src.get("supplier_code") or ""})
    hub.update_record(actor, ref, {"approved_parts": rows, "return_reason": ""}, run_id=run["id"])
    return {"ok": True, "problem": "", "parts": len(rows)}


def _order_parts(hub, po: dict) -> list[dict]:
    """An order's lines' parts, in order, each in use (or Refused)."""
    lines = po.get("lines") or []
    if not lines:
        raise Refused("say what is ordered: at least one line")
    out = []
    for i, row in enumerate(lines, 1):
        part = _read(hub, _ref_text(row.get("part")), "Part", f"part on line {i}")
        if part_in_use(hub, part) is None:
            raise Refused(f"line {i}: {_name(part)} is {part.get('status')}: only a part in use is ordered")
        out.append(part)
    return out


def act_order_check(engine, run, step, params, actor):
    """inventory.order-check: whether a purchase order submitted may go to its supplier (at least one line, each part
    in use; the supplier neither suspended nor disqualified and, under a policy that buys from approved suppliers only,
    approved in date for each part; the purchasing requirements written when the policy asks for them). Its lines are
    frozen with nothing received yet, its total and its supplier's name written. ``ok``, ``problem`` (also written
    on it as why it was sent back)."""
    hub = engine.hub
    ref = str(params.get("order") or run["record"])
    po, pol, today = _read(hub, ref, "PurchaseOrder", "purchase order"), policy_in_force(hub), _today(hub)
    try:
        parts = _order_parts(hub, po)
        sup = _read(hub, _ref_text(po.get("supplier")), "Supplier", "supplier")
        why = supplier_problem(hub, sup, parts, pol, today, "ordered")
        if why:
            raise Refused(why)
        if pol.get("po_required") and not str(po.get("requirements") or "").strip():
            raise Refused("under the policy in force an order says its purchasing requirements: what the supplier "
                          "must meet")
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r)}
    lines = [{**row, "received": ZERO, "accepted": ZERO} for row in po.get("lines") or []]
    priced = [_qty(r.get("quantity")) * _dec(r["unit_price"]) for r in lines if r.get("unit_price") not in (None, "")]
    total = sum(priced, Decimal(0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if priced else None
    hub.update_record(actor, ref, {"lines": lines, "open_lines": len(lines), "supplier_name": sup.get("name") or "",
                                   "total": total, "return_reason": ""}, run_id=run["id"])
    return {"ok": True, "problem": ""}


def act_order_place(engine, run, step, params, actor):
    """inventory.order-place: the order goes to its supplier: checked again (its supplier may have been suspended, or
    its approval lapsed, since the order was approved), and the day it was placed and the supplier's reference
    written. ``ok``, ``problem`` (also written on it as why it was sent back)."""
    hub = engine.hub
    ref = str(params.get("order") or run["record"])
    po, pol, today = _read(hub, ref, "PurchaseOrder", "purchase order"), policy_in_force(hub), _today(hub)
    try:
        parts = _order_parts(hub, po)
        sup = _read(hub, _ref_text(po.get("supplier")), "Supplier", "supplier")
        why = supplier_problem(hub, sup, parts, pol, today, "ordered")
        if why:
            raise Refused(why)
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r)}
    hub.update_record(actor, ref, {"ordered": today, "supplier_reference": str(params.get("supplier_reference") or ""),
                                   "return_reason": ""}, run_id=run["id"])
    return {"ok": True, "problem": ""}


# ------------------------------------------------------------------ receiving and inspection
def _came_in(gr: dict) -> bool:
    """Whether a goods receipt's stock came in and was not rejected: its receive move posted (the receipt may still be
    on its way into inspection), not rejected (or being rejected now) nor cancelled."""
    return bool(gr.get("move")) and gr.get("status") not in ("rejected", "cancelled") and not gr.get("reject_reason")


def _key(rec: dict) -> str:
    """A record as a person names it: its key (GR-4), else its reference."""
    return (rec.get("meta") or {}).get("key") or f"{rec.get('resourceType')}/{rec.get('id')}"


def _receipts_on(hub, po_ref: str) -> list[dict]:
    """The goods receipts that name an order."""
    refs = [row["from_ref"] for row in hub.db.links.find({"to_ref": po_ref, "rel": "receipt-on"}, fields=["from_ref"])]
    got = hub.records.read_many(refs)
    return [got[r] for r in refs if r in got]


def order_line(po: dict, gr: dict, part: dict) -> int:
    """The order line (counting from 1) a receipt delivers: the one it names, else the first for its part."""
    lines, pref = po.get("lines") or [], f"Part/{part['id']}"
    if gr.get("line") not in (None, ""):
        n = int(gr["line"])
        if not 1 <= n <= len(lines):
            raise Refused(f"{_key(po)} has no line {n}")
        if _ref_text(lines[n - 1].get("part")) != pref:
            raise Refused(f"line {n} of {_key(po)} orders another part, not {_name(part)}")
        return n
    n = next((i for i, row in enumerate(lines, 1) if _ref_text(row.get("part")) == pref), None)
    if n is None:
        raise Refused(f"{_key(po)} orders no {_name(part)}")
    return n


def receipt_check(hub, gr: dict, part: dict, pol: dict, today: str) -> int | None:
    """Refused when a goods receipt may not bring its stock in under the policy in force: against an order, only one
    placed and a line of it for the part, nothing over what the line ordered (every receipt on the line summed, the
    policy's tolerance over it), from the order's supplier; from a supplier suspended or disqualified never; and, as
    the policy asks, only against an order (``po_required``) and only from a supplier approved in date for the part
    (``approved_suppliers_only``). Returns the order line it delivers, or None."""
    gref, n = f"GoodsReceipt/{gr['id']}", None
    if _ref_text(gr.get("part")) != f"Part/{part['id']}":
        raise Refused("the stock received is not the receipt's part")
    sup_ref = _ref_text(gr.get("supplier"))
    po_ref = _ref_text(gr.get("order"))
    if po_ref:
        po = _read(hub, po_ref, "PurchaseOrder", "purchase order")
        if po.get("status") != "placed":
            raise Refused(f"{_key(po)} is {po.get('status')}: stock is received only against an order placed with "
                          "its supplier")
        n = order_line(po, gr, part)
        if sup_ref and sup_ref != _ref_text(po.get("supplier")):
            raise Refused(f"{_key(po)} is from {po.get('supplier_name') or 'another supplier'}: a receipt against it "
                          "comes from the same supplier")
        sup_ref = _ref_text(po.get("supplier"))
        tol = pol.get("over_receipt_pct")
        if tol is not None:
            ordered, q = _qty(po["lines"][n - 1].get("quantity")), _qty(gr.get("quantity"))
            already = sum((_qty(r.get("quantity")) for r in _receipts_on(hub, po_ref)
                           if f"GoodsReceipt/{r['id']}" != gref and _came_in(r)
                           and str(r.get("line") or "") == str(n)), ZERO)
            if already + q > ordered * (1 + _dec(tol) / 100):
                over = f"{_say(tol)}% over it" if _dec(tol) else "nothing over it"
                raise Refused(f"line {n} of {_key(po)} ordered {_say(ordered)}; {_say(already)} came in on earlier "
                              f"receipts and this brings {_say(q)}: the policy in force takes {over}")
    elif pol.get("po_required"):
        raise Refused("under the policy in force stock is received only against a placed purchase order: say which "
                      "order it delivers")
    if sup_ref:
        sup = _read(hub, sup_ref, "Supplier", "supplier")
        why = supplier_problem(hub, sup, [part], pol, today, "received")
        if why:
            raise Refused(why)
    elif pol.get("approved_suppliers_only"):
        raise Refused("say who it came from: under the policy in force stock is received only from an approved "
                      "supplier")
    return n


def _receipt_holds(hub, receipt: str, name: str, by_nc: bool = False) -> str | None:
    """Why stock that came in on ``receipt`` is not released by a plain release move, or None: until its receipt is
    released, only that receipt releases it (a part of it held during inspection stays held), and stock its receipt
    rejected is not put into use by a release, only by a nonconformance's disposition (``by_nc``)."""
    gr = _location(hub, receipt) or {}
    if gr.get("status") in ("draft", "inspection") and by_nc:
        return (f"{name} came in on {_key(gr)}, still in inspection: reject that receipt first (its stock is held for "
                "this nonconformance, which decides it)")
    if gr.get("status") in ("draft", "inspection"):
        return f"{name} came in on {_key(gr)}, still in inspection: it is used only once that receipt releases it"
    if gr.get("status") == "rejected" and not by_nc:
        return f"{name} was rejected when it was received ({_key(gr)}): it is not put into use by a release"
    return None


def _tests_of(hub, part_ref: str) -> list[dict]:
    """A part's tests in use, by name."""
    refs = [row["from_ref"] for row in hub.db.links.find({"to_ref": part_ref, "rel": "test-of"}, fields=["from_ref"])]
    got = hub.records.read_many(refs)
    return sorted((got[r] for r in refs if r in got and got[r].get("status", "active") == "active"),
                  key=lambda t: (str(t.get("name") or ""), t["id"]))


def _results_of(hub, lot_ref: str, counting: str = "") -> list[dict]:
    """A lot's recorded test results (none voided). ``counting``: a result being recorded now (judged, on its way to
    recorded), counted as one."""
    refs = [row["from_ref"] for row in hub.db.links.find({"to_ref": lot_ref, "rel": "result-of"}, fields=["from_ref"])]
    got = hub.records.read_many(refs)
    return [got[r] for r in refs if r in got and (got[r].get("status") == "recorded"
                                                  or (r == counting and got[r].get("status") == "entered"))]


def lot_tests(hub, lot: dict, counting: str = "") -> tuple[bool, list[tuple[str, str]]]:
    """Whether a lot has passed its part's tests: every required test has a recorded pass and no recorded result
    failed. With each test's standing: (name, "passed" / "failed" / "not yet recorded"), required ones marked.
    ``counting``: a result being recorded now, counted as recorded."""
    results = _results_of(hub, f"StockItem/{lot['id']}", counting)
    ok, rows = True, []
    for t in _tests_of(hub, _ref_text(lot.get("part"))):
        mine = [r.get("result") for r in results if _ref_text(r.get("template")) == f"TestTemplate/{t['id']}"]
        stands = "failed" if "fail" in mine else "passed" if "pass" in mine else "not yet recorded"
        if stands == "failed" or (t.get("required") and stands != "passed"):
            ok = False
        rows.append((f"{t.get('name')}{' (required)' if t.get('required') else ''}", stands))
    return ok, rows


def receipt_tests(hub, actor: dict, run_id: str, ref: str, counting: str = "") -> bool:
    """Count a goods receipt's tests again: each lot it brought in, and the receipt (``tests_passed`` when every lot
    has passed; ``test_summary`` in words). Returns whether they all passed. ``counting``: a result being recorded
    now, counted as recorded."""
    gr = _location(hub, ref) or {}
    lots = [x for x in (_location(hub, _ref_text(r)) for r in gr.get("lots") or []) if x]
    every, lines = bool(lots), []
    for lot in lots:
        ok, rows = lot_tests(hub, lot, counting)
        every = every and ok
        if lot.get("tests_passed") is not ok and lot.get("status") not in GONE:
            hub.update_record(actor, f"StockItem/{lot['id']}", {"tests_passed": ok}, run_id=run_id)
        said = "; ".join(f"{name}: {stands}" for name, stands in rows) or "no tests"
        lines.append(f"{_stock_name(lot)}: {said}" if len(lots) > 1 else said)
    if gr.get("status") not in ("released", "rejected", "cancelled"):
        hub.update_record(actor, ref, {"tests_passed": every, "test_summary": "\n".join(lines)}, run_id=run_id)
    return every


def refresh_order(hub, actor: dict, run_id: str, po_ref: str) -> None:
    """An order's lines counted again from its goods receipts: received (what came in and was not rejected) and
    accepted (what was released for use); a line is still to come until accepted reaches what it ordered. Only a
    placed order is counted (one closed is kept as it was closed)."""
    po = _location(hub, po_ref) if po_ref else None
    if not po or po.get("status") != "placed":
        return
    got: dict = {}
    for gr in _receipts_on(hub, po_ref):
        if _came_in(gr) and gr.get("line") not in (None, ""):
            q, (r, a) = _qty(gr.get("quantity")), got.get(int(gr["line"]), (ZERO, ZERO))
            took = gr["status"] == "released" or bool(gr.get("released_on"))   # released, or being released now
            got[int(gr["line"])] = (r + q, a + (q if took else ZERO))
    lines = [{**row, "received": got.get(i, (ZERO, ZERO))[0], "accepted": got.get(i, (ZERO, ZERO))[1]}
             for i, row in enumerate(po.get("lines") or [], 1)]
    still = sum(1 for row in lines if _qty(row["accepted"]) < _qty(row.get("quantity")))
    hub.update_record(actor, po_ref, {"lines": lines, "open_lines": still}, run_id=run_id)


def _posted(hub, actor: dict, run_id: str, move: dict, p: dict, pol: dict, authority: str) -> str:
    """A stock move its record's workflow made and posts at once (no signature of its own: ``authority``, the
    record whose signed step it is, is kept on it). Returns its reference."""
    made = hub.create_record(actor, "StockMove", {**move, "authority": authority, "status": "posted",
                                                  "needs_signoff": ""}, run_id=run_id, start_workflow=False)
    mref = f"StockMove/{made['id']}"
    post(hub, actor, run_id, mref, {**move, "authority": authority}, p, pol, authority)
    return mref


def act_receive(engine, run, step, params, actor):
    """inventory.receive: a goods receipt's stock posted in by a receive move (checked as the policy in force asks:
    ``receipt_check``), the move and the lots it made written on the receipt, its order line counted. ``ok``,
    ``problem`` (also written on it as why it was sent back), ``inspect`` (the stock waits in inspection: the policy
    inspects what comes in)."""
    hub = engine.hub
    ref = str(params.get("receipt") or run["record"])
    gr, pol, today = _read(hub, ref, "GoodsReceipt", "goods receipt"), policy_in_force(hub), _today(hub)
    move = {"kind": "receive", "part": gr.get("part"), "quantity": gr.get("quantity"),
            "location": gr.get("location"), "lot_number": gr.get("lot_number") or "",
            "supplier_lot": gr.get("supplier_lot") or "", "serials": gr.get("serials") or "",
            "expiry": gr.get("expiry") or None, "moved": gr.get("received") or today,
            "reason": f"received on {_key(gr)}", "authority": ref}
    try:
        part = _read(hub, _ref_text(gr.get("part")), "Part", "part")
        p = plan(hub, {k: v for k, v in move.items() if v not in (None, "")}, pol, today)
        line = receipt_check(hub, gr, part, pol, today)
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r), "inspect": False}
    mref = _posted(hub, actor, run["id"], {k: v for k, v in move.items() if v not in (None, "") and k != "authority"},
                   p, pol, ref)
    lots = [e["lot"] for e in p["entries"]]
    sref = _ref_text(gr.get("supplier")) or _ref_text((_location(hub, _ref_text(gr.get("order"))) or {}).get("supplier"))
    sup = _location(hub, sref)
    hub.update_record(actor, ref, {
        "lots": lots, "lot": lots[0], "move": mref, "part_code": part.get("code") or "",
        "supplier_name": (sup or {}).get("name") or "", "return_reason": "",
        **({"supplier": sref} if sup and not gr.get("supplier") else {}),  # with an order, the order's supplier
        **({"line": line} if line else {}), **({"received": today} if not gr.get("received") else {}),
        **({} if pol["inspection"] else {"released_on": today})}, run_id=run["id"])
    receipt_tests(hub, actor, run["id"], ref)
    refresh_order(hub, actor, run["id"], _ref_text(gr.get("order")))
    return {"ok": True, "problem": "", "inspect": bool(pol["inspection"])}


def act_release_receipt(engine, run, step, params, actor):
    """inventory.release-receipt: a goods receipt signed for release: its stock still in inspection released into use
    by release moves, each with the receipt as its authority, once its tests are counted again and every required one
    has passed. ``ok``, ``problem`` (also written on it: it stays in inspection)."""
    hub = engine.hub
    ref = str(params.get("receipt") or run["record"])
    gr, pol, today = _read(hub, ref, "GoodsReceipt", "goods receipt"), policy_in_force(hub), _today(hub)
    plans = []
    try:
        waiting = [x for x in (_location(hub, _ref_text(r)) for r in gr.get("lots") or [])
                   if x and x.get("status") == "inspection"]
        if not waiting:
            raise Refused("nothing it brought in is still in inspection: reject it, or open a nonconformance for what "
                          "was held")
        if not receipt_tests(hub, actor, run["id"], ref):
            raise Refused("not every required test has passed (a result was voided or failed since): "
                          + ((_location(hub, ref) or {}).get("test_summary") or ""))
        for lot in waiting:
            move = {"kind": "release", "lot": f"StockItem/{lot['id']}", "part": lot.get("part"), "moved": today,
                    "reason": f"released for use on {_key(gr)}"}
            plans.append((move, plan(hub, {**move, "authority": ref}, pol, today)))
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r)}
    for move, p in plans:
        _posted(hub, actor, run["id"], move, p, pol, ref)
    hub.update_record(actor, ref, {"released_on": today, "return_reason": ""}, run_id=run["id"])
    refresh_order(hub, actor, run["id"], _ref_text(gr.get("order")))
    return {"ok": True, "problem": ""}


def act_reject_receipt(engine, run, step, params, actor):
    """inventory.reject-receipt: a goods receipt rejected at inspection: its stock still in inspection held where it
    stands, by hold moves with the receipt as their authority, and why written on it. Under a policy that asks for
    one (``nc_required``), a nonconformance is opened for what it held (found at receiving, reported by whoever
    rejected it), and its disposition decides that stock. ``moves``: the holds; ``nc``: the nonconformance, or ""."""
    hub = engine.hub
    ref = str(params.get("receipt") or run["record"])
    gr, pol, today = _read(hub, ref, "GoodsReceipt", "goods receipt"), policy_in_force(hub), _today(hub)
    why = str(params.get("reason") or "").strip() or "rejected at inspection"
    moves, held = [], []
    for lot in (x for x in (_location(hub, _ref_text(r)) for r in gr.get("lots") or []) if x):
        if lot.get("status") != "inspection":
            continue
        move = {"kind": "hold", "lot": f"StockItem/{lot['id']}", "part": lot.get("part"), "moved": today,
                "reason": f"rejected on {_key(gr)}: {why}"}
        moves.append(_posted(hub, actor, run["id"], move, plan(hub, move, pol, today), pol, ref))
        held.append(move["lot"])
    hub.update_record(actor, ref, {"reject_reason": why}, run_id=run["id"])
    refresh_order(hub, actor, run["id"], _ref_text(gr.get("order")))   # rejected stock is still to come
    nc = open_nc(hub, actor, run["id"], _ref_text(gr.get("part")), held, "receiving",
                 f"Rejected at receiving inspection on {_key(gr)}: {why}", receipt=ref,
                 reported_by=str(params.get("reported_by") or "")) if held and pol["nc_required"] else ""
    return {"moves": moves, "nc": nc}


def act_judge(engine, run, step, params, actor):
    """inventory.judge: a test result judged against its test's limits as it is recorded (a measured value within
    them, else what was seen), and the lot's goods receipt's tests counted again. A voided one is not judged: its
    receipt is counted without it. ``ok``, ``problem`` (also written on it), ``result``, ``voided``."""
    hub = engine.hub
    ref = str(params.get("result") or run["record"])
    tr = _read(hub, ref, "TestResult", "test result")
    lot = _read(hub, _ref_text(tr.get("lot")), "StockItem", "stock (the lot or serial)")
    if tr.get("status") == "voided":
        _recount(hub, actor, run["id"], lot)
        return {"ok": True, "problem": "", "result": tr.get("result") or "", "voided": True}
    try:
        t = _read(hub, _ref_text(tr.get("template")), "TestTemplate", "test")
        result, how = judge(t, lot, tr)
        problem = equipment_problem(hub, tr, t, str(tr.get("tested_on") or _today(hub)), policy_in_force(hub))
        if problem:
            raise Refused(problem)
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r), "result": "", "voided": False}
    hub.update_record(actor, ref, {"result": result, "judged": how, "test_name": t.get("name") or "",
                                   "return_reason": "", **({} if tr.get("tested_on") else {"tested_on": _today(hub)})},
                      run_id=run["id"])
    _recount(hub, actor, run["id"], lot, counting=ref)   # it lands in recorded once this has run
    return {"ok": True, "problem": "", "result": result, "voided": False}


def judge(t: dict, lot: dict, tr: dict) -> tuple[str, str]:
    """(result, how it was judged) of a test result, or Refused: it is a test of the lot's part, in use; its evidence
    attached when the test asks for it; a measured value within the test's limits passes (unless what was seen says
    it failed), one outside them fails; a test with no limits is passed or failed as seen."""
    if _ref_text(t.get("part")) != _ref_text(lot.get("part")):
        raise Refused(f"{t.get('name')} is a test of another part, not of {_stock_name(lot)}")
    if t.get("status") == "retired":
        raise Refused(f"{t.get('name')} is retired: record a test in use")
    if lot.get("status") in GONE:
        raise Refused(f"{_stock_name(lot)} is {lot.get('status')}: nothing of it is left to test")
    if t.get("needs_attachment") and not tr.get("evidence"):
        raise Refused(f"{t.get('name')} asks for its evidence: attach it")
    lo, hi, unit = t.get("min"), t.get("max"), f" {t['unit']}" if t.get("unit") else ""
    seen = tr.get("observed") or ""
    if lo in (None, "") and hi in (None, ""):
        if seen not in ("pass", "fail"):
            raise Refused(f"say whether {t.get('name')} passed (what was seen)")
        return seen, f"{'passed' if seen == 'pass' else 'failed'} as seen"
    if tr.get("value") in (None, ""):
        raise Refused(f"say what was measured for {t.get('name')}{' (in' + unit + ')' if unit else ''}")
    v = _dec(tr["value"])
    limits = " to ".join(_say(x) if x not in (None, "") else "" for x in (lo, hi)) if lo not in (None, "") and \
        hi not in (None, "") else (f"at least {_say(lo)}" if lo not in (None, "") else f"at most {_say(hi)}")
    out = (lo not in (None, "") and v < _dec(lo)) or (hi not in (None, "") and v > _dec(hi))
    if out:
        return "fail", f"{_say(v)}{unit}: outside {limits}{unit}"
    if seen == "fail":
        return "fail", f"{_say(v)}{unit} is within {limits}{unit}, but it was seen to fail"
    return "pass", f"{_say(v)}{unit}: within {limits}{unit}"


def equipment_types(hub) -> list[str]:
    """The record types the practice keeps its measuring equipment in: those with a calibration due date
    (``calibration_due``). Inventory has none of its own; a practice that calibrates its equipment brings one."""
    out = []
    for tid, rt in hub.record_types().items():
        f = rt.field("calibration_due")
        if f and f["type"] == "date" and not rt.abstract:
            out.append(tid)
    return out


def equipment_problem(hub, tr: dict, t: dict, tested_on: str, pol: dict) -> str | None:
    """Why a result may not be recorded as measured with the equipment it names (ISO 13485 7.6), or None: the record
    it names (``instrument``) is equipment kept with a calibration due date, in service (in its type's in-use state,
    else the state it starts in: not taken out of service or retired), and its calibration was not due before the day
    it was tested. Under a policy that inspects deliveries, a measured value (a test with limits) names its equipment
    wherever the practice keeps its equipment as records (``equipment_types``); an identifier alone cannot be checked."""
    from practicehub import schema
    ref = _ref_text(tr.get("instrument"))
    if not ref:
        measured = t.get("min") not in (None, "") or t.get("max") not in (None, "")
        if measured and pol.get("inspection") and equipment_types(hub):
            return (f"say which equipment {t.get('name')} was measured with: under the policy in force a measured "
                    "value names its equipment, so its calibration is checked")
        return None
    rtype, _, rid = ref.partition("/")
    rt = hub.record_type(rtype)
    rec = hub.records.read(rtype, rid) if rt is not None and rid else None
    if rec is None:
        return f"there is no {ref} it could have been measured with"
    name = hub.title(rec) or ref
    due_f = rt.field("calibration_due")
    if not due_f or due_f["type"] != "date":
        return f"{name} is not equipment kept with a calibration due date: name the equipment it was measured with"
    lc = rt.lifecycle
    if lc:
        st = schema.first(rec, lc["path"])
        if st != (lc.get("in_use") or lc.get("initial")):
            return (f"{name} is {rt.state_label(st).lower() or 'not in service'}: a result is measured only with "
                    "equipment in service")
    due = schema.first(rec, due_f["path"])
    if not due:
        return f"{name} has no calibration due date: its calibration cannot be traced"
    if str(due) < tested_on:
        return (f"{name} was due for calibration on {due}, before it was tested on {tested_on}: what it measured "
                "cannot be trusted; measure it again with equipment in calibration")
    return None


def _recount(hub, actor: dict, run_id: str, lot: dict, counting: str = "") -> None:
    """A lot's tests counted again, and its goods receipt's when it has one. ``counting``: a result being recorded
    now, counted as recorded."""
    receipt = _ref_text(lot.get("receipt"))
    if receipt and (_location(hub, receipt) or {}).get("lots") and \
            f"StockItem/{lot['id']}" in [_ref_text(r) for r in _location(hub, receipt)["lots"]]:
        receipt_tests(hub, actor, run_id, receipt, counting)
        return
    ok, _ = lot_tests(hub, lot, counting)
    if lot.get("tests_passed") is not ok and lot.get("status") not in GONE:
        hub.update_record(actor, f"StockItem/{lot['id']}", {"tests_passed": ok}, run_id=run_id)


# ------------------------------------------------------------------ nonconformance
NC_OPEN = ("open", "disposition", "rework", "verification")   # a nonconformance whose stock is not yet disposed of
RELEASES = ("use-as-is", "not-nonconforming")                 # dispositions that put its stock back into use


def _rec_ref(rec: dict) -> str:
    return f"{rec.get('resourceType')}/{rec.get('id')}"


def _is_nc(hub, ref: str) -> bool:
    """Whether ``ref`` names a nonconformance (of the module's type, or one a pack derives from it)."""
    rt = hub.record_type(ref.split("/", 1)[0]) if "/" in (ref or "") else None
    return bool(rt and rt.is_a("Nonconformance"))


def _holding_ncs(hub, lot_ref: str) -> list[dict]:
    """The nonconformances that hold a lot: open, still holding stock, with the lot in the stock they hold."""
    out = []
    for x in hub.db.links.find({"to_ref": lot_ref, "rel": "nc-held"}):
        nc = _location(hub, x["from_ref"]) if _is_nc(hub, x["from_ref"]) else None
        if nc and nc.get("status") in NC_OPEN and nc.get("holds_stock") and \
                lot_ref in [_ref_text(r) for r in nc.get("held") or []]:
            out.append(nc)
    return out


def _nc_guard(hub, lot_ref: str, name: str, authority: str, pol: dict, st: str) -> None:
    """Refused when held stock would leave quarantine other than by its nonconformance's disposition: a lot a
    nonconformance holds is released, returned or written off only by that one's moves, a nonconformance disposes only
    of the stock it holds, and under a policy that asks for one (``nc_required``) held stock leaves quarantine only by
    a nonconformance's disposition."""
    holders = [nc for nc in _holding_ncs(hub, lot_ref) if _rec_ref(nc) != authority]
    if holders:
        raise Refused(f"{name} is held by {_key(holders[0])}: it leaves quarantine only by that nonconformance's "
                      "disposition")
    if _is_nc(hub, authority):
        nc = _location(hub, authority) or {}
        if lot_ref not in [_ref_text(r) for r in nc.get("held") or []]:
            raise Refused(f"{name} is not held by {_key(nc)}: a nonconformance disposes only of the stock it holds")
    elif pol["nc_required"] and st == "quarantined":
        raise Refused(f"{name} is held: under the policy in force held stock leaves quarantine only by a "
                      "nonconformance's disposition (open one naming it)")


def _nc_contain(hub, actor: dict, run: dict, ref: str) -> dict:
    """Containment: every lot a nonconformance names that is still in stock held for it at once, by posted hold
    moves that name it as their authority (a hold needs no signature at any level); reopened, what it put back into
    use is held again. A lot already held is held for it as it stands; one used up, of another part, or held by
    another open nonconformance (whose disposition decides it) is noted, not held. Writes what it holds, whether it
    still holds stock, the moves, and what containment found; the run's starter is whoever reported it, when a person
    started it and nobody is named yet. Returns it written.

    ``containment`` is its record of what was held, when and how: each pass adds what it did to what is written
    (``_contained``), never rewrites it, so a lot held at once on the day it was found still says so after its
    disposition is proposed, and one held again when it is reopened says that too."""
    nc, pol, today = _read(hub, ref, "Nonconformance", "nonconformance"), policy_in_force(hub), _today(hub)
    part, key = _ref_text(nc.get("part")), _key(nc)
    held = [_ref_text(r) for r in nc.get("held") or [] if _ref_text(r)]
    moves = [_ref_text(r) for r in nc.get("moves") or [] if _ref_text(r)]
    named = [_ref_text(r) for r in nc.get("lots") or [] if _ref_text(r)]
    why = " ".join(str(nc.get("description") or "").split())
    why = why if len(why) <= 80 else why[:77].rstrip() + "..."
    lines = _contained(nc)
    notes = []
    for r in dict.fromkeys(named + held):
        lot = _location(hub, r) if r.startswith("StockItem/") else None
        if not lot:
            notes.append(f"{r}: not stock (a lot or serial) on record")
            continue
        name, st, mine = _stock_name(lot), lot.get("status"), r in held
        if not mine and _ref_text(lot.get("part")) != part:
            notes.append(f"{name} is of another part: not held for it")
            continue
        if st in GONE:
            notes.append(f"{name} is {st}: nothing of it is left to hold")
            continue
        others = [x for x in _holding_ncs(hub, r) if _rec_ref(x) != ref]
        if others:
            notes.append(f"{name} is held by {_key(others[0])}: its disposition decides it")
            continue
        where = (_location(hub, lot.get("location")) or {}).get("name") or ""
        where = f", where it stands in {where}" if where else ", where it stands"
        if st in ("available", "inspection"):   # named, or put back into use and investigated again (reopened)
            move = {"kind": "hold", "lot": r, "part": lot.get("part"), "moved": today,
                    "reason": f"held on {key}" + (f": {why}" if why else "")}
            mref = _posted(hub, actor, run["id"], move, plan(hub, {**move, "authority": ref}, pol, today), pol, ref)
            moves.append(mref)
            by = _key(_location(hub, mref) or {"resourceType": "StockMove", "id": mref.split("/", 1)[1]})
            again = mine or any(x.startswith(f"{name}:") for x in lines)
            lines.append(f"{name}: held {'again' if again else 'at once'} on {today} by hold move {by}{where}")
        elif not mine:
            lines.append(f"{name}: already held, now held for it on {today}{where}")
        elif not any(x.startswith(f"{name}:") for x in lines):   # written before containment said when
            lines.append(f"{name}: held for it")
        if not mine:
            held.append(r)
    lines += [n for n in dict.fromkeys(notes) if n not in lines]   # what could not be held: said once
    if not lines:
        lines = [f"on {today} it named no stock: nothing was held"]
    values = {"held": held, "moves": moves, "part_code": (_location(hub, part) or {}).get("code") or "",
              "holds_stock": any((_location(hub, r) or {}).get("status") == "quarantined" for r in held),
              "containment": "; ".join(lines)}
    who = str(run.get("started_by") or "")
    m = hub.db.members.get(who) if who and not nc.get("reported_by") else None
    if m and m.get("kind") == "person":
        values["reported_by"] = who
    if not nc.get("found_on"):
        values["found_on"] = today
    hub.update_record(actor, ref, values, run_id=run["id"])
    return _read(hub, ref, "Nonconformance", "nonconformance")


def _contained(nc: dict) -> list[str]:
    """What a nonconformance's containment already says, line by line (each pass adds to it, ``_nc_contain``)."""
    return [x.strip() for x in str(nc.get("containment") or "").split("; ") if x.strip()]


def _nc_plans(hub, nc: dict, pol: dict, today: str, closing: bool = False) -> list[tuple[dict, dict]]:
    """The moves a nonconformance's disposition makes, each planned with it as their authority (Refused when one
    cannot be carried out): its held stock released for use (used as is, not nonconforming), returned to its supplier
    or written off whole; reworked stock nothing until it is verified (``closing``: then released). A release names
    where it goes (``release_to``) when the stock sits in a quarantine location."""
    ref, key, d = _rec_ref(nc), _key(nc), nc.get("disposition")
    if d not in ("use-as-is", "rework", "return", "scrap", "not-nonconforming"):
        raise Refused("propose its disposition: use as is, rework, return, scrap or not nonconforming")
    if d == "use-as-is" and not str(nc.get("concession") or "").strip():
        raise Refused("use as is needs a written concession: who accepts it and why it is still fit for use")
    if d == "return" and not str(nc.get("rma") or "").strip():
        raise Refused("a return needs the supplier's return authorisation (RMA)")
    out = []
    for r in [_ref_text(x) for x in nc.get("held") or []]:
        lot = _location(hub, r) if r else None
        if not lot or lot.get("status") != "quarantined":
            continue
        move = {"lot": r, "part": lot.get("part"), "moved": today}
        if d in RELEASES or d == "rework":
            to = _ref_text(nc.get("release_to"))
            if not to and _purpose(_location(hub, lot.get("location"))) in HOLDING:
                raise Refused(f"{_name(lot)} is in {(_location(hub, lot.get('location')) or {}).get('name')}, a "
                              "quarantine location: say where it is released into")
            if d == "rework" and not closing:
                continue   # held until the rework is verified
            move.update({"kind": "release", **({"location": to} if to else {}),
                         "reason": f"{'reworked and verified' if d == 'rework' else 'released'} on {key}"})
        elif d == "return":
            move.update({"kind": "return", "reason": f"returned to its supplier on {key} (RMA {nc['rma']})"})
        else:
            move.update({"kind": "scrap", "reason": f"scrapped on {key}"})
        out.append((move, plan(hub, {**move, "authority": ref}, pol, today)))
    return out


def _nc_held(hub, nc: dict) -> list[str]:
    """What a nonconformance still holds: the stock held for it that is still in quarantine. What its disposition
    released, returned or wrote off is no longer held for it (its containment and its moves say what it held)."""
    return [r for r in (_ref_text(x) for x in nc.get("held") or []) if (_location(hub, r) or {}).get("status") ==
            "quarantined"]


def act_nc_contain(engine, run, step, params, actor):
    """inventory.nc-contain: the stock a nonconformance names held for it at once (``_nc_contain``). ``held``: the
    stock it holds; ``holds_stock``."""
    nc = _nc_contain(engine.hub, actor, run, str(params.get("nc") or run["record"]))
    return {"held": nc.get("held") or [], "holds_stock": bool(nc.get("holds_stock"))}


def act_nc_check(engine, run, step, params, actor):
    """inventory.nc-check: a disposition proposed checked before anyone signs it: what it names held since
    (containment again), then its moves planned. ``ok``; ``problem`` (also written on it as why it was sent back: the
    concession or the return authorisation missing, a lot expired, no place to release it into)."""
    hub = engine.hub
    ref = str(params.get("nc") or run["record"])
    nc = _nc_contain(hub, actor, run, ref)
    try:
        _nc_plans(hub, nc, policy_in_force(hub), _today(hub))
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r)}
    hub.update_record(actor, ref, {"return_reason": ""}, run_id=run["id"])
    return {"ok": True, "problem": ""}


def act_nc_dispose(engine, run, step, params, actor):
    """inventory.nc-dispose: the disposition signed, carried out: its held stock released, returned or written off by
    posted moves that name it as their authority, planned again first (none is posted unless all can be); reworked
    stock stays held, and is then all it holds (``held``). ``ok``, ``problem`` (also written on it: it is investigated
    again), ``rework``."""
    hub = engine.hub
    ref = str(params.get("nc") or run["record"])
    nc, pol, today = _read(hub, ref, "Nonconformance", "nonconformance"), policy_in_force(hub), _today(hub)
    try:
        plans = _nc_plans(hub, nc, pol, today)
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r), "rework": False}
    moves = [_ref_text(r) for r in nc.get("moves") or []]
    moves += [_posted(hub, actor, run["id"], move, p, pol, ref) for move, p in plans]
    rework = nc.get("disposition") == "rework"
    held = _nc_held(hub, nc)   # reworked stock, until the rework is verified; the rest is disposed of
    hub.update_record(actor, ref, {"disposed": nc.get("disposition"), "disposed_on": today, "moves": moves,
                                   "held": held, "return_reason": "", "holds_stock": bool(held)},
                      run_id=run["id"])
    return {"ok": True, "problem": "", "rework": rework}


def act_nc_close(engine, run, step, params, actor):
    """inventory.nc-close: a nonconformance verified and closed: stock reworked under it released for use (its
    verification was the inspection again), by posted moves that name it. ``ok``, ``problem`` (also written on it: it
    stays in verification)."""
    hub = engine.hub
    ref = str(params.get("nc") or run["record"])
    nc, pol, today = _read(hub, ref, "Nonconformance", "nonconformance"), policy_in_force(hub), _today(hub)
    try:
        plans = _nc_plans(hub, nc, pol, today, closing=True) if nc.get("disposed") == "rework" else []
    except Refused as r:
        hub.update_record(actor, ref, {"return_reason": str(r)}, run_id=run["id"])
        return {"ok": False, "problem": str(r)}
    moves = [_ref_text(r) for r in nc.get("moves") or []]
    moves += [_posted(hub, actor, run["id"], move, p, pol, ref) for move, p in plans]
    hub.update_record(actor, ref, {"moves": moves, "held": _nc_held(hub, nc), "holds_stock": False,
                                   "closed_on": today, "return_reason": ""}, run_id=run["id"])
    return {"ok": True, "problem": ""}


def act_nc_refuse_cancel(engine, run, step, params, actor):
    """inventory.nc-refuse-cancel: a nonconformance that holds stock is not cancelled (the stock would stay held with
    nothing to dispose of it)."""
    raise Refused("it still holds stock: propose its disposition, so the stock is released, returned or written off")


def open_nc(hub, actor: dict, run_id: str, part: str, lots: list[str], found_in: str, description: str,
            **more) -> str:
    """A nonconformance opened by a workflow (a receipt rejected, stock expired), under a policy that asks for one:
    its own workflow holds what it names. Returns its reference."""
    made = hub.create_record(actor, "Nonconformance", {
        "part": part, "lots": lots, "found_in": found_in, "description": description, "found_on": _today(hub),
        "status": "open", **{k: v for k, v in more.items() if v not in (None, "")}}, run_id=run_id)
    return f"Nonconformance/{made['id']}"


ACTIONS = {"inventory.policy": act_policy, "inventory.check": act_check, "inventory.post": act_post,
           "inventory.policy-check": act_policy_check, "inventory.policy-in-force": act_policy_in_force,
           "inventory.policy-fill": act_policy_fill, "inventory.policy-unfill": act_policy_unfill,
           "inventory.expire": act_expire, "inventory.supplier-check": act_supplier_check,
           "inventory.order-check": act_order_check, "inventory.order-place": act_order_place,
           "inventory.receive": act_receive, "inventory.release-receipt": act_release_receipt,
           "inventory.reject-receipt": act_reject_receipt,
           "inventory.judge": act_judge, "inventory.nc-contain": act_nc_contain, "inventory.nc-check": act_nc_check,
           "inventory.nc-dispose": act_nc_dispose, "inventory.nc-close": act_nc_close,
           "inventory.nc-refuse-cancel": act_nc_refuse_cancel}


def summarize(rec: dict) -> str:
    t = rec.get("resourceType")
    if t == "Part":
        return (f"{rec.get('code', '')} {rec.get('name', '')}: {_say(rec.get('available'))} {rec.get('unit') or ''} "
                f"available, {_say(rec.get('on_hand'))} on hand ({rec.get('status', '')})")
    if t == "StockItem":
        return (f"{_name(rec)}: {_say(rec.get('quantity'))} ({rec.get('status', '')})"
                + (f", expires {rec['expiry']}" if rec.get("expiry") else ""))
    if t == "StockMove":
        qty = _say(rec["quantity"]) if rec.get("quantity") not in (None, "") else ""
        return f"Stock move: {rec.get('kind', '')} {qty} ({rec.get('status', '')})"
    if t == "Build":
        return f"Build: {_say(rec.get('quantity'))} {rec.get('makes') or ''} ({rec.get('status', '')})"
    if t == "Location":
        return f"Storage location: {rec.get('name', '')}"
    if t == "InventoryPolicy":
        return f"Inventory policy: {rec.get('level', '')} ({rec.get('status', '')})"
    if t == "Supplier":
        until = f", approved until {rec['approved_until']}" if rec.get("approved_until") else ""
        return f"Supplier: {rec.get('name', '')} ({rec.get('status', '')}{until})"
    if t == "SupplierPart":
        return f"Source: {rec.get('supplier_code', '')} ({rec.get('status', '')})"
    if t == "PurchaseOrder":
        lines = rec.get("lines") or []
        return (f"Purchase order{' from ' + rec['supplier_name'] if rec.get('supplier_name') else ''}: "
                f"{len(lines)} line{'' if len(lines) == 1 else 's'} ({rec.get('status', '')})")
    if t == "GoodsReceipt":
        what = " ".join(x for x in (_say(rec.get("quantity")), rec.get("part_code") or "",
                                    f"lot {rec['lot_number']}" if rec.get("lot_number") else "") if x)
        return (f"Goods receipt: {what}{' from ' + rec['supplier_name'] if rec.get('supplier_name') else ''} "
                f"({rec.get('status', '')})")
    if t == "TestTemplate":
        return f"Test: {rec.get('name', '')}{' (required)' if rec.get('required') else ''} ({rec.get('status', '')})"
    if t == "TestResult":
        return (f"Test result: {rec.get('test_name') or ''}{': ' + rec['result'] if rec.get('result') else ''} "
                f"({rec.get('status', '')})")
    if t == "Nonconformance":
        return (f"Nonconformance{' of ' + rec['part_code'] if rec.get('part_code') else ''}: "
                f"{rec.get('disposition') or 'no disposition yet'} ({rec.get('status', '')})")
    return ""


def demo(hub) -> None:
    """Demo only: policy owners hold the module's roles; a clinic with a supply room, a vaccine fridge and a quarantine
    shelf, a few parts, and their opening stock received by posted moves (under the module's own basic policy, so
    nothing waits for a signature). A dressing kit is an assembly of pads and saline, and a posted build made five:
    the kits' lot traces back to the pad and saline lots in it, and each of those forward to the kits."""
    from practicehub.hub import member_ref

    owners = [m for m in hub.members("person") if hub.is_policy_owner(m)]
    if not owners:
        return
    hub.authz.write([(f"role:{r}", "assignee", member_ref(m["id"])) for m in owners
                     for r in ("stock-keeper", "purchaser", "inventory-manager", "stock-quality")])
    me = {"id": "module:inventory", "kind": "automation", "name": "Inventory demo", "status": "active"}
    site = hub.create_record(me, "Location", {"name": "Main clinic", "kind": "site", "structural": True})
    inside = {"within": f"Location/{site['id']}"}
    room = hub.create_record(me, "Location", {"name": "Supply room", "kind": "room", "purpose": "storage", **inside})
    fridge = hub.create_record(me, "Location", {"name": "Vaccine fridge", "kind": "fridge", "purpose": "storage",
                                                "cold_chain": True, **inside})
    hub.create_record(me, "Location", {"name": "Quarantine shelf", "kind": "shelf", "purpose": "quarantine", **inside})
    year = int(_today(hub)[:4])
    parts = {}
    for code, name, cat, unit, tracking, life, where, at, qty, lots in (
            ("GL-M", "Nitrile gloves, medium", "clinical-supply", "box of 100", "none", None, room, 6, 20,
             [(24, "", None)]),
            ("GZ-10", "Sterile gauze 10x10", "clinical-supply", "pack of 10", "lot", 1095, room, 10, 50,
             [(40, "GZ2291", f"{year + 2}-03-31")]),
            ("SY-3", "Syringe 3 mL", "clinical-supply", "box of 100", "none", None, room, 4, 10, [(5, "", None)]),
            ("VX-FLU", "Influenza vaccine", "vaccine", "dose", "lot", 365, fridge, 15, 40,
             [(10, "FL4410", f"{year}-12-31"), (20, "FL5102", f"{year + 1}-05-31")]),
            ("PAD-5", "Non-adherent pad 5x5", "component", "each", "lot", 1095, room, 10, 50,
             [(30, "PD1180", f"{year + 2}-06-30")]),
            ("SAL-10", "Saline 10 mL", "component", "ampoule", "lot", 730, room, 10, 50,
             [(20, "SA7731", f"{year + 1}-08-31")])):
        part = hub.create_record(me, "Part", {k: v for k, v in {
            "code": code, "name": name, "category": cat, "unit": unit, "tracking": tracking,
            "shelf_life_days": life, "minimum_stock": at, "reorder_quantity": qty,
            "default_location": f"Location/{where['id']}"}.items() if v is not None})
        parts[code] = f"Part/{part['id']}"
        for quantity, lot, expiry in lots:
            move = hub.create_record(me, "StockMove", {k: v for k, v in {
                "kind": "receive", "part": f"Part/{part['id']}", "quantity": quantity,
                "location": f"Location/{where['id']}", "lot_number": lot, "expiry": expiry,
                "reason": "opening stock"}.items() if v})
            hub.update_record(me, f"StockMove/{move['id']}", {"status": "submitted"})
    kit = hub.create_record(me, "Part", {
        "code": "DK-1", "name": "Dressing kit", "category": "assembly", "unit": "kit", "tracking": "lot",
        "minimum_stock": 2, "reorder_quantity": 5, "default_location": f"Location/{room['id']}",
        "description": "Two non-adherent pads and a saline ampoule, packed for a dressing change.",
        "bom": [{"part": parts["PAD-5"], "quantity": 2, "note": "one spare"}, {"part": parts["SAL-10"], "quantity": 1}]})
    build = hub.create_record(me, "Build", {"part": f"Part/{kit['id']}", "quantity": 5, "lot_number": "DK0001",
                                            "location": f"Location/{room['id']}", "note": "the week's dressing kits"})
    hub.update_record(me, f"Build/{build['id']}", {"status": "submitted"})
    # a supplier the gloves and gauze are bought from (listed: the basic policy approves no supplier), and an order
    # for gauze written and not yet submitted
    sup = hub.create_record(me, "Supplier", {
        "name": "Northline Medical Supply", "contact": "Order desk", "phone": "555-0140",
        "scope": "Clinical consumables: gloves, dressings and syringes"})
    for code, number, maker, mpn, days, price in (("GL-M", "NL-44120", "Kestrel Gloves", "KG-NIT-M", 5, "8.50"),
                                                  ("GZ-10", "NL-20310", "Linwood Textiles", "LW-G1010", 10, "1.20")):
        hub.create_record(me, "SupplierPart", {"part": parts[code], "supplier": f"Supplier/{sup['id']}",
                                               "supplier_code": number, "manufacturer": maker, "mpn": mpn,
                                               "lead_time_days": days, "unit_price": price, "primary": True})
    hub.create_record(me, "PurchaseOrder", {"supplier": f"Supplier/{sup['id']}",
                                            "lines": [{"part": parts["GZ-10"], "quantity": 50, "unit_price": "1.20"}]})
