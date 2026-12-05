"""A module's data providers (its pack.py PROVIDERS) are loaded however the hub is made: from an overlay that lists the
module, from a module installed later, in a hub that starts afterwards; and a step that reads one that is not loaded
says why in words (never a bare TypeError)."""
import shutil

import pytest

from conftest import M

MODULE_TOML = '''[module]
requires_core = "1.0"
id = "shelf"
name = "Shelf"
version = "1"
summary = "A module with one data provider."
'''
PACK_PY = '''def provide_levels(engine, run, step, member):
    return [{"value": "a", "label": "Level A"}]


PROVIDERS = {"shelf-levels": provide_levels}
'''
FLOW = '''id = "shelf-check"
title = "Check the shelf"
summary = "One task that reads the module's data provider."
record = "Patient"

[trigger]
starters = ["clinic-physician"]

[start]
to = "open"
label = "Open"

[[state]]
id = "open"
label = "Open"
tone = "active"

[[state.work]]
id = "look"
title = "Look at the levels"
kind = "task"
role = "clinic-physician"
persons_only = true
context = ["provider:shelf-levels"]
instructions = "Read the levels."
[[state.work.fields]]
name = "note"
label = "Note"
type = "text"

[[edge]]
id = "done"
label = "Done"
from = "open"
to = "closed"

[[state]]
id = "closed"
label = "Closed"
tone = "done"
'''


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    """A module of its own, in a modules directory the test may edit; and an overlay on general-practice that lists it."""
    from nova import pack as packmod
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    mods = tmp_path / "modules"
    (mods / "shelf" / "workflows").mkdir(parents=True)
    for real in packmod.MODULES_DIR.iterdir():  # the shipped modules the practice requires stay findable
        if real.is_dir() and not (mods / real.name).exists():
            (mods / real.name).symlink_to(real)
    (mods / "shelf" / "module.toml").write_text(MODULE_TOML)
    (mods / "shelf" / "pack.py").write_text(PACK_PY)
    (mods / "shelf" / "workflows" / "shelf-check.toml").write_text(FLOW)
    for name in ("clinic", "correspondence"):  # the modules general-practice runs
        (mods / name).symlink_to(packmod.MODULES_DIR / name)
    monkeypatch.setattr(packmod, "MODULES_DIR", mods)
    overlay = tmp_path / "packs" / "northside"
    overlay.mkdir(parents=True)
    base = packmod.find("general-practice")
    (overlay / "pack.toml").write_text(f'base = "{base}"\nmodules = ["shelf"]\n[practice]\nname = "Northside"\n')
    return mods / "shelf", overlay


def _look(hub):
    """The task of the module's workflow, open for a physician, and the member who may do it."""
    from conftest import item_for
    who = M(hub, "dr-amara")
    run = hub.engine.start(who, "shelf-check", record="Patient/" + hub.records.search("Patient")[0]["id"])
    hub.engine.run(run["id"])
    return who, item_for(hub, run, "look")


def test_a_module_an_overlay_lists_brings_its_providers_to_the_hub_that_starts_later(shelf, tmp_path):
    """The overlay names the module; it is installed with the practice; a hub that opens the state afterwards (as
    serve and agents do) has its provider, and a step that reads it gets what it gives."""
    from nova.hub import Hub
    _, overlay = shelf
    state = tmp_path / "state"
    Hub(state, pack=str(overlay)).install(str(overlay), demo=True)
    hub = Hub(state)
    assert not hub.module_problems, hub.module_problems
    assert "shelf-levels" in hub.pack.providers
    who, iid = _look(hub)
    assert hub.engine.context(who, iid)["context"]["provider:shelf-levels"][0]["label"] == "Level A"


def test_a_module_installed_later_brings_its_providers(shelf, tmp_path):
    """Installed by `module install` on a practice that did not list it: its provider is in this hub, and in a hub
    that starts afterwards."""
    from nova.hub import Hub
    state = tmp_path / "state"
    hub = Hub(state, pack="general-practice")
    hub.install("general-practice", demo=True)
    assert "shelf-levels" not in hub.pack.providers
    hub.approve_module_code(M(hub, "dr-amara"), "shelf")
    hub.install_module(M(hub, "rana"), "shelf")
    assert "shelf-levels" in hub.pack.providers
    assert "shelf-levels" in Hub(state).pack.providers


def test_a_step_that_reads_a_provider_whose_module_changed_says_why(shelf, tmp_path):
    """The module's code changed after it was approved, so it does not run, and its provider is not loaded: reading
    it says that, with the module's name and what to do, not 'NoneType is not callable'."""
    from nova.hub import Hub, ProviderMissing
    code, overlay = shelf
    state = tmp_path / "state"
    Hub(state, pack=str(overlay)).install(str(overlay), demo=True)
    who, iid = _look(Hub(state))  # open while the module is still as approved
    (code / "pack.py").write_text(PACK_PY + "\n# edited after the review\n")
    hub = Hub(state)
    assert "shelf-levels" not in hub.pack.providers and "shelf" in hub.module_problems
    with pytest.raises(ProviderMissing) as why:
        hub.engine.context(who, iid)
    words = str(why.value)
    assert "data provider 'shelf-levels' is not loaded" in words and "the shelf module is not running" in words
    assert "reviews and upgrades it" in words


def test_a_provider_no_part_has_is_named_as_missing(shelf, tmp_path):
    """Nothing is wrong with any module; the step names a provider none has: the words say so and list what there is."""
    from nova.hub import Hub
    _, overlay = shelf
    hub = Hub(tmp_path / "state", pack=str(overlay))
    hub.install(str(overlay), demo=True)
    assert not hub.module_problems
    assert "no installed module or pack provides it" in hub.provider_missing("shelf-nothing")
    assert "shelf-levels" in hub.provider_missing("shelf-nothing")


# ------------------------------------------------------------------------------------- the real route, on a demo
def _served_demo(tmp_path, monkeypatch):
    """The harbourview demo, set up as `nova init --pack harbourview --demo` does and then opened as `serve` opens it
    (a hub on the state alone, no pack named), with a server on a free port. Returns the hub, its address and a token
    for a project lead."""
    import threading
    from http.server import ThreadingHTTPServer
    from nova.hub import Hub
    from nova.web.server import App, make_handler
    from test_web import token
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    state = tmp_path / "state"
    Hub(state, pack="harbourview").install("harbourview", demo=True)
    return state, Hub, App, make_handler, token, ThreadingHTTPServer, threading


def _open(hub, App, make_handler, ThreadingHTTPServer, threading):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(hub, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def test_the_record_page_of_a_sprint_with_open_work_opens_on_a_demo_served_as_serve_serves_it(tmp_path, monkeypatch):
    """The 500 seen on a demo hub: GET on the page of a sprint with open work. The project-management module's providers are in
    the hub opened on the state, and the page shows the work (its sprint choice reads project-management-sprints)."""
    from test_web import call
    state, Hub, App, make_handler, token, Server, threading = _served_demo(tmp_path, monkeypatch)
    hub = Hub(state)
    assert not hub.module_problems, hub.module_problems
    assert {"project-management-sprints", "project-management-sprint-issues"} <= set(hub.pack.providers)
    sprint = next(r for r in hub.records.search("Sprint", limit=None) if r.get("status") == "active")
    ref = f"Sprint/{sprint['id']}"
    run = next(r for r in hub.engine.runs(record=ref) if r["workflow_id"] == "project-management-sprint" and r["status"] == "running")
    from conftest import item_for
    # The demo has two projects and the private one's sprint comes first: its work is assigned to that project's lead,
    # and the lead of the other project is not in reach of it. Act as whoever the work is assigned to.
    lead = hub.db.items.find_one({"id": item_for(hub, run, "complete")})["assignee"]
    assert lead in {m["id"] for m in hub.active_holders("project-management-lead") if m["kind"] == "person"}
    ctx = hub.engine.context(M(hub, lead), item_for(hub, run, "complete"))
    assert "provider:project-management-sprints" in ctx["context"]
    httpd = _open(hub, App, make_handler, Server, threading)
    try:
        code, page = call(f"http://127.0.0.1:{httpd.server_port}", "GET", f"/records/{ref}", token(hub, lead))
    finally:
        httpd.shutdown()
    assert code == 200 and "Complete the sprint" in page


def test_the_record_page_of_a_sprint_whose_module_changed_opens_and_says_why(tmp_path, monkeypatch):
    """The module's pack.py changed after it was approved (a demo set up before an upgrade of Nova): it does not run,
    so its providers are not loaded. The page still opens (200), and says in words which module and what to do; the
    hub's start says so too."""
    import shutil
    from nova import pack as packmod
    from nova.hub import ProviderMissing
    from test_web import call
    mods = tmp_path / "modules"
    shutil.copytree(packmod.MODULES_DIR, mods, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(packmod, "MODULES_DIR", mods)
    state, Hub, App, make_handler, token, Server, threading = _served_demo(tmp_path, monkeypatch)
    (mods / "project-management" / "pack.py").write_text((mods / "project-management" / "pack.py").read_text() + "\n# changed since\n")
    hub = Hub(state)
    assert "project-management" in hub.module_problems and "project-management-sprints" not in hub.pack.providers
    sprint = next(r for r in hub.records.search("Sprint", limit=None) if r.get("status") == "active")
    ref = f"Sprint/{sprint['id']}"
    run = next(r for r in hub.engine.runs(record=ref) if r["workflow_id"] == "project-management-sprint" and r["status"] == "running")
    from conftest import item_for
    # The demo has two projects and the private one's sprint comes first: its work is assigned to that project's lead,
    # and the lead of the other project is not in reach of it. Act as whoever the work is assigned to.
    lead = hub.db.items.find_one({"id": item_for(hub, run, "complete")})["assignee"]
    assert lead in {m["id"] for m in hub.active_holders("project-management-lead") if m["kind"] == "person"}
    with pytest.raises(ProviderMissing, match="data provider 'project-management-sprints' is not loaded: the project-management module"):
        hub.engine.context(M(hub, lead), item_for(hub, run, "complete"))
    httpd = _open(hub, App, make_handler, Server, threading)
    try:
        code, page = call(f"http://127.0.0.1:{httpd.server_port}", "GET", f"/records/{ref}", token(hub, lead))
    finally:
        httpd.shutdown()
    assert code == 200 and "the project-management module is not running" in page and "reviews and upgrades it" in page


def test_the_command_line_says_a_module_is_not_running_when_it_opens_the_hub(tmp_path, monkeypatch, capsys):
    """verify, agents and serve open the hub through build_hub: a module whose code is not running is said on stderr."""
    from nova import cli, pack as packmod
    import shutil
    mods = tmp_path / "modules"
    shutil.copytree(packmod.MODULES_DIR, mods, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(packmod, "MODULES_DIR", mods)
    state, Hub, *_ = _served_demo(tmp_path, monkeypatch)
    (mods / "project-management" / "pack.py").write_text((mods / "project-management" / "pack.py").read_text() + "\n# changed since\n")
    capsys.readouterr()
    cli.main(["--state", str(state), "verify"])
    err = capsys.readouterr().err
    assert "warning: the project-management module is not running" in err and "reviews and upgrades it" in err
