"""Ownership declared on the type (``owner = "Project"``, ``owner = ["WikiSpace", "WikiPage"]``): which record owns a
record, up the chain to its root, and what follows the owner: the key (``key = { from = "owner" }``: the code of the
root owner, up the chain, starts the key: WEB-42 for a record three owners down from the record coded WEB), the
workflow (``workflow = { id = ..., from = "owner" }``: the one the nearest owner that lists some chooses), and the
records below an owner when it changes (a record moved to another owner, an owner choosing another workflow).

The schema makes the field (``owned_by``, required, a reference to the owner types) and the checks every write already
has refuse a record with no owner or one of another type; this file is what the hub does with the chain. No type is
named here: a module says what owns what."""
from __future__ import annotations

from . import schema

MAX_OWNER_DEPTH = 16  # a chain is never so long; a longer one is a loop the data made (an owner moved under itself)


class OwnersMixin:
    """Walking the owners of a record. ``Hub`` is built on it."""

    def direct_owner(self, rec: dict | None, rt=None) -> str | None:
        """The record that owns ``rec`` (``Type/id``, as the record it names is stored), or None: its type has no owner,
        or it names none that exists. ``rt``: its type, for a record not made yet (it has no ``resourceType``)."""
        rt = rt or self.record_type_for_reading((rec or {}).get("resourceType") or "")
        if rt is None or not rt.owner:
            return None
        return self.resolve_ref(schema.ref_of(schema.first(rec, rt.owner["path"])))

    def owner_follows_parent(self, rt, before: dict | None, data: dict) -> dict:
        """A type that is owned and in a tree, whose owner may be a record of the tree (``owner = ["WikiSpace",
        "WikiPage"]``, ``parent`` a page): a record under another of the tree sits in that record's tree and is owned by
        it, so the two are one record and naming one names the other. Under a record of the tree and no new owner: the
        owner is that record. Owned by a record of the tree and no new parent: it sits under it. Moved to an owner
        outside the tree (a space), it sits at the top. Both changed, or an owner and a parent given that disagree, is left
        as it is: the type's own check refuses what does not fit."""
        if not (rt.owner and rt.parent and not rt.part_of) or rt.parent == rt.owner["field"]:
            return data
        pf, op = rt.field(rt.parent), rt.owner["path"]
        pp = pf["path"]
        up_before = schema.ref_of(schema.first(before, pp)) if before else None
        own_before = schema.ref_of(schema.first(before, op)) if before else None
        up, own = schema.ref_of(schema.first(data, pp)), schema.ref_of(schema.first(data, op))

        def tree_kind(ref):  # whether the record is of a type that sits in this tree and may own this type
            ort = self.record_type_for_reading((ref or "").split("/", 1)[0])
            return ort is not None and any(ort.is_a(x) for x in pf["target"]) and any(ort.is_a(x) for x in rt.owner["target"])
        if up != up_before and own == own_before:
            if up and tree_kind(up):
                return schema.set_in(data, op.split("."), schema.first(data, pp))
        elif own != own_before and up == up_before:
            if own and tree_kind(own):
                return schema.set_in(data, pp.split("."), schema.first(data, op))
            if up_before and up_before == own_before:  # it sat under its old owner: it sits at the top of the new one
                return schema.set_in(data, pp.split("."), None)
        return data

    def owner_chain(self, rec: dict | None, rt=None) -> list[str]:
        """The records that own ``rec``, its owner first and the root last. It stops where a type has no owner, a record
        names none that exists, or an owner is met twice."""
        out: list[str] = []
        ref = self.direct_owner(rec, rt)
        while ref and ref not in out and len(out) < MAX_OWNER_DEPTH:
            out.append(ref)
            ref = self.direct_owner(self.records.read(*ref.split("/", 1)))
        return out

    def owner_scope(self, rec: dict | None, field: str | None, rt=None) -> tuple[str, dict, dict] | None:
        """(its ref, the record, its type) of the nearest owner up the chain whose type has the field ``field`` (the
        code a key starts with, the choice that lists workflows); the type's ``key_code`` field when ``field`` is None."""
        for ref in self.owner_chain(rec, rt):
            owner = self.records.read(*ref.split("/", 1))
            ort = self.record_type_for_reading(ref.split("/", 1)[0])
            if owner is not None and ort is not None and (ort.field(field) if field else ort.code_field):
                return ref, owner, ort
        return None

    def owned_directly(self, ref: str) -> list[str]:
        """The records whose owner is ``ref`` (of the types that name an owner), by reference, in no order."""
        rt = self.record_type_for_reading(ref.split("/", 1)[0])
        names = [f"{t}/{ref.split('/', 1)[1]}" for t in dict.fromkeys([ref.split("/", 1)[0], *(rt.ancestors if rt else ())])]
        out = []
        for row in self.db.links.find({"to_ref": {"$in": names}}):
            ft = row["from_ref"].split("/", 1)[0]
            frt = self.record_type_for_reading(ft)
            f = frt.field(frt.owner["field"]) if frt is not None and frt.owner else None
            if f is None or row["rel"] != f["rel"] or row["from_ref"] in out:
                continue
            rec = self.records.read(*row["from_ref"].split("/", 1))
            if rec is not None and self.direct_owner(rec) == ref:
                out.append(row["from_ref"])
        return out

    def owned_below(self, ref: str) -> list[str]:
        """Every record under ``ref``, its own records and theirs, to the bottom, nearest first."""
        seen: set[str] = {ref}
        out: list[str] = []
        layer = [ref]
        for _ in range(MAX_OWNER_DEPTH):
            nxt = []
            for r in layer:
                for child in self.owned_directly(r):
                    if child not in seen:
                        seen.add(child)
                        nxt.append(child)
            out += nxt
            layer = nxt
            if not layer:
                break
        return out

    def _owner_workflow_choice(self, rt, rec: dict) -> str | None:
        """The workflow the nearest owner that lists some chooses for ``rec`` (``workflow.from = "owner"``): what its
        choice field holds, the type's default when it holds none the type lists. None: no owner has the field."""
        scope = schema.scope_of(rt)
        found = self.owner_scope(rec, scope[1], rt) if scope else None
        if found is None:
            return None
        _, owner, ort = found
        field = ort.field(scope[1])
        value = schema.first(owner, field["path"])
        return value if isinstance(value, str) and value in (field.get("choices") or []) else None

    def _owned_follow(self, member: dict, ref: str, rec: dict, before: dict | None, cause: int | None) -> None:
        """What changed about a record that owns others reaches them: if it moved to another owner, or its own choice
        of workflow changed, each record below it that follows its owner's workflow and now has another is handed over
        (``Hub._hand_over``: its open run stopped, the new workflow started where the record is), all or none: one that
        the new workflow has no state for refuses the change, in words. Nothing is read unless the type's own owner
        or the field some record's workflow is chosen by changed."""
        rt = self.record_type_for_reading(ref.split("/", 1)[0])
        if rt is None:
            return
        chosen = {schema.scope_of(u)[1] for u in self.from_types() if (u.workflow or {}).get("owner")}
        moved = before is not None and rt.owner and not rt.part_of and \
            schema.ref_of(schema.first(before, rt.owner["path"])) != schema.ref_of(schema.first(rec, rt.owner["path"]))
        changed = before is not None and any(
            (f := rt.field(c)) is not None and schema.first(before, f["path"]) != schema.first(rec, f["path"])
            for c in chosen)
        if not (chosen and (moved or changed)):
            return
        todo = []
        for below in self.owned_below(ref):
            row = self.db.records.get(below)
            if row is None:
                continue
            crt = self.record_type_for_reading(row["type"])
            if crt is None or not crt.lifecycle or not (crt.workflow or {}).get("owner"):
                continue
            crt = self.type_for(crt, row["data"])
            new = self._chosen_workflow(crt, row["data"])
            old = (row["data"].get("meta") or {}).get("workflow") or crt.workflow.get("default") or crt.workflow["id"]
            if new == old or schema.sealed(crt, schema.first(row["data"], crt.lifecycle["path"])):
                continue
            why = self._hand_over_refusal(crt, row["data"], new, whose=self.title(row["data"]))
            if why:
                from .hub import Invalid
                raise Invalid(f"{why}, then change {self.title(rec)}")
            todo.append((crt, below, row["data"], old, new))
        for crt, below, data, old, new in todo:
            self._hand_over(member, crt, below, data, old, new, cause)

    def _check_owner_kept(self, rt, ref: str, before: dict, after: dict) -> None:
        """A record may be given to another owner (one change, ``_note_owner_changed``), but never to itself or to
        a record it owns, at any depth: its owner chain would run in a loop. A type whose records are reached only
        through their owner (``hidden``) stays with the owner it was made in (``update_record`` says so)."""
        if not rt.owner or rt.part_of:
            return
        now = self.resolve_ref(schema.ref_of(schema.first(after, rt.owner["path"])))
        if now is None or now == schema.ref_of(schema.first(before, rt.owner["path"])):
            return
        if now == ref or ref in self.owner_chain(self.records.read(*now.split("/", 1))):
            from .hub import Invalid
            word = schema.mid_sentence(rt.label)
            raise Invalid(f"{schema.a_an(word)} is not owned by itself or by what it owns: pick another {rt.field(rt.owner['field'])['label'].lower()}",
                          [f"{rt.field(rt.owner['field'])['label']}: it sits under this {word}"])

    def _note_owner_changed(self, member: dict, rt, ref: str, before: dict, rec: dict, cause: int | None,
                            run_id: str | None) -> int | None:
        """A record given to another owner is one change on the track (``record.owner_changed``: who owned it, who owns
        it now), in the write that made it: its key and workflow follow the new owner as the write already says
        (``record.rekeyed``, ``record.handed_over``), and what it owns follows too (``_owned_follow``). Returns the
        event to carry on from."""
        if not rt.owner or rt.part_of:
            return cause
        was = schema.ref_of(schema.first(before, rt.owner["path"]))
        now = schema.ref_of(schema.first(rec, rt.owner["path"]))
        if was == now:
            return cause
        return self.track.append(member, "record.owner_changed", ref, cause=cause, run_id=run_id,
                                 data={"from": was, "to": now, "field": rt.owner["field"]})
