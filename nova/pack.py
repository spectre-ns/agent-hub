"""Practice packs: what makes a hub a general practice, a dental office, a law firm or any other practice.

A pack is a directory:

    pack.toml          practice defaults, version, roles, data classes and grants, events, calendar, seed members,
                       and ``modules = [...]``: overlay modules installed with it
    types/*.toml       record types: the object model (``nova/schema.py``)
    workflows/*.toml   the starting workflows (a practice changes them through change control)
    skills/*.toml      what agents know how to do: instructions and the shape of their answer
    blocks/*.toml      reusable, parameterised steps: python code, injected prompts, external engine calls
    views/*.toml       screens and dashboards (``nova/views.py``)
    pack.py            optional: deterministic actions, context providers, stand-in answers, summaries, and
                       ``UPGRADES``: what a new version does to the records an older one left (``Hub.run_pack_upgrades``),
                       ``TICKS``: clock work run every so many seconds, outside any transaction (``Engine.tick``),
                       ``OUTSIDE`` (``{provider id: words}``: providers whose text strangers wrote) and ``UNREAD``
                       (``{action id: {"params": [...], "words": "..."}}``: actions that may send an agent's words
                       unread; ``nova/web_access.py``).
                       A ``facts``, ``summarize`` or stand-in that takes an ``is_a`` argument is given the hub's
                       ``is_a(type, base)``, so it treats a record by its type's family (an overlay's own kind of a
                       pack's type is that type) rather than by its exact type
    lib/*.py           optional, with pack.py: more of its code, a module a file (``lib/<name>.py``). Each runs first,
                       in name order, as a module of its own that sees ``pack`` (pack.py's module) and ``lib`` (every
                       one of them by name); pack.py then runs, seeing ``lib``. One hash covers pack.py and every one
                       of them, and only the bytes that were hashed run (``code_sha256``)

A **custom overlay** is a practice pack that names another as its ``base = "<pack>"``: one client's practice built on a
shared pack. It gets the base's code and every definition, and replaces what it has itself: a ``[practice]`` key at a
time, any other top-level key (``modules``, ``roles``, ``members``...) whole, and a type, workflow, skill, block or view
by its id. It brings no pack.py of its own (the code that runs is the base's, reviewed with it), and a base is not
itself an overlay. So two clinics on the clinic module can choose different modules.

An overlay may also say a module's type's ``key``, ``label``, ``plural`` and ``summary`` (``[types.<TypeId>]``) without
replacing the type (``_apply_type_words``): the practice chooses its own record keys and words for what a module brings.

A **module** (``modules/<id>/module.toml``: document control, quality, product lifecycle...) has the same layout with
``[module]`` in place of ``[practice]``. It adds roles, data classes, grants, events, types, workflows, blocks, skills
and views to whatever practice it is installed in; its workflow, block and view ids start with ``<module id>-``.

A **connector** (``connectors/<id>/connector.toml``, ``nova/connectors.py``) comes from outside Nova (a code host, mail,
chat) and attaches to the overlay (``connectors = ["<id>"]``, settings under ``[connectors.<id>]``) rather than sitting
in the module stack: it has the same layout and hook tables as a module, ``needs`` modules the overlay requires, and
adds only to those modules' definitions.

Everything here is a first version: once installed, the practice owns it and changes it through change control.
``nova pack plan`` shows how a newer pack differs from what the practice runs, and ``pack upgrade`` turns the
differences into proposals for a policy owner to approve.

The core knows no trade: what a practice does is in its modules and packs.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import tomllib
import types
from dataclasses import dataclass, field
from pathlib import Path

from . import overlay_scripts
from .fields import check_spec, normalize

PACKS_DIR = Path(os.environ.get("NOVA_PACKS") or Path(__file__).resolve().parent.parent / "packs")
# Custom overlays (a practice's own choices on a shipped pack, with a ``base``) live apart from the packs: normally in
# the client's own tree, found through NOVA_OVERLAYS (a path list, os.pathsep) or passed by path. The directory
# beside the source holds the examples and demos.
OVERLAYS_DIRS: list[Path] = ([Path(d) for d in os.environ["NOVA_OVERLAYS"].split(os.pathsep) if d]
                             if os.environ.get("NOVA_OVERLAYS")
                             else [Path(__file__).resolve().parent.parent / "overlays"])
OVERLAYS_DIR = OVERLAYS_DIRS[0]
MODULES_DIR = Path(os.environ.get("NOVA_MODULES") or Path(__file__).resolve().parent.parent / "modules")
# The base organization (``base/``, beside ``modules/``): shipped with Nova, an overlay's ``base = "base"``. Not a pack
# (it has no types, code or subjects, and is never installed alone) and not a module (it is not found by a ``requires``);
# a unit of its own, whose file is ``base.toml`` with a ``[base]`` table. See :func:`find_base`, :func:`load_base`.
BASE_ID = "base"
BASE_DIR = Path(os.environ.get("NOVA_BASE") or Path(__file__).resolve().parent.parent / "base")


@dataclass
class Skill:
    id: str
    title: str
    instructions: str
    output: list[dict]
    source: str = ""
    reading: dict | None = None  # how a picture its step carries is read first (``[reading]``, :func:`parse_reading`)
    practice_rules: bool = True  # False: the practice's ``agent_rules`` are not said to this skill's agent
    chat: bool = False  # True: how the agent talks with a person; its instructions are said to it in every chat


def taken(fn, **offered) -> dict:
    """Of ``offered``, the arguments ``fn`` (a pack's code) takes, by name and given a value: the core offers its code
    more as it grows (``today``, ``is_a``), and code written before takes what it always took."""
    import inspect
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}
    return {k: v for k, v in offered.items() if v is not None and k in params}


@dataclass
class Pack:
    id: str
    dir: Path
    practice: dict
    roles: list[dict]
    data_classes: list[dict]
    grants: dict
    members: list[dict]
    calendar: dict
    skills: dict[str, Skill]
    workflow_sources: dict[str, str]
    record_labels: dict[str, str]
    module: object | None = None
    scripts: object | None = None    # a custom overlay's scripts/, run (``nova/overlay_scripts.py``): a namespace by script name
    subjects: list = field(default_factory=list)   # [[subjects]]: who and what its work is about; the first is the main one
    actions: dict = field(default_factory=dict)
    providers: dict = field(default_factory=dict)
    standins: dict = field(default_factory=dict)
    guards: dict = field(default_factory=dict)
    checks: dict = field(default_factory=dict)     # id -> fn(record, ...): a move's check that is code (problems)
    writes: dict = field(default_factory=dict)    # id -> fn(record, ...): what a move writes, as code (a dict of fields)
    ticks: dict = field(default_factory=dict)      # "<module>.<verb>" -> {"every": seconds, "run": fn(hub, now), "name": optional words}: clock work
    upgrades: dict = field(default_factory=dict)   # id -> fn(hub, actor): None until it can run, then what it did
    outside: dict = field(default_factory=dict)    # OUTSIDE: provider id -> words: the providers whose text strangers wrote
    unread: dict = field(default_factory=dict)     # UNREAD: action id -> {params, words}: actions that may send an agent's words unread
    panels: dict = field(default_factory=dict)     # PANELS: "<module>.<name>" -> {"of": type, "show": fn}: a record page's side panels
    pages: dict = field(default_factory=dict)      # PAGES: "<module>.<name>" -> {"title", "exists", "may", "show", "act", "list_of"}: a page of the module's own
    # the same two tables as pack.py DECLARES them, read from the bytes that are hashed without running them: for the
    # checks on workflows and what owners are shown, never to dispatch (nova/web_access.py); ``built``: those a part's
    # code builds, which cannot be read while it is not run ("<part>: UNREAD")
    outside_read: dict = field(default_factory=dict)
    unread_read: dict = field(default_factory=dict)
    built: list = field(default_factory=list)
    block_sources: dict = field(default_factory=dict)
    type_sources: dict = field(default_factory=dict)
    view_sources: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    version: str = "0"
    kind: str = "practice"           # or "module", or "connector" (``nova/connectors.py``)
    modules: list = field(default_factory=list)   # overlay Packs (kind = "module") installed with this one
    module_sha256: str = ""          # of pack.py: written to the track at install and upgrade
    digest: str = ""                 # of every file in the module: what a second policy owner reviews
    skills_fn: object = None         # set by the hub: the skills the practice runs now (under change control)
    types_fn: object = None          # set by the hub: the record types the practice has now
    requires: list = field(default_factory=list)  # modules this one builds on (a CAPA points at a controlled Document)
    requires_version: dict = field(default_factory=dict)  # the least version of each it needs ("inventory>=6"): id → "6"
    extensions: dict = field(default_factory=dict)  # (kind, id) -> TOML that adds to another part's type or view
    portal: dict = field(default_factory=dict)      # [portal]: the online booking portal (``nova/portal.py``)
    models: dict = field(default_factory=dict)      # [[models.hosted]]: models off the premises, and who may use them
    internet: dict = field(default_factory=dict)    # [internet]: the agents with internet access, and what they may reach
    base: str = ""                   # a custom overlay's: the pack it is built on (its ``base``); "" for a pack itself
    named_modules: dict = field(default_factory=dict)  # each module a ``modules`` list names: "overlay" or "pack", by
    #                                                    whose pack.toml names it (``module_reasons``)
    connectors: list = field(default_factory=list)  # Packs (kind = "connector") the overlay attaches: from outside, not in the module stack
    connector_settings: dict = field(default_factory=dict)  # the overlay's ``[connectors.<id>]`` tables: id -> settings
    requires_by: dict = field(default_factory=dict)    # module id -> the overlay whose own ``requires`` names it
    on_base: bool = False                              # an overlay standing on the base organization
    type_words: dict = field(default_factory=dict)     # the overlay's [types.<TypeId>]: key, label, plural, summary it sets on a module's type
    type_numbers: dict = field(default_factory=dict)   # the overlay's [types.<TypeId>] number: the pattern of the type's number series, by type id
    role_words: dict = field(default_factory=dict)     # the overlay's [role_words.<role id>]: name, description it sets on a module's role
    replaces_types: dict = field(default_factory=dict)  # a module's or connector's [module] replaces_types: new type id -> the id it had

    @property
    def name(self) -> str:
        for top in (PACKS_DIR, *OVERLAYS_DIRS):
            if self.dir.parent == top.resolve():
                return self.dir.name
        return str(self.dir)

    def all_parts(self) -> list["Pack"]:
        return [self, *self.modules, *self.connectors]

    # --- lookups, across the practice and its modules
    def event_label(self, action: str) -> str | None:
        """The label a pack or module declares for an event (``[[events]]``: ``id``, ``label``), as the track names it."""
        for part in self.all_parts():
            for ev in part.events:
                if isinstance(ev, dict) and ev.get("id") == action and isinstance(ev.get("label"), str) and ev["label"].strip():
                    return ev["label"].strip()
        return None

    def role_ids(self) -> set[str]:
        return {r["id"] for p in self.all_parts() for r in p.roles}

    def all_data_classes(self) -> list[dict]:
        return [dc for p in self.all_parts() for dc in p.data_classes]

    def class_of(self, rtype: str) -> str | None:
        for dc in self.all_data_classes():
            if rtype in dc.get("record_types", []):
                return dc["id"]
        return None

    def record_types(self) -> list[str]:
        return [t for dc in self.all_data_classes() for t in dc.get("record_types", [])]

    def all_skills(self) -> dict:
        return {k: v for p in self.all_parts() for k, v in p.skills.items()}

    def member_types(self) -> set[str]:
        """Record types whose references name a member of the practice (``Practitioner/<member id>``)."""
        return set(self.practice.get("member_types", ["Member"])) | {"Member"}

    # --- the subjects: who or what the practice's work is about (a patient; a client and a matter; a customer and a
    # product). Each has its own pages; the first is the main one, where the top bar searches.
    @property
    def subject(self) -> dict:
        """The main subject (the first ``[[subjects]]``); ``{}`` for a module, which has none of its own."""
        return self.subjects[0] if self.subjects else {}

    @property
    def subject_type(self) -> str:
        return self.subject.get("type", "")

    def subject_decl(self, type_or_ref) -> dict | None:
        """What the practice says of a subject type (its words, its path), or None when the type is not one of its
        ``[[subjects]]`` (a type that extends Subject without being declared has the pages every record has)."""
        t = str(type_or_ref or "").split("/", 1)[0]
        return next((sd for sd in self.subjects if sd["type"] == t), None)

    def facts(self, rec: dict, today=None, is_a=None) -> dict | None:
        """The headline facts on a subject's page, when a module's or the practice's code says (``facts``); else
        None, and the core shows the type's ``fact = true`` fields. A module answers for the subject types it
        defines and the practice for the rest, so the first answer wins. ``today`` (the practice's date) and
        ``is_a`` (the hub's) go to a ``facts`` that takes them."""
        for part in [*self.modules, self]:
            fn = getattr(part.module, "facts", None) if part.module else None
            if fn:
                try:
                    found = fn(rec, **taken(fn, today=today, is_a=is_a))
                    if found is not None:
                        return found
                except Exception:  # cosmetic, like summaries
                    pass
        return None

    def summarize(self, rec: dict, is_a=None) -> str | None:
        """A record's name, when a module's or the practice's code gives one (``summarize``); else None, and the
        core names it from its type's ``title``. ``is_a`` (the hub's) goes to a ``summarize`` that takes it."""
        for part in [*self.modules, self]:  # a module summarizes its own types; the practice the rest
            fn = getattr(part.module, "summarize", None) if part.module else None
            if fn:
                try:
                    text = fn(rec, **taken(fn, is_a=is_a))
                    if text:
                        return text
                except Exception:  # a summary is cosmetic; never let it break a page
                    pass
        return None

    def check_workflow(self, wf) -> list[str]:
        """Pack-level checks of a parsed workflow (roles, skills, actions, data classes exist)."""
        from .engine import CORE_ACTIONS, CORE_PROVIDERS

        problems = []
        roles = self.role_ids()
        classes = {dc["id"] for dc in self.all_data_classes()}
        skills = self.skills_fn() if self.skills_fn else self.all_skills()
        types = self.types_fn() if self.types_fn else set(self.record_types())
        if wf.record and wf.record not in types:
            problems.append(f"record: {wf.record!r} is not a record type of this practice")
        for r in wf.starters:
            if r not in roles:
                problems.append(f"trigger.starters: there is no role {r!r}")
        if getattr(wf, "deadline_escalate_to", None) and wf.deadline_escalate_to not in roles:
            problems.append(f"deadline: there is no role {wf.deadline_escalate_to!r} (roles: {', '.join(sorted(roles))})")
        for r in getattr(wf, "cancel_by", None) or []:
            if r not in roles:
                problems.append(f"cancel_by: there is no role {r!r} (roles: {', '.join(sorted(roles))})")
        if getattr(wf, "start_guard", None) and wf.start_guard not in self.guards:
            problems.append(f"trigger.start_guard: there is no guard {wf.start_guard!r} (a pack.py's GUARDS names "
                            f"it)")
        for s in getattr(wf, "on_cancel", None) or []:
            if s.action and s.action not in CORE_ACTIONS and s.action not in self.actions:
                known = sorted(set(CORE_ACTIONS) | set(self.actions))
                problems.append(f"on_cancel {s.id}: there is no action {s.action!r} (actions: {', '.join(known)})")
        for s in wf.steps:
            if s.role and s.role not in roles:
                problems.append(f"step {s.id}: there is no role {s.role!r} (roles: {', '.join(sorted(roles))})")
            for r in (s.escalate_to, s.people_role):
                if r and r not in roles:
                    problems.append(f"step {s.id}: there is no role {r!r} (roles: {', '.join(sorted(roles))})")
            if s.skill and s.skill not in skills:
                problems.append(f"step {s.id}: there is no skill {s.skill!r}")
            for f in s.fields:
                for r in f.get("roles") or []:
                    if r not in roles:
                        problems.append(f"step {s.id}: field {f['name']}: there is no role {r!r} (roles: "
                                        f"{', '.join(sorted(roles))})")
            if s.action and s.action not in CORE_ACTIONS and s.action not in self.actions:
                known = sorted(set(CORE_ACTIONS) | set(self.actions))
                problems.append(f"step {s.id}: there is no action {s.action!r} (actions: {', '.join(known)})")
            for c in s.context:
                if c.startswith("record:"):
                    if c[7:] not in classes:
                        problems.append(f"step {s.id}: context {c!r}: there is no data class {c[7:]!r}")
                elif c.startswith("file:"):
                    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", c[5:]):
                        problems.append(f"step {s.id}: context {c!r}: file: names an attachment field of the run's "
                                        f"record, e.g. file:document")
                    elif not any(x.startswith("record:") for x in s.context):
                        problems.append(f"step {s.id}: context {c!r}: say the data class the run's record is read in "
                                        f"too (record:<class>): the file is that record's")
                elif c.startswith("provider:"):
                    name = c[9:]
                    if name not in CORE_PROVIDERS and name not in self.providers:
                        problems.append(f"step {s.id}: context {c!r}: there is no provider {name!r}")
        return problems


SKILL_ID = re.compile(r"[a-z][a-z0-9\-]*")


def parse_skill(source: str) -> Skill:
    """A skill: what an agent is told to do, and the shape of its answer (``kind = "skill"`` under change control).
    ``practice_rules = false``: its work touches nothing the practice's own rules for its agents (``agent_rules``,
    written for its trade) are about, so they are not said to it: a module that no one trade owns says so for its
    skills, or an agent would carry a trade's words into work that has none. ``chat = true``: this skill is how its
    agent talks with a person, so its instructions are said to the agent in every chat (``Chat._rules``); a skill
    that does not say so is for the steps that name it."""
    from .workflows import DefinitionError

    try:
        s = tomllib.loads(source)
    except tomllib.TOMLDecodeError as exc:
        raise DefinitionError([f"The skill is not valid TOML: {exc}"]) from None
    problems = []
    sid = str(s.get("id", ""))
    if not SKILL_ID.fullmatch(sid) or sid == "new":
        problems.append("id: give the skill an id of lower-case letters, digits and dashes")
    if not str(s.get("instructions", "")).strip():
        problems.append("instructions: say what the agent is to do")
    problems += [q for spec in s.get("output", []) for q in check_spec(spec)]
    reading, more = parse_reading(s.get("reading"), s.get("output", []))
    problems += more
    if not isinstance(s.get("practice_rules", True), bool):
        problems.append("practice_rules: true or false")
    if not isinstance(s.get("chat", False), bool):
        problems.append("chat: true or false")
    if problems:
        raise DefinitionError(problems)
    return Skill(id=sid, title=str(s.get("title", sid)), instructions=str(s.get("instructions", "")).strip(),
                 output=[normalize(f) for f in s.get("output", [])], source=source, reading=reading,
                 practice_rules=s.get("practice_rules", True), chat=s.get("chat", False))


READ_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def parse_reading(r, output: list) -> tuple[dict | None, list[str]]:
    """A skill's ``[reading]``: how a picture its step carries is read, by the agent's reading model (its profile's
    ``reading_model``), before the step is answered from what was read. ``words``: the output field (text) the
    picture's words go in, as read; the answering model does not write it. ``[[reading.form]]``: a kind of document,
    known by its words (``says``: any of these, whole, in any case), and the ``fields`` read from a picture of one
    (each a key the reading model fills, named for what it holds: ``box_14_employment_income``). Its ``answer``: the
    output fields given as read, which the answering model is not asked: an output takes one field's value
    (``amount = "box_14_employment_income"``), and a text output takes a line, ``label: value``, for each of its
    fields that was read (``boxes = { "16" = "box_16_cpp" }``). Its ``always``: the fields every document of the form
    has (a T4's boxes 24 and 26), each of which, not read with the rest, is asked for again, alone (a reading model
    asked many keys at once leaves some out; asked again for all it left out, it fills boxes the document does not
    have). A picture whose words are no form's is answered from its words alone. ``(reading, problems)``."""
    if r is None:
        return None, []
    if not isinstance(r, dict):
        return None, ["reading: a table, with words and its forms"]
    problems = []
    extra = sorted(set(r) - {"words", "form"})
    if extra:
        problems.append(f"reading holds words and form, not {', '.join(extra)}")
    words = r.get("words")
    kinds = {str(f.get("name")): f.get("type") for f in output if isinstance(f, dict)}
    if words is not None and kinds.get(str(words)) != "text":
        problems.append(f"reading.words: {words!r} is not a text field of the skill's output")
    forms = []
    for i, f in enumerate(r.get("form") or []):
        says = f.get("says") if isinstance(f, dict) else None
        keys = f.get("fields") if isinstance(f, dict) else None
        if not isinstance(f, dict) or sorted(set(f) - {"says", "fields", "answer", "always"}):
            problems.append(f"reading.form {i + 1}: says, fields, answer and always, nothing else")
            continue
        if not says or not isinstance(says, list) or not all(isinstance(w, str) and w.strip() for w in says):
            problems.append(f"reading.form {i + 1}: says is a list of the words a document of this form has")
        if not keys or not isinstance(keys, list) or not all(isinstance(k, str) and READ_KEY.fullmatch(k)
                                                             for k in keys) or len(set(keys)) != len(keys):
            problems.append(f"reading.form {i + 1}: fields is a list of keys (letters, digits and _), each once")
            continue
        answer, before = f.get("answer") or {}, len(problems)
        if not isinstance(answer, dict):
            problems.append(f"reading.form {i + 1}: answer is a table of the output fields given as read")
            answer = {}
        for name, src in answer.items():
            if name not in kinds or name == words:
                problems.append(f"reading.form {i + 1}: answer.{name} is not a field of the skill's output (its "
                                f"words go in {words})" if name == words and words else
                                f"reading.form {i + 1}: answer.{name} is not a field of the skill's output")
            elif isinstance(src, str) and src in keys:
                continue
            elif (isinstance(src, dict) and src and kinds[name] == "text"
                  and all(isinstance(k, str) and k.strip() and v in keys for k, v in src.items())):
                continue
            else:
                problems.append(f"reading.form {i + 1}: answer.{name} names one of the form's fields, or (a text "
                                f"field) its lines, each label naming one")
        always = f.get("always") or []
        if not isinstance(always, list) or not all(isinstance(k, str) and k in keys for k in always):
            problems.append(f"reading.form {i + 1}: always lists some of its fields, the ones every such document has")
        if len(problems) == before:
            forms.append({"says": [w.strip() for w in says], "fields": list(keys),
                          "answer": {k: (dict(v) if isinstance(v, dict) else v) for k, v in answer.items()},
                          **({"always": list(always)} if always else {})})
    if not words and not forms and not problems:
        problems.append("reading: name the field its words go in (words), a form to read, or both")
    return ({"words": str(words) if words else None, "forms": forms} if not problems else None), problems


def reading_form(reading: dict | None, words: str) -> dict | None:
    """The first of a reading's forms whose words (``says``) the picture's words have, whole and in any case."""
    for f in (reading or {}).get("forms") or []:
        if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", words or "", re.I) for w in f["says"]):
            return f
    return None


def _code(code_dir: Path) -> dict[str, bytes] | None:
    """A pack's code, as bytes by path: ``pack.py``, and each ``lib/<name>.py`` (none without a pack.py)."""
    libs = sorted((code_dir / "lib").glob("*.py")) if (code_dir / "lib").is_dir() else []
    if not (code_dir / "pack.py").exists():
        if libs:
            raise ValueError(f"{code_dir.name}: lib/ holds more of a pack.py's code, and there is no pack.py")
        return None
    out = {"pack.py": (code_dir / "pack.py").read_bytes()}
    for p in libs:
        if not p.stem.isidentifier() or p.stem.startswith("_"):
            raise ValueError(f"{code_dir.name}: lib/{p.name}: a module's name is a Python name, not starting with _")
        out[f"lib/{p.name}"] = p.read_bytes()
    return out


def code_sha256(code: dict[str, bytes] | None) -> str:
    """One hash over a pack's code: pack.py's own sha256 when it is the whole of it (so a pack that adds no lib/ keeps
    the hash it was installed with), else over every file's path and bytes."""
    if not code:
        return ""
    if list(code) == ["pack.py"]:
        return hashlib.sha256(code["pack.py"]).hexdigest()
    h = hashlib.sha256()
    for path in sorted(code):
        h.update(path.encode() + b"\0" + code[path] + b"\0")
    return h.hexdigest()


def _load_module(pack_dir: Path, pack_id: str, code: dict[str, bytes] | None = None):
    """Run a pack's code. ``code``: the bytes that were hashed (``_code``), so what runs is exactly what was checked:
    each ``lib/<name>.py`` first, in name order, then pack.py."""
    code = _code(pack_dir) if code is None else code
    if not code:
        return None
    name = f"nova_pack_{pack_id.replace('-', '_')}"
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, pack_dir / "pack.py"))
    lib = types.SimpleNamespace()
    for path in sorted(p for p in code if p != "pack.py"):
        stem = path[len("lib/"):-len(".py")]
        part = importlib.util.module_from_spec(importlib.util.spec_from_file_location(f"{name}_{stem}",
                                                                                     pack_dir / path))
        part.__dict__.update(pack=mod, lib=lib)
        setattr(lib, stem, part)
        exec(compile(code[path], str(pack_dir / path), "exec"), part.__dict__)
    mod.__dict__["lib"] = lib
    exec(compile(code["pack.py"], str(pack_dir / "pack.py"), "exec"), mod.__dict__)
    return mod


# The first part of every address the core serves: a subject's path is none of these (``/patients`` is the pack's to
# name, ``/records`` is not). tests/test_neutral_pack.py holds this to the web app's routes.
TOP_SEGMENTS = frozenset({
    "", "access", "api", "blocks", "board", "create", "define", "items", "login", "logout", "me", "modules", "notices",
    "outbox", "records", "runs", "schedule", "settings", "setup", "start", "static", "team", "track", "views",
    "workflows", "wopi", "oidc", "mcp", "oauth", ".well-known", "chat", "agents", "pages"})
SUBJECT_KEYS = {"type", "label", "plural", "path", "icon", "registered_event", "register_label", "search_hint"}
SUBJECT_ICONS = ("people", "records", "list", "board", "team", "module")


def _subjects(doc: dict, kind: str = "practice") -> list[dict]:
    """Who and what the practice's work is about. The pack says so (``[[subjects]]``, each with ``type = "Patient"``,
    ``"Client"``, ``"Product"``): the core assumes no profession, and not that there is only one."""
    import difflib
    if "subject" in doc:
        raise ValueError("pack.toml: [subject] is written [[subjects]] (a practice may have several; the first is "
                         "the main one)")
    rows = doc.get("subjects", [])
    if kind != "practice":
        if rows:
            raise ValueError(f"{UNIT_FILES[kind]}: a {kind} adds to a practice; the practice's [[subjects]] say who its work "
                             "is about")
        return []
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ValueError("pack.toml: [[subjects]] is required: at least one, each with the type (extending the "
                         "core's Subject) that the practice's work is about")
    out = []
    for s in rows:
        t = s.get("type")
        if not t or not isinstance(t, str):
            raise ValueError("pack.toml: [[subjects]] type is required (a record type that extends the core's Subject)")
        for k in sorted(set(s) - SUBJECT_KEYS):
            near = difflib.get_close_matches(k, sorted(SUBJECT_KEYS), 1)
            raise ValueError(f"pack.toml: [[subjects]] {t}: unknown key {k!r}"
                             + (f" (did you mean {near[0]!r}?)" if near else ""))
        label = str(s.get("label", t))
        sd = {"type": t, "label": label, "plural": str(s.get("plural", label + "s")),
              "path": str(s.get("path", (label + "s").lower().replace(" ", "-"))),
              "icon": str(s.get("icon", "people")),
              "registered_event": str(s.get("registered_event", f"{t.lower()}.registered")),
              "register_label": str(s.get("register_label", f"Start {label.lower()} intake")),
              "search_hint": str(s.get("search_hint", "name or number"))}
        if not re.fullmatch(r"[a-z][a-z0-9-]*", sd["path"]):
            raise ValueError(f"pack.toml: [[subjects]] {t}: path {sd['path']!r} is lower-case letters, digits and "
                             "dashes (it is part of an address)")
        if sd["path"] in TOP_SEGMENTS:
            raise ValueError(f"pack.toml: [[subjects]] {t}: /{sd['path']} is an address of the hub's own; give it "
                             "another path")
        if sd["icon"] not in SUBJECT_ICONS:
            raise ValueError(f"pack.toml: [[subjects]] {t}: icon is one of {', '.join(SUBJECT_ICONS)}")
        for other in out:
            for k in ("type", "path"):
                if other[k] == sd[k]:
                    raise ValueError(f"pack.toml: [[subjects]]: two subjects have the {k} {sd[k]!r}")
        out.append(sd)
    return out


def subjects_from_pinned(old: dict) -> list[dict]:
    """The ``[[subjects]]`` a practice's pinned ``subject`` (the one subject a hub put into force before a practice
    could name several) reads as: the same type, words and path; what it never said is the default."""
    if not isinstance(old, dict):
        raise ValueError("a pinned subject is a table")
    return _subjects({"subjects": [old]})


def _sources(d: Path) -> dict[str, str]:
    out = {}
    for p in sorted(d.glob("*.toml")) if d.is_dir() else []:
        src = p.read_text()
        out[str(tomllib.loads(src)["id"])] = src
    return out


class ModuleChanged(ValueError):
    """A module's pack.py is not the code that was installed: it is not run until someone upgrades to it."""


EXTENDS = {"types": "type", "views": "view", "workflows": "workflow"}


def _extensions(d: Path) -> dict:
    """``extends/types/<Type>.toml``, ``extends/views/<view>.toml`` and ``extends/workflows/<id>.toml``: fields,
    signatures, lifecycle moves, columns, widgets, or a workflow's states and edges (``[[state]]``, ``[[edge]]``; work
    on a state it has, ``[[state]] state = "<id>"`` with ``[[state.work]]``; automations on an edge it has,
    ``[[edge]] edge = "<id>"`` with ``[[edge.do]]``: ``nova/states.py``) a module adds to a definition another
    part of the practice owns. A practice changes or removes what others own through change control. Only additions:
    every value is a list of tables (``[[field]]``, ``[[lifecycle.transition]]``), appended to what the practice has."""
    out = {}
    for sub, kind in EXTENDS.items():
        for p in sorted((d / "extends" / sub).glob("*.toml")) if (d / "extends" / sub).is_dir() else []:
            src = p.read_text()
            doc = tomllib.loads(src)
            def additions(v):
                return isinstance(v, list) and all(isinstance(x, dict) for x in v)
            def link_table(k, v):  # a type's [links]: links.budget = ["Document"], or one with its own table
                return kind == "type" and k == "links" and isinstance(v, dict) and v and all(
                    isinstance(x, dict) or (isinstance(x, list) and all(isinstance(t, str) for t in x)) for x in v.values())
            def also_table(k, v):  # a type's [also]: keys the type leaves unset (standard, active, workflow, lifecycle...)
                return kind == "type" and k == "also" and isinstance(v, dict) and bool(v)
            bad = [k for k, v in doc.items()
                   if not (additions(v) or link_table(k, v) or also_table(k, v)
                           or (isinstance(v, dict) and v and all(additions(x) for x in v.values())))]
            if kind == "workflow":
                bad += [k for k in doc if k not in ("state", "edge") and k not in bad]
            if bad:
                raise ValueError(f"extends/{sub}/{p.name}: only adds lists of tables ([[field]], [[state]], "
                                 f"[[edge]], [[lifecycle.transition]]...), not {', '.join(bad)}")
            out[(kind, p.stem)] = src
    return out


def _merged_ext(layers: list[Path]) -> dict:
    return {k: v for d in layers for k, v in _extensions(d).items()}


def _base_of(d: Path) -> object:
    """The ``base`` a pack.toml names, or None; a file that does not read is left for ``load`` to name."""
    try:
        return tomllib.loads((d / "pack.toml").read_text()).get("base")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None


def _in(d: Path, tops) -> bool:
    return any(d.parent == t.resolve() for t in tops)


def _kept_apart(d: Path) -> Path:
    """A practice found where packs or overlays are kept must be what that directory holds: an overlay (one that names
    a ``base``) is kept among the overlays, a pack among the packs. A path anywhere else is taken as it is."""
    if _in(d, [PACKS_DIR]) and _base_of(d):
        raise ValueError(f"{d.name} names a base, so it is an overlay, not a pack: it belongs among the overlays "
                         f"({', '.join(map(str, OVERLAYS_DIRS))}), not in {PACKS_DIR}")
    if _in(d, OVERLAYS_DIRS) and not _base_of(d):
        raise ValueError(f"{d.name} names no base, so it is a pack, not an overlay: it belongs in {PACKS_DIR}, "
                         f"not among the overlays")
    return d


def find(name_or_path: str, kind: str = "practice") -> Path:
    """A practice pack or module by path, or by name: a practice's name in the packs, then the overlays (a name in both
    is refused, never one picked); a module's in the modules."""
    p = Path(name_or_path)
    marker = "pack.toml" if kind == "practice" else "module.toml"
    if (p / marker).exists():
        return _kept_apart(p.resolve()) if kind == "practice" else p.resolve()
    if kind == "practice":
        seen: dict[Path, Path] = {}
        for top in (PACKS_DIR, *OVERLAYS_DIRS):
            if (top / name_or_path / marker).exists():
                seen.setdefault((top / name_or_path).resolve(), top)
        if len(seen) > 1:
            raise ValueError(f"{name_or_path} is found in more than one place ({', '.join(map(str, seen))}): a name "
                             f"is kept by one only; pass the path of the one meant")
        if seen:
            return _kept_apart(next(iter(seen)))
    elif (MODULES_DIR / name_or_path / marker).exists():
        return (MODULES_DIR / name_or_path).resolve()
    raise FileNotFoundError(f"no {kind} {'pack' if kind == 'practice' else ''} at {name_or_path}".replace("  ", " "))


def load_module(name_or_path: str, expect_sha256: str | None = None, *, run_code: bool = True,
                expect_digest: str | None = None) -> Pack:
    """An overlay module (document control, quality, product lifecycle...): a pack with ``[module]`` instead of
    ``[practice]``. ``expect_sha256``: the pack.py that was installed; other code is refused before it runs.
    ``expect_digest``: every file as it was reviewed and installed (code and definitions); a module whose files differ
    is refused before its code runs. ``run_code=False`` reads its definitions only (to list or plan it), without
    running its pack.py."""
    if expect_digest:
        pack_dir = find(name_or_path, "module")
        now = digest(pack_dir)
        if now != expect_digest:
            load(name_or_path, kind="module", run_code=False)  # a file that does not read is named as such first
            raise ModuleChanged(f"the files of the {pack_dir.name} module are not the ones that were reviewed and "
                                f"installed (it was {expect_digest[:12]}, it is {now[:12]} now): it is not run until a "
                                f"policy owner reviews and upgrades it")
    m = load(name_or_path, kind="module", expect_sha256=expect_sha256, run_code=run_code)
    if expect_digest and m.digest != expect_digest:  # changed between the check and the read
        raise ModuleChanged(f"the files of the {m.id} module changed while it was being loaded: it is not run until "
                            f"a policy owner reviews and upgrades it")
    return m


BASE_NO = ("types", "pack.py", "lib", "scripts", "blocks")  # what the base organization never carries
BASE_KEYS = {"version", "base", "requires", "roles", "members", "data_classes", "grants", "events", "calendar",
             "record_labels", "portal", "models", "internet", "shortcuts"}


def find_base() -> Path:
    """The directory of the base organization (``base/base.toml``), as ``NOVA_BASE`` or ``BASE_DIR`` says; it is
    checked to be one that brings no types and no code."""
    d = Path(BASE_DIR).resolve()
    if not (d / "base.toml").exists():
        raise FileNotFoundError(f"no base organization at {d} (base.toml is not there)")
    check_base_dir(d)
    return d


def check_base_dir(d: Path) -> None:
    """The base organization brings no types: nothing of a trade (types, code, blocks, subjects). It holds settings,
    roles, members, views, screens and skills, and what it needs of modules (``requires``)."""
    for name in BASE_NO:
        if (d / name).exists():
            raise ValueError(f"the base organization ({d}) brings no {name if name != 'pack.py' else 'code'}: "
                             f"{name}{'/' if (d / name).is_dir() else ''} is not allowed there; types come from "
                             f"modules, and an overlay requires them")
    doc = tomllib.loads((d / "base.toml").read_text())
    for k in ("subjects", "subject", "modules"):
        if k in doc:
            raise ValueError(f"the base organization ({d}) names no {k}: who the work is about is the overlay's "
                             f"[[subjects]], and its modules are what it requires")
    extra = sorted(set(doc) - BASE_KEYS)
    if extra:
        raise ValueError(f"base.toml: unknown key {extra[0]!r}")


@dataclass
class BaseOrg:
    """The base organization as read from disk, for a caller that wants what it holds (settings, roles, members, views,
    skills) without an overlay: the hub's defaults, the CLI's status. ``practice`` is its ``[base]`` table."""
    dir: Path
    version: str
    practice: dict
    roles: list
    members: list
    requires: list
    requires_version: dict
    view_sources: dict
    skills: dict
    workflow_sources: dict
    digest: str


def load_base() -> BaseOrg:
    """Read the base organization (``find_base``): a clean call for the hub, the CLI and the tests. Runs no code."""
    d = find_base()
    doc = _layer_doc(d, "practice")
    needs = _merged_requires([doc], "the base organization")
    skills = {}
    for p in sorted((d / "skills").glob("*.toml")):
        sk = parse_skill(p.read_text())
        skills[sk.id] = sk
    workflows = {tomllib.loads(p.read_text())["id"]: p.read_text() for p in sorted((d / "workflows").glob("*.toml"))}
    return BaseOrg(dir=d, version=str(doc.get("version") or doc["practice"].get("version", "0")),
                   practice=doc["practice"], roles=list(doc.get("roles", [])), members=list(doc.get("members", [])),
                   requires=[r for r, _ in needs], requires_version={r: v for r, v in needs if v},
                   view_sources=_sources(d / "views"), skills=skills, workflow_sources=workflows,
                   digest=_files_digest(d))


def _layer_doc(d: Path, kind: str) -> dict:
    """One layer's toml: a pack's ``pack.toml`` or a module's ``module.toml`` as it is, the base organization's
    ``base.toml`` with its ``[base]`` table read as ``[practice]``, which is how the layers are laid over each other."""
    if kind == "practice" and (d / "base.toml").exists():
        doc = tomllib.loads((d / "base.toml").read_text())
        doc["practice"] = doc.pop("base", {})
        return doc
    return tomllib.loads((d / UNIT_FILES[kind]).read_text())


def _merged_requires(docs: list[dict], where: str) -> list[tuple[str, str | None]]:
    """What a practice builds on, from every layer, base first: a layer's ``[practice] requires`` and its top-level
    ``requires`` (an overlay's way of saying which modules it stands on), as ``("id", least version or None)``. A layer
    adds to what the layers under it require and never drops one; one module named twice keeps the later version."""
    out: dict[str, str | None] = {}
    for doc in docs:
        for r in [*(doc.get("practice", {}).get("requires") or []), *(doc.get("requires") or [])]:
            mid, ver = parse_require(where, r)
            if mid not in out or (ver and version_key(ver) > version_key(out[mid])):
                out[mid] = ver or out.get(mid)
    return list(out.items())


def _layers(pack_dir: Path, kind: str) -> list[Path]:
    """The directories a pack is read from, base first: a custom overlay is ``[base, overlay]``. ``base = "base"`` is
    the base organization (``find_base``): an overlay with no pack under it, standing on the modules it requires; any
    other base is a pack, and a base is not itself an overlay."""
    if kind != "practice":
        return [pack_dir]
    base = tomllib.loads((pack_dir / "pack.toml").read_text()).get("base")
    if not base:
        return [pack_dir]
    if not isinstance(base, str):
        raise ValueError(f"the practice {pack_dir.name}: base names one pack, or the base organization (\"base\")")
    if (pack_dir / "pack.py").exists() or (pack_dir / "lib").exists():
        raise ValueError(f"the practice {pack_dir.name}: a custom overlay brings no pack.py or lib/; the code that "
                         f"runs is its base's ({base}), and its own is scripts/")
    if base == BASE_ID:
        base_dir = find_base()
        if base_dir == pack_dir.resolve():
            raise ValueError(f"the practice {pack_dir.name}: base names itself")
        return [base_dir, pack_dir]
    base_dir = find(base)
    if base_dir == pack_dir:
        raise ValueError(f"the practice {pack_dir.name}: base names itself")
    if tomllib.loads((base_dir / "pack.toml").read_text()).get("base"):
        raise ValueError(f"the practice {pack_dir.name}: its base {base} is a custom overlay itself; build on the "
                         f"pack it is built on")
    return [base_dir, pack_dir]


def _overlaid(docs: list[dict]) -> dict:
    """The base's pack.toml with the overlay's on top: [practice] key by key, any other key whole."""
    out = dict(docs[0])
    for d in docs[1:]:
        for k, v in d.items():
            if k == "practice":
                out["practice"] = {**out.get("practice", {}), **v}
            elif k in ("types", "role_words") and isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = {**out[k], **v}   # a type (a role) at a time, as [practice] is merged
            elif k not in ("base", "requires"):
                out[k] = v
    out.pop("base", None)
    return out


def digest(pack_dir: Path) -> str:
    """One hash over every file of a pack (its code and its definitions), so a review covers all of it; a custom
    overlay's covers its base's files too, so a change to either is reviewed."""
    layers = _layers(pack_dir, "practice") if (pack_dir / "pack.toml").exists() else [pack_dir]
    shared = _base_skills_dir(layers) if (pack_dir / "pack.toml").exists() else None
    if len(layers) > 1 or shared is not None:
        h = hashlib.sha256()
        for d in layers:
            h.update(_files_digest(d).encode() + b"\0")
        if shared is not None:  # the base organization's skills are part of what the practice runs
            h.update(_files_digest(shared).encode() + b"\0")
        return h.hexdigest()
    return _files_digest(pack_dir)


def _base_skills_dir(layers: list[Path]) -> Path | None:
    """The base organization's ``skills/`` when the practice is not standing on the base organization (a pack, or an
    overlay on a pack): its skills (the configuration assistant's) are every practice's, so they reach it here. A
    practice that stands on the base has them as its first layer."""
    if (layers[0] / "base.toml").exists():
        return None
    d = BASE_DIR.resolve() / "skills"
    return d if d.is_dir() and any(d.glob("*.toml")) else None


def _files_digest(pack_dir: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(pack_dir.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            h.update(p.relative_to(pack_dir).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def load(name_or_path: str, kind: str = "practice", expect_sha256: str | None = None, *, run_modules: bool | None = None,
         run_code: bool = True, in_force: bool = False) -> Pack:
    """``in_force``: read for a hub that already has the pack installed (``Hub``'s open), where an ``[[internet.mcp]]``
    server that names no tool, as an earlier core allowed, opens and gives none (``web_access.parse``)."""
    pack_dir = find(name_or_path, kind)
    try:
        return _load(pack_dir, kind, expect_sha256, run_code, run_modules, in_force)
    except (KeyError, TypeError, AttributeError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        # a file without an id, or not TOML at all: named, so the practice can say which module is broken
        raise ValueError(f"the {kind} {pack_dir.name} has a file that does not read: {type(exc).__name__} {exc}") \
            from None


UNIT_FILES = {"practice": "pack.toml", "module": "module.toml", "connector": "connector.toml"}


def _load(pack_dir: Path, kind: str, expect_sha256: str | None, run_code: bool,
          run_modules: bool | None = None, in_force: bool = False) -> Pack:
    layers = _layers(pack_dir, kind)
    code_dir = layers[0]  # a custom overlay runs its base's code
    code = _code(code_dir)
    scripts = overlay_scripts.files(pack_dir) if len(layers) > 1 else None  # a custom overlay's own code (scripts/)
    mod_sha = overlay_scripts.sha256(code_sha256(code), scripts)
    if expect_sha256 is not None and mod_sha != expect_sha256:
        raise ModuleChanged(f"{pack_dir.name}/pack.py{' and lib/' if len(code or {}) > 1 else ''}{' and scripts/' if scripts else ''} is not the code that "
                            f"was installed (it was "
                            f"{expect_sha256[:12] or 'absent'}, it is {mod_sha[:12] or 'absent'} now): it is not run "
                            f"until a policy owner upgrades the module")
    docs = [_layer_doc(d, kind) for d in layers]
    for d in docs:
        if not isinstance(d.get("roles", []), list):
            raise ValueError(f"the {kind} {pack_dir.name}: roles are written [[roles]], a table for each; words for a module's role "
                             f"are [role_words.<role id>]")
    on_base_org = kind == "practice" and (layers[0] / "base.toml").exists()
    doc = _overlaid(docs)
    if kind in ("module", "connector"):
        doc["practice"] = doc.pop(kind, {})
        if kind == "connector":  # a connector says what it needs of the overlay; the loader reads that as requires
            if "requires" in doc["practice"]:
                raise ValueError(f"the connector {pack_dir.name}: it says needs, not requires")
            doc["practice"]["requires"] = doc["practice"].pop("needs", [])
    elif on_base_org:  # the base organization names no practice: the overlay's directory is its id unless it says
        doc["practice"].setdefault("id", pack_dir.name)
    skills = {}
    shared = _base_skills_dir(layers) if kind == "practice" else None
    for p in [p for d in ([shared.parent] if shared else []) + layers for p in sorted((d / "skills").glob("*.toml"))]:
        try:
            sk = parse_skill(p.read_text())
        except ValueError as exc:
            raise ValueError(f"skill {p.name}: {exc}") from None
        skills[sk.id] = sk
    workflows = {}
    for p in [p for d in layers for p in sorted((d / "workflows").glob("*.toml"))]:
        workflows[tomllib.loads(p.read_text())["id"]] = p.read_text()
    blocks = {}
    for p in [p for d in layers for p in sorted((d / "blocks").glob("*.toml"))]:
        blocks[tomllib.loads(p.read_text())["id"]] = p.read_text()
    pack_id = doc["practice"].get("id") if kind != "practice" \
        else doc["practice"].get("kind", pack_dir.name if on_base_org else code_dir.name)
    pack_id = pack_id or pack_dir.name
    from .contract import check_requires
    check_requires(f"the {kind} {pack_dir.name}", doc["practice"].get("requires_core"))
    if kind == "practice":  # its "now" and "today" (``clock``): a pack that does not say would date notes in UTC
        from .clock import zone
        if not str(doc["practice"].get("timezone") or "").strip():
            raise ValueError(f"the practice {pack_dir.name}: [practice] timezone: say the practice's time zone "
                             "(a name like America/Halifax)")
        zone(doc["practice"]["timezone"])
    needs = _merged_requires(docs, f"the {kind} {pack_dir.name}") if kind == "practice" else \
        [parse_require(f"the {kind} {pack_dir.name}", r) for r in doc["practice"].get("requires", []) or []]
    mod = _load_module(code_dir, pack_id, code) if run_code else None
    script_ns = overlay_scripts.run(pack_dir, pack_dir.name, scripts, mod) if run_code and scripts else None
    pack = Pack(id=pack_id, dir=pack_dir, practice=doc["practice"], roles=doc.get("roles", []), on_base=on_base_org,
                data_classes=doc.get("data_classes", []), grants=doc.get("grants", {}), members=doc.get("members", []),
                calendar=doc.get("calendar", {}), skills=skills, workflow_sources=workflows,
                record_labels=doc.get("record_labels", {}), module=mod, subjects=_subjects(doc, kind),
                block_sources=blocks, type_sources={k: v for d in layers for k, v in _sources(d / "types").items()},
                view_sources={k: v for d in layers for k, v in _sources(d / "views").items()},
                events=list(doc.get("events", [])), version=str(doc.get("version") or doc["practice"].get("version", "0")),
                kind=kind, module_sha256=mod_sha, digest=digest(pack_dir), requires=[r for r, _ in needs],
                requires_version={r: v for r, v in needs if v},
                extensions=_merged_ext(layers), portal=dict(doc.get("portal") or {}),
                models=_models(doc.get("models"), f"the {kind} {pack_dir.name}"),
                internet=_internet(doc.get("internet"), f"the {kind} {pack_dir.name}", in_force),
                base=str(docs[-1].get("base") or "") if len(layers) > 1 else "",
                requires_by={parse_require("", r)[0]: pack_dir.name for r in docs[-1].get("requires") or []}
                if kind == "practice" and len(layers) > 1 else {},
                named_modules={m: "overlay" if len(layers) > 1 and "modules" in docs[-1] else "pack"
                               for m in doc.get("modules", []) or []} if kind == "practice" else {})
    if kind in ("module", "connector"):
        pack.replaces_types = _replaces_types(doc["practice"].get("replaces_types"), kind, pack_dir.name,
                                              pack.type_sources)
    if any(r.get("id") == "everyone" for r in pack.roles):
        raise ValueError("roles: 'everyone' is reserved: [grants.everyone] gives every member read access")
    if set(pack.grants.get("everyone", {})) - {"read"}:
        raise ValueError("grants.everyone: every member may be given read access only")
    if kind == "connector":
        from .connectors import check_ids
        check_ids(pack, pack_dir, workflows, blocks)
    elif kind == "module":
        if pack_id != pack_dir.name:
            raise ValueError(f"the module in {pack_dir.name}/ calls itself {pack_id}: a module's id is its directory's "
                             f"name, so the practice finds it again when it starts")
        replaces = doc["practice"].get("replaces", [])
        if not isinstance(replaces, list) or not all(isinstance(r, str) and r.startswith(pack_id + "-") for r in replaces) \
                or set(replaces) & set(workflows):
            raise ValueError(f"module {pack_id}: replaces lists the ids of workflows an older version had and this one "
                             f"does not (each starts with {pack_id + '-'!r}), the work done another way")
        prefix = pack_id + "-"
        for what, ids in (("workflow", workflows), ("block", blocks), ("view", pack.view_sources)):
            bad = [i for i in ids if not i.startswith(prefix)]
            if bad:
                raise ValueError(f"module {pack_id}: {what} ids start with {prefix!r}: {', '.join(bad)}")
    else:
        # ``run_modules=False``: the modules it lists are read, not run; the hub runs each one's code only if it is
        # the code that was signed in
        # a pack that builds on modules says so (``[practice] requires``): they are installed with it, first, whether
        # or not its ``modules`` (an overlay's) names them, so an overlay adds modules to them and never drops one
        listed = [m for m in pack.requires if m not in doc.get("modules", [])] + list(doc.get("modules", []))
        pack.modules = [load_module(m, run_code=run_code if run_modules is None else run_modules and run_code)
                        for m in listed]
        old = too_old(pack, {m.id: m.version for m in pack.modules})
        if old:
            raise ValueError(f"the practice {pack_dir.name} builds on {', '.join(old)}")
        _apply_type_words(pack, doc.get("types"), f"the practice {pack_dir.name}")
    from .web_access import agree, read_actions, read_tables, unread_not_own
    declared, unreadable = read_tables(code)  # from the very bytes hashed above and run below
    unread_not_own(declared["UNREAD"], set(getattr(mod, "ACTIONS", {})) if mod is not None else read_actions(code),
                   f"the {kind} {pack_dir.name}")
    pack.outside_read, pack.unread_read = declared["OUTSIDE"], declared["UNREAD"]
    if mod is None:
        pack.built = [f"{pack_id}: {n}" for n in unreadable]
    if mod is not None:
        pack.actions = dict(getattr(mod, "ACTIONS", {}))
        pack.providers = dict(getattr(mod, "PROVIDERS", {}))
        pack.standins = dict(getattr(mod, "STANDINS", {}))
        pack.guards = dict(getattr(mod, "GUARDS", {}))
        pack.checks = dict(getattr(mod, "CHECKS", {}))
        pack.writes = dict(getattr(mod, "WRITES", {}))
        pack.ticks = _ticks(getattr(mod, "TICKS", {}), pack_id if kind != "practice" else None, f"the {kind} {pack_dir.name}")
        pack.panels = _panels(getattr(mod, "PANELS", {}), pack_id if kind != "practice" else None, f"the {kind} {pack_dir.name}")
        pack.pages = _pages(getattr(mod, "PAGES", {}), pack_id if kind != "practice" else None, f"the {kind} {pack_dir.name}")
        pack.outside = dict(getattr(mod, "OUTSIDE", {}))
        pack.unread = dict(getattr(mod, "UNREAD", {}))
        agree({"OUTSIDE": pack.outside, "UNREAD": pack.unread}, declared, unreadable, f"the {kind} {pack_dir.name}")
        pack.upgrades = dict(getattr(mod, "UPGRADES", {}))
    if script_ns is not None:  # a custom overlay's scripts/: their hooks join the practice's, ids under the overlay's name
        pack.scripts = script_ns
        overlay_scripts.merge(pack, script_ns, pack_dir.name, f"the overlay {pack_dir.name}")
    for m in pack.modules:
        add_module(pack, m)
    if kind == "practice":  # what the overlay attaches from outside: checked against the modules it required
        from .connectors import attach
        attach(pack, doc.get("connectors"), run_code=run_code if run_modules is None else run_modules and run_code)
        _apply_role_words(pack, doc.get("role_words"), f"the practice {pack_dir.name}")
    if kind == "practice":  # [[subjects]] name types: each is defined by the practice or a module it requires or names
        defined = {t for part in pack.all_parts() for t in part.type_sources}
        for sub in pack.subjects:
            if sub["type"] not in defined:
                import difflib
                near = difflib.get_close_matches(sub["type"], sorted(defined), 1)
                raise ValueError(f"the practice {pack_dir.name}: [[subjects]] {sub['type']}: no record type of that "
                                 f"name is defined by the practice or by any module it requires or names"
                                 + (f" (did you mean {near[0]!r}?)" if near else ""))
    if kind == "practice":  # [portal] names roles, workflows and members of the practice and its modules: checked
        from .portal import check_config  # once they are all read, with every problem named at once
        problems = check_config(pack)
        if problems:
            raise ValueError(f"the practice {pack_dir.name}: [portal]: " + "; ".join(problems))
        _check_hosted_agents(pack)
        _check_thinking(pack)
        from .web_access import check_pack
        check_pack(pack)  # an agent that reads outside words holds no write, and what it drafts goes to a person first
    return pack

TYPE_WORDS = ("key", "label", "plural", "summary")   # what a practice may say of a type a module brings: [types.<TypeId>]
NUMBER_WORD = "number"   # and the pattern of its number series ([number] pattern, or a module's [also.number]): kept apart, applied when the type is read
_TYPE_KEY = re.compile(r"[A-Z][A-Z0-9]{0,7}")


def type_with_words(src: str, words: dict, where: str) -> str:
    """A type's TOML text with its own top-level ``key``, ``label``, ``plural`` and ``summary`` set to ``words`` (each
    written on one line, in place of the line it had, or after ``id`` when it had none). Everything else in the text is
    kept as it is. The result must read back as the same type with exactly those values, or this raises."""
    lines, head_end = src.splitlines(), None
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("["):
            head_end = i
            break
    head_end = len(lines) if head_end is None else head_end
    for name, value in words.items():
        line = f"{name} = {_toml_string(value)}"
        at = next((i for i in range(head_end) if re.match(rf"{name}\s*=", lines[i])), None)
        if at is not None:
            lines[at] = line
            continue
        after = next((i for i in range(head_end) if re.match(r"id\s*=", lines[i])), None)
        if after is None:
            raise ValueError(f"{where}: the type has no id line")
        lines.insert(after + 1, line)
        head_end += 1
    out = "\n".join(lines) + ("\n" if src.endswith("\n") else "")
    try:
        doc = tomllib.loads(out)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{where}: its {', '.join(words)} cannot be set this way ({exc}); replace the type by id "
                         f"(types/<Id>.toml) instead") from None
    if any(doc.get(k) != v for k, v in words.items()):
        raise ValueError(f"{where}: its {', '.join(words)} cannot be set this way; replace the type by id "
                         f"(types/<Id>.toml) instead")
    return out


def _toml_string(value: str) -> str:
    import json
    return json.dumps(value, ensure_ascii=False)


TYPE_ID = re.compile(r"[A-Za-z][A-Za-z0-9]*")


def _replaces_types(table, kind: str, name: str, types: dict) -> dict:
    """``replaces_types = { NewType = "OldType" }`` of a module's ``[module]`` (a connector's ``[connector]``): the record
    types this version has under a new id that an older version shipped under another. An upgrade turns every record
    of the old id into one of the new, in place (``Hub.retype_records``). Each new id is a type of the part's own, each
    old id one it no longer ships. Returns {new: old}."""
    if table is None:
        return {}
    at = f"{kind} {name}: replaces_types"
    if not isinstance(table, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in table.items()):
        raise ValueError(f"{at} is a table of the type ids this version has now and the ids they had: "
                         f"replaces_types = {{ NewType = \"OldType\" }}")
    olds = list(table.values())
    for new, old in table.items():
        if new not in types:
            raise ValueError(f"{at}: {new} is not a type this {kind} ships (types/{new}.toml)")
        if not TYPE_ID.fullmatch(old) or old == new or old in types or olds.count(old) > 1:
            raise ValueError(f"{at}: {new} = {old!r}: the old id is a type id the {kind} no longer ships, and only one "
                             f"type takes it")
    return dict(table)


ROLE_WORDS = ("name", "description")   # what a practice may say of a role a module brings: [role_words.<role id>]


def _apply_role_words(pack: Pack, table, where: str) -> None:
    """``[role_words.<role id>]`` in an overlay's pack.toml: the name and the description of a role one of the practice's
    modules (or connectors) brings, set without replacing the role: its id and what it is granted stay the module's
    (grants are the module's own, the practice gives a role to people). Shown wherever the role's name is: the
    members page, a transition's picker of who may take the work. A role the practice defines itself, or one no module
    brings, is refused; so are words other than ``name`` and ``description``."""
    if not table:
        return
    if not isinstance(table, dict) or not all(isinstance(v, dict) for v in table.values()):
        raise ValueError(f"{where}: [role_words] holds one table for each role: [role_words.<role id>] name = \"...\"")
    parts = [p for p in pack.all_parts() if p is not pack]
    brought = {r["id"]: p for p in parts for r in p.roles}
    for rid, words in table.items():
        at = f"{where}: [role_words.{rid}]"
        if any(r.get("id") == rid for r in pack.roles):
            raise ValueError(f"{at}: the practice defines {rid} itself ([[roles]]): change it there, not here")
        if rid not in brought:
            import difflib
            near = difflib.get_close_matches(rid, sorted(brought), 1)
            raise ValueError(f"{at}: no module the practice builds on brings a role of that id"
                             + (f" (did you mean {near[0]!r}?)" if near else ""))
        bad = sorted(set(words) - set(ROLE_WORDS))
        if bad or not words:
            raise ValueError(f"{at}: say {', '.join(ROLE_WORDS)} (not {', '.join(bad) or 'nothing'}); the id and the "
                             f"grants of a module's role are the module's")
        for k, v in words.items():
            if not isinstance(v, str) or not v.strip() or (k == "name" and "\n" in v):
                raise ValueError(f"{at}: {k} is {'a line' if k == 'name' else 'a few lines'} of words")
        part = brought[rid]
        part.roles = [{**r, **{k: v.strip() for k, v in words.items()}} if r["id"] == rid else r for r in part.roles]
    pack.role_words = {rid: {k: v.strip() for k, v in w.items()} for rid, w in table.items()}


def _apply_type_words(pack: Pack, table, where: str) -> None:
    """``[types.<TypeId>]`` in an overlay's pack.toml: the key (the prefix of its records' keys: SBIR-1), the label, the
    plural and the summary of a type one of the practice's modules brings, set without replacing the type. What the
    practice then defines under the type's id is the module's text with those words, so it is installed as the
    overlay's replacement of the type, flagged (``Hub.overlay_overrides``) and left alone by a module upgrade, as any
    replacement. ``number`` says the pattern of the type's number series (``TW-{seq:04}``): the series is the module's
    (a type's own ``[number]``, or one a module adds with ``[also.number]``), only its pattern is the practice's, applied
    whenever the type is read (``schema._parse``), so it holds through every module upgrade. A type the practice (or its
    base) defines itself, or one no module brings, is refused; so is a
    replacement of the same type by id (say it there), a key another type given here has, and a bad key. Whether the
    key is another family's, or differs from what the type's records were given, is checked when the type goes in
    (``Catalog._key_problems``)."""
    if table is None:
        return
    if not isinstance(table, dict) or not all(isinstance(v, dict) for v in table.values()):
        raise ValueError(f"{where}: [types] holds one table for each type: [types.<TypeId>] key = \"...\"")
    brought = {tid: m for m in pack.modules for tid in m.type_sources}
    keys: dict[str, str] = {}
    for tid, words in table.items():
        at = f"{where}: [types.{tid}]"
        if tid in pack.type_sources:
            raise ValueError(f"{at}: the practice defines {tid} itself (types/{tid}.toml): change it there, not here")
        if tid not in brought:
            import difflib
            near = difflib.get_close_matches(tid, sorted(brought), 1)
            raise ValueError(f"{at}: no module the practice builds on brings a type of that id"
                             + (f" (did you mean {near[0]!r}?)" if near else ""))
        bad = sorted(set(words) - set(TYPE_WORDS) - {NUMBER_WORD})
        if bad or not words:
            raise ValueError(f"{at}: say {', '.join((*TYPE_WORDS, NUMBER_WORD))} (not {', '.join(bad) or 'nothing'}); any "
                             f"other change to a module's type is a replacement of it by id (types/{tid}.toml)")
        for k, v in words.items():
            if not isinstance(v, str) or not v.strip() or "\n" in v:
                raise ValueError(f"{at}: {k} is a line of words")
        if "key" in words:
            if not _TYPE_KEY.fullmatch(words["key"]):
                raise ValueError(f"{at}: key is one to eight capital letters and digits, starting with a letter "
                                 f"(SBIR, CP), not {words['key']!r}")
            if words["key"] in keys:
                raise ValueError(f"{at}: key {words['key']} is also {keys[words['key']]}'s: two types of different "
                                 f"families would have the same keys")
            keys[words["key"]] = tid
        if NUMBER_WORD in words:
            numbered = any("number" in (tomllib.loads(src).get("also") or {}) or "number" in tomllib.loads(src)
                           for m in pack.modules
                           for src in ([m.type_sources[tid]] if tid in m.type_sources else [])
                           + [t for (kind, did), t in m.extensions.items() if kind == "type" and did == tid])
            if not numbered:
                raise ValueError(f"{at}: number: no module the practice builds on gives {tid} a number series "
                                 f"([number], or [also.number] in an extension) to set the pattern of")
            from . import schema
            pattern = words[NUMBER_WORD].strip()
            if (sum(1 for m in schema.NUMBER_TOKEN.finditer(pattern) if m.group(1).startswith("seq")) != 1
                    or not schema.NUMBER_TEXT.fullmatch(schema.NUMBER_TOKEN.sub("", pattern))
                    or schema.NUMBER_TOKEN.sub("", pattern).count("{") or len(pattern) > 40):
                raise ValueError(f"{at}: number is a pattern naming {{seq}} once, with {{year}} and {{month}} if the "
                                 f"series is dated, e.g. \"TW-{{seq:04}}\" (at most 40 characters)")
            pack.type_numbers[tid] = pattern
        text_words = {k: v.strip() for k, v in words.items() if k != NUMBER_WORD}
        if text_words:
            pack.type_sources[tid] = type_with_words(brought[tid].type_sources[tid], text_words, at)
    pack.type_words = {tid: dict(w) for tid, w in table.items()}


TICK_ID = re.compile(r"[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*\Z")
TICK_LEAST = 30  # seconds: the shortest interval of a module's clock work


def _ticks(table, module: str | None, where: str) -> dict:
    """``TICKS`` of a pack.py: ``{"<module id>.<verb>": {"every": seconds (30 or more), "run": fn(hub, now)[, "name": "words"]}}``, checked
    in words. A module's ids start with its own id and a dot, as its actions do by custom; a practice's are
    ``<anything>.<verb>``. Returns a table of its own (``every`` a whole number)."""
    if not isinstance(table, dict):
        raise ValueError(f"{where}: TICKS is a table of \"<module>.<verb>\" = {{\"every\": seconds, \"run\": fn(hub, now)}}")
    out = {}
    for tid, spec in table.items():
        if not isinstance(tid, str) or not TICK_ID.match(tid):
            raise ValueError(f"{where}: TICKS: {tid!r} is not an id like \"<module>.<verb>\" (lower-case letters, "
                             f"digits and dashes, one dot)")
        if module and not tid.startswith(module + "."):
            raise ValueError(f"{where}: TICKS: {tid!r} must start with the module's id and a dot ({module}.)")
        every = spec.get("every") if isinstance(spec, dict) else None
        run = spec.get("run") if isinstance(spec, dict) else None
        if isinstance(every, bool) or not isinstance(every, int) or every < TICK_LEAST:
            raise ValueError(f"{where}: TICKS {tid}: every is a whole number of seconds, {TICK_LEAST} or more")
        if not callable(run):
            raise ValueError(f"{where}: TICKS {tid}: run is a function fn(hub, now)")
        out[tid] = {"every": every, "run": run}
        if isinstance(spec, dict) and spec.get("name") is not None:
            name = spec["name"]
            if not isinstance(name, str) or not name.strip() or len(name) > 60 or name != name.strip():
                raise ValueError(f"{where}: TICKS {tid}: name is a few words a person reads for this work, "
                                 f"60 characters or fewer (\"Nightly sync\")")
            out[tid]["name"] = name
    return out


def _panels(table, module: str | None, where: str) -> dict:
    """``PANELS`` of a pack.py: ``{"<module id>.<name>": {"of": "<record type>", "show": fn(hub, member, ref, record)}}``,
    checked in words: a panel in the side column of the page of each record whose type is ``of`` or under it. ``show``
    returns what the panel says, or None for no panel (``RecordPages._side_panels`` draws it). Ids as ``TICKS``."""
    if not isinstance(table, dict):
        raise ValueError(f"{where}: PANELS is a table of \"<module>.<name>\" = {{\"of\": type, \"show\": fn}}")
    out = {}
    for pid, spec in table.items():
        if not isinstance(pid, str) or not TICK_ID.match(pid):
            raise ValueError(f"{where}: PANELS: {pid!r} is not an id like \"<module>.<name>\" (lower-case letters, "
                             f"digits and dashes, one dot)")
        if module and not pid.startswith(module + "."):
            raise ValueError(f"{where}: PANELS: {pid!r} must start with the module's id and a dot ({module}.)")
        of = spec.get("of") if isinstance(spec, dict) else None
        show = spec.get("show") if isinstance(spec, dict) else None
        if not isinstance(of, str) or not of.strip():
            raise ValueError(f"{where}: PANELS {pid}: of is the record type whose pages show it")
        if not callable(show):
            raise ValueError(f"{where}: PANELS {pid}: show is a function fn(hub, member, ref, record)")
        out[pid] = {"of": of.strip(), "show": show}
    return out


def _pages(table, module: str | None, where: str) -> dict:
    """``PAGES`` of a pack.py: ``{"<module id>.<name>": {"title": words, "show": fn(hub, member, query), "act": fn(hub,
    member, verb, fields), "exists": fn(hub), "may": fn(hub, member), "list_of": "<record type>"}}``, checked in words: a
    page of the module's own at ``/pages/<module>/<name>`` (``nova/web/module_pages.py`` draws it). ``exists`` (default:
    always) is whether the practice has it at all (a page that does not is a 404); ``may`` (default: any person; an agent
    only where the module's own ``may`` lets it in) is who may use it (anyone else is refused, in words); ``list_of`` puts a link to it on the list page of that record type
    and on a side panel that names it. Ids as ``TICKS``."""
    if not isinstance(table, dict):
        raise ValueError(f"{where}: PAGES is a table of \"<module>.<name>\" = {{\"title\": words, \"show\": fn, ...}}")
    out = {}
    for pid, spec in table.items():
        if not isinstance(pid, str) or not TICK_ID.match(pid):
            raise ValueError(f"{where}: PAGES: {pid!r} is not an id like \"<module>.<name>\" (lower-case letters, "
                             f"digits and dashes, one dot)")
        if module and not pid.startswith(module + "."):
            raise ValueError(f"{where}: PAGES: {pid!r} must start with the module's id and a dot ({module}.)")
        spec = spec if isinstance(spec, dict) else {}
        if not isinstance(spec.get("title"), str) or not spec["title"].strip():
            raise ValueError(f"{where}: PAGES {pid}: title is the words the page and its links carry")
        for name, what in (("show", "fn(hub, member, query)"), ("act", "fn(hub, member, verb, fields)")):
            if not callable(spec.get(name)):
                raise ValueError(f"{where}: PAGES {pid}: {name} is a function {what}")
        for name, what in (("exists", "fn(hub)"), ("may", "fn(hub, member)")):
            if spec.get(name) is not None and not callable(spec[name]):
                raise ValueError(f"{where}: PAGES {pid}: {name} is a function {what}")
        if spec.get("list_of") is not None and not (isinstance(spec["list_of"], str) and spec["list_of"].strip()):
            raise ValueError(f"{where}: PAGES {pid}: list_of is the record type whose list page links to it")
        out[pid] = {"title": spec["title"].strip(), "show": spec["show"], "act": spec["act"],
                    "exists": spec.get("exists") or (lambda hub: True),
                    "may": spec.get("may") or (lambda hub, member: member.get("kind") == "person"),
                    "list_of": (spec.get("list_of") or "").strip() or None}
    return out


def _internet(doc, where: str, in_force: bool = False) -> dict:
    """``[internet]``, pinned with the pack's other settings (``nova/web_access.py``). A module has none: only the
    practice says which of its agents reach the internet."""
    from .web_access import parse
    return parse(doc, where, in_force=in_force)


HOSTED_BACKENDS = ("anthropic", "litellm", "ollama")  # a backend whose models may be listed as hosted


def _models(doc, where: str) -> dict:
    """``[[models.hosted]]``: the models off the premises the practice has decided its data may be sent to, and the
    agents that may use each. Each names its ``provider`` and ``region`` (shown wherever the model is picked), its
    ``models`` (``backend/name``, as a profile names them) and its ``agents`` (member ids). A model off the premises
    that no entry lists for an agent is refused for it, in its profile and when it is used, whatever the hub's
    ``NOVA_ALLOW_EXTERNAL_MODELS`` says: both must allow it. It is pinned with the pack's other settings, so
    it changes only by a reviewed pack upgrade."""
    if doc is None:
        return {}
    if not isinstance(doc, dict) or set(doc) - {"hosted"}:
        raise ValueError(f"{where}: [models] holds only [[models.hosted]] entries")
    hosted, seen = [], {}
    for n, e in enumerate(doc.get("hosted") or [], 1):
        at = f"{where}: models.hosted entry {n}"
        if not isinstance(e, dict) or set(e) - {"provider", "region", "models", "agents"}:
            raise ValueError(f"{at}: an entry names provider, region, models and agents, nothing else")
        provider, region = str(e.get("provider") or "").strip(), str(e.get("region") or "").strip()
        if not provider or not region:
            raise ValueError(f"{at}: say who the provider is and where it reads the data (provider, region)")
        specs, agents = e.get("models") or [], e.get("agents") or []
        if not isinstance(specs, list) or not specs or not all(isinstance(x, str) for x in specs):
            raise ValueError(f"{at}: models is a list of the models it allows (backend/name)")
        if not isinstance(agents, list) or not all(isinstance(x, str) and x.strip() for x in agents):
            raise ValueError(f"{at}: agents is a list of the agents (member ids) that may use them")
        for spec in specs:
            backend, _, name = spec.partition("/")
            if backend not in HOSTED_BACKENDS or not name:
                raise ValueError(f"{at}: {spec!r} is not a model (backend/name; backend is "
                                 f"{', '.join(HOSTED_BACKENDS)})")
            if spec in seen:
                raise ValueError(f"{at}: {spec} is listed already, in entry {seen[spec]}")
            seen[spec] = n
        hosted.append({"provider": provider, "region": region, "models": list(specs),
                       "agents": sorted({a.strip() for a in agents})})
    return {"hosted": hosted} if hosted else {}


def hosted_for(models: dict | None, agent_id: str) -> dict[str, dict]:
    """The models off the premises an agent may use, by the practice's ``[[models.hosted]]``: ``{spec: {provider,
    region}}``. None for one it does not list."""
    return {spec: {"provider": e["provider"], "region": e["region"]}
            for e in (models or {}).get("hosted") or [] if agent_id in e["agents"] for spec in e["models"]}


def _check_hosted_agents(pack: Pack) -> None:
    """An agent the practice adds (or a module adds) that names a Claude model is one ``[[models.hosted]]`` lists for
    it: a pack does not put an agent on a model off the premises without saying so. A document is read on the
    premises: no agent's vision or reading model is Claude, and one answered by Claude names neither."""
    for part in pack.all_parts():
        for m in part.members:
            if m.get("kind") != "agent":
                continue
            allowed, profile = hosted_for(pack.models, m.get("id", "")), m.get("profile") or {}
            where = f"the practice {pack.dir.name}: the agent {m.get('id')}"
            for key in ("vision_model", "reading_model"):
                spec = str(profile.get(key) or "")
                if spec.startswith("anthropic/"):
                    raise ValueError(f"{where} names {spec} as its {key}: a document is read on the premises, by a "
                                     "model here")
            spec = str(profile.get("model") or "")
            if spec.startswith("anthropic/") and spec not in allowed:
                raise ValueError(f"{where} names {spec} as its model, which sends practice data off the premises: "
                                 "list it for the agent in [[models.hosted]]")
            if spec.startswith("anthropic/") and (profile.get("vision_model") or profile.get("reading_model")):
                raise ValueError(f"{where} is answered by {spec}, off the premises, so it is shown no document: it "
                                 "names no vision_model or reading_model")


def _check_thinking(pack: Pack) -> None:
    """An agent's ``thinking`` (how hard its model thinks on its work) and ``max_thinking`` (the most a person may choose
    in a chat with it) are low, medium, high or max when said, and its own level is within its limit."""
    from .models import THINKING_LEVELS as order
    for part in pack.all_parts():
        for m in part.members:
            profile = m.get("profile") or {}
            if m.get("kind") != "agent" or not ({"thinking", "max_thinking"} & set(profile)):
                continue
            where = f"the practice {pack.dir.name}: the agent {m.get('id')}"
            for key in ("thinking", "max_thinking"):
                if key in profile and profile[key] not in order:
                    raise ValueError(f"{where}: {key} is {profile[key]!r}; it is low, medium, high or max, or left out")
            if "thinking" in profile and "max_thinking" in profile \
                    and order.index(profile["thinking"]) > order.index(profile["max_thinking"]):
                raise ValueError(f"{where}: thinking is {profile['thinking']}, above its max_thinking "
                                 f"({profile['max_thinking']})")


REQUIRE = re.compile(r"\s*([a-z][a-z0-9-]*)\s*(?:>=\s*(\d+(?:\.\d+)*))?\s*")


def parse_require(where: str, text) -> tuple[str, str | None]:
    """One of a module's ``requires``: a module id, and the least version of it this one needs (``notes>=6``)."""
    m = REQUIRE.fullmatch(str(text))
    if not m:
        raise ValueError(f"{where}: requires = {text!r}: a module id, or one with the least version it needs "
                         f"(\"notes>=6\")")
    return m.group(1), m.group(2)


def version_key(v) -> tuple:
    """A module version to compare: "6" < "6.1" < "10"; words in it count as nothing."""
    return tuple(int(x) if x.isdigit() else 0 for x in str(v or "0").split("."))


def module_reasons(pack: Pack, installed: list[str]) -> dict[str, list[tuple[str, str]]]:
    """Why each installed module of a practice is there, as its pack was read (``_layers``): ``{module: [(why,
    who)]}``. ``why`` is ``requires`` (the pack builds on it: its ``[practice] requires``, installed with it whatever
    an overlay says; ``who`` the pack, an overlay's base), ``overlay`` (a custom overlay's ``modules`` adds it;
    ``who`` the overlay), ``pack`` (the pack's own ``modules`` names it) or ``module`` (``who``, another installed
    module, builds on it). None: a policy owner installed it on the practice's own, on the Modules page."""
    builds_on = {m.id: m.requires for m in pack.modules}
    out = {}
    for mid in installed:
        why = [("requires", pack.requires_by.get(mid) or pack.base or pack.dir.name)] if mid in pack.requires else []
        if mid in pack.named_modules:
            why.append((pack.named_modules[mid], pack.dir.name))
        why += [("module", other) for other in installed if other != mid and mid in builds_on.get(other, ())]
        out[mid] = why
    return out


def needs_words(m: Pack) -> list[str]:
    """What a module builds on, as its module.toml says it: "dms", "inventory 6 or later"."""
    return [f"{r} {m.requires_version[r]} or later" if r in m.requires_version else r for r in m.requires]


def too_old(m: Pack, versions: dict) -> list[str]:
    """Of what ``m`` builds on, those installed at a version older than it needs (``versions``: id → version), each
    as "inventory 5 (needs 6 or later)"."""
    return [f"{r} {versions[r]} (needs {want} or later)" for r, want in m.requires_version.items()
            if r in versions and version_key(versions[r]) < version_key(want)]


# the code tables a part's pack.py brings (ACTIONS, PROVIDERS, STANDINS, GUARDS, CHECKS, UPGRADES), merged into the
# practice's: a module's upgrades are run as the practice's own are (``Hub.run_pack_upgrades``), under ids of their own
CODE_TABLES = ("actions", "providers", "standins", "guards", "checks", "writes", "ticks", "outside", "unread", "panels", "pages",
               "upgrades")
READ_TABLES = ("outside_read", "unread_read")  # declared in a pack.py and read, not run: never what is dispatched


def words_on_roles(pack: Pack, part: Pack) -> None:
    """The practice's words for the roles of a module (or connector) loaded after the practice (``[role_words.<id>]``)."""
    if pack.role_words and any(r["id"] in pack.role_words for r in part.roles):
        part.roles = [{**r, **pack.role_words.get(r["id"], {})} for r in part.roles]


def add_module(pack: Pack, m: Pack) -> None:
    """Merge an overlay module's code (actions, providers, guards, checks, stand-ins) into the practice. Its definitions stay
    in the module; lookups span every part. A module may not replace what the practice or another module defines."""
    have = {x.id for x in pack.modules if x is not m}
    missing = [r for r in m.requires if r not in have]
    if missing:
        raise ValueError(f"module {m.id} builds on {', '.join(missing)}: install {'it' if len(missing) == 1 else 'them'}"
                         f" first")
    old = too_old(m, {x.id: x.version for x in pack.modules if x is not m})
    if old:
        raise ValueError(f"module {m.id} builds on {', '.join(old)}: upgrade {'it' if len(old) == 1 else 'them'} first")
    # check everything before changing anything, so a refused module leaves the practice as it was
    for what in CODE_TABLES:
        mine, theirs = getattr(pack, what), getattr(m, what)
        clash = sorted(k for k in set(mine) & set(theirs) if mine[k] is not theirs[k])
        if clash:
            raise ValueError(f"module {m.id}: {what} {', '.join(clash)} already exist in this practice")
    ids = {r["id"] for p in pack.all_parts() if p is not m for r in p.roles}
    clash = sorted(ids & {r["id"] for r in m.roles})
    if clash:
        raise ValueError(f"module {m.id}: roles {', '.join(clash)} already exist in this practice")
    words_on_roles(pack, m)
    if m not in pack.modules:
        pack.modules.append(m)
    for what in CODE_TABLES:
        getattr(pack, what).update(getattr(m, what))
    for what in READ_TABLES:  # what its code declares: for the checks only (nova/web_access.py)
        getattr(pack, what).update(getattr(m, what))
    pack.built = [*[b for b in pack.built if b not in m.built], *m.built]


def forked(pack: Pack) -> Pack:
    """A copy of the practice whose module list and code tables are its own: changed off to the side and then put in
    place with one assignment, so a request running in another thread sees the old modules or the new, never half."""
    import copy
    new = copy.copy(pack)
    new.modules = list(pack.modules)
    new.connectors = list(pack.connectors)
    for what in (*CODE_TABLES, *READ_TABLES):
        setattr(new, what, dict(getattr(pack, what)))
    new.built = list(pack.built)
    return new


def remove_module(pack: Pack, m: Pack) -> None:
    """Undo ``add_module`` (an install that failed part way, or a module taken out)."""
    if m in pack.modules:
        pack.modules.remove(m)
    for what in CODE_TABLES:
        mine = getattr(pack, what)
        for k, v in getattr(m, what).items():
            if mine.get(k) is v:
                del mine[k]
    for what in READ_TABLES:
        mine = getattr(pack, what)
        for k, v in getattr(m, what).items():
            if mine.get(k) == v:
                del mine[k]
    pack.built = [b for b in pack.built if b not in m.built]
