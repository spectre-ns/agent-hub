"""The hub's database: MongoDB (see ``store``). This module is the statement of what is stored: ``SHAPES`` names every
collection, how its ``_id`` is built and the fields of its documents; ``INDEXES`` names its indexes. A field or a
collection that is not written down here fails the tests (``tests/conftest.py``, ``stored_as_written_down``): add it
here when you add it, and take it out when nothing writes it any more.

The same in every collection:

* ``_id`` is the document's key, built as its collection says below. The fields it is built from (``id``, ``seq``,
  ``workflow_id`` and ``version``...) are kept beside it, so code reads ``doc["id"]``.
* A value with parts is stored with its parts: ``members.profile``, ``runs.ctx``, ``runs.steps``, ``items.output``,
  ``events.data``, ``records.data``, ``record_versions.data``, ``settings.value``.
* A flag is 0 or 1 (``tokens.revoked``, ``sessions.revoked``, ``portal_sessions.revoked``, ``items.persons_only``,
  ``outbox.escalated``). ``items.escalated`` is not a flag: it is how many times the item has gone up. An optional
  field with nothing in it is ``None``.
* A time is an ISO 8601 string in UTC (``store.utcnow``), named ``at`` or ``..._at``. The live editing collections
  (``live_*``) keep seconds since the epoch instead, since they only compare and subtract them.
* Numbers in order come from ``store.next_seq(name)``: ``outbox.id`` ("outbox"), ``items.n`` ("items"), an
  import's number (``importer.run``, "imports"; named by its ``records.imported`` event) and a
  record's key, ``records.key`` (T1-12: its type's key and ``records.kn``, its number within that key, counted as
  "key:<type key>" and never reset; a type under another without a key of its own shares its parent's; a type keyed
  from a record, ``key = { from = ... }``, counts "key:<the code that record holds>", claimed, at 0, when the code is
  written (``holder``: the record that holds the code, inserted with the claim, which is what refuses a second), and the key a record was given by one scope it loses on moving to another is named by a
  ``record.rekeyed`` event, ``data.from_key``), and a
  record's own number (``records.number``, for a type with ``[number]``), counted per series as
  "number:<type>:<series>" (``schema.number_series``), the type being the one that numbers (``records.number_of``:
  the types under it number in its series).
  ``events.seq`` does not: it is the head's plus one and is the event's ``_id``, so two writers cannot both append
  (``track.py``).

What the lists below cannot say:

``runs.steps`` is ``{step id: {"state": pending | active | waiting | done | skipped | failed, ...}}`` (a block
automation run by a worker is also queued, then running; ``runs.jobs`` lists those, None when there are none) and ``runs.ctx``
what each step produced, with ``ctx.run`` (the run's own: record, subject, started_by, parent, previous, origin...)
and ``ctx.input``. ``runs.status`` is running, completed or cancelled. ``runs.refs`` is every record the run carries;
``runs.waits_on`` the record its waits can see ("*": any), ``runs.resting`` that nothing is to be done about it;
``runs.item`` its one work item (None: its workflow asks nothing of anyone); ``runs.at`` where its record is, for a
workflow state the record's own field has no value for; ``runs.picks`` the people chosen for work not started yet.
``items.status`` is open, claimed, held, waiting, done or cancelled;
``items.kind`` task, gate, wait, notice or hold. A notice to a person who follows a record carries ``output.follows``
(its reference) and counts the changes it tells of in ``items.repeats``, one open notice for each follower and record. ``items.n`` is the item's number in order of creation: work on a
record shows its record's key, work on no record the practice's code and ``n`` (HFM-12).
``records.key`` is the record's key (T1-12), kept in its data too (``meta.key``); a record of a type in another
store (Medplum) has none. ``records.workflow`` is the workflow a record follows when its type's is chosen by a scope
record (``workflow.from``), kept in its data too (``meta.workflow``); a record of any other type has none. A record made
of an agent's kept words has ``meta.kept`` (``{by, at, outside}``): written by the core alone, carried by every version.
``records.number`` is a numbered type's number (INV-2026-0012), the same as in its data, unique within its series'
types (``records.number_of``, the type that numbers them). ``outbox.status`` is queued,
sending, sent, delivered, failed, refused or withdrawn; ``outbox.address`` is where a message to an outside party's
record went (its type's ``contact`` field, as it was when the message was queued; None otherwise), and
``outbox.files`` the files it carries, ``[{blob, name, contentType, size}]``.
``records.words`` is every word of the record's values, folded (a search matches the start of one, by index);
``records.search_parts`` the same per data class, for a type with classed fields (the record without any of them as
``c = "_"``, then with only one class's), so a reader's search looks only where they may read; ``ix`` stamps what
they were built from (``Hub._search_stamp``).
``record_versions.refs`` is every "Type/id" string in that version's data: the access report finds what was ever
about a subject by it.
``signin_failures`` is keyed by a member's id, and by the portal's own keys ("portal client <address>",
"portal id <hash>"). ``setup_codes.used_at`` is the time a code was used, or "superseded <time>".
Files (attachments) are in GridFS (``store.put_file``; the collections ``files.files`` and ``files.chunks``), named
by their SHA-256, with metadata size contentType data_class added_by at, and adders (everyone who added those bytes)
and records (every record that named it); ``Hub.add_file`` adds one, a record names one only for a writer who could
already get at it (``Hub._check_files_named``), and ``Hub.read_file`` reads one through a record that names it.
"""

from __future__ import annotations

import os

from .store import Store, utcnow  # noqa: F401  (utcnow is imported from here across the hub)

# collection: (how its _id is built, its fields)
SHAPES = {
    "settings": ("the key", "value"),
    "counters": ("the sequence's name", "n holder"),
    "locks": ('"writer": the lease of the one writer (store.py)', "owner until host pid"),
    # members, roles and what they may do
    "members": ("id", "id kind name title email sponsor status profile prefs created_at answers_from"),
    "roles": ("id", "id name description module"),
    "data_classes": ("id", "id name description module"),
    "tuples": ('"object#relation@subject"', "object relation subject"),
    "tokens": ("token_hash", "token_hash member label created_at revoked issued_by scope servers client"),
    "passphrases": ("member", "member hash set_at set_by issued_by"),
    "setup_codes": ("code_hash", "code_hash member issued_by created_at expires_at used_at"),
    "sessions": ("session_hash", "session_hash member created_at expires_at revoked"),
    "signin_failures": ("member, or the portal's key", "member count first_at locked_until"),
    # definitions under change control: one document per version
    "workflow_versions": ('"workflow_id@version"', "workflow_id version status source author note created_at "
                                                   "approved_by approved_at module"),
    "block_versions": ('"block_id@version"', "block_id version status source author note created_at approved_by "
                                             "approved_at module"),
    "type_versions": ('"type_id@version"', "type_id version status source author note created_at approved_by "
                                           "approved_at module"),
    "view_versions": ('"view_id@version"', "view_id version status source author note created_at approved_by "
                                           "approved_at module"),
    "skill_versions": ('"skill_id@version"', "skill_id version status source author note created_at approved_by "
                                             "approved_at module"),
    "agent_profile_versions": ('"agent_id@version"', "agent_id version status profile source author note created_at "
                                                     "approved_by approved_at based_on reduction"),
    # the models off the premises the practice listed for an agent itself: one policy owner's proposal of the agent's
    # profile and another's approval of it (Hub.practice_hosted), beside the pack's [[models.hosted]]
    "hosted_listings": ('"agent_id|spec"', "agent_id spec provider region version author approved_by approved_at"),
    # custom agents on chosen documents (nova/sources.py): one document per version of an agent's instructions and
    # sources, proposed by a policy owner and approved by another; the index of their words, rebuilt by content hash
    "agent_source_versions": ('"agent_id@version"', "agent_id version status name title instructions sources "
                                                    "talk_roles model sponsor source author note created_at "
                                                    "approved_by approved_at based_on"),
    "source_docs": ('"Type/id#field" or "Type/id#file:<sha16>"', "ref kind field blob name title hash extractor n "
                                                                 "total pages cut note at"),
    "source_passages": ('"doc:n"', "doc ref n where text terms tf len"),
    # records
    "records": ('"Type/id"', "type id key kn workflow number number_of subject scope scope_members scope_closed data "
                             "version updated_at words search_parts ix"),
    "record_versions": ('"Type/id@version"', "type id version data refs actor run_id at comment authors"),
    "links": ('"from_ref|rel|to_ref"', "from_ref rel to_ref hand"),
    "titles": ('"Type/id"', "type key"),                 # the title folded, for types with formatted text
    "mention_names": ('"Type/id|key"', "from_ref type key"),   # a title, key or identifier named by [[...]] in it
    "mentions": ("id", "id ref who member kind by anchor field file quote around at item run answered answered_at declined declined_at"),
    # a person's own choice about a record (nova/following.py): asked (they chose to follow), commented (following
    # came with their comment) or off (they stopped, which also stops a type's ``followers`` naming them); a person a
    # type's ``followers`` names and who never chose has no row
    "follows": ('"member|Type/id"', "member ref how at"),
    "office_drafts": ("the file's id (signed, opaque)", "ref field origin base working name contentType modified "
                                                        "editors lock joined updated_at"),
    "live_sessions": ('"Type/id#field"', "ref field base_version base_text base_seq text seq members contributors "
                                         "pv started last_op checkpoints saved_at saved_reason outside_at ended"),
    "live_ops": ('"session@seq"', "session seq cid op by at outside"),
    "live_ended": ("the session's", "reason at text seq"),
    "live_comments": ("id", "id ref field file quote before after body by agent at mentions replies resolved "
                                "resolved_at resolved_by kept outside"),
    # talking to an agent (chat.py): a conversation is its person's
    "chats": ("id", "id person agent title at updated_at busy n resources thinking thinking_level archived context"),
    "chat_messages": ("id", "id chat n role body tool args refs error at thinking parts notice"),
    # a change to the practice's set-up an agent drafted in a chat (nova/config_chat.py): the exact text that would be
    # proposed, kept with the conversation; nothing in force and no proposal until its person files it
    "config_drafts": ("df-<12 hex>", "id chat person agent cause what target title summary own source base_sha "
                                     "base_version problems state diff untrusted at updated_at proposal version note"),
    # work
    "runs": ("id", "id workflow_id version title record subject status ctx steps started_by root_event item refs "
                   "waits_on resting jobs picks at deadline_at deadline_missed_at created_at updated_at"),
    "items": ("id", "id n run_id step_id kind title role assignee persons_only status claimed_by output note cause "
                    "created_at updated_at due_at escalated priority escalate_next escalates repeats "
                    "step_title history parent_id children wave step_started_at waiting resting internet_seen"),
    "events": ("seq", "seq at actor actor_kind action subject run_id cause data prev hash signature mac"),
    # what an agent's model thought before it answered a step, one attempt each (Engine.think): beside the track
    "thoughts": ('"item:attempt"', "item run_id step_id member attempt model text cut started_at at end tick"),
    "outbox": ("id", "id at channel recipient subject body run_id sent_by status classes purpose claimed_by "
                     "claimed_at done_at done_by note escalated address files"),
    # the portal
    "portal_codes": ("a hash of the sign-in's token", "record code_hash identifier outbox attempts created_at "
                                                      "expires_at used_at"),
    "portal_sessions": ("a hash of the session's token", "record created_at expires_at revoked form"),
    "portal_counts": ('"key|seconds|window"', "key n expires_at"),
    "portal_submits": ("a hash of the person and the form's token", "done record what state result created_at "
                                                                    "expires_at"),
}


def fields(collection: str) -> frozenset:
    """The fields a document of ``collection`` may have (``_id`` among them)."""
    return frozenset(SHAPES[collection][1].split()) | {"_id"}


INDEXES = {
    "members": ["kind", "sponsor"],
    "tokens": ["member"],
    "tuples": ["subject", "object"],
    "records": [("type", "updated_at"), ("subject", "updated_at"), "updated_at", ("type", "ix"),
                ("scope", "updated_at"),   # what falls under a scope record (nova/reach.py): a list a member reaches
                "scope_members",           # the scope records a member is in: one indexed read per scope type
                ("type", "workflow"),   # the workflows a type's records follow: a list's status picker (list_states)
                "words",
                ("search_parts.c", "search_parts.w"),
                {"fields": ["key"], "unique": True, "partial": {"key": {"$type": "string"}}},
                {"fields": ["number", "number_of"], "unique": True, "partial": {"number_of": {"$type": "string"}}}],
    "office_drafts": [("ref", "field", "base"), ("ref", "working")],
    "workflow_versions": [("workflow_id", "status"), "status"],
    "block_versions": [("block_id", "status"), "status"],
    "type_versions": [("type_id", "status"), "status"],
    "view_versions": [("view_id", "status"), "status"],
    "skill_versions": [("skill_id", "status"), "status"],
    "agent_profile_versions": [("agent_id", "status")],
    "hosted_listings": ["agent_id"],
    "agent_source_versions": [("agent_id", "status"), "status"],
    "source_docs": ["ref"],
    "source_passages": ["doc", "terms"],
    "record_versions": [("type", "id", "version"), "refs", ("type", "at")],  # at: a history chart's window
    "links": [("to_ref", "rel"), ("from_ref", "rel")],   # what points at a record, and where it points, by rel
    "titles": [("type", "key")],
    "mention_names": [("type", "key"), "from_ref", "key"],   # key alone: a record's key or identifier, any type
    "mentions": [("ref", "member")],
    "follows": ["ref", "member"],
    "live_sessions": ["ref"],
    "live_ops": [{"fields": ["session", "seq"], "unique": True}, {"fields": ["session", "cid"], "unique": True}],
    "live_comments": [("ref", "at")],
    "chats": [("person", "updated_at")],
    "chat_messages": [{"fields": ["chat", "n"], "unique": True}],
    "config_drafts": [("chat", "at")],
    "runs": ["status", "record", "workflow_id", "refs", "waits_on", "jobs"],
    "items": ["status", "run_id", ("assignee", "status"), "n"],
    "thoughts": [("run_id", "step_id")],
    "events": [{"fields": ["hash"], "unique": True}, "run_id", ("subject", "action"), ("action", "seq"), "actor",
               ("action", "data.refs"), ("data.refs_sha256", "actor"), ("data.subject", "actor"),
               ("action", "data.from_key")],   # the key a record had before it was converted or moved: find_key
    "outbox": ["status", "channel"],
    "sessions": ["member"],
    "setup_codes": ["member"],
    "portal_codes": ["expires_at"],
    "portal_sessions": ["expires_at"],
    "portal_counts": ["expires_at"],
    "portal_submits": ["done", "expires_at"],
}


def open_database(uri: str | None = None, database: str | None = None) -> Store:
    """The hub's database: ``uri`` (else ``NOVA_DATABASE``, else a local replica set), with its indexes."""
    store = Store(uri, database or os.environ.get("NOVA_DATABASE_NAME") or None)
    store.ensure_indexes(INDEXES)
    return store


Database = Store  # the type the rest of the hub annotates with
