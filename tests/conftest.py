import copy
import os
import re
import sys
from pathlib import Path

import pymongo
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# The suite needs no model: an agent added without one is given the pack's stand-ins, not the hub's default (Ollama).
# A test of the default itself unsets this.
os.environ["NOVA_DEFAULT_MODEL"] = "standin"
# Nor does it reach a model server: an agent's profile form lists the models the hub can reach, and here there are none
# (a test of the list gives the gateway backends of its own).
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
os.environ.pop("LITELLM_URL", None)

from nova import sandbox  # noqa: E402
from nova.agents.runner import run_all_local  # noqa: E402
from nova.hub import Hub  # noqa: E402

# A block's wall clock is longer here: the parallel suite on every core can take more than the hub's few seconds just
# to start the block's interpreter, and a block that overran fails closed (a clinic request then goes to a
# nurse's call-back), failing a test that is about something else. Its CPU allowance is longer too: when the machine is
# short of memory, the time the kernel spends finding pages for the interpreter is charged to the block, and a 0.05 s
# block was stopped for it. The CPU limit still stops a block that runs away.
sandbox.CPU_SECONDS = max(sandbox.CPU_SECONDS, 10)
_run_code = sandbox.run_code


def _run_code_unhurried(code, inputs, *, timeout=sandbox.TIMEOUT):
    return _run_code(code, inputs, timeout=max(timeout, 30.0))


sandbox.run_code = _run_code_unhurried


def quiet(*_):
    pass


def acct(hub):
    """The accounting module's own code (its pack.py), as the hub loaded it."""
    return next(m.module for m in hub.pack.modules if m.id == "accounting")


# Tests run against a MongoDB replica set: NOVA_TEST_DATABASE, else a one-node set on 127.0.0.1:27118
# (scripts/test-mongo.sh starts one in docker).
TEST_URI = os.environ.get("NOVA_TEST_DATABASE",
                          "mongodb://127.0.0.1:27118/?replicaSet=rs0&directConnection=true")

# Every test still has databases of its own, but a test process makes them once and hands them on: making a database
# means dozens of collections and index files, seconds a test and thousands of files on the server. A test asks for
# a new database as the hub does (``nova_<random>``: NOVA_DATABASE_NAME, scratch_store, Hub(None)); each name
# it uses is given one of this process's databases instead, and after the test each is put back as it was handed
# out, in place: an empty one emptied, a prepared hub's (below) given back its documents. Its collections and
# indexes are kept; no test sees what another left.
_PREFIX = f"pht{os.getpid()}"
_RANDOM = re.compile(r"nova_[0-9a-f]{12}")
_EMPTY_MD5 = "d41d8cd98f00b204e9800998ecf8427e"
_DATABASES: set = set()   # every database this process made: dropped when it ends
_BASELINE: dict = {}      # database -> (snapshot it is put back to, or None for empty; dbHash of that state)
_TEST: dict = {}          # this test's: random name -> database given, "used" -> databases to put back


def _db(name: str):
    from nova.store import client_for
    return client_for(TEST_URI)[name]


def _hashes(name: str) -> dict:
    return _db(name).command("dbHash")["collections"]


def _put_back(name: str) -> None:
    """``name`` as it was handed out: each collection that differs (one dbHash says which) refilled or emptied."""
    snap, want = _BASELINE[name]
    db = _db(name)
    for coll, md5 in _hashes(name).items():
        if coll.startswith("system.") or md5 == want.get(coll, _EMPTY_MD5):
            continue
        db[coll].delete_many({})
        docs = snap[coll][0] if snap and coll in snap else None
        if docs:
            db[coll].insert_many(docs, ordered=False)
    if set(want) - set(db.list_collection_names()):  # the test dropped some (or all) of it: made again
        _fill(name, snap)


def _fill(name: str, snap: dict | None) -> None:
    """Make ``name`` hold ``snap`` (None: nothing), the state it is put back to after each test from now on."""
    db = _db(name)
    have = set(db.list_collection_names())
    for coll in have:
        if not coll.startswith("system."):
            db[coll].delete_many({})
    for coll, (docs, idx) in (snap or {}).items():
        if coll not in have:
            db.create_collection(coll)
        if idx:
            db[coll].create_indexes([pymongo.IndexModel(k, **o) for k, o in idx])
        if docs:
            db[coll].insert_many(docs, ordered=False)
    _BASELINE[name] = (snap, _hashes(name))


def _take(name: str) -> str:
    """Hand out database ``name`` to this test (made, empty, the first time)."""
    if name not in _DATABASES:
        _db(name).client.drop_database(name)  # one a process with this pid left
        _DATABASES.add(name)
        _BASELINE[name] = (None, {})
    _TEST["used"].append(name)
    return name


def _scratch() -> str:
    """An empty database for this test: the first of this process's not handed out yet."""
    k = 0
    while f"{_PREFIX}_s{k}" in _TEST["used"]:
        k += 1
    name = _take(f"{_PREFIX}_s{k}")
    if _BASELINE[name][0] is not None:  # it held a second copy of a prepared hub (snapshot_hub)
        _fill(name, None)
    return name


def _given(name: str) -> str:
    """The database a test that asked for ``name`` gets: a new name (``nova_<random>``) is one of the pool's."""
    if not _TEST or not _RANDOM.fullmatch(name):
        return name
    if name not in _TEST["names"]:
        _TEST["names"][name] = _TEST.pop("next", None) or _scratch()
    return _TEST["names"][name]


@pytest.fixture(scope="session", autouse=True)
def _databases():
    yield
    from nova.store import client_for
    for name in _DATABASES:
        client_for(TEST_URI).drop_database(name)


@pytest.fixture(autouse=True)
def _database(monkeypatch, request):
    _TEST.update(names={}, used=[])
    monkeypatch.setenv("NOVA_DATABASE", TEST_URI)
    monkeypatch.setenv("NOVA_DATABASE_NAME", _scratch())  # the name itself: a subprocess opens it too
    import nova.store as st
    real = st.Store.__init__

    def given(self, uri=None, database=None, **k):
        real(self, uri, database, **k)
        if _given(self.name) != self.name:
            real(self, uri, _given(self.name), **k)
    monkeypatch.setattr(st.Store, "__init__", given)
    try:
        yield
        for name in dict.fromkeys(_TEST["used"]):  # every workflow any test walked: one item from start to finish
            one_item_per_run(_db(name))
            if not request.node.get_closest_marker("own_shapes"):  # and nothing stored that db.py does not name
                stored_as_written_down(name)
    finally:
        used, _ = _TEST.pop("used"), _TEST.clear()
        for name in dict.fromkeys(used):
            _put_back(name)


def one_item_per_run(db) -> None:
    """Each run that has its item has that one item at the top (one key, one history), and every other piece of
    work on it (parallel steps, a step once per person) is a child of it. Notices and sponsor holds are apart."""
    for run in db.runs.find({"item": {"$type": "string"}}, {"item": 1}):
        top = [r["_id"] for r in db.items.find({"run_id": run["_id"], "parent_id": None,
                                                 "kind": {"$nin": ["notice", "hold"]}}, {"_id": 1})]
        assert top == [run["item"]], f"run {run['_id']}: top items {top}, not its one item {run['item']}"
        stray = db.items.count_documents({"run_id": run["_id"], "parent_id": {"$nin": [None, run["item"]]}})
        assert not stray, f"run {run['_id']}: {stray} child item(s) of another item"


_KEYS = [{"$project": {"k": {"$objectToArray": "$$ROOT"}}}, {"$unwind": "$k"}, {"$group": {"_id": "$k.k"}}]
_READ: set = set()  # (collection, dbHash of its documents): documents already read, by any test of this process


def stored_as_written_down(name: str) -> None:
    """Every collection in the database ``name``, and every field of its documents, is one ``nova/db.py``
    names (``SHAPES``): the data model is what is written down there, and a field added in passing fails here.
    Only what a test changed is read (one dbHash says what); the same documents are not read twice.
    A test that stores documents of its own making, not the hub's, says so: ``@pytest.mark.own_shapes``."""
    from nova import db as model
    database = _db(name)
    for coll, md5 in _hashes(name).items():
        if coll.startswith(("system.", "files.")) or md5 == _EMPTY_MD5 or (coll, md5) in _READ:
            continue
        assert coll in model.SHAPES, f"the collection {coll} is not written down in nova/db.py (SHAPES)"
        extra = sorted({r["_id"] for r in database[coll].aggregate(_KEYS)} - model.fields(coll))
        assert not extra, f"{coll}: {', '.join(extra)} is not written down in nova/db.py (SHAPES)"
        _READ.add((coll, md5))


@pytest.fixture
def store():
    from nova.store import scratch_store
    return scratch_store()


# Installing a pack (and its demo) takes seconds of database round trips; the result is the same every time. So the
# first test that asks for a given hub builds it for real, in a database this process keeps for it, and its
# documents are kept (raw BSON, every collection and its indexes); after every test that used it, that database is
# put back to them, and the next test gets a new Hub object over it.
# NOVA_SNAPSHOTS (scripts/test-parallel.sh sets it, one directory per run): the copies are files there, so the shards
# of one run build each of them once between them (the first shard to need one builds it; the others wait for it).
_SNAPSHOTS: dict = {}


def _shared(key: str, make):
    """The copy under ``key``: from memory, else the run's shared directory, else ``make()`` (and kept)."""
    got = _SNAPSHOTS.get(key)
    if got is not None:
        return got, False
    where = os.environ.get("NOVA_SNAPSHOTS")
    if not where:
        got = _SNAPSHOTS[key] = make()
        return got, True
    import fcntl
    import pickle
    from bson.raw_bson import RawBSONDocument
    path = Path(where) / f"{key.replace(':', '-')}.pickle"
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            snap, out = pickle.loads(path.read_bytes())
            got = ({n: ([RawBSONDocument(d) for d in docs], idx) for n, (docs, idx) in snap.items()}, out)
            made = False
        else:
            got, made = make(), True
            snap = {n: ([bytes(d.raw) for d in docs], idx) for n, (docs, idx) in got[0].items()}
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(pickle.dumps((snap, got[1])))
            tmp.replace(path)
    _SNAPSHOTS[key] = got
    return got, made


def _snapshot(h) -> dict:
    from bson.codec_options import CodecOptions
    from bson.raw_bson import RawBSONDocument
    raw = CodecOptions(document_class=RawBSONDocument)
    snap = {}
    for name in h.db.db.list_collection_names():
        if name.startswith("system."):
            continue
        idx = [(list(i["key"].items()), {k: v for k, v in i.items() if k not in ("key", "v", "ns")})
               for i in h.db.db[name].list_indexes() if i["name"] != "_id_"]
        snap[name] = (list(h.db.db.get_collection(name, codec_options=raw).find()), idx)
    return snap


def _as_built(h, modules) -> None:
    """The hub's memory as the build left it: the modules it installed (in memory), no cached parse."""
    from nova import pack as packmod
    for name in modules:  # what install_module did in memory: the module's code runs in this hub
        packmod.add_module(h.pack, packmod.load_module(name))
    h._defs_reset()
    h._sealed_ok = set()
    h._subjects()



def _toml_value(v) -> str:
    """A TOML value (an inline table for a dict) for the settings of a connector in a test overlay."""
    import json
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{json.dumps(str(k))} = {_toml_value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(v)


def clinic_overlay(dest: Path | None = None, requires=("clinic>=1", "correspondence>=1")) -> str:
    """The path of Harbourview as a clinic with only ``requires`` (by default the clinic module and the correspondence
    module it shares messages with): overlays/harbourview as it is (its settings, people, agents, portal, calendar and
    demo), without the other modules it runs. A minimal clinic for tests that want nothing else installed. Written once
    into a directory named for what it holds, shared by every test process, or into ``dest`` (a directory the test
    owns and may edit: its ``clinic-only/`` is the overlay)."""
    import hashlib
    import re
    import shutil
    import tempfile
    src = Path(__file__).resolve().parent.parent / "overlays" / "harbourview"
    toml = (src / "pack.toml").read_text()
    toml, n = re.subn(r"(?m)^requires = \[[^\]]*\]", "requires = " + _toml_value(list(requires)), toml, count=1)
    assert n == 1
    demo = (src / "scripts" / "demo.py").read_text()
    shared = dest is None
    if shared:
        key = hashlib.sha256((toml + demo).encode()).hexdigest()[:16]
        dest = Path(tempfile.gettempdir()) / "nova-test-overlays" / f"clinic-only-{key}"
    d = Path(dest) / "clinic-only"
    if shared and (d / "pack.toml").exists():
        return str(d)
    d.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="stage-", dir=d.parent))
    (stage / "scripts").mkdir()
    (stage / "pack.toml").write_text(toml)
    (stage / "scripts" / "demo.py").write_text(demo)
    try:
        os.rename(stage, d)
    except OSError:  # another process wrote the same bytes first
        shutil.rmtree(stage, ignore_errors=True)
    return str(d)


def overlay_on(base_pack: str, modules=(), connectors=None) -> str:
    """The path of a copy of the test overlay ``base_pack`` that also runs ``modules`` and attaches ``connectors`` (a dict:
    connector id -> its settings table), written once into a directory named for what it holds, shared by every test
    process (the copy keeps the overlay's directory name: its scripts' ids start with it). A connector comes with an
    overlay, not by installing it on a running hub (connectors/<id>/)."""
    import hashlib
    import shutil
    import tempfile
    src = Path(base_pack)
    text = f"modules = {_toml_value(list(modules))}\n\n" + (src / "pack.toml").read_text() + "\n"  # top-level keys first
    for cid, table in (connectors or {}).items():
        text += f"[connectors.{cid}]\n" + "".join(f"{k} = {_toml_value(v)}\n" for k, v in table.items()) + "\n"
    d = Path(tempfile.gettempdir()) / "nova-test-overlays" / hashlib.sha256((str(src) + text).encode()).hexdigest()[:16] / src.name
    if not (d / "pack.toml").exists() or (d / "pack.toml").read_text() != text:
        stage = d.parent / f"{src.name}.{os.getpid()}"
        shutil.rmtree(stage, ignore_errors=True)
        shutil.copytree(src, stage, ignore=shutil.ignore_patterns("__pycache__"))
        (stage / "pack.toml").write_text(text)
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        try:
            os.rename(stage, d)
        except OSError:  # another process made it first
            shutil.rmtree(stage, ignore_errors=True)
    return str(d)


def snapshot_hub(key: str, pack: str, build, modules=(), *, result: bool = False):
    """A new Hub with ``pack``, as ``build(hub)`` leaves it: built once under ``key``, then put back after each test.
    ``modules``: the modules ``build`` installs (install_module), which a later hub loads again. ``result``: return
    ``(hub, what build returned)``; the value is kept with the copy, so it must be plain data (ids, refs)."""
    name = f"{_PREFIX}_{re.sub(r'[^a-z0-9]', '_', key)}"
    if name in _TEST["used"]:  # a second hub of the same kind in one test: an empty database, filled
        name = _scratch()
        _TEST["used"].pop()
        got, _ = _shared(key, lambda: pytest.fail(f"{key} is built in its own database first"))
    elif name in _DATABASES and _BASELINE[name][0] is not None:
        got = _shared(key, None)[0]
    else:
        got = None
    _TEST["next"] = _take(name)
    out = []
    if got is None:  # this process has not got it yet: build it, or take the run's copy
        def make():
            out.append(build(h))
            return _snapshot(h), copy.deepcopy(out[0])
        h = Hub(None, pack=pack)
        got, made = _shared(key, make)
        if made:
            _BASELINE[name] = (got[0], _hashes(name))
            return (h, out[0]) if result else h
        _fill(name, got[0])
    elif _BASELINE[name][0] is not got[0]:
        _fill(name, got[0])
        h = None
    else:
        h = None
    if h is None:
        h = Hub(None, pack=pack)
    else:
        h._defs_reset()
    _as_built(h, modules)
    return (h, copy.deepcopy(got[1])) if result else h


def snapshot_onto(h, key: str, build, modules=()):
    """``h`` (a hub fixture just made) as ``build(h)`` leaves it, from a copy after the first time. What ``build``
    returns is kept with the copy (plain data: ids, refs) and returned. Its database is put back to ``h``'s own
    starting state after the test."""
    out = []

    def make():
        out.append(build(h))
        return _snapshot(h), copy.deepcopy(out[0])
    got, made = _shared(key, make)
    if made:
        return out[0]
    snap, _ = _BASELINE[h.db.name]
    db = h.db.db
    for coll in db.list_collection_names():
        if not coll.startswith("system.") and coll not in got[0]:
            db[coll].delete_many({})
    for coll, (docs, idx) in got[0].items():
        db[coll].delete_many({})
        if idx and not (snap and coll in snap and snap[coll][1] == idx):
            db[coll].create_indexes([pymongo.IndexModel(k, **o) for k, o in idx])
        if docs:
            db[coll].insert_many(docs, ordered=False)
    _as_built(h, modules)
    return copy.deepcopy(got[1])


def openteams_demo(monkeypatch):
    """OpenTeams as its demo leaves it, under the one snapshot key ``pm:openteams``: every file that wants it calls
    this, so whichever runs first on a worker builds the same demo (no internet switch in the environment, no tool
    list kept from an earlier test)."""
    from nova import web_access
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.delenv(web_access.ENV, raising=False)
    web_access.forget_tools()
    return snapshot_hub("pm:openteams", "openteams", lambda h: h.install("openteams", demo=True))


def _demo(h):
    h.install(clinic_overlay(), demo=True)


def _worked(h):
    _demo(h)
    run_all_local(h, log=quiet)


@pytest.fixture
def hub(monkeypatch, request):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.delenv("NOVA_ALLOW_EXTERNAL_MODELS", raising=False)
    if "worked" in request.fixturenames:  # the test wants the worked hub: copy that one, and worked() returns it
        h = snapshot_hub("worked", clinic_overlay(), _worked)
        h._test_worked = True
        return h
    return snapshot_hub("demo", clinic_overlay(), _demo)


@pytest.fixture
def worked(hub):
    """The demo hub after every agent has worked its inbox once."""
    assert getattr(hub, "_test_worked", False)
    return hub


# For the headless-Chrome tests: wait for what the page's script does a moment after an event (a frame, a fetch), by
# the condition and never by a clock. Rejects after ``tries`` looks (20 ms of the page's time apart) in words.
UNTIL_JS = """
const until = (fn, what, tries = 3000) => new Promise((go, no) => {
  let n = 0;
  const look = () => { if (fn()) go(); else if (++n > tries) no(new Error("timed out waiting for " + what)); else setTimeout(look, 20); };
  look();
});
"""


def M(hub, mid):
    return hub.member(mid)


def a_space(hub) -> str:
    """The reference (``WikiSpace/<id>``) of a wiki space for a page to be owned by: the first one there is, or one made."""
    found = hub.records.search("WikiSpace", limit=1)
    if found:
        return f"WikiSpace/{found[0]['id']}"
    made = hub.create_record({"id": "hub", "kind": "automation", "name": "Nova", "status": "active"}, "WikiSpace", {"name": "Notes"})
    return f"WikiSpace/{made['id']}"


def run_of(hub, workflow_id):
    runs = [r for r in hub.engine.runs() if r["workflow_id"] == workflow_id]
    assert runs, f"no {workflow_id} run"
    return runs[0]


def visit_run(hub):
    """The demo's documented visit (Priya's): the appointment run whose visit has ended and is being written up."""
    runs = [r for r in hub.engine.runs(limit=1000) if r["workflow_id"] == "clinic-appointment-request"
            and r["steps"].get("end", {}).get("state") == "done"]
    assert runs, "no visit being documented"
    return runs[-1]


def claim_run(hub, run):
    """The visit's charge (a ChargeItem the signed visit made) and its clinic-visit-claim run: billing works on it."""
    ref = hub.engine.run(run["id"])["record"]
    kids = [k for k in hub.engine.children_of(ref) if k["ref"].startswith("ChargeItem/")]
    assert kids and kids[-1]["run"], f"no charge for {ref}"
    return kids[-1]["run"]


def item_for(hub, run, step_id, status=("open", "claimed")):
    row = hub.db.items.find_one({"run_id": run["id"], "step_id": step_id, "kind": {"$ne": "notice"},
                                 "status": {"$in": list(status)}}, sort="n")
    assert row, f"no open item for {step_id}"
    return row["id"]


def follow_up_run(hub, run):
    """The follow-up (a Task, walked by clinic-patient-follow-up) a lab result's review asked for: its run."""
    ref = hub.engine.run(run["id"])["record"]
    tasks = [t for t in hub.records.search("Task", limit=None) if (t.get("focus") or {}).get("reference") == ref]
    assert tasks, f"no follow-up for {ref}"
    (fu,) = hub.engine.runs(record=f"Task/{tasks[-1]['id']}")[:1]
    return fu


def pytest_collection_modifyitems(config, items):
    """NOVA_SHARD=i/n keeps every n-th test from the i-th: scripts/test-parallel.sh runs n shards at once."""
    shard = os.environ.get("NOVA_SHARD")
    if not shard:
        return
    i, n = (int(x) for x in shard.split("/"))
    keep = [t for k, t in enumerate(items) if k % n == i]
    config.hook.pytest_deselected(items=[t for t in items if t not in keep])
    items[:] = keep


KIT_MODULE = '''[module]
requires_core = "1.0"
id = "kits"
name = "Kits"
version = "1"
summary = "A test module: kits made of kits."

[[data_classes]]
id = "kits"
name = "Kits"
description = "Kits and what they are made of."

[grants.clinic-practice-manager]
read = ["kits"]
write = ["kits"]

[grants.clinic-nurse]
read = ["kits"]
'''

KIT_TYPE = '''id = "Kit"
key = "KIT"
label = "Kit"
plural = "Kits"
data_class = "kits"
title = "{code}"
summary = "A kit, made of other kits."

[[field]]
name = "code"
required = true

[[field]]
name = "bom"
label = "Made of"
type = "table"

[[field.column]]
name = "part"
label = "Part"
type = "reference"
target = ["Kit"]
rel = "made-of"
required = true
graph = { down = "Bill of materials", up = "Used in" }

[[field.column]]
name = "quantity"
type = "number"
required = true
above = 0

[[field.column]]
name = "note"

[[field.column]]
name = "checked"
type = "datetime"
'''


def kit_module(hub, monkeypatch, tmp_path):
    """A module of our own, installed: Kit, whose table (``bom``) names other kits through a graph column."""
    import shutil
    from nova import pack as packmod
    d = tmp_path / "modules"
    shutil.copytree(packmod.MODULES_DIR, d)
    (d / "kits" / "types").mkdir(parents=True)
    (d / "kits" / "module.toml").write_text(KIT_MODULE)
    (d / "kits" / "types" / "Kit.toml").write_text(KIT_TYPE)
    monkeypatch.setattr(packmod, "MODULES_DIR", d)
    hub.approve_module_code(M(hub, "dr-amara"), "kits")
    hub.install_module(M(hub, "rana"), "kits")
    return hub.record_type("Kit")


def kit(hub, code, *rows, by="rana"):
    """A kit, made of (Kit record, quantity) rows."""
    return hub.create_record(M(hub, by), "Kit", {"code": code,
                                                 "bom": [{"part": f"Kit/{k['id']}", "quantity": q} for k, q in rows]})
