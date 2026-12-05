"""The practice's records, behind one small interface.

Records are JSON documents with a ``resourceType`` and an ``id``. A general practice uses FHIR R4 resources (Patient,
Appointment, Composition, MedicationRequest...), so the same records can live in the hub's own database (the local
backend) or on a FHIR server such as Medplum, without the workflows noticing. Other kinds of practice define their own
record types, which stay on the local backend (or a back-office system such as ERPNext, later).

Every record type belongs to a *data class* (demographics, clinical, billing...): permissions are granted per data
class, so a scheduling agent can be given appointments and contact details but never a clinical note.
"""

from __future__ import annotations

import json
import re
import secrets
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Protocol

from .db import Database, utcnow
from . import clock, decimals
from .natural import COLLATION


def subject_of(rec: dict, subject_types=frozenset()) -> str | None:
    """The record this one is about (``Patient/<id>``, ``Client/<id>``), used to gather a file or chart. The hub
    passes its own answer (from the record types' ``subject`` flag and ``rel = "subject"`` references) to each store;
    this is the fallback for a store used on its own."""
    if rec.get("resourceType") in subject_types:
        return f"{rec['resourceType']}/{rec['id']}" if rec.get("id") else None
    def refs(v, depth=0):
        if depth > 3:
            return
        if isinstance(v, dict):
            if isinstance(v.get("reference"), str):
                yield v["reference"]
            for x in v.values():
                yield from refs(x, depth + 1)
        elif isinstance(v, list):
            for x in v:
                yield from refs(x, depth + 1)

    for ref in refs({k: v for k, v in rec.items() if k not in ("meta", "id", "resourceType")}):
        if ref.split("/")[0] in subject_types:
            return ref
    return None


def stamped() -> str:
    """The instant a record row was written, to the microsecond (``updated_at``, which a list sorts on): two records
    written in the same second still list newest first, where the record's own ``lastUpdated`` (to the second)
    could not tell them apart."""
    return clock.instant().strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def new_id() -> str:
    return secrets.token_hex(6)


def fold(text: str) -> str:
    """Text as a search compares it: accents taken off (NFKD, combining marks dropped) and case folded, so "cote",
    "Côté" and "COTE" are the same word."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c)).casefold()


def search_text(rec: dict) -> str:
    """What a search over a record looks in: the whole record, as written, folded."""
    return fold(json.dumps(rec, ensure_ascii=False, default=decimals.jsonable))


_WORD = re.compile(r"\w+")


def words_in(rec) -> list[str]:
    """The words a record is found by: every word of its values (not its keys or ``meta``), folded, once each. A
    search word matches a word that starts with it ("hel" finds "Hélène"), so an index answers it."""
    out: set[str] = set()

    def walk(v, depth=0):
        if depth > 12:
            return
        if isinstance(v, dict):
            for k, x in v.items():
                if k != "meta":
                    walk(x, depth + 1)
        elif isinstance(v, list):
            for x in v:
                walk(x, depth + 1)
        elif isinstance(v, decimals.Decimal):  # its exact text: 12.30 is found by 12.30
            out.update(_WORD.findall(decimals.text(v)))
        elif isinstance(v, (str, int, float)) and not isinstance(v, bool):
            out.update(_WORD.findall(fold(v)))
    walk(rec)
    return sorted(out)


def _prefix(word: str) -> dict:
    return {"$regex": "^" + re.escape(word)}


class RecordStore(Protocol):
    def create(self, rtype: str, data: dict, *, key: str | None = None) -> dict: ...
    def read(self, rtype: str, rid: str) -> dict | None: ...
    def read_many(self, refs: list[str]) -> dict[str, dict]: ...
    def update(self, rtype: str, rid: str, data: dict) -> dict: ...
    def search(self, rtype: str | None = None, *, subject: str | None = None, limit: int | None = 200,
               text: str | None = None, field: str | None = None, since: str | None = None,
               until: str | None = None) -> list[dict]:
        """Records, newest first. ``limit`` None is every one. ``text``: every word appears in the record. ``field``
        with ``since``/``until``: a top-level field (a time, as ISO text) in [since, until)."""
        ...


_SCOPE_COLUMNS = ("scope", "scope_members", "scope_closed")


class LocalRecordStore:
    """Records in the hub's own database: the ``records`` collection, one document per record (``_id`` "Type/id"),
    the record itself in ``data`` and, beside it, its subject, version and ``search``, the record folded (no accents,
    no case) so a search finds "Hélène" by "helene"."""

    def __init__(self, db: Database):
        self.db = db
        self.subject_fn = subject_of  # the hub sets its own, from its record types
        # the hub sets this too: for a record whose type gives some fields a data class of their own, the record as
        # each reader sees it (``[("_", without any of them), (class, with only that class's)]``) and a stamp of the
        # type's classes; a search by someone who may not read a class looks only in the parts they may read
        self.parts_fn = lambda rec: ([], "")
        # and this: the key of a type's records (T1), or None for a type whose records have none; the record too, for a
        # type keyed from the record it points at (WEB, the code of its client)
        self.key_fn = lambda rtype, rec=None: None
        # and this: a record's own number, for a type that numbers its records ([number]), and the type whose series
        # it is in (the one that numbers them: a type under it numbers in its series), kept beside it, unique there
        self.number_fn = lambda rtype, rec: None
        # and this: what a record's row keeps for scopes (nova/reach.py ``columns``): its scope ref and, for a scope
        # record, its members and whether it is limited; nothing for a record of a type that has no scope
        self.scope_fn = lambda rec, strict=False: {}
        # and this: the record type ids a module renamed, each with the id it has now (``Hub.type_renames``): a record
        # asked for by the ref it had is the one it became
        self.renames = lambda: {}

    def _indexed(self, rec: dict) -> dict:
        parts, stamp = self.parts_fn(rec)
        return {"words": words_in(rec), "ix": stamp,
                "search_parts": [{"c": c, "w": words_in(view)} for c, view in parts] or None}

    def reindex(self, rtype: str, stamp: str) -> int:
        """Rewrite the search words of ``rtype``'s records indexed under another stamp (their type's data classes
        changed). Returns how many were rewritten."""
        n = 0
        for row in self.db.records.find({"type": rtype, "ix": {"$ne": stamp}}, fields=["data"]):
            self.db.records.set(row["_id"], self._indexed(row["data"]))
            n += 1
        return n

    def create(self, rtype, data, *, key=None, workflow=None, kept=None):
        """A new record. It is given its key here (T1-12: its type's key and the next number in that type, never
        reused), in the transaction of the write that makes it: a write undone gives its number back. ``key``: the
        key it keeps instead (a record moved to another type of its family, which shares its key and counter).
        ``workflow``: the workflow it follows, when its type's is chosen by a scope record (``Hub.type_for``).
        ``kept``: the mark of a record converted from one made of a kept answer (``mark_kept``), carried over; data
        never sets it."""
        rec = {**data, "resourceType": rtype, "id": data.get("id") or new_id()}
        rec["meta"] = {"versionId": "1", "lastUpdated": utcnow(), **({"kept": kept} if kept else {})}
        if workflow:
            rec["meta"]["workflow"] = workflow
        code, kn = self.key_fn(rtype, rec), None
        if key:
            kn = int(key.rsplit("-", 1)[1])
            rec["meta"]["key"] = key
        elif code:
            kn = self.db.next_seq(f"key:{code}")
            rec["meta"]["key"] = f"{code}-{kn}"
        self.db.records.insert({"_id": f"{rtype}/{rec['id']}", "type": rtype, "id": rec["id"],
                                "key": rec["meta"].get("key"), "kn": kn, **({"workflow": workflow} if workflow else {}),
                                **self._numbered(rtype, rec), **self.scope_fn(rec),
                                "subject": self.subject_fn(rec), "data": rec, "version": 1,
                                "updated_at": stamped(), **self._indexed(rec)})
        return rec

    def pin(self, rtype: str, rid: str, workflow: str) -> None:
        """The workflow a record follows from now on, with no new version: the record says nothing different."""
        self.db.records.update({"_id": f"{rtype}/{rid}"},
                               {"$set": {"workflow": workflow, "data.meta.workflow": workflow}})

    def mark_kept(self, rtype: str, rid: str, mark: dict) -> bool:
        """Mark a record as made of an agent's kept words (``meta.kept``: ``{by, at, outside}``, ``nova/keep.py``). Only
        the core calls this: no form, tool or write's data reaches ``meta``, and every later version carries the mark
        (``update``). No new version: the record's words are the same."""
        return bool(self.db.records.update({"_id": f"{rtype}/{rid}"}, {"$set": {"data.meta.kept": dict(mark)}}))

    def _numbered(self, rtype: str, rec: dict) -> dict:
        number, of = self.number_fn(rtype, rec) or (None, None)
        return {"number": number, "number_of": of}

    def give_series(self) -> int:
        """Name the series of each numbered record kept before numbers were kept with their series (``number_of``).
        Returns how many were named."""
        n = 0
        for row in self.db.records.find({"number": {"$type": "string"}, "number_of": {"$exists": False}},
                                        fields=["type", "data"]):
            self.db.records.set(row["_id"], self._numbered(row["type"], row["data"]))
            n += 1
        return n

    def give_scopes(self, chunk: int = 500, types=None) -> int:
        """Give every record of a scoped type (``types``: of these types only) its scope columns (``scope``, and a scope record's ``scope_members`` and
        ``scope_closed``), in chunks, and take them off a record of a type that no longer has them. Scope records come
        before what falls under them, and a part after its owner. Returns how many rows were written."""
        n = 0

        def put(row):
            nonlocal n
            want = self.scope_fn(row["data"], strict=True)
            have = {k: row[k] for k in _SCOPE_COLUMNS if k in row}
            if want != have:
                gone = {k: "" for k in have if k not in want}
                self.db.records.update({"_id": row["_id"]}, {**({"$set": want} if want else {}),
                                                              **({"$unset": gone} if gone else {})})
                n += 1
        last = ""
        while True:  # in the order of the ids: no chunk is read twice and none holds the whole collection
            rows = self.db.records.find({"_id": {"$gt": last}, **({"type": {"$in": sorted(types)}} if types else {})},
                                        sort=[("_id", 1)], limit=chunk, fields=["type", "data", *_SCOPE_COLUMNS])
            if not rows:
                return n
            for row in rows:
                put(row)
            last = rows[-1]["_id"]

    def scope_disagreements(self, chunk: int = 500) -> list[str]:
        """The refs of records whose scope columns say something other than their record does (``verify``)."""
        out, last = [], ""
        while True:
            rows = self.db.records.find({"_id": {"$gt": last}}, sort=[("_id", 1)], limit=chunk,
                                        fields=["type", "data", *_SCOPE_COLUMNS])
            if not rows:
                return out
            for row in rows:
                want = self.scope_fn(row["data"], strict=True)
                if want != {k: row[k] for k in _SCOPE_COLUMNS if k in row}:
                    out.append(row["_id"])
            last = rows[-1]["_id"]

    def by_key(self, key: str) -> dict | None:
        """The record with this key (T1-12), or None."""
        row = self.db.records.find_one({"key": key}, fields=["data"])
        return row["data"] if row else None

    def give_keys(self) -> int:
        """Give a key to every record that has none (made before records had keys), in the order they were made (their
        first versions' times). Returns how many were keyed."""
        todo = []
        for row in self.db.records.find({"key": None}, fields=["type", "id", "data"]):
            code = self.key_fn(row["type"], row["data"])
            if code:
                first = self.db.record_versions.find_one({"type": row["type"], "id": row["id"]}, sort="version",
                                                         fields=["at"])
                todo.append(((first or {}).get("at") or "", row["_id"], code))
        for _, _id, code in sorted(todo):
            kn = self.db.next_seq(f"key:{code}")
            self.db.records.update({"_id": _id}, {"$set": {"key": f"{code}-{kn}", "kn": kn, "data.meta.key": f"{code}-{kn}"}})
        return len(todo)

    def read(self, rtype, rid):
        row = self.db.records.get(f"{rtype}/{rid}")
        if row is None and rtype in self.renames():
            row = self.db.records.get(f"{self.renames()[rtype]}/{rid}")
        return row["data"] if row else None

    def read_many(self, refs):
        """The records at these addresses ("Type/id"), by address, in one read; one that does not exist is left out."""
        out = {}
        refs = sorted(set(refs))
        for i in range(0, len(refs), 1000):
            for row in self.db.records.find({"_id": {"$in": refs[i:i + 1000]}}, fields=["_id", "data"]):
                out[row["_id"]] = row["data"]
        renames = self.renames()
        if renames:  # a ref from before a module renamed the type
            asked = {r: f"{renames[r.split('/', 1)[0]]}/{r.split('/', 1)[1]}" for r in refs
                     if r not in out and r.split("/", 1)[0] in renames}
            for i in range(0, len(asked), 1000):
                names = list(asked.values())[i:i + 1000]
                for row in self.db.records.find({"_id": {"$in": names}}, fields=["_id", "data"]):
                    out.update({r: row["data"] for r, n in asked.items() if n == row["_id"]})
        return out

    def update(self, rtype, rid, data, *, key=None, workflow=None, kept=None):
        """Replace a record. It keeps its key, unless ``key`` gives it another (a record moved to the scope that
        keys it otherwise), which is then its key from this version on. ``workflow``: the workflow the record
        follows from now on (``Hub._hand_over``); else it keeps its own. It keeps its ``meta.kept`` mark (``mark_kept``)
        too, whoever writes it; ``kept``: the mark of a record converted into this one, which then has it."""
        with self.db:
            row = self.db.records.get(f"{rtype}/{rid}")
            if not row:
                raise KeyError(f"{rtype}/{rid}")
            version = row["version"] + 1
            key_kept = key or row.get("key")
            follows = workflow or row.get("workflow")
            marked = kept or ((row.get("data") or {}).get("meta") or {}).get("kept")
            rec = {**data, "resourceType": rtype, "id": rid, "meta": {"versionId": str(version), "lastUpdated": utcnow(),
                                                                      **({"key": key_kept} if key_kept else {}),
                                                                      **({"workflow": follows} if follows else {}),
                                                                      **({"kept": marked} if marked else {})}}
            self.db.records.set(row["_id"], {"data": rec, "subject": self.subject_fn(rec), "version": version,
                                             **({"key": key, "kn": int(key.rsplit("-", 1)[1])} if key else {}),
                                             **({"workflow": follows} if follows else {}),
                                             **self._numbered(rtype, rec), **self.scope_fn(rec),
                                             "updated_at": stamped(), **self._indexed(rec)})
            return rec

    def search(self, rtype=None, *, subject=None, limit=200, text=None, field=None, since=None, until=None,
               offset=0, visible=None, plain=None, match=None, order=None, reach=None):
        """``reach``: a database condition (``Reach.filter``) every record must meet, ANDed into the query itself, so
        a record out of the reader's reach is never read and offsets, limits and counts leave it out.
        ``visible`` (with ``plain``): the reader may not read some fields' data classes. Each word must then be
        in a part of the record they may read: one with a data class in ``visible``, or a record of a type in
        ``plain`` (whose fields have no classes of their own). A hidden field's value never matches. ``offset``:
        skip that many (a page further on), counted in the database. ``match``: a database condition (an aggregation
        expression over the stored document, ``nova/listing.py``) every record must meet; ``order``: ``{"_k": the
        sort key's expression, "dir": 1 or -1, "text": true when the key is text, which then sorts with the numbers in it by
        value}``, in place of newest first (records with no key last either way)."""
        flt: dict = {}
        if rtype:  # a type, or several (a type and those under it)
            flt["type"] = rtype if isinstance(rtype, str) else rtype[0] if len(rtype) == 1 else {"$in": list(rtype)}
        if subject:
            flt["subject"] = subject
        words = [t for w in words_of(text) for t in _WORD.findall(w)][:8]
        if words:
            # every word starts a word of the record, folded as the record is: "helene" finds "Hélène"
            if visible is None:
                flt["$and"] = [{"words": _prefix(w)} for w in words]
            else:
                seen = sorted(set(visible) | {"_"})
                flt["$and"] = [{"$or": [{"type": {"$in": sorted(plain or [])}, "search_parts": None, "words": _prefix(w)},
                                        {"search_parts": {"$elemMatch": {"c": {"$in": seen}, "w": _prefix(w)}}}]}
                               for w in words]
        if field and (since or until):
            if not FIELD.fullmatch(field):
                raise ValueError(f"cannot search by {field!r}")
            rng = {}
            if since:
                rng["$gte"] = since
            if until:
                rng["$lt"] = until
            flt[f"data.{field}"] = rng
        if match is not None:
            flt["$expr"] = match
        if reach:
            flt = {"$and": [flt, reach]} if flt else dict(reach)
        if order is not None:
            stages = [{"$match": flt}, {"$set": {"_k": order["_k"]}}, {"$set": {"_n": {"$cond": [{"$eq": ["$_k", None]}, 1, 0]}}},
                      {"$sort": {"_n": 1, "_k": order["dir"], "updated_at": -1, "_id": 1}}]
            if offset:
                stages.append({"$skip": offset})
            if limit:
                stages.append({"$limit": limit})
            return [r["data"] for r in self.db.records.aggregate(stages + [{"$project": {"data": 1}}],
                                                                 collation=COLLATION if order.get("text") else None)]
        return [r["data"] for r in self.db.records.find(flt, sort=[("updated_at", -1)], limit=limit,
                                                         skip=offset or 0, fields=["data"])]


    def count(self, rtype=None, *, subject=None, reach=None) -> int:
        """How many records the same query as :meth:`search` finds (a type or several, a subject, ``reach``), counted
        in the database, so a count beside a list is the list's own."""
        flt: dict = {}
        if rtype:
            flt["type"] = rtype if isinstance(rtype, str) else rtype[0] if len(rtype) == 1 else {"$in": list(rtype)}
        if subject:
            flt["subject"] = subject
        if reach:
            flt = {"$and": [flt, reach]} if flt else dict(reach)
        return self.db.records.count(flt)


class MedplumRecordStore:
    """FHIR R4 records on a Medplum server, reached with the hub's own client credentials.

    Medplum's access policies are a second line of defence; the hub checks data-class permissions before any call.
    """

    SUBJECT_PARAM = {"Patient": None, "Appointment": "patient", "AllergyIntolerance": "patient",
                     "MedicationRequest": "subject", "MedicationStatement": "subject"}

    def __init__(self, base_url: str, client_id: str, client_secret: str):
        self.base = base_url.rstrip("/")
        self.client_id, self.client_secret = client_id, client_secret
        self._token = None

    def _auth(self) -> str:
        if not self._token:
            body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self.client_id,
                                           "client_secret": self.client_secret}).encode()
            req = urllib.request.Request(self.base + "/oauth2/token", data=body, method="POST",
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                self._token = json.loads(resp.read())["access_token"]
        return self._token

    def _call(self, method: str, path: str, body: dict | None = None, retry: bool = True) -> dict | None:
        req = urllib.request.Request(self.base + "/fhir/R4/" + path, method=method,
                                     data=decimals.number_json(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/fhir+json",
                                              "Authorization": f"Bearer {self._auth()}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and retry:
                self._token = None
                return self._call(method, path, body, retry=False)
            if exc.code == 404:
                return None
            raise

    def create(self, rtype, data, *, key=None):  # a FHIR server keys no records: there is no key to keep
        rec = {k: v for k, v in data.items() if k not in ("id", "meta")}
        return self._call("POST", rtype, {**rec, "resourceType": rtype})

    def read(self, rtype, rid):
        return self._call("GET", f"{rtype}/{urllib.parse.quote(rid)}")

    def read_many(self, refs):
        out = {}
        for ref in sorted(set(refs)):
            rec = self.read(*ref.split("/", 1))
            if rec is not None:
                out[ref] = rec
        return out

    def update(self, rtype, rid, data):
        rec = {k: v for k, v in data.items() if k != "meta"}
        return self._call("PUT", f"{rtype}/{urllib.parse.quote(rid)}", {**rec, "resourceType": rtype, "id": rid})

    def search(self, rtype=None, *, subject=None, limit=200, text=None, field=None, since=None, until=None,
               offset=0, reach=None, **_):
        """FHIR search; the text and time filters are applied here, over pages of results, so none is cut short.
        Several types (a type and those under it) are searched one by one, newest first together."""
        if rtype is not None and not isinstance(rtype, str):
            if len(rtype) != 1:
                out = [r for t in rtype for r in self.search(t, subject=subject, limit=None if limit is None else
                                                             limit + offset, text=text, field=field, since=since,
                                                             until=until)]
                out.sort(key=lambda r: (r.get("meta") or {}).get("lastUpdated") or "", reverse=True)
                return out[offset:][:limit] if limit is not None else out[offset:]
            rtype = rtype[0]
        if offset:
            got = self.search(rtype, subject=subject, limit=None if limit is None else limit + offset, text=text,
                              field=field, since=since, until=until)
            return got[offset:]
        if text or field:
            out, want = [], limit
            words = words_of(text)
            # every page, matched here: FHIR's name search is by prefix, and not every server ignores accents
            for rec in self._search(rtype, subject=subject, limit=None):
                if words and not all(w in search_text(rec) for w in words):
                    continue
                if field and not _in_range(rec.get(field), since, until):
                    continue
                out.append(rec)
                if want is not None and len(out) >= want:
                    break
            return out
        return self._search(rtype, subject=subject, limit=limit)

    def _search(self, rtype=None, *, subject=None, limit=200, name=None):
        if limit is None:  # every page
            if not rtype:
                return self._page(None, subject=subject, limit=100000)
            out, page = [], 0
            while True:
                batch = self._page(rtype, subject=subject, limit=1000, name=name, _offset=page * 1000)
                out += batch
                if len(batch) < 1000:
                    return out
                page += 1
        return self._page(rtype, subject=subject, limit=limit, name=name)

    def _page(self, rtype=None, *, subject=None, limit=200, name=None, _offset=0):
        if rtype is None:
            if not subject:
                return []
            pid = subject.split("/", 1)[1]
            bundle = self._call("GET", f"Patient/{urllib.parse.quote(pid)}/$everything?_count={limit}") or {}
            return [e["resource"] for e in bundle.get("entry", []) if e["resource"].get("resourceType") != "Patient"]
        params = {"_count": str(limit), "_sort": "-_lastUpdated", **({"_offset": str(_offset)} if _offset else {}),
                  **({"name": name} if name else {})}
        if subject:
            if rtype == "Patient":
                params["_id"] = subject.split("/", 1)[1]
            else:
                params[self.SUBJECT_PARAM.get(rtype) or "subject"] = subject
        bundle = self._call("GET", f"{rtype}?{urllib.parse.urlencode(params)}") or {}
        return [e["resource"] for e in bundle.get("entry", [])]


FIELD = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*")


def words_of(text: str | None) -> list[str]:
    """The words of a search, folded as ``fold`` folds a record (at most eight)."""
    return [w for w in fold(text or "").split() if w][:8]


def _in_range(value, since, until) -> bool:
    v = str(value or "")
    return bool(v) and (not since or v >= since) and (not until or v < until)
