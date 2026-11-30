"""Product lifecycle. Its workflows do the work (``for_each`` over a change order's parts and documents, and over a
verification's requirements); the module meets inventory (the parts), document control and quality at the records,
with no code between them. A change order holds its parts and its requirements alike: in draft, one change at a time,
back in use (approved) at their next revision when it is released."""


def _ref(v) -> str:
    """A reference as stored ("Part/7", or ``{"reference": "Part/7"}``), as its text."""
    return str(v.get("reference") or "") if isinstance(v, dict) else str(v or "")


def _change(hub, run, params) -> tuple[str, dict]:
    ref = str(params.get("change") or run["record"])
    rec = hub.records.read(*ref.split("/", 1)) if ref.startswith("ChangeOrder/") else None
    if rec is None:
        raise ValueError(f"there is no change order {ref}")
    return ref, rec


# what a change order holds: (its list field, the type of what it names, what each is called in a refusal, the
# status it is back in use in when the change is released, the statuses it may be held from)
HELD = (("parts", "Part", "part", "active", ("active", "draft")),
        ("requirements", "Requirement", "requirement", "approved", ("approved", "verified", "draft")))


def _listed(hub, rec: dict) -> dict[str, tuple]:
    """The parts and requirements a change order names, each once, in its order: each with its entry in ``HELD``."""
    out = {}
    for held in HELD:
        for r in (_ref(v) for v in rec.get(held[0]) or []):
            if "/" in r and r not in out and hub.is_a(r.split("/", 1)[0], held[1]):
                out[r] = held
    return out


def _held(hub, cref: str) -> list[str]:
    """The parts and requirements this change holds now."""
    return [r["from_ref"] for r in hub.db.links.find({"to_ref": cref, "rel": "held-by"}, fields=["from_ref"])]


def _restore(hub, actor, run_id: str, ref: str, cref: str) -> None:
    """Let a part (or a requirement) go as it was before this change held it: its fields then (what the workflow
    writes, such as its stock and revision, stays as it is now) and its status then (in use, approved or verified, or a
    draft with its author). Edits made under the change are undone; they are kept in its history."""
    from practicehub.store import DESC
    rtype, rid = ref.split("/", 1)
    now = hub.records.read(rtype, rid)
    if now is None:
        return
    seen, before = False, None
    for v in hub.db.record_versions.find({"type": rtype, "id": rid}, sort=[("version", DESC)]):
        d = v.get("data") or {}
        if _ref(d.get("held_by")) == cref:
            seen = True
        elif seen:
            before = d
            break
    if before is None:  # nothing to go back to: only let it go
        hub.update_record(actor, ref, {"held_by": None}, run_id=run_id)
        return
    rt = hub.record_type(rtype)
    keep = {"resourceType", "id", "meta"} | {f["path"] for f in rt.fields
                                             if f.get("by") == "workflow" and "." not in f["path"]}
    data = {k: None for k in now if k not in keep and k not in before}
    data.update({k: v for k, v in before.items() if k not in keep})
    data["held_by"] = None
    hub.update_record(actor, ref, data, run_id=run_id)


def act_hold(engine, run, step, params, actor):
    """plm.hold: hold each part and requirement the change order names in draft for its next revision (stock and
    builds keep using the revision of a part last released), and let go of any it held that it no longer names.
    Refused, holding nothing, when one is held by another change, is in its own review, or is obsolete: one change at
    a time changes a part or a requirement. ``ok``, ``problem``, ``held`` (what it took hold of now)."""
    hub = engine.hub
    cref, change = _change(hub, run, params)
    listed = _listed(hub, change)
    recs = hub.records.read_many(list(listed))
    problems = []
    for ref, (_, _, word, _, free) in listed.items():
        p = recs.get(ref)
        if p is None:
            problems.append(f"{ref} no longer exists")
            continue
        name, holder = hub.title(p), _ref(p.get("held_by"))
        if holder and holder != cref:
            other = hub.records.read(*holder.split("/", 1)) if "/" in holder else None
            other_name = " ".join(x for x in (hub.key_of(holder), (other or {}).get("title")) if x) or holder
            problems.append(f"{name} is held by {other_name}: one change at a time changes a {word}")
        elif p.get("status") == "in-review":
            problems.append(f"{name} is in review on its own: approve it or send it back first")
        elif p.get("status") not in free:
            problems.append(f"{name} is {p.get('status')}")
    if problems:
        return {"ok": False, "problem": "; ".join(problems), "held": []}
    for ref in _held(hub, cref):
        if ref not in listed:
            _restore(hub, actor, run["id"], ref, cref)
    held = []
    for ref in listed:
        if _ref(recs[ref].get("held_by")) != cref:
            hub.update_record(actor, ref, {"status": "draft", "held_by": cref}, run_id=run["id"])
            held.append(ref)
    return {"ok": True, "problem": "", "held": held}


def _ended_before(rec: dict) -> dict:
    """What a release clears on a requirement besides its hold: a verification of it that ended (passed or failed)
    was of a revision before the new one, so the trace no longer names it and the new revision is verified again. One
    still under way (planned, or run and waiting for review) is kept: it writes how it ends."""
    if rec.get("verification_result") in ("passed", "failed"):
        return {"verification": None, "verification_result": None}
    return {}


def act_release(engine, run, step, params, actor):
    """plm.release: put each part this change holds back in use, and each requirement it holds back to approved, at
    its next revision, without the verification that ended on an earlier one; one it holds but no longer names goes
    back as it was. ``released``: what was put back."""
    hub = engine.hub
    cref, change = _change(hub, run, params)
    listed = _listed(hub, change)
    released = []
    for ref in _held(hub, cref):
        if ref not in listed:
            _restore(hub, actor, run["id"], ref, cref)
            continue
        p = hub.records.read(*ref.split("/", 1))
        hub.update_record(actor, ref, {"status": listed[ref][3], "revision": int(p.get("revision") or 0) + 1,
                                       "held_by": None, **_ended_before(p)}, run_id=run["id"])
        released.append(ref)
    return {"released": released}


def act_unhold(engine, run, step, params, actor):
    """plm.unhold: a cancelled change lets go of every part and requirement it holds, each as it was before the change
    held it. ``restored``: those."""
    hub = engine.hub
    cref, _ = _change(hub, run, params)
    held = _held(hub, cref)
    for ref in held:
        _restore(hub, actor, run["id"], ref, cref)
    return {"restored": held}


ACTIONS = {"plm.hold": act_hold, "plm.release": act_release, "plm.unhold": act_unhold}


def summarize(rec: dict) -> str:
    """A record of the module's named, where its type's own ``title`` gives nothing: by its kind and title alone. Its
    state is beside the name on every page, never in it, so the name stays the same as the record moves."""
    kind = {"ChangeOrder": "Change order", "Requirement": "Requirement", "Verification": "Verification"}.get(
        rec.get("resourceType"))
    if kind is None:
        return ""
    return f"{kind}: {rec['title']}" if rec.get("title") else ""


def demo(hub) -> None:
    """Demo only: policy owners hold the module's roles; a wound care kit (a part whose bill of materials names two
    others) with a specification under document control, a change order to it, still a draft, three approved
    requirements of the kit (a need and two derived from it, satisfied by its specification and its parts), and a
    verification of one of them, planned."""
    from practicehub.hub import member_ref

    owners = [m for m in hub.members("person") if hub.is_policy_owner(m)]
    if not owners:
        return
    hub.authz.write([(f"role:{r}", "assignee", member_ref(m["id"])) for m in owners
                     for r in ("product-owner", "change-board", "verification-engineer")])
    me = {"id": "module:plm", "kind": "automation", "name": "Product lifecycle demo", "status": "active"}
    spec = hub.create_record(me, "Document", {
        "title": "Wound care kit: contents and packing", "number": "SPEC-101", "revision": 1, "status": "approved",
        "owner": owners[0]["id"], "effective": "2026-10-01",
        "body": "## Contents\n\n| Part | Quantity |\n| --- | --- |\n| WC-201 Sterile gauze 10x10 | 2 |\n"
                "| WC-202 Saline 30 mL | 1 |"})
    parts = [hub.create_record(me, "Part", {"code": c, "name": t, "category": "component", "unit": "each",
                                            "tracking": "lot", "owner": owners[0]["id"]})
             for c, t in (("WC-201", "Sterile gauze 10x10"), ("WC-202", "Saline 30 mL"))]
    kit = hub.create_record(me, "Part", {
        "code": "WC-100", "name": "Wound care kit", "category": "assembly", "unit": "kit", "tracking": "lot",
        "owner": owners[0]["id"], "specs": [f"Document/{spec['id']}"],
        "bom": [{"part": f"Part/{parts[0]['id']}", "quantity": 2, "designators": "left pouch"},
                {"part": f"Part/{parts[1]['id']}", "quantity": 1}],
        "description": "A single-use kit for a simple dressing change. Packed to [[Document/" + spec["id"] + "]]."})
    hub.create_record(me, "ChangeOrder", {
        "title": "Larger gauze in the wound care kit", "raised": "2026-11-15", "owner": owners[0]["id"],
        "reason": "Clinicians cut two pads to cover larger wounds. Use **15x15** gauze.",
        "parts": [f"Part/{kit['id']}"], "documents": [f"Document/{spec['id']}"]})
    kit_ref = f"Part/{kit['id']}"
    need = hub.create_record(me, "Requirement", {
        "title": "Opens with one hand", "kind": "need", "status": "approved", "revision": 1, "owner": owners[0]["id"],
        "product": kit_ref, "statement": "Someone wearing gloves can open the kit with one hand.",
        "rationale": "The other hand is often busy when the kit is needed."})
    tear = hub.create_record(me, "Requirement", {
        "title": "Pouch opens at a tear notch", "kind": "product", "status": "approved", "revision": 1,
        "owner": owners[0]["id"], "product": kit_ref, "parent": f"Requirement/{need['id']}", "method": "test",
        "statement": "The pouch shall open at its tear notch with a pull of no more than **10 N**.",
        "acceptance": "Ten pouches from one lot each open at 10 N or less.",
        "satisfied_by": [f"Document/{spec['id']}"]})
    hub.create_record(me, "Requirement", {
        "title": "Every part carries its lot", "kind": "product", "status": "approved", "revision": 1,
        "owner": owners[0]["id"], "product": kit_ref, "parent": f"Requirement/{need['id']}", "method": "inspection",
        "statement": "Every part in the kit shall carry its lot number on its own label.",
        "acceptance": "Each part of five kits shows a lot number that matches the kit's record.",
        "satisfied_by": [f"Part/{p['id']}" for p in parts]})
    hub.create_record(me, "Verification", {
        "title": "Pouch opening force, first lot", "requirements": [f"Requirement/{tear['id']}"], "method": "test",
        "protocol": f"Document/{spec['id']}", "executor": owners[0]["id"],
        "steps": "Pull each pouch open at its notch on the force gauge; write down the peak force.",
        "acceptance": "Ten pouches each open at 10 N or less."})
