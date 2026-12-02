"""Structural changes to a definition's TOML text, written by code.

A small model cannot reproduce exact text, but it can say what to change: "add a state on-hold", "add a choice
cancelled to the status field". ``apply_ops`` takes the text in force and a list of such operations, and writes the text
by editing it at the right place, as a person would: comments and the order of everything else are kept, and only the
lines of the change are added, replaced or removed (the diff the card shows is computed from the result, never given).

The text is edited line by line, not parsed and written out again (TOML has no writer that keeps comments here). Tables
are found by their headers (``[[state]]``, ``[lifecycle]``), a table's own lines run to the next header, and the lines
of a comment directly above a header belong to it. Every step is checked: the result must still be TOML, and an
operation that cannot be done says exactly why, and the text is not kept.

The words are those of the definitions (state, edge, field, move) and carry nothing of a trade.
"""
from __future__ import annotations

import json
import math
import re
import tomllib


class OpError(ValueError):
    """An operation that cannot be done as asked: what is wrong, said so the model can fix the call."""


NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,40}$")          # a field's name
IDENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,50}$")      # a state's, an edge's or a state value's id
KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,40}$")
# what an operation may carry beside its name: the model writes them flat, the rest goes in ``set``
FLAT = ("label", "tone", "type", "required", "help", "choices", "from", "to", "title", "instructions", "role", "final",
        "value")
OP_NAMES = ("add_field", "remove_field", "set_field", "add_choice", "remove_choice", "add_state", "remove_state",
            "set_state", "add_work", "add_edge", "remove_edge", "set_edge", "add_move", "set_key")
FOR = {"add_field": ("type",), "remove_field": ("type",), "set_field": ("type",), "add_choice": ("type",),
       "remove_choice": ("type",), "add_move": ("type",), "add_state": ("type", "workflow"),
       "remove_state": ("workflow",), "set_state": ("workflow",), "add_work": ("workflow",), "add_edge": ("workflow",),
       "remove_edge": ("workflow",), "set_edge": ("workflow",),
       "set_key": ("type", "view", "skill", "workflow", "block")}
_INSTEAD = {("type", "add_edge"): "add_move {from: [states] or [\"*\"], to, label}: a move of a record type is from states to a state",
            ("type", "set_edge"): "add_move for a new move; a type's moves are changed with edits",
            ("type", "remove_edge"): "edits to remove a move",
            ("workflow", "add_move"): "add_edge {id, label, from, to}", ("workflow", "add_field"): "edits to change a workflow's work",
            ("workflow", "add_choice"): "edits"}
_FIELD_OPS = ("add_field", "remove_field", "set_field", "add_choice", "remove_choice")
TAKES = {   # the arguments each takes (besides op); a stray one is told
    "add_field": ("name", "label", "type", "required", "help", "choices", "set"),
    "remove_field": ("name",),
    "set_field": ("name", "label", "type", "required", "help", "choices", "set"),
    "add_choice": ("name", "value"),
    "remove_choice": ("name", "value"),
    "add_move": ("from", "to", "label", "set"),
    "add_state:type": ("id", "label", "tone", "final"),
    "add_state:workflow": ("id", "label", "tone", "work"),
    "remove_state": ("id",),
    "set_state": ("id", "label", "tone", "set"),
    "add_work": ("id", "title", "role", "instructions"),
    "add_edge": ("id", "label", "from", "to", "set"),
    "remove_edge": ("id",),
    "set_edge": ("id", "label", "from", "to", "set"),
    "set_key": ("set",)}


# ------------------------------------------------------------------------------------------------------- values
def _scalar(v, where: str):
    if isinstance(v, bool) or isinstance(v, int):
        return v
    if isinstance(v, float):
        if not math.isfinite(v):
            raise OpError(f"{where}: a number, not {v}")
        return v
    if isinstance(v, str):
        if len(v) > 4000:
            raise OpError(f"{where}: text longer than 4000 characters")
        return "".join(c for c in v if c == "\n" or c == "\t" or ord(c) >= 32 and ord(c) != 127)
    raise OpError(f"{where}: expected text, a number, true/false, a list of those or a table of those")


def clean(v, where: str):
    """A value to write: text, a number, true/false, a list of those, or a table of those (one level)."""
    if isinstance(v, list):
        if len(v) > 60:
            raise OpError(f"{where}: at most 60 items")
        return [_scalar(x, where) for x in v]
    if isinstance(v, dict):
        if len(v) > 40:
            raise OpError(f"{where}: at most 40 entries")
        for k in v:
            if not isinstance(k, str) or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_ .-]{0,60}$", k):
                raise OpError(f"{where}: {k!r} is not a plain name")
        return {k: _scalar(x, where) for k, x in v.items()}
    return _scalar(v, where)


def _key(k: str) -> str:
    return k if re.match(r"^[A-Za-z0-9_-]+$", k) else json.dumps(k)


def lit(v) -> str:
    """The TOML for a value."""
    if v is True or v is False:
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(lit(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {lit(x)}" for k, x in v.items()) + " }" if v else "{}"
    raise OpError(f"cannot write {v!r}")


# ------------------------------------------------------------------------------------------------------- tables
_HEAD = re.compile(r"^\s*(\[\[?)\s*([^\[\]#=]+?)\s*(\]\]?)\s*(?:#.*)?$")
_TRIPLE = re.compile(r"\"\"\"|'''")
_KEYLINE = re.compile(r"^\s*(\"[^\"]+\"|[A-Za-z0-9_-]+)\s*=")


class Block:
    def __init__(self, path, array, lead, head):
        self.path, self.array, self.lead, self.head, self.end = path, array, lead, head, 0


def _in_string(ln: str, ml):
    """The multi-line string a line leaves open (None when none), given the one it starts in."""
    pos = 0
    while True:
        if ml is None:
            m = _TRIPLE.search(ln, pos)
            if not m:
                return None
            ml, pos = m.group(), m.end()
        else:
            j = ln.find(ml, pos)
            if j < 0:
                return ml
            ml, pos = None, j + 3


def blocks(lines: list[str]) -> list[Block]:
    """Every table header with where its lines run: ``lead`` (its comment lines above), ``head``, ``end`` (the next
    table's lead). Headers inside a multi-line string are not headers."""
    heads, ml = [], None
    for i, ln in enumerate(lines):
        if ml is None:
            m = _HEAD.match(ln)
            if m and len(m.group(1)) == len(m.group(3)):
                heads.append((i, re.sub(r"\s+", "", m.group(2)), len(m.group(1)) == 2))
        ml = _in_string(ln, ml)
    out = []
    for k, (i, path, arr) in enumerate(heads):
        lead = i
        floor = heads[k - 1][0] if k else -1
        while lead - 1 > floor and lines[lead - 1].lstrip().startswith("#"):
            lead -= 1
        out.append(Block(path, arr, lead, i))
    for k, b in enumerate(out):
        b.end = out[k + 1].lead if k + 1 < len(out) else len(lines)
    return out


def _family(bs: list[Block], i: int) -> tuple[int, int]:
    """The block and its sub-tables (``[[state]]`` and its ``[[state.work]]``): (first line, end)."""
    end = bs[i].end
    for b in bs[i + 1:]:
        if b.path.startswith(bs[i].path + "."):
            end = b.end
        else:
            break
    return bs[i].lead, end


def _body(bs: list[Block], i: int, lines) -> tuple[int, int]:
    """The lines holding a table's own keys: after its header, up to the next table of any kind."""
    return bs[i].head + 1, bs[i].end


def _root(bs: list[Block], lines) -> tuple[int, int]:
    return 0, bs[0].lead if bs else len(lines)


def _doc_of(lines, a: int, b: int) -> dict:
    try:
        return tomllib.loads("\n".join(lines[a:b]))
    except tomllib.TOMLDecodeError as exc:
        raise OpError(f"the text is not valid TOML there ({exc}); this cannot be changed by an operation: use edits")


def element(lines, bs, i: int) -> dict:
    """The table's own keys, parsed (``[[state]]``: its id, label and so on, not its sub-tables)."""
    b = bs[i]
    doc = _doc_of(lines, b.head, b.end)
    for part in b.path.split("."):
        doc = doc[part]
        if isinstance(doc, list):
            doc = doc[-1]
    return doc


def find(lines, bs, path: str, key: str, val) -> int | None:
    for i, b in enumerate(bs):
        if b.path == path and b.array:
            try:
                if element(lines, bs, i).get(key) == val:
                    return i
            except (KeyError, IndexError, OpError):
                continue
    return None


def all_of(lines, bs, path: str) -> list[tuple[int, dict]]:
    out = []
    for i, b in enumerate(bs):
        if b.path == path:
            try:
                out.append((i, element(lines, bs, i)))
            except (KeyError, IndexError, OpError):
                continue
    return out


def keys_in(lines, a: int, b: int) -> list[tuple[str, int, int]]:
    """The keys written in lines a..b: (key, first line, last line) (a value may run over several lines)."""
    out, i, ml = [], a, None
    while i < b:
        ln = lines[i]
        m = _KEYLINE.match(ln) if ml is None else None
        if m:
            j = i
            while True:
                try:
                    tomllib.loads("\n".join(lines[i:j + 1]))
                    break
                except tomllib.TOMLDecodeError:
                    j += 1
                    if j >= b or j - i > 300:
                        j = i
                        break
            out.append((m.group(1).strip('"'), i, j))
            i = j + 1
            continue
        ml = _in_string(ln, ml)
        i += 1
    return out


def _comment_of(line: str) -> str:
    """The trailing comment of a one-line key, with the space before it ('' when none)."""
    for m in re.finditer(r"\s+#", line):
        try:
            tomllib.loads(line[:m.start()])
            return line[m.start():]
        except tomllib.TOMLDecodeError:
            continue
    return ""


def set_key(lines, a: int, b: int, key: str, value) -> None:
    """Write key = value in the lines a..b: in place when it is there (a trailing comment is kept), else after the last
    key. ``None`` takes the key away."""
    for k, i, j in keys_in(lines, a, b):
        if k == key:
            if value is None:
                del lines[i:j + 1]
            else:
                lines[i:j + 1] = [f"{_key(key)} = {lit(value)}" + (_comment_of(lines[i]) if i == j else "")]
            return
    if value is None:
        return
    ks = keys_in(lines, a, b)
    lines.insert(ks[-1][2] + 1 if ks else a, f"{_key(key)} = {lit(value)}")


def _content_end(lines, start: int, end: int) -> int:
    e = end
    while e > start + 1 and not lines[e - 1].strip():
        e -= 1
    return e


def insert_after(lines, end: int, new: list[str], start: int = 0) -> None:
    """New lines (a table) after what ends at ``end``, one blank line apart from what is before and after."""
    at = _content_end(lines, start, end)
    block = [""] + new
    if at < len(lines) and lines[at].strip():
        block = block + [""]
    elif at < len(lines) and at + 1 < len(lines) and not lines[at].strip() and not lines[at + 1].strip():
        pass
    lines[at:at] = block


def remove_family(lines, start: int, end: int) -> None:
    ce = _content_end(lines, start, end)
    stop = ce
    if stop < len(lines) and not lines[stop].strip():
        stop += 1
    elif stop >= len(lines) and start > 0 and not lines[start - 1].strip():
        start -= 1
    del lines[start:stop]


# ------------------------------------------------------------------------------------------------------- the ops
def _words(s: str) -> str:
    s = s.replace("-", " ").replace("_", " ").strip()
    return s[:1].upper() + s[1:]


def _text(lines: list[str]) -> str:
    return "\n".join(lines).rstrip("\n") + "\n"


def _extras(op: dict, i: int, name: str, skip=()) -> dict:
    """The flat keys and ``set`` of an operation, cleaned: key -> value (None takes a key away)."""
    out = {}
    for k in FLAT:
        if k in op and k not in skip and k not in ("from", "to", "value", "final", "work", "title", "role", "instructions"):
            out[k] = op[k]
    s = op.get("set")
    if s is not None:
        if not isinstance(s, dict):
            raise OpError(f"op {i} ({name}): set is an object of key: value")
        for k, v in s.items():
            out[k] = v
    res = {}
    for k, v in out.items():
        if not KEY.match(str(k)):
            raise OpError(f"op {i} ({name}): {k!r} is not a key name")
        if k == "id":
            raise OpError(f"op {i} ({name}): an id is not changed; remove it and add another")
        res[k] = None if v is None else clean(v, f"op {i} ({name}): {k}")
    return res


def _need(op: dict, i: int, name: str, *args: str) -> None:
    for a in args:
        if op.get(a) in (None, "", []):
            raise OpError(f"op {i} ({name}): {a} is required (you gave: {', '.join(op.get('_gave') or []) or 'nothing'})")


def _ident(op, i, name, arg="id", pattern=IDENT) -> str:
    v = op.get(arg)
    if not isinstance(v, str) or not pattern.match(v):
        raise OpError(f"op {i} ({name}): {arg} is a short id of letters, digits, - and _ (no spaces), not {v!r}"
                      + (f" (you gave: {', '.join(op.get('_gave') or [])})" if v is None else ""))
    return v


def _new_table(path: str, pairs: list[tuple[str, object]]) -> list[str]:
    return [f"[[{path}]]"] + [f"{_key(k)} = {lit(v)}" for k, v in pairs if v is not None]


def _ordered(first: list[tuple[str, object]], extra: dict) -> list[tuple[str, object]]:
    seen = {k for k, _ in first}
    return first + [(k, v) for k, v in extra.items() if k not in seen and v is not None]


def apply_ops(kind: str, text: str, ops: list, notes: list | None = None) -> str:
    """The text with the operations done, in order. Raises OpError (with the operation's number) for any that cannot be.
    What an operation was given that it does not use is left out and said in ``notes``."""
    if not isinstance(ops, list) or not ops:
        raise OpError("ops is a list of operations")
    lines = text.rstrip("\n").split("\n")
    notes = notes if notes is not None else []
    made: set = set()   # the states an earlier operation of this call added
    for i, op in enumerate(ops, 1):
        if not isinstance(op, dict):
            raise OpError(f"op {i}: an object with op and its arguments")
        name = op.get("op")
        if name not in OP_NAMES:
            raise OpError(f"op {i}: op is one of {', '.join(OP_NAMES)}, not {name!r}")
        if kind not in FOR[name]:
            raise OpError(f"op {i} ({name}): this changes a {' or '.join(FOR[name])}, and this is a {kind}"
                          + (f": use {_INSTEAD[(kind, name)]}" if (kind, name) in _INSTEAD else
                             ": use edits or source" if kind in ("view", "skill", "block") and name != "set_key" else ""))
        op = {**op, "_gave": [k for k in op if k != "op"]}
        if name in _FIELD_OPS and not (isinstance(op.get("name"), str) and NAME.match(op["name"])):
            # said as id, with spaces, or only by its label: the name is its words in snake case
            said = op.get("name") or op.get("id") or op.get("label") or op.get("field")
            if isinstance(said, str) and said.strip():
                op = {**op, "name": re.sub(r"[^a-z0-9]+", "_", said.strip().lower()).strip("_")}
                op.pop("id", None)
                op.pop("field", None)
        takes = TAKES.get(f"{name}:{kind}") or TAKES[name]
        stray = [k for k in op if k not in ("op", "_gave", "_merge", *takes) and op[k] is not None]
        if stray:
            notes.append(f"op {i} ({name}): {', '.join(stray)} left out, {name} does not use them (it takes "
                         f"{', '.join(takes)})")
            op = {k: v for k, v in op.items() if k not in stray}
        if name == "add_state" and isinstance(op.get("id"), str) and (op["id"] in made or _has_state(kind, lines, op["id"])):
            # the state is there (said twice, or by an op before, or already in the text): what this one adds is its words
            if kind == "workflow":
                words = {k: v for k, v in op.items() if k in ("id", "label", "tone") and v}
                if len(words) < 2:
                    raise OpError(f"op {i} ({name}): the state {op['id']!r} is already there; say a label or tone to "
                                  f"change it (set_state), or add_work {{id}} to give it work")
                op, name = {"op": "set_state", "_gave": op.get("_gave"), **words}, "set_state"
            else:
                op = {**op, "_merge": True}
        _DO[name](kind, lines, op, i, name)
        if name == "add_state":
            made.add(op.get("id"))
        try:
            tomllib.loads("\n".join(lines))
        except tomllib.TOMLDecodeError as exc:   # a mistake of ours, or a value that breaks the format
            raise OpError(f"op {i} ({name}): the result is not valid TOML ({exc})")
    return _text(lines)


# --- a record type's fields
def _field_block(lines, bs, name, i, opname) -> int:
    f = find(lines, bs, "field", "name", name)
    if f is None:
        have = [e.get("name") for _, e in all_of(lines, bs, "field")]
        raise OpError(f"op {i} ({opname}): there is no field {name!r} in the text you can change"
                      + (f" (its own fields: {', '.join(map(str, have))})" if have else "")
                      + "; a field the type inherits from its parent is changed on the parent")
    return f


def _add_field(kind, lines, op, i, name):
    bs = blocks(lines)
    n = _ident(op, i, name, "name", NAME)
    if find(lines, bs, "field", "name", n) is not None:
        raise OpError(f"op {i} ({name}): the field {n!r} is already there: use set_field")
    extra = _extras(op, i, name)
    if "choices" in extra and "type" not in extra:
        extra["type"] = "choice"
    if extra.get("type") == "choice" and not extra.get("choices"):
        raise OpError(f"op {i} ({name}): a choice field needs choices (a list of the words it offers)")
    label = extra.pop("label", None) or _words(n)
    rest = {k: extra[k] for k in ("type", "required", "help", "choices") if k in extra}
    rest.update({k: v for k, v in extra.items() if k not in rest})
    pairs = _ordered([("name", n), ("label", label)], rest)
    fields = [(j, bs[j]) for j in range(len(bs)) if bs[j].path == "field" and bs[j].array]
    new = _new_table("field", pairs)
    if fields:
        _, end = _family(bs, fields[-1][0])
        insert_after(lines, end, new, bs[fields[-1][0]].lead)
    else:
        insert_after(lines, len(lines), new)


def _remove_field(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "name")
    f = _field_block(lines, bs, op["name"], i, name)
    remove_family(lines, *_family(bs, f))


def _set_field(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "name")
    f = _field_block(lines, bs, op["name"], i, name)
    extra = _extras(op, i, name)
    if not extra:
        raise OpError(f"op {i} ({name}): say what to set (label, required, help, choices, ... or set)")
    a, b = _body(bs, f, lines)
    for k, v in extra.items():
        set_key(lines, a, b, k, v)
        bs = blocks(lines)
        a, b = _body(bs, find_index(lines, bs, "field", "name", op["name"]), lines)


def find_index(lines, bs, path, key, val) -> int:
    i = find(lines, bs, path, key, val)
    if i is None:
        raise OpError(f"{path} {val!r} is not there")
    return i


def _choices_of(lines, bs, fname, i, opname) -> tuple[int, list]:
    f = _field_block(lines, bs, fname, i, opname)
    ch = element(lines, bs, f).get("choices")
    if not isinstance(ch, list):
        raise OpError(f"op {i} ({opname}): the field {fname!r} is not a choice field (it has no choices)")
    return f, ch


def _add_choice(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "name", "value")
    f, ch = _choices_of(lines, bs, op["name"], i, name)
    v = _ident(op, i, name, "value", re.compile(r"^[^\n]{1,80}$"))
    if v in ch:
        raise OpError(f"op {i} ({name}): {v!r} is already a choice of {op['name']} ({', '.join(ch)})")
    a, b = _body(bs, f, lines)
    set_key(lines, a, b, "choices", ch + [v])


def _remove_choice(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "name", "value")
    f, ch = _choices_of(lines, bs, op["name"], i, name)
    if op["value"] not in ch:
        raise OpError(f"op {i} ({name}): {op['value']!r} is not a choice of {op['name']} ({', '.join(ch)})")
    a, b = _body(bs, f, lines)
    set_key(lines, a, b, "choices", [c for c in ch if c != op["value"]])


# --- a record type's lifecycle: its states are the values of one field, its moves are [[lifecycle.transition]]
def _lifecycle(lines, bs, i, opname) -> tuple[int, dict]:
    li = next((k for k, b in enumerate(bs) if b.path == "lifecycle" and not b.array), None)
    if li is None:
        raise OpError(f"op {i} ({opname}): this type has no [lifecycle] of its own to change (it may take its parent's)")
    return li, element(lines, bs, li)


def _lifecycle_states(lines, bs, lc: dict, i, opname) -> list:
    if isinstance(lc.get("states"), list):
        return lc["states"]
    f = find(lines, bs, "field", "name", lc.get("field"))
    if f is None:
        raise OpError(f"op {i} ({opname}): the state field {lc.get('field')!r} is not one of this type's own fields")
    ch = element(lines, bs, f).get("choices")
    return ch if isinstance(ch, list) else []


def _add_state_type(kind, lines, op, i, name):
    bs = blocks(lines)
    li, lc = _lifecycle(lines, bs, i, name)
    sid = _ident(op, i, name)
    states = _lifecycle_states(lines, bs, lc, i, name)
    if sid in states and not op.get("_merge"):
        raise OpError(f"op {i} ({name}): {sid!r} is already a state ({', '.join(states)})")
    if sid in states:
        pass
    elif isinstance(lc.get("states"), list):
        set_key(lines, *_body(bs, li, lines), "states", states + [sid])
    else:
        f = find(lines, bs, "field", "name", lc.get("field"))
        set_key(lines, *_body(bs, f, lines), "choices", states + [sid])
    for key, arg in (("labels", "label"), ("tones", "tone")):
        if op.get(arg):
            _merge_table(lines, key, {sid: clean(op[arg], f"op {i} ({name}): {arg}")}, i, name)
    if op.get("final") is True:
        bs = blocks(lines)
        li, lc = _lifecycle(lines, bs, i, name)
        if sid not in (lc.get("final") or []):
            set_key(lines, *_body(bs, li, lines), "final", list(lc.get("final") or []) + [sid])


def _merge_table(lines, key: str, add: dict, i, name) -> None:
    """Add entries to lifecycle.labels / lifecycle.tones, whichever form the text uses."""
    bs = blocks(lines)
    sub = next((k for k, b in enumerate(bs) if b.path == f"lifecycle.{key}" and not b.array), None)
    if sub is not None:
        a, b = _body(bs, sub, lines)
        for k, v in add.items():
            set_key(lines, a, b, k, v)
            bs = blocks(lines)
            sub = next(k2 for k2, b2 in enumerate(bs) if b2.path == f"lifecycle.{key}")
            a, b = _body(bs, sub, lines)
        return
    li, lc = _lifecycle(lines, bs, i, name)
    set_key(lines, *_body(bs, li, lines), key, {**(lc.get(key) or {}), **add})


def _add_move(kind, lines, op, i, name):
    bs = blocks(lines)
    li, lc = _lifecycle(lines, bs, i, name)
    states = _lifecycle_states(lines, bs, lc, i, name)
    _need(op, i, name, "from", "to")
    to = op["to"]
    if to not in states:
        raise OpError(f"op {i} ({name}): to {to!r} is not one of the type's states ({', '.join(states)}); add_state first")
    frm = op["from"] if isinstance(op["from"], list) else [op["from"]]
    bad = [f for f in frm if f != "*" and f not in states]
    if bad or not all(isinstance(f, str) for f in frm):
        raise OpError(f"op {i} ({name}): from {bad or frm!r} is not a state ({', '.join(states)}; \"*\" is every state that "
                      f"is not final)")
    extra = _extras(op, i, name)
    pairs = _ordered([("from", frm), ("to", to), ("label", extra.pop("label", None))], extra)
    new = _new_table("lifecycle.transition", pairs)
    moves = [k for k, b in enumerate(bs) if b.path == "lifecycle.transition" and b.array]
    anchor = moves[-1] if moves else li
    start, end = _family(bs, anchor)
    insert_after(lines, end, new, start)


# --- a workflow's states and edges
def _states(lines, bs) -> list[str]:
    return [e.get("id") for _, e in all_of(lines, bs, "state")]


def _work_lines(sid: str, op: dict, lines, bs, i, name, default_title: str) -> list[str]:
    title = op.get("title") or default_title
    role = op.get("role")
    if not role:
        role = next((e.get("role") for _, e in all_of(lines, bs, "state.work") if e.get("role")), None)
    if not role:
        raise OpError(f"op {i} ({name}): say which role does the work (role: the id of a role other steps use)")
    wid = f"{sid}-work"
    if any(e.get("id") == wid for _, e in all_of(lines, bs, "state.work")):
        wid += "-2"
    pairs = [("id", wid), ("title", clean(title, f"op {i} ({name}): title")), ("kind", "task"), ("role", role)]
    if op.get("instructions"):
        pairs.append(("instructions", clean(op["instructions"], f"op {i} ({name}): instructions")))
    # a task has to ask for something: a note, as the work of the other states does
    return (_new_table("state.work", pairs) +
            _new_table("state.work.fields", [("name", "note"), ("label", "Note"), ("type", "text")]))


def _add_state_workflow(kind, lines, op, i, name):
    bs = blocks(lines)
    sid = _ident(op, i, name)
    if sid in _states(lines, bs):
        raise OpError(f"op {i} ({name}): the state {sid!r} is already there ({', '.join(map(str, _states(lines, bs)))})")
    label = clean(op.get("label") or _words(sid), f"op {i} ({name}): label")
    pairs = [("id", sid), ("label", label)] + ([("tone", clean(op["tone"], f"op {i} ({name}): tone"))] if op.get("tone") else [])
    new = _new_table("state", pairs)
    work = op.get("work")
    if work is not None:
        if not isinstance(work, dict):
            raise OpError(f"op {i} ({name}): work is an object: {{title, role, instructions}}")
        extra = [k for k in work if k not in ("title", "role", "instructions")]
        if extra:
            raise OpError(f"op {i} ({name}): work takes title, role and instructions, not {', '.join(extra)}")
        new += [""] + _work_lines(sid, work, lines, bs, i, name, label)
    states = [k for k, b in enumerate(bs) if b.path == "state" and b.array]
    if states:
        start, end = _family(bs, states[-1])
        insert_after(lines, end, new, bs[states[-1]].lead)
    else:
        insert_after(lines, len(lines), new)


def _state_index(lines, bs, sid, i, name) -> int:
    k = find(lines, bs, "state", "id", sid)
    if k is None:
        raise OpError(f"op {i} ({name}): there is no state {sid!r} (the states: {', '.join(map(str, _states(lines, bs)))})")
    return k


def _add_work(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "id")
    k = _state_index(lines, bs, op["id"], i, name)
    start, end = _family(bs, k)
    if any(b.path == "state.work" for b in bs[k + 1:] if start <= b.lead < end):
        raise OpError(f"op {i} ({name}): the state {op['id']!r} has work already: change it with edits")
    label = element(lines, bs, k).get("label") or op["id"]
    new = _work_lines(op["id"], op, lines, bs, i, name, str(label))
    insert_after(lines, end, new, start)


def _edges(lines, bs):
    return all_of(lines, bs, "edge")


def _remove_outcome_refs(lines, edge_id: str) -> None:
    """Take an edge's id out of the ``outcomes`` of the fields that named it."""
    again = True
    while again:
        again = False
        bs = blocks(lines)
        for k, b in enumerate(bs):
            try:
                e = element(lines, bs, k)
            except (KeyError, IndexError, OpError):
                continue
            oc = e.get("outcomes")
            if isinstance(oc, list) and edge_id in oc:
                left = [x for x in oc if x != edge_id]
                set_key(lines, *_body(bs, k, lines), "outcomes", left or None)
                again = True
                break


def _add_edge(kind, lines, op, i, name):
    bs = blocks(lines)
    eid = _ident(op, i, name)
    if eid == "start" or any(e.get("id") == eid for _, e in _edges(lines, bs)):
        raise OpError(f"op {i} ({name}): the edge id {eid!r} is taken (or is 'start'); the edges: "
                      f"{', '.join(str(e.get('id')) for _, e in _edges(lines, bs))}")
    _need(op, i, name, "from", "to")
    st = _states(lines, bs)
    for arg in ("from", "to"):
        if not isinstance(op[arg], str) or op[arg] not in st:
            raise OpError(f"op {i} ({name}): {arg} {op[arg]!r} is not a state of the workflow (the states: "
                          f"{', '.join(map(str, st))}); add_state first")
    extra = _extras(op, i, name)
    pairs = _ordered([("id", eid), ("label", extra.pop("label", None) or _words(eid)), ("from", op["from"]),
                      ("to", op["to"])], extra)
    new = _new_table("edge", pairs)
    edges = [k for k, b in enumerate(bs) if b.path == "edge" and b.array]
    states = [k for k, b in enumerate(bs) if b.path == "state" and b.array]
    anchor = (edges or states or [None])[-1]
    if anchor is None:
        insert_after(lines, len(lines), new)
    else:
        start, end = _family(bs, anchor)
        insert_after(lines, end, new, start)


def _remove_edge(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "id")
    k = find(lines, bs, "edge", "id", op["id"])
    if k is None:
        raise OpError(f"op {i} ({name}): there is no edge {op['id']!r} (the edges: "
                      f"{', '.join(str(e.get('id')) for _, e in _edges(lines, bs))})")
    remove_family(lines, *_family(bs, k))
    _remove_outcome_refs(lines, op["id"])


def _remove_state(kind, lines, op, i, name):
    bs = blocks(lines)
    _need(op, i, name, "id")
    sid = op["id"]
    k = _state_index(lines, bs, sid, i, name)
    for j, b in enumerate(bs):
        if b.path.split(".")[0] == "start" and element(lines, bs, j).get("to") == sid:
            raise OpError(f"op {i} ({name}): {sid!r} is where records start (the [start] table's to): change that with "
                          f"edits first")
    gone = [e.get("id") for _, e in _edges(lines, bs) if sid in (e.get("from"), e.get("to"))]
    # last first, so the line numbers of the earlier ones hold
    for eid in gone:
        bs = blocks(lines)
        remove_family(lines, *_family(bs, find(lines, bs, "edge", "id", eid)))
    bs = blocks(lines)
    remove_family(lines, *_family(bs, _state_index(lines, bs, sid, i, name)))
    for eid in gone:
        _remove_outcome_refs(lines, eid)


def _set_in(path: str, key: str, lines, op, i, name, ident: str):
    bs = blocks(lines)
    _need(op, i, name, "id")
    k = find(lines, bs, path, key, op["id"])
    if k is None:
        have = [str(e.get(key)) for _, e in all_of(lines, bs, path)]
        raise OpError(f"op {i} ({name}): there is no {ident} {op['id']!r} (the {ident}s: {', '.join(have)})")
    extra = {}
    for arg in ("label", "tone", "from", "to"):
        if op.get(arg) is not None:
            extra[arg] = clean(op[arg], f"op {i} ({name}): {arg}")
    extra.update(_extras(op, i, name, skip=("label", "tone")))
    if not extra:
        raise OpError(f"op {i} ({name}): say what to set (label, tone, ... or set)")
    if path == "edge":
        st = _states(lines, bs)
        for arg in ("from", "to"):
            if arg in extra and extra[arg] not in st:
                raise OpError(f"op {i} ({name}): {arg} {extra[arg]!r} is not a state (the states: {', '.join(map(str, st))})")
    for key2, v in extra.items():
        bs = blocks(lines)
        a, b = _body(bs, find_index(lines, bs, path, key, op["id"]), lines)
        set_key(lines, a, b, key2, v)


def _set_state(kind, lines, op, i, name):
    _set_in("state", "id", lines, op, i, name, "state")


def _set_edge(kind, lines, op, i, name):
    _set_in("edge", "id", lines, op, i, name, "edge")


def _set_top(kind, lines, op, i, name):
    s = op.get("set")
    if not isinstance(s, dict) or not s:
        raise OpError(f"op {i} ({name}): set is an object of the top-level keys to write, like {{\"summary\": \"...\"}}")
    for k, v in s.items():
        if not KEY.match(str(k)) or k == "id":
            raise OpError(f"op {i} ({name}): {k!r} cannot be set here" + (" (an id is not changed)" if k == "id" else ""))
        v = None if v is None else clean(v, f"op {i} ({name}): {k}")
        bs = blocks(lines)
        a, b = _root(bs, lines)
        if v is not None and k in [kk for kk, _, _ in keys_in(lines, a, len(lines))] and not any(
                kk == k for kk, _, _ in keys_in(lines, a, b)):
            raise OpError(f"op {i} ({name}): {k} is written inside a table, not at the top: use edits")
        set_key(lines, a, b, k, v)


def _has_state(kind, lines, sid) -> bool:
    bs = blocks(lines)
    try:
        if kind == "workflow":
            return sid in _states(lines, bs)
        li = next((k for k, b in enumerate(bs) if b.path == "lifecycle" and not b.array), None)
        return li is not None and sid in _lifecycle_states(lines, bs, element(lines, bs, li), 0, "add_state")
    except OpError:
        return False


def _add_state(kind, lines, op, i, name):
    (_add_state_type if kind == "type" else _add_state_workflow)(kind, lines, op, i, name)


_DO = {"add_field": _add_field, "remove_field": _remove_field, "set_field": _set_field, "add_choice": _add_choice,
       "remove_choice": _remove_choice, "add_state": _add_state, "remove_state": _remove_state,
       "set_state": _set_state, "add_work": _add_work, "add_edge": _add_edge, "remove_edge": _remove_edge,
       "set_edge": _set_edge, "add_move": _add_move, "set_key": _set_top}
