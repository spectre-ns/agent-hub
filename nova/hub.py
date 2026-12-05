"""The Hub: one practice's members, permissions, records, workflows and track, in one object.

Everything a person does in the web shell and everything an agent does over the API goes through these methods, with
the acting member passed in. There is no back door for agents: they call the same API with their own credentials.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import blocks as blockmod
from . import clock
from . import filetext
from . import markup
from . import schema
from . import ranks
from .natural import natural_key
from . import visibility
from . import reach as reachmod
from . import connectors
from . import pack as packmod
from . import overlay_scripts
from . import workflows as wfmod
from .authz import Authorizer, LocalAuthorizer
from .db import Database, open_database, utcnow
from .store import ASC, DESC
from .catalog import CatalogMixin, lifecycle_fit
from .credentials import CredentialsMixin
from .outbox import OutboxMixin
from .moves import MovesMixin
from .activity import ActivityMixin
from .journey import JourneyMixin
from .owners import OwnersMixin
from .retype import RetypeMixin
from .models import default_model
from .records import LocalRecordStore, RecordStore, new_id
from .track import Track, hub_secret
from . import decimals
from . import expr
from . import sources
from . import web_access

RISK_ORDER = {"low": 0, "medium": 1, "high": 2}
THINKING_ORDER = {"low": 0, "medium": 1, "high": 2, "max": 3}  # an agent profile's thinking and max_thinking
APPROVAL_WORKFLOW = "approval-notice"  # the home of a notice that a change waits for a policy owner's approval
APPROVAL_SOURCE = wfmod.acts_only_source(
    APPROVAL_WORKFLOW, "Waiting for a policy owner",
    "A change someone asked for waits for a second policy owner to approve it.", "look", "Approve or decline it")
# the hub's own actors (a workflow, a module, a pack, a record type, a trigger, the command line): who did the work,
# named as a member is, though no member is kept for them
BUILT_IN_ACTORS = ("workflow:", "module:", "pack:", "type:", "trigger:", "cli:")


# Who a proposal was drafted for, when a person files what an agent drafted in a chat (nova/config_chat.py): the
# proposal's event on the track names the chat and the drafting agent beside the person who proposes it.
PROPOSED_VIA: contextvars.ContextVar = contextvars.ContextVar("proposed_via", default=None)


class HubError(Exception):
    status = 400


class Denied(HubError):
    status = 403


class NotFound(HubError):
    status = 404


class Invalid(HubError):
    status = 422

    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or [message]


class ProviderMissing(Invalid):
    """A data provider a step reads is not loaded (its module is not running, or nothing provides it)."""


class Conflict(Invalid):
    """The thing changed since the caller read it."""
    status = 409


def _unique_value(v, f: dict):
    """A value of a unique key as it is compared: text as a search compares it (no case, no accents, no surrounding
    spaces), a reference by the record it names (``Type/id``), whatever else it carries (a display, a pin)."""
    from .records import fold
    if f["type"] == "reference":
        ref = v.get("reference") if isinstance(v, dict) else v
        return ("ref", ref.strip()) if isinstance(ref, str) else ("value", v)
    return ("text", fold(v).strip()) if isinstance(v, str) else ("value", v)


class Unreadable(Invalid):
    """A version of a workflow that does not pass today's rules (one approved before a rule that now refuses it):
    not read, and said so in words wherever it is asked for, until a version that passes is approved."""


class Duplicate(Conflict):
    """Another open run of the workflow already has the value its ``trigger.one_open_per`` names. ``run`` is that run;
    ``allowed``: the trigger lets the starter confirm and start another anyway (``allow_duplicate``)."""

    def __init__(self, message: str, run: dict, allowed: bool):
        super().__init__(message)
        self.run = run
        self.allowed = allowed


EVERYONE = "everyone"  # a role every person holds, and nobody assigns: [grants.everyone] gives it read access only


def initials(name: str) -> str:
    """The initials of a name, at most three, its capitalised words first (Harbour Family Medicine: HFM); PH for none."""
    words = [w for w in re.split(r"[\s,.\-]+", name or "") if w and w[0].isalpha()]
    caps = [w for w in words if w[0].isupper()] or words
    return "".join(w[0].upper() for w in caps[:3]) or "PH"


# a key as someone types it: a type's key (or the practice's code) and a number, T1-12 or hfm-40
KEY_TEXT = re.compile(r"\s*([A-Za-z][A-Za-z0-9]{0,7})-([0-9]{1,9})\s*")


def _signed_comment(data: dict) -> str:
    """The comment a signature was given with: the one it signed (a decision's), else the event's own (a record
    signed), else the decision's output."""
    sg = data.get("signed") or {}
    return str(sg.get("comment") or data.get("comment") or (data.get("output") or {}).get("comment") or "")


def _and(words: list[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1] if words else ""


def member_ref(mid: str) -> str:
    return f"member:{mid}"



def hmac_ok(track, kept: dict) -> bool:
    """Whether a kept verify result carries this hub's seal (it was not written into the settings by hand)."""
    import hmac as _hmac
    from .track import canonical
    try:
        want = track.seal("verified:" + canonical({k: x for k, x in kept.items() if k != "mac"}))
        return _hmac.compare_digest(str(kept.get("mac", "")), want) and bool(kept.get("head"))
    except (TypeError, ValueError):
        return False


_SHA256 = re.compile(r"[0-9a-f]{64}")


def _day(v):
    """The day of a date or time value as stored ("2026-03-04", "2026-03-04T09:30:00Z"), or None."""
    try:
        return date.fromisoformat(v[:10]) if isinstance(v, str) else None
    except ValueError:
        return None


def _files_in(value) -> list[dict]:
    """Every attachment in a record that names a file in the hub's file store: ``{blob: <sha256>, ...}``."""
    out, stack = [], [value]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            if isinstance(v.get("blob"), str) and _SHA256.fullmatch(v["blob"]):
                out.append(v)
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return out


def _refs_in(value) -> list[str]:
    """Every "Type/id" string anywhere in a record: what the access report finds a record by, whoever it is about."""
    out: set[str] = set()
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
        elif isinstance(v, str) and "/" in v and len(v) <= 200:
            out.add(v)
    return sorted(out)


def _counted(got: dict) -> dict:
    """A batch's result for the track: a list by its length (each record it names has an event of its own)."""
    return {k: len(v) if isinstance(v, (list, tuple)) else v for k, v in got.items()}


def _merge_upgrade_results(so_far: dict, got: dict) -> dict:
    """What an upgrade's batches did, together: numbers (and lists, by their length) add up, a yes stays yes."""
    out = dict(so_far)
    for k, v in _counted(got).items():
        old = out.get(k)
        if isinstance(v, bool) or isinstance(old, bool):
            out[k] = bool(old) or bool(v)
        elif isinstance(v, (int, float)) and isinstance(old, (int, float)):
            out[k] = old + v
        else:
            out[k] = v
    return out


def _how(data: dict) -> str:
    """How a record was seen, for an access report: 'export (csv)' when it went out in a file."""
    how = data.get("how", "")
    return f"{how} ({data['format']})" if how == "export" and data.get("format") else how


class _OutsideCalls:
    """What ``Hub.outside`` hands back: a ``nova.outside.Service`` whose calls are on the track as ``outside.called``
    (the service's id, the method, the path without its query, the status, who called), never a header, a token or a
    body. A POST is always written; a GET only when it fails or answers with something but 304, so an unchanged poll
    leaves nothing. Written so it stays if the transaction around the call is undone (the service was reached)."""

    def __init__(self, hub, service_id: str, service, actor: dict):
        self.hub, self.service_id, self.service, self.actor = hub, service_id, service, actor

    def get(self, path: str, params: dict | None = None, etag: str | None = None):
        return self._call("GET", path, lambda: self.service.get(path, params, etag))

    def post(self, path: str, body: dict, only: str | None = None):
        return self._call("POST", path, lambda: self.service.post(path, body, only))

    def _call(self, method: str, path: str, call):
        from . import outside
        status, error = None, None
        try:
            result = call()
            status = result[0]
            return result
        except outside.Refused as exc:
            status, error = exc.status, "Refused"
            raise
        except Exception as exc:  # noqa: BLE001 - noted by its kind alone, then the caller's
            error = type(exc).__name__
            raise
        finally:
            if method != "GET" or error or status != 304:
                shown = re.sub(r"[\x00-\x1f\x7f]", "", str(path).split("?", 1)[0].split("#", 1)[0])[:200]
                data = {"service": self.service_id, "method": method, "path": shown, "status": status,
                        "actor": self.actor["id"], **({"error": error} if error else {})}
                self.hub.db.surviving(lambda: self.hub.track.append(
                    self.actor, "outside.called", f"outside:{self.service_id}", data=data))


class Hub(CatalogMixin, CredentialsMixin, OutboxMixin, MovesMixin, ActivityMixin, JourneyMixin, OwnersMixin,
          RetypeMixin):
    def __init__(self, state_dir: Path | str | None, *, pack: str | packmod.Pack | None = None,
                 authorizer: Authorizer | None = None, records: RecordStore | None = None, models=None):
        self.state_dir = Path(state_dir) if state_dir else None
        # the practice's database (NOVA_DATABASE); a hub with no state directory gets a scratch one
        self.db = open_database() if self.state_dir else open_database(database=f"nova_{secrets.token_hex(6)}")
        self.db.memoized |= {t for t, _ in self.KINDS.values()}  # every write reads them: once in a transaction
        self.db.on_write.append(self._definition_written)  # a request that writes one reads them afresh from then on
        anchors = os.environ.get("NOVA_ANCHORS") or (self.state_dir / "track.anchors" if self.state_dir else None)
        self.track = Track(self.db, hub_secret(self.state_dir), anchors)
        self.track.barred = self.web_barred  # the bottom of the isolation of agents with internet access
        self.authz: Authorizer = authorizer or LocalAuthorizer(self.db)
        self.records: RecordStore = records or LocalRecordStore(self.db)
        if hasattr(self.records, "renames"):
            self.records.renames = self.type_renames  # a record asked for by the ref it had before its type was renamed
        pack_name = pack if pack is not None else self._pack_path()
        self.pack: packmod.Pack | None = None
        if isinstance(pack_name, packmod.Pack):
            self.pack = pack_name
        self.module_problems: dict[str, str] = {}
        self.connector_problems: dict[str, str] = {}  # the same for the connectors the overlay attaches
        self.pack_problem: str | None = None
        self.pack_warnings: list[str] = []  # told to owners; never a problem: the pack is in force and runs
        # modules another process (the command line) installs, upgrades or removes are picked up by sync_modules
        self._modules_live = not isinstance(pack_name, packmod.Pack)
        self._modules_lock = threading.RLock()
        self._module_seq: dict[str, int | None] = {}  # the sealed install/upgrade event each loaded module came from
        self._modules_seen: tuple | None = None
        if pack_name and not isinstance(pack_name, packmod.Pack):
            self.pack = self._load_practice_pack(pack_name) if pack is None else packmod.load(pack_name)
        if self.pack and pack is None:  # modules added to the running practice, in the order they were installed
            if self._pack_in_force() is not None:  # a module the pack names but nobody installed is not used
                have = set(self.installed_modules())
                for m in [m for m in self.pack.modules if m.id not in have]:
                    self.pack.modules.remove(m)
                    self.module_problems[m.id] = "the practice pack names it, but it was never installed"
            self._load_installed_modules()
            self._load_installed_connectors()
        if self.pack:
            self._modules_noted()
        self._defs_reset()
        self._sealed_ok: set = set()
        from .restrictions import Restrictions
        self.restrictions = Restrictions(self)  # a subject's limits on who sees what of their file
        self._subjects()
        if self.pack and pack is None:
            self._search_ready(self.db.records.distinct("type"))  # a type's classes may have changed while it was down
            self._keys_ready()
            try:
                self._scopes_ready()
            except Invalid:
                # definitions that do not verify (a rebuilt or unsealed track): no type can be read anyway, since
                # every read of one fails closed. The hub still starts, the stamp stays unset, and the next start
                # with good definitions gives the rows their scope columns before anything is served.
                pass
        from .models import ModelGateway
        self.models = models or ModelGateway(self)
        from .engine import Engine
        self.engine = Engine(self)
        self.engine.zone()  # an unknown time zone, or no tz data on this machine, fails here: never wrong dates later
        self.mentions_now = threading.local()  # per thread: the mention a web agent is answering (``Mentions.reply``)
        self.agents_wanted = threading.Event()  # set when new work appears; an in-process agent loop waits on it
        self.jobs_wanted = threading.Event()  # set when a block is queued; the job workers wait on it
        if self.pack and pack is None and self.pack.upgrades and self._pack_in_force() is not None:
            # an upgrade whose definitions were approved before this pack.py was running, or one a restart stopped
            # part way: the hub still opens if it fails, and the track says what did not happen
            self._upgrades_after(None)
        elif self.pack and pack is None and self._pack_in_force() is not None and not self.db.in_transaction():
            try:  # a sweep a restart cut short goes on (each type's is done once per version of its workflow)
                self.walk_unwalked(None)
            except Exception as exc:  # noqa: BLE001 - the hub still opens; each record is picked up when written
                self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "practice.walk_failed",
                                  f"practice:{(self.pack.practice or {}).get('id', self.pack.id)}",
                                  data={"error": str(exc)[:500]})

    # ------------------------------------------------------------------ the practice pack, under change control
    PACK_CONFIG = ("practice", "subjects", "calendar", "events", "record_labels", "roles", "data_classes", "grants",
                   "portal", "models", "internet", "connector_settings", "role_words", "type_numbers")

    # A setting an older hub pinned under another name or shape, carried over when the new one is first pinned: the
    # setting, the one it was, and how the old value is read as the new. Only what a policy owner already put into
    # force is carried (never what the files on disk now say), so a hub installed before the change keeps its own.
    PACK_CONFIG_CARRIED = {"subjects": ("subject", packmod.subjects_from_pinned)}

    @classmethod
    def _pack_config(cls, p: packmod.Pack) -> dict:
        return {k: getattr(p, k) for k in cls.PACK_CONFIG}

    def _carry_pinned(self, cfg: dict) -> dict:
        """The pinned settings with each one an older hub pinned in its older form carried into the new (when the new
        is not pinned, or was pinned empty by a hub that did not know the old), and the older form no longer kept."""
        out = dict(cfg)
        for k, (old_key, read) in self.PACK_CONFIG_CARRIED.items():
            if out.get(old_key) and not out.get(k):
                try:
                    out[k] = read(out[old_key])
                except ValueError:
                    continue  # not readable as the new form: left for review and upgrade
            if out.get(k):
                out.pop(old_key, None)
        if out != cfg:
            self.db.set_setting("pack_config", out)
        return out

    def _pack_path(self) -> str | None:
        """Where the installed practice pack is: the directory it was installed from, or, when that is gone (an overlay
        moved out of the source tree, a checkout elsewhere), the pack of that name as ``packmod.find`` finds it now,
        remembered. Only the place is looked up again: what the files say is still held to the digest put into force,
        so a different pack of the same name is a change on disk that waits for review, never taken as the same."""
        stored = self.db.get_setting("pack")
        if not stored or not isinstance(stored, str) or (Path(stored) / "pack.toml").exists():
            return stored
        try:
            found = str(packmod.find(Path(stored).name))
        except (FileNotFoundError, ValueError):
            return stored  # loading it names what is wrong
        self.db.set_setting("pack", found)
        return found

    def _pack_in_force(self) -> dict | None:
        """The practice pack as it was installed or last upgraded, from the signed track: digest and pack.py."""
        rows = self.track.trusted({"action": {"$in": ["practice.installed", "practice.upgraded"]}},
                                  sort=[("seq", DESC)], limit=1)
        return rows[0]["data"] if rows else None

    def _load_practice_pack(self, name: str) -> packmod.Pack:
        """The practice pack, as reviewed: its pack.py runs only if it is the code put into force, and its settings
        (subject, calendar, events, labels, the practice's own) are the ones put into force, whatever the files on
        disk say now. A change on disk waits for ``pack review`` and ``pack upgrade``, by two policy owners."""
        trusted = self._pack_in_force()
        if trusted is None:  # installed (it is in the settings) with no sealed record of what: fail closed
            p = packmod.load(name, run_code=False, in_force=True)
            self.pack_problem = ("there is no signed record of the practice pack put into force, so its code is not "
                                 "run: a policy owner reviews it and another upgrades to it (pack review / pack upgrade)")
            trusted = {}
        else:
            try:
                p = packmod.load(name, expect_sha256=trusted.get("pack_py_sha256"), run_modules=False, in_force=True)
            except ValueError as exc:
                p = packmod.load(name, run_code=False, in_force=True)  # its definitions only; its code is not run
                self.pack_problem = str(exc)
        cfg = self.db.get_setting("pack_config")
        if cfg is None:
            # Settings are pinned only from exactly the files that were signed into force; otherwise nothing is
            # pinned without a person (pack review / pack upgrade).
            if trusted and p.digest == trusted.get("digest") and not self.pack_problem:
                self.db.set_setting("pack_config", self._pack_config(p))
            elif not self.pack_problem:
                self.pack_problem = ("the practice pack's settings are not pinned and the files differ from those put "
                                     "into force: a policy owner reviews them and another upgrades")
        else:
            signed = bool(trusted) and p.digest == trusted.get("digest") and not self.pack_problem
            if not signed:  # files that differ from those put into force: what this hub pinned stays its own
                cfg = self._carry_pinned(cfg)
            new_keys = [k for k in self.PACK_CONFIG if k not in cfg]
            if new_keys:  # settings put under change control by a newer hub
                disk = self._pack_config(p)
                if signed:
                    pinned = {k: disk[k] for k in new_keys}  # exactly the files signed into force: as they are
                else:
                    # files that differ from those put into force (or no record of them): the new setting starts
                    # empty, and what the files say of it waits for review and upgrade like any other change
                    pinned = {k: type(disk[k])() if isinstance(disk[k], (dict, list)) else None for k in new_keys}
                    if "internet" in pinned:  # empty would free its web agents: they stay web agents, with no tool
                        pinned["internet"] = web_access.first_pin(disk["internet"])
                cfg = {**cfg, **pinned}
                self.db.set_setting("pack_config", cfg)
            changed = sorted(k for k in self.PACK_CONFIG if k in cfg and cfg[k] != self._pack_config(p)[k])
            for k in self.PACK_CONFIG:
                if k in cfg:
                    setattr(p, k, cfg[k])
            last = trusted.get("digest")
            if last and p.digest != last and not self.pack_problem:
                self.pack_problem = ("the practice pack changed on disk since it was put into force"
                                     + (f" ({', '.join(changed)})" if changed else "")
                                     + ": the change is not used until a policy owner reviews it and another "
                                       "upgrades to it (nova pack review / pack upgrade)")
        self._no_tools_said(p)
        if self.pack_problem:
            last = self.db.events.find_one({"action": "practice.refused"}, sort=[("seq", DESC)])
            if not last or last["data"].get("problem") != self.pack_problem:
                self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "practice.refused",
                                  f"practice:{p.practice.get('id', p.id)}", data={"problem": self.pack_problem})
        return p

    def _no_tools_said(self, p: packmod.Pack) -> None:
        """An outside server in force that names no tool (a pack written for an earlier core) gives none. That is a
        warning for owners, not a problem: the pack is in force and runs, so the portal stays open and nothing reads
        as the pack's code not running. It is on the track once (``practice.warned``)."""
        self.pack_warnings = web_access.no_tools(p.internet)
        if self.pack_warnings:
            last = self.db.events.find_one({"action": "practice.warned"}, sort=[("seq", DESC)])
            if not last or last["data"].get("warnings") != self.pack_warnings:
                self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "practice.warned",
                                  f"practice:{p.practice.get('id', p.id)}", data={"warnings": self.pack_warnings})

    def pack_reviewers(self, digest: str) -> list[str]:
        rows = self.track.trusted({"action": "practice.code_approved", "data.digest": digest})
        return sorted({r["actor"] for r in rows})

    def overlay_scripts_status(self) -> dict | None:
        """For ``nova overlay status``: the overlay's scripts/ on disk against the code in force (the files with their
        hashes, whether the scripts changed since they were put into force, whether they run). None when the practice
        is no overlay with scripts, now or when it was put into force."""
        p = self.pack
        if not isinstance(p, packmod.Pack) or not p.base:
            return None
        path = Path(self._pack_path())
        base_dir = packmod.find(p.base)
        base_sha = packmod.code_sha256(packmod._code(base_dir))
        force = (self._pack_in_force() or {}).get("pack_py_sha256")
        st = overlay_scripts.status(path, force, base_sha)
        if not st["files"] and force == base_sha:
            return None
        return {**st, "running": p.scripts is not None, "reviewed_by": self.pack_reviewers(p.digest)}

    def review_pack(self, actor: dict) -> dict:
        """A policy owner signs that they reviewed the practice pack as it is on disk (its pack.py and settings)."""
        if actor.get("kind") != "person":
            raise Denied("the practice pack is reviewed by a person, never an agent")
        self.require(actor, "policy_owner", "practice:main", "review the practice pack")
        p = packmod.load(self._pack_path(), run_code=False)
        data = {"pack": p.id, "version": p.version, "digest": p.digest, "pack_py_sha256": p.module_sha256}
        with self.db:
            self.track.append(actor, "practice.code_approved", f"practice:{p.practice.get('id', p.id)}", data=data,
                              signed={**data, "meaning": f"I have reviewed the practice pack {p.id}, version "
                                                         f"{p.version}: its code and its settings"})
        return data

    def upgrade_pack(self, actor: dict) -> dict:
        """Put the practice pack as it is on disk into force: its pack.py and its settings. Another policy owner
        must have reviewed exactly these files. Record types, workflows and the rest are versioned definitions: a new
        one arrives active; a changed one is proposed here, and goes live when a policy owner other than the one
        upgrading approves it (``proposed`` in the result)."""
        if actor.get("kind") != "person":
            raise Denied("the practice pack is upgraded by a person")
        self.require(actor, "policy_owner", "practice:main", "upgrade the practice pack")
        p = packmod.load(self._pack_path(), run_code=False)
        if p.digest == (self._pack_in_force() or {}).get("digest"):
            raise Invalid("the practice pack on disk is the one in force")
        if not [r for r in self.pack_reviewers(p.digest) if r != actor["id"]]:
            raise Denied("the practice pack as it is on disk has not been reviewed by another policy owner")
        before = self.db.get_setting("pack_config") or {}
        cfg = self._pack_config(p)
        new_grants = {tuple(t) for t in self._grant_tuples(p)}
        # what access the practice's roles hold now, not what a pack object in memory (or on disk) says they should:
        # a grant the reviewed pack no longer gives is taken away whatever put it there. A role the pack grants to is
        # one of them too, whoever defines it: a root over a module gives (and later drops) grants on its module's roles
        roles = {f"role:{r}#assignee" for r in [EVERYONE, *(x["id"] for x in p.roles), *p.grants,
                                                 *(x["id"] for x in (self.pack.roles if self.pack else [])),
                                                 *(self.pack.grants if self.pack else [])]}
        old_grants = {tuple(t) for t in self.authz.read() if t[2] in roles and (
            (t[0].startswith("data_class:") and t[1] in ("reader", "writer")) or
            (t[0] == "practice:main" and t[1] in ("policy_owner", "member_admin", "break_glass")))}
        new_roles = [r for r in p.roles if not self.db.roles.exists({"_id": r["id"]})]
        new_classes = [d for d in p.data_classes if not self.db.data_classes.exists({"_id": d["id"]})]
        # the definitions below are checked against the roles and data classes this pack brings, not the ones in
        # force before it (a new workflow may use a new data class); put back if the upgrade does not go through
        held = {k: getattr(self.pack, k) for k in self.PACK_CONFIG} if isinstance(self.pack, packmod.Pack) else None
        code = self._reviewed_code_tables(p)
        try:
            return self._upgrade_pack_in(actor, p, cfg, before, new_grants, old_grants, new_roles, new_classes, held)
        except BaseException:
            if held is not None:
                for k, v in held.items():
                    setattr(self.pack, k, v)
                self._defs_reset()
            raise
        finally:
            if code is not None:  # this process goes on with the code it was started with: the new runs after a restart
                for k, v in code.items():
                    setattr(self.pack, k, v)

    CODE_TABLES = ("actions", "providers", "standins", "guards", "checks", "writes", "outside", "unread")

    def _reviewed_code_tables(self, p: packmod.Pack) -> dict | None:
        """While a pack is upgraded, the definitions it brings are checked against what its reviewed code names (its
        actions, checks and the rest): a new workflow may use an action the code now in force does not have. The
        code is the bytes another policy owner reviewed (the digest was checked), loaded only to read its tables,
        for the length of the upgrade. What this process held is returned, to be put back; None where nothing was
        changed (no code in force to check against, or the reviewed code does not load)."""
        if not isinstance(self.pack, packmod.Pack) or p.module_sha256 is None:
            return None
        try:
            new = packmod.load(self._pack_path(), expect_sha256=p.module_sha256, run_modules=False)
        except (ValueError, OSError):
            return None
        held = {k: getattr(self.pack, k) for k in self.CODE_TABLES}
        for k in self.CODE_TABLES:
            setattr(self.pack, k, {**getattr(self.pack, k), **getattr(new, k)})
        return held

    def _upgrade_pack_in(self, actor, p, cfg, before, new_grants, old_grants, new_roles, new_classes, held) -> dict:
        with self.db:
            self.db.set_setting("pack_config", cfg)
            if held is not None:
                for k in self.PACK_CONFIG:
                    setattr(self.pack, k, cfg[k])
                self._defs_reset()
            # what the reviewed settings say about access takes effect now, not only on paper
            for r in new_roles:
                self.db.roles.insert({"_id": r["id"], "id": r["id"], "name": r["name"],
                                      "description": r.get("description", ""), "module": ""})
            for d in new_classes:
                self.db.data_classes.insert({"_id": d["id"], "id": d["id"], "name": d.get("name", d["id"]),
                                             "description": d.get("description", ""), "module": ""})
            added = sorted(new_grants - old_grants)
            if added:
                self.authz.write(added)
            removed = old_grants - new_grants
            others = {tuple(t) for x in self.installed_modules() for t in self._module_grants(x)}
            drop = sorted(t for t in removed if t not in others)
            if drop:
                self.authz.delete(drop)
            # only a pack writes this setting (install, here): what a policy owner changes on the settings page is kept
            # apart (practice_local) and stays on top, so the table is replaced, and a key the pack dropped is dropped
            self.db.set_setting("practice", p.practice)
            root = self.track.append(actor, "practice.upgraded", f"practice:{p.practice.get('id', p.id)}",
                              data={"pack": p.id, "version": p.version, "digest": p.digest,
                                    "pack_py_sha256": p.module_sha256, "unread": web_access.unread_list(self.pack),
                                    "changed": sorted(k for k in cfg if before.get(k) != cfg[k]),
                                    "roles_added": [r["id"] for r in new_roles],
                                    "data_classes_added": [d["id"] for d in new_classes],
                                    "grants_added": [list(t) for t in added], "grants_revoked": [list(t) for t in drop]},
                              signed={"pack": p.id, "version": p.version, "digest": p.digest,
                                      "meaning": f"I put the practice pack {p.id}, version {p.version}, into force"})
            for rid, words in sorted((p.role_words or {}).items()):  # the practice's words for a module's role
                row = self.db.roles.get(rid)
                if row and any(row.get(k) != v for k, v in words.items()):
                    self.db.roles.set(rid, dict(words))
                    self.track.append(actor, "role.words_set", f"role:{rid}", cause=root,
                                      data={"words": dict(words), "was": {k: row.get(k) for k in words}})
            # the pack's types, workflows, views, skills and blocks: a new one arrives active, as on install; a
            # changed one is proposed, for a policy owner other than the one upgrading to approve
            added_defs, proposed = [], []
            for kind, did, src in self._module_definitions(p):
                row = self._active_row(kind, did)
                if row is None and not self.db[self.KINDS[kind][0]].exists({self.KINDS[kind][1]: did}):
                    self._check_source(kind, did, src)
                    self._put_version(actor, kind, did, src, f"Added with the practice pack {p.version}", "", root,
                                      f"{kind}.installed")
                    if kind == "workflow":
                        self._sync_starters(self.check_workflow(src))
                    added_defs.append(f"{kind} {did}")
                elif row is not None and row["source"] != src and not self.db[self.KINDS[kind][0]].exists(
                        {self.KINDS[kind][1]: did, "status": "proposed", "source": src}):
                    proposed.append({"kind": kind, "id": did, **self._propose(
                        kind, actor, did, src, f"The practice pack {p.version} changes this", module=None)})
            self._defs_reset()
            self._scopes_ready()
            reach = self.reach_sweep(actor, f"the practice pack {p.version} changed what roles reach")
        # what this process's pack.py can do now (the new one runs after the restart), in batches of their own: the
        # upgrade stands whether or not they finish here, and what they did not finish goes on at the next start
        self._upgrades_after(actor)
        return {"pack": p.id, "version": p.version, "restart": True, "added": added_defs, "proposed": proposed,
                "unread": web_access.unread_list(self.pack),
                **reach}

    UPGRADE_BATCH = 200       # records a pack upgrade converts in one transaction
    upgrade_state: dict = {}  # the running upgrade's own place, kept with each batch (run_pack_upgrades)

    def _upgrades_after(self, actor: dict | None) -> None:
        if self.db.in_transaction():
            return  # never inside another transaction: they run on their own, at the next call or the next start
        try:
            self.run_pack_upgrades(actor)
        except Exception as exc:  # noqa: BLE001 - what was approved stands; the upgrade goes on at the next start
            self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "practice.upgrade_failed",
                              f"practice:{(self.pack.practice or {}).get('id', self.pack.id)}",
                              data={"error": str(exc)[:500]})
        try:
            self.walk_unwalked(actor)
        except Exception as exc:  # noqa: BLE001 - goes on at the next approval or start; each record when written
            self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "practice.walk_failed",
                              f"practice:{(self.pack.practice or {}).get('id', self.pack.id)}",
                              data={"error": str(exc)[:500]})

    UPGRADE_PROGRESS = "pack_upgrade_progress"  # setting: {upgrade id: {"batches": n, "state": {...}, "done": {...}}}

    def run_pack_upgrades(self, actor: dict | None = None) -> list[dict]:
        """Run what the practice pack's ``UPGRADES`` (pack.py) do to records an older version left: each once, when it
        can (a function returns None while what it needs is not in force yet, such as a record type still proposed),
        written to the track. Called when a pack is upgraded, when a definition is approved, and when the hub opens,
        so the upgrade happens whichever of these comes last.

        An upgrade works in batches: a function that returns ``{"more": True, ...}`` did one batch and is called
        again. Each call is a transaction of its own (run again if another writer got in first), and with it the hub
        keeps where the upgrade is (``pack_upgrade_progress``: the batches done, what they did so far, and
        ``hub.upgrade_state``, a dict the function keeps its own place in), so an upgrade stopped part way (a restart, a
        failure) goes on from the last batch that was written, and never runs as one transaction of unbounded size.
        Every batch is an event on the track (``practice.upgrade_progress``); the last is ``practice.upgrade_applied``
        with what all the batches did. A function must leave every record whole after each batch: a record is
        converted, or not yet, never half."""
        ups = dict(self.pack.upgrades) if self.pack else {}
        if not ups:
            return []
        if self.db.in_transaction():
            raise RuntimeError("pack upgrades run in batches, each its own transaction: call this outside one")
        # the hub writes what the upgrade changes (the approver may not write every record it touches); the track says
        # whose approval or upgrade set it off
        by = (actor or {}).get("id")
        actor = {"id": "hub", "kind": "automation", "name": "Nova"}
        practice = f"practice:{(self.pack.practice or {}).get('id', self.pack.id)}"
        out = []
        for uid, fn in ups.items():
            while True:
                def batch():
                    if uid in (self.db.get_setting("pack_upgrades_done") or []):
                        return "done"
                    progress = dict((self.db.get_setting(self.UPGRADE_PROGRESS) or {}).get(uid) or {})
                    self.upgrade_state = dict(progress.get("state") or {})
                    got = fn(self, actor)
                    if got is None:
                        return None
                    got = dict(got)
                    more = bool(got.pop("more", False))
                    so_far = _merge_upgrade_results(progress.get("done") or {}, got)
                    n = int(progress.get("batches") or 0) + 1
                    every = dict(self.db.get_setting(self.UPGRADE_PROGRESS) or {})
                    if more:
                        every[uid] = {"batches": n, "state": self.upgrade_state, "done": so_far}
                        self.db.set_setting(self.UPGRADE_PROGRESS, every)
                        self.track.append(actor, "practice.upgrade_progress", practice,
                                          data={"upgrade": uid, "batch": n, "pack_version": self.pack.version,
                                                "after": by, **_counted(got)})
                        return "more"
                    every.pop(uid, None)
                    self.db.set_setting(self.UPGRADE_PROGRESS, every)
                    self.db.set_setting("pack_upgrades_done", [*(self.db.get_setting("pack_upgrades_done") or []),
                                                               uid])
                    self.track.append(actor, "practice.upgrade_applied", practice,
                                      data={"upgrade": uid, "pack_version": self.pack.version, "after": by,
                                            "batches": n, **so_far})
                    out.append({"upgrade": uid, **so_far})
                    return "done"
                self._upgrading = True
                try:
                    step = self.db.atomic(batch)
                finally:
                    self._upgrading = False
                    self.upgrade_state = {}
                    self._defs_reset()
                if step != "more":
                    break
        return out

    def convert_record(self, actor: dict, ref: str, rtype: str, data: dict, *, into: str | None = None,
                       repoint: bool = True, track_extra: dict | None = None) -> dict:
        """Turn a record into one of another type (a pack upgrade that merges two types): a new record with the same
        id, or, with ``into``, the existing record of ``rtype`` it already stood for, rewritten as ``data``. The record
        written is checked as any other, every record that pointed at the old one points at it instead, and the old one
        is gone from the store (its versions stay, for the history). Nothing is left pointing nowhere: open workflow
        runs, work items and queued messages that name it name the new record (``repoint_work``; ``repoint=False``
        leaves that to a caller converting many records, which repoints them all at once).

        A record moved to another type of its family (the same top of the chain: a client become an individual) keeps
        its key, when the new type has the same, and its number, whose series the family shares. Into another
        family, it is given its new type's key, and a numbered record is not moved."""
        old_type, rid = ref.split("/", 1)
        rt = self._creatable(rtype)
        new_id = into.split("/", 1)[1] if into else rid
        new_ref = f"{rtype}/{new_id}"
        with self.db:
            before = self.records.read(old_type, rid)
            if not before:
                raise NotFound(f"there is no {ref}")
            old_rt = self.record_type_for_reading(old_type)
            kin = not into and old_rt is not None and self.root_of(old_rt) == self.root_of(rt)
            numbered = self._number_of(old_type, before)
            if numbered and not kin:  # it would leave its series with a gap, or be given a second number
                raise Invalid(f"{ref} has a number of its own ({numbered}): it keeps its type and is not converted")
            there = self.records.read(rtype, new_id)
            if bool(there) != bool(into):
                raise Invalid(f"there is a {new_ref} already" if there else f"there is no {new_ref}")
            for r, x in ((before, self.record_type_for_reading(old_type)), (there, rt)):
                st = schema.first(r, x.lifecycle["path"]) if r and x and x.lifecycle else None
                if x and schema.sealed(x, st):  # nothing changes it: not a person, a workflow nor an upgrade
                    raise Invalid(f"{r['resourceType']}/{r['id']} is {x.state_label(st).lower()}: nothing changes "
                                  f"it, so it keeps its type and is not converted")
            body = schema.exact(rt, {k: v for k, v in data.items() if k not in ("resourceType", "meta")})
            body = schema.with_references_held(rt, body)
            body["id"] = new_id
            if numbered:  # moved within its family: the same series, so the same number
                body = schema.put(body, rt.number["path"], numbered)
                self._check_number_kept(rt, before, body)
            self._check_record(rt, {"resourceType": rtype, **body}, member=actor)
            key = (before.get("meta") or {}).get("key")
            code = self.scope_code(rt, body) if rt.key_from else rt.key
            kept = key if kin and key and code and key.rsplit("-", 1)[0] == code else None
            if rt.key_from and not into and not kept:  # keyed anew, by the record it now points at
                self._scoped_key(rt, body)
            self.db.records.delete({"_id": ref})  # first: what the new record keeps (its id, key, number) is free
            if not into:
                self._check_id_free(rt, new_id, actor)
            follows = self._chosen_workflow(rt, {"resourceType": rtype, **body})
            pin = {**({"workflow": follows} if follows else {}),
                   **({"kept": before["meta"]["kept"]} if (before.get("meta") or {}).get("kept") else {})}  # the mark stays
            rec = self.records.update(rtype, new_id, body, **pin) if into else \
                self.records.create(rtype, body, key=kept, **pin)
            self._write_version(rt, rec, actor, None)

            def swap(v):
                if isinstance(v, str):
                    return new_ref if v == ref else v
                if isinstance(v, dict):
                    return {k: swap(x) for k, x in v.items()}
                if isinstance(v, list):
                    return [swap(x) for x in v]
                return v
            for row in self.db.links.find({"to_ref": ref}):
                ft, fid = row["from_ref"].split("/", 1)
                other = self.records.read(ft, fid)
                if not other or ft == old_type and fid == rid:
                    continue
                fixed = swap({k: v for k, v in other.items() if k != "meta"})
                if fixed != {k: v for k, v in other.items() if k != "meta"}:
                    ort = self.record_type_for_reading(ft)
                    upd = self.records.update(ft, fid, fixed)
                    if ort is not None:
                        self._write_version(ort, upd, actor, None)
            self._keys.pop(ref, None)  # the ref is gone: the new record has its key under its own
            self.db.links.delete({"from_ref": ref})
            self.db.titles.delete({"_id": ref})
            if repoint:
                self.repoint_work({ref: new_ref})
            keys = {"key": (rec.get("meta") or {}).get("key"), "from_key": key if key != kept else None}
            self.track.append(actor, "record.converted", new_ref,
                              data={"from": ref, "subject": self.subject_of(rec), "summary": self.title(rec),
                                    **{k: v for k, v in keys.items() if v}, **(track_extra or {})})
        return rec

    def kinds_for_change(self, member: dict, ref: str) -> list[dict]:
        """The kinds a person or agent may change the record to: the other concrete types of its family (not abstract,
        not made only by a workflow, ones the member may write), each with ``needs``, the required fields it adds
        that the record has no value for, and ``drops``, the record's fields it has no place for."""
        rtype, rid = ref.split("/", 1)
        before = self.records.read(rtype, rid)
        old = self.record_type_for_reading(rtype)
        if not before or old is None:
            raise NotFound(f"there is no {ref}")
        out = []
        for tid in self.concrete([self.root_of(old)]):
            rt = self.record_type(tid)
            if tid == rtype or rt is None or self.root_of(rt) != self.root_of(old) or not self.may_write(member, tid) \
                    or schema.made_only_by_workflow(rt):
                continue
            top = rt.top_keys()
            out.append({"id": tid, "label": rt.label,
                        "needs": [f["path"] for f in rt.fields if f.get("required") and "." not in f["path"]
                                  and before.get(f["path"]) in (None, "", [])],
                        "drops": sorted(k for k in before if k not in top and k not in ("id", "meta", "resourceType"))})
        return out

    def change_kind(self, member: dict, ref: str, rtype: str, data: dict | None = None, *,
                    comment: str | None = None) -> dict:
        """A person or an outside agent changes a record to another concrete type of its family (a story to a bug):
        it keeps its id, number, links and, where the new type's key is the same, its key (``convert_record``). The
        member needs the write grant on both types and reach to the record, and the record must be one they may edit
        (not sealed, not in a locked state). ``data``: values for the fields the new kind adds that are required; a
        required field left without a value refuses the change and nothing is changed. Fields the new kind has no
        place for leave the record and are kept in the track entry (``dropped``), as is ``comment``."""
        old_type, rid = ref.split("/", 1)
        old = self._type(old_type)
        new = self._creatable(rtype)  # refused: abstract, or not a type of this practice
        if old_type == rtype:
            raise Invalid(f"{ref} is {schema.a_an(schema.mid_sentence(new.label))} already")
        if self.root_of(old) != self.root_of(new):
            raise Invalid(f"{schema.a_an(schema.mid_sentence(old.label))} changes only to a kind of its own family: "
                          f"{new.label} is of another")
        if schema.made_only_by_workflow(new):
            raise Invalid(f"{schema.a_an(schema.mid_sentence(new.label))} is made only by a workflow")
        if member.get("kind") != "automation":
            self.require_writer(member, old, f"change {self.records_words(old_type)}")
            self.require_writer(member, new, f"write {self.records_words(rtype)}")
        with self.db:
            before = self.records.read(old_type, rid)
            if not before:
                raise NotFound(f"there is no {ref}")
            self._check_reach_before(member, old, ref, before)
            old = self.type_for(old, before)
            if old.lifecycle:
                st = schema.first(before, old.lifecycle["path"])
                if st in old.lifecycle.get("locked", []):
                    raise Invalid(f"{schema.a_an(schema.mid_sentence(old.label))} that is {st} is not edited, and "
                                  f"keeps its kind")
            top = new.top_keys()
            dropped = {k: v for k, v in before.items() if k not in top and k not in ("id", "meta", "resourceType")}
            body = {k: v for k, v in before.items() if k in top and k not in ("id", "meta", "resourceType")}
            body.update({k: v for k, v in (data or {}).items() if k not in ("resourceType", "id", "meta")})
            body = {k: v for k, v in body.items() if v is not None}
            return self.convert_record(member, ref, rtype, body, track_extra={
                "kind_change": True, **({"dropped": dropped} if dropped else {}),
                **({"comment": comment} if comment else {})})

    REPOINT = (("runs", {"status": "running"}),
               ("items", {"status": {"$in": ["open", "claimed", "held"]}}),
               ("outbox", {"status": {"$in": ["queued", "sending"]}}))

    def repoint_work(self, refs: dict[str, str]) -> int:
        """Work still under way that names a record by a ref in ``refs`` (a run's record and context, an item's
        output, a queued message) names its new ref instead: after a conversion, a run goes on with the new record
        rather than failing on one that is gone. Finished work keeps what it named, as the track does."""
        if not refs:
            return 0

        def swap(v):
            if isinstance(v, str):
                return refs.get(v, v)
            if isinstance(v, dict):
                return {k: swap(x) for k, x in v.items()}
            if isinstance(v, list):
                return [swap(x) for x in v]
            return v
        n = 0
        with self.db:
            for coll, flt in self.REPOINT:
                for row in self.db[coll].find(flt):
                    fixed = swap(row)
                    if fixed != row:
                        self.db[coll].replace(fixed)
                        n += 1
        return n

    # ------------------------------------------------------------------ modules
    def installed_modules(self) -> list[str]:
        """Module ids, in install order."""
        return list(self.db.get_setting("modules", []) or [])

    def _module_code_sha(self, mid: str) -> str | None:
        """The pack.py a policy owner installed or upgraded to last, from the signed track."""
        rows = self.track.trusted({"action": {"$in": ["module.installed", "module.upgraded"]},
                                   "subject": f"module:{mid}"}, sort=[("seq", DESC)], limit=1)
        return rows[0]["data"].get("pack_py_sha256", "") if rows else None

    def _load_installed_modules(self) -> None:
        """Load each installed module, only if its pack.py is the code that was signed in. A module that is missing
        or changed is left out (its definitions stay; its actions do not run) and named in ``module_problems``, for
        the modules page; the practice still starts."""
        for mid in self.installed_modules():
            self._load_one_module(mid)

    def _load_one_module(self, mid: str, pack: packmod.Pack | None = None) -> None:
        """Load one installed module into ``pack`` (the running practice by default; ``sync_modules`` passes a copy
        it puts in place when it is done). Only the files sealed by its newest install or upgrade run: pack.py by its
        hash, and every file (its definitions and any other code) by the digest a second policy owner reviewed."""
        pack = self.pack if pack is None else pack
        listed = next((i for i, x in enumerate(pack.modules) if x.id == mid), None)
        if listed is not None and pack.modules[listed].module is None and \
                not pack.modules[listed].module_sha256:
            return  # listed by the pack, read, and it has no code to run
        old = pack.modules[listed] if listed is not None else None
        try:
            sha = self._module_code_sha(mid)
            if sha is None:
                raise ValueError(f"the module {mid} has no signed install on the track: it is not run")
            m = packmod.load_module(mid, expect_sha256=sha, expect_digest=self._module_digest(mid) or None)
            if listed is not None:  # a module the pack lists was read without its code: run it now it is checked
                pack.modules[listed] = m
            try:
                packmod.add_module(pack, m)
            except Exception:
                if listed is not None:
                    pack.modules[listed] = old
                raise
        except Exception as exc:  # noqa: BLE001 - one broken module never stops the practice starting
            self.module_problems[mid] = str(exc)
            last = self.db.events.find_one({"action": "module.refused", "subject": f"module:{mid}"},
                                           sort=[("seq", DESC)])
            if not last or last["data"].get("problem") != str(exc):
                self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "module.refused",
                                  f"module:{mid}", data={"module": mid, "problem": str(exc)})

    def _load_installed_connectors(self) -> None:
        """Run each connector the overlay attaches, only if its files are the ones signed in at install: its pack.py by
        hash and every file by digest. One that was never installed, or changed on disk since, is left out (its
        definitions stay, its code does not run) and named in ``connector_problems``; the practice still starts."""
        if not self.pack.connectors:
            return
        have = set(self.db.get_setting("connectors", []) or [])
        for c in list(self.pack.connectors):
            try:
                if c.id not in have:
                    raise ValueError(f"the overlay attaches the connector {c.id}, but it was never installed")
                rows = self.track.trusted({"action": {"$in": list(self.CONNECTOR_EVENTS)}, "subject": f"connector:{c.id}"},
                                          sort=[("seq", DESC)], limit=1)
                if not rows:
                    raise ValueError(f"the connector {c.id} has no signed install on the track: it is not run")
                new = connectors.load_connector(c.dir, expect_sha256=rows[0]["data"].get("pack_py_sha256"),
                                                expect_digest=rows[0]["data"].get("digest") or None)
                self.pack.connectors[self.pack.connectors.index(c)] = new
                connectors.add_connector(self.pack, new)
            except Exception as exc:  # noqa: BLE001 - one broken connector never stops the practice starting
                self.connector_problems[c.id] = str(exc)
                if c.id not in have:  # not installed: not part of the practice
                    connectors.remove_connector(self.pack, c)
                last = self.db.events.find_one({"action": "connector.refused", "subject": f"connector:{c.id}"},
                                               sort=[("seq", DESC)])
                if not last or last["data"].get("problem") != str(exc):
                    self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "connector.refused",
                                      f"connector:{c.id}", data={"connector": c.id, "problem": str(exc)})

    MODULE_EVENTS = ("module.installed", "module.upgraded", "module.removed")

    def _module_event_seq(self, mid: str) -> int | None:
        """The newest sealed install, upgrade or removal of a module: what the loaded code must have come from."""
        rows = self.track.trusted({"action": {"$in": list(self.MODULE_EVENTS)}, "subject": f"module:{mid}"},
                                  sort=[("seq", DESC)], limit=1)
        return rows[0]["seq"] if rows else None

    def _modules_mark(self) -> tuple:
        """Two settings rows, read on every request: the installed modules and a mark every install, upgrade and
        removal changes (in whichever process it happens)."""
        return tuple(self.installed_modules()), self.db.get_setting("modules_rev")

    def _modules_changed(self) -> None:
        """Inside an install, upgrade or removal's transaction: other hubs on this database load the change."""
        self.db.set_setting("modules_rev", secrets.token_hex(8))

    def _modules_noted(self, *mids: str) -> None:
        """This process loaded (or took out) these modules as the track now says; with none, every installed one."""
        for mid in (mids or self.installed_modules()):
            if mid in self.installed_modules():
                self._module_seq[mid] = self._module_event_seq(mid)
            else:
                self._module_seq.pop(mid, None)
        if not mids:
            self._modules_seen = self._modules_mark()

    def sync_modules(self) -> bool:
        """Bring the running hub's modules in line with the database, when another process (``nova module
        install``, ``upgrade``, ``remove``) changed them: a removed module's code stops running, a new or upgraded
        one is loaded, and only if its pack.py is the code sealed into the track by its install or upgrade (whose
        review a second policy owner signed). Cheap when nothing changed: two settings rows. True if anything
        changed."""
        if not self.pack or not self._modules_live:
            return False
        mark = self._modules_mark()
        if mark == self._modules_seen:
            return False
        with self._modules_lock:
            mark = self._modules_mark()
            if mark == self._modules_seen:
                return False
            want = list(mark[0])
            changed = False
            # built off to the side and put in place with one assignment: a request in another thread reads the
            # old modules or the new ones, never a module half taken out
            new = packmod.forked(self.pack)
            for m in list(new.modules):
                if m.id not in want:
                    packmod.remove_module(new, m)
                    changed = True
            for mid in [x for x in self.module_problems if x not in want and x in self._module_seq]:
                self.module_problems.pop(mid, None)
            for mid in [x for x in self._module_seq if x not in want]:
                self._module_seq.pop(mid, None)
            for mid in want:
                seq = self._module_event_seq(mid)
                if mid in self._module_seq and self._module_seq[mid] == seq:
                    continue  # running the code its newest install or upgrade sealed (or refused that, already said)
                old = next((x for x in new.modules if x.id == mid), None)
                if old is not None:
                    packmod.remove_module(new, old)
                self.module_problems.pop(mid, None)
                self._load_one_module(mid, new)
                self._module_seq[mid] = seq
                changed = True
            self._modules_seen = mark
            if changed:
                self.pack = new
                self._defs_reset()
                self.track.append({"id": "hub", "kind": "automation", "name": "Nova"}, "modules.reloaded",
                                  "practice:main", data={"modules": [m.id for m in self.pack.modules],
                                                         "not_running": sorted(self.module_problems)})
            return changed

    def module_status(self, mid: str, *, sync: bool = True) -> dict:
        """One module's state as every page shows it: installed or not, running or not, and what to do."""
        if sync:
            self.sync_modules()
        installed = mid in self.installed_modules()
        running = any(m.id == mid for m in self.pack.modules) if self.pack else False
        problem = self.module_problems.get(mid)
        if installed and running and not problem:
            return {"state": "running", "installed": True, "running": True, "why": "", "next": ""}
        if installed:
            return {"state": "not_running", "installed": True, "running": False,
                    "why": problem or "its code is not loaded in this server",
                    "next": ("review and upgrade it on its modules page, or restart Nova after fixing the files"
                             if problem else "restart Nova to load it")}
        return {"state": "available", "installed": False, "running": False, "why": "", "next": ""}

    def outside(self, service_id: str, *, base: str, read_env: str | None = None, write_env: str | None = None,
                public: bool = False, actor=None):
        """A credentialed client for the outside service ``service_id`` (``nova.outside.Service``: ``get`` and ``post``
        of JSON under ``base``, the bearer the value of the environment variable NAMED by ``read_env`` or
        ``write_env``), each call on the track as ``outside.called``. ``public=True`` is a keyless, read only client for
        a public JSON service (a statistics API, say): no variable is named, a GET carries no Authorization header and
        a POST is refused. For reviewed module code (ACTIONS, TICKS,
        PROVIDERS) only: an agent that only answers (a web agent, a document agent) is refused, and nothing in a chat,
        the web agent's tools or MCP calls it. ``actor`` (a member row or an automation actor) is who the track names;
        the hub's own automation when not given."""
        from .outside import Service
        actor = actor or {"id": "hub", "kind": "automation", "name": "Nova", "status": "active"}
        if actor.get("kind") == "agent" and (self.is_web_agent(actor) or self.is_document_agent(actor)):
            raise Denied("an agent that only answers does not call an outside service")
        return _OutsideCalls(self, str(service_id), Service(base, read_env, write_env, public=public), actor)

    def module_version(self, mid: str) -> str | None:
        """The version of a module installed here: as loaded, else as its last install or upgrade signed it."""
        m = next((x for x in (self.pack.modules if self.pack else []) if x.id == mid), None)
        if m is not None:
            return m.version
        rows = self.track.trusted({"action": {"$in": ["module.installed", "module.upgraded"]},
                                   "subject": f"module:{mid}"}, sort=[("seq", DESC)], limit=1)
        return str(rows[0]["data"].get("version")) if rows and rows[0]["data"].get("version") is not None else None

    def _check_builds_on(self, m: packmod.Pack, verb: str) -> None:
        """What a module builds on is installed here at the version it needs (``requires = ["inventory>=6"]``)."""
        old = packmod.too_old(m, {r: self.module_version(r) for r in m.requires_version if r in self.installed_modules()})
        if old:
            raise Invalid(f"the {m.id} module builds on {', '.join(old)}: upgrade "
                          f"{'it' if len(old) == 1 else 'them'} first, then {verb} {m.id}")

    def _waiting_from(self, mid: str) -> list[str]:
        """What an upgrade of module ``mid`` proposed and no policy owner has approved or declined yet, as ``kind id``."""
        mark = "^" + re.escape(f"The {mid} module ") + r"\d"
        return sorted(f"{kind} {row[col]}" for kind, (table, col) in self.KINDS.items()
                      for row in self.db[table].find({"status": "proposed", "note": {"$regex": mark}}))

    def _check_upgrade_keeps(self, m: packmod.Pack, plan: dict) -> None:
        """An upgrade that drops a record type still holding records, or a workflow with work under way, is refused:
        an upgrade retires what the new version no longer ships, and records of a retired type, or runs of a
        retired workflow, would be stranded. Removing the module and installing it again keeps them readable. A
        workflow the new version names as one it ``replaces`` (``[module] replaces``: it does that work another way,
        and its ``UPGRADES`` carry the records on) is no reason to refuse: its runs are stopped, with the reason, as
        the upgrade retires it (``upgrade_module``)."""
        problems = []
        running = None
        for label in plan["removed"]:
            kind, did = label.split(" ", 1)
            if kind == "type" and did in m.replaces_types.values():
                continue  # renamed: its records become the new type's (``replaces_types``)
            if kind == "type" and self.records.search(did, limit=1):
                problems.append(f"it no longer has the record type {did}, and there are {did} records")
            elif kind == "workflow" and did not in (m.practice.get("replaces") or []):
                if running is None:
                    running = [r for r in self.engine.runs(status="running", limit=10000) if not r.get("resting")]
                n = sum(1 for r in running if r["workflow_id"] == did)
                if n:
                    problems.append(f"it no longer has the workflow {did}, and {n} of its runs are under way")
        for new, old in m.replaces_types.items():  # a rename takes the records of its own old type, nobody else's
            owner = self._owner_of("type", old)
            if owner not in (None, m.id):
                problems.append(f"it renames {old} to {new}, and {old} belongs to {owner or 'the practice'}")
            elif self.records.search(new, limit=1):
                problems.append(f"it renames {old} to {new}, and there are {new} records already: a type's records "
                                f"are kept under one id")
        users = [f"{x} (needs {m.id} {want} or later)" for x in self.installed_modules() if x != m.id
                 for want in [self._requires_version(x).get(m.id)]
                 if want and packmod.version_key(m.version) < packmod.version_key(want)]
        problems += [f"{u} builds on it" for u in users]
        if problems:
            raise Invalid(f"the {m.id} module {m.version} cannot be put in place over this one: remove the module "
                          f"(its records stay readable) and install it again, after finishing the work under way",
                          problems)

    def _requires_version(self, mid: str) -> dict:
        m = next((x for x in (self.pack.modules if self.pack else []) if x.id == mid), None)
        if m is None:
            try:
                m = packmod.load_module(mid, run_code=False)
            except (FileNotFoundError, ValueError):
                return {}
        return dict(m.requires_version)

    def module_requires(self, mid: str) -> list[str]:
        """What a module builds on, from its module.toml: the loaded one, else as it is on disk."""
        m = next((x for x in (self.pack.modules + self.pack.connectors if self.pack else []) if x.id == mid), None)
        if m is None:
            try:
                m = packmod.load_module(mid, run_code=False)
            except (FileNotFoundError, ValueError):
                return []
        return list(m.requires)

    def wake_agents(self) -> None:
        """New work: an agent loop running in this process (``serve --agents``) picks it up now, not at its next
        poll. Agents still take only what ``Engine.eligibility`` allows."""
        self.agents_wanted.set()

    # Whether block automations are queued for a worker (``Engine.jobs``) or run where they become ready. Set by
    # whatever starts workers in this process (``cli.start_job_loop``, for ``nova serve``); a command or a
    # test has none, and runs them in place.
    jobs_async = False

    def wake_jobs(self) -> None:
        """A job is in the queue: a worker in this process takes it now, not at its next look."""
        self.jobs_wanted.set()

    # ------------------------------------------------------------------ setup
    def _subjects(self) -> None:
        """Wire the pack to this hub: its checks see the practice's current skills and types, and the record store
        learns what each record is about from the practice's record types."""
        if self.pack:
            self.pack.skills_fn = self.skills_now
            self.pack.types_fn = self.type_ids
        if hasattr(self.records, "subject_fn"):
            self.records.subject_fn = self.subject_of
        if hasattr(self.records, "parts_fn"):
            self.records.parts_fn = self._search_parts
        if hasattr(self.records, "key_fn"):
            self.records.key_fn = self._type_key
        if hasattr(self.records, "number_fn"):
            self.records.number_fn = self._numbered
        if hasattr(self.records, "scope_fn"):
            self.records.scope_fn = self._scope_columns
        self._indexed_types: dict[str, str] = {}
        self._keys: dict[str, str] = {}  # record ref -> its key, once read: only a type's own, which never changes

    def _type_key(self, rtype: str, rec: dict | None = None) -> str | None:
        """The key of a type's records (T1), for the record store to number them by: the type's own, or for a type
        keyed from a record (``key = { from = ... }``) the code of the record ``rec`` points at (WEB). None: the type
        keys none, or ``rec`` points at no record that has a code."""
        rt = self.record_type_for_reading(rtype)
        if rt is None:
            return None
        return (self.scope_code(rt, rec) if rec else None) if rt.key_from else rt.key

    def scope_code(self, rt: schema.RecordType, rec: dict) -> str | None:
        """The code of the record a type keyed from one (``key = { from = "client.code" }``) points at, as ``rec``
        names it: what starts its key. None: it points at no record, or the record holds no code. A type keyed from its
        owner (``key = { from = "owner" }``) takes the code of the nearest owner up the chain that has one: the root's."""
        if rt.key_from.get("owner"):
            found = self.owner_scope(rec, rt.key_from.get("code"), rt)
            if found is None:
                return None
            _, scope, srt = found
            code = schema.first(scope, (srt.field(rt.key_from["code"]) if rt.key_from.get("code") else srt.code_field)["path"])
            return code if isinstance(code, str) and code else None
        ref = self.resolve_ref(schema.ref_of(schema.first(rec, rt.key_from["path"])))
        scope = self.records.read(*ref.split("/", 1)) if ref else None
        srt = self.record_type_for_reading(ref.split("/", 1)[0]) if ref else None
        field = srt.code_field if srt is not None else None
        code = schema.first(scope, field["path"]) if scope and field else None
        return code if isinstance(code, str) and code else None

    def _scoped_key(self, rt: schema.RecordType, rec: dict) -> None:
        """A record of a type keyed from a record is refused when the one it points at holds no code to key it by."""
        if rt.key_from and not self.scope_code(rt, rec):
            f = rt.field(rt.key_from["field"])
            raise Invalid(f"{f['label']} has no code yet, so {schema.a_an(schema.mid_sentence(rt.label))} cannot be keyed by it: give it one "
                          f"first", [f"{f['label']}: it has no code to key {schema.a_an(schema.mid_sentence(rt.label))} by"])

    def _number_of(self, rtype: str, rec: dict) -> str | None:
        """A record's own number ([number]: INV-2026-0012), or None: its type numbers none, or it has none yet."""
        rt = self.record_type_for_reading(rtype)
        n = (rt.number if rt is not None else None) or {}
        v = schema.first(rec, n["path"]) if n else None
        return v if isinstance(v, str) and v else None

    def _numbered(self, rtype: str, rec: dict) -> tuple[str, str] | None:
        """A record's own number and the series it is in: the type that numbers (``[number]`` is fixed, so it is the
        top of the record's chain; the types under it number in its series), and for a scoped series the record that
        scopes it (``Account|Book/7f3a``). A number is unique within its series."""
        v = self._number_of(rtype, rec)
        if not v:
            return None
        rt = self.record_type_for_reading(rtype)
        scope = self._number_scope(rt, rec)
        return v, self.root_of(rt) + (f"|{scope}" if scope else "")

    def _number_scope(self, rt, rec: dict | None) -> str | None:
        """The record whose series a record of a scoped type (``[number] scope``) is numbered in, as ``Type/id`` of
        its own type, so the forms naming it by a type above it share one series. None: the type is not scoped, or
        the record names none."""
        n = (rt.number if rt is not None else None) or {}
        ref = schema.ref_of(schema.first(rec, n["scope_path"])) if n.get("scope") and rec else None
        return (self.resolve_ref(ref) or ref) if ref else None

    def _keys_ready(self) -> None:
        """Records made before records had keys are given theirs, once, oldest first; numbered records kept before
        numbers were kept with their series are given theirs."""
        if hasattr(self.records, "give_keys") and not self.db.get_setting("records_keyed"):
            with self.db:
                self.records.give_keys()
                self.db.set_setting("records_keyed", 1)
        if hasattr(self.records, "give_series") and not self.db.get_setting("records_series"):
            with self.db:
                self.records.give_series()
                self.db.set_setting("records_series", 1)

    def _scopes_ready(self) -> None:
        """Every row of a scoped type has its scope columns before anyone is served from them. A list is filtered on
        the ``scope`` column (``Reach.filter``), and a row that lacks it reads as open, so a type put in force by any
        way that does not go through ``approve`` (a module installed or upgraded, a pack upgrade, a start after the
        types changed under a stopped hub) must have its rows given theirs first: ``give_scopes``, in the caller's
        transaction. The plan the columns were last written for is kept (``records_scoped``), so this is one setting
        read when nothing changed."""
        if not hasattr(self.records, "give_scopes"):
            return
        stamp = reachmod.plan_stamp(self)
        if (self.db.get_setting("records_scoped") or "") == stamp:
            return
        with self.db:
            self.records.give_scopes()
            self.db.set_setting("records_scoped", stamp)

    def resolve_ref(self, ref: str | None) -> str | None:
        """The record a reference names, as ``Type/id`` of its own type: one naming a type above it (``Party/7f3a``
        for a person) finds the record of that id in the type's family. None: there is none."""
        if not isinstance(ref, str) or "/" not in ref:
            return None
        t, rid = ref.split("/", 1)
        for k in (t, *(x for x in self.family(t) if x != t)):
            if self.records.read(k, rid) is not None:
                return f"{k}/{rid}"
        return None

    @property
    def following(self):
        """Who follows which record, and the notices that tell them (``nova/following.py``)."""
        from .following import following_of
        return following_of(self)

    def key_of(self, ref: str | None) -> str | None:
        """A record's key (T1-12): its type's key and its number among that type's records. None: there is no such
        record, or its store keeps no keys."""
        if not ref:
            return None
        key = self._keys.get(ref)
        if key is None:
            row = self.db.records.find_one({"_id": ref}, fields=["key"])
            key = (row or {}).get("key")
            rt = self.record_type_for_reading(ref.split("/", 1)[0]) if key else None
            if key and rt is not None and not rt.key_from:  # a key from a record changes when it moves to another
                if len(self._keys) > 50000:
                    self._keys.clear()
                self._keys[ref] = key
        return key

    def practice_code(self) -> str:
        """The practice's short code: its mark, and the start of the key of work on no record (HFM-12). A policy owner
        may set it on the practice settings page; else the initials of its name."""
        p = self.practice
        return p.get("code") or initials(p.get("name", ""))

    def item_key(self, iid: str) -> str:
        """A work item's key: the key of the record it is about (T1-12, the same for every piece of work on that
        return), or, for work on no record, the practice's code and the item's number (HFM-12)."""
        row = self.db.items.find_one({"_id": iid}, fields=["n", "run_id"])
        if not row:
            return f"{self.practice_code()}-?"
        run = self.db.runs.find_one({"_id": row["run_id"]}, fields=["record"]) if row.get("run_id") else None
        return self.key_of((run or {}).get("record")) or f"{self.practice_code()}-{row['n']}"

    def type_keys(self) -> dict[str, str]:
        """Every key a type has or had: {key: the type's label}. A key once given to a type's records is that type's
        for good, even once the type is retired."""
        out = {k: "" for k in (str(i)[4:] for i in self.db.counters.distinct("_id") if str(i).startswith("key:"))}
        for rt in self.record_types().values():
            if rt.key:  # none: its keys are its scope records' codes, which are claimed with them
                out[rt.key] = rt.label
        return out

    def find_key(self, member: dict | None, text: str, *, reach=None) -> dict | None:
        """What a key names, for a member who may see it: ``{"key", "ref"}`` for a record (T1-12, in any case, with
        or without spaces around it; the key a record had before it was converted into another type, or moved to
        another scope that keys it otherwise, finds the record it became), ``{"key", "ref", "number"}`` for a record by its own number (``[number]``: INV-2026-0012),
        ``{"key", "item"}`` for work on no record by the practice's code and its number (HFM-40). None: the text names
        nothing, or the member may not see what it names (told no more than that nothing has it: a record out of their
        reach under scopes is answered exactly as a key nothing has). ``member`` None: the hub's own lookup, unchecked.
        ``reach``: the member's reach, when the caller looks up several."""
        m = KEY_TEXT.fullmatch(text or "")
        reach = reach if reach is not None or member is None else self.reach(member)
        if m:
            asked = key = f"{m.group(1).upper()}-{int(m.group(2))}"
            seen = set()
            while key not in seen and len(seen) < 64:  # converted or moved, and again: each names the key it gave
                seen.add(key)
                row = self.db.records.find_one({"key": key}, fields=["_id"])
                if row:
                    if not self._may_find(member, row["_id"].split("/", 1)[0], ref=row["_id"], reach=reach):
                        return None
                    return {"key": key, "ref": row["_id"], **({"was": asked} if key != asked else {})}
                ev = self.db.events.find_one({"action": {"$in": ["record.converted", "record.rekeyed"]},
                                              "data.from_key": key}, sort=[("seq", -1)])
                if not ev or not (ev.get("data") or {}).get("key"):
                    break
                key = ev["data"]["key"]
        number = (text or "").strip()
        if 0 < len(number) <= 60 and schema.NUMBER_TEXT.fullmatch(number) and any(c.isdigit() for c in number):
            for row in self.db.records.find({"number": {"$in": sorted({number, number.upper()})}},
                                            sort=[("type", ASC)], limit=10, fields=["_id", "key", "number"]):
                rtype = row["_id"].split("/", 1)[0]
                rt = self.record_type_for_reading(rtype)
                # a scoped type's number names one record only within its scope: its key finds it, not that
                if rt is not None and rt.number and not rt.number.get("scope") \
                        and self._may_find(member, rtype, rt.field(rt.number["field"]), ref=row["_id"], reach=reach):
                    return {"key": row.get("key") or row["number"], "ref": row["_id"], "number": row["number"]}
            got = self._find_identifier(member, number, reach=reach)
            if got:
                return got
        if not m or m.group(1).upper() != self.practice_code():
            return None
        item = self.db.items.find_one({"n": int(m.group(2))})
        run = self.db.runs.find_one({"_id": item["run_id"]}) if item and item.get("run_id") else None
        if not item or not run or run.get("record"):  # work on a record goes by the record's key, not this one
            return None
        if member is not None and not visibility.may_see_item(self, member, item, run):
            return None
        return {"key": asked, "item": item["id"]}

    def _find_identifier(self, member: dict | None, text: str, *, reach=None) -> dict | None:
        """``{"key", "ref", "identifier"}`` for the record a field marked ``identifier`` names (a document's number,
        SOP-014, in any case): of several (a number used again once its document was withdrawn), the one changed last
        that the member may find. None: no such record they may find."""
        fields = [(rt.id, f) for rt in self.record_types().values() for f in rt.fields if f.get("identifier")]
        if not fields:
            return None
        said = sorted({text, text.upper()})
        rows = self.db.records.find({"$or": [{"type": t, f"data.{f['path']}": {"$in": said}} for t, f in fields]},
                                    sort=[("updated_at", -1)], limit=20,
                                    fields=["_id", "key", "type", *sorted({f"data.{f['path']}" for _, f in fields})])
        for row in rows:
            for t, f in fields:
                v = schema.first(row.get("data") or {}, f["path"])
                if t == row.get("type") and v in said and self._may_find(member, t, f, ref=row["_id"], reach=reach):
                    return {"key": row.get("key") or v, "ref": row["_id"], "identifier": v}
        return None

    def names_starting(self, member: dict | None, text: str, limit: int = 10) -> list[dict]:
        """The records named by a key, an own number or an identifier that starts with ``text`` (SOP-11 for SOP-110,
        WI-2 for WI-210; in any case), for a member who may be told what each names: ``[{"name", "key", "ref"}]``, the
        shortest name first, then in their order (WI-21 before WI-210, SOP-110 before SOP-115), at most ``limit``. Each
        is what :meth:`find_key` makes of that name, so it names the record ``[[name]]`` links, and only what that would
        tell the member. Words (no digit or hyphen in them, or a space) start no name here: they are searched for."""
        said = (text or "").strip()
        if not (0 < len(said) <= 60 and schema.NUMBER_TEXT.fullmatch(said) and re.search(r"[0-9-]", said)):
            return []
        start = re.escape(said)
        types = self.record_types()
        reach = self.reach(member) if member is not None else None
        keyed = sorted(t for t in types if self._may_find(member, t))
        numbered = sorted(t for t, rt in types.items() if rt.number and not rt.number.get("scope")
                          and self._may_find(member, t, rt.field(rt.number["field"])))
        named = [(t, f) for t, rt in types.items() for f in rt.fields
                 if f.get("identifier") and "*" not in f["path"] and self._may_find(member, t, f)]
        names: set[str] = set()
        frag = reach.filter(None) if reach is not None else None  # only the names of records they may reach

        def shortest(flt: dict, field: str) -> None:  # the first ``limit`` by length, then as written
            n = f"${field}"
            flt = {"$and": [flt, frag]} if frag else flt
            names.update(r["n"] for r in self.db.records.aggregate([
                {"$match": flt},
                {"$project": {"n": n, "len": {"$cond": [{"$eq": [{"$type": n}, "string"]}, {"$strLenCP": n}, 999]}}},
                {"$sort": {"len": 1, "n": 1}}, {"$limit": limit}]) if isinstance(r.get("n"), str))
        if keyed:  # a key is written in capitals (T1-12): its index finds those that start so
            shortest({"key": {"$regex": "^" + re.escape(said.upper())}, "type": {"$in": keyed}}, "key")
        if numbered:
            shortest({"number": {"$regex": "^" + start, "$options": "i"}, "type": {"$in": numbered}}, "number")
        for t, f in named:  # as find_key reads it: the field's first value
            shortest({"type": t, f"data.{f['path']}": {"$regex": "^" + start, "$options": "i"}}, f"data.{f['path']}")
        out, refs = [], set()
        for name in sorted(names, key=lambda n: (len(n), n.upper(), n)):
            got = self.find_key(member, name, reach=reach)
            if got and got.get("ref") and got["ref"] not in refs:
                refs.add(got["ref"])
                out.append({"name": name, "key": got["key"], "ref": got["ref"]})
                if len(out) >= limit:
                    break
        return out

    def names_of(self, rt: schema.RecordType, rec: dict) -> list[str]:
        """What people name a record by, besides its title: its key (T1-12), its own number (``[number]``) and its
        identifier fields' values (a document's number). ``[[...]]`` with any of them links it."""
        out = [(rec.get("meta") or {}).get("key")]
        nf = rt.field(rt.number["field"]) if rt.number else None
        if nf:
            out.append(schema.first(rec, nf["path"]))
        out += [v for f in rt.fields if f.get("identifier") for v in schema.get(rec, f["path"])]
        return [str(v).strip() for v in out if isinstance(v, str) and v.strip()]

    def _may_find(self, member: dict | None, rtype: str, field: dict | None = None, *, ref: str | None = None,
                  reach=None) -> bool:
        """Whether a member may be told which record a key or a number names: they read records of its type (and the
        field the number is in, when that has a class of its own) and, of the record ``ref`` a lookup found, it is in
        their reach under scopes (without ``ref``: of the type's records at large, as a name's start asks)."""
        if member is None:
            return True
        if not self.can(member, "reader", f"data_class:{self.class_of(rtype)}"):
            return False
        if ref is not None and (reach if reach is not None else self.reach(member)).keeps_from(ref):
            return False
        return not (field or {}).get("data_class") or self.can(member, "reader", f"data_class:{field['data_class']}")

    SEARCH_INDEX = "w1"  # bump when the words a record is found by are built differently: every record is redone

    def _search_stamp(self, rt) -> str:
        """What a record's search words were built from: the index's version and its type's classed fields."""
        import hashlib
        classed = sorted((f["path"], f["data_class"]) for f in (rt.classed_fields if rt is not None else []))
        return self.SEARCH_INDEX + ":" + (hashlib.sha1(json.dumps(classed, default=decimals.jsonable).encode()).hexdigest()[:12] if classed else "")

    def _search_parts(self, rec: dict):
        """A record as each reader sees it, for its search words (``LocalRecordStore.parts_fn``)."""
        rt = self.record_type_for_reading(rec.get("resourceType") or "")
        classed = rt.classed_fields if rt is not None else []
        if not classed:
            return [], self._search_stamp(rt)
        parts = [("_", visibility.strip(rec, classed))]
        for dc in sorted({f["data_class"] for f in classed}):
            parts.append((dc, visibility.strip(rec, [f for f in classed if f["data_class"] != dc])))
        return parts, self._search_stamp(rt)

    def _search_ready(self, types) -> None:
        """Before a search: the records of these types are indexed by their type as it is now (a type whose fields'
        classes changed since has its records' words rewritten, once)."""
        if not hasattr(self.records, "reindex"):
            return
        for t in types:
            stamp = self._search_stamp(self.record_type_for_reading(t))
            if self._indexed_types.get(t) != stamp:
                self.records.reindex(t, stamp)
                self._indexed_types[t] = stamp

    def install(self, pack_name: str, *, demo: bool = False) -> None:
        """Install a practice pack into an empty hub: roles, data classes, grants, members, and the first version of
        every definition (record types, views, skills, blocks, workflows), its own and its modules'."""
        if self.db.get_setting("pack"):
            raise HubError("this database already has a practice installed")
        self.pack = packmod.load(pack_name)
        self._defs_reset()
        self._subjects()
        p = self.pack
        installer = {"id": f"pack:{p.id}", "kind": "installer"}
        with self.db:
            self.db.set_setting("pack", str(p.dir))
            self.db.set_setting("practice", p.practice)
            self.db.set_setting("pack_config", self._pack_config(p))
            root = self.track.append(installer, "practice.installed", f"practice:{p.practice['id']}",
                                     data={"pack": p.id, "name": p.practice.get("name"), "version": p.version,
                                           "pack_py_sha256": p.module_sha256, "digest": p.digest,
                                           "unread": web_access.unread_list(p),
                                           "modules": [m.id for m in p.modules], **({"demo": True} if demo else {})})
            self.db.set_setting("modules", [m.id for m in p.modules])  # installed with the practice: they are its
            self.db.set_setting("connectors", [c.id for c in p.connectors])  # attached by the overlay, from outside
            # a practice that starts on this version has nothing an older one left: its upgrades are done
            self.db.set_setting("pack_upgrades_done", list(p.upgrades))
            # the load order: the modules, each after the ones it builds on (``requires``), then the connectors the
            # overlay attaches, then the practice (the base organization with its overlay) last, so it may replace a
            # module's definition by id
            ordered = self._after_what_they_build_on(p.modules)
            mroots, croots = {}, {}
            for m in ordered:
                mroot = mroots[m.id] = self.track.append(installer, "module.installed", f"module:{m.id}", cause=root,
                                          data={"module": m.id, "version": m.version,
                                                "pack_py_sha256": m.module_sha256, "digest": m.digest,
                                                "unread": web_access.unread_list(m)})
                self._install_part(installer, m, m.id, mroot)
            for c in p.connectors:  # a connector's files are digested as a module's are: they run only as reviewed
                croot = croots[c.id] = self.track.append(installer, "connector.installed", f"connector:{c.id}",
                                                         cause=root, data={"connector": c.id, "version": c.version,
                                                                           "pack_py_sha256": c.module_sha256,
                                                                           "digest": c.digest,
                                                                           "unread": web_access.unread_list(c)})
                self._install_part(installer, c, c.id, croot)
            self._install_part(installer, p, "", root)
            for m in sorted(p.members, key=lambda m: m.get("kind", "person") != "person"):
                self._create_member(installer, m, cause=root)
                if m.get("owner"):
                    self.authz.write([("practice:main", "owner", member_ref(m["id"]))])
            # every part's types first: a part's type may extend another's, and each is checked with all in
            self._install_types(installer, [*((m, m.id) for m in ordered), *((c, c.id) for c in p.connectors),
                                            (p, "")], root)
            for m in ordered:
                self._install_definitions(installer, m, m.id, root, types=False)
            for c in p.connectors:  # after the modules they work on
                self._install_definitions(installer, c, c.id, root, types=False)
            self._install_definitions(installer, p, "", root, types=False)
            # what the modules add to types, views and workflows they do not own, as ``install_module`` puts it in for
            # one installed alone: after every part's own definitions (what each adds to is then in), each module after
            # the ones it builds on, under its own install event
            self._defs_reset()
            for m in ordered:
                self._install_extensions(installer, m, mroots[m.id])
            for c in p.connectors:
                self._install_extensions(installer, c, croots[c.id])
            self._defs_reset()
            self._modules_changed()
        self._modules_noted()
        if demo and p.module is not None and hasattr(p.module, "demo"):
            p.module.demo(self)
        # a practice whose demo makes the records of modules it runs says so (``DEMO_REPLACES`` in its pack.py): their
        # own demos, written for any practice, are not run beside it
        # (an overlay's scripts/demo.py says so too, and runs last: ``nova/overlay_scripts.py``)
        replaced = set(getattr(p.module, "DEMO_REPLACES", ()) or ()) | overlay_scripts.demo_replaces(p)
        for m in p.modules:
            if demo and m.id not in replaced and m.module is not None and hasattr(m.module, "demo"):
                m.module.demo(self)
        for c in p.connectors:
            if demo and c.module is not None and hasattr(c.module, "demo"):
                c.module.demo(self)
        if demo:
            overlay_scripts.run_demo(p, self)

    def as_of(self, days_ago: int, at: str = "09:00"):
        """For a demo's setup: within ``with hub.as_of(12, "14:30"):`` the clock reads that time on the day ``days_ago``
        days before today (the practice's own day and clock), so what is written there has the history a practice
        that had used it for a while would. It goes on from there; the track chains and verifies as ever."""
        from datetime import datetime, time, timedelta, timezone
        hour, minute = (int(x) for x in at.split(":"))
        zone, real = self.engine.zone(), datetime.now(timezone.utc)   # the real clock, though one is set back already
        day = real.astimezone(zone).date() - timedelta(days=days_ago)
        return clock.back_dated(min(clock.utc(datetime.combine(day, time(hour, minute)), zone), real))

    def is_demo(self) -> bool:
        """Whether this hub was set up as a demo (``init --demo``), as its signed track says. A hub set up for use
        never is, and nothing makes it one later."""
        rows = self.track.trusted({"action": "practice.installed"}, limit=1)
        return bool(rows) and rows[0]["data"].get("demo") is True

    def approve_module_code(self, actor: dict, name: str) -> dict:
        """A policy owner signs that they reviewed a module as it is on disk: its code (pack.py runs in the hub, with
        the hub's powers) and its definitions, by one hash over every file. A module is installed or upgraded only by
        a second policy owner, after this review: no one person brings code or definitions into force alone."""
        if actor.get("kind") != "person":
            raise Denied("module code is reviewed by a person, never an agent")
        self.require(actor, "policy_owner", "practice:main", "review module code")
        if not wfmod.ID.fullmatch(name or ""):
            raise Invalid("name a module in the modules directory (letters, digits and dashes), not a path")
        try:
            m = packmod.load_module(name, run_code=False)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        with self.db:
            data = {"module": m.id, "version": m.version, "digest": m.digest, "pack_py_sha256": m.module_sha256}
            seq = self.track.append(actor, "module.code_approved", f"module:{m.id}", data=data,
                                    signed={**data, "meaning": f"I have reviewed the {m.practice.get('name', m.id)} "
                                                               f"module, version {m.version}: its code and its "
                                                               f"definitions"})
            if m.digest != self._module_digest(m.id):
                name = m.practice.get("name", m.id)
                self._tell_approvers(actor, seq, set(self.module_code_reviewers(m.id, m.digest)),
                                     f"The {name} module waits for a second policy owner",
                                     f"{actor.get('name') or actor['id']} reviewed the {name} module, version "
                                     f"{m.version}. A policy owner who did not review it puts it into force (or "
                                     f"leaves it) on its page under Modules.", f"/modules/{m.id}", waits=f"module:{m.id}")
        return {"module": m.id, "version": m.version, "digest": m.digest}

    # ------------------------------------------------------------------ connectors
    # What the overlay attaches from outside (``nova/connectors.py``). Installed with the practice; its files then run
    # only as signed in. A change on disk is reviewed by one policy owner and put into force by another, as a module's
    # is (``nova overlay status|review|upgrade`` do it for the overlay and each connector it attaches).
    CONNECTOR_EVENTS = ("connector.installed", "connector.upgraded")

    def _connector_in_force(self, cid: str) -> dict:
        """What the newest sealed install or upgrade of a connector signed: version, digest, pack_py_sha256."""
        rows = self.track.trusted({"action": {"$in": list(self.CONNECTOR_EVENTS)}, "subject": f"connector:{cid}"},
                                  sort=[("seq", DESC)], limit=1)
        return dict(rows[0]["data"]) if rows else {}

    def connector_code_reviewers(self, cid: str, digest: str) -> list[str]:
        rows = self.track.trusted({"action": "connector.code_approved", "subject": f"connector:{cid}",
                                   "data.digest": digest})
        return sorted({r["actor"] for r in rows})

    def _never_installed(self) -> list[str]:
        """The connectors the overlay names that were never installed here (they are left out until one is)."""
        have = set(self.db.get_setting("connectors", []) or [])
        return [cid for cid in self.connector_problems if cid not in have]

    def connector_status(self) -> list[dict]:
        """For ``nova overlay status``: each connector the overlay attaches, as it is on disk against what was put into
        force (version, digests, whether it changed, whether it runs, who reviewed the files on disk)."""
        out = []
        for cid in sorted(self._never_installed()):  # named by the overlay, nobody put it into force yet
            try:
                disk = connectors.load_connector(cid, run_code=False)
            except (FileNotFoundError, ValueError) as exc:
                out.append({"id": cid, "problem": str(exc), "changed": True, "running": False, "reviewed_by": [],
                            "installed": False})
                continue
            out.append({"id": cid, "version": disk.version, "digest": disk.digest, "in_force": None, "changed": True,
                        "running": False, "installed": False, "problem": self.connector_problems.get(cid),
                        "reviewed_by": self.connector_code_reviewers(cid, disk.digest)})
        for c in list(self.pack.connectors if self.pack else []):
            force = self._connector_in_force(c.id)
            try:
                disk = connectors.load_connector(c.dir, run_code=False)
            except (FileNotFoundError, ValueError) as exc:
                out.append({"id": c.id, "problem": str(exc), "changed": True, "running": False, "reviewed_by": []})
                continue
            out.append({"id": c.id, "version": disk.version, "in_force_version": force.get("version"),
                        "digest": disk.digest, "in_force": force.get("digest"),
                        "changed": disk.digest != force.get("digest"),
                        "running": c.id not in self.connector_problems,
                        "problem": self.connector_problems.get(c.id),
                        "reviewed_by": self.connector_code_reviewers(c.id, disk.digest)})
        return out

    def approve_connector_code(self, actor: dict, cid: str) -> dict:
        """A policy owner signs that they reviewed a connector as it is on disk: its code and its definitions, by one
        hash over every file. It is put into force only by a second policy owner."""
        if actor.get("kind") != "person":
            raise Denied("connector code is reviewed by a person, never an agent")
        self.require(actor, "policy_owner", "practice:main", "review connector code")
        c = next((x for x in (self.pack.connectors if self.pack else []) if x.id == cid), None)
        if c is None and cid not in self._never_installed():
            raise Invalid(f"the overlay does not attach a connector {cid}")
        try:
            disk = connectors.load_connector(c.dir if c is not None else cid, run_code=False)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        data = {"connector": disk.id, "version": disk.version, "digest": disk.digest,
                "pack_py_sha256": disk.module_sha256}
        with self.db:
            self.track.append(actor, "connector.code_approved", f"connector:{disk.id}", data=data,
                              signed={**data, "meaning": f"I have reviewed the {disk.practice.get('name', disk.id)} "
                                                         f"connector, version {disk.version}: its code and its "
                                                         f"definitions"})
        return data

    def install_connector(self, actor: dict, cid: str) -> dict:
        """Put a connector the overlay names, and nobody installed here, into force: another policy owner must have
        reviewed exactly its files, and the modules it needs must be installed. Its definitions arrive active, signed
        by the person installing it, as with the practice."""
        if actor.get("kind") != "person":
            raise Denied("a connector is installed by a person")
        self.require(actor, "policy_owner", "practice:main", "install connectors")
        if cid not in self._never_installed():
            raise Invalid(f"the overlay names no connector {cid} that is waiting to be installed")
        try:
            read = connectors.load_connector(cid, run_code=False)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        absent = [r for r in read.requires if r not in self.installed_modules()]
        if absent:
            raise Invalid(f"the {cid} connector needs {', '.join(absent)}: install "
                          f"{'it' if len(absent) == 1 else 'them'} first")
        if not [r for r in self.connector_code_reviewers(cid, read.digest) if r != actor["id"]]:
            raise Denied(f"the {cid} connector as it is on disk has not been reviewed by another policy owner: one "
                         f"of them reviews it first (nova overlay review)")
        try:
            new = connectors.load_connector(cid, expect_sha256=read.module_sha256, expect_digest=read.digest)
            connectors.add_connector(self.pack, new)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        try:
            with self.db:
                self.db.set_setting("connectors", [*(self.db.get_setting("connectors", []) or []), cid])
                root = self.track.append(actor, "connector.installed", f"connector:{cid}",
                                         data={"connector": cid, "version": new.version,
                                               "pack_py_sha256": new.module_sha256, "digest": new.digest,
                                               "unread": web_access.unread_list(new)},
                                         signed={"connector": cid, "version": new.version,
                                                 "meaning": f"I install the {new.practice.get('name', cid)} connector",
                                                 "pack_py_sha256": new.module_sha256})
                self._install_part(actor, new, cid, root)
                self._install_types(actor, [(new, cid)], root)
                self._install_definitions(actor, new, cid, root, types=False)
                self._defs_reset()
                self._install_extensions(actor, new, root)
                self._defs_reset()
                self._scopes_ready()
                reach = self.reach_sweep(actor, f"the {cid} connector was installed")
        except Exception:
            connectors.remove_connector(self.pack, new)
            self._defs_reset()
            raise
        self.connector_problems.pop(cid, None)
        return {"connector": cid, "version": new.version, "unread": web_access.unread_list(new), **reach}

    def upgrade_connector(self, actor: dict, cid: str) -> dict:
        """Put a connector as it is on disk into force: another policy owner must have reviewed exactly these files.
        Its code runs from now on; a new definition arrives active, a changed one is proposed for a policy owner other
        than the one upgrading, a new role or data class is added and its grants given."""
        if actor.get("kind") != "person":
            raise Denied("a connector is upgraded by a person")
        self.require(actor, "policy_owner", "practice:main", "upgrade connectors")
        old = next((x for x in (self.pack.connectors if self.pack else []) if x.id == cid), None)
        if old is None:
            raise Invalid(f"the overlay does not attach a connector {cid}")
        try:
            read = connectors.load_connector(old.dir, run_code=False)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        force = self._connector_in_force(cid)
        if read.digest == force.get("digest") and cid not in self.connector_problems:
            raise Invalid(f"the {cid} connector on disk is the one in force")
        if not [r for r in self.connector_code_reviewers(cid, read.digest) if r != actor["id"]]:
            raise Denied(f"the {cid} connector as it is on disk has not been reviewed by another policy owner: one "
                         f"of them reviews it first (nova overlay review)")
        try:
            new = connectors.load_connector(old.dir, expect_sha256=read.module_sha256, expect_digest=read.digest)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        have_roles = set(self.db.roles.distinct("_id"))
        have_dcs = set(self.db.data_classes.distinct("_id"))
        part = packmod.Pack(**{**new.__dict__, "roles": [r for r in new.roles if r["id"] not in have_roles],
                               "data_classes": [d for d in new.data_classes if d["id"] not in have_dcs]})
        held = {tuple(t) for t in self.authz.read()}
        part.grants = {}
        connectors.remove_connector(self.pack, old)
        try:
            connectors.add_connector(self.pack, new)
        except ValueError as exc:
            connectors.add_connector(self.pack, old)
            raise Invalid(str(exc)) from None
        proposed, added = [], []
        try:
            with self.db:
                root = self.track.append(actor, "connector.upgraded", f"connector:{cid}",
                                         data={"connector": cid, "version": new.version,
                                               "pack_py_sha256": new.module_sha256, "digest": new.digest,
                                               "unread": web_access.unread_list(new)},
                                         signed={"connector": cid, "version": new.version,
                                                 "meaning": f"I upgrade the {new.practice.get('name', cid)} "
                                                            f"connector to version {new.version}",
                                                 "pack_py_sha256": new.module_sha256})
                self._install_part(actor, part, cid, root)
                fresh = [t for t in self._grant_tuples(new) if tuple(t) not in held]
                if fresh:
                    self.authz.write(fresh)
                    self.track.append(actor, "grants.installed", f"module:{cid}", cause=root,
                                      data={"tuples": [list(t) for t in fresh]})
                self._defs_reset()
                defs = list(self._module_definitions(new))
                fresh = [(did, src) for kind, did, src in defs if kind == "type"
                         and self._active_row("type", did) is None and not self.db[self.KINDS["type"][0]].exists(
                             {self.KINDS["type"][1]: did})]
                for did, src in fresh:  # its new types all go in, then each is checked: they may point at each other
                    self._put_version(actor, "type", did, src, f"Installed with the {cid} connector {new.version}",
                                      cid, root, "type.installed")
                    added.append(f"type {did}")
                self._defs_reset()
                for did, src in fresh:
                    self._check_source("type", did, src)
                for kind, did, src in defs:
                    if kind == "type" and any(did == f for f, _ in fresh):
                        continue
                    row = self._active_row(kind, did)
                    if row is None and not self.db[self.KINDS[kind][0]].exists({self.KINDS[kind][1]: did}):
                        self._check_source(kind, did, src)
                        self._put_version(actor, kind, did, src, f"Installed with the {cid} connector {new.version}",
                                          cid, root, f"{kind}.installed")
                        if kind == "workflow":
                            self._sync_starters(self.check_workflow(src))
                        added.append(f"{kind} {did}")
                    elif row is not None and row["source"] != src and not self.db[self.KINDS[kind][0]].exists(
                            {self.KINDS[kind][1]: did, "status": "proposed", "source": src}):
                        proposed.append({"kind": kind, "id": did, **self._propose(
                            kind, actor, did, src, f"The {cid} connector {new.version}",
                            module=None if (kind, did) in new.extensions else cid)})
                retyped = self._retype_upgrade(actor, new, root) if new.replaces_types else {}
                self.connector_problems.pop(cid, None)
                self._defs_reset()
                self._scopes_ready()
                reach = self.reach_sweep(actor, f"the {cid} connector was upgraded")
        except Exception:
            connectors.remove_connector(self.pack, new)
            connectors.add_connector(self.pack, old)
            self._defs_reset()
            raise
        return {"connector": cid, "version": new.version, "added": added, "proposed": proposed,
                **({"retyped": retyped} if retyped else {}), "unread": web_access.unread_list(new), **reach}

    def module_code_reviewers(self, mid: str, digest: str) -> list[str]:
        rows = self.track.trusted({"action": "module.code_approved", "subject": f"module:{mid}", "data.digest": digest})
        return sorted({r["actor"] for r in rows})

    def _module_digest(self, mid: str) -> str | None:
        """The module as last put into force, from sealed events only: an unsealed row is never a review."""
        rows = self.track.trusted({"action": {"$in": ["module.installed", "module.upgraded"]},
                                   "subject": f"module:{mid}"}, sort=[("seq", DESC)], limit=1)
        return rows[0]["data"].get("digest") if rows else None

    def _require_code_review(self, actor: dict, m: packmod.Pack, running: str | None) -> None:
        """A module as it is on disk (code and definitions) needs a review signed by a policy owner other than
        whoever puts it into force. The installer (setting up a new practice from its pack) is exempt."""
        if actor.get("kind") != "person" or m.digest == running:
            return
        if not [r for r in self.module_code_reviewers(m.id, m.digest) if r != actor["id"]]:
            raise Denied(f"the {m.id} module as it is on disk has not been reviewed by another policy owner: one of "
                         f"them reviews it first (Review on its modules page, or module review {m.id})")

    @staticmethod
    def _load_reviewed(name: str, read: packmod.Pack) -> packmod.Pack:
        """Run the module's code, only if the files are still the ones whose review was just checked."""
        try:
            m = packmod.load_module(name, expect_sha256=read.module_sha256)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        if m.digest != read.digest:
            raise Invalid(f"the {name} module changed on disk while it was being installed: review it again")
        return m

    def install_module(self, actor: dict, name: str) -> dict:
        """Add a module (document control, quality, product lifecycle...) to a running practice. An owner or policy
        owner does it; its definitions arrive active, signed by the person who installed it."""
        if actor.get("kind") not in ("person", "installer"):
            raise Denied("a module is installed by a person")
        if actor.get("kind") == "person":
            self.require(actor, "policy_owner", "practice:main", "install modules")
        if not wfmod.ID.fullmatch(name or ""):
            raise Invalid("name a module in the modules directory (letters, digits and dashes), not a path")
        self.sync_modules()
        if name in self.installed_modules():
            raise Invalid(f"the module {name} is already installed: upgrade it instead")
        try:  # read it, check the review, and only then run the code that was reviewed
            m = packmod.load_module(name, run_code=False)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        if any(x.id == m.id for x in self.pack.modules):
            raise Invalid(f"the module {m.id} is already installed")
        have = self.installed_modules()
        absent = [r for r in m.requires if r not in have]
        if absent:
            raise Invalid(f"the {m.id} module builds on {', '.join(absent)}: install "
                          f"{'it' if len(absent) == 1 else 'them'} first")
        stopped = [r for r in m.requires if self.module_status(r)["state"] != "running"]
        if stopped:
            raise Invalid(f"the {m.id} module builds on {', '.join(stopped)}, which "
                          f"{'is' if len(stopped) == 1 else 'are'} installed but not running here ("
                          + "; ".join(self.module_status(r)["why"] for r in stopped) + "): fix that first")
        self._check_builds_on(m, "install")
        waiting = {r: w for r in m.requires if (w := self._waiting_from(r))}
        if waiting:  # what it adds would go on top of the version in force, and the proposal could then not be approved
            raise Invalid(f"the {m.id} module builds on {', '.join(waiting)}, whose upgrade has changes waiting for a "
                          f"policy owner to approve ("
                          + "; ".join(f"{r}: {', '.join(w)}" for r, w in waiting.items())
                          + f"): approve them first, then install {m.id}")
        self._require_code_review(actor, m, None)
        m = self._load_reviewed(name, m)
        try:
            packmod.add_module(self.pack, m)
        except ValueError as exc:
            raise Invalid(str(exc)) from None
        try:
            with self.db:
                mods = list(self.db.get_setting("modules", []) or [])
                self.db.set_setting("modules", mods + [m.id])
                if m.upgrades:  # records an earlier install left may be there: its upgrades run again (each is idempotent)
                    done = list(self.db.get_setting("pack_upgrades_done") or [])
                    self.db.set_setting("pack_upgrades_done", [u for u in done if u not in m.upgrades])
                    again = dict(self.db.get_setting(self.UPGRADE_PROGRESS) or {})
                    if any(u in again for u in m.upgrades):
                        self.db.set_setting(self.UPGRADE_PROGRESS, {k: v for k, v in again.items() if k not in m.upgrades})
                root = self.track.append(actor, "module.installed", f"module:{m.id}",
                                         data={"module": m.id, "version": m.version, "pack_py_sha256": m.module_sha256,
                                               "digest": m.digest, "unread": web_access.unread_list(m)},
                                         signed={"module": m.id, "version": m.version,
                                                 "meaning": f"I install the {m.practice.get('name', m.id)} module",
                                                 "pack_py_sha256": m.module_sha256})
                self._settle_approval(f"module:{m.id}")
                self._install_part(actor, m, m.id, root)
                self._defs_reset()
                self._install_definitions(actor, m, m.id, root)
                self._install_extensions(actor, m, root)
                self._defs_reset()
                self._scopes_ready()
                self._modules_changed()
                reach = self.reach_sweep(actor, f"the {m.id} module was installed")
        except Exception:
            packmod.remove_module(self.pack, m)
            self._defs_reset()
            raise
        self._modules_noted(m.id)
        self._upgrades_after(actor)  # what the module does to records an earlier install left, when it can
        return {"module": m.id, "version": m.version, "unread": web_access.unread_list(m), **reach}

    EXT_BEGIN, EXT_END = "# >>> added by the {} module", "# <<< {}"

    def _extended_source(self, src: str, mid: str, fragment: str | None) -> str:
        """``src`` with module ``mid``'s additions replaced by ``fragment`` (or taken out, for None)."""
        import re as _re
        begin, end = self.EXT_BEGIN.format(mid), self.EXT_END.format(mid)
        src = _re.sub(rf"\n*{_re.escape(begin)}\n.*?\n{_re.escape(end)}\n?", "\n", src, flags=_re.S).rstrip() + "\n"
        if fragment is None:
            return src
        fragment = schema.links_as_tables(fragment)  # a [links] table is added as [[link]]: the type may have its own
        # a type's [also] (keys it leaves unset) is filed under the module's id: [also.<module>], so two modules never
        # open the same table
        fragment = _re.sub(r"(?m)^(\[\[?)also(?=[\].])", rf"\1also.{mid}", fragment)
        return f"{src}\n{begin}\n{fragment.strip()}\n{end}\n"

    def _own_text(self, src: str, mid: str) -> str:
        """A definition's text without what modules other than ``mid`` added to it."""
        import re as _re
        for other in set(_re.findall(r"# >>> added by the ([a-z][a-z0-9-]*) module", src)) - {mid}:
            src = self._extended_source(src, other, None)
        return src.strip()

    def _with_others_additions(self, kind: str, did: str, src: str, mid: str) -> str:
        """A module's own text for a definition, with what other modules added to the one in force kept on: an upgrade
        of the owner never drops another module's fields, columns or steps."""
        import re as _re
        row = self._active_row(kind, did)
        if not row:
            return src
        for other, block in _re.findall(r"# >>> added by the ([a-z][a-z0-9-]*) module\n(.*?)\n# <<< \1", row["source"],
                                        flags=_re.S):
            if other != mid:
                src = self._extended_source(src, other, block)
        return src

    def _put_version(self, actor: dict, kind: str, did: str, source: str, note: str, module: str, cause: int,
                     action: str) -> int:
        """A new active version, in place of the active one, installed with a module (and signed by its root
        event)."""
        table, col = self.KINDS[kind]
        version = (self.db[table].max("version", {col: did}) or 0) + 1
        self.db[table].update({col: did, "status": "active"}, {"$set": {"status": "retired"}}, many=True)
        self.db[table].insert({"_id": f"{did}@{version}", col: did, "version": version, "status": "active",
                               "source": source, "author": actor["id"], "note": note, "created_at": utcnow(),
                               "approved_by": actor["id"], "approved_at": utcnow(), "module": module})
        self.track.append(actor, action, f"{kind}:{did}", cause=cause,
                          data={"version": version, "module": module, "note": note,
                                "source_sha256": hashlib.sha256(source.encode()).hexdigest()})
        self._defs_reset()
        return version

    def _active_row(self, kind: str, did: str) -> dict | None:
        table, col = self.KINDS[kind]
        return self.db[table].find_one({col: did, "status": "active"})

    def code_not_running(self, kind: str, did: str) -> str | None:
        """Why the code that came with a definition is not running, or None when it is. A skill's or block's guard
        (a hard rule on its answers) lives in the pack.py of the part that brought it: the practice pack or a
        module. That code runs only as reviewed, so while it waits for review (it changed on disk, there is no
        signed record of it, the module was left out or removed) its guards are not loaded. Whoever would take an
        answer unchecked asks this first."""
        if not self.pack:
            return None
        owner = self._owner_of(kind, did)
        if owner is None:
            return None
        if owner == "":
            part = self.pack
            if part.module is None and part.module_sha256:
                return self.pack_problem or "the practice pack's code is not running"
            return None
        part = next((m for m in self.pack.modules if m.id == owner), None)
        if part is None:
            part = next((c for c in self.pack.connectors if c.id == owner), None)
            if part is not None and part.module is None and part.module_sha256:
                return self.connector_problems.get(owner) or f"the connector {owner} is not running"
        if part is None or (part.module is None and part.module_sha256):
            return self.module_problems.get(owner) or f"the module {owner} is not running"
        return None

    def provider_missing(self, name: str) -> str:
        """In words, why a data provider a definition names is not loaded: a module whose code is not running (named
        with its reason: changed since it was reviewed, never installed), the practice pack's own code not running,
        or no installed part that has it."""
        mods = {**self.module_problems, **self.connector_problems}
        near = [m for m in mods if name == m or name.startswith(m + "-")] or list(mods)
        if near:
            return (f"data provider {name!r} is not loaded: " + "; ".join(f"the {m} {'connector' if m in self.connector_problems else 'module'} is not running ({mods[m]})"
                    for m in near))
        if self.pack_problem and self.pack and self.pack.module is None and self.pack.module_sha256:
            return f"data provider {name!r} is not loaded: the practice pack's code is not running ({self.pack_problem})"
        have = sorted(self.pack.providers) if self.pack else []
        return (f"data provider {name!r} is not loaded: no installed module or pack provides it (is its module "
                f"installed? it has: {', '.join(have) or 'none'})")

    def _owner_of(self, kind: str, did: str) -> str | None:
        """Who brought a definition in: a module's id, or '' for the practice. None if it was never defined."""
        table, col = self.KINDS[kind]
        row = self.db[table].find_one({col: did}, sort=[("version", ASC)])
        return None if row is None else (row["module"] or "")

    def _check_source(self, kind: str, did: str, source: str) -> None:
        try:
            self.check_definition(kind, source)
        except wfmod.DefinitionError as exc:
            raise Invalid(f"the {kind} {did} would have problems", exc.problems) from None

    def _install_extensions(self, actor: dict, m: packmod.Pack, root: int) -> None:
        """What a module adds to types and views it does not own: a new version of each, the practice's own text
        followed by the module's additions, marked so an upgrade or removal finds them again."""
        for (kind, did), fragment in m.extensions.items():
            row = self._active_row(kind, did)
            if not row:
                raise Invalid(f"the module {m.id} adds to the {kind} {did}, which this practice does not have")
            if kind == "workflow":
                import tomllib
                from .states import extension_problems
                redefined = extension_problems(tomllib.loads(self._extended_source(row["source"], m.id, None)),
                                               tomllib.loads(fragment))
                if redefined:
                    raise Invalid(f"the module {m.id} would change the workflow {did}, not only add to it", redefined)
            src = self._extended_source(row["source"], m.id, fragment)
            self._check_source(kind, did, src)
            self._put_version(actor, kind, did, src, f"Extended by the {m.id} {m.kind}", m.id, root, f"{kind}.extended")
        broken = [p for kind, did in m.extensions for p in self._workflows_broken_by(kind, did)]
        if broken:
            raise Invalid(f"the module {m.id}'s additions would break workflows the practice runs", broken)

    OVERRIDES = "overlay_overrides"  # setting: "kind:id" -> what the overlay replaced, and the module text it was written against

    def _module_text(self, mid: str, kind: str, did: str) -> str | None:
        """The text a module itself ships for a definition (not what other modules add to it), as loaded."""
        m = next((x for x in (self.pack.modules if self.pack else []) if x.id == mid), None)
        return None if m is None else self._module_text_of(m, kind, did)

    @staticmethod
    def _module_text_of(m: packmod.Pack, kind: str, did: str) -> str | None:
        if kind == "skill":
            sk = m.skills.get(did)
            return sk.source if sk is not None else None
        return {"type": m.type_sources, "block": m.block_sources, "workflow": m.workflow_sources,
                "view": m.view_sources}[kind].get(did)

    @staticmethod
    def _text_sha(src: str | None) -> str:
        return hashlib.sha256((src or "").strip().encode()).hexdigest()

    def _replace_by_overlay(self, installer: dict, kind: str, did: str, src: str, module: str, root: int) -> None:
        """The overlay's own definition goes in over a module's, by id: a new version owned by the practice. What it
        replaced is recorded (the module, its version, the hash of the module's text it was written against), so a
        later upgrade of the module leaves the replacement alone and says the module has a newer version."""
        base = self._text_sha(self._module_text(module, kind, did) or self._active_row(kind, did)["source"])
        self._put_version(installer, kind, did, src, f"Replaces the {module} module's {kind}", "", root,
                          f"{kind}.overridden")
        held = dict(self.db.get_setting(self.OVERRIDES, {}) or {})
        held[f"{kind}:{did}"] = {"module": module, "module_version": self.module_version(module),
                                 "base_sha256": base}
        self.db.set_setting(self.OVERRIDES, held)

    def overlay_overrides(self) -> list[dict]:
        """The module definitions the overlay replaces, each with ``newer``: the module's text now differs from the one
        the overlay was written against (the module was upgraded: a person compares and ``acknowledge_override``)."""
        out = []
        for key, v in sorted((self.db.get_setting(self.OVERRIDES, {}) or {}).items()):
            kind, did = key.split(":", 1)
            now = self._module_text(v["module"], kind, did)
            newer = now is not None and self._text_sha(now) != v["base_sha256"]
            out.append({"kind": kind, "id": did, "module": v["module"], "module_version": v.get("module_version"),
                        "newer": newer, "note": (f"overridden by the overlay, the {v['module']} module has a newer "
                                                 f"version" if newer else "overridden by the overlay")})
        return out

    def acknowledge_override(self, actor: dict, kind: str, did: str) -> dict:
        """A policy owner has compared the module's newer text with the overlay's replacement and keeps the overlay's:
        the module's text as it is now becomes what the overlay is written against."""
        if actor.get("kind") != "person":
            raise Denied("an overlay's replacement is reviewed by a person")
        self.require(actor, "policy_owner", "practice:main", "keep an overlay's replacement of a module definition")
        held = dict(self.db.get_setting(self.OVERRIDES, {}) or {})
        v = held.get(f"{kind}:{did}")
        if v is None:
            raise Invalid(f"the overlay does not replace the {kind} {did}")
        now = self._module_text(v["module"], kind, did)
        with self.db:
            held[f"{kind}:{did}"] = {**v, "module_version": self.module_version(v["module"]),
                                     "base_sha256": self._text_sha(now) if now is not None else v["base_sha256"]}
            self.db.set_setting(self.OVERRIDES, held)
            self.track.append(actor, f"{kind}.override_kept", f"{kind}:{did}",
                              data={"module": v["module"], "module_version": self.module_version(v["module"])})
        return held[f"{kind}:{did}"]

    def module_plan(self, name: str) -> dict:
        """How the module on disk differs from what the practice runs: new definitions, changed ones (proposed on
        upgrade, for a second policy owner), ones the practice changed itself, and whether its code changed."""
        m = packmod.load_module(name, run_code=False)
        plan = {"module": m.id, "version": m.version, "new": [], "changed": [], "kept": [], "same": [],
                "pending": [], "removed": [], "clashes": [], "overridden": [], "overridden_newer": [],
                "code_changed": m.module_sha256 != (self._module_code_sha(m.id) or ""), "roles": [],
                "data_classes": [], "grants_added": [], "grants_removed": [],
                "retyped": [f"{old} becomes {new}" for new, old in m.replaces_types.items()
                            if self.records.search(old, limit=1)]}
        plan["unread"] = web_access.unread_declared(m)  # what its code (read, not run) lets send an agent's words unread
        plan["reviewed_by"] = self.module_code_reviewers(m.id, m.digest)
        plan["changes"] = str(m.practice.get("changes") or "").strip()  # its own note of what this version changed
        plan["needs_review"] = m.digest != self._module_digest(m.id)
        old_grants, new_grants = set(map(tuple, self._module_grants(m.id))), set(self._grant_tuples(m))
        plan["grants_added"] = sorted(map(list, new_grants - old_grants))
        plan["grants_removed"] = sorted(map(list, old_grants - new_grants))
        have_roles = set(self.db.roles.distinct("_id"))
        have_dcs = set(self.db.data_classes.distinct("_id"))
        plan["roles"] = [r["id"] for r in m.roles if r["id"] not in have_roles]
        plan["data_classes"] = [d["id"] for d in m.data_classes if d["id"] not in have_dcs]
        ships = set()
        overrides = self.db.get_setting(self.OVERRIDES, {}) or {}
        for kind, did, src in self._module_definitions(m):
            table, col = self.KINDS[kind]
            ships.add((kind, did))
            owner = self._owner_of(kind, did)
            ov = overrides.get(f"{kind}:{did}")
            if ov and ov["module"] == m.id and (kind, did) not in m.extensions:
                # the overlay replaced it: the upgrade leaves the replacement alone, and says the module moved on
                plan["overridden"].append(f"{kind} {did}")
                if self._text_sha(self._module_text_of(m, kind, did)) != ov["base_sha256"]:
                    plan["overridden_newer"].append(f"{kind} {did}")
                continue
            if (kind, did) not in m.extensions and owner not in (None, m.id):
                plan["clashes"].append(f"{kind} {did} belongs to {owner or 'the practice'}")
                continue
            active = self._active_row(kind, did)
            shipped = self.db[table].find_one({col: did, "module": m.id, "approved_by": {"$ne": None}},
                                              sort=[("version", DESC)])
            if self.db[table].exists({col: did, "status": "proposed", "source": src}):
                plan["pending"].append(f"{kind} {did}")  # already proposed, waiting for approval
            elif owner is None:
                plan["new"].append(f"{kind} {did}")  # never defined here: arrives active, as on install
            elif not active:
                plan["changed"].append(f"{kind} {did}")  # retired here: coming back is a change, proposed
            elif active["source"] == src:
                plan["same"].append(f"{kind} {did}")
            elif shipped and self._own_text(active["source"], m.id) != self._own_text(shipped["source"], m.id):
                plan["kept"].append(f"{kind} {did}")  # the practice changed it: the module's text is proposed
            else:
                plan["changed"].append(f"{kind} {did}")
        for kind, (table, col) in self.KINDS.items():  # what this version no longer ships
            for did in self.db[table].distinct(col, {"module": m.id}):
                if (self._owner_of(kind, did) == m.id and (kind, did) not in ships and self._active_row(kind, did)
                        and f"{kind}:{did}" not in overrides):
                    plan["removed"].append(f"{kind} {did}")
        return plan

    @staticmethod
    def _grant_tuples(p: packmod.Pack) -> list[tuple]:
        tuples = []
        for role, g in p.grants.items():
            if role == EVERYONE:  # every person may read these (controlled documents everyone must follow)
                tuples += [(f"data_class:{dc}", "reader", f"role:{EVERYONE}#assignee") for dc in g.get("read", [])]
                continue
            for dc in g.get("write", []):
                tuples.append((f"data_class:{dc}", "writer", f"role:{role}#assignee"))
            for dc in g.get("read", []):
                tuples.append((f"data_class:{dc}", "reader", f"role:{role}#assignee"))
            if g.get("policy_owner"):
                tuples.append(("practice:main", "policy_owner", f"role:{role}#assignee"))
            if g.get("member_admin"):
                tuples.append(("practice:main", "member_admin", f"role:{role}#assignee"))
            if g.get("break_glass"):  # may open what a subject's restriction withholds, with a reason (restrictions.py)
                tuples.append(("practice:main", "break_glass", f"role:{role}#assignee"))
        return tuples

    def _module_grants(self, mid: str) -> list[list]:
        """The grants a module holds now, from the track: what it installed, less what was taken back."""
        held: set = set()
        for r in self.db.events.find({"subject": f"module:{mid}",
                                      "action": {"$in": ["grants.installed", "grants.revoked"]}},
                                     sort=[("seq", ASC)]):
            ts = {tuple(t) for t in r["data"].get("tuples", [])}
            held = held | ts if r["action"] == "grants.installed" else held - ts
        return sorted(map(list, held))

    def _revoke_module_grants(self, actor: dict, mid: str, tuples, root: int) -> None:
        """Take back grants a module no longer gives, unless the practice or another installed module gives them."""
        others = set(self._grant_tuples(self.pack)) | {tuple(t) for x in self.installed_modules() if x != mid
                                                         for t in self._module_grants(x)}
        drop = [tuple(t) for t in tuples if tuple(t) not in others]
        if drop:
            self.authz.delete(drop)
        if tuples:
            self.track.append(actor, "grants.revoked", f"module:{mid}", cause=root,
                              data={"tuples": [list(t) for t in tuples]})

    def _module_definitions(self, m: packmod.Pack):
        """Every definition a module ships, with the source the practice would run: its own text, or for a type or
        view it extends, the practice's text with the module's additions."""
        for tid, src in m.type_sources.items():
            yield "type", tid, self._with_others_additions("type", tid, src, m.id)
        for sid, sk in m.skills.items():
            yield "skill", sid, sk.source
        for bid, src in m.block_sources.items():
            yield "block", bid, src
        for wid, src in m.workflow_sources.items():
            yield "workflow", wid, self._with_others_additions("workflow", wid, src, m.id)
        for vid, src in m.view_sources.items():
            yield "view", vid, self._with_others_additions("view", vid, src, m.id)
        for (kind, did), fragment in m.extensions.items():
            row = self._active_row(kind, did)
            if row:
                yield kind, did, self._extended_source(row["source"], m.id, fragment)

    def upgrade_module(self, actor: dict, name: str) -> dict:
        """Move an installed module to the version on disk. Its new code runs from now on (signed into the track by
        the person upgrading); new definitions arrive active, as on install (its new types all in before any is
        checked, so they may point at each other); a definition the module changed is proposed, for another policy
        owner to approve, and so is one the practice had changed itself."""
        if actor.get("kind") != "person":
            raise Denied("a module is upgraded by a person")
        self.require(actor, "policy_owner", "practice:main", "upgrade modules")
        self.sync_modules()
        if name not in self.installed_modules():
            raise Invalid(f"the module {name} is not installed")
        try:  # read it, check the review, and only then run the code that was reviewed
            new = packmod.load_module(name, run_code=False)
        except (FileNotFoundError, ValueError) as exc:
            raise Invalid(str(exc)) from None
        old = next((x for x in self.pack.modules if x.id == new.id), None)
        plan = self.module_plan(name)
        if plan["clashes"]:
            raise Invalid(f"the {new.id} module would take over definitions it does not own", plan["clashes"])
        absent = [r for r in new.requires if r not in self.installed_modules()]
        if absent:
            raise Invalid(f"the {new.id} module {new.version} builds on {', '.join(absent)}: install "
                          f"{'it' if len(absent) == 1 else 'them'} first, then upgrade {new.id}")
        self._check_builds_on(new, "upgrade")
        self._check_upgrade_keeps(new, plan)
        self._require_code_review(actor, new, self._module_digest(new.id))
        new = self._load_reviewed(name, new)
        if old is not None:
            packmod.remove_module(self.pack, old)
        try:
            packmod.add_module(self.pack, new)
        except ValueError as exc:
            if old is not None:
                packmod.add_module(self.pack, old)
            raise Invalid(str(exc)) from None
        proposed = []
        try:
            with self.db:
                self._settle_approval(f"module:{new.id}")
                root = self.track.append(actor, "module.upgraded", f"module:{new.id}",
                                         data={"module": new.id, "version": new.version,
                                               "pack_py_sha256": new.module_sha256, "digest": new.digest,
                                               "unread": web_access.unread_list(new), "plan": plan},
                                         signed={"module": new.id, "version": new.version,
                                                 "meaning": f"I upgrade the {new.practice.get('name', new.id)} "
                                                            f"module to version {new.version}",
                                                 "pack_py_sha256": new.module_sha256})
                part = packmod.Pack(**{**new.__dict__, "roles": [r for r in new.roles if r["id"] in plan["roles"]],
                                       "data_classes": [d for d in new.data_classes
                                                        if d["id"] in plan["data_classes"]]})
                part.grants = {}
                self._install_part(actor, part, new.id, root)
                if plan["grants_added"]:
                    self.authz.write([tuple(t) for t in plan["grants_added"]])
                    self.track.append(actor, "grants.installed", f"module:{new.id}", cause=root,
                                      data={"tuples": plan["grants_added"]})
                if plan["grants_removed"]:
                    self._revoke_module_grants(actor, new.id, plan["grants_removed"], root)
                self._defs_reset()
                for label in plan["removed"]:
                    kind, did = label.split(" ", 1)
                    if kind == "type" and did in new.replaces_types.values():
                        continue  # retired below, once its records are the new type's
                    if kind == "workflow" and did in (new.practice.get("replaces") or []):
                        for r in self.db.runs.find({"workflow_id": did, "status": "running"}, fields=["id"]):
                            self.engine.stop(actor, r["id"], f"the {new.id} module {new.version} does this work "
                                                             f"another way", root)
                    self._retire_now(actor, kind, did, f"The {new.id} module {new.version} no longer has it")
                defs = list(self._module_definitions(new))
                # its new types all go in, then each is checked, as on install: they may point at each other
                fresh = [(did, src) for kind, did, src in defs if kind == "type" and f"type {did}" in plan["new"]]
                for did, src in fresh:
                    self._put_version(actor, "type", did, src, f"Installed with the {new.id} module {new.version}",
                                      new.id, root, "type.installed")
                self._defs_reset()
                for did, src in fresh:
                    self._check_source("type", did, src)
                for kind, did, src in defs:
                    label = f"{kind} {did}"
                    if label in plan["new"] and kind == "type":
                        continue
                    if label in plan["new"]:
                        self._check_source(kind, did, src)
                        self._put_version(actor, kind, did, src, f"Installed with the {new.id} module {new.version}",
                                          new.id, root, f"{kind}.installed")
                        if kind == "workflow":
                            self._sync_starters(self.check_workflow(src))
                    elif label in plan["changed"] or label in plan["kept"]:
                        note = (f"The {new.id} module {new.version}" +
                                (" (the practice had changed this: compare before approving)"
                                 if label in plan["kept"] else ""))
                        proposed.append({"kind": kind, "id": did,
                                         **self._propose(kind, actor, did, src, note,
                                                         module=None if (kind, did) in new.extensions else new.id)})
                retyped = self._retype_upgrade(actor, new, root) if new.replaces_types else {}
                self.module_problems.pop(new.id, None)
                self._defs_reset()
                self._scopes_ready()
                self._modules_changed()
                reach = self.reach_sweep(actor, f"the {new.id} module was upgraded")
        except Exception:
            packmod.remove_module(self.pack, new)
            if old is not None:
                packmod.add_module(self.pack, old)
            self._defs_reset()
            raise
        self._modules_noted(new.id)
        self._upgrades_after(actor)  # what the new version does to the records the old one left, when it can
        return {"module": new.id, "version": new.version, "proposed": proposed, "plan": plan,
                **({"retyped": retyped} if retyped else {}), "unread": web_access.unread_list(new), **reach}

    def _retype_upgrade(self, actor: dict, part: packmod.Pack, root: int) -> dict:
        """What an upgrade does for the types a module (or connector) renamed (``replaces_types``): the old type is
        retired, whatever workflows still name it (the new version's are proposed as any change is, and what still
        says the old id means the new type, ``renamed_type``), and its records become the new type's, in place."""
        got = self.retype_records(actor, part.replaces_types, root)
        for new, old in part.replaces_types.items():
            if self._active_row("type", old) is not None:
                self._retire_replaced(actor, old, new, f"The {part.id} module {part.version} has it as {new}")
        overrides = dict(self.db.get_setting(self.OVERRIDES, {}) or {})
        if any(f"type:{old}" in overrides for old in part.replaces_types.values()):
            self.db.set_setting(self.OVERRIDES, {k: v for k, v in overrides.items()
                                                 if k not in {f"type:{o}" for o in part.replaces_types.values()}})
        return got

    def roll_back_module(self, actor: dict, name: str, reason: str = "") -> dict:
        """Undo a module upgrade's definitions: what its last upgrade proposed and is still proposed is withdrawn, and
        for what was approved the version in force before it is proposed again (``roll_back``), for a policy owner to
        approve as any change: the type first, then the workflow it no longer names. The module's code stays at the
        version upgraded to (code goes back by upgrading to the older module). Runs the newer versions started go on
        as they are; once the type in force stops naming a workflow its open runs on the type's records stop
        (``_release_runs``), and the older workflow starts as it did."""
        if actor.get("kind") != "person":
            raise Denied("a module upgrade is rolled back by a person")
        self.require(actor, "policy_owner", "practice:main", "roll back module upgrades")
        up = self.db.events.find_one({"action": "module.upgraded", "subject": f"module:{name}"},
                                     sort=[("seq", DESC)])
        if not up:
            raise Invalid(f"the {name} module has not been upgraded here")
        mark = f"The {name} module {(up.get('data') or {}).get('version')}"
        withdrawn, proposed = [], []
        for kind, (table, col) in self.KINDS.items():
            for row in self.db[table].find({"note": {"$regex": "^" + re.escape(mark)}}, sort=[(col, ASC)]):
                did, v = row[col], row["version"]
                if row["status"] == "proposed":
                    self._withdraw(kind, actor, did, v, reason or f"Rolling back the {name} module upgrade")
                    withdrawn.append({"kind": kind, "id": did, "version": v})
                    continue
                prev = self.db[table].find_one({col: did, "version": {"$lt": v}, "approved_at": {"$nin": [None]}},
                                               sort=[("version", DESC)])
                cur = self.db[table].find_one({col: did, "status": "active"})
                if not prev or not cur or cur["version"] != v:
                    continue  # nothing before it, or changed again since: left to the practice
                got = self.roll_back(actor, kind, did, prev["version"],
                                     reason or f"Rolling back the {name} module upgrade (back to v{prev['version']})")
                proposed.append({"kind": kind, "id": did, **got})
        self.track.append(actor, "module.rolled_back", f"module:{name}", data={
            "module": name, "upgrade": up["seq"], "withdrawn": withdrawn, "proposed": proposed, "reason": reason})
        return {"module": name, "withdrawn": withdrawn, "proposed": proposed}

    def _release_runs(self, actor: dict, before, cause: int | None) -> int:
        """A record type approved that no longer names the workflow it named (or names another): that workflow's open
        runs on records of the type are stopped (``run.stopped``), so no record is walked by a workflow its type
        does not name; the sweep after the approval (``walk_unwalked``) starts the one it names now."""
        old = (before.workflow or {}).get("id") if before is not None else None
        now = self.record_type(before.id) if before is not None else None
        if not old or (now is not None and (now.workflow or {}).get("id") == old):
            return 0
        n = 0
        for r in self.db.runs.find({"workflow_id": old, "status": "running",
                                    "record": self.family_rx(before.id)}, fields=["id"]):
            self.engine.stop(actor, r["id"], f"the {before.label} record type no longer names this workflow", cause)
            n += 1
        return n

    def uninstall_module(self, actor: dict, name: str, reason: str = "") -> dict:
        """Take a module out: its workflows, views, blocks, skills and types are retired (records stay, readable,
        with their history and signatures); what it added to other types and views is taken out of them. Roles and
        data classes stay, since members and records still carry them. Refused while another module builds on it or
        its work is under way."""
        if actor.get("kind") != "person":
            raise Denied("a module is removed by a person")
        self.require(actor, "policy_owner", "practice:main", "remove modules")
        self.sync_modules()
        if name not in self.installed_modules():
            raise Invalid(f"the module {name} is not installed")
        m = next((x for x in self.pack.modules if x.id == name), None)
        # every installed module, running here or not: one that builds on this one keeps it
        users = [x for x in self.installed_modules() if x != name and name in self.module_requires(x)]
        if users:
            raise Invalid(f"{', '.join(users)} build{'s' if len(users) == 1 else ''} on {name}: remove "
                          f"{'it' if len(users) == 1 else 'them'} first")
        if name in self.pack.requires:  # the practice's own types and workflows are written on it
            raise Invalid(f"the practice ({self.pack.practice.get('name') or self.pack.id}) builds on {name}: it is "
                          f"not removed")
        owned = {}
        for kind, (table, col) in self.KINDS.items():
            owned[kind] = [r[col] for r in self.db[table].find({"module": name, "version": 1}, sort=[(col, ASC)])]
        running = [r for r in self.engine.runs(status="running", limit=10000) if r["workflow_id"] in owned["workflow"]]
        resting = [r for r in running if r.get("resting")]  # a document in force: nothing is under way
        if len(running) > len(resting):
            raise Invalid(f"its work is under way ({len(running) - len(resting)} running): finish or cancel it first")
        with self.db:
            root = self.track.append(actor, "module.removed", f"module:{name}", data={"module": name, "reason": reason},
                                     signed={"module": name, "meaning": f"I remove the {name} module"})
            for r in resting:
                self.engine.stop(actor, r["id"], f"the {name} module was removed", root)
            owned["type"].sort(key=lambda t: -len(getattr(self.record_type(t), "ancestors", ())))  # under ones first
            for kind in ("view", "workflow", "block", "skill", "type"):
                table, col = self.KINDS[kind]
                for did in owned[kind]:
                    if self.db[table].exists({col: did, "status": "active"}):
                        self._retire_now(actor, kind, did, f"The {name} module was removed")
                    for r in self.db[table].find({col: did, "status": "proposed"}, sort=[("version", ASC)]):
                        self._withdraw(kind, actor, did, r["version"], f"The {name} module was removed")
            self._revoke_module_grants(actor, name, self._module_grants(name), root)
            for kind in ("type", "view", "workflow"):  # what it added to others' types, views and workflows
                table, col = self.KINDS[kind]
                for r in self.db[table].find({"status": "active",
                                              "source": {"$regex": re.escape(self.EXT_BEGIN.format(name))}},
                                             sort=[(col, ASC)]):
                    src = self._extended_source(r["source"], name, None)
                    self._check_source(kind, r[col], src)
                    self._put_version(actor, kind, r[col], src, f"The {name} module's additions taken out", name,
                                      root, f"{kind}.unextended")
            self.db.set_setting("modules", [x for x in self.installed_modules() if x != name])
            kept = {k: v for k, v in (self.db.get_setting(self.OVERRIDES, {}) or {}).items() if v["module"] != name}
            self.db.set_setting(self.OVERRIDES, kept)  # nothing left of the module for an overlay to replace
            self._modules_changed()
            self._defs_reset()
        if m is not None:
            with self._modules_lock:  # off to the side, then in place: other threads never see it half taken out
                new = packmod.forked(self.pack)
                packmod.remove_module(new, m)
                self.pack = new
        self.module_problems.pop(name, None)
        self._modules_noted(name)
        self._defs_reset()
        return {"module": name, "retired": owned}

    @staticmethod
    def _after_what_they_build_on(modules: list) -> list:
        """``modules`` as listed, each moved after the ones it ``requires`` that are in the list."""
        by_id, out = {m.id: m for m in modules}, []

        def put(m, path=()):
            if m not in out and m.id not in path:
                for r in m.requires:
                    if r in by_id:
                        put(by_id[r], (*path, m.id))
                out.append(m)
        for m in modules:
            put(m)
        return out

    def _install_part(self, installer: dict, p: packmod.Pack, module: str, root: int) -> None:
        """Roles, data classes and grants of a practice or module."""
        for r in p.roles:
            had = self.db.roles.get(r["id"])
            if had and module and had["module"] == module:
                continue  # it came with this module before, which is being installed again
            if had:
                raise Invalid(f"the role {r['id']} already exists")
            r = {**r, **((getattr(self.pack, "role_words", None) or {}).get(r["id"]) or {})}  # the practice's words
            self.db.roles.insert({"_id": r["id"], "id": r["id"], "name": r["name"],
                                  "description": r.get("description", ""), "module": module})
        for dc in p.data_classes:
            had = self.db.data_classes.get(dc["id"])
            if had and module and had["module"] == module:
                continue
            if had:
                raise Invalid(f"the data class {dc['id']} already exists")
            self.db.data_classes.insert({"_id": dc["id"], "id": dc["id"], "name": dc.get("name", dc["id"]),
                                         "description": dc.get("description", ""), "module": module})
        tuples = self._grant_tuples(p)
        self.authz.write(tuples)
        if tuples:
            self.track.append(installer, "grants.installed", f"module:{module}" if module else "practice:main",
                              cause=root, data={"tuples": [list(t) for t in tuples]})

    def _install_put(self, installer: dict, module: str, root: int, kind: str, did: str, src: str, title: str,
                     extra: dict | None = None) -> None:
        """Version 1 of a definition, active, installed with the practice or a module."""
        table, col = self.KINDS[kind]
        if self.db[table].exists({col: did}):
            held = self._owner_of(kind, did)
            if not module and held and self._active_row(kind, did):
                # the practice (the base organization with its overlay) is installed after its modules: what it
                # defines under a module's id replaces the module's, and says so (``overlay_overrides``)
                self._replace_by_overlay(installer, kind, did, src, held, root)
                return
            if not (module and held == module and not self._active_row(kind, did)):
                raise Invalid(f"the {kind} {did} already exists in this practice")
            # this module had it before and was removed: it comes back as a new version
            self._put_version(installer, kind, did, src, f"Installed again with the {module} module", module,
                              root, f"{kind}.installed")
            return
        self.db[table].insert({"_id": f"{did}@1", col: did, "version": 1, "status": "active", "source": src,
                               "author": installer["id"],
                               "note": "Installed" + (f" with the {module} module" if module else " with the practice"),
                               "created_at": utcnow(), "approved_by": installer["id"], "approved_at": utcnow(),
                               "module": module})
        self.track.append(installer, f"{kind}.installed", f"{kind}:{did}", cause=root,
                          data={"version": 1, "title": title, "module": module,
                                "source_sha256": hashlib.sha256(src.encode()).hexdigest(), **(extra or {})})

    def _install_types(self, installer: dict, parts: list, root: int) -> None:
        """The record types of each part (``(pack, module id)``), all put in, then each checked: types point at each
        other, and a type may extend one of another part's."""
        for p, module in parts:
            for tid, src in p.type_sources.items():
                self._install_put(installer, module, root, "type", tid, src, tid)
        self._defs_reset()
        self._installing = True  # a type's scope lists workflows that go in after it: checked once they are in
        try:
            for p, _ in parts:
                for tid in p.type_sources:
                    try:
                        schema.parse(self._def_row("type", tid)["source"], self)
                    except wfmod.DefinitionError as exc:
                        raise Invalid(f"the record type {tid} in {p.id} has problems", exc.problems) from None
        finally:
            self._installing = False

    def _install_definitions(self, installer: dict, p: packmod.Pack, module: str, root: int, *,
                             types: bool = True) -> None:
        """Version 1 of each definition, active, in dependency order: types (unless ``types=False``: they are in
        already), skills, blocks, workflows, views."""
        def put(kind, did, src, title, extra=None):
            self._install_put(installer, module, root, kind, did, src, title, extra)

        def problems_of(kind, did, exc):
            return Invalid(f"the {kind} {did} in {p.id} has problems", exc.problems)

        if types:
            self._install_types(installer, [(p, module)], root)
        for sid, sk in p.skills.items():
            put("skill", sid, sk.source, sk.title)
        self._defs_reset()
        for bid, src in p.block_sources.items():
            try:
                b = blockmod.parse(src, self.pack)
            except wfmod.DefinitionError as exc:
                raise problems_of("block", bid, exc) from None
            put("block", bid, src, b.title, {"runtime": b.runtime, "code_sha256": b.code_sha256})
        walked = []  # the record types this part's workflows are about
        for wid, src in p.workflow_sources.items():
            try:
                wf = wfmod.parse(src, self.pack)
            except wfmod.DefinitionError as exc:
                raise problems_of("workflow", wid, exc) from None
            put("workflow", wid, src, wf.title)
            self._sync_starters(wf)
            walked += [wf.record] if wf.record else []
        for vid, src in p.view_sources.items():
            try:
                v = self._def_parse("view", src, self)
            except wfmod.DefinitionError as exc:
                raise problems_of("view", vid, exc) from None
            put("view", vid, src, v.title)
        self._defs_reset()
        # a type and its own workflow, now that both are in: neither one's own check above saw the pair
        for tid in dict.fromkeys([*p.type_sources, *walked]):
            rt = self._def_get("type", tid)
            wf = self._own_workflow(rt) if rt is not None else None
            problems = lifecycle_fit(rt, wf) if wf is not None else []
            problems += self._from_problems(rt) if rt is not None else []
            if problems:
                raise Invalid(f"the record type {tid} in {p.id} has problems", problems)

    @property
    def practice(self) -> dict:
        """The practice as its pack says, with what its policy owners changed since on the practice settings page."""
        return {**(self.db.get_setting("practice", {}) or {}), **(self.db.get_setting("practice_local", {}) or {})}

    # what a policy owner may change on the practice settings page; who the practice is (its id, kind, jurisdiction,
    # privacy law, where its data stays) comes from its pack, and changes only by a reviewed pack upgrade
    PRACTICE_EDITABLE = ("name", "code", "timezone", "phone", "email", "address", "website", "escalation_role",
                         "shortcuts")

    def set_practice(self, actor: dict, changes: dict) -> dict:
        """A policy owner changes the practice's own settings. Each change is tracked with what it was before."""
        self.require(actor, "policy_owner", "practice:main", "change the practice's settings")
        now, clean = self.practice, {}
        for k, v in changes.items():
            if k not in self.PRACTICE_EDITABLE:
                raise Invalid(f"{k!r} is not a practice setting that can be changed here")
            if k == "shortcuts":
                v = [str(x).strip() for x in (v or []) if str(x).strip()]
                for t in v:
                    if t.startswith("start:"):
                        try:
                            self.workflow(t[6:])
                        except HubError:
                            raise Invalid(f"shortcuts: there is no workflow {t[6:]!r}") from None
                    elif not self.record_type(t):
                        raise Invalid(f"shortcuts: there is no record type {t!r}")
            else:
                v = str(v or "").strip()
            if k == "name" and not v:
                raise Invalid("the practice needs a name")
            if k == "name" and len(v) > 120:
                raise Invalid("name: at most 120 characters")
            if k == "code" and v and not re.fullmatch(r"[A-Z][A-Z0-9]{1,5}", v):
                raise Invalid("code: 2 to 6 capital letters or digits, starting with a letter (it begins the key of "
                              "work on no record, like HFM-12)")
            if k == "timezone":  # it decides the practice's "now" and "today" (``clock``): never left empty
                if not v:
                    raise Invalid("timezone: the practice needs a time zone (a name like America/Halifax)")
                from .clock import ZoneError, zone
                try:
                    zone(v)
                except ZoneError as exc:
                    raise Invalid(f"timezone: {exc}") from None
            if k == "email" and v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
                raise Invalid("email: that is not an email address")
            if k == "website" and v and not re.fullmatch(r"https://\S+", v):
                raise Invalid("website: give the full address, starting https://")
            if k == "escalation_role" and v not in {r["id"] for r in self.roles()}:
                raise Invalid(f"escalation_role: there is no role {v!r}")
            if now.get(k, "" if k != "shortcuts" else []) != v:
                clean[k] = v
        if "code" in clean or "name" in clean:
            code = clean.get("code", now.get("code")) or initials(clean.get("name", now.get("name", "")))
            keys = self.type_keys()
            if code in keys:
                raise Invalid(f"code: {code} is the key of {keys[code] or 'a type'}'s records ({code}-1, {code}-2...); "
                              f"the practice's code begins the key of work on no record, so it is no type's key: choose "
                              f"another" + ("" if clean.get("code") else " (the code is the name's initials when none is set)"))
        if clean:
            local = {**(self.db.get_setting("practice_local", {}) or {}), **clean}
            with self.db:
                self.db.set_setting("practice_local", local)
                self.engine._zone = None  # its time zone may have changed: read it afresh
                self.track.append(actor, "practice.changed", f"practice:{now.get('id', 'main')}",
                                  data={"changed": {k: {"from": now.get(k), "to": v} for k, v in clean.items()}})
        return self.practice

    # ------------------------------------------------------------------ members
    ACTOR_NAMES = {"clock": "Nova", "hub": "Nova", "engine": "Nova"}   # the core's own automation actors

    def actor_words(self, aid) -> str | None:
        """What to call an actor that is not a member, in words for a person: the clock work of a module
        (``tick:<module>.<verb>``) by the name the module gave it (``TICKS`` ``name``), else "Scheduled work
        (<module>)"; the core's own automation as "Nova". None for any other id."""
        aid = str(aid or "")
        if aid.startswith("tick:"):
            tid = aid[5:]
            ticks = getattr(self.pack, "ticks", None) or {} if self.pack else {}
            return (ticks.get(tid) or {}).get("name") or f"Scheduled work ({tid.split('.', 1)[0]})"
        return self.ACTOR_NAMES.get(aid)

    def member(self, mid: str) -> dict:
        row = self.db.members.get(mid)
        if not row:
            raise NotFound(f"there is no member {mid!r}")
        row["profile"] = dict(row.get("profile") or {})
        row["roles"] = self.roles_of(mid)
        return row

    # a member's own settings: how the hub looks and behaves for them. Each has a fixed set of values, the first
    # the default; nothing else is kept.
    PREFERENCES = {"theme": ("system", "light", "dark"), "editor": ("visual", "markdown")}

    def preferences(self, mid: str) -> dict:
        saved = (self.db.members.get(mid) or {}).get("prefs") or {}
        return {k: saved[k] if saved.get(k) in v else v[0] for k, v in self.PREFERENCES.items()}

    def set_preferences(self, actor: dict, prefs: dict) -> dict:
        """Change the actor's own settings (only their own: nobody sets another's)."""
        clean = {}
        for k, v in prefs.items():
            if k not in self.PREFERENCES:
                raise Invalid(f"there is no setting {k!r}")
            if v not in self.PREFERENCES[k]:
                raise Invalid(f"{k}: choose one of {', '.join(self.PREFERENCES[k])}")
            clean[k] = v
        if clean:
            with self.db:
                self.db.members.update({"_id": actor["id"]}, {"$set": {f"prefs.{k}": v for k, v in clean.items()}})
                self.track.append(actor, "member.preferences_set", f"member:{actor['id']}", data=clean)
        return self.preferences(actor["id"])

    # a member's saved filters (``members.prefs.filters``, at most ``listing.MAX_SAVED``): their own, kept as the
    # address of a list (``nova/listing.py``)
    def saved_filters(self, mid: str) -> list[dict]:
        from . import listing
        return listing.saved(self, mid)

    def save_filter(self, actor: dict, name: str, rtype: str, query: dict) -> dict:
        from . import listing
        return listing.save(self, actor, name, rtype, query)

    def rename_filter(self, actor: dict, fid: str, name: str) -> dict:
        from . import listing
        return listing.rename(self, actor, fid, name)

    def delete_filter(self, actor: dict, fid: str) -> None:
        from . import listing
        listing.delete(self, actor, fid)

    def members(self, kind: str | None = None) -> list[dict]:
        rows = self.db.members.find({"kind": kind} if kind else {}, sort=[("kind", ASC), ("name", ASC)], fields=["id"])
        return [self.member(r["id"]) for r in rows]

    def roles_of(self, mid: str) -> list[str]:
        return sorted(o.split(":", 1)[1] for (o, r, _) in self.authz.read(subject=member_ref(mid)) if
                      o.startswith("role:") and r == "assignee" and o != f"role:{EVERYONE}")

    def role(self, rid: str) -> dict:
        row = self.db.roles.get(rid)
        if not row:
            raise NotFound(f"there is no role {rid!r}")
        holders = [s.split(":", 1)[1] for (_, _, s) in self.authz.read(obj=f"role:{rid}", relation="assignee")]
        row["holders"] = [self.member(h) for h in holders]
        return row

    def run_title(self, member: dict | None, run: dict, reach=None) -> str:
        """A run's title as this member may see it, and who or what it is about only if they may read that record's
        data class (a name and birth date are themselves personal health information).

        A run walking a record of its own (a result, an order, a visit) is that record's work, so it is named for the
        record, as an issue is, then for whom it is about: "Lab result HbA1c 6.6 % · Ellen MacLeod". One who may not
        read the record's class is told only what kind of record it is ("Lab result"). A record whose own title
        already names whom it is about ("Referral 2026 · Ellen MacLeod") is not followed by their name again. Any
        other run is named for its workflow and whom it is about: "Privacy request: Ellen MacLeod". ``reach``: the
        member's Reach already built, for a list of many runs."""
        base = str(run.get("title") or "").split(": ", 1)[0]
        own, subj = run.get("record") or "", run.get("subject") or ""
        if member and self.pack and "/" in own and "/" in subj and own != subj:
            name = self._own_record_name(member, own, reach)
            if name:
                who = self.run_title(member, {"title": "", "subject": subj}, reach).lstrip(": ")
                said = who and re.search(rf"(?<!\w){re.escape(who)}(?!\w)", name, re.IGNORECASE)
                return f"{name} · {who}" if who and not said else name
        ref = subj or own
        if not member or not ref or not self.pack or "/" not in ref:
            return base
        rtype, _, rid = ref.partition("/")
        dc = self.class_or_none(rtype)
        if dc and not self.can(member, "reader", f"data_class:{dc}"):
            return base
        if visibility.kept_by_reach(self, member, ref, reach):  # a record out of their reach is not named to them
            return base
        try:
            rec = self.records.read(rtype, rid)
        except Exception:  # noqa: BLE001
            rec = None
        if not rec:
            return base
        short = self.short_title(rec)
        # a title that already starts with what the work is ("Internal audit: purchasing") does not say it twice
        return short if base and short.lower().startswith(base.lower()) else f"{base}: {short}"

    def _own_record_name(self, member: dict, ref: str, reach=None) -> str:
        """What a run walking ``ref`` is called: its type's label and the record's short title ("Lab result HbA1c
        6.6 %"; a title that already starts with the label, "Visit Mon Nov 23, 09:00", is not said twice), or the
        label alone to one who may not read its class. "" when the type is unknown."""
        rtype, _, rid = ref.partition("/")
        rt = self.record_type_for_reading(rtype)
        if rt is None:
            return ""
        dc = self.class_or_none(rtype)
        if dc and not self.can(member, "reader", f"data_class:{dc}") \
                or visibility.kept_by_reach(self, member, ref, reach):
            return rt.label
        try:
            rec = self.records.read(rtype, rid)
        except Exception:  # noqa: BLE001
            rec = None
        short = self.short_title(rec) if rec else ""
        if not short:
            return rt.label
        return short if short.casefold().startswith(rt.label.casefold()) else f"{rt.label} {short}"

    def named_by(self, value) -> tuple[str, str]:
        """What one value of a ``people = true`` field names, as (kind, words): ``("role", its name)`` for a role's
        id (everyone who holds it), ``("member", their name)`` for a member's id, else ``("", the value as
        written)``. A role is looked for first, as such a field's readers do."""
        v = str(value or "").strip()
        role = self.db.roles.get(v) if v else None
        if role is not None:
            return "role", str(role.get("name") or v)
        m = self.db.members.get(v) if v else None
        if m is not None:
            return "member", str(m.get("name") or v)
        return "", v

    def active_holders(self, rid: str, *, persons_only: bool = False) -> list[dict]:
        """Members who hold this role and are switched on (people only, for work only a person may do). An agent that
        answers from documents holds roles to read with and is given no work, so it is never among those who hold one;
        an agent with internet access holds a role as any agent does, and what it is given is checked where the work
        is (``web_access.work_barred``)."""
        out = []
        for (_, _, s) in self.authz.read(obj=f"role:{rid}", relation="assignee"):
            try:
                m = self.member(s.split(":", 1)[1])
            except NotFound:
                continue
            if m["status"] == "active" and (m["kind"] == "person" or not persons_only) and self.takes_work(m):
                out.append(m)
        return out

    def empty_roles(self) -> list[str]:
        """Roles some active workflow gives work to that nobody switched on holds."""
        used = {s.role for w in self.workflows() for s in w["workflow"].steps
                if getattr(s, "role", None) and s.kind in ("task", "gate")}
        return sorted(r for r in used if not self.active_holders(r))

    def roles(self) -> list[dict]:
        return [self.role(r["id"]) for r in self.db.roles.find({}, sort=[("name", ASC)], fields=["id"])]

    def can(self, member: dict, relation: str, obj: str) -> bool:
        if member.get("status") != "active":
            return False
        if relation in web_access.WRITE_RELATIONS and self.is_answer_only(member):
            return False  # an agent that only answers holds no write relation, whatever its roles say
        return self.authz.check(member_ref(member["id"]), relation, obj)

    def require(self, member: dict, relation: str, obj: str, what: str) -> None:
        if not self.can(member, relation, obj):
            # stays on the track though a transaction around the refused call (an answer to a mention) is undone by it
            self.db.surviving(lambda: self.track.append(member, "access.denied", obj,
                                                        data={"relation": relation, "what": what}))
            if relation in web_access.WRITE_RELATIONS and self.is_answer_only(member):
                raise Denied(web_access.barred_words(member, what, self.answer_only_why(member)))
            raise Denied(f"{member['name']} may not {what}")

    # ------------------------------------------------------------------ agents with internet access (web_access.py)
    def is_web_agent(self, member: dict | None) -> bool:
        """Whether the member is an agent the pack gives internet access: it writes nothing but its chat reply."""
        return web_access.is_web_agent(getattr(self, "pack", None), member)

    # A document agent (``nova/sources.py``) is the other agent that only answers: it is guarded by the same bottom
    # (``web_barred``), ``can``, the engine, MCP, the API and mentions, now asked as "answers only" (``is_answer_only``)
    # where the question is what it may write, and as "web agent" only where it is about the internet. Its own table is
    # ``agent_source_versions``: it is one from the day its first version is proposed.
    def is_document_agent(self, member: dict | None) -> bool:
        """Whether the member is an agent that answers from documents a policy owner chose. It is a mark on the member's
        own row (``answers_from``), written only when ``approve_custom_agent`` creates the member: no profile
        proposal sets or clears it, a proposal still waiting makes no member answer-only (before approval there is no
        member), and the answer comes from the row in hand, so it costs no query for an ordinary agent and a mark made
        in one process is seen by the next member read in another. A bare ``{"id", "kind"}`` is looked up once."""
        if not member or member.get("kind") != "agent" or not member.get("id"):
            return False
        if "answers_from" not in member and "profile" not in member:
            member = self.db.members.get(member["id"]) or member
        return member.get("answers_from") == sources.ANSWERS_FROM

    def is_answer_only(self, member: dict | None) -> bool:
        """Whether the member writes nothing in Nova but its reply in a chat: an agent with internet access, or one that
        answers from documents."""
        return self.is_web_agent(member) or self.is_document_agent(member)

    def web_comments(self, member: dict | None) -> bool:
        """Whether the member is a web agent the pack lets answer a person's mention with a comment
        (``[internet.comments]``): the one thing an answer-only agent may write besides a chat reply. Never a document
        agent, whatever the pack says."""
        return (web_access.may_comment(getattr(self, "pack", None), member) and not self.is_document_agent(member))

    def hears_mentions(self, member: dict | None) -> bool:
        """Whether a person's ``@`` of this member is answered in a thread: any member but one that only answers (an
        agent with internet access, a document agent), unless the pack lets that web agent comment."""
        return not self.is_answer_only(member) or self.web_comments(member)

    def answer_only_why(self, member: dict | None) -> str:
        return web_access.WHY if self.is_web_agent(member) else sources.WHY

    def takes_work(self, member: dict | None) -> bool:
        """Whether the member may be given workflow work at all: any member but a document agent. An agent with
        internet access is given a step only when it is a draft a person decides on (``web_access.work_barred``)."""
        return not self.is_document_agent(member)

    def web_roles(self) -> frozenset:
        """The roles agents with internet access hold, as this hub's members stand now. A member row holds no roles (they
        live in ``authz``: ``roles_of``), so they are read for the few ids the pack names, and only those that exist
        and are agents."""
        out: set = set()
        for mid in web_access.agent_ids(getattr(self, "pack", None)):
            m = self.db.members.get(mid)
            if m and m.get("kind") == "agent":
                out |= set(self.roles_of(mid))
        return frozenset(out)

    WEB_ROUTES = re.compile(r"/api/items/[\w-]+/(claim|complete|release|thinking|model|internet)")
    WEB_COMMENT_ROUTES = re.compile(r"/api/mentions/mn-[0-9a-f]+/reply")  # not /suggest: it only comments
    WEB_ACK_ROUTE = re.compile(r"/api/items/([\w-]+)/ack")  # only its own mention notice (``web_route_ok`` checks it)

    def web_route_ok(self, member: dict, method: str, path: str) -> bool:
        """Whether an agent that only answers may make this call over the HTTP API: an agent with internet access, the
        calls of a step it holds (the hub still decides each one); never a document agent, and never a decision, a
        take-over or an acknowledgement. An agent the pack lets comment (``web_comments``) may also answer a mention
        (``/api/mentions/<id>/reply``; the hub checks it is its own, and open) and acknowledge its own open mention
        notice (``/api/items/<id>/ack``; checked here, and again by the bottom guard)."""
        if not (self.is_web_agent(member) and not self.is_document_agent(member) and method == "POST"):
            return False
        if self.WEB_ROUTES.fullmatch(path) is not None:
            return True
        if not self.web_comments(member):
            return False
        if self.WEB_COMMENT_ROUTES.fullmatch(path) is not None:
            return True
        ack = self.WEB_ACK_ROUTE.fullmatch(path)  # putting aside its own mention notice, which it can no longer read
        return bool(ack and self.engine.web_mention_ok(ack.group(1), member))

    def web_barred(self, actor: dict, action: str, subject: str = "", run_id: str | None = None) -> None:
        """The bottom of the isolation, called by ``Track.append`` before any event: whatever route reached a write
        (a record, a move, a workflow, work, the outbox, a notice, a mention, a chat to someone else, the API, an MCP
        tool), it is on the track by its actor in the transaction that makes it, so refusing the event here undoes it.
        A web agent's events are its chat reply, its reads, its internet calls and its refusals, and, on an item that
        is a step it may draft (``Engine.web_work_ok``), taking it, answering it, giving it back and saying what its
        model was sent (``web_access.WORK_ACTIONS``); a document agent's, its chat reply, its reads and its use of its
        sources."""
        if actor.get("kind") != "agent":
            return
        web = self.is_web_agent(actor)
        doc = self.is_document_agent(actor)
        on_item = str(subject or "").startswith("item:")
        if web and not doc:
            if action in web_access.ALLOWED_ACTIONS and not (action == "agent.internet" and on_item):
                return
            if action in web_access.WORK_ACTIONS and on_item and self.engine.web_work_ok(subject[5:], actor):
                return
            if action in web_access.MENTION_ACTIONS and self.mentions_answered_by(actor, subject, action):
                return
            if action in ("item.model_used", "notice.acknowledged") and on_item and self.engine.web_mention_ok(
                    subject[5:], actor):
                return  # what its model was sent while it answers its mention notice (said whatever it was), and
                # its putting that notice aside when it can no longer read where it was mentioned
        elif web and action in web_access.ALLOWED_ACTIONS:  # a document agent as well: what it was before
            return
        elif not web and (action in sources.ALLOWED or not doc):
            return
        self.db.surviving(lambda: self.track.append(actor, "access.denied", f"member:{actor['id']}", data={
            "relation": "web_agent" if web else "document_agent", "what": action,
            "why": ("an agent with internet access writes only its chat reply and the draft of a step a person "
                    "decides on" if web else "an agent that answers from documents writes only its chat reply")}))
        raise Denied(web_access.barred_words(actor, f"do this ({action})", self.answer_only_why(actor)))

    def mentions_answered_by(self, actor: dict, subject: str, action: str = "") -> bool:
        """The bottom guard's question for a comment (``web_barred``): whether this web agent is, right now, answering a
        mention a person made of it on this record (``Mentions.reply`` says which one, for the thread it runs in), the
        pack lets it comment, the mention is its own and still open (one answer per mention: once it is answered only
        the events that close it, ``mention.answered`` and ``follow.told``, go on). False for any other comment, reply or
        event, and for what cannot be read: it fails closed."""
        try:
            if not self.web_comments(actor):
                return False
            now = getattr(self.mentions_now, "row", None)
            row = self.db.mentions.get(now["id"]) if now else None
            if row and row.get("answered") and action not in ("mention.answered", "follow.told"):
                return False
            return bool(row and row["member"] == actor["id"] and row["kind"] == "agent" and row["ref"] == subject
                        and row["by"] != actor["id"] and now["agent"] == actor["id"])
        except Exception:  # noqa: BLE001 - what cannot be read is not allowed
            return False

    def may_talk(self, person: dict, agent: dict) -> bool:
        """Whether this person may talk with this agent: any agent, but a document agent only with the roles its
        approved version names (``talk_roles``)."""
        if not self.is_document_agent(agent):
            return True
        ver = self.db.agent_source_versions.find_one({"agent_id": agent["id"], "status": "active"})
        return bool(ver) and bool(set(ver.get("talk_roles") or []) & (set(person.get("roles") or []) | {EVERYONE}))

    def may_read_file(self, member: dict, ref: str, blob: str) -> bool:
        """Whether the member may be shown this file through the record ``ref`` now (``read_file``'s own rule, without
        reading it)."""
        return self._reads_file_in(member, ref, blob)

    def _refuse_web_roles(self, target: dict, roles) -> None:
        try:
            web_access.check_roles(self.pack, target, roles, answer_only=self.is_document_agent(target),
                                   why=sources.WHY)
        except ValueError as exc:
            raise Denied(str(exc)) from None
        if self.is_web_agent(target) and not self.is_document_agent(target):
            self._web_role_problems(target, roles)
        elif target.get("kind") == "agent" and not self.is_document_agent(target):
            self._plain_role_problems(target, roles)

    def _plain_role_problems(self, target: dict, roles) -> None:
        """An agent without internet access may not hold a role a workflow in force names on outside work (words written
        outside the practice): among agents, only one with internet access does it (``web_access.plain_barred``). A pack
        that arrives with its members and workflows in one install is refused whole, whatever the order they come in,
        by ``web_access.check_pack``; this is the refusal for a role given later."""
        flows = {w["workflow"].id: w["workflow"] for w in self.workflows()}
        bad = web_access.plain_role_problems(self.pack, roles, flows, self.web_roles())
        if bad:
            raise Denied(f"{target.get('name') or target['id']} has no internet access, so it cannot hold a role whose "
                         f"work reads words written outside the practice: {bad[0]}. Among agents only one with internet "
                         f"access (which writes nothing) does that work")

    def _web_role_problems(self, target: dict, roles) -> None:
        """Giving an agent that reads outside words a role makes every step of that role in every workflow in force
        outside work: each such workflow must lead what it writes to a person (``web_access.work_problems``)."""
        roles = set(roles)
        held = self.web_roles() | roles
        for w in self.workflows():
            wf = w["workflow"]
            if not any(s.role in roles for s in wf.steps):
                continue
            bad = web_access.problems_in(self, wf, held)
            if bad:
                raise Denied(f"{target.get('name') or target['id']} has internet access, so it cannot hold a role "
                             f"whose work does not lead what it writes to a person first: the workflow {wf.title} "
                             f"({bad[0]})")

    def is_policy_owner(self, member: dict) -> bool:
        return self.can(member, "policy_owner", "practice:main")

    def policy_owners_words(self) -> str:
        """Who is a policy owner in this practice, as a refusal says it: a policy owner, then the roles that grant it
        ("someone who holds the Director role") and the people it is given to by name, as the grants say, never a
        title another practice uses."""
        tuples = self.authz.read(obj="practice:main", relation="policy_owner")
        roles = sorted({self._role_name(t[2].removeprefix("role:").removesuffix("#assignee")) for t in tuples
                        if t[2].startswith("role:") and self._role_known(t[2].removeprefix("role:").removesuffix("#assignee"))})
        people = sorted({m["name"] for t in tuples if t[2].startswith("member:")
                         for m in [self.db.members.get(t[2].removeprefix("member:"))] if m and m.get("status") == "active"})
        who = []
        if roles:
            who.append("someone who holds the " + roles[0] + " role" if len(roles) == 1 else
                       "someone who holds one of the roles " + ", ".join(roles))
        if people:
            who.append(", ".join(people))
        return "a policy owner" + (f" ({' or '.join(who)})" if who else "")

    def subject_word(self, ref: str | None = None) -> str:
        """The practice's own word for whom its work is about, in lower case, for sentences: the ``label`` of the
        ``[[subjects]]`` that ``ref`` (a record, or its type) is one of, else of its main subject; "person" without
        a pack."""
        t = str(ref or "").split("/", 1)[0]
        decl = self.pack and (next((sd for sd in self.pack.subjects if t and self.is_a(t, sd["type"])), None)
                              or self.pack.subject)
        label = (decl or {}).get("label") or "person"
        return label if label[:2].isupper() else label.lower()

    def _create_member(self, actor: dict, m: dict, cause: int | None = None, *, answers_from: str = "") -> dict:
        kind = m.get("kind", "person")
        if kind not in ("person", "agent", "service"):
            raise Invalid(f"a member is a person, an agent or a service, not {kind!r}")
        if not m.get("id") or not m.get("name"):
            raise Invalid("a member needs an id and a name")
        if self.db.members.exists({"_id": m["id"]}):
            raise Invalid(f"there is already a member {m['id']!r}")
        sponsor = m.get("sponsor")
        if kind != "person":
            if not sponsor:
                raise Invalid("an agent or service needs a sponsor: the person accountable for it")
            sp = self.member(sponsor)
            if sp["kind"] != "person" or sp["status"] != "active":
                raise Invalid("an agent's sponsor is an active person")
        profile = dict(m.get("profile", {}) or {})
        if kind == "agent":
            if not str(profile.get("model") or "").strip():  # every agent names the model it answers with
                profile["model"] = default_model()
            profile.setdefault("max_risk", "low")
            profile.setdefault("skills", [])
            if profile["max_risk"] not in RISK_ORDER:
                raise Invalid("max_risk is low, medium or high")
        roles = list(m.get("roles", []))
        known = set(self.db.roles.distinct("_id"))
        for r in roles:
            if r not in known:
                raise Invalid(f"there is no role {r!r}")
        if kind == "agent":
            self._refuse_web_roles({"id": m["id"], "kind": kind, "name": m["name"]}, roles)
            who = {"id": m["id"], "kind": kind, "answers_from": answers_from}
            if self.is_answer_only(who) and profile.get("direct_writes"):
                raise Invalid(web_access.barred_words(m, "write directly", self.answer_only_why(who)))
        with self.db:
            self.db.members.insert({"_id": m["id"], "id": m["id"], "kind": kind, "name": m["name"],
                                    "title": m.get("title", ""), "email": m.get("email", ""), "sponsor": sponsor,
                                    "status": "active", "profile": profile, "created_at": utcnow(),
                                    **({"answers_from": answers_from} if answers_from else {})})
            tuples = [(f"role:{r}", "assignee", member_ref(m["id"])) for r in roles]
            if kind == "person":
                tuples.append((f"role:{EVERYONE}", "assignee", member_ref(m["id"])))
            if sponsor:
                tuples.append((member_ref(m["id"]), "sponsor", member_ref(sponsor)))
            self.authz.write(tuples)
            self.track.append(actor, "member.added", member_ref(m["id"]), cause=cause,
                              data={"kind": kind, "name": m["name"], "roles": roles, "sponsor": sponsor,
                                    "profile": profile})
            if kind == "agent":  # its profile is a versioned record from the start: version 1 is what it was added with
                self._record_profile(actor, m["id"], profile, "added with the agent")
        return self.member(m["id"])

    def add_member(self, actor: dict, m: dict) -> dict:
        """A new member. A role that approves changes or manages members is only requested: another policy owner
        gives it (``approve_roles``)."""
        self.require(actor, "member_admin", "practice:main", "add members")
        if m.get("kind", "person") != "person" and m.get("sponsor") == actor["id"]:
            raise Denied(f"{actor['name']} may not add an agent or service sponsored by themselves: its sponsor issues "
                         "its credentials, so another person sponsors it")
        roles = list(m.get("roles", []) or [])
        held_back = self.held_back_roles(actor, m.get("kind", "person"))
        plain = [r for r in roles if r not in held_back]
        asked = dict(m.get("profile") or {}) if m.get("kind") == "agent" else {}
        if asked:  # a new agent may do nothing yet: the skills and risk it asks for are proposed, like any change
            asked = self._check_profile({"max_risk": "low", "skills": [], **asked}, m.get("id") or "")
            asked.setdefault("model", default_model())
            # nor does it start on a model off the premises: that is proposed too, for another person to approve
            start = default_model() if self.off_premises(asked["model"]) else asked["model"]
            m = {**m, "profile": {"model": start, "max_risk": "low", "skills": []}}
        with self.db:
            out = self._create_member(actor, {**m, "roles": plain})
            if len(plain) != len(roles):
                self.set_roles(actor, out["id"], roles)
            if asked and asked != self.member(out["id"])["profile"]:
                self.propose_agent_profile(actor, out["id"], asked, "what it was added to do")
        return self.member(out["id"])

    def _role_name(self, rid: str) -> str:
        return self.role(rid)["name"] if self._role_known(rid) else rid

    def _tell_approvers(self, actor: dict, cause: int, exclude: set, title: str, summary: str, href: str,
                        waits: str = "") -> list[str]:
        """A notice, on their work, to each active policy owner who may approve what is waiting: never the one who
        asked (``actor``) nor anyone in ``exclude`` (the member it is for, others who asked, reviewers). ``waits``
        names what waits (``profile:<agent>``, ``agent:<agent>``, ``roles:<member>``, ``module:<id>``): every notice of
        it is closed, for every approver, when it is approved, declined, withdrawn or replaced (``_settle_approval``)."""
        from .engine import _item_doc, _new_id, home_run
        who = [m for m in self.members("person") if m["status"] == "active" and m["id"] != actor.get("id")
               and m["id"] not in exclude and self.is_policy_owner(m)]
        if not who:
            return []
        run_id = home_run(self, APPROVAL_WORKFLOW, title=title, started_by=actor["id"], cause=cause,
                          ctx={"waiting": cause})
        items = []
        for m in who:
            item_id = _new_id("item")
            self.db.items.insert(_item_doc(
                self, id=item_id, run_id=run_id, step_id="look", kind="notice", role=None, assignee=m["id"],
                persons_only=1, status="open", cause=cause, title=title,
                output={"summary": summary, "where": href, **({"waits": waits} if waits else {})}))
            items.append(item_id)
        self.track.append(actor, "approval.owners_told", "practice:main", cause=cause,
                          data={"told": [m["id"] for m in who], "items": items})
        return items

    def _settle_approval(self, waits: str) -> None:
        """What waited for a policy owner's approval has been decided (or replaced): its notices are answered, whoever
        got them and whoever decided, so none stays on anyone's work as to do."""
        self.db.items.update({"kind": "notice", "status": {"$in": ["open", "claimed"]}, "output.waits": waits},
                             {"$set": {"status": "done", "updated_at": utcnow()}}, many=True)

    def waiting_approvals(self, actor: dict) -> list[dict]:
        """What waits for a second policy owner that ``actor`` may approve: role changes, agents' profiles and
        reviewed modules not yet in force. ``[{"what", "by", "at", "href"}]``, oldest first. Empty for anyone who is
        not a policy owner."""
        if actor.get("kind") != "person" or actor.get("status") != "active" or not self.is_policy_owner(actor):
            return []
        out = []
        for row in self.db.settings.find({"_id": {"$regex": "^role_request:"}}):
            req, mid = row["value"] or {}, row["_id"].removeprefix("role_request:")
            target = self.db.members.get(mid)
            if (not target or target["status"] != "active"
                    or actor["id"] in {req.get("by"), mid, *req.get("asked_by", [])}):
                continue
            roles = ", ".join(self._role_name(r) for r in req.get("roles") or []) or "no roles"
            out.append({"what": f"{target['name']} to hold {roles}", "by": req.get("by"), "at": req.get("at") or "",
                        "href": f"/team/{mid}"})
        for row in self.db.agent_profile_versions.find({"status": "proposed"}):
            target = self.db.members.get(row["agent_id"])
            if not target or row["author"] == actor["id"]:
                continue
            out.append({"what": f"Version {row['version']} of what {target['name']} may do", "by": row["author"],
                        "at": row["created_at"], "href": f"/team/{row['agent_id']}"})
        for row in self.db.agent_source_versions.find({"status": "proposed"}):
            if row["author"] == actor["id"]:
                continue
            out.append({"what": (f"The agent {row['name']}, to answer from {len(row['sources'])} source(s)"
                                 if row["based_on"] is None else f"Version {row['version']} of the agent {row['name']}"),
                        "by": row["author"], "at": row["created_at"], "href": f"/agents/{row['agent_id']}"})
        latest: dict = {}
        for ev in self.track.trusted({"action": "module.code_approved"}, sort=[("seq", ASC)]):
            latest[ev["data"]["module"]] = ev
        for mid, ev in latest.items():
            digest = ev["data"].get("digest")
            if digest == self._module_digest(mid) or actor["id"] in self.module_code_reviewers(mid, digest):
                continue
            out.append({"what": f"The {mid.replace('-', ' ')} module, version {ev['data'].get('version')}, to put into force",
                        "by": ev["actor"], "at": ev["at"], "href": f"/modules/{mid}"})
        return sorted(out, key=lambda x: x["at"])

    def privileged_roles(self) -> set[str]:
        """Roles whose holders approve changes or manage members."""
        return {t[2].removeprefix("role:").removesuffix("#assignee")
                for rel in ("policy_owner", "member_admin")
                for t in self.authz.read(obj="practice:main", relation=rel) if t[2].startswith("role:")}

    def role_request(self, mid: str) -> dict | None:
        return self.db.get_setting(f"role_request:{mid}")

    def restricted_classes(self) -> set[str]:
        """Data classes an agent or service is given access to only with a second policy owner's approval: every
        class, unless the pack marks it ``restricted = false`` (a practice's opening hours, say)."""
        open_ = {d["id"] for d in (self.pack.all_data_classes() if self.pack else []) if d.get("restricted") is False}
        return set(self.db.data_classes.distinct("_id")) - open_

    def data_roles(self) -> set[str]:
        """Roles that read or write a restricted data class. Giving one to an agent or a service is approved by a
        second policy owner, so that a member admin cannot give a puppet access they would not get themselves."""
        return {t[2].removeprefix("role:").removesuffix("#assignee")
                for dc in self.restricted_classes() for rel in ("reader", "writer")
                for t in self.authz.read(obj=f"data_class:{dc}", relation=rel) if t[2].startswith("role:")}

    _reach_local = threading.local()  # per thread: a page served in another thread never reads this one's

    @property
    def _reach_memo(self) -> dict | None:
        return getattr(self._reach_local, "memo", None)

    @_reach_memo.setter
    def _reach_memo(self, value: dict | None) -> None:
        self._reach_local.memo = value

    @contextmanager
    def reach_memo(self):
        """Within it, what roles reach (``beyond_roles``) is read once per actor: for a page or a sweep that asks
        about many members (every policy owner, every agent), not once per question."""
        if self._reach_memo is not None:
            yield
            return
        self._reach_memo = {}
        try:
            yield
        finally:
            self._reach_memo = None

    def _role_reach_grants(self) -> dict[tuple, set]:
        """The role grants that reach restricted data: (relation, object) -> the roles granted it. Read from those
        objects only (each restricted class, and the practice's break_glass), never the whole tuple store."""
        memo = self._reach_memo
        if memo is not None and "grants" in memo:
            return memo["grants"]
        out: dict[tuple, set] = {}
        objs = [(rel, f"data_class:{dc}") for dc in sorted(self.restricted_classes()) for rel in ("reader", "writer")]
        for rel, obj in [*objs, ("break_glass", "practice:main")]:
            for _, _, sub in self.authz.read(obj=obj, relation=rel):
                if sub.startswith("role:") and sub.endswith("#assignee"):
                    out.setdefault((rel, obj), set()).add(sub.removeprefix("role:").removesuffix("#assignee"))
        if memo is not None:
            memo["grants"] = out
        return out

    def beyond_roles(self, actor: dict) -> set[str]:
        """Roles that reach further than the actor does themselves: reading or writing a restricted data class they
        may not, or opening what a patient asked to withhold. Giving one to anyone waits for a second policy owner,
        so a member admin never reaches a patient's file through an account they hand out (a person's included)."""
        memo = self._reach_memo
        key = ("beyond", actor.get("id"), actor.get("status"))
        if memo is not None and key in memo:
            return set(memo[key])
        out = set()
        for (rel, obj), roles in self._role_reach_grants().items():
            if roles - out and not self.can(actor, rel, obj):
                out |= roles
        if memo is not None:
            memo[key] = set(out)
        return out

    def held_back_roles(self, actor: dict, kind: str = "person") -> set[str]:
        """Roles the actor's say alone does not give a member of this kind: a second policy owner approves them."""
        return (self.privileged_roles() | self.beyond_roles(actor)
                | (self.data_roles() if kind != "person" else set()))

    def reach_beyond(self, actor: dict, mid: str, roles: set | None = None) -> list[str]:
        """What the member reaches that the actor does not themselves, as names: their roles (or ``roles``, say a
        change waiting for approval too) beyond the actor's reach, and restricted data granted to them directly.
        Whoever issues a member's credential, or sponsors an agent, can act as it: they must reach as far."""
        target = self.member(mid)
        held = set(target["roles"]) if roles is None else set(roles)
        out = [self.role(r)["name"] if self._role_known(r) else r for r in sorted(held & self.beyond_roles(actor))]
        rclasses = self.restricted_classes()
        for obj, rel, _ in self.authz.read(subject=member_ref(mid)):
            if (rel in ("reader", "writer") and obj.startswith("data_class:")
                    and obj.removeprefix("data_class:") in rclasses and not self.can(actor, rel, obj)):
                out.append(f"{rel} of {obj.removeprefix('data_class:')}")
        # and a directive that lets the member see what it keeps from the actor: acting as the member would open
        # the file the subject kept from them
        if self.restrictions.allows_beyond(target, actor):
            out.append(f"a file whose directive keeps it from {actor.get('name') or actor['id']}")
        return list(dict.fromkeys(out))

    def sponsors_out_of_reach(self) -> list[dict]:
        """Switched-on agents and services whose sponsor does not reach what they do (``reach_beyond`` not empty):
        ``[{"id", "sponsor", "beyond": [...]}]``. A pack upgrade or a module that widens a role's grants, or a hub
        set up before the rule, can leave one; a member admin names a sponsor who reaches as far."""
        out = []
        with self.reach_memo():
            for m in self.members():
                if m["kind"] == "person" or m["status"] != "active":
                    continue
                sp = self.db.members.get(m.get("sponsor") or "")
                beyond = self.reach_beyond(sp, m["id"]) if sp else ["no sponsor"]
                if beyond:
                    out.append({"id": m["id"], "sponsor": m.get("sponsor") or "", "beyond": beyond})
        return out

    def reach_sweep(self, actor: dict | None, why: str) -> dict:
        """After grants widen (a pack upgrade, a module installed or upgraded) and when the hub starts: end the
        credentials whose issuer no longer reaches as far (``credentials_within_reach``), and put on the track the
        agents and services whose sponsor does not reach them, so nothing of it goes unreported."""
        actor = actor or {"id": "hub", "kind": "automation", "name": "Nova"}
        with self.reach_memo():
            ended = self.credentials_within_reach(actor, why)
            out_of_reach = self.sponsors_out_of_reach()
        if ended or out_of_reach:
            self.track.append(actor, "access.reach_checked", "practice:main",
                              data={"why": why, "credentials_ended": ended, "sponsors_out_of_reach": out_of_reach})
        return {"credentials_ended": ended, "sponsors_out_of_reach": out_of_reach}

    def credentials_within_reach(self, actor: dict, why: str) -> list[str]:
        """End every credential whose issuer no longer reaches as far as its holder: after someone's roles are taken
        away, or a directive starts allowing a member it keeps from their issuer. An agent's or service's tokens end
        when its sponsor falls short (a member admin names a sponsor who reaches as far, who issues new ones); a
        person's passphrase set with a code from someone who falls short is cleared, with their tokens and sessions
        (a policy owner who reaches as far issues a new code). Returns the names of the members affected."""
        hit = []
        with self.reach_memo():
            self._credentials_sweep(actor, why, hit)
        return hit

    def _credentials_sweep(self, actor: dict, why: str, hit: list) -> None:
        for m in self.members():
            if m["status"] != "active":
                continue
            if m["kind"] != "person":
                sp = self.db.members.get(m.get("sponsor") or "")
                if (sp and self.db.tokens.find_one({"member": m["id"], "revoked": 0})
                        and self.reach_beyond(sp, m["id"])):
                    self._revoke_all(actor, m["id"], f"its sponsor no longer reaches what it does ({why})")
                    hit.append(m["name"])
                continue
            row = self.db.passphrases.get(m["id"]) or {}
            issuer = self.db.members.get(row.get("issued_by") or "")
            if issuer and issuer["id"] != m["id"] and self.reach_beyond(issuer, m["id"]):
                self._clear_passphrase(actor, m["id"], f"set with a setup code from someone who no longer reaches "
                                                      f"what they do ({why})")
                hit.append(m["name"])

    def _clear_passphrase(self, actor: dict, mid: str, why: str) -> None:
        self.db.passphrases.delete({"_id": mid})
        self._revoke_all(actor, mid, why)  # tokens made while it was in force too, and its sessions
        self.end_sessions(mid)
        self.track.append(actor, "credential.passphrase_cleared", member_ref(mid), data={"why": why})

    def _request_for(self, actor: dict, mid: str, **change) -> dict:
        """Put a change into the member's waiting role request, keeping everyone who asked: none of them approves
        it."""
        req = self.role_request(mid) or {}
        asked = list(dict.fromkeys([*req.get("asked_by", [req["by"]] if req.get("by") else []), actor["id"]]))
        req = {**req, **change, "by": actor["id"], "asked_by": asked, "at": utcnow()}
        if "roles" not in req:
            req["roles"] = sorted(self.member(mid)["roles"])
        self.db.set_setting(f"role_request:{mid}", req)
        return req

    def set_roles(self, actor: dict, mid: str, roles: list[str]) -> dict:
        """Change a member's roles. Taking roles away, or giving ordinary ones, applies now; giving a role that
        approves changes or manages members waits for a second policy owner (two people for every change).

        A policy owner who does not manage members may ask too: then the whole change waits for a second policy
        owner. Two policy owners together are the practice's way back when its only member admin is gone."""
        admin = self.can(actor, "member_admin", "practice:main")
        if not admin and not (actor.get("kind") == "person" and self.is_policy_owner(actor)):
            self.require(actor, "member_admin", "practice:main", "change roles")
        target = self.member(mid)
        if target["id"] == actor["id"]:
            raise Denied("nobody changes their own roles")
        known = set(self.db.roles.distinct("_id"))
        roles = list(dict.fromkeys(roles))
        bad = [r for r in roles if r not in known]
        if bad:
            raise Invalid(f"there is no role {', '.join(bad)}")
        before = set(target["roles"])
        wanted = set(roles)
        if wanted - before:
            self._refuse_web_roles(target, wanted)  # refused when asked, not only when approved
        raised = (wanted - before) & self.privileged_roles()
        if raised and target["kind"] != "person":
            raise Invalid("only a person may hold a role that approves changes or manages members")
        # an agent or service reaching restricted data, or anyone reaching further than the one asking: a second
        # policy owner approves
        raised = (wanted - before) & self.held_back_roles(actor, target["kind"])
        if not admin:  # two policy owners together: all of it waits for the second
            raised = wanted ^ before
            if not raised:
                return target
        with self.db:
            if raised:
                req = self._request_for(actor, mid, roles=sorted(wanted))
                self._settle_approval(f"roles:{mid}")  # a new request replaces the one that waited
                seq = self.track.append(actor, "member.roles_requested", member_ref(mid),
                                        data={"roles": sorted(wanted), "needs_approval": sorted(raised),
                                              **({} if admin else {"by_policy_owners": True})})
                self._tell_approvers(actor, seq, {mid, *req.get("asked_by", [])},
                                     f"Roles for {target['name']} wait for your approval",
                                     f"{actor.get('name') or actor['id']} asked that {target['name']} hold "
                                     f"{', '.join(self._role_name(r) for r in sorted(wanted)) or 'no roles'}. A "
                                     f"second policy owner approves it, or declines it, on {target['name']}'s page "
                                     f"in the team.", f"/team/{mid}", waits=f"roles:{mid}")
                if not admin:
                    return self.member(mid)
                wanted -= raised  # the rest applies now
            else:
                self.db.del_setting(f"role_request:{mid}")
            self._apply_roles(actor, mid, before, wanted)
        return self.member(mid)

    def approve_roles(self, actor: dict, mid: str) -> dict:
        """A second policy owner gives the roles another member admin (or policy owner) asked for."""
        self.require(actor, "policy_owner", "practice:main", "approve a role change")
        req = self.role_request(mid)
        if not req:
            raise Invalid("there is no role change waiting for approval")
        if actor["id"] in {req["by"], mid, *req.get("asked_by", [])}:
            raise Denied("a role change is approved by a policy owner other than the one who asked, and not by the "
                         "member it is for")
        target = self.member(mid)
        if target["status"] != "active":
            raise Invalid(f"{target['name']} is switched off")
        with self.db:
            self.db.del_setting(f"role_request:{mid}")
            self._settle_approval(f"roles:{mid}")
            self._apply_roles(actor, mid, set(target["roles"]), set(req["roles"]), approved_from=req["by"])
        return self.member(mid)

    def withdraw_roles(self, actor: dict, mid: str) -> None:
        if not self.is_policy_owner(actor):
            self.require(actor, "member_admin", "practice:main", "withdraw a role change")
        with self.db:
            if self.role_request(mid):
                self.db.del_setting(f"role_request:{mid}")
                self._settle_approval(f"roles:{mid}")
                self.track.append(actor, "member.roles_withdrawn", member_ref(mid))

    def _apply_roles(self, actor: dict, mid: str, before: set, after: set, approved_from: str | None = None) -> None:
        if before == after:
            return
        with self.db:
            owners, admins = self.policy_owner_count(), len(self.member_admins())
            # every refusal before the first authz write: an external authorizer (OpenFGA) does not roll back with
            # the database, so a refusal after it would leave the roles granted there
            target = self.member(mid)
            if after - before:
                self._refuse_web_roles(target, after)  # an agent with internet access is given no role that writes
            if target["status"] == "active" and target["kind"] == "person":
                def lose(rel):
                    return self.can(target, rel, "practice:main") and not self._held_through(mid, rel, after)
                self._keep_a_policy_owner(owners, now=owners - (1 if lose("policy_owner") else 0))
                self._keep_a_member_admin(admins, now=admins - (1 if lose("member_admin") else 0))
            if after - before and target["kind"] != "person":
                self._sponsor_reaches(target, after - before)
            self.authz.delete([(f"role:{r}", "assignee", member_ref(mid)) for r in before - after])
            self.authz.write([(f"role:{r}", "assignee", member_ref(mid)) for r in after - before])
            self._keep_a_policy_owner(owners)
            self._keep_a_member_admin(admins)
            if after - before:
                self._credentials_within_reach(actor, mid, after - before)
            if before - after:  # whoever lost roles may no longer reach what they sponsor, or gave a code for
                self.credentials_within_reach(actor, f"{self.member(mid)['name']}'s roles changed")
            self.track.append(actor, "member.roles_changed", member_ref(mid),
                              data={"added": sorted(after - before), "removed": sorted(before - after),
                                    **({"asked_by": approved_from} if approved_from else {})})

    def _held_through(self, mid: str, rel: str, roles: set) -> bool:
        """Whether the member would still hold ``rel`` on the practice holding exactly ``roles``: granted to them
        directly, or through one of those roles (``owner`` implies both practice relations)."""
        sets = {member_ref(mid), *(f"role:{r}#assignee" for r in roles)}
        return any(t[2] in sets for r in (rel, "owner") for t in self.authz.read(obj="practice:main", relation=r))

    def _sponsor_reaches(self, target: dict, added: set) -> None:
        sp = self.db.members.get(target.get("sponsor") or "")
        if sp and sp["id"] != target["id"] and self.reach_beyond(sp, target["id"], added):
            raise Invalid(f"{target['name']}'s sponsor does not reach what those roles reach: name a sponsor who "
                          f"does first (whoever sponsors it issues its credentials and can act through it)")

    def _credentials_within_reach(self, actor: dict, mid: str, added: set) -> None:
        """A member given roles that reach further than whoever issued their credential: that credential ends.
        A person's passphrase set with a setup code from such an issuer is cleared (and unused codes from them
        superseded), so a policy owner who reaches as far issues a fresh one; an agent's sponsor must reach as far
        as the agent, so its tokens end and the approval is refused while its sponsor does not."""
        target = self.member(mid)

        def short(who):  # the same rule as at issue time: reach_beyond, direct grants and directives included
            if not who or who == mid:
                return False
            m = self.db.members.get(who)
            return bool(m) and bool(self.reach_beyond(m, mid, added))
        if target["kind"] != "person":
            self._sponsor_reaches(target, added)
            return
        for row in self.db.setup_codes.find({"member": mid, "used_at": None}):
            if short(row.get("issued_by")):
                self.db.setup_codes.set(row["code_hash"], {"used_at": "superseded " + utcnow()})
        row = self.db.passphrases.get(mid)
        if row and short(row.get("issued_by")):
            self._clear_passphrase(actor, mid, "set with a setup code from someone who does not reach the roles now "
                                               "given: a policy owner who does issues a new one")

    MIN_POLICY_OWNERS = 2  # every change is approved by a second person, so it takes two to approve anything

    def policy_owner_count(self) -> int:
        """Active people who are policy owners."""
        return sum(1 for m in self.members("person") if m["status"] == "active" and self.is_policy_owner(m))

    def _keep_a_policy_owner(self, before: int | None = None, *, now: int | None = None) -> None:
        """Changes are approved by a second policy owner, so a practice needs two. Refuse whatever takes it below two
        (or leaves it with none). With fewer than two, the server holder adds one: ``nova owners recover``.
        ``now``: the count a change would leave, checked before it is written."""
        now = self.policy_owner_count() if now is None else now
        if now == 0:
            raise Invalid("that would leave the practice with no active policy owner to approve changes")
        if before is not None and now < before and now < self.MIN_POLICY_OWNERS:
            raise Invalid(f"that would leave the practice with {now} active policy owner; changes need a second one "
                          f"to approve them. Give another person a policy owner's role first")

    def recover_policy_owner(self, mid: str, reason: str = "") -> dict:
        """The recovery path when fewer than two active policy owners are left (one left, was ill, or locked the
        other out): whoever holds the server and the track's secret makes an active person a policy owner. The
        track records that the server holder did it, not a member."""
        if not self.track.holds_secret():
            raise Denied("this server does not hold the secret that sealed the track: set NOVA_SECRET to it")
        target = self.member(mid)
        if target["kind"] != "person" or target["status"] != "active":
            raise Invalid("a policy owner is an active person")
        if self.is_policy_owner(target):
            raise Invalid(f"{target['name']} is already a policy owner")
        if self.policy_owner_count() >= self.MIN_POLICY_OWNERS:
            raise Denied("the practice has two active policy owners: a member admin asks and a second policy owner "
                         "approves (nova member roles / approve-roles)")
        def granted(rel):
            return {t[2].removeprefix("role:").removesuffix("#assignee")
                    for t in self.authz.read(obj="practice:main", relation=rel) if t[2].startswith("role:")}
        owner_roles = granted("policy_owner")
        # the role that approves changes and does not also manage members, if the practice has one
        role = (sorted(owner_roles - granted("member_admin")) or sorted(owner_roles) or [None])[0]
        holder = {"id": "server-holder", "kind": "installer"}
        with self.db:
            if role:
                self.authz.write([(f"role:{role}", "assignee", member_ref(mid))])
            else:
                self.authz.write([("practice:main", "policy_owner", member_ref(mid))])
            self.db.del_setting(f"role_request:{mid}")
            self.track.append(holder, "member.owner_recovered", member_ref(mid),
                              data={"role": role, "reason": reason, "by": "the holder of the server and its secret",
                                    "policy_owners_before": self.policy_owner_count() - 1})
        return {**self.member(mid), "role": role or "policy_owner"}

    # ------------------------------------------------------------------ someone to manage members
    def member_admins(self) -> list[dict]:
        """Switched-on people who manage members (add people, change roles, switch someone off)."""
        return [m for m in self.members("person") if m["status"] == "active" and self.can(m, "member_admin", "practice:main")]

    def member_admin_warning(self) -> str | None:
        """What to tell a practice that has only one person (or nobody) who manages members."""
        admins = self.member_admins()
        if len(admins) == 1:
            return (f"{admins[0]['name']} is the only person who manages members. If they leave, another policy owner "
                    f"asks to switch them off, and a second one approves (or, with no second one, whoever holds the "
                    f"server: nova owners approve-switch-off); two policy owners together then give the role to "
                    f"someone else. Give a second person a role that manages members.")
        if not admins:
            return ("Nobody switched on manages members. Two policy owners together can give someone a role that "
                    "does: one asks, the other approves.")
        return None

    def _keep_a_member_admin(self, before: int, *, now: int | None = None) -> None:
        """Refuse whatever leaves the practice with nobody who manages members (it had someone before)."""
        if before and not (len(self.member_admins()) if now is None else now):
            raise Invalid("that would leave nobody who manages members (adds people, changes roles, switches someone "
                          "off): give another person a role that manages members first")

    # ------------------------------------------------------------------ the off switch
    def dependents(self, mid: str) -> list[dict]:
        """The switched-on agents and services a person sponsors. They stop with their sponsor, and their credentials
        end for good, unless each is handed to a new sponsor first: what the switch-off form shows and asks about."""
        target = self.member(mid)
        if target["kind"] != "person":
            return []
        rows = [self.member(r["id"]) for r in self.db.members.find({"sponsor": mid, "status": "active"},
                                                                   sort=[("name", ASC)], fields=["id"])]
        going = {mid} | {m["id"] for m in rows}
        out = []
        for m in rows:
            out.append({"id": m["id"], "name": m["name"], "kind": m["kind"], "roles": m["roles"],
                        "credentials": self.db.tokens.count({"member": m["id"], "revoked": 0}),
                        "only_holder_of": [r for r in m["roles"]
                                           if not [h for h in self.active_holders(r) if h["id"] not in going]]})
        return out

    def _dependents_plan(self, target: dict, hand_over: dict | None, stop) -> dict:
        """What becomes of each agent or service the target sponsors: handed to a new sponsor, or stopped, each one
        chosen. Nothing stops without someone saying so."""
        deps = self.dependents(target["id"])
        hand_over = {str(k): str(v) for k, v in (hand_over or {}).items() if v}
        ids = {d["id"] for d in deps}
        if stop is True or stop == "all":
            stop = [d["id"] for d in deps if d["id"] not in hand_over]
        stop = [str(x) for x in (stop or [])]
        problems = [f"{x} is not an agent or service {target['name']} sponsors" for x in [*hand_over, *stop]
                    if x not in ids]
        problems += [f"{x} is both handed over and stopped" for x in set(hand_over) & set(stop)]
        for aid, sp in hand_over.items():
            new = self.db.members.get(sp)
            if not new or new["kind"] != "person" or new["status"] != "active" or sp == target["id"]:
                problems.append(f"{aid}: a new sponsor is a switched-on person other than {target['name']}")
            elif aid in ids and self.reach_beyond(new, aid):
                problems.append(f"{aid}: {new['name']} does not reach what it does "
                                f"({', '.join(self.reach_beyond(new, aid))}): name a sponsor who does")
        undecided = [d for d in deps if d["id"] not in hand_over and d["id"] not in stop]
        for d in undecided:
            what = [f"{d['credentials']} live credential{'s' if d['credentials'] != 1 else ''} end for good"
                    if d["credentials"] else "", f"nobody else holds {', '.join(d['only_holder_of'])}"
                    if d["only_holder_of"] else ""]
            problems.append(f"{d['name']} stops" + (f" ({'; '.join(w for w in what if w)})" if any(what) else "")
                            + ": hand it to a new sponsor, or say that it may stop")
        if problems:
            names = ", ".join(d["name"] for d in deps)
            raise Invalid(f"{target['name']} sponsors {names}: choose a new sponsor for each, or say that it stops",
                          problems)
        return {"hand_over": hand_over, "stop": stop}

    def set_status(self, actor: dict, mid: str, status: str, reason: str = "", *, hand_over: dict | None = None,
                   stop=None) -> dict:
        """Disable (the off switch) or re-enable a member. An agent's sponsor may switch it off; turning anyone on,
        or off a person, takes a member admin (or two policy owners: ``request_switch_off``).

        A person who sponsors agents or services is switched off only once each of them is handed to a new sponsor
        (``hand_over``: agent -> person) or stops by choice (``stop``: their ids, or ``"all"``)."""
        target = self.member(mid)
        if status not in ("active", "disabled"):
            raise Invalid("status is active or disabled")
        is_sponsor = target["sponsor"] == actor["id"]
        if not (self.can(actor, "member_admin", "practice:main") or (is_sponsor and status == "disabled")):
            raise Denied(f"{actor['name']} may not {'disable' if status == 'disabled' else 'enable'} {target['name']}"
                         + (": two policy owners together may (one asks, the other approves)"
                            if status == "disabled" and self.is_policy_owner(actor) else ""))
        if status == "active" and target["kind"] != "person":
            sp = self.member(target["sponsor"])
            if sp["status"] != "active":
                raise Invalid(f"{target['name']}'s sponsor {sp['name']} is not active: give it a new sponsor first")
        plan = self._dependents_plan(target, hand_over, stop) if status == "disabled" else None
        return self._switch(actor, target, status, reason, plan)

    def _switch(self, actor: dict, target: dict, status: str, reason: str, plan: dict | None,
                asked_by: str | None = None, keep: bool = True) -> dict:
        mid = target["id"]
        # the roles held by whoever goes off: this member, and the agents that stop with them
        going = [target] + [self.member(a) for a in (plan or {}).get("stop", [])]
        had = [r for r in dict.fromkeys(r for m in going for r in m["roles"]) if self.active_holders(r)]
        with self.db:
            released = self._set_status(actor, target, status, reason, plan, asked_by, keep)
        out = self.member(mid)
        out["roles_left_empty"] = [r for r in had if not self.active_holders(r)] if status == "disabled" else []
        out["released"] = released or []
        out["stopped"] = list((plan or {}).get("stop") or [])
        out["handed_over"] = dict((plan or {}).get("hand_over") or {})
        return out

    def _set_status(self, actor: dict, target: dict, status: str, reason: str, plan: dict | None = None,
                    asked_by: str | None = None, keep: bool = True) -> list[str]:
        mid = target["id"]
        plan = plan or {"hand_over": {}, "stop": []}
        owners, admins = self.policy_owner_count(), len(self.member_admins())
        for aid, sp in plan["hand_over"].items():  # handed over while their sponsor is still on: they never stop
            self._move_sponsor(actor, aid, sp, f"handed over when {target['name']} was switched off")
        self.db.members.set(mid, {"status": status})
        if status == "disabled" and target["kind"] == "person" and keep:
            self._keep_a_policy_owner(owners)
            self._keep_a_member_admin(admins)
        data = {"reason": reason}
        if status == "disabled" and target["kind"] == "person" and (plan["hand_over"] or plan["stop"]):
            data.update(handed_over=plan["hand_over"], stopped=plan["stop"])
        if asked_by:
            data["asked_by"] = asked_by
        self.track.append(actor, "member.disabled" if status == "disabled" else "member.enabled", member_ref(mid),
                          data=data)
        released: list[str] = []
        if status == "disabled":
            # switching someone off ends their credentials for good: switching them on again does not revive them
            self._revoke_all(actor, mid, "switched off")
            if target["kind"] == "person":  # the agents chosen to stop with their sponsor stop until re-sponsored
                for agent in self.db.members.find({"sponsor": mid, "status": "active"}, fields=["id"]):
                    if agent["id"] not in plan["stop"]:  # nothing stops that nobody chose to stop
                        raise Invalid(f"{agent['id']} is sponsored by {target['name']}: hand it over or say it stops")
                    self.db.members.set(agent["id"], {"status": "disabled"})
                    self._revoke_all(actor, agent["id"], f"its sponsor {target['name']} was switched off and "
                                                         f"{actor['name']} chose that it stops")
                    self.track.append(actor, "member.disabled", member_ref(agent["id"]),
                                      data={"reason": f"its sponsor {target['name']} was disabled; "
                                                      f"{actor['name']} chose that it stops"})
                    released += self.engine.release_claims_of(agent["id"], actor, "its sponsor was disabled")
            released += self.engine.release_claims_of(mid, actor, reason or "disabled")
        return released

    # ------------------------------------------------------------------ two policy owners switch someone off
    def off_request(self, mid: str) -> dict | None:
        """A policy owner's request to switch a member off, waiting for a second policy owner."""
        return self.db.get_setting(f"off_request:{mid}")

    def request_switch_off(self, actor: dict, mid: str, reason: str, *, hand_over: dict | None = None,
                           stop=None) -> dict:
        """Two policy owners together switch a member off, for when no member admin can (the only one is away, or
        is the one leaving): one asks, with the reason and what becomes of their agents; another approves."""
        if actor.get("kind") != "person":
            raise Denied("a person asks to switch someone off")
        self.require(actor, "policy_owner", "practice:main", "ask to switch someone off")
        target = self.member(mid)
        if mid == actor["id"]:
            raise Denied("nobody asks to switch themselves off")
        if target["status"] != "active":
            raise Invalid(f"{target['name']} is already switched off")
        if not (reason or "").strip():
            raise Invalid("say why they are being switched off")
        plan = self._dependents_plan(target, hand_over, stop)
        self._not_handed_to_asker(plan, actor["id"])
        req = {"by": actor["id"], "reason": reason.strip(), **plan, "at": utcnow()}
        with self.db:
            self.db.set_setting(f"off_request:{mid}", req)
            self.track.append(actor, "member.off_requested", member_ref(mid),
                              data={"reason": req["reason"], "handed_over": plan["hand_over"], "stopped": plan["stop"]})
        return req

    def approve_switch_off(self, actor: dict, mid: str) -> dict:
        """A second policy owner, not the one who asked and not the member, switches them off as asked."""
        if actor.get("kind") != "person":
            raise Denied("a person approves switching someone off")
        self.require(actor, "policy_owner", "practice:main", "approve switching someone off")
        req = self.off_request(mid)
        if not req:
            raise Invalid("nobody has asked to switch them off")
        if actor["id"] in (req["by"], mid):
            raise Denied("switching someone off is approved by a policy owner other than the one who asked, and not "
                         "by the member it is for")
        target = self.member(mid)
        if target["status"] != "active":
            raise Invalid(f"{target['name']} is already switched off")
        plan = self._dependents_plan(target, req["hand_over"], req["stop"])  # their agents may have changed since
        self._not_handed_to_asker(plan, req["by"])
        with self.db:
            self.db.del_setting(f"off_request:{mid}")
            return self._switch(actor, target, "disabled", req["reason"], plan, asked_by=req["by"])

    def holder_approves_switch_off(self, mid: str) -> dict:
        """When a policy owner has asked to switch someone off and nobody else could approve it (the practice's
        other policy owner is the one leaving): whoever holds the server and the track's secret approves instead.
        The member goes off even if that leaves one policy owner or no member admin: the server holder then makes a
        second policy owner (``recover_policy_owner``), and two policy owners together give out the roles."""
        if not self.track.holds_secret():
            raise Denied("this server does not hold the secret that sealed the track: set NOVA_SECRET to it")
        req = self.off_request(mid)
        if not req:
            raise Invalid("nobody has asked to switch them off: a policy owner asks first, with the reason")
        target = self.member(mid)
        if target["status"] != "active":
            raise Invalid(f"{target['name']} is already switched off")
        others = [m for m in self.members("person") if m["status"] == "active" and self.is_policy_owner(m)
                  and m["id"] not in (req["by"], mid)]
        if others:
            raise Denied(f"{', '.join(m['name'] for m in others)} can approve it: the server holder approves only "
                         "when no other policy owner can")
        asker = self.db.members.get(req["by"])
        if not asker or asker["status"] != "active" or not self.is_policy_owner(asker):
            raise Denied("whoever asked is no longer an active policy owner: a policy owner asks again")
        holder = {"id": "server-holder", "kind": "installer", "name": "the server holder"}
        plan = self._dependents_plan(target, req["hand_over"], req["stop"])
        self._not_handed_to_asker(plan, req["by"])
        with self.db:
            self.db.del_setting(f"off_request:{mid}")
            return self._switch(holder, target, "disabled", req["reason"], plan, asked_by=req["by"], keep=False)

    def _not_handed_to_asker(self, plan: dict, asker: str) -> None:
        """Whoever asks to switch someone off does not name themselves the new sponsor of that person's agents: the
        sponsor issues an agent's credentials and can act through it, so that takes someone else's say."""
        mine = sorted(aid for aid, sp in plan["hand_over"].items() if sp == asker)
        if mine:
            name = (self.db.members.get(asker) or {}).get("name") or asker
            raise Invalid(f"{name} asks to switch them off, so may not also take over {', '.join(mine)}: name "
                          f"another sponsor, or hand it over later through a member admin")

    def withdraw_switch_off(self, actor: dict, mid: str) -> None:
        req = self.off_request(mid)
        if not req:
            raise Invalid("nobody has asked to switch them off")
        if actor["id"] == mid:
            raise Invalid("the member a switch-off request is about does not withdraw it: the one who asked, or "
                          "another policy owner, does")
        if actor["id"] != req["by"]:
            self.require(actor, "policy_owner", "practice:main", "withdraw a request to switch someone off")
        with self.db:
            self.db.del_setting(f"off_request:{mid}")
            self.track.append(actor, "member.off_withdrawn", member_ref(mid))

    def set_sponsor(self, actor: dict, mid: str, sponsor: str) -> dict:
        self.require(actor, "member_admin", "practice:main", "change a sponsor")
        with self.db:
            self._move_sponsor(actor, mid, sponsor)
        return self.member(mid)

    def _move_sponsor(self, actor: dict, mid: str, sponsor: str, why: str = "") -> None:
        target, sp = self.member(mid), self.member(sponsor)
        if target["kind"] == "person":
            raise Invalid("people do not have sponsors")
        if sp["kind"] != "person" or sp["status"] != "active":
            raise Invalid("a sponsor is an active person")
        # whoever sponsors an agent issues its credentials, and so can act through it: nobody makes themselves one
        # (a member admin who could would reach everything the agent reads with no second person involved)
        if sponsor == actor["id"] and target["sponsor"] != sponsor:
            raise Denied(f"{actor['name']} may not make themselves {target['name']}'s sponsor: another member admin "
                         "names them, so no one gains what the agent may read on their own say")
        beyond = self.reach_beyond(sp, mid)
        if beyond:
            raise Denied(f"{sp['name']} does not reach what {target['name']} does ({', '.join(beyond)}): its sponsor "
                         "issues its credentials and can act through it, so name someone who reaches as far")
        if target["sponsor"]:
            self.authz.delete([(member_ref(mid), "sponsor", member_ref(target["sponsor"]))])
        self.authz.write([(member_ref(mid), "sponsor", member_ref(sponsor))])
        if target["sponsor"] != sponsor:  # the old sponsor's tokens for it end with the hand-over
            self._revoke_all(actor, mid, "its sponsor changed")
        self.db.members.set(mid, {"sponsor": sponsor})
        self.track.append(actor, "member.sponsor_changed", member_ref(mid),
                          data={"from": target["sponsor"], "to": sponsor, **({"reason": why} if why else {})})
        self.engine.move_sponsor_work(mid, sponsor, actor)

    # ------------------------------------------------------------------ an agent's profile: a controlled record
    # What an agent may do (its model, the skills and prompt blocks it takes, the highest risk) is a versioned record
    # under the same change control as a definition: proposed, approved by a second person who is a policy owner,
    # then in force. Nothing changes an agent's behaviour at once, and every version is kept.
    PROFILE_KEYS = ("model", "vision_model", "reading_model", "max_risk", "skills", "direct_writes", "drafts_config",
                    "thinking", "max_thinking", "settle")

    def hosted_models(self, mid: str) -> dict:
        """``{spec: {provider, region}}``: the models off the premises the practice's pack lets this agent use
        (``[[models.hosted]]``)."""
        from .pack import hosted_for
        return hosted_for({"hosted": self.hosted_policy()}, mid)

    def practice_hosted(self) -> list[dict]:
        """What the practice listed itself, as ``[[models.hosted]]`` entries (``{provider, region, models, agents}``):
        a model off the premises put on an agent's profile by a second policy owner's approval
        (:meth:`approve_agent_profile`), beside what the pack lists. Never a key."""
        return [{"provider": r["provider"], "region": r["region"], "models": [r["spec"]], "agents": [r["agent_id"]]}
                for r in self.db.hosted_listings.find({}, sort=[("agent_id", ASC), ("spec", ASC)])]

    def hosted_policy(self) -> list[dict]:
        """Every model off the premises the practice has listed: the pack's (``[[models.hosted]]``) and its own."""
        return list((getattr(self.pack, "models", None) or {}).get("hosted") or []) + self.practice_hosted()

    def _hostable(self, spec: str) -> dict | None:
        """``{provider, region}`` for a model off the premises that a second policy owner's approval may list for an
        agent: the server allows such models and holds its provider's key. None when it cannot be listed that way."""
        hostable = getattr(self.models, "hostable", None)
        what = hostable(spec) if hostable else None
        return None if not what or self.models.not_hosted(spec.partition("/")[0]) else what

    def off_premises(self, spec: str) -> bool:
        """Whether a model sends what it is given off the premises (:meth:`ModelGateway.external`; a gateway that
        cannot say: Claude's are, and no other)."""
        external = getattr(self.models, "external", None)
        return bool(external(spec)) if external else str(spec or "").startswith("anthropic/")

    OFF_PREMISES_FOR = 60  # seconds the hub keeps what it found of whether a model is off the premises

    def answers_off_premises(self, member: dict | None) -> bool:
        """Whether what this member is given goes to a model off the premises: an agent whose profile's ``model`` is
        one. Such an agent is given no file: not its bytes (:meth:`read_file`), not its words or pictures (a step's
        ``file:<field>`` entry names it alone), not a field filled from it (``from_file``: ``visibility.redact``).
        It answers from the values an agent on the premises read from the file."""
        if not member or member.get("kind") != "agent":
            return False
        spec = str((member.get("profile") or {}).get("model") or "")
        if not spec or spec == "standin":
            return False
        cache = self.__dict__.setdefault("_off_premises", {})
        got = cache.get(spec)
        if got is None or time.monotonic() - got[0] >= self.OFF_PREMISES_FOR:  # asked again now and then (DNS)
            got = cache[spec] = (time.monotonic(), self.off_premises(spec))
        return got[1]

    def _check_profile(self, profile: dict, mid: str | None = None) -> dict:
        """A profile as it is kept, checked. For an agent (``mid``), each model it names off the premises is one
        the practice's pack lists for that agent: no profile puts an agent's work where the practice has not said
        it may go."""
        extra = sorted(set(profile) - set(self.PROFILE_KEYS))
        if extra:
            raise Invalid(f"an agent's profile holds {', '.join(self.PROFILE_KEYS)}, not {', '.join(extra)}")
        out = {k: profile[k] for k in self.PROFILE_KEYS if k in profile}
        if out.get("max_risk") not in RISK_ORDER:
            raise Invalid("max_risk is low, medium or high")
        if out.get("direct_writes") is True:
            if mid is not None and self.is_answer_only({"id": mid, "kind": "agent"}):
                raise Invalid(web_access.barred_words({"id": mid}, "write directly",
                                                      self.answer_only_why({"id": mid, "kind": "agent"})))
            # may change records by hand, within its roles' write grants (``writes_directly``)
        elif out.get("direct_writes") in (None, False):
            out.pop("direct_writes", None)  # off is the absence of the key: a profile says only what it allows
        else:
            raise Invalid("direct_writes is true, or left out")
        # drafts_config: in a chat with a policy owner or someone who manages members, the agent drafts changes to the
        # practice's set-up (nova/config_chat.py); a person files them. It never files, approves or puts anything in force.
        if out.get("drafts_config") is True:
            if mid is not None and self.is_answer_only({"id": mid, "kind": "agent"}):  # it answers, and drafts nothing
                raise Invalid(web_access.barred_words({"id": mid}, "draft changes to the practice's set-up",
                                                      self.answer_only_why({"id": mid, "kind": "agent"})))
        elif out.get("drafts_config") in (None, False):
            out.pop("drafts_config", None)
        else:
            raise Invalid("drafts_config is true, or left out")
        # settle: in a chat the agent keeps a research list in its own words and does not answer while a question on it
        # is open (nova/settle.py). It gives it no tool and no write, so any agent may have it
        if out.get("settle") in (None, False):
            out.pop("settle", None)
        elif out.get("settle") is not True:
            raise Invalid("settle is true, or left out")
        # vision_model: the model a step carrying a picture is answered by; reading_model: the model a picture is read
        # with first (its words, and the fields its skill's ``[reading]`` names), the step then answered from that
        for k in ("model", "vision_model", "reading_model"):
            if k in out:
                out[k] = str(out[k] or "").strip()
                if not out[k]:
                    out.pop(k)
        # thinking: how hard its model thinks on its work, and where a chat starts; max_thinking: the most a person may
        # choose in a chat. Left out: the model's own default, and no limit
        for k in ("thinking", "max_thinking"):
            if k in out and out[k] in (None, ""):
                out.pop(k)
            elif k in out and out[k] not in THINKING_ORDER:
                raise Invalid(f"{k} is low, medium, high or max, or left out")
        if "thinking" in out and "max_thinking" in out and \
                THINKING_ORDER[out["thinking"]] > THINKING_ORDER[out["max_thinking"]]:
            raise Invalid(f"thinking is {out['thinking']}, above max_thinking ({out['max_thinking']}): an agent's own "
                          "level is within its limit")
        skills = out.get("skills", [])
        if not isinstance(skills, list) or not all(isinstance(x, str) for x in skills):
            raise Invalid("skills is a list of skill or prompt block ids")
        out["skills"] = list(dict.fromkeys(skills))
        prompts = set(self.db.block_versions.distinct("block_id", {"status": "active"}))
        known = set(self.pack.all_skills()) | set(self.skills_now()) if self.pack else set()  # modules' skills too
        unknown = [x for x in out["skills"] if self.pack and x not in known and x not in prompts]
        if unknown:
            raise Invalid(f"there is no skill or prompt block {', '.join(unknown)}")
        # a document is read on the premises: the models that see or read one are here, and an agent answered off
        # the premises reads none (it is given what an agent here read from it)
        for k in ("vision_model", "reading_model"):
            if out.get(k) and self.off_premises(out[k]):
                raise Invalid(f"{out[k]} is off the premises, and a document is read on the premises: a "
                              f"{k.replace('_', ' ')} is a model here")
        if out.get("model") and self.off_premises(out["model"]):
            named = [k.replace("_", " ") for k in ("vision_model", "reading_model") if out.get(k)]
            if named:
                raise Invalid(f"{out['model']} is off the premises, so this agent is shown no document: it names no "
                              f"{' or '.join(named)} (an agent on the premises reads the documents, and this one "
                              f"answers from what was read)")
        if mid is not None and out.get("model") and self.off_premises(out["model"]) \
                and self.is_document_agent({"id": mid, "kind": "agent"}):
            raise Invalid(f"{out['model']} is off the premises, and an agent that answers from documents is given "
                          f"their words: its model is one on the premises")
        if mid is not None:
            listed = self.hosted_models(mid)
            spec = out.get("model")
            if spec and spec not in listed and self.off_premises(spec) and not self._hostable(spec):
                hostable = getattr(self.models, "hostable", lambda s: None)(spec)
                how = (f"; a second policy owner may approve it for the agent once the server allows it. "
                       f"{self.models.not_hosted(spec.partition('/')[0])}." if hostable
                       else ": only a reviewed upgrade of the pack adds a model there")
                raise Invalid(f"{spec} sends practice data off the premises, and the practice's pack does not "
                              f"list it for {mid or 'this agent'} ([[models.hosted]]){how}")
        return out

    @staticmethod
    def profile_reduction(profile: dict, current: dict) -> bool:
        """Whether a profile only ever lets the agent do less than ``current`` (a lower ``max_risk``, skills taken away,
        direct writes or drafting configuration taken away, a lower ``max_thinking``, the models and ``thinking`` as they
        are): such a change is in force at once."""
        return (profile.get("model") == current.get("model")
                and profile.get("vision_model") in (None, current.get("vision_model"))
                and profile.get("reading_model") in (None, current.get("reading_model"))
                and RISK_ORDER[profile["max_risk"]] <= RISK_ORDER[current["max_risk"]]
                and set(profile["skills"]) <= set(current["skills"])
                and (current.get("direct_writes") or not profile.get("direct_writes"))
                and (current.get("drafts_config") or not profile.get("drafts_config"))
                and (current.get("settle") or not profile.get("settle"))
                and profile.get("thinking") == current.get("thinking")
                and THINKING_ORDER.get(profile.get("max_thinking"), 4) <= THINKING_ORDER.get(current.get("max_thinking"), 4))

    @staticmethod
    def _profile_source(profile: dict) -> str:
        return json.dumps(profile, sort_keys=True, separators=(",", ":"), default=decimals.jsonable)

    def _record_profile(self, actor: dict, mid: str, profile: dict, note: str) -> dict:
        """Put a profile in force without a second person: an agent's first version (added, or installed with a
        pack or module, which were reviewed themselves), or the one it had before profiles were versioned."""
        version = (self.db.agent_profile_versions.max("version", {"agent_id": mid}) or 0) + 1
        source = self._profile_source(profile)
        row = {"_id": f"{mid}@{version}", "agent_id": mid, "version": version, "status": "active",
               "profile": profile, "source": source, "author": actor["id"], "note": note, "created_at": utcnow(),
               "approved_by": None, "approved_at": None, "based_on": None}
        self.db.agent_profile_versions.insert(row)
        self.track.append(actor, "agent.profile_recorded", member_ref(mid),
                          data={"version": version, "note": note,
                                "source_sha256": hashlib.sha256(source.encode()).hexdigest()})
        return row

    def agent_profile_versions(self, mid: str) -> list[dict]:
        return self.db.agent_profile_versions.find({"agent_id": mid}, sort=[("version", DESC)])

    def agent_profile_proposal(self, mid: str) -> dict | None:
        return self.db.agent_profile_versions.find_one({"agent_id": mid, "status": "proposed"},
                                                       sort=[("version", DESC)])

    def _profile_in_force(self, actor: dict, target: dict) -> dict:
        row = self.db.agent_profile_versions.find_one({"agent_id": target["id"], "status": "active"})
        return row or self._record_profile(actor, target["id"], target["profile"],
                                           "the profile it had before profiles were versioned")

    def propose_agent_profile(self, actor: dict, mid: str, changes: dict, note: str = "") -> dict:
        """Propose a new version of an agent's profile (a member admin, or its sponsor). It is in force only once a
        policy owner other than whoever proposed it approves it. A newer proposal replaces one still waiting.
        A pure reduction (a lower ``max_risk``, skills taken away, direct writes taken away, the vision model taken
        away, the model as it is) only ever lets the agent do less: it is in force at once, as a version on the track
        (``status`` active). A vision model set or changed is an addition: pictures go to a model they did not.
        A practice pack's upgrade (its ``UPGRADES``, run by the hub) may propose one too, for the reviewed pack: a
        policy owner approves it as any other."""
        target = self.member(mid)
        if target["kind"] != "agent":
            raise Invalid("only agents have a profile")
        self._drafting_agent_barred(actor, "propose a change to an agent's profile")
        by_upgrade = getattr(self, "_upgrading", False) and actor.get("id") == "hub"
        if not (by_upgrade or self.can(actor, "member_admin", "practice:main") or target["sponsor"] == actor["id"]):
            self.require(actor, "member_admin", "practice:main", "propose a change to an agent's profile")
        extra = sorted(set(changes) - set(self.PROFILE_KEYS))
        if extra:
            raise Invalid(f"an agent's profile holds {', '.join(self.PROFILE_KEYS)}, not {', '.join(extra)}")
        now = {"max_risk": "low", "skills": [], **target["profile"]}
        profile = self._check_profile({**now, **{k: v for k, v in changes.items() if v is not None}}, mid)
        current = self._check_profile(now)
        if profile == current:
            raise Invalid("that is the profile in force: there is nothing to propose")
        reduction = self.profile_reduction(profile, current)
        with self.db:
            base = self._profile_in_force(actor, target)
            if reduction:
                return self._reduce_profile(actor, target, base, profile, note)
            for old in self.db.agent_profile_versions.find({"agent_id": mid, "status": "proposed"}):
                self.db.agent_profile_versions.set(old["_id"], {"status": "withdrawn"})
                self._settle_approval(f"profile:{mid}")
                self.track.append(actor, "agent.profile_withdrawn", member_ref(mid),
                                  data={"version": old["version"], "reason": "a newer proposal replaces it"})
            version = (self.db.agent_profile_versions.max("version", {"agent_id": mid}) or 0) + 1
            source = self._profile_source(profile)
            self.db.agent_profile_versions.insert({
                "_id": f"{mid}@{version}", "agent_id": mid, "version": version, "status": "proposed",
                "profile": profile, "source": source, "author": actor["id"], "note": note, "created_at": utcnow(),
                "approved_by": None, "approved_at": None, "based_on": base["version"]})
            seq = self.track.append(actor, "agent.profile_proposed", member_ref(mid),
                                    data={"version": version, "note": note, "before": base["profile"],
                                          "after": profile, **(PROPOSED_VIA.get() or {})})
            self._tell_approvers(actor, seq, {mid}, f"A change to what {target['name']} may do waits for your approval",
                                 f"{actor.get('name') or actor['id']} proposed version {version} of "
                                 f"{target['name']}'s profile (its models, highest risk, skills and whether it may change "
                                 f"records directly). A policy owner "
                                 f"other than whoever proposed it approves it on {target['name']}'s page in the "
                                 f"team.", f"/team/{mid}", waits=f"profile:{mid}")
        return {"agent_id": mid, "version": version, "profile": profile, "status": "proposed"}

    def _reduce_profile(self, actor: dict, target: dict, base: dict, profile: dict, note: str) -> dict:
        """Put a pure reduction of an agent's profile in force at once: a new active version, the last retired, and
        any proposal still waiting withdrawn (it was based on the version this replaces)."""
        mid = target["id"]
        for old in self.db.agent_profile_versions.find({"agent_id": mid, "status": "proposed"}):
            self.db.agent_profile_versions.set(old["_id"], {"status": "withdrawn"})
            self._settle_approval(f"profile:{mid}")
            self.track.append(actor, "agent.profile_withdrawn", member_ref(mid),
                              data={"version": old["version"], "reason": "the profile was reduced since"})
        self.db.agent_profile_versions.update({"agent_id": mid, "status": "active"}, {"$set": {"status": "retired"}},
                                              many=True)
        version = (self.db.agent_profile_versions.max("version", {"agent_id": mid}) or 0) + 1
        source = self._profile_source(profile)
        self.db.agent_profile_versions.insert({
            "_id": f"{mid}@{version}", "agent_id": mid, "version": version, "status": "active",
            "profile": profile, "source": source, "author": actor["id"], "note": note, "created_at": utcnow(),
            "approved_by": None, "approved_at": None, "based_on": base["version"], "reduction": True})
        self.db.members.set(mid, {"profile": profile})
        self.track.append(actor, "agent.profile_reduced", member_ref(mid),
                          data={"version": version, "note": note, "before": base["profile"], "after": profile,
                                "source_sha256": hashlib.sha256(source.encode()).hexdigest()})
        self.track.append(actor, "member.profile_changed", member_ref(mid),
                          data={"before": target["profile"], "after": profile, "version": version,
                                "reduction": True})
        return {"agent_id": mid, "version": version, "profile": profile, "status": "active"}

    def approve_agent_profile(self, actor: dict, mid: str, version: int, meaning: str = "") -> dict:
        """A policy owner who did not propose it puts a proposed profile in force, signing its text."""
        row = self.db.agent_profile_versions.find_one({"agent_id": mid, "version": int(version)})
        if not row or row["status"] != "proposed":
            raise Invalid("only a proposed profile can be approved")
        if actor.get("kind") != "person":
            raise Denied("an agent's profile is approved by a person, never an agent")
        self.require(actor, "policy_owner", "practice:main", "approve a change to an agent's profile")
        if row["author"] == actor["id"]:
            raise Denied("whoever proposed a change does not approve it")
        target = self.member(mid)
        base = self.db.agent_profile_versions.find_one({"agent_id": mid, "status": "active"})
        if base and row["based_on"] != base["version"]:
            raise Invalid(f"version {base['version']} came into force after this was proposed: propose it again")
        try:
            profile = self._check_profile(row["profile"], mid)
        except Invalid as exc:
            raise Invalid(f"this profile no longer checks: {exc}") from None
        digest = hashlib.sha256(row["source"].encode()).hexdigest()
        meaning = meaning or f"I approve version {row['version']} of {target['name']}'s profile"
        with self.db:
            self.db.agent_profile_versions.update({"agent_id": mid, "status": "active"},
                                                  {"$set": {"status": "retired"}}, many=True)
            n = self.db.agent_profile_versions.update(
                {"agent_id": mid, "version": row["version"], "status": "proposed"},
                {"$set": {"status": "active", "approved_by": actor["id"], "approved_at": utcnow()}})
            if n != 1:
                raise Invalid(f"version {row['version']} is no longer proposed")
            self.db.members.set(mid, {"profile": profile})
            self._settle_approval(f"profile:{mid}")
            self._list_hosted(actor, mid, profile, row)
            self.track.append(actor, "agent.profile_approved", member_ref(mid),
                              data={"version": row["version"], "source_sha256": digest, "asked_by": row["author"]},
                              signed={"agent": mid, "version": row["version"], "meaning": meaning,
                                      "source_sha256": digest})
            self.track.append(actor, "member.profile_changed", member_ref(mid),
                              data={"before": target["profile"], "after": profile, "asked_by": row["author"],
                                    "version": row["version"]})
        return self.member(mid)

    def _list_hosted(self, actor: dict, mid: str, profile: dict, row: dict) -> None:
        """Approving a profile whose model is off the premises and which the pack does not list for the agent lists
        it for the practice: the approval is the reviewed decision that its work may go there. The track says which
        agent, which model, who runs it and where, and who asked and approved (never a key)."""
        spec = profile.get("model") or ""
        if not spec or spec in self.hosted_models(mid) or not self.off_premises(spec):
            return
        what = self._hostable(spec)
        if what is None:  # cannot happen past _check_profile; refused rather than put in force unlisted
            raise Invalid(f"{spec} cannot be listed for {mid}")
        self.db.hosted_listings.insert({"_id": f"{mid}|{spec}", "agent_id": mid, "spec": spec,
                                        "provider": what["provider"], "region": what["region"],
                                        "version": row["version"], "author": row["author"],
                                        "approved_by": actor["id"], "approved_at": utcnow()})
        self.track.append(actor, "agent.hosted_listed", member_ref(mid),
                          data={"spec": spec, "provider": what["provider"], "region": what["region"],
                                "version": row["version"], "asked_by": row["author"], "approved_by": actor["id"]})

    def withdraw_agent_profile(self, actor: dict, mid: str, version: int, reason: str = "") -> None:
        """Its author withdraws a proposed profile, or a policy owner declines it."""
        with self.db:
            row = self.db.agent_profile_versions.find_one({"agent_id": mid, "version": int(version)})
            if not row or row["status"] != "proposed":
                raise Invalid("only a proposed profile can be withdrawn or declined")
            if row["author"] != actor["id"] and not self.is_policy_owner(actor):
                raise Denied("only its author or a policy owner may withdraw a proposed profile")
            self.db.agent_profile_versions.set(row["_id"], {"status": "withdrawn"})
            self._settle_approval(f"profile:{mid}")
            self.track.append(actor, "agent.profile_withdrawn", member_ref(mid),
                              data={"version": row["version"], "reason": reason})

    # ------------------------------------------------------------------ custom agents on chosen documents
    # An agent that answers from documents a policy owner chose (nova/sources.py) is made by a reviewed record, as an
    # agent's profile is changed: one policy owner proposes it, another approves it, and only then is there an agent
    # (a member) to talk to. Each version of its name, instructions, sources and the roles that may talk with it is
    # kept in ``agent_source_versions``; its model is its profile's, changed through ``propose_agent_profile``. To
    # make one a person needs what any agent needs: a sponsor (the proposer, who answers for it: a second policy owner
    # approves, so no one makes an agent for themselves alone), no role at all (it reads only the sources it was
    # approved with, for the person asking, never through a role), and no entry in a pack (it is a record of this
    # practice, not part of what a pack or module installs).
    SOURCE_AGENT_KEYS = ("name", "title", "instructions", "sources", "talk_roles", "model")

    @staticmethod
    def custom_agent_id(name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:40].strip("-")
        return f"docs-{slug}" if slug else "docs-agent"

    def custom_agent_versions(self, aid: str) -> list[dict]:
        return self.db.agent_source_versions.find({"agent_id": aid}, sort=[("version", DESC)])

    def custom_agent_proposal(self, aid: str) -> dict | None:
        return self.db.agent_source_versions.find_one({"agent_id": aid, "status": "proposed"}, sort=[("version", DESC)])

    def custom_agents(self) -> list[str]:
        """The ids of every agent made this way (proposed, in force or switched off), by name."""
        rows = self.db.agent_source_versions.find({}, sort=[("agent_id", ASC), ("version", DESC)])
        seen: dict[str, dict] = {}
        for r in rows:
            seen.setdefault(r["agent_id"], r)
        return [k for k, _ in sorted(seen.items(), key=lambda kv: kv[1]["name"].casefold())]

    def _custom_agent_fields(self, actor: dict, spec: dict, base: dict | None) -> dict:
        """A custom agent's proposed fields, checked (``Invalid`` says what is wrong). ``base``: the version in force,
        when this changes an agent that exists (its model is then the profile's)."""
        name = str(spec.get("name") or "").strip()
        if not 2 <= len(name) <= 80:
            raise Invalid("give the agent a name (2 to 80 characters)")
        instructions = str(spec.get("instructions") or "").strip()
        if not 20 <= len(instructions) <= 6000:
            raise Invalid("say what the agent is for, in your own words (20 to 6000 characters): it is told this, "
                          "and the person who approves it reads it")
        title = str(spec.get("title") or "").strip()[:120]
        model = (base or {}).get("model") or str(spec.get("model") or "").strip() or default_model()
        if self.off_premises(model):
            raise Invalid(f"{model} is a model off the premises, and what a document says does not leave them: choose "
                          f"a model on the premises (a document agent is given your files' words)")
        roles = spec.get("talk_roles")
        roles = [roles] if isinstance(roles, str) else list(roles or [])
        roles = list(dict.fromkeys(str(r) for r in roles))
        if not roles:
            raise Invalid("choose who may talk with it: at least one role (everyone is a role)")
        unknown = [r for r in roles if r != EVERYONE and not self.db.roles.exists({"_id": r})]
        if unknown:
            raise Invalid(f"there is no role {', '.join(unknown)}")
        try:
            specs = sources.check_sources(self, actor, spec.get("sources"))
        except sources.SourceError as exc:
            raise Invalid(str(exc)) from None
        return {"name": name, "title": title, "instructions": instructions, "sources": specs,
                "talk_roles": roles, "model": model}

    def propose_custom_agent(self, actor: dict, spec: dict, note: str = "", agent_id: str | None = None) -> dict:
        """Propose an agent that answers from chosen documents (``spec``: name, title, instructions, sources, talk_roles,
        model), or, with ``agent_id``, a new version of one that exists (its instructions, sources, name or who may talk
        with it). A policy owner proposes, and may add only sources they may read; it is in force, and for a new agent
        it exists, only when a policy owner other than the proposer approves it. A newer proposal by its author replaces
        theirs still waiting."""
        if actor.get("kind") != "person":
            raise Denied("a person proposes an agent that answers from documents, never an agent")
        self.require(actor, "policy_owner", "practice:main", "propose an agent that answers from documents")
        base = None
        if agent_id:
            target = self.member(agent_id)
            base = self.db.agent_source_versions.find_one({"agent_id": agent_id, "status": "active"})
            if target["kind"] != "agent" or base is None:
                raise Invalid(f"{agent_id} is not an agent that answers from documents")
            if target["status"] != "active":
                raise Invalid(f"{target['name']} is switched off")
            aid, sponsor = agent_id, target["sponsor"]
            model = target["profile"].get("model") or default_model()
            fields = self._custom_agent_fields(actor, {**spec, "model": model}, {"model": model})
        else:
            fields = self._custom_agent_fields(actor, spec, None)
            aid, sponsor = self.custom_agent_id(fields["name"]), actor["id"]
            if self.db.members.exists({"_id": aid}):
                raise Invalid(f"there is already a member {aid!r}: choose another name")
        if base is not None and all(fields[k] == base[k] for k in self.SOURCE_AGENT_KEYS if k != "model"):
            raise Invalid("that is what is in force: there is nothing to propose")
        with self.db:
            for old in self.db.agent_source_versions.find({"agent_id": aid, "status": "proposed"}):
                if old["author"] != actor["id"]:
                    raise Invalid(f"{self._member_name(old['author'])} has proposed this already and it waits for "
                                  f"approval: they withdraw it, or a policy owner declines it, before another is made")
                self.db.agent_source_versions.set(old["_id"], {"status": "withdrawn"})
                self._settle_approval(f"agent:{aid}")
                self.track.append(actor, "agent.source_withdrawn", member_ref(aid),
                                  data={"version": old["version"], "reason": "a newer proposal replaces it"})
            version = (self.db.agent_source_versions.max("version", {"agent_id": aid}) or 0) + 1
            source = json.dumps(fields, sort_keys=True, separators=(",", ":"), default=decimals.jsonable)
            digest = hashlib.sha256(source.encode()).hexdigest()
            row = {"_id": f"{aid}@{version}", "agent_id": aid, "version": version, "status": "proposed", **fields,
                   "sponsor": sponsor, "source": source, "author": actor["id"], "note": note, "created_at": utcnow(),
                   "approved_by": None, "approved_at": None, "based_on": base["version"] if base else None}
            self.db.agent_source_versions.insert(row)
            seq = self.track.append(actor, "agent.source_proposed", member_ref(aid), data={
                "version": version, "note": note, "new": base is None, "name": fields["name"], "model": fields["model"],
                "sources": [sources.source_id(x) for x in fields["sources"]], "talk_roles": fields["talk_roles"],
                "source_sha256": digest})
            what = "A new agent that answers from documents" if base is None else f"A change to {fields['name']}"
            self._tell_approvers(actor, seq, {aid}, f"{what} waits for your approval",
                                 f"{actor.get('name') or actor['id']} proposed {fields['name']}, an agent that answers "
                                 f"from {len(fields['sources'])} chosen source(s). A policy owner other than whoever "
                                 f"proposed it reads its instructions and its whole source list, and approves it.",
                                 f"/agents/{aid}", waits=f"agent:{aid}")
        return {k: v for k, v in row.items() if k != "_id"}

    def _member_name(self, mid: str) -> str:
        return (self.db.members.get(mid) or {}).get("name") or mid

    def approve_custom_agent(self, actor: dict, aid: str, version: int, meaning: str = "") -> dict:
        """A policy owner who did not propose it puts a proposed agent (or a new version of one) in force, signing its
        text: for a new agent, this is when it comes to exist. What the proposer could read is checked again as of now,
        and the model must still be on the premises."""
        row = self.db.agent_source_versions.find_one({"agent_id": aid, "version": int(version)})
        if not row or row["status"] != "proposed":
            raise Invalid("only a proposed agent can be approved")
        if actor.get("kind") != "person":
            raise Denied("an agent is approved by a person, never an agent")
        self.require(actor, "policy_owner", "practice:main", "approve an agent that answers from documents")
        if row["author"] == actor["id"]:
            raise Denied("whoever proposed an agent does not approve it")
        author = self.db.members.get(row["author"])
        if not author or author["status"] != "active" or not self.is_policy_owner(self.member(row["author"])):
            raise Invalid("whoever proposed it is no longer an active policy owner: propose it again")
        hidden = sources.unreadable(self, actor, row["sources"])  # as of now, by the checks a proposer is held to
        if hidden:
            raise Denied(f"you may not read {', '.join(hidden)}, so you cannot approve an agent that reads "
                         f"{'it' if len(hidden) == 1 else 'them'}: a policy owner who can read "
                         f"{'it' if len(hidden) == 1 else 'them'} must approve it")
        base = self.db.agent_source_versions.find_one({"agent_id": aid, "status": "active"})
        if (base["version"] if base else None) != row["based_on"]:
            raise Invalid(f"version {base['version'] if base else '?'} came into force after this was proposed: "
                          f"propose it again")
        try:
            fields = self._custom_agent_fields(self.member(row["author"]), row, {"model": row["model"]} if base else None)
        except Invalid as exc:
            raise Invalid(f"this no longer checks: {exc}") from None
        digest = hashlib.sha256(row["source"].encode()).hexdigest()
        meaning = meaning or f"I approve version {row['version']} of {row['name']}, an agent that answers from its sources"
        with self.db:
            if base is None:
                self._create_member(actor, {"id": aid, "kind": "agent", "name": fields["name"],
                                            "title": fields["title"] or "Answers from chosen documents",
                                            "sponsor": row["sponsor"], "roles": [],
                                            "profile": {"model": fields["model"], "max_risk": "low", "skills": []}},
                                    answers_from=sources.ANSWERS_FROM)
            else:
                self.db.members.set(aid, {"name": fields["name"], "title": fields["title"] or "Answers from chosen "
                                                                                             "documents"})
            self.db.agent_source_versions.update({"agent_id": aid, "status": "active"}, {"$set": {"status": "retired"}},
                                                 many=True)
            n = self.db.agent_source_versions.update({"agent_id": aid, "version": row["version"], "status": "proposed"},
                                                     {"$set": {"status": "active", "approved_by": actor["id"],
                                                               "approved_at": utcnow()}})
            if n != 1:
                raise Invalid(f"version {row['version']} is no longer proposed")
            self._settle_approval(f"agent:{aid}")
            self.track.append(actor, "agent.source_approved", member_ref(aid),
                              data={"version": row["version"], "source_sha256": digest, "asked_by": row["author"],
                                    "new": base is None, "sources": [sources.source_id(x) for x in row["sources"]]},
                              signed={"agent": aid, "version": row["version"], "meaning": meaning,
                                      "source_sha256": digest})
        return self.member(aid)

    def withdraw_custom_agent(self, actor: dict, aid: str, version: int, reason: str = "") -> None:
        """Its author withdraws a proposed agent, or a policy owner declines it."""
        with self.db:
            row = self.db.agent_source_versions.find_one({"agent_id": aid, "version": int(version)})
            if not row or row["status"] != "proposed":
                raise Invalid("only a proposed agent can be withdrawn or declined")
            if row["author"] != actor["id"] and not (actor.get("kind") == "person" and self.is_policy_owner(actor)):
                raise Denied("only its author or a policy owner may withdraw a proposed agent")
            self.db.agent_source_versions.set(row["_id"], {"status": "withdrawn"})
            self._settle_approval(f"agent:{aid}")
            self.track.append(actor, "agent.source_withdrawn", member_ref(aid),
                              data={"version": row["version"], "reason": reason,
                                    "by": "its author" if row["author"] == actor["id"] else "a policy owner"})

    # ------------------------------------------------------------------ credentials
    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def issue_token(self, actor: dict, mid: str, label: str = "", *, scope: str = "api", servers: list | None = None,
                    client: dict | None = None) -> str:
        """An API token for a member. A person's comes only to that person (whoever holds it can act and sign as
        them); an agent's or service's only from its sponsor, who answers for what is done with it (a member admin
        who could mint one could act through the agent as a puppet). ``scope="mcp"`` makes one that opens only the
        MCP servers named, for one named client (``nova.mcp.issue_token`` checks those first); an MCP token
        is refused everywhere else, and any other token by the MCP servers. ``scope="portal"`` is a service's token
        for the hub's ``/api/portal/`` only (the portal's own process holds it; it opens nothing else)."""
        if scope not in ("api", "mcp", "portal"):
            raise Invalid("a token is for the API, for MCP or for the portal")
        target = self.member(mid)
        if target["kind"] == "person":
            allowed = actor["id"] == mid or actor.get("kind") == "installer"
        else:
            allowed = target["sponsor"] == actor["id"] or actor.get("kind") == "installer"
        if allowed and target["kind"] != "person" and actor.get("kind") != "installer":
            beyond = self.reach_beyond(actor, mid)
            if beyond:
                raise Denied(f"{target['name']} reaches what {actor['name']} does not ({', '.join(beyond)}): a token "
                             "for it comes from a sponsor who reaches as far (a member admin names one)")
        if not allowed:
            raise Denied(f"{actor['name']} may not issue credentials for {target['name']}"
                         + (": a person's credentials are their own" if target["kind"] == "person" else
                            ": only its sponsor issues them"))
        if target["status"] != "active":
            raise Invalid(f"{target['name']} is switched off")
        if scope == "portal" and target["kind"] != "service":
            raise Invalid("a portal token is a service's (the practice's [portal] member)")
        token = "nova_" + secrets.token_urlsafe(32)
        th = self._hash_token(token)
        row = {"_id": th, "token_hash": th, "member": mid, "label": label, "created_at": utcnow(), "revoked": 0,
               "issued_by": actor["id"], "scope": scope}
        if scope == "mcp":
            row.update({"servers": list(servers or []), "client": dict(client or {})})
        with self.db:
            self.db.tokens.insert(row)
            self.track.append(actor, "credential.issued", member_ref(mid),
                              data={"label": label, "scope": scope, "credential": th[:12],
                                    **({"servers": row["servers"], "client": row["client"]} if scope == "mcp" else {})})
        return token

    def tokens(self, actor: dict, mid: str) -> list[dict]:
        """A member's credentials (never the secret): to the member, their sponsor and member admins."""
        target = self.member(mid)
        if not (actor["id"] == mid or target["sponsor"] == actor["id"]
                or self.can(actor, "member_admin", "practice:main")):
            raise Denied(f"{actor['name']} may not see {target['name']}'s credentials")
        return [{"id": r["token_hash"][:12], "label": r["label"], "created_at": r["created_at"],
                 "issued_by": r["issued_by"], "revoked": bool(r["revoked"]), "scope": r["scope"],
                 "servers": r.get("servers", []), "client": r.get("client") or {}}
                for r in self.db.tokens.find({"member": mid}, sort=[("created_at", DESC)])]

    def revoke_token(self, actor: dict, mid: str, tid: str) -> None:
        """End one credential, without switching the member off: the member, their sponsor or a member admin."""
        target = self.member(mid)
        if not (actor["id"] == mid or target["sponsor"] == actor["id"]
                or self.can(actor, "member_admin", "practice:main")):
            raise Denied(f"{actor['name']} may not revoke {target['name']}'s credentials")
        if not re.fullmatch(r"[0-9a-f]{6,64}", tid or ""):
            raise Invalid("that is not a credential id")
        rows = self.db.tokens.find({"member": mid, "token_hash": {"$regex": "^" + re.escape(tid)}, "revoked": 0},
                                   fields=["token_hash"])
        if len(rows) != 1:
            raise Invalid("there is no such live credential")
        with self.db:
            self.db.tokens.set(rows[0]["token_hash"], {"revoked": 1})
            self.track.append(actor, "credential.revoked", member_ref(mid), data={"credential": tid[:12]})

    def _revoke_all(self, actor: dict, mid: str, why: str) -> None:
        n = self.db.tokens.update({"member": mid, "revoked": 0}, {"$set": {"revoked": 1}}, many=True)
        self.end_sessions(mid)  # and the pages' sign-in sessions (a passphrase stays, refused while switched off)
        if n:
            self.track.append(actor, "credential.revoked", member_ref(mid), data={"count": n, "reason": why})

    def authenticate(self, token: str, scope: str = "api") -> dict | None:
        """The active member a token is for, if it is live and for this use (an MCP token opens only MCP)."""
        got = self.credential(token)
        return got[0] if got and got[1]["scope"] == scope else None

    def credential(self, token: str) -> tuple[dict, dict] | None:
        """(member, the credential's row) for a live token of an active member."""
        row = self.db.tokens.find_one({"_id": self._hash_token(token or ""), "revoked": 0})
        if not row:
            return None
        m = self.member(row["member"])
        return (m, row) if m["status"] == "active" else None

    # ------------------------------------------------------------------ records (permission-checked)
    def _type(self, rtype: str) -> schema.RecordType:
        rt = self.record_type(rtype)
        if rt is None:
            raise Invalid(f"{rtype} is not a record type of this practice")
        return rt

    def _creatable(self, rtype: str) -> schema.RecordType:
        """A type records are created as: one of this practice's, not abstract (its records are of the types under
        it), whoever creates it: a form, the API, an agent, a workflow, the portal or a conversion."""
        rt = self._type(rtype)
        if rt.abstract:
            under = [self.record_type(t).label for t in self.of_base(rtype)]
            raise Invalid(f"{rt.label} is abstract: no record is created as one, only as a type under it"
                          + (f" ({', '.join(under)})" if under else " (it has none yet)"))
        return rt

    def _check_id_free(self, rt: schema.RecordType, rid: str, member: dict | None = None) -> None:
        """A record's id is its own in its family (the types from the top of its chain down): a ref naming a type
        above it (``Client/7f3a``) finds one record. The one that has it is named (its type) only to a ``member`` who
        reaches it: for one out of their reach the id is only said to be taken."""
        for t in self.family(self.root_of(rt)):
            if self.records.read(t, rid) is not None:
                if self._out_of_writers_reach(member, f"{t}/{rid}"):
                    raise Invalid(f"the id {rid} is already taken")
                raise Invalid(f"there is a {t}/{rid} already: no two records of {self.root_of(rt)}'s types share "
                              f"an id")

    def class_of(self, rtype: str) -> str:
        """The data class a record belongs to; a retired type's records keep theirs, so they can still be read."""
        rt = self.record_type_for_reading(rtype)
        if rt is None:
            raise Invalid(f"{rtype} is not a record type of this practice")
        return rt.data_class

    def class_or_none(self, rtype: str) -> str | None:
        """The data class of a record type, or None for a type this practice does not know."""
        rt = self.record_type_for_reading(rtype)
        return rt.data_class if rt else None

    def may_read(self, member: dict, rtype: str) -> bool:
        return self.can(member, "reader", f"data_class:{self.class_of(rtype)}")

    def may_write(self, member: dict, rtype: str) -> bool:
        return self.can(member, "writer", f"data_class:{self.class_of(rtype)}") and self.writes_directly(member)

    def may_create(self, member: dict, rtype: str) -> bool:
        """Whether the member may make a record of the type by hand, so a page offers New for it and MCP a create
        tool: they may write it, and it (or, for an abstract type, one of the types under it) is not one only a
        workflow makes (``schema.made_only_by_workflow``: its check refuses every record a person could give)."""
        if not self.may_write(member, rtype):
            return False
        rt = self._type(rtype)
        kinds = (self.concrete([rtype]) if rt.abstract else []) or [rtype]
        return any(not schema.made_only_by_workflow(self.record_type(t) or rt) for t in kinds)

    @staticmethod
    def writes_directly(member: dict) -> bool:
        """Whether the member may change records by hand (a page, the API, a tool), given the write grant. People and
        services may. An agent may only if its approved profile says so (``direct_writes``, off unless a second
        policy owner approved it): what bounds an agent (its skills, its highest risk, the sponsor's hold, who else
        must check its work) is checked on the work it is given, so a write outside any work would have none of it.
        An agent's answer to a step is written by the workflow."""
        return member.get("kind") != "agent" or bool((member.get("profile") or {}).get("direct_writes"))

    def require_writer(self, member: dict, rt, what: str, *, run_id: str | None = None) -> None:
        """The write grant on the type's data class and, for a write outside any run, ``writes_directly``."""
        self.require(member, "writer", f"data_class:{rt.data_class}", what)
        if run_id is None and not self.writes_directly(member):
            self.db.surviving(lambda: self.track.append(member, "access.denied", f"data_class:{rt.data_class}",
                                                        data={"relation": "writer", "what": what,
                                                              "why": "an agent without direct writes"}))
            raise Denied(f"{member['name']} may not {what}: an agent changes records through the work it is given, "
                         f"not directly (its profile does not allow direct writes)")

    def read_record(self, member: dict, ref: str, *, raw: bool = False) -> dict:
        """The record as the member may see it: without the fields of a data class they may not read (``raw``: the
        whole record, for what is computed over it and never shown, like a signature's hash)."""
        rtype, rid = ref.split("/", 1)
        self.require(member, "reader", f"data_class:{self.class_of(rtype)}", f"read {self.records_words(rtype)}")
        rec = self.records.read(rtype, rid)
        if not rec:
            raise NotFound(f"there is no {ref}")
        self._require_reach(member, rec, f"open this {self._label_of(rtype)}")
        out = self.redact(member, rec)
        gone = visibility.withheld(out)
        self.note_view(member, ref, how="withheld" if gone and gone.get("whole") else "opened")
        return rec if raw else out

    def _refuse_reach(self, member: dict, ref: str, rtype: str, scope: str | None, what: str, words: str) -> None:
        """A write is refused for want of reach: ``access.denied`` (kept though the write's transaction is undone: ref
        and the scope **type** only) and Denied in words."""
        who = member.get("name") or member.get("id")
        self.db.surviving(lambda: self.track.append(member, "access.denied", ref, data={
            "relation": "member", "what": what, "scope": (scope or "").partition("/")[0]}))
        raise Denied(f"{who} may not {words}")

    def _check_reach_before(self, member: dict, rt: schema.RecordType, ref: str, before: dict) -> None:
        """A person or an agent changes only a record they reach: a person cannot write what they cannot see."""
        reach = self.reach(member)
        if reach.keeps_from(before):
            self._refuse_reach(member, ref, rt.id, reach.scope_of(before), f"change {schema.mid_sentence(rt.label)} records",
                               f"change this {schema.mid_sentence(rt.label)}: not a member of the {self._scope_label(rt.id)}.")

    def _check_reach_after(self, member: dict, rt: schema.RecordType, ref: str, before: dict, after: dict) -> None:
        """A record moved to another scope needs reach to both: the one it left (asked before) and the one it enters."""
        plan = reachmod.plan_of(self)
        if rt.id not in plan.scoped or rt.members:
            return
        reach = self.reach(member)
        now = reach.scope_of({"resourceType": rt.id, **after})
        if now and now != reach.scope_of(before) and reach._scope_row(now) is not None and not reach.reaches(now):
            self._refuse_reach(member, ref, rt.id, now, f"move {schema.mid_sentence(rt.label)} records",
                               f"move this {schema.mid_sentence(rt.label)} to another {self._scope_label(rt.id)}: not a member of it.")

    def _check_reach_create(self, member: dict, rt: schema.RecordType, data: dict) -> None:
        """A record is made in a scope the person is a member of (or holds an override role of): a person adds nothing
        to what they cannot see."""
        plan = reachmod.plan_of(self)
        if rt.id not in plan.scoped or rt.members:
            return
        reach = self.reach(member)
        scope = reach.scope_of({"resourceType": rt.id, **data})
        if scope and reach._scope_row(scope) is not None and not reach.reaches(scope):
            self._refuse_reach(member, f"{rt.id}/", rt.id, scope, f"add {schema.mid_sentence(rt.label)} records",
                               f"add {schema.with_article(schema.mid_sentence(rt.label))} to {schema.with_article(self._scope_label(rt.id))} "
                               f"they are not a member of.")

    def records_words(self, rtype: str) -> str:
        """What a refusal calls a type's records: its plural as the rest of the UI says it ("Service orders"), never
        the class name ("ServiceOrder"). The type's id when it is not known."""
        rt = self.record_type_for_reading(rtype)
        return schema.mid_sentence(rt.plural) if rt is not None else rtype

    def _label_of(self, rtype: str) -> str:
        rt = self.record_type_for_reading(rtype)
        return (rt.label if rt is not None else rtype).lower()

    def _scope_label(self, rtype: str) -> str:
        """What the type's scope is called, in lower case (``project``): the label of the scope type its records
        fall under."""
        return reachmod.plan_of(self).labels.get(rtype) or "scope"

    def _require_reach(self, member: dict, rec: dict, what: str) -> None:
        """The record is in the member's reach, or Denied in words (a person who asks for a record by its address
        is told they are not a member of the scope, never which one it is) and ``access.denied`` on the track with the
        record and the scope's **type** (never its name)."""
        reach = self.reach(member)
        if not reach.keeps_from(rec):
            return
        ref, rtype = f"{rec['resourceType']}/{rec['id']}", rec["resourceType"]
        self._deny_reach(member, ref, rtype, (reach.scope_of(rec) or "").partition("/")[0], what)

    def _deny_reach(self, member: dict, ref: str, rtype: str, scope_type: str, what: str) -> None:
        scope = self._scope_label(rtype)
        self.track.append(member, "access.denied", ref, data={"relation": "member", "what": what, "scope": scope_type})
        raise Denied(f"You are not a member of this {scope}, so you may not {what}. Ask someone on the {scope} to "
                     f"add you.")

    def reached_record(self, member: dict, ref: str, what: str) -> dict | None:
        """The raw record a call that is not a read is about (a run started on it, a link made to it), or Denied as
        ``read_record`` refuses it when it is out of the member's reach. Where the type falls under a scope the member
        does not reach everywhere, a record that is not there is refused the same way (the call must not say which
        ids exist); elsewhere a missing record is None, for the caller to say so. Automation reaches all."""
        rtype, rid = ref.split("/", 1)
        rec = self.records.read(rtype, rid)
        if rec is not None:
            self._require_reach(member, rec, what)
            return rec
        reach = self.reach(member)
        plan = reachmod.plan_of(self)
        if not reach.sees_all and rtype in plan.scoped and not reach._all_of(rtype):
            roots = plan.falls.get(rtype) or ()
            self._deny_reach(member, ref, rtype, roots[0] if roots else "", what)
        return None

    # ------------------------------------------------------------------ restrictions (restrictions.py)
    def withheld(self, member: dict | None, subject: str) -> dict:
        """What restrictions on a subject's file withhold from the member, for a page to say so: ``{"note",
        "restrictions", "override" (their emergency access in force, or None), "may_override"}``; an empty dict
        when nothing in the file is restricted."""
        ds = self.restrictions.of_subject(subject)
        if not ds:
            return {}
        over = self.restrictions.override(member, subject)
        mine = [d["ref"] for d in ds if not self.restrictions._allowed(member, d)]
        return {"note": self.restrictions.note(subject), "restrictions": mine, "allowed": not mine,
                "override": over if mine else None, "may_override": bool(mine) and self.restrictions.may_override(member)}

    def break_glass(self, member: dict, ref: str, reason: str) -> dict:
        """Open, in an emergency and with a reason, what a restriction withholds of ``ref``'s file from the member:
        tracked as a view (``how = "override"``), reviewed by the privacy officer (``restrictions.py``)."""
        return self.restrictions.break_glass(member, ref, reason)

    def redact(self, member: dict | None, rec: dict | None) -> dict | None:
        """What the member may see of a record (visibility.redact): every record handed to a member goes through
        it, on every page, list, export, API and agent context. Without the fields of a data class they may not read,
        what a subject's directive withholds, and a record out of their reach (a stub that says nothing of it)."""
        return visibility.redact(self, member, rec)

    def redact_all(self, member: dict | None, recs) -> list[dict]:
        reach = self.reach(member)  # one for the lot: what it read of the scopes it asks of once
        return [visibility.redact(self, member, r, reach=reach) for r in recs]

    # ------------------------------------------------------------------ access scoped to a record's members (reach.py)
    def reach(self, member: dict | None):
        """What the member may reach under scopes (``[members]`` and ``[access]``), for one request or call: build it
        where it is used and let it go; nothing is kept between requests, so a member removed from a scope loses it
        on their next one."""
        return reachmod.Reach(self, member)

    def kept_from(self, member: dict | None, ref: str | None, reaching: bool = False, reach=None) -> bool:
        """Whether a record (or a subject) at ``ref`` is out of the member's reach: what a subject's directive
        withholds from them (``Restrictions.withholds_from``), or a scope they are not in (``Hub.reach``). The one
        question to ask of a ref that is not read: a copy of its content made elsewhere (a step's output, a notice,
        a message) is shown only when it is no. ``reaching``: as ``withholds_from`` has it. ``reach``: the member's
        Reach already built (for one pass over many refs; ``self.reach(member)`` is made once and given to each)."""
        return bool(ref) and (self.restrictions.withholds_from(member, ref, reaching)
                              or (reach or self.reach(member)).keeps_from(ref))

    def _out_of_writers_reach(self, member: dict | None, ref: str | None) -> bool:
        """Whether a record a write check is about to name is out of the writer's reach (a scope they are not in, a
        directive): the check then says only what the writer's own value clashes with, never a title, key or ref of
        it. No member (a check run for the hub itself, a pack upgrade) and automation reach all of it."""
        return member is not None and self.kept_from(member, ref)

    def _scope_columns(self, rec: dict, strict: bool = False) -> dict:
        """What the record store keeps for scopes with a record (``nova/reach.py``, ``columns``); ``strict``: worked
        out from the records alone (a part's scope from its owner's record, not its column), to check a column by."""
        return reachmod.columns(self, rec, strict)

    def _scope_members_changed(self, actor: dict, scope_rec: dict, removed: list[str]) -> None:
        """Members were taken off a scope record (their ids in ``removed``). Called in the transaction that writes
        the scope record, after it is written. Their open work on what falls under it goes back to its role, with a note
        (``Engine.release_scope_work``); nothing else is done."""
        ref = f"{scope_rec['resourceType']}/{scope_rec['id']}"
        for mid in removed:
            if self.db.members.get(mid):
                self.engine.release_scope_work(mid, ref, actor, "removed from the " + self._scope_word(scope_rec))

    def _scope_word(self, scope_rec: dict) -> str:
        """What a scope record's type is called, in lower case: for the note on work released when a member leaves it."""
        rt = self.record_type_for_reading(scope_rec.get("resourceType") or "")
        return schema.mid_sentence(rt.label) if rt is not None else "scope"

    def search_records(self, member: dict, rtype: str | None = None, *, text: str | None = None,
                       limit: int | None = 200, subject: str | None = None, field: str | None = None,
                       since: str | None = None, until: str | None = None, offset: int = 0,
                       match: dict | None = None, order: dict | None = None) -> list[dict]:
        """Records as the member may see them (the store's search, then ``redact``), a page of them (``limit`` from
        ``offset``), counted in the database. A search by words matches only what the member may read of each
        record: the database looks for each word in the parts of the record whose data classes they read, so a
        hidden field's value never matches and nothing is read into the hub to be filtered. A range over a field
        they may not read is refused. ``match`` and ``order`` (a list's filters and sort, ``nova.listing.parse``, which
        leaves out any field they may not read) are run in the database.

        The member must read the type's data class, as for :meth:`read_record` (a caller that forgets to check
        does not leak a class); across every type (no ``rtype``), records of types they may not read are left out.
        A type takes in every type under it (one data class: a type under another keeps its parent's).
        ``member`` None (a lookup that sees only what every reader does) and the hub's own automation are not
        checked."""
        checked = member is not None and not visibility._sees_all(member)
        if checked and rtype:
            dc = self.class_or_none(rtype)
            if dc:
                self.require(member, "reader", f"data_class:{dc}", f"read {self.records_words(rtype)}")
        if field and rtype and visibility.hides_path(self, member, rtype, field):
            raise Denied(f"{member.get('name', '')} may not search {self.records_words(rtype)} by {field}")
        kin = self.family(rtype) if rtype else None
        if checked and kin:
            kin = self._readable_kin(member, rtype, kin)
            if not kin:
                return []
        listed = {k: v for k, v in (("match", match), ("order", order)) if v is not None}
        if listed and not hasattr(self.records, "reindex"):
            raise Invalid("a list is filtered and sorted in Nova's own record store, and this practice keeps its "
                          "records elsewhere")
        # reach: what the member may reach under scopes, in the query itself, so the rows, the offsets and every count
        # beside them leave out what is out of reach (a store that cannot be filtered keeps no scoped types)
        frag = self.reach_filter(member, kin)
        if frag:
            listed["reach"] = frag
        if not text:
            recs = self.redact_all(member, self.records.search(kin, subject=subject, limit=limit, field=field,
                                                               since=since, until=until, offset=offset, **listed))
            if member is None:
                recs = self.reachable(recs)  # no member reaches nothing closed: a stub of it says it is there
            return self._readable_only(member, recs) if checked and not rtype else recs
        recs = self._search_words(member, kin, text=text, limit=limit, subject=subject, field=field,
                                  since=since, until=until, offset=offset, listed=listed)
        if member is None:
            recs = self.reachable(recs)
        if checked and not rtype:
            recs = self._readable_only(member, recs)
        if not self.restrictions.any():
            return recs
        # what a patient's directive withholds never matches: a record shown masked is matched against what is shown
        from .records import search_text, words_of
        words = words_of(text)
        return [r for r in recs if not visibility.withheld(r) or all(w in search_text(r) for w in words)]

    def _readable_kin(self, member: dict, rtype: str, kin: list[str]) -> list[str]:
        """The types a search or count on ``rtype`` takes in for the member. A family shares one data class, so it is
        all of it or (for a member who may not read it) refused; but a core base type (Page) takes in types of
        several classes, and the member is given only the kinds they may read."""
        if rtype not in schema.bases():
            return kin
        return [t for t in kin if self.may_read(member, t)]

    def reach_filter(self, member: dict | None, types=None) -> dict | None:
        """The database condition that leaves out of a query on ``records`` what the member may not reach under
        scopes (``Reach.filter``), or None: no limit (the hub's own automation, no member, no scoped type, a store
        that is not Nova's own). AND it into every query a member's list, count, search or export is made of."""
        if member is None or not hasattr(self.records, "reindex"):
            return None
        return self.reach(member).filter(list(types) if types else None)

    def count_records(self, member: dict | None, rtype=None, *, subject: str | None = None) -> int:
        """How many records :meth:`search_records` would list for the member (a type and those under it, or every
        type), counted in the database with the same reach condition, so a count never differs from its list."""
        kin = self.family(rtype) if isinstance(rtype, str) else list(rtype) if rtype else None
        if kin and isinstance(rtype, str) and member is not None and not visibility._sees_all(member):
            kin = self._readable_kin(member, rtype, kin)
            if not kin:
                return 0
        if not hasattr(self.records, "count"):
            return len(self.records.search(kin, subject=subject, limit=None))
        return self.records.count(kin, subject=subject, reach=self.reach_filter(member, kin))

    def _reach_arg(self, member: dict | None, types) -> dict:
        """``{"reach": <condition>}`` for a call to the store's search, or nothing: what a member's own listing adds."""
        frag = self.reach_filter(member, types)
        return {"reach": frag} if frag else {}

    def require_reach(self, member: dict | None, ref: str) -> None:
        """Refuse, as opening the record is refused, when ``ref`` is out of the member's reach under scopes: for what
        reads a record's versions, comments or live text without reading the record (``read_record`` is the one
        that says why, and writes ``access.denied``). Nothing for the hub's own automation or a record they reach."""
        if member is not None and self.reach(member).keeps_from(ref):
            self.read_record(member, ref)  # raises the refusal
            raise Denied(f"{member.get('name', 'they')} may not open {ref}")  # (read_record always raises here)

    def within_reach(self, member: dict | None, recs) -> list[dict]:
        """``recs`` (unredacted, as the store gives them) without those out of the member's reach under scopes: for a
        caller that looked a record up as no one in particular (``member`` None: all of them, unchecked)."""
        if member is None:
            return list(recs)
        reach = self.reach(member)
        return [r for r in recs if not reach.keeps_from(r)]

    def reachable(self, recs) -> list[dict]:
        """``recs`` (records redacted for a member) without those that are out of the member's reach, which
        ``redact`` leaves as a stub: a list of what links to, sits under or is part of a record says nothing of
        them."""
        return [r for r in recs if not ((visibility.withheld(r) or {}).get("scope"))]

    def _readable_only(self, member: dict, recs: list[dict]) -> list[dict]:
        seen: dict[str, bool] = {}

        def ok(r):
            t = r.get("resourceType") or ""
            if t not in seen:
                dc = self.class_or_none(t)
                seen[t] = not dc or self.can(member, "reader", f"data_class:{dc}")
            return seen[t]
        return [r for r in recs if ok(r)]

    def _search_words(self, member: dict, kin: list[str] | None, *, text: str, limit: int | None, subject: str | None,
                      field: str | None, since: str | None, until: str | None, offset: int,
                      listed: dict | None = None) -> list[dict]:
        types = {t: self.record_type_for_reading(t) for t in kin} if kin else self.record_types()
        guarded = {t for t, rt in types.items() if visibility.hidden_fields(self, member, rt)}
        if guarded and hasattr(self.records, "reindex"):
            self._search_ready(guarded)
            classes = {f["data_class"] for rt in types.values() if rt is not None for f in rt.classed_fields}
            visible = {dc for dc in classes if member and self.can(member, "reader", f"data_class:{dc}")}
            plain = [t for t, rt in types.items() if rt is None or not rt.classed_fields]
            recs = self.records.search(kin, subject=subject, limit=limit, text=text, field=field, since=since,
                                       until=until, offset=offset, visible=visible, plain=plain, **(listed or {}))
            return self.redact_all(member, recs)
        if guarded:  # a store that cannot look in parts (a FHIR server): match what the member sees, here
            from .records import search_text, words_of
            words = words_of(text)
            recs = self.redact_all(member, self.records.search(kin, subject=subject, limit=None, text=text,
                                                               field=field, since=since, until=until))
            recs = [r for r in recs if all(w in search_text(r) for w in words)]
            return recs[offset:][:limit] if limit is not None else recs[offset:]
        if hasattr(self.records, "reindex"):
            self._search_ready(types)
            return self.redact_all(member, self.records.search(kin, subject=subject, limit=limit, text=text,
                                                               field=field, since=since, until=until, offset=offset,
                                                               **(listed or {})))
        return self.redact_all(member, self.records.search(kin, subject=subject, limit=limit, text=text,
                                                           field=field, since=since, until=until))

    VIEW_WINDOW = timedelta(minutes=15)

    def note_view(self, member: dict, ref: str, *, how: str = "opened") -> None:
        """Write down that a member saw a record (PHIA: a record of who looked at personal health information).
        People, agents and services are recorded; the same member seeing the same record again within
        ``VIEW_WINDOW`` is one view. Workflow automations act on records, and the track records those actions."""
        if not ref or member.get("kind") not in ("person", "agent", "service"):
            return
        # one view per visit however the record was seen; reading one of its files is a view of its own
        last = self.db.events.find_one({"subject": ref, "action": "record.viewed", "actor": member["id"],
                                        "data.how": "file" if how == "file" else {"$ne": "file"}},
                                       sort=[("seq", DESC)])
        if last and last["at"] >= (datetime.now(timezone.utc) - self.VIEW_WINDOW).replace(microsecond=0).isoformat().replace("+00:00", "Z"):
            return
        self.track.append(member, "record.viewed", ref, data={"how": how})

    def note_list(self, member: dict | None, recs, *, how: str = "list", what: str = "",
                  text: str | None = None) -> int | None:
        """Write down that a member was shown a list of records (a list page, a search, a dashboard widget, an MCP
        search): one ``records.listed`` event naming every record shown that is about a subject (a patient's), so
        the access report for each of them names this list. A list is what its rows show (titles, a name and birth
        date); opening one is a ``record.viewed`` of its own, and an export records each record it holds. The same
        member shown the same records again within ``VIEW_WINDOW`` is one listing. Returns the event, if written."""
        if not member or member.get("kind") not in ("person", "agent", "service"):
            return None
        subjects = self.subject_types()
        refs = []
        for r in recs or []:
            if not isinstance(r, dict) or not r.get("id") or not r.get("resourceType"):
                continue
            ref = f"{r['resourceType']}/{r['id']}"
            if r["resourceType"] in subjects or self.subject_of(r):
                refs.append(ref)
        if not refs:
            return None
        refs = list(dict.fromkeys(refs))
        digest = hashlib.sha256("\n".join(sorted(refs)).encode()).hexdigest()
        since = (datetime.now(timezone.utc) - self.VIEW_WINDOW).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        if self.db.events.find_one({"action": "records.listed", "actor": member["id"], "data.refs_sha256": digest,
                                    "data.how": how, "at": {"$gte": since}}, fields=["seq"]):
            return None
        return self.track.append(member, "records.listed", what or "records",
                                 data={"how": how, "count": len(refs), "refs": refs, "refs_sha256": digest,
                                       **({"search": text} if text else {})})

    # ------------------------------------------------------------------ files (attachments), in GridFS
    MAX_FILE = 25 * 1024 * 1024
    _CTYPE = re.compile(r"[a-z0-9][a-z0-9.+-]*/[a-z0-9][a-z0-9.+-]*")

    def add_file(self, member: dict, rtype: str, data: bytes, name: str = "", content_type: str = "") -> dict:
        """Keep a file for a record of ``rtype`` and return the attachment that names it, for the record's
        attachment field: ``{blob: <sha256>, name, contentType, size}``. Whoever may write that type's records
        may add one, and so may a workflow step (an automation), as it may make the record. Files are
        content-addressed: the same bytes added twice are one file."""
        rt = self._type(rtype)
        if member.get("kind") != "automation":
            self.require_writer(member, rt, f"attach files to {self.records_words(rtype)}")
        if not data:
            raise Invalid("the file is empty")
        if len(data) > self.MAX_FILE:
            raise Invalid(f"a file is at most {self.MAX_FILE // (1024 * 1024)} MB")
        name = re.sub(r"[\x00-\x1f\x7f]", "", (name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip()[:200]
        ctype = (content_type or "").split(";", 1)[0].strip().lower()
        ctype = ctype if self._CTYPE.fullmatch(ctype) else "application/octet-stream"
        sha = hashlib.sha256(data).hexdigest()
        self.db.put_file(sha, data, {"size": len(data), "contentType": ctype, "data_class": rt.data_class,
                                     "added_by": member["id"], "at": utcnow()})
        self.db.note_file(sha, adders=member["id"])  # the same bytes added again are one file with two adders
        with self.db:
            self.track.append(member, "file.added", f"file:{sha}",
                              data={"type": rtype, "size": len(data), "contentType": ctype})
        return {"blob": sha, "name": name or f"{sha[:12]}", "contentType": ctype, "size": len(data)}

    def read_file(self, member: dict, ref: str, blob: str) -> tuple[bytes, dict]:
        """A file a record names (now or in an earlier version), for a member who may read that record. Reading it
        is a view of the record, on the track like opening it. An agent answered off the premises reads no file
        (:meth:`answers_off_premises`)."""
        rtype, _, rid = ref.partition("/")
        self.require(member, "reader", f"data_class:{self.class_of(rtype)}", f"read {self.records_words(rtype)}")
        self.require_reach(member, ref)  # before the file is looked up: out of reach is refused as the record is
        if self.answers_off_premises(member):
            self.track.append(member, "access.denied", ref, data={
                "relation": "reader", "what": "read a file: its model is off the premises, and a file stays here"})
            raise Denied(f"{member.get('name') or member['id']} answers with a model off the premises: a file stays "
                         f"on the premises, read here by an agent whose models are")
        if not _SHA256.fullmatch(blob or ""):
            raise NotFound("there is no such file")
        named = None
        masked = self.restrictions.mask(member, self.records.read(rtype, rid))
        for v in self.db.record_versions.find({"type": rtype, "id": rid}, sort=[("version", DESC)], fields=["data"]):
            # a file in what a restriction withholds from them is withheld too
            seen = self.restrictions.apply(member, v["data"]) if masked else v["data"]
            named = next((a for a in _files_in(seen) if a["blob"] == blob), None)
            if named:
                break
        got = self.db.get_file(blob) if named else None
        if got is None:
            raise NotFound(f"{ref} has no such file")
        data, meta = got
        self.note_view(member, ref, how="file")
        return data, {"name": named.get("name") or blob[:12], "contentType": meta.get("contentType")
                      or "application/octet-stream", "size": len(data)}

    def _reads_file_in(self, member: dict, ref: str, blob: str) -> bool:
        """Whether the member may read the file through the record ``ref``: they read that record's class, and some
        version of it, as a subject's directive lets them see it, names the file (``read_file``'s rule)."""
        rtype, _, rid = ref.partition("/")
        dc = self.class_or_none(rtype)
        if not rid or dc is None or not self.can(member, "reader", f"data_class:{dc}") \
                or self.answers_off_premises(member) or self.reach(member).keeps_from(ref):
            return False
        cur = self.records.read(rtype, rid)
        if cur is None:
            return False
        masked = self.restrictions.mask(member, cur)
        for v in self.db.record_versions.find({"type": rtype, "id": rid}, sort=[("version", DESC)], fields=["data"]):
            seen = self.restrictions.apply(member, v["data"]) if masked else v["data"]
            if any(a["blob"] == blob for a in _files_in(seen)):
                return True
        return False

    def _file_words(self, rt, data: dict) -> dict:
        """The words of each file a write names in an attachment field a text field is filled from (``from_file``),
        by the text field's path: ``{path: (blob, words)}``. Read before the write's transaction (a file is kept
        outside any); a file with no words here (a picture, a scan) is left out."""
        out = {}
        for f in rt.fields:
            src = rt.field(f["from_file"]) if f.get("from_file") else None
            att = schema.first(data, src["path"]) if src else None
            if not (isinstance(att, dict) and _SHA256.fullmatch(str(att.get("blob") or ""))):
                continue
            got = self.db.get_file(att["blob"])
            words = filetext.text_of(got[0], att.get("name") or "", att.get("contentType") or got[1].get(
                "contentType") or "") if got else None
            if words:
                out[f["path"]] = (att["blob"], words[:f["max_length"]] if f.get("max_length") else words)
        return out

    def _fill_from_files(self, rt, before: dict | None, after: dict, words: dict) -> dict:
        """A text field filled from a file (``from_file``) takes the words of a file the write newly names, unless
        the same write gives that field itself (what a person typed is kept)."""
        for f in rt.fields:
            got = words.get(f["path"])
            if not got:
                continue
            src = rt.field(f["from_file"])
            was = (schema.first(before or {}, src["path"]) or {})
            if isinstance(was, dict) and was.get("blob") == got[0]:
                continue  # the same file as before: its words were taken then, or replaced by someone since
            if schema.first(after, f["path"]) not in (None, "") and \
                    schema.first(after, f["path"]) != schema.first(before or {}, f["path"]):
                continue
            after = schema.put(after, f["path"], got[1])
        return after

    def _check_files_named(self, member: dict, rec: dict, before: dict | None, vouched=()) -> list[str]:
        """A record names a file only for a writer who could already get at it: the record named it before, they
        added those bytes themselves, or they may read it in a record that names it. Files are read through the
        records that name them (``read_file``), so without this, naming any file's hash in a record of one's own
        would be the way to read it, whatever its data class and whatever a directive keeps from the writer.
        A workflow's step (an automation) carries files from record to record as the workflow says. ``vouched``:
        files the hub itself put there for this writer (an office session's working copy). Returns the files the
        record newly names."""
        had = {a["blob"] for a in _files_in(before or {})}
        new = list(dict.fromkeys(a["blob"] for a in _files_in(rec) if a["blob"] not in had))
        if member.get("kind") == "automation":
            return new
        for blob in new:
            if blob in vouched:
                continue
            meta = self.db.file_meta(blob) or {}
            if member.get("id") in (meta.get("adders") or [meta.get("added_by")]):
                continue
            if any(self._reads_file_in(member, r, blob) for r in (meta.get("records") or [])[:200]):
                continue
            self.db.surviving(lambda blob=blob: self.track.append(
                member, "access.denied", f"file:{blob}", data={"what": "attach a file they may not read"}))
            raise Denied(f"{member['name']} may not attach the file {blob[:12]}…: add the file first, or attach "
                         f"one from a record you read")
        return new

    def views_of(self, member: dict, ref: str, limit: int = 200) -> list[dict]:
        """Who saw a record, newest first. A policy owner (the privacy officer) reads it."""
        self.require(member, "policy_owner", "practice:main", "see who viewed a record")
        return [{k: r[k] for k in ("actor", "actor_kind", "at", "data")}
                for r in self.db.events.find({"subject": {"$in": self.refs_of(ref)}, "action": "record.viewed"}, sort=[("seq", DESC)],
                                             limit=limit)]

    ACCESS_ACTIONS = ("record.viewed", "records.exported", "record.created", "record.updated", "record.transitioned",
                      "record.linked", "record.unlinked", "record.signed")
    LISTED = "records.listed"  # a list or search that showed the record among others: found by data.refs

    def access_report(self, member: dict, subject: str) -> list[dict]:
        """Everyone (people, agents, services) who saw or changed anything in a subject's file, oldest first: what
        a custodian gives a patient who asks who looked at their information. A policy owner (the privacy officer)
        runs it, across every data class: it names records and who touched them, not what they say."""
        self.require(member, "policy_owner", "practice:main", "report who accessed a file")
        if "/" not in (subject or ""):
            raise Invalid("name the subject as Type/id")
        refs = {subject} | {f"{r['resourceType']}/{r['id']}" for r in self.records.search(subject=subject, limit=None)}
        # and every record that was ever about the subject, even if it is about someone else now
        refs |= {f"{r['type']}/{r['id']}" for r in self.db.record_versions.find({"refs": subject},
                                                                                fields=["type", "id"])}
        ordered = sorted({x for r in refs for x in self.refs_of(r)})
        rows = self.db.events.find({"$or": [{"subject": {"$in": ordered}, "action": {"$in": list(self.ACCESS_ACTIONS)}},
                                            {"action": self.LISTED, "data.refs": {"$in": ordered}}]},
                                   sort=[("seq", ASC)], fields=["seq", "at", "actor", "actor_kind", "action", "subject",
                                                                "data.how", "data.format", "data.refs", "data.search"])
        names = {m["id"]: m["name"] for m in self.db.members.find({}, fields=["id", "name"])}
        self.track.append(member, "access.reported", subject, data={"events": len(rows)})

        def record_of(r):
            if r["action"] != self.LISTED:
                return r["subject"]
            shown = [x for x in (r.get("data") or {}).get("refs", []) if x in refs]
            return subject if subject in shown else (shown[0] if shown else r["subject"])

        def how_of(r):
            d = r.get("data") or {}
            if r["action"] == self.LISTED:
                return f"in a list ({d.get('how', 'list')}" + (f", search {d['search']!r}" if d.get("search") else "") + ")"
            return _how(d)
        return [{"seq": r["seq"], "at": r["at"], "who": r["actor"], "name": names.get(r["actor"], r["actor"]),
                 "kind": r["actor_kind"], "action": r["action"].split(".", 1)[1], "record": record_of(r),
                 "how": how_of(r)} for r in rows]

    def record_history(self, member: dict, ref: str) -> list[dict]:
        rtype, rid = ref.split("/", 1)
        self.require(member, "reader", f"data_class:{self.class_of(rtype)}", f"read {self.records_words(rtype)}")
        self.require_reach(member, ref)
        self.note_view(member, ref, how="history")
        rows = self.db.record_versions.find({"type": rtype, "id": rid}, sort=[("version", DESC)])
        return [{**{k: v for k, v in r.items() if k not in ("_id", "refs")}, "data": self.redact(member, r["data"])}
                for r in rows]

    def named_refs(self, ref: str | None, name: str) -> list[str]:
        """The records a record names in one of its reference fields (``name``: the field, or the list it sits in,
        as a change order's ``parts``), in order, each once."""
        if not ref or "/" not in ref:
            return []
        rtype, rid = ref.split("/", 1)
        rt, rec = self.record_type(rtype), self.records.read(rtype, rid)
        if not rt or not rec:
            return []
        out: list[str] = []
        for f in rt.references:
            if f["name"] == name or f["path"].split(".")[0] == name:
                out += [r for r in (schema.ref_of(v) for v in schema.get(rec, f["path"])) if r and r not in out]
        return out

    def not_by_refusal(self, names, member: dict, ref: str | None, rec: dict | None = None, *,
                       before: int | None = None, you: bool = False) -> str | None:
        """Why a ``not_by`` keeps ``member`` off work on the record ``ref`` (a step's on its run's record, or a
        signature's), in words, or None. Names it judges: ``record.editors`` (whoever wrote the record as it stands;
        with ``before``, in the versions before that one), ``record.<field>.editors`` (whoever wrote a record that
        reference field names, as it stands) and ``record.<field>`` (whoever that member field names, one or a list).
        ``rec``: the record as the work finds it (read when not given). Any other name (``run``, a step's) is the
        engine's. A ``record.<field>`` the type has no member field for keeps everyone off: it fails closed.
        ``you``: said to the member, what they did first ("you reported it: whoever reported it does not also do
        this"); a member field is named in words, as its label reads (``schema.member_whoever``)."""
        if not ref:
            return None
        who = member.get("id")
        for name in names or []:
            if name == "record.editors":
                if who in self.revision_authors(ref, before=before):
                    return (("you wrote or changed it: " if you else "")
                            + "whoever wrote or changed this record does not also approve it")
            elif m := wfmod.NAMED_EDITORS.fullmatch(name):
                wrote = [r for r in self.named_refs(ref, m.group(1)) if who in self.revision_authors(r)]
                if wrote:
                    title = self.title(self.records.read(*wrote[0].split('/', 1)))
                    return ((f"you wrote or changed {title}: " if you else "")
                            + f"whoever wrote or changed {title} (in its {m.group(1).replace('_', ' ')}) does not "
                              f"also do this")
            elif m := wfmod.NAMED_MEMBERS.fullmatch(name):
                rt = self.record_type(ref.split("/", 1)[0])
                f = rt.field(m.group(1)) if rt else None
                if not f or f["type"] != "member":
                    return (f"it is kept from whoever {name} names, and a {schema.mid_sentence(rt.label) if rt else 'record'} has "
                            f"no such member field: nobody does it until that is mended")
                rec = rec if rec is not None else (self.records.read(*ref.split("/", 1)) or {})
                named = [v for got in schema.get(rec, f["path"]) for v in (got if isinstance(got, list) else [got])]
                if who in {str(v).removeprefix("member:") for v in named if v}:
                    return ((f"{schema.member_fact(f)}: " if you else "")
                            + f"{schema.member_whoever(f)} does not also do this")
        return None

    def revision_authors(self, ref: str, before: int | None = None) -> set[str]:
        """Who wrote what the record says now: whoever created it or changed a field other than its lifecycle state,
        since it was last in its lifecycle's ``in_use`` state (the approved revision others reviewed). Moving a
        record through its lifecycle does not make someone its author. With ``before``, the versions before that one
        (a move that is a step's work is judged on the record it found, not on the fields its own write fills)."""
        rtype, rid = ref.split("/", 1)
        rt = self.record_type(rtype)
        lc = rt.lifecycle if rt else None
        rows = self.db.record_versions.find({"type": rtype, "id": rid,
                                             **({"version": {"$lt": before}} if before else {})},
                                            sort=[("version", ASC)])
        authors: set[str] = set()
        prev = None
        for r in rows:
            d = r["data"]
            state = schema.first(d, lc["path"]) if lc else None
            if lc and lc.get("in_use") and state == lc["in_use"] and r is not rows[-1]:
                authors, prev = set(), d  # an approved revision: later edits start a new one
                continue
            strip = (lambda x: {k: v for k, v in x.items() if not (lc and k == lc["path"].split(".")[0])
                                and k not in ("meta", "revision")})
            if prev is None or strip(d) != strip(prev):
                authors.update(r.get("authors") or [r["actor"]])  # a version several people wrote together names them
            prev = d
        return authors

    def in_use_version(self, member: dict, ref: str) -> dict | None:
        """While a record is being revised, the last version of it in its lifecycle's ``in_use`` state (the approved
        document staff keep working from). None when the record is in that state now, or never was, or says just
        what that version said (moved on from it with nothing changed, as a requirement verified after approval). What
        only a workflow writes (``by = "workflow"``: the verification a requirement stands by, the change that holds
        it) is the workflow's note on the record, not what was approved, so it is not compared."""
        rt = self.record_type(ref.split("/", 1)[0])
        lc = rt.lifecycle if rt else None
        if not lc or not lc.get("in_use"):
            return None
        rec = self.read_record(member, ref)
        if schema.first(rec, lc["path"]) not in lc.get("revising", []):
            return None  # in use now, or withdrawn (obsolete): nothing older is to be followed
        noted = [f["path"] for f in rt.fields if f.get("by") == "workflow" and "*" not in f["path"]]

        def said(d: dict) -> str:
            for p in noted:
                d = schema.put(d, p, None)
            return self._own_digest(d)
        for v in self.record_history(member, ref):
            if schema.first(v["data"], lc["path"]) == lc["in_use"]:
                if said(v["data"]) == said(rec):
                    return None
                from . import keep  # an agent is given the version in use framed, as it is given the record
                return keep.framed_history(self, member, ref, [v])[0]
        return None

    def hand_links(self, member: dict, ref: str) -> dict[str, list[str]]:
        """The links made by hand from this record that the member may read, by rel: {rel: [Type/id]}."""
        out: dict[str, list[str]] = {}
        for r in self.db.links.find({"from_ref": ref, "hand": True}, sort=[("rel", ASC), ("to_ref", ASC)]):
            rt = self.record_type(r["to_ref"].split("/")[0])
            if rt and self.can(member, "reader", f"data_class:{rt.data_class}"):
                out.setdefault(r["rel"], []).append(r["to_ref"])
        return out

    def link(self, member: dict, ref: str, rel: str, to: str, *, cause: int | None = None,
             run_id: str | None = None) -> dict:
        """A person links a record to another, by a link its type allows (``[[link]]``): one that is not made by
        filling in a field. Whoever may write the record may link it, to a record they may read, while it is not
        locked; a link it allows once replaces none (unlink the one there first)."""
        return self._hand_link(member, ref, rel, to, True, cause, run_id)

    def unlink(self, member: dict, ref: str, rel: str, to: str, *, cause: int | None = None,
               run_id: str | None = None) -> dict:
        return self._hand_link(member, ref, rel, to, False, cause, run_id)

    def _hand_link(self, member, ref, rel, to, make, cause, run_id) -> dict:
        rtype, rid = ref.split("/", 1)
        rt = self._type(rtype)
        if member.get("kind") != "automation":
            self.require_writer(member, rt, f"link {self.records_words(rtype)}", run_id=run_id)
        # both ends are in the member's reach, and one that is missing is refused as one out of reach is: a link
        # or an unlink must not tell which records exist (nor what is linked to them)
        self.reached_record(member, ref, f"{'link' if make else 'unlink'} this {self._label_of(rtype)}")
        x = rt.link(rel)
        if not x:
            raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} has no link {rel!r}"
                          + (f" (its links: {', '.join(y['rel'] for y in rt.allowed_links())})" if rt.allowed_links() else ""))
        if x.get("field"):
            raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))}'s {x['label'].lower()} is a field: fill it in on the record instead")
        if not schema.REF_TEXT.fullmatch(to or ""):
            raise Invalid("link to a record (Type/id)")
        ttype, tid = to.split("/", 1)
        trt = self.record_type(ttype)
        if not trt or ("*" not in x["to"] and ttype not in self.concrete(x["to"])):
            raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))}'s {x['label'].lower()} is a {' or '.join(self._labels(x['to']))}, "
                          f"not a {schema.mid_sentence(trt.label) if trt else ttype}")
        self.reached_record(member, to, f"{'link to' if make else 'unlink from'} this {self._label_of(ttype)}")
        with self.db:
            rec = self.records.read(rtype, rid)
            if not rec:
                raise NotFound(f"there is no {ref}")
            if make:
                self.require(member, "reader", f"data_class:{trt.data_class}", f"read {ttype} records") \
                    if member.get("kind") != "automation" else None
                if not self.records.read(ttype, tid):
                    raise NotFound(f"there is no {to}")
                if to == ref:
                    raise Invalid("a record is not linked to itself")
            st = schema.first(rec, rt.lifecycle["path"]) if rt.lifecycle else None
            if schema.sealed(rt, st):
                raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} that is {rt.state_label(st).lower()} is final: nothing links "
                              f"or unlinks it")
            if rt.lifecycle and st in rt.lifecycle.get("locked", []) and not self._by_workflow(member, run_id):
                raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} that is {rt.state_label(st).lower()} is not linked or unlinked")
            key = f"{ref}|{rel}|{to}"
            there = self.db.links.find_one({"_id": key})
            if make:
                if there:
                    return {"ref": ref, "rel": rel, "to": to, "changed": False}
                if not x["many"] and self.db.links.count({"from_ref": ref, "rel": rel}):
                    raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} has one {x['label'].lower()}: unlink the one it has first")
                self.db.links.insert({"_id": key, "from_ref": ref, "rel": rel, "to_ref": to, "hand": True})
            else:
                if not there or not there.get("hand"):
                    raise NotFound(f"{ref} is not linked to {to} as {x['label'].lower()}")
                self.db.links.delete({"_id": key})
            action = "record.linked" if make else "record.unlinked"
            first = self.track.append(member, action, ref, cause=cause, run_id=run_id, data={"rel": rel, "to": to})
            # and on the record it points at, which shows the link too (its backlink): the same change, its other end
            self.track.append(member, action, to, cause=first, run_id=run_id,
                              data={"rel": rel, "from": ref, "back": x.get("back") or x["label"]})
        return {"ref": ref, "rel": rel, "to": to, "changed": True}

    def _labels(self, types: list[str]) -> list[str]:
        return [(self.record_type(t).label.lower() if self.record_type(t) else t) for t in types]

    def linked(self, member: dict, ref: str) -> list[dict]:
        """Records that point at this one, that the member may read and reach: (rel, ref). One out of their reach
        under scopes is not among them, nor counted."""
        out, reach = [], self.reach(member)
        for r in self.db.links.find({"to_ref": ref}, sort=[("from_ref", ASC), ("rel", ASC)]):
            t = r["from_ref"].split("/")[0]
            rt = self.record_type(t)
            if rt and self.can(member, "reader", f"data_class:{rt.data_class}") and not reach.keeps_from(r["from_ref"]):
                out.append({"rel": r["rel"], "ref": r["from_ref"]})
        return out

    # ------------------------------------------------------------------ formatted text and trees of records
    def mention_ref(self, rt: schema.RecordType | None, target: str) -> str | None:
        """The record a ``[[target]]`` in a record of ``rt`` points at: ``Type/id`` as written (a type above the
        record's own finds it), the record of the same family (the types from the top of ``rt``'s chain down)
        titled ``target`` (case and accents aside; for a type under a core base that makes one tree of its types, the
        page of any kind under it: its own kind's first, else the oldest), else the record of any type that people name
        so: its key (DOC-7),
        its own number or its identifier (SOP-014; :meth:`find_key`). None when there is none: a link not yet made."""
        from .records import fold
        if target.startswith("work:"):
            return None
        if schema.REF_TEXT.fullmatch(target):
            return self.resolve_ref(target) if self.record_type(target.partition("/")[0]) else None
        key = fold(target).strip()
        kin = self._titled_family(rt) if rt is not None else []  # text outside a record (a draft): keys only
        if key and kin:
            own = self.family(self.root_of(rt))
            if rt is not None and schema.tree_base(rt):
                # a page of a tree by a base: its own kind's page first, else the oldest of the other kinds' pages
                for among in (own, [t for t in kin if t not in own]):
                    rows = self.db.titles.find({"type": {"$in": among}, "key": key}) if among else []
                    if rows:
                        return self._oldest([r["_id"] for r in rows])
            else:
                row = self.db.titles.find_one({"type": {"$in": kin}, "key": key}, sort=[("_id", 1)])
                if row:
                    return row["_id"]
        found = self.find_key(None, target.strip()) if key else None  # linked for everyone; shown to who may read it
        return (found or {}).get("ref")

    def _oldest(self, refs: list[str]) -> str:
        """The record of ``refs`` made first: its first version's time (to the second), then the place of its creation
        on the track; the ref only decides what neither does."""
        def made(ref):
            row = self.db.record_versions.get(f"{ref}@1")
            at = (row or {}).get("at") or ""
            return at, ref
        refs = sorted(refs)
        best = min(made(r)[0] for r in refs)
        tied = [r for r in refs if made(r)[0] == best]
        if len(tied) == 1:
            return tied[0]

        def placed(ref):
            ev = self.db.events.find_one({"subject": {"$in": self.refs_of(ref)}, "action": "record.created"},
                                         sort=[("seq", 1)])
            return ((ev or {}).get("seq") or 1 << 62, ref)
        return min(tied, key=placed)

    def _titled_family(self, rt: schema.RecordType, skip: str | None = None) -> list[str]:
        """The types whose titles a ``[[title]]`` in a record of ``rt`` is looked up among (its family, from the top
        of its chain; for a type under a core base that makes one tree of its types, every type under that base),
        each with its titles indexed."""
        base = schema.tree_base(rt)
        kin = self.family(base.id) if base is not None else self.family(self.root_of(rt))
        for t in kin:
            krt = rt if t == rt.id else self.record_type(t)
            if krt is not None:
                self._index_titles(krt, skip=skip)
        return kin

    def _index_titles(self, rt: schema.RecordType, skip: str | None = None) -> None:
        """Fill the title index, and the titles each record names, for a type whose records were written before it
        had one (once per type). ``skip``: the record being written now, which its own write indexes."""
        from .records import fold
        # indexed again once (.2): a choice in a title is said by its words now (Repair 2026, not repair 2026)
        if self.db.get_setting(f"titles.indexed.2.{rt.id}"):
            return
        self.db.set_setting(f"titles.indexed.2.{rt.id}", True)
        for r in self.records.search(rt.id, limit=None):
            ref = f"{rt.id}/{r['id']}"
            if ref == skip:
                continue
            self.db.titles.replace({"_id": ref, "type": rt.id, "key": fold(self.title(r)).strip()})
            for key in {fold(t).strip() for t in self.mention_targets(rt, r)
                        if not t.startswith("work:") and not schema.REF_TEXT.fullmatch(t)} - {""}:
                self.db.mention_names.replace({"_id": f"{ref}|{key}", "from_ref": ref, "type": rt.id, "key": key})

    def mention_links(self, rt: schema.RecordType, rec: dict) -> list[tuple[str, str]]:
        """("mentions", Type/id) for every ``[[...]]`` in the record's formatted text that names a record."""
        out = set()
        for target in self.mention_targets(rt, rec):
            ref = self.mention_ref(rt, target)
            if ref and ref != f"{rt.id}/{rec.get('id')}":
                out.add(("mentions", ref))
        return sorted(out)

    @staticmethod
    def mention_targets(rt: schema.RecordType, rec: dict) -> list[str]:
        return [t for f in rt.fields if f["type"] == "markdown" for v in schema.get(rec, f["path"])
                if isinstance(v, str) for t, _ in markup.mentions(v)]

    def parent_of(self, rt: schema.RecordType, rec: dict) -> str | None:
        return schema.ref_of(schema.first(rec, rt.parent)) if rt.parent else None

    def tree_types(self, rtype: str) -> list[str]:
        """The types that share a tree with this one: it, then each type whose parent may be one of this type and
        which this type may sit under (a wiki's pages and its procedures). One tree, one navigator."""
        rt = self.record_type(rtype)
        if not rt or not rt.parent:
            return [rtype] if rt else []
        if rt.owner and rt.parent == rt.owner["path"]:  # the owners are the tree: the types of one family walk it as one
            kin = {rtype, *rt.ancestors} - {schema.ROOT} - set(schema.bases())
            return [rtype] + [tid for tid, other in sorted(self.record_types().items())
                              if tid != rtype and not other.abstract and other.owner and other.parent == other.owner["path"]
                              and kin & ({tid, *other.ancestors} - {schema.ROOT} - set(schema.bases()))]
        mine = rt.field(rt.parent)["target"]
        base = schema.tree_base(rt)  # under a core base that names a parent: every type under it has the one tree
        out = [rtype]
        for tid, other in sorted(self.record_types().items()):
            if tid == rtype or not other.parent or other.abstract:  # an abstract type holds no records
                continue
            if (base is not None and other.is_a(base.id)) or \
                    (any(other.is_a(m) for m in mine) and any(rt.is_a(t) for t in other.field(other.parent)["target"])):
                out.append(tid)
        return out

    def _rt_of(self, rec: dict):
        return self.record_type(rec.get("resourceType", ""))

    def ancestors(self, member: dict, ref: str) -> list[dict]:
        """The records above this one in its tree, top first, that the member may read (``resourceType`` says which
        type each is)."""
        t, _, rid = ref.partition("/")
        rt = self.record_type(t)
        out, seen = [], {ref}
        rec = self.records.read(t, rid) if rt and rt.parent else None
        while rec:
            rrt = self._rt_of(rec)
            up = self.parent_of(rrt, rec) if rrt else None
            if not up or up in seen or len(out) > 50:
                break
            seen.add(up)
            rec = self.records.read(*up.split("/", 1))
            if rec and self.may_read(member, rec["resourceType"]):
                shown = self.redact(member, rec)
                if not self.reachable([shown]):  # above one they may not reach: the way up ends there
                    break
                out.append(shown)
            elif rec is None or not self.may_read(member, up.split("/", 1)[0]):
                break
        return list(reversed(out)) if self.may_read(member, t) else []

    def children(self, member: dict, ref: str) -> list[dict]:
        """The records directly under this one in its tree, by title, of any type in the tree that the member may
        read."""
        t = ref.split("/", 1)[0]
        rt = self.record_type(t)
        if not rt or not rt.parent or not self.may_read(member, t):
            return []
        kids = []
        for kt in self.tree_types(t):
            krt = self.record_type(kt)
            if not self.may_read(member, kt):
                continue
            rel = krt.field(krt.parent)["rel"] or krt.parent
            kids += [self.records.read(*r["from_ref"].split("/", 1)) for r in self.db.links.find(
                {"to_ref": ref, "rel": rel, "from_ref": {"$regex": f"^{re.escape(kt)}/"}})]
        return sorted(self.reachable(self.redact(member, k) for k in kids if k),
                      key=lambda r: natural_key(self.title(r)))

    # ------------------------------------------------------------------ parts and links
    def part_types(self, rtype: str) -> list[schema.RecordType]:
        """The types whose records are parts of a record of ``rtype`` (``part_of`` naming it), by ``order``."""
        out = [rt for rt in self.record_types().values()
               if rt.part_of and not rt.abstract and rtype in self.concrete(rt.part_of["target"])]
        return sorted(out, key=lambda rt: (rt.order, rt.id))

    def owner_of(self, rec: dict) -> str | None:
        """The record that owns a part (``Type/id``), or None when its type is not part of another."""
        rt = self.record_type(rec.get("resourceType") or "")
        if not rt or not rt.part_of:
            return None
        return schema.ref_of(schema.first(rec, rt.part_of["path"]))

    def owner_ref(self, ref: str) -> str | None:
        """The record that owns the part ``ref`` names, by reference. A part never changes owner (``update_record``
        refuses it), so what is found once is kept."""
        cache = self.__dict__.setdefault("_owners", {})
        if ref in cache:
            return cache[ref]
        t, _, rid = ref.partition("/")
        rt = self.record_type(t)
        if not rt or not rt.part_of or not rid:
            return None
        rec = self.records.read(t, rid)
        owner = self.owner_of(rec) if rec else None
        if owner:
            cache[ref] = owner
        return owner

    def part_slugs(self, rtype: str) -> dict[str, schema.RecordType]:
        """The part types of ``rtype`` by their slug: the words that follow its address for its parts."""
        return {rt.slug: rt for rt in self.part_types(rtype)}

    def parts(self, member: dict, ref: str) -> tuple[dict[str, list[dict]], int]:
        """A record's parts, per part type (every part type of its type, even with none yet), newest first, that
        the member may read; and how many it may not."""
        out, hidden = {}, 0
        for rt in self.part_types(ref.split("/", 1)[0]):
            if not self.may_read(member, rt.id):
                f = rt.field(rt.part_of["field"])
                hidden += self.db.links.count({"to_ref": ref, "rel": f["rel"] if f else rt.part_of["field"],
                                               "from_ref": {"$regex": f"^{re.escape(rt.id)}/"}})
                continue
            recs = self._part_records(ref, rt, exact=True)
            shown = self.reachable(self.redact_all(member, recs))
            for r in shown:
                if not visibility.withheld(r) or not visibility.withheld(r).get("whole"):
                    self.note_view(member, f"{rt.id}/{r['id']}", how=f"part of {ref}")
            out[rt.id] = sorted(shown, key=lambda r: schema.record_date(rt, r), reverse=True)
        return out, hidden

    def tree(self, member: dict, rtype: str, where=None) -> list[tuple[int, dict]]:
        """Every record in a tree, as (depth, record) in reading order: each under its parent, each level by title
        (the numbers in it by value: Stage 2 before Stage 10).
        A record whose parent is missing or filtered out sits at the top. The tree holds every type that shares
        it (``tree_types``) that the member may read; ``resourceType`` says which each is."""
        rt = self.record_type(rtype)
        if not rt or not self.may_read(member, rtype):
            return []
        recs = [r for t in self.tree_types(rtype) if self.may_read(member, t)
                for r in self.redact_all(member, self.records.search(t, limit=None, **self._reach_arg(member, [t])))
                if where is None or where(r)]
        ids = {f"{r['resourceType']}/{r['id']}" for r in recs}
        under: dict = {}
        for r in recs:
            rrt = self._rt_of(r)
            up = self.parent_of(rrt, r) if rrt and rrt.parent else None
            under.setdefault(up if up in ids else None, []).append(r)
        out, seen = [], set()

        def walk(key, depth):
            for r in sorted(under.get(key, []), key=lambda x: natural_key(self.title(x))):
                ref = f"{r['resourceType']}/{r['id']}"
                if ref in seen:
                    continue
                seen.add(ref)
                out.append((depth, r))
                walk(ref, depth + 1)
        walk(None, 0)
        for r in recs:  # a loop no write lets in, but never hidden if one is there
            if f"{r['resourceType']}/{r['id']}" not in seen:
                out.append((0, r))
        return out

    def navigator(self, member: dict, rtype: str, ref: str | None = None) -> dict | None:
        """A tree's second navigation column, for the member: its tops (spaces), and the tree of the top the open
        record is in. Records in their type's hidden states are left out, but the open one and those above it
        never. Opened from any type in the tree, it is the tree of the first type in it that has a navigator."""
        rt = self.record_type(rtype)
        if rt and not rt.navigator and not rt.parent:  # a record that owns a tree's pages (a space): the tree's navigator
            host = next((t for t in self.record_types().values() if t.navigator and t.navigator.get("says_tops") and t.owner
                         and not t.part_of and any(rt.is_a(x) for x in t.owner["target"])), None)
            if host is not None and rt.id not in self.tree_types(host.id):
                rtype, rt = host.id, host
        if rt and (not rt.navigator or (schema.tree_base(rt) and not rt.navigator["says_tops"])):
            # the type that gives the tree's tops: in a tree of several types by one base, the one that says them
            # (the others only hide their own states); else the first with a navigator
            tree = [self.record_type(t) for t in self.tree_types(rtype)]
            gives = next((t for t in tree if t.navigator and t.navigator["says_tops"]), None)
            rtype = gives.id if gives else next((t.id for t in tree if t.navigator and not schema.tree_base(t)), rtype)
            rt = self.record_type(rtype)
        if not rt or not rt.navigator or (schema.tree_base(rt) and not rt.navigator["says_tops"]) \
                or not self.may_read(member, rtype):
            return None
        refof = lambda r: f"{r['resourceType']}/{r['id']}"
        above = self.ancestors(member, ref) if ref else []
        keep = {ref} | {refof(a) for a in above}

        def shown(r):
            if refof(r) in keep:
                return True
            trt = self._rt_of(r)
            if not trt or not trt.lifecycle:
                return True
            # a kind in a tree by a base hides only the states its own type names; any other tree: the one navigator's
            hide = set((trt.navigator or ({"hide": []} if schema.tree_base(trt) else rt.navigator))["hide"])
            return schema.first(r, trt.lifecycle["path"]) not in hide
        rows = self.tree(member, rtype, where=shown)
        spaces = self._navigator_spaces(rt, rtype)
        if spaces:  # the tree's pages are owned by records outside it (a wiki's spaces): they are its tops
            return self._space_navigator(member, rt, rtype, ref, rows, above, spaces, keep)
        tops = [r for d, r in rows if d == 0]
        top = next((refof(a) for a in above), ref) if ref else None
        tree, inside = [], False
        for d, r in rows:
            if d == 0:
                inside = refof(r) == top
            if inside and d > 0:
                tree.append((d - 1, r))
        return {"label": rt.navigator["tops"], "type": rtype, "tops": tops, "top": top, "tree": tree, "open": keep}

    def _navigator_spaces(self, rt: schema.RecordType, rtype: str) -> list[str]:
        """The types that own the pages of a tree and are not in it (a wiki's spaces, ``owner = ["WikiSpace",
        "WikiPage"]``): what the navigator lists as tops when a type has some, in place of its top pages."""
        if not rt.owner or rt.part_of:
            return []
        tree = set(self.tree_types(rtype))
        return [t for t in self.concrete(rt.owner["target"]) if t not in tree]

    def _space_navigator(self, member: dict, rt, rtype: str, ref: str | None, rows: list, above: list[dict],
                         space_types: list[str], keep: set) -> dict:
        """The navigator of a tree whose pages are owned by spaces: the spaces the member may read, then the pages of
        the open space (a page's space is its top page's owner, up its owner chain)."""
        refof = lambda r: f"{r['resourceType']}/{r['id']}"
        tops = [self.redact(member, r) for t in space_types if self.may_read(member, t)
                for r in self.records.search(t, limit=None, **self._reach_arg(member, [t]))]
        tops = sorted(self.reachable(tops), key=lambda r: natural_key(self.title(r)))
        known = {refof(r) for r in tops}
        top = None
        if ref and ref.split("/", 1)[0] in space_types:
            top = ref
        elif ref:
            root = refof(above[0]) if above else ref
            top = next((o for o in self.owner_chain(self.records.read(*root.split("/", 1))) if o in known), None)
        tree, mine = [], False
        for d, r in rows:
            if d == 0:
                mine = self.direct_owner(r) == top if top else False
            if mine:
                tree.append((d, r))
        return {"label": rt.navigator["tops"], "type": rtype, "tops": tops, "top": top, "tree": tree, "open": keep,
                "spaces": True}

    def _member_ids(self) -> set[str]:
        return set(self.db.members.distinct("_id"))

    def _role_problems(self, rt: schema.RecordType, rec: dict, before: dict | None) -> list[str]:
        """A field with ``roles`` (a member field, or a reference to members) names only members holding one of them.
        Checked for the members a write adds: a record kept from before (someone who has since left the role) still
        saves."""
        out, members = [], self.member_types()

        def named(f, r) -> list[str]:  # the members the field names, by id
            ids = []
            for v in schema.get(r, f["path"]) if r else []:
                for x in v if isinstance(v, list) else [v]:
                    if f["type"] == "member":
                        ids += [x.removeprefix("member:")] if isinstance(x, str) and x else []
                    else:
                        t, _, mid = (schema.ref_of(x) or "").partition("/")
                        ids += [mid] if t in members and mid else []
            return ids
        for f in rt.fields:
            if f["type"] not in ("reference", "member") or not f.get("roles"):
                continue
            had = set(named(f, before))
            for mid in named(f, rec):
                if mid in had:
                    continue
                if not set(f["roles"]) & set(self.roles_of(mid)):
                    names = [self.role(r)["name"] for r in f["roles"] if self._role_known(r)] or f["roles"]
                    out.append(f"{f['label']}: only someone who is a {' or '.join(names).lower()} may be chosen")
        return out

    def _same_problems(self, rt: schema.RecordType, rec: dict, before: dict | None) -> list[str]:
        """A reference with ``same`` names a record that has the same value of that field as this one (a parcel's
        crate is one at its own site: ``same = "site"``). Checked when a write adds the reference or changes
        the field it shares: one kept from before, with the field as it was, still saves, and so does a record a pack
        upgrade carries over. A record the reference names that does not exist is the references' problem."""
        if getattr(self, "_upgrading", False):
            return []
        out = []
        for f in rt.fields:
            if f["type"] != "reference" or not f.get("same") or f.get("list") or "*" in f["path"]:
                continue
            sf = rt.field(f["same"])
            if sf is None:
                continue
            to = schema.ref_of(schema.first(rec, f["path"]))
            mine = schema.ref_of(schema.first(rec, sf["path"])) if sf["type"] == "reference" \
                else schema.first(rec, sf["path"])
            if not to or (before and to == schema.ref_of(schema.first(before, f["path"]))
                          and mine == (schema.ref_of(schema.first(before, sf["path"])) if sf["type"] == "reference"
                                       else schema.first(before, sf["path"]))):
                continue
            t, _, tid = to.partition("/")
            tt, there = self.record_type(t), self.records.read(t, tid) if self.record_type(t) else None
            tsf = tt.field(f["same"]) if tt else None
            if not there or tsf is None:
                continue
            theirs = schema.ref_of(schema.first(there, tsf["path"])) if tsf["type"] == "reference" \
                else schema.first(there, tsf["path"])
            if theirs != mine:
                name = self.title(there)
                one = schema.mid_sentence((self.record_type(f["target"][0]) or tt).label) if len(f["target"]) == 1 else schema.mid_sentence(tt.label)
                label, scope = f["label"], sf["label"].lower()
                if not mine:
                    out.append(f"{label}: this {schema.mid_sentence(rt.label)} has no {scope}, so it has no {one} to choose")
                    continue
                # the field it shares changed while the reference stayed: say what to do about the one it kept
                kept = bool(before) and to == schema.ref_of(schema.first(before, f["path"]))
                out.append(f"{label}: {name} is not of the same {scope} as this {schema.mid_sentence(rt.label)}: "
                           + (f"clear {label.lower()} or " if kept else "") + f"choose {schema.with_article(one)} of its own {scope}")
        return out

    def _same_held_problems(self, rt: schema.RecordType, rec: dict, before: dict | None,
                            member: dict | None = None) -> list[str]:
        """The other way round from ``_same_problems``: a record that others name through a reference with ``same``
        (a crate its parcels are in) does not change the field it shares (its site) while any of them is left at
        the old value, for they would then name one that is no longer of their own. Refused in words, naming the
        first few and what to do: clear the reference on them first. Checked when a write changes the shared field
        of a record that already is; a pack upgrade is taken as it was. One of them out of the ``member``'s reach (a scope
        they are not in) is not named, only counted: "a record you are not a member of"."""
        if not before or not rec.get("id") or getattr(self, "_upgrading", False):
            return []
        me, out = f"{rt.id}/{rec['id']}", []

        def value(r, fld):
            v = schema.first(r, fld["path"])
            return schema.ref_of(v) if fld["type"] == "reference" else v
        for ot in sorted(self.record_types().values(), key=lambda t: t.id):
            if ot.abstract:
                continue
            for f in ot.fields:
                if f["type"] != "reference" or not f.get("same") or f.get("list") or "*" in f["path"] \
                        or not any(rt.is_a(t) for t in f["target"]):
                    continue
                sf, osf = rt.field(f["same"]), ot.field(f["same"])
                if sf is None or osf is None or value(rec, sf) == value(before, sf):
                    continue
                mine, stale, apart = value(rec, sf), [], 0
                for row in self.db.links.find({"to_ref": me, "rel": f["rel"] or f["name"],
                                               "from_ref": {"$regex": f"^{re.escape(ot.id)}/"}}):
                    other = self.records.read(*row["from_ref"].split("/", 1))
                    if other and value(other, osf) != mine:
                        if self._out_of_writers_reach(member, row["from_ref"]):
                            apart += 1
                            continue
                        key = (other.get("meta") or {}).get("key")
                        stale.append(f"{key} {self.title(other)}" if key else self.title(other))
                if apart and not stale:  # nothing of them said: not their type, nor the field that names this one
                    out.append(f"{sf['label']}: {'a record' if apart == 1 else f'{apart} records'} you are not a member "
                               f"of {'has' if apart == 1 else 'have'} this {schema.mid_sentence(rt.label)} in its old "
                               f"{sf['label'].lower()}, so it cannot change until {'that one' if apart == 1 else 'they'} "
                               f"{'is' if apart == 1 else 'are'} cleared by a member")
                elif stale:
                    stale.sort()
                    shown = ", ".join(stale[:3]) + (f" and {len(stale) - 3} more" if len(stale) > 3 else "")
                    if apart:
                        shown += f" and {'a record' if apart == 1 else f'{apart} records'} you are not a member of"
                    many = len(stale) + apart > 1
                    out.append(f"{sf['label']}: {shown} {'have' if many else 'has'} this {schema.mid_sentence(rt.label)} as "
                               f"{'their' if many else 'its'} {f['label'].lower()}, in its old {sf['label'].lower()}: "
                               f"clear {f['label'].lower()} on {'them' if many else 'it'} first")
        return out

    def _check_refs_readable(self, member: dict, rt: schema.RecordType, rec: dict, before: dict | None) -> None:
        """A person or an agent adds a reference only to a record they may read: its type's data class, and not one a
        restriction withholds from them whole. Said the same way whether or not there is such a record, and before
        anything says whether there is, so a write never tells someone what they may not read (a reference to any
        record takes an address typed by hand). What the record had before, and what a workflow writes, are kept. A
        service (an integration a policy owner set up, such as a lab feed filing results into a patient's file) may
        write what it may not read: it names records it was given, not ones it types."""
        if member.get("kind") in ("automation", "service") or getattr(self, "_upgrading", False):
            return
        had = {to for _, to in schema.links(rt, before)} if before else set()
        members, problems = self.member_types(), []
        for rel, to in schema.links(rt, rec):
            t, _, tid = to.partition("/")
            if to in had or t in members or not self.record_type(t):
                continue
            ok = self.may_read(member, t)
            if ok:
                there = self.records.read(t, tid)
                seen = self.redact(member, there) if there else None
                ok = not (seen and (visibility.withheld(seen) or {}).get("whole"))
            if not ok:
                problems.append(f"{rt.label}: {rel} names {to}, which is not a record you may read")
        if problems:
            raise Invalid(f"the {schema.mid_sentence(rt.label)} has problems", problems)

    def _check_people_named(self, member: dict, rt: schema.RecordType, rec: dict, before: dict | None,
                            run_id: str | None) -> None:
        """A member field, or a table's member column, names a person: a write by hand (a form, a tool) that adds an
        agent, a service or the hub's own automation to one is refused, unless the field says an agent may be
        chosen for it (``agents = true``). Under a scope record that limits who may read (or lists its members), a
        field names only those who reach it, and only its members where it lists them; a field that stamps who raised
        the record (``default = "me"``) is bound by reach alone, not by the team. Who a workflow writes (a run's write, a
        ``by = "workflow"`` field, a move's stamp: whoever made the move), what a service writes (an import run by one) and what the record had
        before are kept; a pack upgrade brings a record in as it was."""
        if member.get("kind") in ("automation", "service") or getattr(self, "_upgrading", False) or run_id is not None:
            return

        def named(r, f, col=None):
            out = []
            for v in schema.get(r, f["path"]) if r else []:
                for x in v if isinstance(v, list) else [v]:
                    if col is not None:
                        x = x.get(col["name"]) if isinstance(x, dict) else None
                    if isinstance(x, str) and x:
                        out.append(x.removeprefix("member:"))
            return out
        problems, kinds = [], {"agent": "an agent", "service": "a service", "automation": "Nova's own automation"}
        scope = self.scope_to_name_in(rt, rec)  # the scope a record under one names, when it limits who is named
        for f in rt.fields:
            if f.get("by") == "workflow" or (rt.members and f["name"] == rt.members.field):
                continue
            cols = ([(c, c["label"]) for c in f.get("columns") or [] if c["type"] == "member"]
                    if f["type"] == "table" else [(None, f["label"])] if f["type"] == "member" else [])
            for col, label in cols:
                agents = (col or f).get("agents")
                stamp = (col or f).get("form_default") == "me"  # who raised it: no work goes to them, so no team limits it
                if agents and not scope:
                    continue
                had = set(named(before, f, col))
                for mid in dict.fromkeys(named(rec, f, col)):
                    m = self.db.members.get(mid) if mid not in had else None
                    if m and m.get("kind", "person") != "person" and not agents:
                        problems.append(f"{label} is for a person: {m.get('name') or mid} is "
                                        f"{kinds.get(m['kind'], m['kind'])}")
                    elif m and scope and not (self.reach(m).reaches(scope) if stamp else self.may_be_named_in(m, scope)) \
                            and not (col is None and f.get("roles") and not set(f["roles"]) & set(self.roles_of(mid))):
                        # (a stamp field is bound by reach only, not the team; someone outside the field's roles is
                        # refused for that, by ``_role_problems``)
                        problems.append(f"{label}: {m.get('name') or mid} is not a member of this "
                                        f"{self._scope_label(rt.id)}, so cannot be picked")
        if problems:
            raise Invalid(f"the {schema.mid_sentence(rt.label)} has problems", problems)

    def scope_to_name_in(self, rt: schema.RecordType, rec: dict) -> str | None:
        """The scope record a record of a scoped type names, when it limits who a member field of the record may name:
        one that is limited for reading, or one that lists its members (a project's), open or not. The people named are
        then members of it (or hold an override role). None: the type is no scoped record's, the record names no
        scope, or its scope is open to every reader and lists no one."""
        if rt.members or rt.id not in reachmod.plan_of(self).scoped:
            return None
        scope = reachmod.scope_ref(self, {"resourceType": rt.id, **rec})
        row = self.db.records.get(scope) if scope else None
        if row is None:
            return None
        cols = reachmod.columns(self, row["data"])
        return scope if cols.get("scope_closed") or cols.get("scope_members") else None

    def may_be_named_in(self, member: dict, scope: str) -> bool:
        """Whether a member field of a record under the scope record ``scope`` may name ``member``: they reach the scope
        and, where it lists its members, are one of them or hold its override role (``Reach.off_scope_team``)."""
        reach = self.reach(member)
        return reach.reaches(scope) and not reach.off_scope_team(scope)

    def _check_change_by(self, member: dict, rt: schema.RecordType, rec: dict, before: dict, run_id: str | None) -> None:
        """A field with ``change_by`` is changed, once its record exists, only by a member named in one of the fields
        it names (as the record stood before this write) or one holding one of its roles. Nova's own automation, a
        workflow's write (``run_id``) and a pack upgrade are kept as they are."""
        if member.get("kind") == "automation" or getattr(self, "_upgrading", False) or run_id is not None:
            return
        for f in rt.fields:
            by = f.get("change_by")
            if not by or schema.get(before, f["path"]) == schema.get(rec, f["path"]):
                continue
            named = {str(x).removeprefix("member:") for n in by["fields"] for v in schema.get(before, rt.field(n)["path"])
                     for x in (v if isinstance(v, list) else [v]) if x}
            if member["id"] in named or set(by["roles"]) & set(self.roles_of(member["id"])):
                continue
            who = [rt.field(n)["label"].lower() for n in by["fields"]] + [
                (self.role(r)["name"] if self._role_known(r) else r).lower() for r in by["roles"]]
            raise Denied(f"{f['label']}: only the {' or a '.join(who)} may change it")

    def only_by_refusal(self, member: dict, rt: schema.RecordType, t: dict, before: dict) -> str | None:
        """Why ``member`` may not make the move ``t`` of a record as it stands (``before``), when the move says
        ``only_by``: only a member named in one of its fields, or one holding one of its roles, makes it. The words name
        who may. None when the move says nothing, or ``member`` is one of them."""
        by = t.get("only_by")
        if not by:
            return None
        named = {str(x).removeprefix("member:") for n in by["fields"] if rt.field(n)
                 for v in schema.get(before, rt.field(n)["path"]) for x in (v if isinstance(v, list) else [v]) if x}
        if member.get("id") in named or set(by["roles"]) & set(self.roles_of(member["id"])):
            return None
        who = [rt.field(n)["label"].lower() for n in by["fields"] if rt.field(n)] + [
            schema.mid_sentence(self.role(r)["name"] if self._role_known(r) else r) + " role" for r in by["roles"]]
        return f"only the {' or the '.join(who)} may move it to {rt.state_label(t['to']).lower()} ({t['label']})"

    def _check_record(self, rt: schema.RecordType, rec: dict, before: dict | None = None,
                      member: dict | None = None) -> None:
        """The record as it would be written is valid. ``member``: who writes it, so what a check says of other records
        (those a reference change would leave stale, the ones on a loop) names only those they reach."""
        problems = schema.validate(rt, rec, members=self._member_ids(), is_a=self.is_a)
        problems += self._role_problems(rt, rec, before) + schema.provided_problems(rt, rec, before) \
            + self._same_problems(rt, rec, before) + self._same_held_problems(rt, rec, before, member) \
            if not problems else []
        for a in _files_in(rec):  # a file is added first (``add_file``); a record names only one the hub has
            if self.db.file_meta(a["blob"]) is None:
                problems.append(f"{rt.label}: no file {a['blob'][:12]}… was added to this practice")
        had = {to for _, to in schema.links(rt, before)} if before else set()
        members = self.member_types()
        for rel, to in schema.links(rt, rec) if not problems else []:  # a reference points at a record that exists
            t, _, tid = to.partition("/")
            if t in members:  # a member, by its id: one the write adds is one the hub has, or the hub's own actor
                if to not in had and not tid.startswith(BUILT_IN_ACTORS) and tid not in self._member_ids():
                    problems.append(f"{rt.label}: {rel} points at {to}: there is no such member")
            elif self.record_type(t) and not self.records.read(t, tid):
                problems.append(f"{rt.label}: {rel} points at {to}, which does not exist")
        up = self.parent_of(rt, rec) if rt.parent and not problems else None
        me, hops = f"{rt.id}/{rec.get('id')}", 0
        while up and hops < 200:  # a record never sits under itself, however far down, whatever types are between
            if up == me:
                problems.append(f"{rt.label}: it cannot sit under itself or under anything below it")
                break
            above = self.records.read(*up.split("/", 1))
            art = self._rt_of(above) if above else None  # each record above is read by its own type's parent field
            up, hops = (self.parent_of(art, above) if art else None), hops + 1
        for g in rt.graph_groups if rec.get("id") and not problems else []:  # a new record: nothing points at it yet
            problem = self._graph_problem(rt, g, rec, before, member)
            if problem:
                problems.append(problem)
        if rt.is_a("Restriction") and not problems:
            problems += self.restrictions.problems(rt, rec)
        if rt.checks and not problems and not getattr(self, "_upgrading", False):
            # the type's own rules ([[check]]), whoever writes it: a person, the API, an agent, a workflow, a convert;
            # records a pack upgrade carries over are taken as they were, as for unique
            ctx = schema.check_context(rt, rec, self.engine.now().date().isoformat())
            problems += [f"{rt.label}: {c['message']}" for c in rt.checks
                         if not c.get("code") and not schema.check_holds(c, ctx)]
            today = ctx["today"]
            for c in rt.checks:  # a rule that names code (``CHECKS``), judged of the change: the record and what it was
                if c.get("code") and expr.holds(c.get("when"), ctx):
                    problems += self.code_check_problems(rt, c["code"], rec, today, before=before)
        if problems:
            raise Invalid(f"the {schema.mid_sentence(rt.label)} has problems", problems)

    GRAPH_DEPTH = 50  # how far a graph reference is followed: past any real part made of parts
    TRACE_ROWS = 500  # the rows a record's page shows of a trace; the rest are counted, and the export has them all

    def _graph_problem(self, rt: schema.RecordType, g: dict, rec: dict, before: dict | None,
                       member: dict | None = None) -> str | None:
        """Why the record, as it would be written, may not be: a reference it adds through a graph (``g``, one of
        ``graph_groups``) leads back round to it (each record's title on the way, from it round to it again), or
        leads more than ``GRAPH_DEPTH`` levels down. None when neither. Only what the write adds is walked: a loop
        through the record must leave it by one of its references, and one it already had was checked when it was
        added. Breadth first, one read of the links a level; what the others point at is read from the links they
        made, never the record's own stored ones (reaching it ends the walk). A record on the loop that is out of the
        ``member``'s reach is named only as "a record you are not a member of"."""
        me = f"{rt.id}/{rec['id']}"

        def refs(r) -> set:
            return {x for f in g["fields"] for x in (schema.ref_of(v) for v in schema.get(r or {}, f["path"])) if x}

        new = sorted(refs(rec) - refs(before))
        came: dict[str, str] = {}

        def loop(last: str) -> str:
            way = [last]
            while way[-1] != me:
                way.append(came[way[-1]])
            way = way[::-1] + [me]    # from it, down the way it came, round to it again
            titles = {x: self.title(rec) if x == me else
                      "a record you are not a member of" if self._out_of_writers_reach(member, x) else
                      self.title(self.records.read(*x.split("/", 1)) or {}) or x for x in way}
            return f"{rt.label}: {g['down']} would lead back to itself: " + " → ".join(titles[x] for x in way)

        if me in new:  # straight to itself
            return f"{rt.label}: {g['down']} would lead back to itself: {self.title(rec)} → {self.title(rec)}"
        frontier = []
        for r in new:
            came[r] = me
            frontier.append(r)
        depth = 1
        while frontier:
            if depth > self.GRAPH_DEPTH:
                return (f"{rt.label}: {g['down']} would go more than {self.GRAPH_DEPTH} levels deep from it: no real "
                        f"{schema.mid_sentence(rt.label)} goes that deep, so a level is likely named twice")
            nxt = []
            for x in self.db.links.find({"from_ref": {"$in": frontier}, "rel": {"$in": g["rels"]}},
                                        fields=["from_ref", "to_ref"]):
                to = x["to_ref"]
                if to == me:
                    return loop(x["from_ref"])
                if to not in came:
                    came[to] = x["from_ref"]
                    nxt.append(to)
            frontier, depth = nxt, depth + 1
        return None

    def graph_reach(self, member: dict, ref: str, rels, way: str = "down", limit: int | None = None) -> dict:
        """Where a graph's references lead from a record, every level: ``down``, what it points at and what those
        point at; ``up``, what points at it, and at those. ``rels``: the graph's rels (one, or the several a type
        shows under the same words: ``graph_groups``), only between records of the record's own type. ``rows``:
        (depth, ref, record as the member may see it, the ref it was reached from, the rel it was reached by), each
        under the one it was reached from, each level by title; a record is walked once on any one way down (a loop
        in older data ends there). ``limit`` rows at most (``TRACE_ROWS``; None: every one), and ``more`` says
        whether some were left out (past the limit, or below ``GRAPH_DEPTH``). ``hidden``: how many records the
        member may not read, each counted once, never shown and not walked past. A record's links are read in one
        go, and the records they lead to in another (each record once)."""
        rels = [rels] if isinstance(rels, str) else list(rels)
        limit = self.TRACE_ROWS if limit is None else limit
        family = ref.split("/", 1)[0]
        near, far = ("from_ref", "to_ref") if way == "down" else ("to_ref", "from_ref")
        out: list = []
        hidden: set = set()
        more = False
        seen_ok: dict[str, dict | None] = {}  # each record read and judged once
        apart: set = set()  # those out of the member's reach under scopes: left out, and not counted as hidden

        def kin(t: str) -> bool:  # a graph is between records of one type (or types of one family)
            return t == family or self.is_a(t, family) or self.is_a(family, t)

        def visible(refs: list[str]) -> None:
            todo = [r for r in refs if r not in seen_ok]
            readable = [r for r in todo if self.record_type(r.split("/", 1)[0])
                        and self.may_read(member, r.split("/", 1)[0])]
            got = self.records.read_many(readable) if readable else {}
            for r in todo:
                rec = self.redact(member, got.get(r)) if r in got else None
                if (visibility.withheld(rec) or {}).get("scope"):
                    apart.add(r)
                seen_ok[r] = None if not rec or (visibility.withheld(rec) or {}).get("whole") else rec

        def walk(cur: str, depth: int, path: frozenset) -> None:
            nonlocal more
            links = [x for x in self.db.links.find({near: cur, "rel": {"$in": rels}}, fields=[far, "rel"])
                     if kin(x[far].split("/", 1)[0])]
            if not links:
                return
            if depth > self.GRAPH_DEPTH:
                more = True
                return
            visible([x[far] for x in links])
            kids = []
            for x in links:
                rec = seen_ok[x[far]]
                if rec is None:
                    if x[far] not in apart:
                        hidden.add(x[far])
                    continue
                kids.append((self.title(rec).lower(), x[far], rec, x["rel"]))
            for _, r, rec, rel in sorted(kids, key=lambda k: (k[0], k[1], k[3])):
                if len(out) >= limit:
                    more = True
                    return
                out.append((depth, r, rec, cur, rel))
                if r not in path:
                    walk(r, depth + 1, path | {r})

        walk(ref, 1, frozenset({ref}))
        return {"rows": out, "hidden": len(hidden), "more": more}

    def _check_unique(self, rt: schema.RecordType, rec: dict, before: dict | None = None,
                      member: dict | None = None) -> None:
        """No two records of a type share one of its ``unique`` keys (a part's code; a serial within its part). Called
        inside the write's transaction, so the check and the write are one step (the store has one writer at a time).
        A key is checked when every field of it is filled in and, on a change, when one of them changed: two records
        that already shared one before the type said unique are not stopped from being edited otherwise. Text is
        compared as a search compares it (no case, no accents, no surrounding spaces); a reference by the record it
        names, whatever else it carries (a display, a pin). A key is the type's that names it first (the top of the
        chain that has it): it is checked across that type's records and those of every type under it. The other
        record is named (its title) only to a ``member`` who may reach it: one out of their reach (a scope they are not
        in, a directive) is only said to hold the value, with no title and no link. Records carried over by a pack
        upgrade are taken as they were."""
        if not rt.unique or getattr(self, "_upgrading", False):
            return
        problems = []
        for key in rt.unique:
            fs = [rt.field(n) for n in key]
            values = [schema.first(rec, f["path"]) for f in fs]
            if before is not None and [_unique_value(schema.first(before, f["path"]), f) for f in fs] == \
                    [_unique_value(v, f) for v, f in zip(values, fs)]:
                continue
            other = self.unique_match(rt, rec, key)
            if other is not None:
                labels = " and ".join(rt.field(n)["label"] for n in key)
                shown = ", ".join(v["reference"] if isinstance(v, dict) and "reference" in v else str(v)
                                  for v in values)
                kind = (self.record_type(self._unique_home(rt, key)) or rt).label.lower()
                ref = f"{other.get('resourceType', rt.id)}/{other.get('id')}"
                if self._out_of_writers_reach(member, ref):
                    problems.append(f"{labels}: {shown} is already taken")  # what it is taken by, they may not see
                    continue
                named = self.title(other) or ref
                problems.append(f"{labels}: another {kind} already has {shown} ({named})")
        if problems:
            raise Invalid(f"the {schema.mid_sentence(rt.label)} is not unique", problems)

    def _check_key_code(self, rt: schema.RecordType, rec: dict, before: dict | None = None,
                        member: dict | None = None) -> None:
        """The code a record holds in a field marked ``key_code`` (``WEB``: it starts the keys of the records keyed
        from it) is one to eight capital letters and digits, starting with a letter; no two records share one, and it
        is never a type's key (one a type has or had) nor the practice's code. Writing one claims it at once (the
        counter ``key:WEB``, at 0, which ``type_keys`` lists), in the write's own transaction, and gives up the code it
        replaces. It changes only while no record is keyed by it: once one is (``WEB-1``), it stays. Records carried
        over by a pack upgrade are taken as they were. A code held by a record out of the ``member``'s reach (a private
        scope) is only said to be taken: no title, and no word of what starts its keys."""
        f = rt.code_field
        code = schema.first(rec, f["path"]) if f else None
        if not isinstance(code, str) or not code:
            return
        old = schema.first(before, f["path"]) if before else None
        ref = f"{rt.id}/{rec['id']}" if rec.get("id") else None
        if code == old:
            self._claim_code(rt, f, code, ref, refuse=False, member=member)  # a field made a code later: claimed at its next write
            return
        if not getattr(self, "_upgrading", False):
            problems, label = [], f["label"]
            held = self.db.counters.get(f"key:{old}") if old else None
            if held and held.get("n"):
                problems.append(f"{label}: records are keyed {old} ({old}-1, {old}-2...), so it stays {old}")
            elif not schema.TYPE_KEY.fullmatch(code):
                problems.append(f"{label}: one to eight capital letters and digits, starting with a letter "
                                f"(WEB, OPS2), not {code!r}")
            elif code == self.practice_code():
                problems.append(f"{label}: {code} is the practice's code, which begins the key of work on no record "
                                f"({code}-12); choose another")
            else:
                other = self.code_holder(code, skip=ref)
                typed = next((o for o in self.record_types().values() if o.key == code), None)
                used = self.db.counters.get(f"key:{code}")
                if other and self._out_of_writers_reach(member, other[1]):
                    problems.append(f"{label}: {code} is already taken")
                elif other:
                    problems.append(f"{label}: {other[0]} already has the code {code}")
                elif typed:
                    problems.append(f"{label}: {code} is the key of {typed.label} records ({code}-12); choose another")
                elif used and used.get("n"):  # keys were made from it, and nothing holds it now: whose, not said
                    problems.append(f"{label}: {code} is already taken; choose another" if member is not None
                                    and member.get("kind") != "automation" else
                                    f"{label}: {code} already starts the keys of other records ({code}-1...); "
                                    f"choose another")
            if problems:
                raise Invalid(f"the {schema.mid_sentence(rt.label)} cannot have that code", problems)
        self._claim_code(rt, f, code, ref, refuse=not getattr(self, "_upgrading", False), member=member)
        if old:
            self.db.counters.delete({"_id": f"key:{old}", "n": 0})

    def _claim_code(self, rt: schema.RecordType, f: dict, code: str, ref: str | None, *, refuse: bool,
                    member: dict | None = None) -> None:
        """Take the code for the record ``ref``: the counter ``key:<code>`` is inserted naming its holder, in one
        operation, so the claim itself is the guard (not the read before it): a second record claiming the same code
        finds the first's, in this transaction or, were the two concurrent, as a write conflict that runs the write
        again, and is refused in words. A claim whose holder no longer holds the code is taken over; one with no holder
        (made before claims named one) is given it. ``refuse`` false: records carried over as they were, and one
        that already held its code, are not refused."""
        key = f"key:{code}"
        if ref and (self.db.counters.get(key) or {}).get("holder") == ref:
            return  # already its own: a write that keeps its code writes nothing to the claim
        got = self.db.counters.find_one_and_update(
            {"_id": key}, {"$setOnInsert": {"n": 0, **({"holder": ref} if ref else {})}}, upsert=True)
        holder = got.get("holder")
        if not ref or holder == ref:
            return
        if holder:
            row = self.db.records.get(holder)
            crt = self.record_type(holder.split("/", 1)[0]) if row else None
            cf = crt.code_field if crt else None
            if row and cf and schema.first(row["data"], cf["path"]) == code:  # its holder still holds it
                if refuse:
                    if self._out_of_writers_reach(member, holder):  # a record they do not reach: taken, by whom not said
                        raise Invalid(f"the {schema.mid_sentence(rt.label)} cannot have that code", [f"{f['label']}: {code} is already taken"])
                    raise Invalid(f"the {schema.mid_sentence(rt.label)} cannot have that code", [
                        f"{f['label']}: the {schema.mid_sentence(crt.label)} {self.title(row['data'])} already has the code {code}"])
                return
        self.db.counters.update({"_id": key}, {"$set": {"holder": ref}})

    def _unique_home(self, rt, key) -> str:
        """The type that names the unique key ``key`` first (the top of the chain that has it)."""
        return next((t for t in (*reversed(rt.ancestors), rt.id)
                     if key in getattr(rt if t == rt.id else self.record_type(t), "unique", ())), rt.id)

    def unique_match(self, rt: schema.RecordType, rec: dict, key) -> dict | None:
        """The record that already has ``rec``'s values of the unique key ``key`` (field names: one of
        ``rt.unique``), compared as :meth:`_check_unique` compares them, among the records of the type that names the
        key and every type under it. None: there is none, or a field of the key is empty in ``rec``. ``rec`` itself
        (its id) is never its own match. An import finds the record a row is for by it (``importer``)."""
        fs = [rt.field(n) for n in key]
        values = [schema.first(rec, f["path"]) for f in fs]
        if any(v in (None, "", [], {}) for v in values):
            return None
        mine = [_unique_value(v, f) for v, f in zip(values, fs)]
        text = " ".join(str(v) for v, f in zip(values, fs)
                        if isinstance(v, (str, int, float)) and not isinstance(v, bool) and f["type"] != "reference")
        for other in self.records.search(self.family(self._unique_home(rt, key)), text=text or None, limit=None):
            if other.get("id") != rec.get("id") and [_unique_value(schema.first(other, f["path"]), f)
                                                     for f in fs] == mine:
                return other
        return None

    # ------------------------------------------------------------------ the calendar: no member booked twice
    def may_overbook(self, member: dict, rt: schema.RecordType) -> bool:
        """Whether this member may book over another booking (an urgent squeeze-in): a person holding a role the
        booking type's ``[booking] overbook`` names. Nobody, when it names none."""
        roles = set((rt.booking or {}).get("overbook") or [])
        return bool(roles) and member.get("kind") == "person" and member.get("status", "active") == "active" \
            and bool(roles & set(self.roles_of(member["id"])))

    def _check_clashes(self, rt: schema.RecordType, rec: dict, member: dict, overbook: str | None) -> list:
        """The clashes this write may make: none, unless the member may book over another booking and says why
        (``overbook``). Called inside the write's transaction, so two people booking the same time are not both told
        it is free."""
        clashes = self.booking_clashes(rt, rec)
        if not clashes:
            return []
        texts = [self._clash_text(c, who) for c, who in clashes]
        if overbook and overbook.strip():
            if not self.may_overbook(member, rt):
                roles = [self.role(r)["name"] for r in (rt.booking or {}).get("overbook") or [] if self._role_known(r)]
                raise Denied(f"{member.get('name') or member.get('id')} may not book over another booking"
                             + (f" (only: {', '.join(roles)})" if roles else "") + ": " + "; ".join(texts))
            return clashes
        hint = (rt.booking or {}).get("overbook_label") if self.may_overbook(member, rt) else ""
        raise Invalid(f"the {schema.mid_sentence(rt.label)} clashes with another booking"
                      + (f": to book it anyway, choose {hint!r} and say why" if hint else ""), texts)

    def _role_known(self, rid: str) -> bool:
        return self.db.roles.exists({"_id": rid})

    def _overbooked(self, rt: schema.RecordType, rec: dict, reason: str) -> dict:
        """The booking with why it was booked over another, and the priority the type gives such a booking."""
        b = rt.booking or {}
        values = {"overbooked": reason.strip()[:500]}
        if b.get("overbook_priority") and "priority" in rt.base_map:
            values["priority"] = b["overbook_priority"]
        return schema.compose(rt, values, self.member_ref_type(), rec)

    def _note_overbook(self, member: dict, rt: schema.RecordType, ref: str, clashes: list, reason: str, *,
                       cause: int | None, run_id: str | None) -> int:
        """On the track: who booked whom over which bookings, and why (shown to those who may read the reason)."""
        f = rt.field(((rt.base_map.get("overbooked") or {}).get("fields") or [""])[0])
        return self.track.append(member, "booking.overbooked", ref, cause=cause, run_id=run_id, data={
            "over": [f"{b['type']}/{b['record']['id']}" for b, _ in clashes],
            "with": sorted({who for _, who in clashes}), "reason": reason.strip()[:500],
            "classes": [rt.field_class(f)] if f else [rt.data_class]})

    def _held_time(self, rt: schema.RecordType, rec: dict) -> tuple:
        """What of a booking decides whom it holds and when: its time, its members, whether it still holds them."""
        seen = schema.project(rt, rec, self.member_types())
        return (seen.get("start"), seen.get("end"), sorted(seen.get("with") or []), bool(seen.get("cancelled")),
                schema.is_active(rt, rec))

    @staticmethod
    def booking_span(seen: dict, slot_minutes: int = 15) -> tuple[datetime, datetime] | None:
        """When a booking (as ``schema.project`` reads it through ``Booking``) holds its members: start to end, or one
        slot when it has no end. None when its start is not a time."""
        try:
            start = datetime.fromisoformat(str(seen.get("start") or "")[:16])
        except ValueError:
            return None
        try:
            end = datetime.fromisoformat(str(seen.get("end") or "")[:16])
        except ValueError:
            end = None
        if end is None or end <= start:
            end = start + timedelta(minutes=slot_minutes)
        return start, end

    def slot_minutes(self) -> int:
        return int(((self.pack.calendar if self.pack else None) or {}).get("slot_minutes", 15))

    def booking_clashes(self, rt: schema.RecordType, rec: dict) -> list[tuple[dict, str]]:
        """The other bookings that hold a member this one holds at an overlapping time, as ``(booking, member id)``.
        Only bookings that still hold time count: not cancelled, and active by their type (a finished visit filed
        afterwards clashes with nothing). Records carried over by a pack upgrade are taken as they were."""
        if not rt.is_a("Booking") or getattr(self, "_upgrading", False):
            return []
        seen = schema.project(rt, rec, self.member_types())
        if seen.get("cancelled") or not seen.get("with") or not schema.is_active(rt, rec):
            return []
        span = self.booking_span(seen, self.slot_minutes())
        if span is None:
            return []
        from .engine import bookings
        out = []
        for b in bookings(self, since=(span[0] - timedelta(days=1)).isoformat(timespec="minutes"),
                          until=span[1].isoformat(timespec="minutes")):
            if b["type"] == rt.id and b["record"].get("id") == rec.get("id"):
                continue
            if not schema.is_active(self.record_type(b["type"]), b["record"]):
                continue
            other = self.booking_span(b, self.slot_minutes())
            if other is None or not (other[0] < span[1] and span[0] < other[1]):
                continue
            for who in seen["with"]:
                if who in b["with"]:
                    out.append((b, who))
                    break
        return out

    def _clash_text(self, b: dict, who: str) -> str:
        """Which member is booked when: never whom for (the person booking may not read the other booking)."""
        try:
            name = self.member(who)["name"]
        except Exception:  # noqa: BLE001 - a member since removed is still named by id
            name = who
        start, end = self.booking_span(b, self.slot_minutes())
        return (f"{name} is already booked on {start.strftime('%a %b %d')} from {start.strftime('%H:%M')} to "
                f"{end.strftime('%H:%M')}: choose another time or another member")

    def _workflow_fields(self, rt, member: dict, run_id: str | None, before: dict, after: dict) -> None:
        """A field marked ``by = "workflow"`` (stock on hand) changes only in a workflow step: a person who could set it
        directly would make its history, the moves that explain it, untrue."""
        if self._by_workflow(member, run_id):
            return
        for f in rt.fields:
            if f.get("by") == "workflow" and schema.get(before, f["path"]) != schema.get(after, f["path"]):
                raise Denied(f"{f['label']} changes only through a workflow (it is not edited by hand)")
        # a table's columns only a workflow writes (what came in against an order's line): the rows are a person's to
        # add and take out, so by hand each row's values in them stay as they were, in their order, but for a row
        # taken out with them (a row holding none of them may be a new one)
        for t in rt.fields:
            hubs = [c for c in t.get("columns") or [] if c.get("by") == "workflow"]
            if not hubs:
                continue
            held = lambda rec: [w for r in schema.get(rec, t["path"] + ".*") if isinstance(r, dict)  # noqa: E731
                                for w in [tuple(r.get(c["name"]) for c in hubs)] if any(v not in (None, "") for v in w)]
            was = iter(held(before))
            if not all(any(w == v for v in was) for w in held(after)):
                one = len(hubs) == 1
                raise Denied(f"{t['label']}: {' and '.join(c['label'] for c in hubs)} change{'s' if one else ''} only "
                             f"through a workflow ({'it is' if one else 'they are'} not edited by hand)")

    def _moved_fields(self, rt, member: dict, run_id: str | None, before: dict, after: dict) -> None:
        """A field marked ``by = "move"`` (a decision a later step makes, and signs) is given by the lifecycle move
        that asks for it, in that move's own write; a workflow step or an import may write it too. A new record or a
        plain edit that changes it is refused, so what a signed move decided stays as it was signed."""
        decided = schema.decided_by_move(rt)
        if not decided or self._by_workflow(member, run_id) or getattr(self, "_upgrading", False):
            return
        old = schema.first(before, rt.lifecycle["path"]) if before else None
        new = schema.first(after, rt.lifecycle["path"])
        t = rt.transition(old, new) if before and old != new else None
        said = lambda rec, path: [v for v in schema.get(rec, path) if v not in (None, "", [], {})]
        for n, moves in decided.items():
            f = rt.field(n)
            if said(before, f["path"]) != said(after, f["path"]) and not (t and n in t["asks"]):
                raise Invalid(f"{f['label']} is given by the move that asks for it ({' or '.join(moves)}), not "
                              f"written by hand")

    def _check_number_kept(self, rt, before: dict | None, after: dict) -> None:
        """A type's own number (``[number]``) is the hub's to give, once: nobody writes it (no person, workflow or
        import), it never changes once given, and a record numbered by its date keeps that date. So no number is ever
        skipped or given twice. Records carried over by a pack upgrade are taken as they were."""
        n = rt.number
        if not n or getattr(self, "_upgrading", False):
            return
        had = schema.first(before, n["path"]) if before else None
        if schema.first(after, n["path"]) != had:
            raise Invalid(f"{rt.field(n['field'])['label']}: Nova gives {schema.a_an(schema.mid_sentence(rt.label))} its number"
                          + (f" ({had}), and it is not changed" if had else ", and nobody writes it"))
        df = rt.field(n["date"]) if n["date"] else None
        if had and df and schema.number_reads_date(n["pattern"]) \
                and _day(schema.first(before, df["path"])) != _day(schema.first(after, df["path"])):
            raise Invalid(f"{df['label']}: {had} is numbered by its date, which it keeps")
        if had and n.get("scope") and self._number_scope(rt, before) != self._number_scope(rt, after):
            raise Invalid(f"{rt.field(n['scope'])['label']}: {had} is numbered in its "
                          f"{rt.field(n['scope'])['label'].lower()}'s series, which it keeps")

    def _take_number(self, rt, before: dict | None, after: dict) -> dict:
        """``after`` with its number, when this write is the one that numbers it: the write that makes it, or, for a
        type that numbers its records in some states (``when``), the write that moves it into one. The number is the
        next in its series (a year's, for a pattern with {year}), taken in this write's transaction: a write undone
        gives it back. The series is the numbering type's, which the types under it share; a scoped type's is its
        scope record's (``[number] scope``), each counting from 1."""
        n = rt.number
        if not n or getattr(self, "_upgrading", False) or schema.first(after, n["path"]):
            return after
        if n["when"]:
            state = schema.first(after, rt.lifecycle["path"])
            if state not in n["when"] or before is not None and schema.first(before, rt.lifecycle["path"]) == state:
                return after
        elif before is not None:
            return after
        df = rt.field(n["date"]) if n["date"] else None
        d = _day(schema.first(after, df["path"])) if df else None
        if d is None and schema.number_reads_date(n["pattern"]):
            raise Invalid(f"to number {schema.a_an(schema.mid_sentence(rt.label))}, fill in {df['label'] if df else 'its date'}")
        series = schema.number_series(n["pattern"], d)
        root = self.root_of(rt)  # the type that numbers: the types under it number in its series
        scope = self._number_scope(rt, after)
        if n.get("scope") and not scope:
            raise Invalid(f"to number {schema.a_an(schema.mid_sentence(rt.label))}, fill in {rt.field(n['scope'])['label']}")
        name = f"number:{root}:{scope + ':' if scope else ''}{series}"
        if not self.db.counters.exists({"_id": name}):  # a series goes on after the numbers its records already carry
            head = series.partition("{seq}")[0]
            top = 0
            for row in self.db.records.find({"type": {"$in": self.family(root)},
                                             f"data.{n['path']}": {"$regex": "^" + re.escape(head)}},
                                            fields=["type", "data"]):
                if scope and self._number_scope(self.record_type_for_reading(row["type"]), row["data"]) != scope:
                    continue
                top = max(top, schema.number_in_series(series, schema.first(row["data"], n["path"])) or 0)
            if top:
                self.db.counters.replace({"_id": name, "n": top})
        return schema.put(after, n["path"], schema.render_number(n["pattern"], d, self.db.next_seq(name)))

    def state_move_refusal(self, rt, ref: str, t: dict, after: dict, run_id: str | None) -> str | None:
        """Why a move of a record whose type names its workflow is refused, or None. That workflow alone moves its
        state while a run of it walks the record: its own run, or a person or another workflow's run (an import, the
        portal, a CAPA revising the documents it names) only through a move the run is waiting on now (a wait whose
        ``until`` holds of the record as moved, or a state the open step lists in ``moves``). A correction open from
        every state (``from = ["*"]``, entered in error) stays anyone's who may write the record.

        When no run of it walks the record (one filed or approved before its type named a workflow, or one whose
        run is over), the record is moved as any record is, and its workflow picks it up where it lands
        (``_owner_follows_move``); a run moving it then must be about what the record is about
        (``_unwalked_move_refusal``)."""
        owner = (rt.workflow or {}).get("id")
        if not owner or "*" in t["from"]:
            return None
        label = schema.mid_sentence(rt.label)
        walked = self.db.runs.find_one({"workflow_id": owner, "record": ref, "status": "running"}, fields=["id"])
        run = self.db.runs.get(run_id) if run_id else None
        if run and run["workflow_id"] == owner and run.get("record") == ref:
            return None
        if not walked:
            return self._unwalked_move_refusal(rt, ref, after, run) if run else None
        how = self.state_move_waited_on(rt, ref, after, t["to"])
        if how == "step" and run:  # the move a person's step makes is that person's: no other run makes it
            return f"only its own workflow moves the {label}'s {rt.lifecycle.get('field')}, not another workflow"
        if how:
            return None
        if run:
            return f"only its own workflow moves the {label}'s {rt.lifecycle.get('field')}, not another workflow"
        return (f"its workflow moves it, and is not waiting for it to be moved to "
                f"“{rt.state_label(t['to'])}” now")

    def move_not_open_yet(self, rt, t: dict, rec: dict, member: dict | None, run_id: str | None) -> str | None:
        """Why a person may not make a move yet, or None: a move with ``opens`` waits for a time the record keeps (a
        visit's check-in from two hours before it is booked for, a no-show only once that time has come). A workflow,
        an import or a module's demo moves it whenever it must."""
        if not t.get("opens") or (member is not None and self._by_workflow(member, run_id)):
            return None
        at = schema.opens_at(rt, t, rec)
        if at is None or self.engine.now() >= at:
            return None
        return (f"{t['label']} opens at {at.strftime('%H:%M')} on {at.strftime('%Y-%m-%d')}: "
                f"not before then")

    def _unwalked_move_refusal(self, rt, ref: str, rec: dict, run: dict) -> str | None:
        """A run moving a record its type's workflow is not walking (a CAPA opening a document approved before the
        upgrade, a renewal closing the order it replaces): only one about the same subject as the record, when the
        record is about one (a renewal run never moves another patient's order)."""
        about = self.subject_of({**rec, "resourceType": rt.id, "id": ref.split("/", 1)[1]})
        if not about or about == ref:
            return None
        mine = run.get("subject")
        if not mine and "/" in str(run.get("record") or ""):
            got = self.records.read(*run["record"].split("/", 1))
            mine = self.subject_of(got) if got else None
        if mine != about:
            return f"this {schema.mid_sentence(rt.label)} is about someone else than the work moving it"
        return None

    def state_move_waited_on(self, rt, ref: str, after: dict, new: str) -> str | None:
        """Whether the open run of the type's workflow about ``ref`` is waiting on the record moving to ``new``: how
        ("until", a wait that then goes on; "moves", a state the open step lets people move it to; "step", the state
        the open person's step makes with its ``state``, so the move does that step), or None."""
        from . import expr
        owner = (rt.workflow or {}).get("id")
        field = (rt.lifecycle or {}).get("field")
        for run in self.db.runs.find({"workflow_id": owner, "record": ref, "status": "running"}):
            try:
                wf = self.workflow(run["workflow_id"], run["version"])[0]
            except NotFound:
                continue
            for s in wf.steps:
                st = (run["steps"].get(s.id) or {}).get("state")
                if st not in ("active", "waiting"):
                    continue
                if s.kind == "wait" and s.until and field and not s.for_each:
                    moved = {**after, field: new}
                    try:
                        if expr.holds(s.until, {**run["ctx"], "record": moved}):
                            return "until"
                    except Exception:  # noqa: BLE001 - a wait that cannot be read waits on nothing
                        pass
                if new in s.moves:
                    return "moves"
                if st == "active" and self.step_makes_move(s, new) and not s.for_each:
                    return "step"
        return None

    def record_workflow(self, rt) -> str | None:
        """The workflow walking records of ``rt`` now: the one its type names, once that workflow's active version is
        about ``rt`` and does not start itself on ``rt``'s record events. Until then (a module upgrade whose new
        type is approved before its new workflow) the older version goes on starting itself, and nothing else
        starts it."""
        wid = (rt.workflow or {}).get("id")
        if not wid:
            return None
        try:
            wf = self.workflow(wid)[0]
        except NotFound:
            return None
        event = wf.event or ""
        # about the type or one above it (a workflow about an abstract type walks each type under it), and not one
        # that starts itself on the record events of the type or of one above it
        if not (wf.record and rt.is_a(wf.record)) \
                or (event.startswith("record.") and rt.is_a(event.rpartition(":")[2])):
            return None
        return wid

    def _owner_follows_move(self, rt, ref: str, rec: dict, member: dict, run_id: str | None, t: dict,
                            cause: int) -> None:
        """The record moved: its own workflow's open run follows, in this same transaction, so the record's state and
        the run's step change together or not at all (never the savepoint that lets a run that cannot go on fail
        alone). A move its run made itself needs nothing more. Otherwise (a person, another workflow's run):

        - a correction open from every state (entered in error), or a move to a state that only a correction leaves
          (cancelled), that no wait of the run was waiting for, stops the open run (``run.stopped``): nothing is
          left to do (a run that waits for it, a visit's no-show, goes on to its own ending);
        - else the run takes the step the move finished (a wait's ``until``);
        - and when no run of its workflow is walking it now but the type's ``when`` holds of where it is (a record
          sent back and revised, or one filed before its type named a workflow), its workflow starts about it again:
          every pass of a lifecycle that loops is walked."""
        owner = rt.workflow["id"]
        if run_id:
            run = self.db.runs.get(run_id)
            if run and run["workflow_id"] == owner and run.get("record") == ref and run["status"] == "running":
                return  # its own run moved it; a run cancelled part way (its abandoned move) is walked on below
        how = self.state_move_waited_on(rt, ref, rec, t["to"])
        closing = not any(t["to"] in x["from"] for x in rt.lifecycle["transition"]
                          if "*" not in x["from"] and not x.get("entry"))  # a workflow starting again is no way on
        runs = [r["id"] for r in self.db.runs.find({"workflow_id": owner, "record": ref, "status": "running"},
                                                   fields=["id"])]
        walked = bool(runs)
        if how == "step" and self._step_by_move(rt, ref, rec, member, t, cause):
            runs = []  # the move was the step: its run has gone on from it
        if runs and how not in ("until", "step") and ("*" in t["from"] or closing):
            why = f"moved to {rt.state_label(t['to']).lower()}" + (" (a correction)" if "*" in t["from"] else "")
            for r in runs:
                self.engine.stop(member, r, why, cause)
            return
        for r in runs:
            if how == "moves":  # a move its open step let through: the step it finished, or one it made moot
                self.engine.follow_let_through(member, r, t["to"], cause)
            self.engine.advance(r, cause)
        if walked:
            return  # a run walked it when it moved: that run's own end walks the next pass, if any (``_re_enter``)
        rec = self.records.read(*ref.split("/", 1)) or rec  # as it is now, not as the move wrote it
        if getattr(self, "_upgrading", False) or self.record_workflow(rt) != owner \
                or schema.starts_workflow(rt, rec) != owner \
                or self.db.runs.find_one({"workflow_id": owner, "record": ref, "status": "running"}, fields=["id"]):
            return
        starter = member if member.get("kind") in ("person", "agent", "service") else \
            {"id": f"type:{rt.id}", "kind": "automation", "name": rt.label, "status": "active"}
        last = self.db.runs.find_one({"workflow_id": owner, "record": ref}, sort=[("created_at", DESC)],
                                     fields=["id"])
        self.engine.start(starter, owner, record=ref, cause=cause, via_automation=True, on_create=True,
                          previous=last["id"] if last else None)

    def _others_follow_move(self, rt, ref: str, member: dict, run_id: str | None, to: str, cause: int) -> None:
        """The record moved: every other run about it (not its own workflow's, not the run that moved it, such as a
        review the clock started) withdraws its open task or decision whose ``when`` no longer holds of the record
        as it is now, and goes on without it: a document made obsolete is not reviewed. Each in a savepoint, like a
        wait woken by the write: a run that cannot go on never fails the move."""
        owner = (rt.workflow or {}).get("id")
        for r in self.db.runs.find({"record": ref, "status": "running"}, fields=["id", "workflow_id"]):
            if r["workflow_id"] == owner or r["id"] == run_id or r["id"] in self.engine._advancing:
                continue
            try:
                with self.db:
                    if self.engine.follow_let_through(member, r["id"], to, cause, companion=True):
                        self.engine.advance(r["id"], cause)
            except Exception as exc:  # noqa: BLE001
                self.track.append({"id": "engine", "kind": "automation"}, "run.stuck", r["id"], cause=cause,
                                  data={"error": str(exc)})

    @staticmethod
    def _filed_before_lifecycle(rt, after: dict, new):
        """A record filed before its type had a lifecycle has no state: it is in the type's first state, and is
        written with it the next time it is changed (a module upgrade's migration, record by record, idempotent)."""
        first = rt.lifecycle["initial"]
        if new is None:
            return first, schema.put(after, rt.lifecycle["path"], first), first
        return first, after, new

    def _owner_picks_up(self, rt, ref: str, rec: dict, member: dict, cause: int, *, before: dict | None = None) -> None:
        """A record filed before its type named a workflow (or before the version that walks it was approved), changed
        now, is picked up by that workflow where it is: the module upgrade's migration, done record by record as each
        is next written. It starts only where the type's ``when`` holds, nothing of its workflow is open about it and
        the active version has never walked it, so it is idempotent; it is retried on every write until it starts; and
        a start that fails is noted on the track (``trigger.failed``) without failing the write."""
        owner = rt.workflow["id"]
        if getattr(self, "_upgrading", False) or self.record_workflow(rt) != owner:
            return
        if not self._pick_up(rt, ref, rec, member, cause) and before is not None:
            self._start_again(rt, ref, before, rec, member, cause)

    def _start_again(self, rt, ref: str, before: dict, rec: dict, member: dict, cause: int) -> bool:
        """A write that did not move the record made its type's ``workflow.again`` hold (a lab correcting a result
        already reviewed): its workflow starts about it again, from where it is, unless a run of it walks it now.
        A start that fails is noted (``trigger.failed``) in a savepoint of its own, as a pick-up's is."""
        owner = rt.workflow["id"]
        if schema.starts_again(rt, before, rec) != owner \
                or self.db.runs.find_one({"workflow_id": owner, "record": ref, "status": "running"}, fields=["id"]):
            return False
        last = self.db.runs.find_one({"workflow_id": owner, "record": ref}, sort=[("created_at", DESC)],
                                     fields=["id"])
        starter = member if member.get("kind") in ("person", "agent", "service") else \
            {"id": f"type:{rt.id}", "kind": "automation", "name": rt.label, "status": "active"}
        try:
            with self.db:
                self.engine.start(starter, owner, record=ref, cause=cause, via_automation=True, on_create=True,
                                  previous=last["id"] if last else None)
            return True
        except Exception as exc:  # noqa: BLE001
            self.track.append(starter, "trigger.failed", ref, cause=cause,
                              data={"workflow": owner, "error": f"starting it again: {exc}"})
            return False

    def _pick_up(self, rt, ref: str, rec: dict, member: dict, cause: int | None) -> bool:
        """Start the workflow ``rt`` names about ``ref`` where it is, if its ``when`` holds, nothing of it is open
        about the record and its active version has never walked it (idempotent). A start that fails is noted
        (``trigger.failed``) in a savepoint of its own. Whether it started."""
        owner = rt.workflow["id"]
        if schema.starts_workflow(rt, rec) != owner:
            return False
        last = self.db.runs.find_one({"workflow_id": owner, "record": ref}, sort=[("created_at", DESC)],
                                     fields=["id", "status", "version"])
        if last and (last["status"] == "running" or last["version"] >= self.workflow(owner)[1]["version"]):
            return False
        starter = member if member.get("kind") in ("person", "agent", "service") else \
            {"id": f"type:{rt.id}", "kind": "automation", "name": rt.label, "status": "active"}
        try:
            with self.db:  # a savepoint: a record its workflow cannot pick up is still written
                self.engine.start(starter, owner, record=ref, cause=cause, via_automation=True, on_create=True,
                                  previous=last["id"] if last else None)
            return True
        except Exception as exc:  # noqa: BLE001
            self.track.append(starter, "trigger.failed", ref, cause=cause,
                              data={"workflow": owner, "error": f"picking it up: {exc}"})
            return False

    WALKED = "records_walked"  # setting: {type id: "workflow@version" whose sweep over the type's records is done}

    def walk_unwalked(self, actor: dict | None = None) -> dict:
        """Every record of a type whose workflow walks it now (``record_workflow``) that nothing walks yet (filed or
        approved before its type named a workflow, a locked one included) is picked up where it is (``_pick_up``),
        not only when it is next written: run when a type or a workflow is approved and when the hub opens, outside
        any other transaction, a batch per transaction. Each type's sweep is done once per version of its workflow
        (``records_walked``), and a sweep cut short goes on next time (a record already walked is skipped)."""
        if self.db.in_transaction():
            raise RuntimeError("the sweep runs in batches, each its own transaction: call this outside one")
        member = {"id": "hub", "kind": "automation", "name": "Nova"}
        started: dict[str, int] = {}
        for rt in self.record_types().values():
            owner = (rt.workflow or {}).get("id")
            if not owner or not rt.lifecycle or self.record_workflow(rt) != owner:
                continue
            chosen = [owner, *(self._scope_choices(rt, {})[0] if schema.scope_of(rt) else [])]  # the scope's too
            mark = ";".join(f"{w}@{self.workflow(w)[1]['version']}" for w in dict.fromkeys(chosen)
                            if self._active_workflow(w) is not None)
            if (self.db.get_setting(self.WALKED) or {}).get(rt.id) == mark:
                continue
            recs = self.records.search(rt.id, limit=None)
            for i in range(0, len(recs), self.UPGRADE_BATCH):
                def batch(chunk=recs[i:i + self.UPGRADE_BATCH]):
                    n = 0
                    for rec in chunk:
                        if schema.scope_of(rt) and not (rec.get("meta") or {}).get("workflow"):
                            # filed before its type's workflow was chosen by a scope: it follows that choice now, if
                            # its workflow has a state for where the record is, else the default it has been walked by
                            new = self._chosen_workflow(rt, rec)
                            state = schema.first(rec, rt.lifecycle["path"])
                            if new != owner and not schema.sealed(rt, state) \
                                    and not self._hand_over_refusal(rt, rec, new):
                                self._hand_over(member, rt, f"{rt.id}/{rec['id']}", rec, owner, new, None)
                            else:
                                self.records.pin(rt.id, rec["id"], owner)
                            rec = self.records.read(rt.id, rec["id"])
                        n += self._pick_up(self.type_for(rt, rec), f"{rt.id}/{rec['id']}", rec, member, None)
                    return n
                got = self.db.atomic(batch)
                if got:
                    started[rt.id] = started.get(rt.id, 0) + got
            self.db.atomic(lambda: self.db.set_setting(self.WALKED, {**(self.db.get_setting(self.WALKED) or {}),
                                                                     rt.id: mark}))
            if started.get(rt.id):
                self.track.append(member, "practice.records_walked", f"type:{rt.id}",
                                  data={"workflow": mark, "started": started[rt.id], "after": (actor or {}).get("id")})
        return started

    def _by_workflow(self, member: dict, run_id: str | None) -> bool:
        return member.get("kind") == "automation" or run_id is not None

    def _write_version(self, rt: schema.RecordType, rec: dict, member: dict, run_id: str | None, *,
                       comment: str | None = None, authors: list[str] | None = None) -> None:
        """A version of the record. ``comment``: what the change was, in words; ``authors``: everyone who wrote it,
        when several people wrote it together (a live editing session), besides the member who saved it."""
        ref = f"{rt.id}/{rec['id']}"
        version = (self.db.record_versions.max("version", {"type": rt.id, "id": rec["id"]}) or 0) + 1
        row = {"_id": f"{ref}@{version}", "type": rt.id, "id": rec["id"], "version": version, "data": rec,
               "refs": _refs_in(rec), "actor": member.get("id", ""), "run_id": run_id, "at": utcnow()}
        if comment and comment.strip():
            row["comment"] = comment.strip()[:500]
        if authors:
            row["authors"] = list(dict.fromkeys(authors))
        self.db.record_versions.insert(row)
        if any(f["type"] == "markdown" for f in rt.fields):
            self._retitle(rt, rec)
        self._relink(rt, rec)
        self._renamed(rt, rec, version)

    def _renamed(self, rt: schema.RecordType, rec: dict, version: int) -> None:
        """When a record is made, or what people name it by changes (its own number, given when it reaches a numbering
        state; its identifier, a document's number), the records whose text names it so ([[DOC-7]], [[SOP-014]]) link
        afresh: to it, or no longer."""
        from .records import fold
        ref = f"{rt.id}/{rec['id']}"
        names = set(self.names_of(rt, rec))
        if version > 1:
            if not rt.number and not rt.key_from and not any(f.get("identifier") for f in rt.fields):
                return  # its key stays what it was given
            prev = self.db.record_versions.get(f"{ref}@{version - 1}")
            before = set(self.names_of(rt, (prev or {}).get("data") or {}))
            if before == names:
                return
            names |= before
        keys = sorted({fold(n).strip() for n in names} - {""})
        sources = {m["from_ref"] for m in self.db.mention_names.find({"key": {"$in": keys}})} - {ref} if keys else set()
        for src in sorted(sources):
            ot, oid = src.split("/", 1)
            ort, other = self.record_type_for_reading(ot), self.records.read(ot, oid)
            if ort is not None and other:
                self._relink(ort, other)

    def _retitle(self, rt: schema.RecordType, rec: dict) -> None:
        """Keep the title index; when a record gets a new title (or is created), the records that name the old title
        or the new one link afresh."""
        from .records import fold
        ref = f"{rt.id}/{rec['id']}"
        kin = self._titled_family(rt, skip=ref)
        key = fold(self.title(rec)).strip()
        row = self.db.titles.get(ref)
        before = row["key"] if row else None
        if before == key:
            return
        self.db.titles.replace({"_id": ref, "type": rt.id, "key": key})
        names = [k for k in (before, key) if k]
        for m in self.db.mention_names.find({"type": {"$in": kin}, "key": {"$in": names}}):
            if m["from_ref"] != ref:
                ot, oid = m["from_ref"].split("/", 1)
                ort, other = self.record_type_for_reading(ot), self.records.read(ot, oid)
                if ort is not None and other:
                    self._relink(ort, other)

    def _relink(self, rt: schema.RecordType, rec: dict) -> None:
        """The record's links, from what it holds now: its references, and the ``[[...]]`` in its formatted text.
        The titles it names are kept too, so that a record given one of those titles later links back."""
        from .records import fold
        ref = f"{rt.id}/{rec['id']}"
        self.db.links.delete({"from_ref": ref, "hand": {"$ne": True}})  # links made by hand are not in the record
        for rel, to in sorted(set(schema.links(rt, rec)) | set(self.mention_links(rt, rec))):
            self.db.links.insert({"_id": f"{ref}|{rel}|{to}", "from_ref": ref, "rel": rel, "to_ref": to})
        self.db.mention_names.delete({"from_ref": ref})
        for key in sorted({fold(t).strip() for t in self.mention_targets(rt, rec)
                           if not t.startswith("work:") and not schema.REF_TEXT.fullmatch(t)} - {""}):
            self.db.mention_names.insert({"_id": f"{ref}|{key}", "from_ref": ref, "type": rt.id, "key": key})

    def create_record(self, member: dict, rtype: str, data: dict, *, cause: int | None = None,
                      run_id: str | None = None, overbook: str | None = None, start_workflow: bool = True,
                      inputs: dict | None = None, origin: dict | None = None, imported: dict | None = None) -> dict:
        """``overbook``: for a booking, why it is booked over another one (a member the type lets do so); it is kept
        on the booking and on the track.

        A type that names its ``workflow`` has that workflow start about the new record, in the same step (whoever
        creates it, however: a form, the calendar, the API, another workflow), with ``inputs`` as its start form;
        its record's lifecycle state is then where that work is. ``start_workflow=False``: the run making it is that
        workflow's own. Made by a run's step (``run_id``), the workflow started on it is that run's child, and
        ``origin`` (``{step, edge}``) says which step, on which edge, made it. ``imported`` (``{import, row}``): an
        import made it, from that row of its file (``importer``); its event says so."""
        rt = self._creatable(rtype)
        if member.get("kind") != "automation":
            self.require_writer(member, rt, f"write {self.records_words(rtype)}", run_id=run_id)
        data = schema.exact(rt, dict(data))  # its decimals exact, at their places
        data = schema.with_references_held(rt, data)  # its references held as {reference}, whoever wrote them
        data = self.owner_follows_parent(rt, None, data)  # a page under a page is owned by it
        data = self._fill_from_files(rt, None, data, self._file_words(rt, data))
        lc = rt.lifecycle
        if lc:
            st = schema.first(data, lc["path"])
            if st is None and lc.get("initial"):
                data = schema.put(data, lc["path"], lc["initial"])
            elif st is not None and lc.get("initial") and st != lc["initial"] and member.get("kind") != "automation" \
                    and st not in lc.get("starts", []):
                # people start a record where its lifecycle starts; an automation (a workflow step, an import, a
                # module's demo) may write one in any of its states
                t = rt.transition(None, st)
                if t is None:
                    raise Invalid(f"a new {schema.mid_sentence(rt.label)} starts as {lc['initial']!r}, not {st!r}")
                if t["by"] == "workflow" and not self._by_workflow(member, run_id):
                    raise Denied(f"only a workflow makes {schema.a_an(schema.mid_sentence(rt.label))} {st!r}")
        self._check_number_kept(rt, None, data)
        if member.get("kind") != "automation":  # an import brings a record in as it was; nobody else stamps one
            self._check_stamps_kept(rt, {}, data)
        self._workflow_fields(rt, member, run_id, {}, data)
        self._moved_fields(rt, member, run_id, {}, data)
        data = visibility.guard_write(self, member, rt, None, data)  # a field of a class they may not write
        over = overbook.strip() if overbook and overbook.strip() and rt.is_a("Booking") else None
        if over and self.may_overbook(member, rt):
            data = self._overbooked(rt, data, over)
        self._check_reach_create(member, rt, data)
        self._check_refs_readable(member, rt, {"resourceType": rtype, **data}, None)
        self._check_people_named(member, rt, data, None, run_id)
        self._check_record(rt, {"resourceType": rtype, **data}, member=member)
        named = self._check_files_named(member, data, None)
        with self.db:  # the clash check and the write are one step: two people booking one time are never both told yes
            data = self._take_number(rt, None, data)
            data = self._ranked_last(rt, data)
            data = self._pinned(rt, None, data)
            self._check_reversal(rt, None, {"resourceType": rtype, **data})
            self._check_part_lock(rt, None, data, member, run_id)
            self._check_period(rt, None, {"resourceType": rtype, **data})
            self._check_unique(rt, {"resourceType": rtype, **data}, None, member)
            if rt.code_field and not data.get("id") and schema.first(data, rt.code_field["path"]):
                data = {**data, "id": new_id()}  # the claim on its code names the record that will hold it
            self._check_key_code(rt, {"resourceType": rtype, **data}, None, member)
            self._scoped_key(rt, data)
            if data.get("id"):
                self._check_id_free(rt, str(data["id"]), member)
            clashes = self._check_clashes(rt, {"resourceType": rtype, **data}, member, over)
            follows = self._chosen_workflow(rt, {"resourceType": rtype, **data})  # its scope's choice, kept with it
            rec = self.records.create(rtype, data, **({"workflow": follows} if follows else {}))
            for blob in named:
                self.db.note_file(blob, records=f"{rtype}/{rec['id']}")
            self._write_version(rt, rec, member, run_id)
            ev = self.track.append(member, "record.created", f"{rtype}/{rec['id']}", cause=cause, run_id=run_id,
                                   data={"subject": self.subject_of(rec), "summary": self.title(rec),
                                         **({"key": rec["meta"]["key"]} if (rec.get("meta") or {}).get("key") else {}),
                                         **({"import": imported} if imported else {})})
            if clashes:
                ev = self._note_overbook(member, rt, f"{rtype}/{rec['id']}", clashes, over, cause=ev, run_id=run_id)
            self.engine.on_record("created", rt, rec, None, member, ev)
            if start_workflow and not getattr(self, "_upgrading", False):
                self._start_record_workflow(member, rt, rec, ev, inputs, parent=run_id, origin=origin)
        if rt.is_a("Restriction"):
            self.restrictions.reset()  # in force at once, in this process
            self.credentials_within_reach(member, "a directive changed")
        if rt.members:  # a scope record its maker may not be listed in yet is still what they wrote: shown to them whole
            return visibility.redact(self, member, rec, reach=self.reach({"id": member["id"], "kind": "automation"}))
        return self.redact(member, rec)  # what they wrote, as they may read it

    def _start_record_workflow(self, member: dict, rt, rec: dict, cause: int, inputs: dict | None, *,
                               parent: str | None = None, origin: dict | None = None) -> None:
        """The workflow a new record's type names starts about it. Creating the record was the permission (no starter
        role is asked again); a workflow that is not installed yet (a pack still installing) is noted, not fatal."""
        rt = self.type_for(rt, rec)  # the workflow its scope chose, when its type's is chosen by one
        wid = schema.starts_workflow(rt, rec)
        if not wid:
            return
        try:
            self.workflow(wid)
            if self.record_workflow(rt) != wid:
                return  # its active version still starts itself (a module upgrade half approved)
        except NotFound:
            self.track.append(member, "trigger.failed", f"{rt.id}/{rec['id']}", cause=cause,
                              data={"workflow": wid, "error": f"there is no workflow {wid!r}"})
            return
        starter = member if member.get("kind") in ("person", "agent", "service") else \
            {"id": f"type:{rt.id}", "kind": "automation", "name": rt.label, "status": "active"}
        self.engine.start(starter, wid, record=f"{rt.id}/{rec['id']}", inputs=inputs or {}, cause=cause,
                          via_automation=True, on_create=True, parent=parent, origin=origin)

    # ------------------------------------------------------------------ a record's workflow chosen by its scope record
    def _chosen_workflow(self, rt, rec: dict) -> str | None:
        """The workflow the scope record of ``rec`` chooses for it (``workflow.from``): the one its choice field holds,
        else the type's default, when the record names no scope, the scope has no choice or holds one it no longer
        lists. None for a type whose workflow is not chosen by a scope."""
        scope = schema.scope_of(rt)
        if not scope:
            return None
        default = rt.workflow.get("default") or rt.workflow["id"]
        if rt.workflow.get("owner"):  # the nearest owner up the chain that lists workflows chooses
            return self._owner_workflow_choice(rt, rec) or default
        ref = self.resolve_ref(schema.ref_of(schema.first(rec, rt.field(scope[0])["path"])))
        srt = self.record_type(ref.split("/", 1)[0]) if ref else None
        field = srt.field(scope[1]) if srt else None
        if not field:
            return default
        value = schema.first(self.records.read(*ref.split("/", 1)), field["path"])
        return value if isinstance(value, str) and value in (field.get("choices") or []) else default

    def _handing_over(self, rt, before: dict, after: dict) -> tuple[str, str] | None:
        """(the workflow ``before`` follows, the one its scope chooses for ``after``) for a record whose type's
        workflow is chosen by a scope record, else None; the two differ when the scope chose another or the record
        moves to a scope that has. Refused, in words, when the new workflow has no state for where the record is
        then (``_hand_over_refusal``). A record kept before it was given a workflow follows the type's default."""
        scope = schema.scope_of(rt)
        if not scope:
            return None  # its workflow is no scope's choice: nothing to read
        old = (before.get("meta") or {}).get("workflow") or rt.workflow.get("default") or rt.workflow["id"]
        path = rt.field(scope[0])["path"]
        if schema.ref_of(schema.first(before, path)) == schema.ref_of(schema.first(after, path)):
            return old, old  # the same scope: what it chose changes only when it is written (``_scope_followed``)
        new = self._chosen_workflow(rt, after)
        if new != old:
            why = self._hand_over_refusal(rt, after, new)
            if why:
                raise Invalid(why)
        return old, new

    def _hand_over_refusal(self, rt, rec: dict, wid: str, whose: str | None = None) -> str | None:
        """Why a record cannot be handed to the workflow ``wid``: it has no state for where the record is, in words;
        None when it has, or the record is final (no work is started on it, and it keeps the workflow it has)."""
        wf = self._active_workflow(wid)
        lc = rt.lifecycle
        state = schema.first(rec, lc["path"]) if lc else None
        if wf is None or not state or schema.sealed(rt, state) \
                or state in {st["id"] for st in (wf.shape or {}).get("states", [])}:
            return None
        said = f"{whose} is" if whose else f"this {schema.mid_sentence(rt.label)} is"
        return (f"{wf.title} has no “{rt.state_label(state)}” state, where {said} now: move it to a state "
                f"{wf.title} has first")

    def _hand_over(self, member: dict, rt, ref: str, rec: dict, old: str, new: str, cause: int | None, *,
                   pinned: bool = False) -> int | None:
        """A record's scope chose another workflow, or it moved to a scope that did: its open run of the old one is
        stopped, with the reason, it follows the new one (``records.workflow``: ``pinned``, when the write that did
        this already gave it), and the new one starts where the record is, in the state it is in, with its work
        there. Returns the event that says so."""
        rtype, rid = ref.split("/", 1)
        if not pinned:
            self.records.pin(rtype, rid, new)
        rec = self.records.read(rtype, rid) or rec
        ev = self.track.append(member, "record.handed_over", ref, cause=cause, data={"from": old, "to": new})
        trt = self.type_for(rt, rec)
        wf = self._active_workflow(new)
        for r in self.db.runs.find({"workflow_id": old, "record": ref, "status": "running"}, fields=["id"]):
            self.engine.stop(member, r["id"], f"this {schema.mid_sentence(rt.label)} now follows {wf.title if wf else new}", ev)
        if getattr(self, "_upgrading", False) or self.record_workflow(trt) != new \
                or schema.starts_workflow(trt, rec) != new:
            return ev
        starter = member if member.get("kind") in ("person", "agent", "service") else \
            {"id": f"type:{rt.id}", "kind": "automation", "name": rt.label, "status": "active"}
        try:
            with self.db:  # a savepoint: a record its workflow cannot start on is still handed over
                self.engine.start(starter, new, record=ref, cause=ev, via_automation=True, on_create=True,
                                  at_state=schema.first(rec, rt.lifecycle["path"]))
        except Exception as exc:  # noqa: BLE001
            self.track.append(starter, "trigger.failed", ref, cause=ev,
                              data={"workflow": new, "error": f"handing it over: {exc}"})
        return ev

    def _scope_followed(self, member: dict, rt, ref: str, before: dict, rec: dict, cause: int | None) -> None:
        """A record some types name as their scope (``workflow.from``) changed the field that lists the workflow its
        records follow: each of those records that follows another now is handed over (``_hand_over``), all or none:
        one the new workflow has no state for refuses the change. Nothing is read (no query) unless the field that
        lists them changed, and none is for a record no type names as its scope."""
        self._owned_follow(member, ref, rec, before, cause)  # the types whose workflow their owner chooses
        for u in self.from_types():
            if (u.workflow or {}).get("owner"):
                continue
            ref_name, choice = schema.scope_of(u)
            f, cf = u.field(ref_name), rt.field(choice)
            if cf is None or not any(t != "*" and rt.is_a(t) for t in f["target"]) \
                    or schema.first(before, cf["path"]) == schema.first(rec, cf["path"]):
                continue
            names = [f"{t}/{rec['id']}" for t in dict.fromkeys([rt.id, *rt.ancestors])]
            todo = []
            froms = {x["from_ref"] for x in self.db.links.find(  # a reference as written in either form: a string or a dict
                {"to_ref": {"$in": names}, "rel": f["rel"], "from_ref": self.family_rx(u.id)}, fields=["from_ref"])}
            for row in (self.db.records.get(r) for r in sorted(froms)):
                if row is None or not any(schema.ref_of(v) in names for v in schema.get(row["data"], f["path"])):
                    continue
                crt = self.record_type(row["type"])
                if crt is None or not crt.lifecycle:
                    continue
                if not schema.scope_of(crt):
                    continue
                crt = self.type_for(crt, row["data"])
                new = self._chosen_workflow(crt, row["data"])
                old = (row["data"].get("meta") or {}).get("workflow") or crt.workflow.get("default") \
                    or crt.workflow["id"]
                if new != old and not schema.sealed(crt, schema.first(row["data"], crt.lifecycle["path"])):
                    why = self._hand_over_refusal(crt, row["data"], new, whose=self.title(row["data"]))
                    if why:
                        raise Invalid(f"{why}, then change {self.title(rec)}'s {cf['label'].lower()}")
                    todo.append((crt, row["_id"], row["data"], old, new))
            for crt, rref, data, old, new in todo:
                self._hand_over(member, crt, rref, data, old, new, cause)

    def update_record(self, member: dict, ref: str, data: dict, *, cause: int | None = None,
                      run_id: str | None = None, _signature: int | None = None,
                      expected_version: str | None = None, comment: str | None = None,
                      authors: list[str] | None = None, overbook: str | None = None,
                      _files: tuple = (), _repin: dict | None = None, _mover: dict | None = None,
                      _stamp_at: datetime | None = None, imported: dict | None = None,
                      placed: bool = False) -> dict:
        """``comment``: why, kept on the version (and on the move, if the record moves). ``authors``: who wrote the
        change, when several people did (each must be a member who may write the record). ``_files``: files the hub
        itself vouches for in this change (``_check_files_named``).

        ``_signature``: the move is made by a signature the record type allows (``moves_to``), which the signer's
        role was checked for; it may make moves reserved to workflows. ``expected_version``: the version the editor
        saw; when someone changed the record since, nothing is saved (their change is never silently overwritten).
        ``overbook``: a booking moved over another one, and why (as for ``create_record``). ``_repin``: the pins to
        move to their records' versions now (``repin``), {field: [refs] or None for all of it}. ``_mover``: who made
        a workflow's move (whoever did its step), for its ``stamp``; ``_stamp_at``: the time a signed move's stamp
        reads, the one its signature covers. ``imported`` (``{import, row}``): an import changed it, from that row of
        its file; its event says so. ``placed``: the write is a drag to a place in a manual order (``place_record``);
        its event says so, and the History folds and words it as "placed".

        A record in a final state changes for no one: a write that would change it is refused, one that changes
        nothing writes nothing (``schema.sealed``). A record in a locked state is changed by a person only by a move:
        an edit is refused, and a write that changes nothing writes nothing, so its signatures still cover it."""
        rtype, rid = ref.split("/", 1)
        rt = self._type(rtype)
        if rt.abstract:  # records from before it was: kept as they are, each moved to a type under it (convert)
            raise Invalid(f"{rt.label} is abstract: its records are kept as they are, and change only by moving each "
                          f"to a type under it")
        if member.get("kind") != "automation" and _signature is None:
            self.require_writer(member, rt, f"write {self.records_words(rtype)}", run_id=run_id)
        words = self._file_words(rt, data)  # a file's words, read before the transaction
        with self.db:  # read, check and write as one step: a change made in between is never lost or skipped
            before = self.records.read(rtype, rid)
            if not before:
                raise NotFound(f"there is no {ref}")
            rt = self.type_for(rt, before)  # the moves of the workflow this record follows
            self._check_reach_before(member, rt, ref, before)  # a record out of reach is not written
            now = str((before.get("meta") or {}).get("versionId", ""))
            if expected_version is not None and str(expected_version) != now:
                last = self.db.record_versions.find_one({"type": rtype, "id": rid}, sort=[("version", DESC)])
                who = self.member(last["actor"])["name"] if last and self.db.members.exists(
                    {"_id": last["actor"]}) else "someone"
                raise Conflict(f"{who} changed this record while you were editing it (it is now version {now}; you "
                               f"started from version {expected_version}). Nothing was saved: open it again, then make "
                               f"your change.")
            after = {**before, **{k: v for k, v in data.items() if k not in ("resourceType", "id", "meta")}}
            after = {k: v for k, v in after.items() if v is not None}  # None clears a field
            after = schema.exact(rt, after)
            after = schema.with_references_held(rt, after)
            after = {k: v for k, v in self.owner_follows_parent(rt, before, after).items() if v is not None}
            after = self._fill_from_files(rt, before, after, words)
            self._check_number_kept(rt, before, after)
            self._check_stamps_kept(rt, before, after)
            self._workflow_fields(rt, member, run_id, before, after)
            self._moved_fields(rt, member, run_id, before, after)
            after = visibility.guard_write(self, member, rt, before, after)  # untouched: kept; changed: refused
            if rt.part_of and schema.first(before, rt.part_of["path"]) != schema.first(after, rt.part_of["path"]):
                raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} stays part of the record it was made in: "
                              f"make a new one there instead")
            moved, locked = None, False
            if rt.lifecycle:
                old, new = schema.first(before, rt.lifecycle["path"]), schema.first(after, rt.lifecycle["path"])
                if old is None and rt.lifecycle.get("initial"):
                    old, after, new = self._filed_before_lifecycle(rt, after, new)
                if schema.sealed(rt, old):  # for everyone: a person, a workflow, a signature, an upgrade
                    if self._sealed_write(rt, old, new, before, after):
                        return self.redact(member, before)
                if old in rt.lifecycle.get("locked", []) and not self._by_workflow(member, run_id) and _signature is None:
                    # a locked record is not edited, but a person still moves it on: the move writes what its dialog
                    # asks for (why it is made obsolete, the date the client authorised it) and nothing else
                    locked = True
                    out = rt.transition(old, new) if old != new else None
                    asked = ([rt.field(n)["path"] for n in out.get("asks", []) if rt.field(n)]
                             if out and out["by"] != "workflow" and not out.get("entry") else [])

                    def strip(r):
                        for path in (rt.lifecycle["path"], *asked):
                            r = schema.put(r, path, None)
                        return {k: v for k, v in r.items() if k != "meta"}
                    if strip(before) != strip(after):  # say what reopens it, not a move that only moves it on
                        raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} that is {old} is not edited. "
                                      f"{schema.reopened_words(rt, old)}")
                if old != new:
                    t = rt.transition(old, new)
                    # a workflow's entry (where a run starting on the record again puts it) is no move of a person's
                    if t is None or t.get("entry") and not self._by_workflow(member, run_id) and _signature is None:
                        raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} does not move from {old!r} to {new!r}")
                    if t["by"] == "workflow" and not self._by_workflow(member, run_id) and _signature is None:
                        raise Denied(f"only a workflow moves {schema.a_an(schema.mid_sentence(rt.label))} to {new!r}")
                    why = self.state_move_refusal(rt, ref, t, after, run_id) if _signature is None else None
                    if why is None and member.get("kind") != "automation" and not getattr(self, "_upgrading", False) \
                            and run_id is None:  # a workflow's own move and Nova's are not limited to some people
                        why = self.only_by_refusal(member, rt, t, before)
                    if why is None and _signature is None and member.get("kind") == "agent" \
                            and not self._by_workflow(member, run_id) \
                            and self.state_move_waited_on(rt, ref, after, new) == "moves":
                        # a state the open work lists in ``moves`` is a person's to move it to, by hand
                        why = (f"moving it to {rt.state_label(new).lower()} while its work is open is a person's "
                               f"to do, by hand")
                    if why:
                        raise Denied(why)
                    early = self.move_not_open_yet(rt, t, before, member, run_id)
                    if early:
                        raise Invalid(early)
                    # the move's own rule (a transition's requires), whoever makes it: a person, a workflow, a signature
                    why = self.move_requires_refusal(rt, t, after)
                    if why:
                        raise Invalid(why)
                    after = self.stamped(rt, t, after, _mover or member, _stamp_at)  # before its checks read them
                    why = self.move_check_refusal(rt, ref, t, after)  # the move's own checks, whoever makes it
                    if why:
                        raise Invalid(why)
                    self._move_signed(rt, t, _signature)
                    moved = (old, new)
            clashes, over = [], None
            if rt.is_a("Booking"):
                held, now_held = self._held_time(rt, before), self._held_time(rt, after)
                if held != now_held and not (held[4] and not held[3]) and now_held[:3] != held[:3] \
                        and not getattr(self, "_upgrading", False):
                    raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} that no longer holds its time (cancelled or over) is not "
                                  f"moved: book a new one")
                over = overbook.strip() if overbook and overbook.strip() else None
                if over and self.may_overbook(member, rt):
                    after = self._overbooked(rt, after, over)
                    now_held = self._held_time(rt, after)
            after = self._take_number(rt, before, after)
            after = self._pinned(rt, before, after, _repin)
            handed = self._handing_over(rt, before, after)  # (the workflow it follows, the one its scope chooses)
            self._check_reach_after(member, rt, ref, before, after)
            removed = self._members_removed(member, rt, before, after)  # a scope record loses some of its members
            self._check_refs_readable(member, rt, after, before)
            self._check_people_named(member, rt, after, before, run_id)
            self._check_change_by(member, rt, after, before, run_id)
            self._check_record(rt, after, before, member)
            named = self._check_files_named(member, after, before, _files)
            self._check_reversal(rt, before, after)
            self._check_part_lock(rt, before, after, member, run_id)
            self._check_owner_kept(rt, ref, before, after)
            self._check_period(rt, before, after)
            self._check_unique(rt, after, before, member)
            self._check_key_code(rt, after, before, member)
            rekey = self._rekeyed(rt, before, after)
            if rt.is_a("Booking") and held != now_held:  # only a change of time, members or state can make a clash
                clashes = self._check_clashes(rt, after, member, over)
            if authors:
                for a in authors:
                    if a != member.get("id") and not self.may_write(self.member(a), rtype):
                        raise Denied(f"{a} may not write {self.records_words(rtype)}")
            if ((locked or self._by_workflow(member, run_id) and not (comment and comment.strip()))
                    and not moved and _signature is None and not named and not clashes
                    and {k: v for k, v in after.items() if k != "meta"} == {k: v for k, v in before.items() if k != "meta"}):
                # a workflow's write that changes nothing writes nothing; nor does a person's to a locked record (a
                # new version there would only leave the signatures on it not covering it), a note with it or not
                return self.redact(member, before)
            # a store replaces the record: store what was validated
            rec = self.records.update(rtype, rid, after, **({"key": rekey[1]} if rekey else {}),
                                      **({"workflow": handed[1]} if handed else {}))
            self._parts_follow_scope(rt, ref, before, rec)
            if removed:  # in this transaction: what falls to the work engine, who released their open work
                self._scope_members_changed(member, rec, removed)
            if rekey:  # before its version is written: [[WEB-12]] in other records' text then finds it by its old key
                self.track.append(member, "record.rekeyed", ref, cause=cause, run_id=run_id,
                                  data={"from_key": rekey[0], "key": rekey[1],
                                        "from_scope": rekey[2], "scope": rekey[3]})
            for blob in named:
                self.db.note_file(blob, records=ref)
            note = comment.strip()[:500] if comment and comment.strip() else None
            self._write_version(rt, rec, member, run_id, comment=comment, authors=authors)
            changed = sorted(k for k in set(before) | set(rec) if k != "meta" and before.get(k) != rec.get(k))
            ev = self.track.append(member, "record.updated", ref, cause=cause, run_id=run_id,
                                   data={"changed": changed, **({"comment": note} if note and not moved else {}),
                                         **({"import": imported} if imported else {}),
                                         **({"placed": True} if placed else {})})
            if moved:
                ev = self.track.append(member, "record.transitioned", ref, cause=ev, run_id=run_id,
                                       data={"from": moved[0], "to": moved[1],
                                             **({"comment": comment.strip()} if comment and comment.strip() else {})})
            if clashes:
                ev = self._note_overbook(member, rt, ref, clashes, over, cause=ev, run_id=run_id)
            ev = self._note_owner_changed(member, rt, ref, before, rec, ev, run_id)
            handing = bool(handed and handed[0] != handed[1])
            # a move and a change of scope in one write: the move was judged on the workflow the record followed when
            # the write began (above), its run is not walked on by it, but stopped by the hand-over just below, and the
            # new workflow starts where the move left the record
            if handing:
                pass
            elif moved and (rt.workflow or {}).get("id"):
                self._owner_follows_move(rt, ref, rec, member, run_id, rt.transition(*moved), ev)
            elif (rt.workflow or {}).get("id"):
                self._owner_picks_up(rt, ref, rec, member, ev, before=before)
            if handing:  # its scope chose another workflow, or it moved to a scope that did
                ev = self._hand_over(member, rt, ref, rec, *handed, ev, pinned=True)
                rt = self.type_for(rt, rec)
            if moved:
                self._others_follow_move(rt, ref, member, run_id, moved[1], ev)
            self.engine.on_record("transitioned" if moved else "updated", rt, rec, before, member, ev)
            self._scope_followed(member, rt, ref, before, rec, ev)
            self.following.changed(member, ref, rec, cause=ev)
        if rt.is_a("Restriction"):
            self.restrictions.reset()
            self.credentials_within_reach(member, "a directive changed")
        return self.redact(member, rec)

    def _members_removed(self, member: dict, rt: schema.RecordType, before: dict, after: dict) -> list[str]:
        """The ids a write takes off a scope record's member list. A scope that is limited keeps one member at least,
        unless the writer holds an override role of its type: it would be seen by no one else."""
        m = reachmod.plan_of(self).scopes.get(rt.id)
        if m is None:
            return []
        was, now = reachmod._ids(before, m.path), reachmod._ids(after, m.path)
        if was and not now and reachmod.columns(self, {"resourceType": rt.id, **after}).get("scope_closed") \
                and not self.reach(member).overrides(reachmod.plan_of(self).roots[rt.id]) \
                and member.get("kind") != "automation":
            raise Invalid(f"{schema.a_an(self._scope_label(rt.id))} needs at least one member: "
                          f"add someone before taking the last one off")
        return [x for x in was if x not in now]

    def _parts_follow_scope(self, rt: schema.RecordType, ref: str, before: dict, rec: dict) -> None:
        """A record that changed scope takes its parts with it, in the same transaction: a part's ``scope`` column is
        its owner's, so each part (and each part of a part) is given the new one."""
        plan = reachmod.plan_of(self)
        if rt.id not in plan.scoped or rt.members:
            return
        was, now = reachmod.scope_ref(self, before, plan), reachmod.scope_ref(self, rec, plan)
        if was == now:
            return
        for below in self.owned_below(ref):  # whatever it owns, parts or not, to any depth
            self.db.records.update({"_id": below}, {"$set": {"scope": now}})

    def _rekeyed(self, rt: schema.RecordType, before: dict, after: dict) -> tuple[str, str, str | None, str] | None:
        """A record of a type keyed from a record (``key = { from = ... }``) that now points at another one is keyed
        anew by that one's code, the next number of its counter, taken in this write's transaction (a write undone
        gives it back): ``(its key, its new key, the scope it left, the scope it is in)``. None: it keeps its key. The
        old key still finds it (``find_key``, by the ``record.rekeyed`` event this write puts on the track)."""
        if not rt.key_from or getattr(self, "_upgrading", False):
            return None
        path = rt.key_from["path"]
        was = self.resolve_ref(schema.ref_of(schema.first(before, path)))
        now = self.resolve_ref(schema.ref_of(schema.first(after, path)))
        key = (before.get("meta") or {}).get("key")
        if was == now or not key:
            return None
        self._scoped_key(rt, after)
        code = self.scope_code(rt, after)
        if key.rsplit("-", 1)[0] == code:
            return None
        return key, f"{code}-{self.db.next_seq(f'key:{code}')}", was, now

    # ------------------------------------------------------------------ manual order (nova/ranks.py)
    def _ranked_last(self, rt, data: dict) -> dict:
        """A new record of a type with a manual order (a field with ``rank = true``) that is given no place comes
        last, so a list in that order has a place to drop a row beside each of them. The order is the chain's, not one
        type's: a record is last among the records of every kind in the family it belongs to."""
        rf = schema.rank_field(rt)
        if rf is None or schema.first(data, rf["path"]) not in (None, "") or not isinstance(self.records, LocalRecordStore):
            return data
        kin = self.family(self.root_of(rt))
        top = self.db.records.find({"type": {"$in": kin}, f"data.{rf['path']}": {"$type": "string"}},
                                   sort=[(f"data.{rf['path']}", DESC)], limit=1, fields=["data"])
        try:
            last = schema.first(top[0]["data"], rf["path"]) if top else ""
            return schema.put(data, rf["path"], ranks.between(last if ranks.valid(last) else "", None))
        except ValueError:
            return data  # a rank that cannot be split further: left unplaced, to be dragged

    def place_record(self, member: dict, ref: str, *, after: str | None = None, before: str | None = None,
                     rank: str | None = None, sections: str | None = None, section: str | None = None,
                     expected_version: str | None = None, list_of: tuple[str, int, str] | None = None) -> dict:
        """Put a record in a place in its type's manual order: between the records it was dropped between, ``after``
        (the one above it) and ``before`` (the one below it), each a record's id (or ``Type/id`` of its family), either
        None at an end of the list. It is given a rank halfway between theirs (``nova/ranks.py``), so it alone changes,
        in one version that its History words as "placed". ``rank``: the field that keeps the order, when the type's
        is not the only way to say it (None: the type's own). ``sections`` (a reference field) with ``section`` (the
        record it points at, "" for none): the row was dropped in another section, and the field is set in the same
        write. ``list_of``: the list it was dropped on, ``(view id, the widget's place in it from 1, the record the
        view is of or "")``; a list whose ``sections`` say ``where`` offers only the records that hold it, and a row
        is not moved into another. Refused, in words, to someone who may not edit the record, for a type with no
        field that keeps an order, for a ``sections`` field that is not a reference, for a section the list does not
        offer, and for neighbours that do not hold an order."""
        ref = self.resolve_ref(ref) or ref  # named by a type above its own (a list of the family): the record's own
        rtype, _, rid = ref.partition("/")
        rt = self._type(rtype)
        if not self.may_write(member, rtype):
            raise Denied(f"{member['name']} may not edit {schema.mid_sentence(rt.label)} records, and putting one in a place is "
                         f"editing it")
        rf = rt.field(rank) if rank else schema.rank_field(rt)
        if rank and (rf is None or not rf.get("rank")):
            raise Invalid(f"{(rf or {}).get('label') or rank} is not a field that keeps an order (rank = true), so "
                          f"{schema.mid_sentence(rt.label)} records are not placed by it")
        if rf is None:
            raise Invalid(f"{rt.label} has no field that keeps an order (a string field with rank = true), so its "
                          f"records are not placed by hand")
        sf, to = None, None
        if sections is not None:
            sf = rt.field(sections)
            if sf is None:
                raise Invalid(f"{rt.label} has no field {sections!r} to split a list by")
            if sf["type"] != "reference" or sf.get("list") or "*" in sf["path"]:
                raise Invalid(f"{sf['label']} is not a reference to one record, so a list cannot be split into "
                              f"sections by it and a row is not dropped into one")
            to = (section or "").strip() or None
            if to and "/" not in to:
                raise Invalid(f"a section is a record ({'/'.join(sf['target'][:1] or ['Type'])}/id), not {to!r}")
        rec = self.read_record(member, ref, raw=True)
        if sf is not None and to and list_of and list_of[0] and to != schema.ref_of(schema.first(rec, sf["path"])):
            from . import views as viewmod  # moved to a section: one the list offers
            why = viewmod.section_refusal(self, member, list_of[0], list_of[1], list_of[2], to)
            if why:
                raise Invalid(why)
        mine = [n for n in (after, before) if n]
        if len(set(mine)) != len(mine) or any(n in (rid, ref) for n in mine):
            raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} is put between two other records, not beside itself")

        def neighbour(n: str | None) -> str | None:  # its rank: None when it has none (not yet placed)
            if not n:
                return None
            nref = n if "/" in n else f"{self.root_of(rt)}/{n}"
            nref = self.resolve_ref(nref) or nref  # a bare id, or one named by a type above its own: the record's
            nrt = self.record_type(nref.split("/", 1)[0])
            if nrt is None or not (nf := nrt.field(rf["name"])) or not nf.get("rank") or nf["path"] != rf["path"]:
                # beside a record of the same order: one that keeps its place in the same field (kinds of a family)
                raise Invalid(f"{nref} is not {schema.a_an(schema.mid_sentence(rt.label))}, so {schema.a_an(schema.mid_sentence(rt.label))} is not placed beside it")
            got = self.read_record(member, nref)  # as they may read it: a rank they may not read is none
            v = schema.first(got, rf["path"])
            return v if isinstance(v, str) and v else None
        low, high = neighbour(after), neighbour(before)
        if after and low is None:
            raise Invalid(f"the {schema.mid_sentence(rt.label)} it was dropped under has no place in the order yet, so there is "
                          f"nowhere to put it after that one: drop it at the top, or reload the list")
        if low is not None and high is not None and low >= high:
            raise Invalid(f"the two {rt.plural.lower()} it was dropped between are no longer in that order (someone "
                          f"placed them since this list was drawn): reload the list and drop it again")
        here = schema.first(rec, rf["path"])
        between_them = isinstance(here, str) and ranks.valid(here) and (low is None or here > low) \
            and (high is None or here < high)
        after_rec = rec
        if not between_them:  # one already between them keeps its rank: only its section may change
            try:
                after_rec = schema.put(after_rec, rf["path"], ranks.between(low or "", high))
            except ValueError:
                raise Invalid(f"there is no room left in the order between those two {rt.plural.lower()} (their "
                              f"places were split too many times): move one of them first") from None
        if sf is not None and to != schema.ref_of(schema.first(rec, sf["path"])):
            after_rec = schema.put(after_rec, sf["path"], {"reference": to} if to else None)
        change = {k: after_rec.get(k) for k in {p["path"].split(".")[0] for p in (rf, sf) if p}
                  if after_rec.get(k) != rec.get(k)}
        if not change:
            return self.redact(member, rec)  # already there: nothing to write
        return self.update_record(member, ref, change, expected_version=expected_version, placed=True)

    def stamped(self, rt, t: dict, rec: dict, mover: dict, at: datetime | None = None) -> dict:
        """The record as the move ``t`` stamps it (``stamp``): a member field set to who made the move (none, when no
        member made it: an automation of its own), a date to the practice's today, a time to the instant; ``at``
        (an instant) is the time they read, so a signature computed first covers what the move then writes."""
        if not t.get("stamp"):
            return rec
        from . import clock
        wall = clock.local(at or self.engine.instant(), self.engine.zone())  # as records keep times: wall time
        who = mover.get("id") if mover and mover.get("kind") in ("person", "agent") else None
        for n in t["stamp"]:
            f = rt.field(n)
            value = who if f["type"] == "member" else wall.date().isoformat() if f["type"] == "date" \
                else wall.replace(microsecond=0).isoformat()
            rec = schema.put(rec, f["path"], value)
        return {k: v for k, v in rec.items() if v is not None}

    def _check_stamps_kept(self, rt, before: dict, after: dict) -> None:
        """A field a move stamps (``stamp``) is written by that move alone, in its own write: no person, workflow or
        tool sets it otherwise, so it always names who made the move. Records a pack upgrade carries over are taken
        as they were."""
        if getattr(self, "_upgrading", False):
            return
        for n in sorted(schema.stamped(rt)):
            f = rt.field(n)
            if schema.first(before, f["path"]) != schema.first(after, f["path"]):
                moves = [t["label"] for t in rt.lifecycle["transition"] if n in t.get("stamp", [])]
                raise Invalid(f"{f['label']} is set by the move that stamps it ({' or '.join(moves)}), "
                              f"not written by hand")

    @staticmethod
    def move_requires_refusal(rt, t: dict, rec: dict, *, bare: bool = False) -> str | None:
        """Why a move's ``requires`` refuse it for the record as it would be once moved: the fields it requires that
        are empty there (spaces say nothing), named in words; None when each holds something. ``bare``: only what to
        fill in, without the ``to move a job to done`` that leads it (for a refusal that says its own lead)."""
        blank = lambda v: (v.strip() if isinstance(v, str) else v) in (None, "", [], {})  # noqa: E731
        empty = [rt.field(n)["label"] for n in t.get("requires", []) if blank(schema.first(rec, rt.field(n)["path"]))]
        if not empty:
            return None
        if bare:
            return f"fill in {', '.join(empty)}"
        return (f"to move {schema.with_article(schema.mid_sentence(rt.label))} to {rt.state_label(t['to']).lower()}, "
                f"fill in {', '.join(empty)}")

    def move_check_refusal(self, rt, ref: str, t: dict, rec: dict, *, bare: bool = False) -> str | None:
        """Why a move's checks (``[[lifecycle.transition.check]]``) refuse it for the record as it would be once
        moved, in the pack's words; None when they hold. The parts and the records pointing at it that a check reads
        are read for the hub, whatever the mover may see: the refusal says only the check's message. A check that
        names code (``code``) is run as :meth:`code_check_problems` runs it, and says its own problems (one it says as a
        ``schema.Sentence`` is a whole sentence, said alone, whatever ``bare`` is). ``bare``: only
        what does not hold, without the ``to move a job to done`` that leads it."""
        checks = t.get("check") or []
        if not checks:
            return None
        named = sorted({p for c in checks for p in c["parts"]})
        parts = {pid: self._parts_for_check(ref, pid) for pid in named}
        linked: dict = {}
        for key in sorted({k for c in checks for k in c.get("linked") or []}):
            tid, fname = key.split(".", 1)
            linked.setdefault(tid, {})[fname] = self._linked_for_check(ref, tid, fname)
        today = self.engine.now().date().isoformat()
        ctx = schema.check_context(rt, rec, today, parts, linked)
        failed = []
        for c in checks:
            if not c.get("code"):
                if not schema.check_holds(c, ctx):
                    failed.append(c["message"])
            elif expr.holds(c.get("when"), ctx):  # while its when holds (none: always)
                failed += self.code_check_problems(rt, c["code"], ctx["record"], today)
        if not failed:
            return None
        if all(isinstance(p, schema.Sentence) for p in failed):  # each says itself: nothing leads it
            return schema.Sentence(" ".join(failed))
        if bare:
            return "; ".join(failed)
        return (f"to move {schema.with_article(schema.mid_sentence(rt.label))} to {rt.state_label(t['to']).lower()}: "
                f"{'; '.join(failed)}")

    def code_check_problems(self, rt, code: str, record: dict, today: str, before: dict | None = None) -> list[str]:
        """What a move's check that names code (``code = "<id>"``: ``CHECKS`` in a pack's or module's pack.py) says
        does not hold of ``record`` (the record as it would be once moved, by its field names and as stored), in
        words; [] when it holds. It is given ``hub`` (to read what the practice has on file: its settings, other
        records), ``today`` and ``record_type`` (its type) when it takes them; it reads, never writes. It fails
        closed: a check that is not loaded (its code waits for review, or nothing brings it) refuses the move."""
        fn = (self.pack.checks if self.pack else {}).get(code)
        if fn is None:
            why = self.code_not_running("type", rt.id) if self.pack else None
            return [f"it cannot be checked now ({code}): the code that checks it is not running"
                    + (f" ({why})" if why else "")]
        problems = fn(record, **packmod.taken(fn, hub=self, today=today, record_type=rt, before=before)) or []
        if isinstance(problems, str):
            problems = [problems]
        return [p if isinstance(p, schema.Sentence) else str(p) for p in problems if p]

    def code_move_writes(self, rt, t: dict, ref: str, rec: dict) -> dict:
        """What a move that names code (``writes = "<id>"``: ``WRITES`` in a pack's or module's pack.py) writes besides
        the fields it asks for: ``{field name: value}``, worked out from ``rec`` (the record as it would be once
        moved, by its field names and as stored). It is given ``hub``, ``ref``, ``today`` and ``record_type`` when it
        takes them, and reads, never writes. A field it names must be one of the type's, and not the state. It fails
        closed: code that is not loaded refuses the move."""
        code = t.get("writes")
        if not code:
            return {}
        fn = (self.pack.writes if self.pack else {}).get(code)
        if fn is None:
            why = self.code_not_running("type", rt.id) if self.pack else None
            raise Invalid(f"it cannot be moved now ({code}): the code that works out what it writes is not running"
                          + (f" ({why})" if why else ""))
        today = self.engine.now().date().isoformat()
        said = fn({**schema._named_values(rt, rec), **rec},
                  **packmod.taken(fn, hub=self, ref=ref, today=today, record_type=rt)) or {}
        out = {}
        for n, v in said.items():
            f = rt.field(n)
            if f is None or f["path"] == rt.lifecycle["path"]:
                raise Invalid(f"{code} writes {n!r}, which is not a field of {schema.with_article(schema.mid_sentence(rt.label))} "
                              f"that a move may write")
            out[n] = v
        return out

    def _parts_for_check(self, ref: str, pid: str) -> list[dict]:
        """A record's parts of type ``pid`` as a move's check reads them: each ``{record, signed}``, ``signed``
        the meanings of its signatures that cover it as it is now."""
        prt = self.record_type(pid)
        if prt is None or not prt.part_of:
            return []
        out = []
        for r in self._part_records(ref, prt):
            sigs = self._signatures_of(f"{r['resourceType']}/{r['id']}", r)
            out.append({"record": {**schema._named_values(prt, r), **r},
                        "signed": sorted({s["meaning"] for s in sigs if s["current"] and s["valid"] and s["meaning"]})})
        return out

    def _linked_for_check(self, ref: str, tid: str, fname: str, limit: int | None = None) -> list[dict]:
        """The records of type ``tid`` (its family) whose reference field ``fname`` names ``ref`` (one reference, or
        an item of a list), as a move's check reads them: each ``{record, signed}``, as a part is. ``limit``: it
        stops reading after one more than that many, so a caller can tell there are more."""
        lrt = self.record_type(tid)
        f = lrt.field(fname) if lrt else None
        if f is None or f["type"] != "reference":
            return []
        out, seen = [], set()
        for x in self.db.links.find({"to_ref": ref, "rel": f["rel"], "from_ref": self.family_rx(tid)},
                                    fields=["from_ref"]):
            if x["from_ref"] in seen:
                continue
            seen.add(x["from_ref"])
            r = self.records.read(*x["from_ref"].split("/", 1))
            if not r or ref not in {schema.ref_of(v) for v in schema.get(r, f["path"])}:
                continue
            if limit is not None and len(out) > limit:
                break
            rrt = self.record_type(r["resourceType"]) or lrt
            sigs = self._signatures_of(x["from_ref"], r)
            out.append({"record": {**schema._named_values(rrt, r), **r},
                        "signed": sorted({s["meaning"] for s in sigs if s["current"] and s["valid"] and s["meaning"]})})
        return out

    def _move_signed(self, rt, t: dict, signature: int | None) -> None:
        """A transition with ``sign`` is made only by a person's signature with that meaning (``move_record`` with
        one, or a ``[[signature]]`` that ``moves_to`` there): never by an agent, a workflow or a plain edit."""
        if not t.get("sign"):
            return
        ev = self.db.events.find_one({"_id": signature}) if signature is not None else None
        sg = ((ev or {}).get("data") or {}).get("signed") or {}
        if not ev or not ev.get("signature") or ev.get("actor_kind") != "person" or sg.get("meaning") != t["sign"]:
            raise Denied(f"moving {schema.a_an(schema.mid_sentence(rt.label))} to {rt.state_label(t['to']).lower()} is signed "
                         f"{t['sign']!r} by the person who moves it")

    # ------------------------------------------------------------------ signatures on any record
    def _own_digest(self, rec: dict, *, state: bool = False, notes: bool = False) -> str:
        """The record's own contents, without its housekeeping (meta) or, unless ``state``, where it is in its
        lifecycle, so the move a signature makes (approved, closed) does not leave it covering nothing; nor, unless
        ``state`` or ``notes``, a workflow's notes on it (``note = true``: what another record's work traces on it, a
        note column left out of each row), which are not what it says. A record another one pins is hashed whole
        (``state``): its moves and notes are changes the pinning record's signature did not see."""
        from .track import canonical
        rt = self.record_type_for_reading(rec.get("resourceType", "")) if rec.get("resourceType") else None
        if rt:
            rec = schema.exact(rt, rec)  # 12.3 and 12.30 are the same value of a field kept at two places
        if rt and rt.lifecycle and not state:
            rec = schema.put(rec, rt.lifecycle["path"], None)
        if rt and not (state or notes):
            rec = schema.unnoted(rt, rec)
        return hashlib.sha256(canonical(self._first_named({k: v for k, v in rec.items() if k != "meta"})).encode()).hexdigest()

    def _record_digest(self, rec: dict, *, notes: bool = False) -> str:
        """What a signature covers: the record's own contents (its notes aside, unless ``notes``: how a signature
        given before its type marked them was hashed), and, for a type that pins records (``pin = true``) or
        covers its parts (``covers``), what each of those says now: a change to a pinned record (a move included) or
        a covered part leaves the signature not current. A record that pins and covers nothing is covered by its own
        digest."""
        from .track import canonical
        own = self._own_digest(rec, notes=notes)
        rt = self.record_type_for_reading(rec.get("resourceType", "")) if rec.get("resourceType") else None
        if not rt or not (schema.pins(rt) or rt.covers):
            return own
        pins = {}
        for f in schema.pins(rt):
            for ref in self._pin_refs(f, rec):
                there = self.records.read(*ref.split("/", 1))
                pins[ref] = self._own_digest(there, state=True) if there else None
        parts = {}
        for t in rt.covers:
            prt = self.record_type_for_reading(t)
            if prt and rec.get("id"):
                for p in self._part_records(f"{rec['resourceType']}/{rec['id']}", prt):
                    parts[f"{p['resourceType']}/{p['id']}"] = self._own_digest(p, notes=notes)
        if not pins and not parts:
            return own
        return hashlib.sha256(canonical(self._first_named({"own": own, "pins": pins, "parts": parts})).encode()).hexdigest()

    # ------------------------------------------------------------------ what a record pins, reverses and closes
    @staticmethod
    def _pin_items(f: dict, rec: dict | None) -> list:
        v = schema.first(rec, f["path"]) if rec else None
        return [] if v is None else list(v) if f.get("list") and isinstance(v, list) else [v]

    def _pin_refs(self, f: dict, rec: dict | None) -> list[str]:
        return [r for r in (schema.ref_of(x) for x in self._pin_items(f, rec)) if r]

    def _pinned(self, rt, before: dict | None, after: dict, repin: dict | None = None) -> dict:
        """A pinned reference (``pin = true``) keeps the version and hash of the record it points at as it was when
        the reference was given: ``{reference, version, sha256}``. One kept from before keeps its pin, whatever the
        write says; a new one is pinned now; only ``repin`` moves a pin on. Nobody writes a pin by hand."""
        for f in schema.pins(rt):
            items = self._pin_items(f, after)
            if not items:
                continue
            had = {schema.ref_of(x): x for x in self._pin_items(f, before) if isinstance(x, dict) and "version" in x}
            move = (repin or {}).get(f["name"], ()) if repin is not None else ()
            out = []
            for x in items:
                ref = schema.ref_of(x)
                if not ref:
                    out.append(x)
                    continue
                if ref in had and not (f["name"] in (repin or {}) and (move is None or ref in move)):
                    out.append(had[ref])
                    continue
                there = self.records.read(*ref.split("/", 1)) if schema.REF_TEXT.fullmatch(ref) else None
                pin = {"reference": ref, "version": self.record_version(ref) if there else 0,
                       "sha256": self._own_digest(there, state=True) if there else None}
                if isinstance(x, dict) and x.get("display"):
                    pin["display"] = x["display"]
                out.append(pin)
            after = schema.put(after, f["path"], out if f.get("list") else out[0])
        return after

    def pins_behind(self, rt, rec: dict) -> list[dict]:
        """The records ``rec`` pins that have changed since: {field, reference, version, now}."""
        out = []
        for f in schema.pins(rt):
            for x in self._pin_items(f, rec):
                ref = schema.ref_of(x)
                if not ref or not isinstance(x, dict) or "version" not in x:
                    continue
                now = self.record_version(ref)
                if now != x["version"]:
                    out.append({"field": f["name"], "reference": ref, "version": x["version"], "now": now})
        return out

    def refuse_pins_behind(self, rt, rec: dict, member: dict | None = None) -> None:
        """A signature covers the records a record pins as they are now: while one has changed since it was pinned,
        nothing is signed (by ``sign_record`` or a signed move) until the pin is moved on. Each version is named as
        ``member`` knows it (``version_words``)."""
        for b in self.pins_behind(rt, rec):
            word, was = self.version_words(member, b["reference"], b["version"])
            now = self.version_words(member, b["reference"])
            raise Invalid(f"{rt.label} pins {self.key_of(b['reference']) or b['reference']} at {word} {was}; "
                          + (f"it is at {now[0]} {now[1]}" if now != (word, was) else "it has changed since")
                          + ": update the pin, then sign")

    def version_words(self, member: dict | None, ref: str, version: int | None = None) -> tuple[str, str]:
        """How a version of a record (None: the one now) is named to ``member``, as (word, value): by the field its
        type numbers its versions by (``version``: a document's revision), as that version held it, ("revision",
        "4"); else, or where they may not read that field, by the hub's own count of the record's writes ("version",
        "3"), which is what a pin keeps."""
        n = self.record_version(ref) if version is None else version
        rtype, rid = ref.split("/", 1)
        rt = self.record_type_for_reading(rtype)
        f = next((x for x in rt.fields if x["path"] == rt.version), None) if rt is not None and rt.version else None
        if f is not None and member is not None and self.may_read(member, rtype) and visibility.may_field(self, member, f):
            row = self.db.record_versions.find_one({"type": rtype, "id": rid, "version": n})
            v = schema.first(row["data"], f["path"]) if row else None
            if v not in (None, "") and not isinstance(v, (bool, dict, list)):
                return (f["label"] if f["label"][:2].isupper() else f["label"].lower()), str(v)
        return "version", str(n)

    def repin(self, member: dict, ref: str, field: str, target: str | None = None, *, cause: int | None = None,
              run_id: str | None = None) -> dict:
        """Move a pin (or every pin in the field) on to the version of its record now: "Use version M". It is a
        change to the record like any other, by someone who may write it, and it leaves earlier signatures on it not
        current."""
        rt = self._type(ref.split("/", 1)[0])
        f = rt.field(field)
        if not f or not f.get("pin"):
            raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} has no pinned reference {field!r}")
        rec = self.records.read(*ref.split("/", 1))
        if not rec:
            raise NotFound(f"there is no {ref}")
        if target is not None and target not in self._pin_refs(f, rec):
            raise Invalid(f"{ref}'s {f['label'].lower()} does not point at {target}")
        return self.update_record(member, ref, {}, cause=cause, run_id=run_id,
                                  _repin={f["name"]: None if target is None else [target]})

    def _sealed_write(self, rt, old, new, before: dict, after: dict) -> bool:
        """A record in a sealed state (``schema.sealed``) is changed by no one. A write that changes nothing is
        dropped (True: nothing to write). One that closes a period (``[closing]``) is let through only as its signed
        move out, writing nothing but what that move asks; the move's own check demands the signature."""
        bare = lambda r: {k: v for k, v in r.items() if k != "meta"}
        if bare(before) == bare(after):
            return True
        label = schema.mid_sentence(rt.label)
        if rt.is_final(old):
            raise Invalid(f"{schema.a_an(label)} that is {rt.state_label(old).lower()} is final: nothing changes it"
                          + (f"; make {schema.a_an(label)} that reverses it" if rt.reverses else ""))
        t = rt.transition(old, new) if old != new else None
        asked = [rt.field(n)["path"] for n in (t or {}).get("asks", []) if rt.field(n)]

        def strip(r):
            for path in (rt.lifecycle["path"], *asked):
                r = schema.put(r, path, None)
            return bare(r)
        if t is None or not t.get("sign") or strip(before) != strip(after):
            raise Invalid(f"{schema.a_an(label)} that is {rt.state_label(old).lower()} closes a period: nothing changes it "
                          f"until a signed move reopens it")
        return False

    def _check_reversal(self, rt, before: dict | None, after: dict) -> None:
        """``reverses``: a record reverses one other record of its type, one that is final, that no other record
        reverses already; it says so when it is made, and that never changes."""
        r = rt.reverses
        if not r:
            return
        was = schema.ref_of(schema.first(before, r["path"])) if before else None
        now = schema.ref_of(schema.first(after, r["path"]))
        label = schema.mid_sentence(rt.label)
        if before is not None:
            if was != now:
                raise Invalid(f"which {label} {schema.a_an(label)} reverses is said when it is made, and never changes")
            return
        if not now:
            return
        me = f"{after.get('resourceType') or rt.id}/{after['id']}" if after.get("id") else None
        if now == me:
            raise Invalid(f"{schema.a_an(label)} does not reverse itself")
        ttype, tid = now.split("/", 1)
        root = self.root_of(rt)  # the type that says what it reverses; its family reverses one another
        target = self.records.read(ttype, tid) if self.is_a(ttype, root) else None
        if not target:
            raise Invalid(f"{schema.a_an(label)} reverses another {label}; there is no {now}")
        st = schema.first(target, rt.lifecycle["path"])
        if not rt.is_final(st):
            raise Invalid(f"{self.key_of(now) or now} is {rt.state_label(st).lower()}: {schema.a_an(label)} reverses one that "
                          f"is final; change this one instead")
        f = rt.field(r["field"])
        other = self.db.links.find_one({"to_ref": now, "rel": f["rel"], "from_ref": self.family_rx(root)})
        if other and other["from_ref"] != me:
            raise Invalid(f"{self.key_of(now) or now} is reversed already, by {self.key_of(other['from_ref']) or other['from_ref']}")

    def _part_records(self, ref: str, prt, exact: bool = False) -> list[dict]:
        """The records of part type ``prt`` (or a type under it; ``exact``: of it alone, as a record's page lists
        each part type) that are part of ``ref`` (read for the hub, whoever asks)."""
        f = prt.field(prt.part_of["field"])
        rows = self.db.links.find({"to_ref": ref, "rel": f["rel"] if f else prt.part_of["field"],
                                   "from_ref": {"$regex": f"^{re.escape(prt.id)}/"} if exact
                                   else self.family_rx(prt.id)})
        return [r for r in (self.records.read(*x["from_ref"].split("/", 1)) for x in rows)
                if r and schema.ref_of(schema.first(r, prt.part_of["path"])) == ref]

    def _check_part_lock(self, rt, before: dict | None, after: dict, member: dict, run_id: str | None) -> None:
        """A part that its record covers (``covers``) is not added or changed while that record is locked, unless by
        its workflow, and by no one while it is final or closes a period."""
        if not rt.part_of:
            return
        if before is not None and {k: v for k, v in before.items() if k != "meta"} == \
                {k: v for k, v in after.items() if k != "meta"}:
            return
        owner = schema.ref_of(schema.first(after, rt.part_of["path"]))
        ort = self.record_type(owner.split("/", 1)[0]) if owner else None
        if not ort or not any(rt.is_a(c) for c in ort.covers) or not ort.lifecycle:
            return
        rec = self.records.read(*owner.split("/", 1))
        st = schema.first(rec, ort.lifecycle["path"]) if rec else None
        if schema.sealed(ort, st) or (st in ort.lifecycle.get("locked", []) and not self._by_workflow(member, run_id)):
            raise Invalid(f"{self.key_of(owner) or owner} is {ort.state_label(st).lower()}: its {rt.plural.lower()} "
                          f"are not added or changed while it is")

    def closed_through(self, rt, rec: dict) -> str | None:
        """The last date closed for ``rec`` (``[period]``): the latest ``through`` of the records that close its
        period, while they are in a state that closes it, within its scope. None: no period of it is closed."""
        p = rt.period
        crt = self.record_type(p["closed_by"]) if p else None
        if not crt or not crt.closing:
            return None
        c = crt.closing
        if p["scope"]:
            scope = schema.ref_of(schema.first(rec, p["scope_path"]))
            if not scope:
                return None
            f = crt.field(c["scope"])
            rows = self.db.links.find({"to_ref": scope, "rel": f["rel"], "from_ref": self.family_rx(crt.id)})
            closes = [r for r in (self.records.read(*x["from_ref"].split("/", 1)) for x in rows)
                      if r and schema.ref_of(schema.first(r, c["scope_path"])) == scope]
        else:
            closes = self.records.search(self.family(crt.id), limit=None)
        dates = [str(schema.first(r, c["path"]))[:10] for r in closes
                 if schema.first(r, crt.lifecycle["path"]) in c["states"] and schema.first(r, c["path"])]
        return max(dates) if dates else None

    def _check_period(self, rt, before: dict | None, after: dict) -> None:
        """Nothing dated on or before the last date closed (``[period]``) is written, moved out of it or into it, by
        anyone: a person, a workflow, a signature, an upgrade. A write that changes nothing writes nothing new."""
        p = rt.period
        if not p:
            return
        if before is not None and {k: v for k, v in before.items() if k != "meta"} == \
                {k: v for k, v in after.items() if k != "meta"}:
            return
        for r in (after, before):
            d = schema.first(r, p["path"]) if r else None
            through = self.closed_through(rt, r) if d else None
            if through and str(d)[:10] <= through:
                raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} dated {str(d)[:10]} is in a closed period (closed through "
                              f"{through}): nothing in it is written until the period is reopened")

    def record_version(self, ref: str) -> int:
        rtype, rid = ref.split("/", 1)
        return self.db.record_versions.max("version", {"type": rtype, "id": rid}) or 0

    def record_digest(self, member: dict, ref: str) -> str:
        """The hash a signature on this record would cover, as this member reads it: a signing page or API client
        shows the record, then signs with ``seen`` set to this, so a change in between refuses the signature."""
        return self._record_digest(self.read_record(member, ref, raw=True))

    def sign_record(self, member: dict, ref: str, meaning: str, comment: str = "", *, seen: str | None = None) -> dict:
        """A person's electronic signature on a record: bound to its current version and the hash of its contents,
        so a later change shows the signature no longer covers what the record says. Agents never sign.

        A record type that lists ``[[signature]]`` meanings allows only those, by those roles, in those states; one
        that lists none lets anyone who may write the record sign with a meaning of their own. A signature with
        ``moves_to`` moves the record through its lifecycle, as the signer. ``seen`` is the ``record_digest`` of what
        the signer was shown; the pages and the API always pass it."""
        if member.get("kind") != "person":
            raise Denied("only a person signs: agents never sign")
        if member.get("status") != "active":
            raise Denied("an inactive member cannot sign")
        rtype, rid = ref.split("/", 1)
        rt = self._type(rtype)
        rec = self.read_record(member, ref)
        meaning = (meaning or "").strip()
        if not meaning:
            raise Invalid("say what your signature means")
        kind = rt.signature(meaning)
        if rt.signatures:
            if not kind:
                raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} is signed as one of: "
                              + ", ".join(repr(g["meaning"]) for g in rt.signatures))
            if kind["roles"] and not set(kind["roles"]) & set(member["roles"]):
                self.track.append(member, "access.denied", ref, data={"what": f"sign {meaning}"})
                raise Denied(f"signing {meaning!r} needs the {self.role_name(kind['roles'])}")
            if kind["states"] and rt.lifecycle:
                st = schema.first(rec, rt.lifecycle["path"])
                if st not in kind["states"]:
                    raise Invalid(f"{schema.a_an(schema.mid_sentence(rt.label))} is signed {meaning!r} only while it is "
                                  f"{' or '.join(kind['states'])} (it is {st!r})")
            why = self.not_by_refusal(kind.get("not_by"), member, ref, self.records.read(rtype, rid))
            if why:
                self.track.append(member, "access.denied", ref, data={"what": f"sign {meaning}", "why": why})
                raise Denied(f"signing {meaning!r}: {why}")
        else:
            self.require(member, "writer", f"data_class:{rt.data_class}", f"sign {self.records_words(rtype)}")
        if any(s["by"] == member["id"] and s["meaning"] == meaning and s["current"]
               for s in self.signatures(member, ref)):
            raise Invalid(f"you have already signed this version as {meaning!r}")
        self.refuse_pins_behind(rt, self.records.read(rtype, rid) or {}, member)
        moves = bool(kind and kind.get("moves_to") and rt.lifecycle)
        with self.db:  # read, check and write as one step, so a change in between cannot slip under the signature
            rec = self.read_record(member, ref, raw=True)
            rt = self.type_for(rt, rec)
            if seen is not None and seen != self._record_digest(rec):
                raise Invalid("the record changed since you read it: read it again, then sign what it says now")
            if moves:
                running = self.engine.runs(record=ref, status="running", limit=1)
                if running:
                    raise Invalid(f"this {schema.mid_sentence(rt.label)} is in the work {running[0]['title']!r}: its decisions are "
                                  f"made there, and a signature here does not move it on")
                signed_rec = schema.put(rec, rt.lifecycle["path"], kind["moves_to"])
                t = rt.transition(schema.first(rec, rt.lifecycle["path"]), kind["moves_to"])
            else:
                signed_rec, t = rec, None
            at = self.engine.instant()
            version = self.record_version(ref) + (1 if moves else 0)
            # what the record says once the signature has taken effect: moved, with what its move stamps
            digest = self._record_digest(self.stamped(rt, t, signed_rec, member, at) if t else signed_rec)
            seq = self.track.append(member, "record.signed", ref, data={"comment": comment},
                                    signed={"record": ref, "version": version, "record_sha256": digest,
                                            "meaning": meaning})
            if moves:
                self.update_record(member, ref, signed_rec, cause=seq,
                                   _signature=seq, _stamp_at=at)
            # workflows listening for record.signed:<Type> hear of it (a reader's signature completes their training)
            self.engine.on_record("signed", rt, self.records.read(rtype, rid) or rec, None, member, seq,
                                  event={"meaning": meaning, "by": member["id"], "seq": seq, "version": version})
        return {"event": seq, "version": version, "record_sha256": digest}

    def attest(self, actor: dict, ref: str, run: dict, step_id: str) -> int:
        """Record that ``ref``, as filed now, is what a signing gate earlier in the run signed: the physician signed
        the draft, and this is the note filed from it. The signature stays the signer's own event; this links it.
        An agent's decision is not a signature: it counts here only when a person signed their approval of it."""
        got = (run.get("ctx") or {}).get(step_id) or {}
        sig = got.get("signature") or got.get("event")
        ev = self.db.events.find_one({"_id": sig, "action": {"$in": ["gate.decided", "hold.decided"]},
                                      "run_id": run["id"]}) if sig else None
        if not ev or not ev["signature"]:
            raise Invalid(f"attest: the step {step_id} is not a signed decision in this run")
        rec = self.records.read(*ref.split("/", 1))
        rt_, rid_ = ref.split("/", 1)
        ver = {"v": self.db.record_versions.max("version", {"type": rt_, "id": rid_})}
        return self.track.append(actor, "record.attested", ref, run_id=run["id"], cause=ev["seq"],
                                 data={"gate_event": ev["seq"], "step": step_id,
                                       "record_sha256": self._record_digest(rec), "version": ver["v"] or 1})

    def signatures(self, member: dict, ref: str) -> list[dict]:
        """Every signature on a record, newest first, each marked current if it covers what the record says now."""
        return self._signatures_of(ref, self.read_record(member, ref, raw=True))

    def _signatures_of(self, ref: str, rec: dict) -> list[dict]:
        """``signatures`` for the hub, whoever asks: the record is read already."""
        rtype, rid = ref.split("/", 1)
        now = self._record_digest(rec)
        rt = self.record_type_for_reading(rtype)
        # a signature given before its type marked its notes was hashed with them: it covers the record while
        # nothing at all has changed
        was = self._record_digest(rec, notes=True) if rt and schema.notes(rt) else now
        out = []
        named = self.refs_of(ref)  # the refs it had before a module renamed its type
        rows = self.db.events.find({"$or": [{"action": "record.signed", "subject": {"$in": named}},
                                            {"action": {"$in": ["gate.decided", "hold.decided"]},
                                             "data.signed.record": {"$in": named}}]},
                                   sort=[("seq", DESC)])
        for e in rows:
            d = e["data"]
            sg = d.get("signed", {})
            if sg.get("record") not in named or not e.get("signature"):  # an agent's attested decision is not a signature
                continue
            who = self.db.members.get(e["actor"])
            if not who or who.get("kind") != "person":
                continue
            gate = e["action"] in ("gate.decided", "hold.decided")
            current = bool(sg.get("record_sha256")) and sg.get("record_sha256") in (now, was)
            if gate and not current and sg.get("record_sha256") and sg.get("version"):
                # A decision's own run carries it out (publishes, dates it): it covers the record as that run left
                # it, whatever moved it or noted on it since.
                current = self._covered_since(rec, sg["version"], sg.get("run"), sg["record_sha256"])
            out.append({"seq": e["seq"], "at": e["at"], "by": e["actor"], "name": who["name"] if who else e["actor"],
                        "meaning": sg.get("meaning"), "version": sg.get("version"), "comment": _signed_comment(d),
                        "outcome": (sg.get("decision") or sg.get("outcome")) if gate else None,
                        "run": sg.get("run") if gate else None, "step": d.get("step") if gate else None,
                        "current": current,
                        "valid": self.track.verify_signature({**e, "data": d})})
        for a in self.db.events.find({"action": "record.attested", "subject": {"$in": named}}, sort=[("seq", DESC)]):
            d = a["data"]
            g = self.db.events.get(d.get("gate_event"))
            if not g or g["run_id"] != a["run_id"]:
                continue
            gd = g["data"]
            sg = gd.get("signed", {})
            who = self.db.members.get(g["actor"])
            current = d.get("record_sha256") in (now, was)
            if not current:  # changed since filing: covered while every change was the signing run's or covered nothing
                current = self._covered_since(rec, d.get("version", 1), a["run_id"], d.get("record_sha256"))
            out.append({"seq": g["seq"], "at": g["at"], "by": g["actor"], "name": who["name"] if who else g["actor"],
                        "meaning": sg.get("meaning"), "version": d.get("version"), "comment": _signed_comment(gd),
                        "outcome": sg.get("outcome"), "run": a["run_id"], "step": gd.get("step"), "current": current,
                        "attested": a["seq"], "valid": self.track.verify_signature({**g, "data": gd})})
        out.sort(key=lambda x: x["seq"], reverse=True)
        return out

    def _covered_since(self, rec: dict, version: int, run: str | None, signed: str) -> bool:
        """Whether a decision signed on ``version`` in ``run`` (hashed ``signed``) still covers the record ``rec``
        now. Its own run carries it out (numbers, publishes, dates it): the versions that run wrote one after another
        right after the signature are the decision's. Once anything else wrote, the decision covers the record while
        what a signature covers (``_own_digest``: not where it is in its lifecycle, not a workflow's notes on it, as
        another record's work traces itself on an approved one) is as that run left it, and what it pins and the
        parts it covers are as they were signed. It compares content, as a plain signature does: a change later
        changed back reads as covered. Two versions are read whole at most (the run's last and, for a type that
        pins or covers, the signed one), however many came after."""
        rtype, rid = rec["resourceType"], rec["id"]
        later = self.db.record_versions.find({"type": rtype, "id": rid, "version": {"$gt": version}},
                                             sort=[("version", ASC)], fields=["version", "run_id"])
        if not later or not run:
            return False
        last = version  # the last of the run's own versions right after the signature
        for v in later:
            if v["run_id"] != run:
                break
            last = v["version"]
        else:
            return True  # every change since was its run carrying it out

        def whole(n: int) -> dict | None:
            row = self.db.record_versions.find_one({"type": rtype, "id": rid, "version": n}, fields=["data"])
            return row["data"] if row else None
        carried = whole(last)
        if not carried or self._own_digest(carried) != self._own_digest(rec):
            return False
        rt = self.record_type_for_reading(rtype)
        if not rt or not (schema.pins(rt) or rt.covers):
            return True
        at = carried if last == version else whole(version)
        return bool(at) and signed in (self._record_digest(at), self._record_digest(at, notes=True))

    def signed_covers(self, member: dict, ref: str, sig: dict) -> str:
        """What a signature (``signatures``) covers, in words, so it stays tied to what was signed: "This version",
        or the version it was given on and what changed after it, as ``member`` may see it ("Signed version 2,
        before T-4 was linked and Amount changed"). A signature covers its version and what its own
        work did after it (a decision carried out, an approved record published); the rest changed after it, a
        workflow's notes on the record (``note = true``) aside."""
        if sig.get("current"):
            return "This version"
        ver = sig.get("version")
        said = f"Signed version {ver}" if ver else "Signed an earlier version"
        rtype, rid = ref.split("/", 1)
        rt = self.record_type(rtype)
        rows = self.db.record_versions.find({"type": rtype, "id": rid, "version": {"$gte": ver}},
                                            sort=[("version", ASC)], fields=["version", "run_id", "data"]) \
            if ver and rt else []
        # what else it covers (``_record_digest``): the records it pins and the parts its type covers
        around = [f["label"] for f in schema.pins(rt)] + [
            (self.record_type(t).label if self.record_type(t) else t) for t in rt.covers] if rt else []
        elsewhere = f"{said}, before what it covers changed ({_and(around)})" if around else said
        if len(rows) < 2 or rows[0]["version"] != ver:
            return elsewhere
        base = rows[0]
        for r in rows[1:]:  # what the signing work went on to do is what the signature decided
            if not sig.get("run") or r.get("run_id") != sig["run"]:
                break
            base = r
        # a workflow's notes on it (a note column in each row too) are not what was signed
        old, new = (schema.unnoted(rt, self.redact(member, r["data"]) or {}) for r in (base, rows[-1]))
        linked, changed, moved = [], [], []
        state = (rt.lifecycle or {}).get("path")
        for f in rt.fields:
            if "*" in f["path"] or f.get("note"):
                continue
            if f["path"] == state:  # its state, by the lifecycle's word for it
                to = schema.first(new, state)
                if to and to != schema.first(old, state):
                    moved.append(f"it moved to {rt.state_label(to)}")
                continue
            a = [x for v in schema.get(old, f["path"]) for x in (v if isinstance(v, list) else [v])
                 if x not in (None, "", [], {})]
            b = [x for v in schema.get(new, f["path"]) for x in (v if isinstance(v, list) else [v])
                 if x not in (None, "", [], {})]
            if a == b:
                continue
            refs = f["type"] == "reference" or any(g["path"] == f["path"] + ".*" and g["type"] == "reference"
                                                   for g in rt.fields)
            was, now = {schema.ref_of(x) for x in a}, {schema.ref_of(x) for x in b}
            added = sorted(r for r in now - was if r and "/" in r)
            keys = [self.key_of(r) if self.record_type(r.split("/")[0]) and self.may_read(member, r.split("/")[0])
                    else None for r in added]
            if refs and added and all(keys) and was <= now and len(keys) <= 3:  # a record linked, by its key
                linked.append(f"{_and(keys)} {'was' if len(keys) == 1 else 'were'} linked")
            else:
                changed.append(f["label"])
        if changed:
            more = len(changed) - 3
            linked.append((_and(changed) if more <= 0 else f"{', '.join(changed[:3])} and {more} more")
                          + " changed")
        linked += moved
        return f"{said}, before {_and(linked)}" if linked else elsewhere if around else f"{said}, before a later change"

    def file_of(self, member: dict, subject: str) -> dict:
        """Every record about a subject the member may read, grouped by data class; what they may not read is
        counted, not shown. What a restriction withholds from them is there as a stub that says so (``withheld``
        counts them): the file is never shown as if it were complete."""
        out, hidden, withheld = {}, 0, 0
        self.note_view(member, subject, how="whole file")
        # what is out of the member's reach under scopes is left out in the query: never shown, never counted
        for rec in self.records.search(subject=subject, limit=None, **self._reach_arg(member, None)):
            if rec.get("resourceType") == subject.split("/")[0] and f"{rec['resourceType']}/{rec['id']}" == subject:
                continue
            rt = self.record_type(rec["resourceType"])
            if rt is None:
                continue
            dc = rt.data_class
            if self.can(member, "reader", f"data_class:{dc}"):
                shown = self.redact(member, rec)
                gone = visibility.withheld(shown)
                if gone and gone.get("scope"):
                    continue  # out of reach (the query leaves these out already): not listed, not counted
                out.setdefault(dc, []).append(shown)
                if gone and gone.get("whole"):
                    withheld += 1
                    continue
                self.note_view(member, f"{rec['resourceType']}/{rec['id']}", how=f"whole file of {subject}")
            else:
                hidden += 1
        rest = self.withheld(member, subject)
        return {"classes": out, "hidden": hidden, "withheld": withheld,
                **({"withheld_note": rest["note"]} if rest and not rest["allowed"] and not rest["override"] else {})}

    # ------------------------------------------------------------------ workflows and change control
    def workflow(self, wid: str, version: int | None = None) -> tuple[wfmod.Workflow, dict]:
        if version == 0:
            # the homes of the hub's own notices (an event no workflow took, an emergency access, a member's account,
            # a change waiting for approval, a mention): written by the hub (``workflows.acts_only_source``), never
            # proposed
            from .credentials import ACCOUNT_SOURCE, ACCOUNT_WORKFLOW
            from .engine import UNHANDLED_SOURCE, UNHANDLED_WORKFLOW
            from .following import FOLLOW_SOURCE, FOLLOW_WORKFLOW
            from .mentions import MENTION_SOURCE, MENTION_WORKFLOW
            from .restrictions import OVERRIDE_SOURCE, OVERRIDE_WORKFLOW
            homes = {UNHANDLED_WORKFLOW: UNHANDLED_SOURCE, OVERRIDE_WORKFLOW: OVERRIDE_SOURCE,
                     ACCOUNT_WORKFLOW: ACCOUNT_SOURCE, APPROVAL_WORKFLOW: APPROVAL_SOURCE, MENTION_WORKFLOW: MENTION_SOURCE,
                     FOLLOW_WORKFLOW: FOLLOW_SOURCE}
            if wid in homes:
                return wfmod.parse(homes[wid]), {
                    "workflow_id": wid, "version": 0, "status": "active", "source": homes[wid], "author": "hub",
                    "note": "", "module": "", "approved_by": None, "approved_at": None}
        if version is None:
            row = self._row_once(("workflow", wid), lambda: self.db.workflow_versions.find_one(
                {"workflow_id": wid, "status": "active"}))
        else:
            row = self._row_once(("workflow", wid, version), lambda: self.db.workflow_versions.get(f"{wid}@{version}"))
        if not row:
            raise NotFound(f"there is no workflow {wid!r}" + (f" version {version}" if version else ""))
        if row["status"] in ("active", "retired"):
            self._require_sealed("workflow", row)
        try:
            return self._parsed_workflow(row["source"]), row
        except wfmod.DefinitionError as exc:
            # every version is read by today's rules: one a newer rule refuses is said so, in words, wherever it is
            # asked for (a page, a run of it), and ``workflows`` leaves it out
            raise Unreadable(f"version {row['version']} of the {wid} workflow does not pass today's rules, so it is "
                             f"not read: approve a version that does", exc.problems) from None

    def _parsed_workflow(self, source: str):
        """A workflow's text read by today's rules: each text once (``_defs``), as ``workflows`` reads them."""
        key = ("parsed workflow", hashlib.sha256(source.encode()).hexdigest())
        if key not in self._defs:
            self._defs[key] = wfmod.parse(source)
        return self._defs[key]

    def workflows(self) -> list[dict]:
        """Each workflow in force: ``{workflow, row, proposed}`` (how many versions of it are proposed). This runs on
        every record write (which workflows listen): each version is parsed once, by its text, and the proposed are
        counted in one read."""
        rows = self.db.workflow_versions.find({"status": "active"}, sort=[("workflow_id", ASC)])
        pending: dict[str, int] = {}
        for p in self.db.workflow_versions.find({"status": "proposed"}, fields=["workflow_id"]):
            pending[p["workflow_id"]] = pending.get(p["workflow_id"], 0) + 1
        out = []
        for r in rows:
            try:
                self._require_sealed("workflow", r)
            except Invalid:
                continue  # shown nowhere and started by nobody until restored; 'verify' names it
            key = ("workflow", r["_id"], hashlib.sha256(r["source"].encode()).hexdigest())
            if key not in self._defs:
                try:
                    self._defs[key] = wfmod.parse(r["source"])
                except wfmod.DefinitionError as exc:
                    self._defs[key] = exc
            wf = self._defs[key]
            if isinstance(wf, wfmod.DefinitionError):  # one unreadable version must not take every page down with it
                logging.getLogger(__name__).warning("workflow %s@%s is not readable: %s", r["workflow_id"],
                                                    r.get("version"), "; ".join(wf.problems))
                continue
            out.append({"workflow": wf, "row": r, "proposed": pending.get(r["workflow_id"], 0)})
        return out

    def versions(self, wid: str) -> list[dict]:
        return self.db.workflow_versions.find({"workflow_id": wid}, sort=[("version", DESC)])

    # Workflows and blocks share one change control: anyone with standing proposes, a different person who is a policy
    # owner approves, and the approval is signed with the source's hash. Runs use what was active when they started.
    KINDS = {"workflow": ("workflow_versions", "workflow_id"), "block": ("block_versions", "block_id"),
             "type": ("type_versions", "type_id"), "view": ("view_versions", "view_id"),
             "skill": ("skill_versions", "skill_id")}

    SEALS = ("approved", "installed", "extended", "unextended", "upgraded", "overridden")

    def sealed_sha(self, kind: str, did: str, version: int) -> str | None:
        """The source hash the track recorded when this version was approved, installed or extended: the last such
        event for it that this hub wrote and sealed. An event written into the database without the hub's secret
        (a forged approval) is ignored. A row whose source does not hash to this was changed outside change control."""
        for e in self.track.trusted({"subject": f"{kind}:{did}", "action": {"$in": [f"{kind}.{a}" for a in self.SEALS]},
                                     "data.version": version}, sort=[("seq", DESC)]):
            d = e["data"] or {}
            if d.get("version") == version and d.get("source_sha256"):
                return d["source_sha256"]
        return None

    def sealed_active(self, kind: str, did: str) -> int | None:
        """The version the track says is in force: the newest sealed approval, installation or extension, unless a
        sealed retirement came after it. A row marked active in the database that the track does not put in force
        was switched on outside change control."""
        acts = [f"{kind}.{a}" for a in self.SEALS] + [f"{kind}.retired"]
        for e in self.track.trusted({"subject": f"{kind}:{did}", "action": {"$in": acts}}, sort=[("seq", DESC)]):
            if e["action"] == f"{kind}.retired":
                return None
            v = (e["data"] or {}).get("version")
            if v is not None:
                return v
        return None

    def _require_sealed(self, kind: str, row: dict) -> None:
        """Fail closed: a definition runs only as it was approved, and only the version the track put in force."""
        did = row[self.KINDS[kind][1]]
        digest = hashlib.sha256(row["source"].encode()).hexdigest()
        key = (kind, did, row["version"], row.get("status"), digest)
        if key in self._sealed_ok:
            return
        if self.sealed_sha(kind, did, row["version"]) != digest:
            raise Invalid(f"the {kind} {did} version {row['version']} is not as it was approved (its text does not "
                          f"match the track): it will not run. Run 'nova verify' and restore it.")
        if row.get("status") == "active" and self.sealed_active(kind, did) != row["version"]:
            raise Invalid(f"the {kind} {did} version {row['version']} is marked active, but the track did not put it "
                          f"in force: it will not run. Run 'nova verify' and restore it.")
        self._sealed_ok.add(key)

    def verify(self, *, full: bool = True) -> dict:
        """The track's chain, seals and signatures, and every definition's text against what the track sealed.

        ``full=False`` (the Track page) checks only the events since the last verify, from its sealed result kept in
        the settings, and adds what it finds to that result; ``nova verify`` checks everything. The result is
        kept, with when it was checked and from which event. The result says how many events this call checked
        (``checked_now``) and, when it built on an earlier check, when that was (``earlier_at``)."""
        from .track import canonical
        last = self.db.get_setting("track_verified") if not full else None
        if last and not hmac_ok(self.track, last):
            last = None  # a result not sealed by this hub is not one to build on
        if last and not last["problems"]:
            newest = self.db.events.find_one({}, sort=[("seq", DESC)], fields=["seq", "hash"])
            if newest and newest["seq"] == last["head"]["seq"] and newest["hash"] == last["head"]["hash"]:
                # nothing since the last check: its sealed result stands, and nothing is recomputed or rewritten
                # (anchors are checked whenever there are new events, and by 'nova verify')
                v = {"ok": True, "events": last["events"], "problems": [], "head": last["head"],
                     "from": last["head"]["seq"], "at": last["at"], "full": False, "checked_now": 0,
                     "earlier_at": last["at"]}
                defs = self.definitions_problems()
                return {**v, "ok": False, "problems": defs} if defs else v
        if last:
            v = self.track.verify(since=last["head"])
            v = {**v, "events": last["events"] + v["events"], "from": last["head"]["seq"],
                 "checked_now": v["events"], "earlier_at": last["at"],
                 "problems": list(last["problems"]) + [p for p in v["problems"] if p not in last["problems"]]}
            v["ok"] = not v["problems"]
        else:
            v = {**self.track.verify(), "from": 0}
            v["checked_now"] = v["events"]
        track_part = {"ok": v["ok"], "events": v["events"], "problems": v["problems"], "head": v["head"],
                      "at": utcnow(), "full": full or not last, "from": v["from"]}
        track_part["mac"] = self.track.seal("verified:" + canonical({k: x for k, x in track_part.items() if k != "mac"}))
        self.db.set_setting("track_verified", track_part)
        v["at"], v["full"] = track_part["at"], track_part["full"]
        defs = self.definitions_problems() + (self.scope_problems() if full else [])
        return {**v, "ok": False, "problems": list(v.get("problems") or []) + defs} if defs else v

    def scope_problems(self) -> list[str]:
        """The records whose scope columns (``scope``, ``scope_members``, ``scope_closed``) say something other than
        the record does: a column the access rules read, and a lie in it would show or hide the wrong records.
        ``LocalRecordStore.give_scopes`` writes them anew."""
        if not hasattr(self.records, "scope_disagreements"):
            return []
        bad = self.records.scope_disagreements()
        return [f"records: {len(bad)} record{'s' if len(bad) != 1 else ''} keep a scope that is not the one their "
                f"record says ({', '.join(bad[:3])}{'...' if len(bad) > 3 else ''}): give_scopes writes them anew"] if bad else []

    def record_restore(self, actor: dict, note: str = "") -> int:
        """After the database was restored from a backup: a policy owner, on the server that holds the secret,
        records in the track that the events after the restored head were lost, and the anchors hold the track from
        here on. Without this, verify keeps reporting the anchored events the restore lost; nothing is dropped
        silently."""
        if actor.get("kind") != "person":
            raise Denied("a restore is recorded by a person")
        self.require(actor, "policy_owner", "practice:main", "record a restore")
        if not self.track.holds_secret():
            raise Denied("this server does not hold the secret that sealed the track: set NOVA_SECRET to it")
        v = self.track.verify()
        other = [p for p in v["problems"] if "was anchored on" not in p]
        if other:
            raise Invalid("the restored track does not verify apart from its anchors, so it is not one to build on: "
                          + "; ".join(other[:5]))
        if v["ok"]:
            raise Invalid("nothing was lost: the track still holds every anchored event")
        lost = self.track.anchored_head()
        try:
            seq = self.track.record_restore(actor, lost, note)
        except ValueError as exc:
            raise Invalid(str(exc)) from None
        self._sealed_ok = set()
        self.db.del_setting("track_verified")
        return seq

    def definitions_problems(self) -> list[str]:
        """Every active or retired definition whose text no longer matches what the track sealed."""
        out = []
        for kind, (table, col) in self.KINDS.items():
            for row in self.db[table].find({"status": {"$in": ["active", "retired"]}}, sort=[(col, ASC), ("version", ASC)]):
                try:
                    self._require_sealed(kind, row)
                except Invalid as exc:
                    out.append(str(exc).split(":")[0] + ": its text does not match the track")
        return out

    def _drafting_agent_barred(self, actor: dict, what: str) -> None:
        """An agent whose profile says it drafts configuration (``drafts_config``) files nothing, whatever route it
        came by: a person files what it drafts, in their own name (nova/config_chat.py)."""
        if actor.get("kind") != "agent":
            return
        row = self.db.members.get(actor.get("id") or "") or {}
        if (row.get("profile") or actor.get("profile") or {}).get("drafts_config"):
            self.db.surviving(lambda: self.track.append(actor, "access.denied", f"member:{actor['id']}", data={
                "relation": "drafts_config", "what": what, "why": "an agent that drafts configuration files nothing"}))
            raise Denied(f"{actor.get('name') or actor['id']} drafts changes and files none: a person files "
                         f"what it drafts, and another policy owner approves it")

    def _propose(self, kind: str, actor: dict, did: str, source: str, note: str, module: str | None = None,
                 extra: dict | None = None) -> dict:
        table, col = self.KINDS[kind]
        self._drafting_agent_barred(actor, f"propose a {kind}")
        with self.db:
            version = (self.db[table].max("version", {col: did}) or 0) + 1
            self.db[table].insert({"_id": f"{did}@{version}", col: did, "version": version, "status": "proposed",
                                   "source": source, "author": actor["id"], "note": note, "created_at": utcnow(),
                                   "approved_by": None, "approved_at": None, "module": module or ""})
            self.track.append(actor, f"{kind}.proposed", f"{kind}:{did}",
                              data={"version": version, "note": note, **(extra or {}), **(PROPOSED_VIA.get() or {})})
        return {f"{kind}_id": did, "version": version}

    def _approvable(self, kind: str, actor: dict, did: str, version: int) -> dict:
        table, col = self.KINDS[kind]
        row = self.db[table].find_one({col: did, "version": version})
        if not row or row["status"] != "proposed":
            raise Invalid("only a proposed version can be approved")
        if actor["kind"] != "person":
            raise Denied(f"a {kind} change is approved by a person, never an agent")
        self.require(actor, "policy_owner", "practice:main", f"approve {kind} changes")
        if row["author"] == actor["id"]:
            raise Denied("whoever proposed a change does not approve it")
        # a second person means someone who could not have written it: not the author's sponsor (who answers for
        # the agent and may hold its credential), nor anyone who issued the author a credential still in use
        author = self.db.members.get(row["author"])
        if author and author["sponsor"] == actor["id"]:
            raise Denied("the sponsor of whoever proposed a change does not approve it: another policy owner does")
        if row["author"] != actor["id"] and self.db.tokens.exists(
                {"member": row["author"], "issued_by": actor["id"], "revoked": 0}):
            raise Denied("you issued a credential to whoever proposed this change, so another policy owner approves "
                         "it (or revoke that credential first)")
        return row

    def _activate(self, kind: str, actor: dict, did: str, version: int, row: dict, meaning: str, extra=None) -> None:
        table, col = self.KINDS[kind]
        digest = hashlib.sha256(row["source"].encode()).hexdigest()
        newer = self.db[table].find_one({col: did, "status": "active", "version": {"$gt": version}})
        if newer:  # approving it would quietly undo what was approved since
            raise Invalid(f"version {newer['version']} was approved after this was proposed: propose the change again "
                          f"from version {newer['version']}")
        self.db[table].update({col: did, "status": "active"}, {"$set": {"status": "retired"}}, many=True)
        n = self.db[table].update({col: did, "version": version, "status": "proposed"},
                                  {"$set": {"status": "active", "approved_by": actor["id"], "approved_at": utcnow()}})
        if n != 1:  # someone else approved, withdrew or declined it a moment ago
            raise Invalid(f"version {version} is no longer proposed")
        self.track.append(actor, f"{kind}.approved", f"{kind}:{did}",
                          data={"version": version, "source_sha256": digest, **(extra or {})},
                          signed={kind: did, "version": version, "meaning": meaning, "source_sha256": digest})

    def _withdraw(self, kind: str, actor: dict, did: str, version: int, reason: str) -> None:
        table, col = self.KINDS[kind]
        with self.db:
            row = self.db[table].find_one({col: did, "version": version})
            if not row or row["status"] != "proposed":
                raise Invalid("only a proposed version can be withdrawn or declined")
            if row["author"] != actor["id"] and not self.is_policy_owner(actor):
                raise Denied("only its author or a policy owner may withdraw a proposal")
            self.db[table].update({col: did, "version": version, "status": "proposed"},
                                  {"$set": {"status": "withdrawn"}})
            self.track.append(actor, f"{kind}.withdrawn", f"{kind}:{did}", data={"version": version, "reason": reason})

    def check_workflow(self, source: str, *, approving: bool = False) -> wfmod.Workflow:
        """Parse a workflow and check it against this practice: the pack's roles, skills and actions, and the blocks
        it uses. Raises DefinitionError with every problem. A text approved before is checked like any other: going
        back to an earlier version is a proposal, by today's rules."""
        problems: list[str] = []
        try:
            wf = wfmod.parse(source, self.pack)
        except wfmod.DefinitionError as exc:
            problems = exc.problems
            try:
                wf = wfmod.parse(source)
            except wfmod.DefinitionError:
                raise exc from None
        problems += [p for p in self._block_problems(wf, approving=approving) if p not in problems]
        problems += [p for p in self._state_problems(wf) if p not in problems]
        problems += [p for p in self._link_problems(wf) if p not in problems]
        problems += [p for p in self._same_input_problems(wf) if p not in problems]
        problems += [p for p in self._linked_each_problems(wf) if p not in problems]
        # an agent that reads outside words writes a draft, and the workflow leads it to a person first
        problems += [p for p in web_access.problems_in(self, wf, self.web_roles()) if p not in problems]
        if problems:
            raise wfmod.DefinitionError(problems)
        return wf

    def _same_input_problems(self, wf: wfmod.Workflow) -> list[str]:
        """An input with ``same`` (a reference limited to the record's own scope) names a field that the workflow's
        record has, and that each type the input takes has too, of the same kind and holding one value."""
        problems, rt = [], self.record_type(wf.record) if wf.record else None
        for f in wf.inputs:
            if not f.get("same"):
                continue
            mine = rt.field(f["same"]) if rt else None
            where = f"input {f['name']}: same {f['same']!r}"
            if rt is None:
                problems.append(f"{where}: the workflow is about no record for it to share a {f['same']} with")
            elif mine is None or mine.get("list") or "*" in mine["path"] or mine["type"] == "table":
                problems.append(f"{where}: {rt.label} has no field {f['same']!r} of one value to share")
            else:
                for t in self.concrete([f["target"]] if isinstance(f.get("target"), str) else f.get("target") or []):
                    tt = self.record_type(t)
                    theirs = tt.field(f["same"]) if tt else None
                    if tt is not None and (theirs is None or theirs["type"] != mine["type"] or theirs.get("list")
                                           or "*" in theirs["path"]):
                        problems.append(f"{where}: {tt.label} has no {mine['type']} field {f['same']!r} to share it by")
        return problems

    def _linked_each_problems(self, wf: wfmod.Workflow) -> list[str]:
        """A step's ``for_each = "{{linked.<Type>.<field>}}"`` names a record type of this practice and a reference
        field of it, and the workflow is about a record for it to point at."""
        problems = []
        for s in wf.steps:
            named = wfmod.linked_each(s.for_each)
            if not named:
                continue
            tid, fname = named
            lrt = self.record_type(tid)
            f = lrt.field(fname) if lrt else None
            if not wf.record:
                problems.append(f"step {s.id}: for_each {s.for_each}: the workflow is about no record for them to name")
            elif lrt is None:
                problems.append(f"step {s.id}: for_each {s.for_each}: there is no record type {tid!r}")
            elif f is None or f["type"] != "reference":
                refs = [x["name"] for x in lrt.fields if x["type"] == "reference"]
                problems.append(f"step {s.id}: for_each {s.for_each}: {lrt.label} has no reference field {fname!r}"
                                + (f" (its references: {', '.join(refs)})" if refs else ""))
        return problems

    def _link_problems(self, wf: wfmod.Workflow) -> list[str]:
        """A step's ``requires_links`` names links its record's type has: one it allows, or (``from``) one the other
        type allows that may point at it."""
        rt = self.record_type(wf.record) if wf.record else None
        if rt is None:
            return []
        problems = []
        for s in wf.steps:
            for need in s.requires_links:
                if need["from"]:
                    other = self.record_type(need["from"])
                    x = other.link(need["rel"]) if other else None
                    if not other:
                        problems.append(f"step {s.id}: requires_links {need['rel']!r}: there is no record type "
                                        f"{need['from']!r}")
                    elif not x or not ("*" in x["to"] or any(rt.is_a(t) for t in x["to"])):
                        problems.append(f"step {s.id}: requires_links {need['rel']!r}: {schema.a_an(schema.mid_sentence(other.label))} has no "
                                        f"link {need['rel']!r} that may point at {schema.a_an(schema.mid_sentence(rt.label))}")
                elif not rt.link(need["rel"]):
                    rels = [x["rel"] for x in rt.allowed_links()]
                    problems.append(f"step {s.id}: requires_links {need['rel']!r}: {schema.a_an(schema.mid_sentence(rt.label))} has no such "
                                    f"link" + (f" (its links: {', '.join(rels)})" if rels else ""))
        return problems

    def missing_links(self, step, ref: str, outcome: str | None = None) -> list[str]:
        """What a step's ``requires_links`` still wants of the record, in words (empty: it has them all). On a gate,
        for the outcome decided (or, without one, for any)."""
        rt = self.record_type(ref.split("/", 1)[0])
        out = []
        for need in getattr(step, "requires_links", []) or []:
            if outcome is not None and need.get("outcomes") is not None and outcome not in need["outcomes"]:
                continue
            if need["from"]:
                n = self.db.links.count({"to_ref": ref, "rel": need["rel"], "from_ref": self.family_rx(need["from"])})
                other = self.record_type(need["from"])
                x = other.link(need["rel"]) if other else None
                words = (other.plural if need["min"] > 1 else other.label).lower() if other else need["from"]
                what = f"{words} linked to it" + (f" as {x['label'].lower()}" if x else "")
            else:
                n = self.db.links.count({"from_ref": ref, "rel": need["rel"]})
                x = rt.link(need["rel"]) if rt else None
                what = (x["label"] if x else need["rel"]).lower()
            if n < need["min"]:
                out.append(f"{what}" + (f" ({need['min']} needed, {n} so far)" if need["min"] > 1 else ""))
        return out

    def _state_problems(self, wf: wfmod.Workflow) -> list[str]:
        """A step's ``state`` is a state of its record's lifecycle; a ``[new_record]`` state is one too. And the
        type whose own workflow this is, as in force and as written, fits it (``catalog.lifecycle_fit``)."""
        rt = self.record_type(wf.record) if wf.record else None
        if rt is None:
            return []
        states = rt.states()
        made_here = [] if not (rt.abstract and wf.new_record) else [
            f"new_record: {rt.label} is abstract: a run makes a record of a type under it, named as the workflow's record"]
        written = self._def_get("type", wf.record)  # the type as written, without its workflow's moves
        fit = lifecycle_fit(written, wf) if written and (written.workflow or {}).get("id") == wf.id else []
        if written is not None and schema.scope_of(written) and wf.id in self._scope_choices(written, {})[0]:
            fit = lifecycle_fit(written, wf)  # one its scope lists: it fits the type as its own does
        if not states:
            # written as states and edges, the run keeps where it is (``run["at"]``, Engine._move_record)
            return made_here + [f"step {s.id}: state: a {wf.record} has no lifecycle to move" for s in wf.steps
                                if s.state and not s.on_edge]
        # written as states and edges, a stop the state field has no value for is the run's own (``run["at"]``)
        problems = [f"step {s.id}: state {s.state!r} is not a state of a {wf.record} ({', '.join(states)})"
                    for s in wf.steps if s.state and s.state not in states and not s.on_edge]
        field = (rt.lifecycle or {}).get("field")
        made = (wf.new_record or {}).get(field) if field else None
        if isinstance(made, str) and "{{" not in made and made not in states:
            problems.append(f"new_record: {field} {made!r} is not a state of a {wf.record} ({', '.join(states)})")
        return made_here + problems + fit

    def _block_problems(self, wf: wfmod.Workflow, *, approving: bool) -> list[str]:
        problems = []
        ids = {s.id for s in wf.steps}
        for s in wf.steps:
            if not s.block:
                continue
            where = f"step {s.id}"
            try:
                b, _ = self.block(s.block)
            except NotFound:
                pending = self.db.block_versions.find_one({"block_id": s.block, "status": "proposed"},
                                                          sort=[("version", DESC)])
                if approving or not pending:
                    known = ", ".join(self.db.block_versions.distinct("block_id", {"status": "active"})) or "none yet"
                    problems.append(f"{where}: there is no approved block {s.block!r} (blocks: {known})")
                    continue
                b = blockmod.parse(pending["source"], None)
            if b.step_kind != s.kind:
                problems.append(f"{where}: the {b.runtime} block {b.id!r} is used by a {b.step_kind} step, not a {s.kind}")
            names = {f["name"] for f in b.inputs}
            for k in s.params:
                if k not in names:
                    problems.append(f"{where}: the block {b.id!r} has no input {k!r} "
                                    f"(inputs: {', '.join(sorted(names)) or 'none'})")
            for f in b.inputs:
                if f["required"] and f["name"] not in s.params and f.get("default") is None:
                    problems.append(f"{where}: give the block's input {f['name']!r} a value in params")
            if b.runtime == "prompt":
                if s.fields:
                    problems.append(f"{where}: a prompt block step takes its fields from the block; remove fields")
                # whatever the prompt is filled from is shown to the agent, so it must be in what the step reads:
                # the eligibility rules (data classes, earlier steps' data) then cover it
                covered = set(s.context)
                for value in s.params.values():
                    for m in wfmod.TEMPLATE.finditer(str(value)):
                        path = m.group(1)
                        head = path.split(".")[0]
                        if head in ("run",) or path in covered or any(path.startswith(c + ".") for c in covered):
                            continue
                        if head == "record":
                            problems.append(f"{where}: params read {{{{{path}}}}}: a prompt block is filled from the "
                                            f"run, not the live record; have an earlier step read it, so the rules "
                                            f"about who may read the record apply")
                        elif head in ids or head == "input":
                            problems.append(f"{where}: params read {{{{{path}}}}}; add {path!r} (or {head!r}) to the "
                                            f"step's context, so the rules about who may read it apply")
        return problems

    def propose_workflow(self, actor: dict, source: str, note: str = "") -> dict:
        """Anyone in the practice, a person or an agent, may propose a workflow change. It takes effect only when a
        policy owner who did not write it approves it."""
        if actor.get("status") != "active":
            raise Denied("an inactive member cannot propose changes")
        try:
            wf = self.check_workflow(source)
        except wfmod.DefinitionError as exc:
            raise Invalid("the workflow has problems", exc.problems) from None
        unread = web_access.unread_in(wf, self.pack)  # sends an agent's words unread: told to those who approve it
        return self._propose("workflow", actor, wf.id, source, note, extra={"unread": unread} if unread else None)

    def approve_workflow(self, actor: dict, wid: str, version: int, meaning: str = "") -> dict:
        row = self._approvable("workflow", actor, wid, version)
        try:
            wf = self.check_workflow(row["source"], approving=True)
        except wfmod.DefinitionError as exc:
            raise Invalid("the workflow no longer validates", exc.problems) from None
        meaning = meaning or f"I approve version {version} of the {wf.title} workflow"
        self._check_hand_over(wf)
        with self.db:
            unread = web_access.unread_in(wf, self.pack)
            self._activate("workflow", actor, wid, version, row, meaning,
                           extra={"unread": unread} if unread else None)
            self._sync_starters(wf)
        self._upgrades_after(actor)  # records of its type that nothing walks yet are picked up now
        return {"workflow_id": wid, "version": version}

    def _check_hand_over(self, wf) -> None:
        """A version that stops starting itself on its record's events (``record.*:T``) leaves the starting to the
        type, so the type in force must name it first; approved the other way round, new records of the type would
        start nothing."""
        try:
            cur = self.workflow(wf.id)[0]
        except (NotFound, Unreadable):  # none in force, or one that starts nothing: this version is the way back
            return
        t = cur.record or ""
        before = (cur.event or "").startswith("record.") and (cur.event or "").endswith(f":{t}")
        now = (wf.event or "").startswith("record.") and (wf.event or "").endswith(f":{t}")
        rt = self.record_type(t) if t else None
        if before and not now and rt is not None and (rt.workflow or {}).get("id") != wf.id:
            raise Invalid(f"approve the {rt.label} record type first", [
                f"this version of {wf.title} no longer starts itself on {rt.plural.lower()}; the {rt.label} record "
                f"type in force does not name it yet, so new {rt.plural.lower()} would start nothing"])

    def withdraw_workflow(self, actor: dict, wid: str, version: int, reason: str = "") -> None:
        self._withdraw("workflow", actor, wid, version, reason)

    # ------------------------------------------------------------------ blocks
    def block(self, bid: str, version: int | None = None) -> tuple[blockmod.Block, dict]:
        if version is None:
            row = self.db.block_versions.find_one({"block_id": bid, "status": "active"})
        else:
            row = self.db.block_versions.get(f"{bid}@{version}")
        if not row:
            raise NotFound(f"there is no block {bid!r}" + (f" version {version}" if version else ""))
        if row["status"] in ("active", "retired"):
            self._require_sealed("block", row)
        return blockmod.parse(row["source"], None), row

    def blocks(self) -> list[dict]:
        """Every block with an active or proposed version."""
        out = []
        ids = self.db.block_versions.distinct("block_id", {"status": {"$in": ["active", "proposed"]}})
        for bid in ids:
            try:
                b, row = self.block(bid)
            except NotFound:
                row = self.db.block_versions.find_one({"block_id": bid, "status": "proposed"}, sort=[("version", DESC)])
                b, row = blockmod.parse(row["source"], None), {**row, "version": None}
            pending = self.db.block_versions.count({"block_id": bid, "status": "proposed"})
            out.append({"block": b, "row": row, "proposed": pending})
        return out

    def block_versions(self, bid: str) -> list[dict]:
        return self.db.block_versions.find({"block_id": bid}, sort=[("version", DESC)])

    def propose_block(self, actor: dict, source: str, note: str = "") -> dict:
        """A prompt block may be proposed by anyone, agents included. A block that runs code or calls another engine
        is written by a person: model output is data, never code."""
        if actor.get("status") != "active":
            raise Denied("an inactive member cannot propose changes")
        try:
            b = blockmod.parse(source, self.pack)
        except wfmod.DefinitionError as exc:
            raise Invalid("the block has problems", exc.problems) from None
        if actor.get("kind") != "person" and b.runtime != "prompt":
            raise Denied(f"only a person may propose a {b.runtime} block: agents never write code or engine calls")
        return self._propose("block", actor, b.id, source, note)

    def approve_block(self, actor: dict, bid: str, version: int, meaning: str = "") -> dict:
        row = self._approvable("block", actor, bid, version)
        try:
            b = blockmod.parse(row["source"], self.pack)
        except wfmod.DefinitionError as exc:
            raise Invalid("the block no longer validates", exc.problems) from None
        what = {"python": "its Python code", "prompt": "its prompt", "external": f"its call to {b.engine}"}[b.runtime]
        meaning = meaning or f"I approve version {version} of the {b.title} block, including {what}"
        with self.db:
            self._activate("block", actor, bid, version, row, meaning,
                           extra={"runtime": b.runtime, "code_sha256": b.code_sha256} if b.code else {"runtime": b.runtime})
        return {"block_id": bid, "version": version}

    def withdraw_block(self, actor: dict, bid: str, version: int, reason: str = "") -> None:
        self._withdraw("block", actor, bid, version, reason)

    def block_users(self, bid: str) -> list[wfmod.Workflow]:
        """Active workflows that use a block (new runs of them pick up a newly approved version)."""
        return [w["workflow"] for w in self.workflows() if any(s.block == bid for s in w["workflow"].steps)]

    def block_impact(self, bid: str, version: int) -> list[str]:
        """What approving this block version changes, for the approver to read."""
        new, _ = self.block(bid, version)
        try:
            old, _ = self.block(bid)
        except NotFound:
            old = None
        notes = []
        if new.runtime == "python" and (not old or old.code != new.code):
            notes.append("This version changes Python code. It will run on this practice's data in the sandbox: "
                         "read every line.")
        if new.runtime == "prompt" and (not old or old.prompt != new.prompt):
            notes.append(f"This version changes what agents are told to do. Agents whose profile lists "
                         f"{new.capability!r} carry it out.")
        if new.runtime == "external" and (not old or (old.engine, old.target) != (new.engine, new.target)):
            notes.append(f"This version sends its inputs to {new.engine} ({new.target}). Check that engine keeps data "
                         f"where the practice must.")
        if old and [f["name"] for f in old.inputs] != [f["name"] for f in new.inputs]:
            notes.append("Its inputs change: workflows that use it may need new params.")
        users = self.block_users(bid)
        if users:
            notes.append("New runs of these workflows will use it: " + ", ".join(w.title for w in users) + ".")
        return notes

    def _sync_starters(self, wf: wfmod.Workflow) -> None:
        obj = f"workflow:{wf.id}"
        self.authz.delete(self.authz.read(obj=obj, relation="starter"))
        self.authz.write([(obj, "starter", f"role:{r}#assignee") for r in wf.starters])

    def agent_impact(self, wid: str, version: int) -> list[str]:
        """What a proposed version changes about what agents may do, for the approver to read."""
        new, _ = self.workflow(wid, version)
        try:
            old, _ = self.workflow(wid)
        except NotFound:
            old = None
        notes = []
        old_steps = {s.id: s for s in old.steps} if old else {}
        for s in new.steps:
            o = old_steps.get(s.id)
            if s.block and (not o or o.block != s.block or o.params != s.params):
                try:
                    b, row = self.block(s.block)
                    what = {"python": "Python code", "prompt": "an injected prompt for agents",
                            "external": f"a call to {b.engine}"}[b.runtime]
                    notes.append(f"'{s.title}' uses the block '{b.title}' (v{row['version']}, {what}) "
                                 f"with params {json.dumps(s.params, default=decimals.jsonable)}.")
                except NotFound:
                    notes.append(f"'{s.title}' uses the block {s.block!r}, which is not approved yet.")
            if s.kind == "automation":
                if s.id not in old_steps and not s.block:
                    notes.append(f"New automation '{s.title}' runs {s.action}.")
                continue
            agent_now = s.agents_may and (s.kind != "gate" or bool(s.agent_criteria))
            agent_before = bool(o) and o.agents_may and (o.kind != "gate" or bool(o.agent_criteria))
            if agent_now and not agent_before:
                notes.append(f"Agents holding {s.role} may now do '{s.title}' (risk {s.risk}).")
            if o and agent_now and RISK_ORDER[s.risk] < RISK_ORDER[o.risk]:
                notes.append(f"'{s.title}' is now rated {s.risk} risk (was {o.risk}): more agents may take it.")
            if o and s.agent_criteria != o.agent_criteria and s.agent_criteria:
                notes.append(f"'{s.title}': agents may decide when {s.agent_criteria} (was {o.agent_criteria or 'never'}).")
            if o and s.role != o.role:
                notes.append(f"'{s.title}' moves from {o.role} to {s.role}.")
            if o and set(s.context) - set(o.context):
                notes.append(f"'{s.title}' now reads {', '.join(sorted(set(s.context) - set(o.context)))}.")
        notes += web_access.unread_in(new, self.pack)  # what it sends from an agent's words without a person reading them
        for s in new.steps:
            o = old_steps.get(s.id)
            if s.internet and (not o or o.internet != s.internet):
                notes.append(f"'{s.title}' lets an agent read {', '.join(s.internet)}: what it brings back goes to a "
                             f"person to decide on before anything is saved or sent.")
        if old and set(new.starters) != set(old.starters):
            notes.append(f"Who may start it: {', '.join(new.starters) or 'nobody by hand'} "
                         f"(was {', '.join(old.starters) or 'nobody by hand'}).")
        return notes
