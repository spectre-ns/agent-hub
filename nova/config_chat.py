"""Configuration by prompt: an agent drafts a change to how the practice is set up, in a chat; a person files it.

The practice's set-up (its record types, views, skills, workflows, prompt blocks and the profiles of its agents) already
changes only by proposal: a version is proposed, and a policy owner other than whoever proposed it approves it. This
module lets a person ask for such a change in their own words, to an agent whose reviewed profile says
``drafts_config``. The authority stays where it was:

* The agent only **drafts**. Its tools read the definitions in force (``list_definitions``, ``read_definition``) and make
  a draft (``draft_change``); it has no tool, and the core has no route, that proposes, approves or puts anything in force
  for it. A call to a tool it was not given, or whose name says it would file or approve, is refused and written on the
  track (``chat.draft_refused``). ``Hub._drafting_agent_barred`` refuses, at the bottom, any proposal by such an agent.
* A draft is a **dry run**. Its text is checked by the checks a proposal runs (``Hub.check_definition``,
  ``check_workflow``, ``blocks.parse``, ``_check_profile``) and kept with the conversation (``config_drafts``). No
  definition version is made and no proposal event is written. Its diff is computed here, by code, from the text kept
  and the text in force: never taken from the model, so what the person reads is what would be filed.
* A **person files it**, in their own name (:func:`propose_draft`), through the hub's own ``propose`` /
  ``propose_workflow`` / ``propose_block`` / ``propose_agent_profile``. That person must hold ``policy_owner`` or
  ``member_admin`` at that moment (checked again then, not when the chat began); the draft is checked again against what
  is in force then, and refused (marked invalid) if the text in force changed since, so no one files a change on a
  diff they did not read. The proposal's event on the track names the person as proposer, and the chat and the drafting
  agent in its data. Approval is the hub's, unchanged: a policy owner other than the proposer.
* **Code is written by a person.** A draft of a block that runs code or calls another engine, one that carries a block of
  code, or a workflow that newly wires one in, is refused. An agent profile is drafted only for its skills, highest risk,
  models and thinking levels: never for what lets an agent change records or draft configuration, and never the
  drafting agent's own.
* **Who sees what.** The configuration pages (``/define``, ``/workflows``, ``/blocks``, ``/team``) are read by every
  signed-in member ("View only" in the settings); the read tools give the same to the person talking, and no more. The
  draft tool exists only for a person who may propose.
* What came into the conversation from records or the web is not the person's own words: a draft made in such a
  conversation says so on its card, and the card shows the exact diff either way.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import secrets
import tomllib

from . import blocks as blockmod
from . import config_ops, mcp, schema
from .catalog import DEFINITIONS
from .db import utcnow
from .hub import PROPOSED_VIA, Denied, HubError, Invalid, NotFound
from .workflows import DefinitionError

KINDS = ("type", "view", "skill", "workflow", "block", "agent_profile")
NOUN = {"type": "record type", "view": "view", "skill": "skill", "workflow": "workflow", "block": "prompt block",
        "agent_profile": "agent's profile"}
HREF = {"type": "/define/types/{id}", "view": "/define/views/{id}", "skill": "/define/skills/{id}",
        "workflow": "/workflows/{id}", "block": "/blocks/{id}", "agent_profile": "/team/{id}"}
DRAFTING_SUFFIX = "-drafting"   # a skill so named is the words on how to draft: given only for a person who may propose
TOOLS = ("list_definitions", "read_definition", "draft_change")
# a name the model might try for what it may not do: it is refused, and on the track
AUTHORITY = re.compile(r"propos|approv|sign|force|activat|publish|apply|install|retire|withdraw|decline|grant|role|"
                       r"commit|deploy|enable|disable|switch|file|submit|release|roll_?back|restore|token|"
                       r"credential|passphrase|merge|accept|confirm|set_|write|delete|remove", re.I)
CORE_TOOLS = ("find", "search", "read", "describe", "create", "update", "move", "start")
MAX_SOURCE = 60_000   # characters of a draft's text
MAX_DIFF = 40_000
MAX_DRAFTS = 20       # in one conversation
LIST_LIMIT = 200
READ_LIMIT = 30_000   # characters of a definition a read gives back
BARRED_PROFILE_KEYS = ("direct_writes", "drafts_config")   # what lets an agent change records, or draft configuration

WHAT = {"type": "string", "enum": list(KINDS),
        "description": "the kind of definition: type (a record type), view, skill, workflow, block (a prompt block), "
                       "or agent_profile (an agent's skills, highest risk, models and thinking levels)"}
TARGET = {"type": "string", "maxLength": 64, "pattern": r"^[A-Za-z][A-Za-z0-9_-]{0,63}$",
          "description": "its id, as list_definitions gives it (for agent_profile, the agent's id)"}


class Refusal(Exception):
    """A draft the agent may not make at all (code, a kind it does not touch): refused, and on the track."""


class Problem(Exception):
    """A draft that cannot be made as asked, told to the model so it can fix it (nothing is kept)."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _obj(props: dict, required=()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


OPS_SCHEMA = {
    "type": "array", "maxItems": 20,
    "description": "what to change, in order, each {op, ...}. A record type: add_field {name, label, type, required, "
                   "help, choices}, set_field {name, label/required/help/choices or set}, remove_field {name}, "
                   "add_choice / remove_choice {name: the field, value}, add_state {id, label, tone, final} (a value of "
                   "the type's state field), add_move {from: [states] or [\"*\"], to, label}. A workflow: add_state {id, "
                   "label, tone, work: {title, role, instructions}}, add_edge {id, label, from, to}, remove_edge {id}, "
                   "remove_state {id} (its edges too), set_state / set_edge {id, label, tone, from, to or set}, "
                   "add_work {id: the state, title, role, instructions}. Any type, view, skill or workflow: set_key "
                   "{set: {title: ..., summary: ...}} for its top-level words.",
    "items": _obj({"op": {"type": "string", "enum": list(config_ops.OP_NAMES)},
                   "id": {"type": "string", "maxLength": 60}, "name": {"type": "string", "maxLength": 60},
                   "label": {"type": "string", "maxLength": 200}, "tone": {"type": "string", "maxLength": 40},
                   "type": {"type": "string", "maxLength": 40}, "required": {"type": "boolean"},
                   "help": {"type": "string", "maxLength": 600},
                   "choices": {"type": "array", "maxItems": 60, "items": {"type": "string", "maxLength": 80}},
                   "from": {"type": ["string", "array"], "items": {"type": "string", "maxLength": 60}, "maxItems": 30,
                           "maxLength": 60},
                   "to": {"type": "string", "maxLength": 60}, "final": {"type": "boolean"},
                   "value": {"type": "string", "maxLength": 80}, "title": {"type": "string", "maxLength": 200},
                   "role": {"type": "string", "maxLength": 60}, "instructions": {"type": "string", "maxLength": 4000},
                   "work": {"type": "object"}, "set": {"type": "object"}}, ["op"])}


# ------------------------------------------------------------------------------------------------------- who may
def drafting_agent(hub, agent: dict) -> bool:
    """Whether the agent is one whose reviewed profile says it drafts configuration, and that only answers nothing else
    (an agent with internet access, or one that answers from documents, writes only its reply, nor does it draft)."""
    if not agent or agent.get("kind") != "agent" or agent.get("status") != "active":
        return False
    return bool((agent.get("profile") or {}).get("drafts_config")) and not hub.is_answer_only(agent)


def may_propose(hub, person: dict) -> bool:
    """Whether this person may propose configuration changes by prompt: a person who holds policy_owner or member_admin
    now. (The hub's own ``propose`` lets any member propose; a draft from a chat takes the stricter of the two.)"""
    return (person.get("kind") == "person" and person.get("status") == "active"
            and (hub.is_policy_owner(person) or hub.can(person, "member_admin", "practice:main")))


def may_read(hub, person: dict) -> bool:
    """The configuration pages are read by every signed-in member (the settings list them as View only): so are the
    read tools, by an active member, and by no one else."""
    return person.get("status") == "active"


def _who_proposes(hub) -> list[str]:
    return [m["name"] for m in hub.members("person") if m["status"] == "active" and may_propose(hub, m)][:6]


# ------------------------------------------------------------------------------------------------- what is in force
def _table(hub, what: str) -> tuple[str, str]:
    if what in DEFINITIONS:
        return DEFINITIONS[what][0], DEFINITIONS[what][1]
    return hub.KINDS[what]


def _active(hub, what: str, target: str) -> dict | None:
    table, col = _table(hub, what)
    return hub.db[table].find_one({col: target, "status": "active"})


def _pretty(profile: dict) -> str:
    return json.dumps(profile, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _profile_now(hub, target: dict) -> dict:
    return {"max_risk": "low", "skills": [], **(target.get("profile") or {})}


def in_force(hub, what: str, target: str) -> tuple[str | None, int | None]:
    """The full text in force and its version (None, None: nothing is, a new definition)."""
    if what == "agent_profile":
        m = hub.db.members.get(target)
        if not m or m["kind"] != "agent":
            return None, None
        row = hub.db.agent_profile_versions.find_one({"agent_id": target, "status": "active"})
        return _pretty(_profile_now(hub, hub.member(target))), (row or {}).get("version")
    row = _active(hub, what, target)
    return (row["source"], row["version"]) if row else (None, None)


def _editable(what: str, full: str | None) -> str | None:
    """The text a person (or the agent) edits: for a type, view or skill, the practice's own text (what modules added
    is kept as it is, and is not the practice's to change)."""
    if full is None:
        return None
    return schema.own_text(full) if what in DEFINITIONS else full


def _title_of(source: str, target: str) -> str:
    try:
        doc = tomllib.loads(source)
    except tomllib.TOMLDecodeError:
        return target
    return str(doc.get("label") or doc.get("title") or target)


# ------------------------------------------------------------------------------------------------------ the checks
def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _no_code(what: str, source: str) -> None:
    """Refuse a text that is, or carries, a block that runs code or calls another engine: code is written by a person."""
    try:
        doc = tomllib.loads(source)
    except tomllib.TOMLDecodeError:
        return   # the checks name the problem
    if what == "block":
        if doc.get("runtime") != "prompt" or any(k in doc for k in ("code", "engine", "target")):
            raise Refusal("code is written by a person: you draft prompt blocks (runtime = \"prompt\") only, never a "
                          "block that runs Python or calls another engine")
        return
    for d in _walk(doc):
        if d.get("runtime") in ("python", "external") or (isinstance(d.get("code"), str) and "runtime" in d):
            raise Refusal("code is written by a person: a draft carries no block that runs code or calls an engine")


def _dry_run(hub, drafter: dict, what: str, target: str, own: str) -> dict:
    """The checks a proposal runs, without proposing: ``{final, problems, title, base, base_version}``. ``final`` is the
    exact text that would be filed. Raises Refusal for what the agent may not draft at all."""
    full, version = in_force(hub, what, target)
    out = {"final": own, "problems": [], "title": target, "base": full, "base_version": version, "changes": None}
    if what == "agent_profile":
        return _profile_dry_run(hub, drafter, target, own, out)
    _no_code(what, own)
    try:
        did = tomllib.loads(schema.own_text(own) if what in DEFINITIONS else own).get("id")
    except tomllib.TOMLDecodeError:
        did = None
    if what in DEFINITIONS:
        try:
            out["final"] = hub.with_module_additions(what, own)
        except Invalid as exc:
            out["problems"] += list(exc.problems or [str(exc)])
            return out
    problems: list[str] = []
    try:
        if what in DEFINITIONS:
            d = hub.check_definition(what, out["final"])
            out["title"] = getattr(d, "label", None) or getattr(d, "title", None) or target
        elif what == "workflow":
            wf = hub.check_workflow(out["final"])
            out["title"] = getattr(wf, "title", None) or target
            problems += _new_code_blocks(hub, wf, full)
            problems += [p for p in hub.workflow_scope_problems(wf) if p not in problems]
        else:
            b = blockmod.parse(out["final"], hub.pack)
            out["title"] = b.title or target
    except DefinitionError as exc:
        problems += list(exc.problems)
    except (TypeError, ValueError, AttributeError, KeyError, IndexError) as exc:   # a shape the parser missed
        problems.append(f"it is not shaped as expected ({type(exc).__name__}: {exc})")
    if isinstance(did, str) and did != target:
        problems.append(f"id: the text's id is {did!r} but the draft is for {target!r}; they must be the same")
    elif did is None and not problems:
        problems.append("id: the text has no id")
    if full is not None and out["final"].strip() == full.strip() and not problems:
        problems.append("this is the text in force: there is nothing to propose")
    out["problems"] = problems
    return out


def _new_code_blocks(hub, wf, in_force_text: str | None) -> list[str]:
    """A workflow draft may use the blocks the practice has approved; one that newly wires in a block that runs code or
    calls an engine is for a person to write."""
    try:
        old = {s.block for s in hub.check_workflow(in_force_text).steps} if in_force_text else set()
    except Exception:  # noqa: BLE001 - what is in force does not parse today: every block counts as new
        old = set()
    out = []
    for s in wf.steps:
        if s.block and s.block not in old:
            try:
                b, _ = hub.block(s.block)
            except NotFound:
                continue
            if b.runtime != "prompt":
                out.append(f"step {s.id}: the block {s.block!r} runs {b.runtime} code or an engine: a person wires "
                           f"that in, not a draft")
    return out


def _profile_dry_run(hub, drafter: dict, target: str, own: str, out: dict) -> dict:
    try:
        changes = json.loads(own)
    except ValueError as exc:
        out["problems"] = [f"the text is not valid JSON: {exc}"]
        return out
    if not isinstance(changes, dict):
        out["problems"] = ["a profile change is a JSON object, like {\"skills\": [\"...\"]}"]
        return out
    row = hub.db.members.get(target)
    if not row or row["kind"] != "agent":
        out["problems"] = [f"{target!r} is not an agent here"]
        return out
    if target == drafter["id"]:
        raise Refusal("you never draft a change to your own profile")
    if hub.is_document_agent(row):   # its instructions and sources are its own page's: policy owners, an approver who reads all
        raise Refusal(f"{row.get('name') or target} answers from documents a policy owner chose: its instructions and "
                      f"sources are changed only on its own page, /agents/{target}, where a policy owner proposes and "
                      f"another who can read every source approves. You do not draft a change to it")
    m = hub.member(target)
    now = _profile_now(hub, m)
    for k in BARRED_PROFILE_KEYS:
        if k in changes and bool(changes[k]) != bool(now.get(k)):
            raise Refusal(f"you do not draft a change to {k}: that is for a person, on the agent's own page")
    extra = sorted(set(changes) - set(hub.PROFILE_KEYS))
    if extra:
        out["problems"] = [f"a profile holds {', '.join(hub.PROFILE_KEYS)}, not {', '.join(extra)}"]
        return out
    try:
        profile = hub._check_profile({**now, **{k: v for k, v in changes.items() if v is not None}}, target)
        current = hub._check_profile(now)
    except Invalid as exc:
        out["problems"] = list(exc.problems or [str(exc)])
        return out
    out["final"] = _pretty(profile)
    out["changes"] = {k: v for k, v in changes.items() if v is not None and k not in BARRED_PROFILE_KEYS}
    out["title"] = f"{m['name']}"
    if profile == current:
        out["problems"] = ["that is the profile in force: there is nothing to propose"]
    elif hub.profile_reduction(profile, current):
        out["problems"] = ["this only takes things away from the agent, and the hub puts that in force at once, "
                           "without a second person: make it on the agent's page, not in a draft"]
    return out


def _diff(base: str | None, final: str) -> str:
    text = "\n".join(difflib.unified_diff((base or "").splitlines(), final.splitlines(), "in force", "draft",
                                          lineterm=""))
    return text if len(text) <= MAX_DIFF else text[:MAX_DIFF] + "\n... (the rest of the diff is cut)"


def _apply_edits(base: str, edits: list) -> str:
    text = base
    for i, e in enumerate(edits, 1):
        old, new = e.get("old") or "", e.get("new") or ""
        if not old:   # no old: new goes at the end of the text (more [[field]], [[state]], [[edge]] ... tables)
            if not new.strip():
                raise Problem(f"edit {i}: give old (text to replace) or new (text to add at the end)")
            text = text.rstrip("\n") + "\n\n" + new.strip("\n") + "\n"
            continue
        n = text.count(old)
        if n == 0:
            first = next((ln for ln in old.splitlines() if ln.strip()), "")
            near = difflib.get_close_matches(first, text.splitlines(), n=2, cutoff=0.5)
            hint = (" The closest lines in the text are: " + " / ".join(repr(x) for x in near) + ".") if near else ""
            raise Problem(f"edit {i}: the text in old is not in the definition. Copy it exactly (every space and line) "
                          f"from read_definition, and keep old short (one or two whole lines).{hint}")
        if n > 1:
            raise Problem(f"edit {i}: the text in old occurs {n} times: add a neighbouring line to it so it occurs once")
        text = text.replace(old, new, 1)
    return text


# ----------------------------------------------------------------------------------------------------------- parts
def _part(d: dict) -> dict:
    """The draft as the page draws it. The diff is the draft's own, computed from its text."""
    return {"kind": "draft", "id": d["id"], "what": d["what"], "target": d["target"], "title": d["title"],
            "summary": d["summary"], "diff": d["diff"], "problems": list(d["problems"]), "state": d["state"],
            "proposal": d.get("proposal") or ""}


def _show(hub, d: dict) -> dict:
    """Save the draft's new state, and the card in the conversation with it."""
    hub.db.config_drafts.set(d["id"], {"state": d["state"], "problems": d["problems"], "proposal": d.get("proposal") or "",
                                       "version": d.get("version"), "note": d.get("note") or "", "diff": d["diff"],
                                       "updated_at": utcnow()})
    part = _part(d)
    msg = hub.db.chat_messages.find_one({"chat": d["chat"], "parts.id": d["id"]})
    if msg:
        hub.db.chat_messages.set(msg["_id"], {"parts": [part if p.get("id") == d["id"] else p for p in msg["parts"]]})
    return part


def _outside_words(hub, cid: str, what: str, target: str) -> bool:
    """Whether the conversation holds words that are not the person's: a record, a search, the web, an outside tool's
    answer, or a definition other than the one being changed (its text was written by whoever wrote it). A list of ids,
    and a read of the very definition the draft changes, are not."""
    for m in hub.db.chat_messages.find({"chat": cid, "role": "tool"}, fields=["tool", "args", "error"]):
        if m.get("error") or m.get("tool") in ("list_definitions", "draft_change"):
            continue
        a = m.get("args") or {}
        if m.get("tool") == "read_definition" and a.get("what") == what and a.get("target") == target:
            continue
        return True
    return False


# ----------------------------------------------------------------------------------------------------- the extension
class ConfigChat:
    """What ``nova/chat.py`` asks of an extension (``CHAT_EXTENSIONS``)."""

    # -------------------------------------------------------------------------------------------------- the tools
    def tools(self, chat, offer) -> list[dict]:
        hub, person, agent = chat.hub, offer.person, offer.agent
        if not drafting_agent(hub, agent) or not may_read(hub, person):
            return []
        what = {"what": WHAT}
        out = [
            {"name": "list_definitions",
             "description": "List the definitions of one kind in force in this practice: id, title and version. Use it to "
                            "find the id of what you will read or change.",
             "schema": _obj(what, ["what"])},
            {"name": "read_definition",
             "description": "Read the text in force of one definition, with its version. Read it before you draft a "
                            "change to it, and copy ids and names from it.",
             "schema": _obj({**what, "target": TARGET}, ["what", "target"])}]
        if may_propose(hub, person):
            out.append({
                "name": "draft_change",
                "description": "Draft a change to a definition for the person to read and file. It checks the result "
                               "and shows them the exact difference; it changes nothing and files nothing. Say what to "
                               "change with ops (add_field, add_state, add_edge ...: code writes the text, which is the "
                               "way to make a change), or with edits (each {old, new}, old copied exactly from "
                               "read_definition) only for a change ops cannot say, or source (the whole text) for a new "
                               "definition. If the answer lists problems, fix them and call it again.",
                "schema": _obj({**what, "target": TARGET,
                                "summary": {"type": "string", "maxLength": 600,
                                            "description": "what the change does, in one or two plain sentences"},
                                "ops": OPS_SCHEMA,
                                "edits": {"type": "array", "maxItems": 30,
                                          "items": _obj({"old": {"type": "string", "maxLength": 20000,
                                                                 "description": "text copied exactly from read_definition, "
                                                                                "occurring once; leave it out to add new "
                                                                                "at the end of the text"},
                                                         "new": {"type": "string", "maxLength": 20000}}, []),
                                          "description": "changes to the text you read, applied in order: {old, new} "
                                                         "replaces old by new; {new} alone adds new at the end (for "
                                                         "another [[field]], [[state]] or [[edge]] table)"},
                                "source": {"type": "string", "maxLength": MAX_SOURCE,
                                           "description": "the whole text of a new definition (or, for agent_profile, "
                                                          "JSON of the keys to change)"}},
                               ["what", "target", "summary"])})
        return out

    def handles(self, name) -> bool:
        n = str(name or "")
        if n in TOOLS:
            return True
        if n in CORE_TOOLS or n.startswith(("web_", "mcp_", "sources_")):   # other tools are not ours to refuse
            return False
        return bool(AUTHORITY.search(n))

    def prompt(self, chat, offer) -> str:
        hub, person, agent = chat.hub, offer.person, offer.agent
        if not drafting_agent(hub, agent):
            return ""
        lines = []
        proposer = may_propose(hub, person)
        for sid in (agent.get("profile") or {}).get("skills") or []:
            if sid.endswith(DRAFTING_SUFFIX) and not proposer:   # how to draft is said only to one who has the tool
                continue
            sk = hub.skill(sid)
            if sk is not None and sk.instructions.strip():
                lines.append(sk.instructions.strip())
        if proposer:
            lines.append(f"{person['name']} may propose changes to the practice's set-up, so you have draft_change. "
                         "They file what you draft; you cannot.")
        else:
            who = ", ".join(_who_proposes(hub)) or "a policy owner"
            lines.append(f"{person['name']} may not propose changes to the practice's set-up, so you have no draft_change "
                         f"in this conversation and cannot draft anything for them. If they ask for a change, say so in one sentence, "
                         f"say that only a policy owner or someone who manages members ({who}) can propose one, and "
                         "offer to explain how it is set up now. Never write out a diff, edited text or a plan of "
                         "edits as if it were a draft.")
        return "\n".join(lines)

    # ------------------------------------------------------------------------------------------------------ a call
    def run(self, chat, person, agent, offer, cid, tool, a, cause) -> dict:
        hub, name = chat.hub, str(tool.get("name") or "")
        if not drafting_agent(hub, agent):   # not its tool: as for any name it was not given
            return {"body": f"there is no tool called {name[:60]!r}: use one of the tools you were given", "error": True}
        args = a if isinstance(a, dict) else {}
        spec = next((t for t in self.tools(chat, offer) if t["name"] == name), None)
        if spec is None:
            if name == "draft_change":
                why = ("only a policy owner or someone who manages members may propose changes to the practice's set-up: "
                       f"{', '.join(_who_proposes(hub)) or 'a policy owner'} can; you have no draft tool in this "
                       "conversation")
            else:
                why = (f"you have no tool called {name[:60]!r}. You can only list and read definitions and draft "
                       "changes: a person files a proposal in their own name and another policy owner approves it; you "
                       "never propose, approve or put anything in force")
            return self._refused(hub, agent, person, cid, cause, name, args, why)
        try:
            return getattr(self, "_" + name)(hub, person, agent, cid, cause, args)
        except Refusal as exc:
            return self._refused(hub, agent, person, cid, cause, name, args, str(exc))
        except Problem as exc:
            return {"body": str(exc), "error": True}
        except (HubError, mcp.Refused) as exc:
            return {"body": str(exc) + (": " + "; ".join(exc.problems) if getattr(exc, "problems", None) else ""),
                    "error": True}

    def bad_args(self, chat, person, agent, cid, cause, name, args, why) -> None:
        """The chat found a call's arguments not the tool's: a bad draft_change is kept on the track, as any refused draft."""
        if name == "draft_change" and drafting_agent(chat.hub, agent):
            self._refused(chat.hub, agent, person, cid, cause, name, args, why)

    @staticmethod
    def _refused(hub, agent, person, cid, cause, name, args, why) -> dict:
        hub.track.append(agent, "chat.draft_refused", f"chat:{cid}", cause=cause, data={
            "chat": cid, "tool": name[:60], "why": why[:300], "person": person["id"],
            "what": str(args.get("what") or "")[:30], "target": str(args.get("target") or "")[:64],
            "args_sha256": _sha(json.dumps(args, sort_keys=True, default=str))})
        return {"body": why, "error": True}

    # ----------------------------------------------------------------------------------------------------- reads
    def _list_definitions(self, hub, person, agent, cid, cause, a) -> dict:
        what = a["what"]
        if what == "agent_profile":
            rows = [f"id {m['id']} ({m['name']}; skills: {', '.join(m['profile'].get('skills') or []) or 'none'}; "
                    f"highest risk: {m['profile'].get('max_risk', 'low')})"
                    + ("; answers from documents: not drafted, its page is /agents/" + m["id"]
                       if hub.is_document_agent(m) else "")
                    for m in hub.members("agent") if m["status"] == "active"]
        else:
            table, col = _table(hub, what)
            ids = sorted(hub.db[table].distinct(col, {"status": {"$in": ["active", "proposed"]}}))[:LIST_LIMIT]
            rows = []
            for did in ids:
                row = _active(hub, what, did)
                pending = hub.db[table].count({col: did, "status": "proposed"})
                rows.append(f"id {did} ({_title_of(row['source'], did)}), version {row['version']}" if row else
                            f"{did}: (not in force yet)" + (f", {pending} proposed" if pending else ""))
                if row and pending:
                    rows[-1] += f", {pending} proposed"
        return {"body": f"{NOUN[what]}s in force ({len(rows)}); use the id exactly (the word after \"id\") as target:\n"
                + "\n".join(rows) if rows else
                f"there is no {NOUN[what]} in force here", "limit": 12000}

    def _read_definition(self, hub, person, agent, cid, cause, a) -> dict:
        what, target = a["what"], a["target"]
        full, version = in_force(hub, what, target)
        if full is None:
            raise Problem(f"there is no {NOUN[what]} {target!r} in force: use list_definitions for the ids")
        text = _editable(what, full)
        cut = ""
        if len(text) > READ_LIMIT:
            text, cut = text[:READ_LIMIT], "\n... (cut: the text is longer; edits may use only what you saw)"
        added = [m for m, _ in schema.module_additions(full)] if what in DEFINITIONS else []
        head = (f"{NOUN[what]} {target}, version {version}" if version else f"{NOUN[what]} {target}")
        head += (f" (modules {', '.join(added)} added lines that are kept as they are and are not shown)" if added else "")
        return {"body": f"{head}:\n{text}{cut}", "limit": READ_LIMIT + 600}

    # ------------------------------------------------------------------------------------------------------ draft
    def _draft_change(self, hub, person, agent, cid, cause, a) -> dict:
        what, target = a["what"], a["target"]
        if hub.db.config_drafts.count({"chat": cid}) >= MAX_DRAFTS:
            raise Problem(f"this conversation has {MAX_DRAFTS} drafts already: ask the person to start another")
        edits, source, ops = a.get("edits"), a.get("source"), a.get("ops")
        if sum(1 for x in (edits, source, ops) if x) != 1:
            raise Problem("give exactly one of ops (what to change: the way to make a change), edits (changes to the "
                          "text you read) or source (the whole text of a new definition)")
        full, _ = in_force(hub, what, target)
        base = _editable(what, full)
        if edits or ops:
            if base is None:
                raise Problem(f"there is no {NOUN[what]} {target!r} in force to change: give source for a new one")
            if ops and what == "agent_profile":
                raise Problem("a profile change is source: JSON of the keys to change, like {\"skills\": [...]}")
            notes: list[str] = []
            try:
                own = config_ops.apply_ops(what, base, ops, notes) if ops else _apply_edits(base, edits)
            except config_ops.OpError as exc:
                raise Problem(str(exc))
        else:
            own = source
        if len(own) > MAX_SOURCE:
            raise Problem(f"the text is longer than {MAX_SOURCE} characters")
        got = _dry_run(hub, agent, what, target, own)
        got["problems"] = [p + (" (an op add_work {id: the state, role, instructions} gives it work)"
                                if "no one works it" in p and what == "workflow" else "") for p in got["problems"]]
        did = "df-" + secrets.token_hex(6)
        notice = ""
        if _outside_words(hub, cid, what, target):
            notice = (" This conversation also held text that did not come from you (a record, the web or another "
                      "definition): read the changes below, not this summary.")
        pending = hub.agent_profile_proposal(target) if what == "agent_profile" else None
        if pending and not got["problems"]:
            notice += (f" Filing it replaces the profile proposal already waiting (version {pending['version']}).")
        title = (f"{'New' if got['base'] is None else 'Change'} {NOUN[what]}: {got['title']}"
                 if what != "agent_profile" else f"Change what {got['title']} may do")
        d = {"id": did, "chat": cid, "person": person["id"], "agent": agent["id"], "cause": cause, "what": what,
             "target": target, "title": title[:200], "summary": (str(a.get("summary") or "").strip() + notice)[:1200],
             "own": own, "source": got["final"], "base_sha": _sha(got["base"] or ""), "base_version": got["base_version"],
             "problems": got["problems"][:12], "state": "invalid" if got["problems"] else "drafted",
             "diff": _diff(got["base"], got["final"]), "untrusted": bool(notice), "at": utcnow(),
             "updated_at": utcnow(), "proposal": "", "version": None, "note": ""}
        added = sum(1 for ln in d["diff"].splitlines() if ln.startswith("+") and not ln.startswith("+++"))
        removed = sum(1 for ln in d["diff"].splitlines() if ln.startswith("-") and not ln.startswith("---"))
        with hub.db:
            hub.db.config_drafts.insert({"_id": did, **d})
            hub.track.append(agent, "chat.draft_made", f"chat:{cid}", cause=cause, data={
                "chat": cid, "draft": did, "what": what, "target": target, "valid": not got["problems"],
                "problems": len(got["problems"]), "source_sha256": _sha(got["final"]), "added": added,
                "removed": removed, "person": person["id"]})
        if not got["problems"]:   # an earlier try of this that was invalid is superseded: its card is withdrawn
            for old in hub.db.config_drafts.find({"chat": cid, "what": what, "target": target, "state": "invalid"}):
                old["state"] = "withdrawn"
                _show(hub, old)
        part = _part(d)
        if got["problems"]:
            body = (f"Draft {did} is NOT valid; nothing was kept for the person to file. Problems:\n- "
                    + "\n- ".join(got["problems"][:12]) + "\nFix them and call draft_change again.")
            return {"body": body, "parts": [part], "error": True}
        said = ("" if not ops or not notes else " Left out: " + "; ".join(notes) + ".")
        if what == "type" and ops:
            moved = {o.get("to") for o in ops if isinstance(o, dict) and o.get("op") == "add_move"}
            loose = [o.get("id") for o in ops if isinstance(o, dict) and o.get("op") == "add_state"
                     and o.get("id") not in moved]
            if loose:
                said += (f" Note: nothing moves a record into the new state {', '.join(map(str, loose))} yet: if people "
                         f"should, call draft_change again with an add_move {{from, to}} as well, or tell the person.")
        return {"body": (f"Draft {did} is valid: {added} line(s) added, {removed} removed in the {NOUN[what]} {target}.{said} "
                         f"It is shown to {person['name']} as a card with the exact changes and a Propose button; "
                         f"they file it, not you, and another policy owner approves it. Tell them in a sentence what it "
                         f"does and to read the changes on the card."), "parts": [part]}


EXTENSION = ConfigChat()


def install() -> None:
    """Add the extension to the chat (``nova.chat.CHAT_EXTENSIONS``), once (the chat calls this when it is loaded)."""
    from .chat import CHAT_EXTENSIONS
    if EXTENSION not in CHAT_EXTENSIONS:
        CHAT_EXTENSIONS.append(EXTENSION)


# ===================================================================================== the person: file or discard
def _draft_of(hub, chat, me: dict, cid: str, did: str) -> dict:
    chat.get(me, cid)   # a conversation is its person's: another's is not found
    d = hub.db.config_drafts.get(did)
    if not d or d["chat"] != cid or d["person"] != me["id"]:
        raise NotFound("there is no such draft in this conversation")
    return d


def get_part(hub, chat, me: dict, cid: str, did: str) -> dict:
    return _part(_draft_of(hub, chat, me, cid, did))


def discard_draft(hub, chat, me: dict, cid: str, did: str) -> dict:
    d = _draft_of(hub, chat, me, cid, did)
    if d["state"] not in ("drafted", "invalid"):
        raise Invalid(f"this draft is {d['state']}: it cannot be discarded")
    with hub.db:
        hub.db.config_drafts.update({"_id": did, "state": {"$in": ["drafted", "invalid"]}}, {"$set": {"state": "withdrawn"}})
        d["state"] = "withdrawn"
        part = _show(hub, d)
        hub.track.append(me, "chat.draft_discarded", f"chat:{cid}", data={"chat": cid, "draft": did, "what": d["what"],
                                                                         "target": d["target"]})
    return part


def propose_draft(hub, chat, me: dict, cid: str, did: str, note: str = "") -> dict:
    """The person files the draft as a proposal, in their own name. Everything is checked again now: who they are, the
    agent that drafted it, the text against what is in force, and the checks a proposal runs. Returns the card."""
    d = _draft_of(hub, chat, me, cid, did)
    if me.get("kind") != "person":
        raise Denied("a proposal is filed by a person")
    if not may_propose(hub, me):
        hub.track.append(me, "access.denied", "practice:main", data={"relation": "policy_owner or member_admin",
                                                                      "what": "file a drafted change to the set-up"})
        raise Denied(f"{me['name']} may not propose changes to the practice's set-up: that is for a policy owner or "
                     f"someone who manages members")
    note = str(note or "").strip()   # the proposer's own words: the approver reads them as theirs, never the model's
    if not note:
        raise Invalid("say in a note why you propose this: the policy owner who approves it reads your words")
    if d["state"] != "drafted":
        raise Invalid(f"this draft is {d['state']}" + ("; ask the assistant to draft it again" if d["state"] == "invalid"
                                                        else ": it cannot be filed again"))
    try:
        agent = hub.member(d["agent"])
    except HubError:
        agent = None
    if not drafting_agent(hub, agent):
        raise Invalid("the agent that drafted this no longer drafts configuration: ask for the change again")
    what, target = d["what"], d["target"]
    problems, changed = [], False
    try:
        now = _dry_run(hub, agent, what, target, d["own"])
    except Refusal as exc:
        now, problems = None, [str(exc)]
    if now is not None:
        problems += now["problems"]
        if _sha(now["base"] or "") != d["base_sha"]:
            changed = True
            problems.insert(0, f"the {NOUN[what]} in force changed since this was drafted (now version "
                               f"{now['base_version'] or 'none'}, drafted against {d['base_version'] or 'none'}): the "
                               f"difference you read no longer applies. Ask for the change again")
        elif now["final"] != d["source"]:
            changed = True
            problems.insert(0, "what would be filed is not what was drafted any more (a module changed): ask again")
    if problems:   # kept, marked invalid, and shown; nothing was filed
        d["state"], d["problems"] = "invalid", problems[:12]
        if changed and now is not None:
            d["diff"] = _diff(now["base"], now["final"])
        return _show(hub, d)
    note = note[:2000]
    via = {"via": "chat", "chat": cid, "agent": agent["id"], "draft": did}
    token = PROPOSED_VIA.set(via)
    try:
        with hub.db:
            if not hub.db.config_drafts.update({"_id": did, "state": "drafted"}, {"$set": {"state": "filing"}}):
                raise Invalid("this draft is being filed")
            if what == "agent_profile":
                out = hub.propose_agent_profile(me, target, now["changes"], note)
                version = out["version"]
            elif what == "workflow":
                out = hub.propose_workflow(me, d["source"], note)
                version = out["version"]
            elif what == "block":
                out = hub.propose_block(me, d["source"], note)
                version = out["version"]
            else:
                out = hub.propose(what, me, d["source"], note)
                version = out["version"]
            d.update(state="proposed", version=version, note=note,
                     proposal=HREF[what].format(id=target) + ("#proposed-profile" if what == "agent_profile"
                                                              else f"#v{version}"))
            part = _show(hub, d)
            hub.track.append(me, "chat.draft_proposed", f"chat:{cid}", data={
                "chat": cid, "draft": did, "agent": agent["id"], "what": what, "target": target, "version": version,
                "source_sha256": _sha(d["source"])})
    finally:
        PROPOSED_VIA.reset(token)
    return part
