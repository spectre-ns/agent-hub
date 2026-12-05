"""The data contract between the core and the packs: the core's base types, as Avro schemas.

A pack depends on the core, never the other way. The core reads a pack's records only through a base type
(``schema.project``) and writes them only through one (``schema.compose``); this module states that shape as Avro
record schemas (Apache Avro 1.11 JSON form), versioned with ``CORE_CONTRACT``:

    nova contract export                  the core's base types
    nova contract export --overlay <dir>  and the overlay's (or --module's) types, each naming the base it extends

A pack says which contract it was written for (``requires_core = "1"`` in ``[practice]``, or ``[module]``); a core
with another major version refuses to load it rather than read its records wrongly. Within a major version the
contract only grows: a new optional base field (with a default) is a minor change.

Nothing here needs an Avro library: the schemas are JSON, and ``conforms`` checks a projected value against one, so
a test (or another system reading the export) holds the core to it. Standard library only.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime

from . import schema
from . import decimals

CORE_CONTRACT = "1.19"  # 1.1: a decimal field (exact text) and a table field (an array of rows); 1.2: a type under
# another of the pack's (its extends names that type, its core the base at the root) and abstract types; 1.3: a key
# from a scope record (``key = { from }``, a field marked ``key_code``) and a workflow chosen by a scope record
# (``workflow = { id, from }``); 1.4: a move that names code working out what it writes (``writes``), a trigger's
# ``where`` read on the record and its scope and a run withdrawn when it no longer holds (``ends_when_not``), a history
# chart's ``kept`` list and a window end that is a list, a key's ``adds``, and ``empty`` on a step's choice; 1.5: access
# scoped to a record's members (``[members]`` on a scope type, ``[access] scope`` on a type under one); 1.6: a type's
# ``[keep]`` (``text``, ``title``, ``by``: a person may keep a chat answer as a record of it), a count or chart over a
# record's whole subtree (``via`` its type's own tree field), clock work a module brings (``TICKS``), a credentialed
# outside client for module code (``Hub.outside``), the workflow action ``record.advance`` (with ``say``, the words its move's History gives), a record page's side panels a module
# brings (``PANELS``), and work for an agent that
# reads outside words (a step's ``internet``, an automation's ``unread``, a module's ``OUTSIDE`` and ``UNREAD``); a practice's ``[internet]`` is pinned, and a pack
# written for an earlier core with an empty ``tools`` list on an ``[[internet.mcp]]`` must name its tools (until it does that server
# gives none); 1.7: a workflow's ``trigger.start_guard`` (a guard that may refuse a start in its own words); 1.8: an
# agent profile's ``thinking`` and ``max_thinking`` (low, medium or high), and a chat's thinking level; 1.9: a reference field's ``back`` (the record it names lists, under those words, the records naming it,
# and the record shows it beside its title), a workflow's ``[start] open`` (the person who started it lands on the
# record it made) and a start input's default read from the record (``default = "{{record.title}}"``); 1.10: a view's stacked bar chart (``stack`` on a chart, its parts as
# ``[[widget.column]]``), a timeline's ``progress``, a widget's ``add`` and ``empty``; a module's
# own page (``PAGES``);
# 1.11: a trigger's ``when`` reads ``event.by_kind`` and ``event.by_workflow`` (who made the change), a check that
# names code may say a whole sentence of its own (``schema.Sentence``), a step may act after the run moving its record
# has settled (``Engine.after_advancing``), and lists sort the numbers in text by value (``nova.natural``);
# 1.12: a move's ``only_by`` (only a member a field of the record names, or one holding a role, makes it), a trigger's
# ``where_says`` (the sentence a start refused by its ``where`` says), a type under another names a workflow of its own
# (``workflow`` is no longer fixed to its parent's), and a module's ``UPGRADES`` run as a practice's do, and when a module
# is installed (what a new version does to the records an older one left), a module names the workflows it ``replaces``,
# a record's own ``[[check]]`` may name code (``code``, given the record and what it was) and a type's page offers to add
# under it only while ``adds_when`` holds, and a table's column may say ``row_key`` (a row of its grid left without it is
# dropped, as a blank one is; each row has a Remove button), and ``record.advance`` may name the record the change that
# started the run took its record out from under (``run.before`` holds the fields the change altered, as they were);
# 1.13: an agent profile's ``settle`` (in a chat it keeps a research list in its own words, a markdown task list, and is asked
# to carry on, a bounded number of times, while a question on it is open; each message holding a list carries a
# ``research`` part the chat page draws), and a thinking level ``max`` (``thinking`` and ``max_thinking`` may be low,
# medium, high or max);
# 1.14: ``Hub.outside(..., public=True)``, a keyless, read only client for a public JSON service;
# 1.15: the workflow action ``record.comment`` (a comment appended to a record's thread, by the person who made the move)
# 1.16: a core base type Page; types under a base that names a parent share one tree
# 1.17: a widget's ``every_kind`` (a table or tree of a type in a tree of kinds lists every kind of page the reader may read)
# 1.18: a practice's ``[internet.comments] agents = [...]`` (a web agent listed there answers a person's @ of it with a comment in that thread, and writes nothing else)
# 1.19: a record type's ``owner`` (and ``hidden``; ``part_of`` is the older spelling of both): a required reference ``owned_by``, a key and a workflow taken from the nearest owner
# (``key = { from = "owner" }``, ``workflow = { id, from = "owner" }``); a type's permitted ``[links]`` (a module links only to core types, its own and the modules it requires); a core root type
# ``Record``; an attachment field's ``office`` flag; the base organization (``base = "base"``, an overlay's ``requires``), connectors (``connector.toml``), an overlay's ``scripts/``;
# a practice's words for what a module brings: ``[types.<Id>]`` (key, label, plural, summary, and the pattern of a number series) and ``[role_words.<id>]`` (name, description); and a module's or connector's ``replaces_types``
# (an upgrade turns the records of a type it renamed into the new one in place, ``record.retyped``)
NAMESPACE = "ca.nova.core"

# a base field's type, as Avro (datetimes and dates are ISO text: a booking keeps its local time as written)
_AVRO = {"string": "string", "text": "string", "markdown": "string", "number": "double", "boolean": "boolean", "member": "string",
         "reference": "string", "choice": "string", "date": "string", "datetime": "string", "decimal": "string"}
# a decimal travels as its exact text ("1234.50", ``ph.scale`` places), never as a double that could round it
_LOGICAL = {"date": "iso-date", "datetime": "iso-datetime", "member": "member-id", "reference": "type-slash-id",
            "decimal": "decimal-text"}


def major(version: str) -> str:
    return str(version).split(".", 1)[0]


def check_requires(pack_name: str, wanted: str | None) -> None:
    """A pack written for another major version of the contract is refused (an absent ``requires_core`` is 1)."""
    if wanted is None or str(wanted).strip() == "":
        return
    if not re.fullmatch(r"\d+(\.\d+)?", str(wanted).strip()):
        raise ValueError(f"{pack_name}: requires_core = {wanted!r} is not a contract version (e.g. \"1\" or \"1.0\")")
    if major(wanted) != major(CORE_CONTRACT):
        raise ValueError(f"{pack_name} was written for the core's data contract {wanted}; this core keeps "
                         f"{CORE_CONTRACT}: upgrade the pack (or the core) so they agree")
    if "." in str(wanted) and tuple(map(int, str(wanted).split("."))) > tuple(map(int, CORE_CONTRACT.split("."))):
        raise ValueError(f"{pack_name} needs the core's data contract {wanted}; this core keeps {CORE_CONTRACT}")


def _field(bf: dict) -> dict:
    t: object = {"type": _AVRO.get(bf["type"], "string")}
    if bf["type"] in _LOGICAL:
        t["logicalType"] = _LOGICAL[bf["type"]]
    if bf["type"] == "decimal":
        t["ph.scale"] = bf["scale"]
    if bf["type"] == "table":  # its rows, each a record of its columns
        t = {"type": "array", "items": {"type": "record", "name": f"{bf['name']}_row",
                                        "fields": [_field(c) for c in bf["columns"]]}}
    if bf["type"] == "reference" and bf.get("target"):
        t["ph.targets"] = list(bf["target"])
    if bf.get("list"):
        t = {"type": "array", "items": t}
        out = {"name": bf["name"], "type": t, "default": []}
    elif bf.get("required"):
        out = {"name": bf["name"], "type": t}
    else:
        out = {"name": bf["name"], "type": ["null", t], "default": None}
    if bf.get("label"):
        out["doc"] = bf["label"] + (f": {bf['help']}" if bf.get("help") else "")
    return out


def avro(rt: schema.RecordType) -> dict:
    """A base type as an Avro record schema."""
    out = {"type": "record", "name": rt.id, "namespace": NAMESPACE, "fields": [_field(bf) for bf in rt.fields],
           "ph.contract": CORE_CONTRACT}
    if rt.summary:
        out["doc"] = rt.summary
    return out


def pack_type(rt: schema.RecordType) -> dict:
    """A pack's type, as the contract sees it: what it extends (a core base type, or another of the pack's types,
    with the core base at the root of its chain as ``core``), which of its own fields hold each base field, and
    whether it is abstract (no records of its own). The record schema of its own fields is the pack's affair; this
    is what the core relies on."""
    mapping = {}
    for name, m in rt.base_map.items():
        mapping[name] = {"when": m["when"]} if "when" in m else {"fields": list(m["fields"])}
    direct = rt.extends in schema.bases()
    out = {"type": rt.id, "extends": f"{NAMESPACE}.{rt.extends}" if direct else rt.extends}
    if not direct and rt.base:
        out["core"] = f"{NAMESPACE}.{rt.base}"
    out["base"] = mapping
    if rt.abstract:
        out["abstract"] = True
    return out


def export(types=None) -> dict:
    """The contract: every base type, and (given a pack's record types) how each one that extends a base holds it."""
    out = {"protocol": "NovaCore", "namespace": NAMESPACE, "version": CORE_CONTRACT,
           "types": [avro(b) for k, b in sorted(schema.bases().items())
                     if k != schema.ROOT]}  # Record has no fields: every type is under it, so it is implicit
    if types:
        out["extensions"] = [pack_type(rt) for rt in sorted(types, key=lambda r: r.id) if rt.extends]
    return out


def _is(value, t) -> bool:
    if isinstance(t, list):
        return any(_is(value, x) for x in t)
    if t == "null":
        return value is None
    if isinstance(t, dict):
        if t["type"] == "array":
            return isinstance(value, list) and all(_is(v, t["items"]) for v in value)
        if t["type"] == "record":
            return isinstance(value, dict) and all(
                _is(value.get(f["name"]), f["type"]) for f in t["fields"]) and set(value) <= {f["name"] for f in t["fields"]}
        lt = t.get("logicalType")
        if lt == "decimal-text":  # exact text, or the Decimal a record holds
            v = decimals.text(value) if isinstance(value, decimals.Decimal) else value
            return isinstance(v, str) and bool(re.fullmatch(r"-?\d+(\.\d+)?", v)) and \
                (len(v.partition(".")[2]) == t.get("ph.scale", len(v.partition(".")[2])))
        if not _is(value, t["type"]):
            return False
        try:
            if lt == "iso-date":
                date.fromisoformat(value)
            elif lt == "iso-datetime":
                datetime.fromisoformat(value)
        except ValueError:
            return False
        if lt == "type-slash-id" and not re.fullmatch(r"[A-Za-z][\w]*/[\w.-]+", value):
            return False
        return True
    return {"string": lambda v: isinstance(v, str), "boolean": lambda v: isinstance(v, bool),
            "double": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)}[t](value)


def conforms(base: str, value: dict) -> list[str]:
    """What is wrong with ``value`` (a record projected onto ``base``) against the base's schema; [] when it fits.
    A field the record type leaves out of its ``[base]`` (``false``) is absent, which an optional field allows."""
    sch = avro(schema.bases()[base])
    bad = []
    for f in sch["fields"]:
        if f["name"] not in value:
            if "default" not in f:
                bad.append(f"{f['name']}: required, absent")
            continue
        if not _is(value[f["name"]], f["type"]):
            bad.append(f"{f['name']}: {json.dumps(value[f['name']], default=decimals.jsonable)[:60]} is not {json.dumps(f['type'], default=decimals.jsonable)[:80]}")
    extra = set(value) - {f["name"] for f in sch["fields"]}
    bad += [f"{n}: not a field of {base}" for n in sorted(extra)]
    return bad
