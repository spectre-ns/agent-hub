"""Connectors: what comes from outside Nova attaches to a practice's overlay and is not a module in its stack
(``nova/connectors.py``). The fixture is tests/packs/connectors/beacon (invented, neutral) over the kit module of
tests/packs/thin-modules, attached to a copy of the thin root (tests/packs/thin-root) in each test."""

import shutil
from pathlib import Path

import pytest

from nova import connectors as conn
from nova import pack as packmod
from nova.hub import Hub

HERE = Path(__file__).parent / "packs"
ROOT = Path(__file__).resolve().parent.parent
IGNORE = shutil.ignore_patterns("__pycache__")


@pytest.fixture(autouse=True)
def places(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setattr(packmod, "MODULES_DIR", HERE / "thin-modules")
    monkeypatch.setattr(conn, "CONNECTORS_DIRS", [HERE / "connectors"])


def _overlay(tmp_path, attach: str = 'connectors = ["beacon"]\n', name: str = "marina") -> Path:
    """A copy of the thin root with ``attach`` on top of its pack.toml (top-level keys come before any table)."""
    d = tmp_path / "overlays" / name
    shutil.copytree(HERE / "thin-root", d, ignore=IGNORE)
    (d / "pack.toml").write_text(attach + (d / "pack.toml").read_text())
    return d


def _connector(tmp_path, edit=None) -> Path:
    """A copy of the beacon connector in a directory of its own, found there; ``edit(dir)`` changes it."""
    top = tmp_path / "outside"
    shutil.copytree(HERE / "connectors" / "beacon", top / "beacon", ignore=IGNORE)
    if edit:
        edit(top / "beacon")
    conn.CONNECTORS_DIRS[:] = [top]
    return top / "beacon"


def _sed(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


# ------------------------------------------------------------------------------------------------ the loader
def test_a_connector_loads_as_a_connector_not_a_module():
    c = conn.load_connector("beacon")
    assert c.kind == "connector" and c.id == "beacon" and c.requires == ["kit"] and c.subjects == []
    assert set(c.type_sources) == {"BeaconSignal"} and set(c.workflow_sources) == {"beacon-follow"}
    assert set(c.skills) == {"beacon-note"} and set(c.view_sources) == {"beacon-signals"}
    assert set(c.extensions) == {("type", "Widget")}
    assert set(c.actions) == {"beacon.ping"} and set(c.ticks) == {"beacon.sync"} and set(c.panels) == {"beacon.state"}
    assert set(c.pages) == {"beacon.stand-in"} and set(c.outside) == {"beacon-signals"}
    assert c.actions["beacon.ping"](None, None, None, None, None) == {"said": "PING!"}  # its lib/ ran
    assert {r["id"] for r in c.roles} == {"beacon-reader"} and c.event_label("beacon.synced") == "Beacons synced"
    # read without running its code: definitions only
    r = conn.load_connector("beacon", run_code=False)
    assert r.module is None and r.actions == {} and set(r.type_sources) == {"BeaconSignal"}


def test_a_connector_is_found_in_the_connector_directories_and_never_in_the_modules(tmp_path, monkeypatch):
    assert conn.find("beacon") == (HERE / "connectors" / "beacon").resolve()
    assert conn.find(str(HERE / "connectors" / "beacon")) == (HERE / "connectors" / "beacon").resolve()
    with pytest.raises(FileNotFoundError):
        conn.find("kit")  # a module is not a connector
    with pytest.raises(FileNotFoundError):
        packmod.load_module("beacon")  # nor a connector a module
    other = tmp_path / "other"
    shutil.copytree(HERE / "connectors" / "beacon", other / "beacon", ignore=IGNORE)
    monkeypatch.setattr(conn, "CONNECTORS_DIRS", [HERE / "connectors", other])
    with pytest.raises(ValueError, match="more than one place"):
        conn.find("beacon")
    assert conn.find(str(other / "beacon")) == (other / "beacon").resolve()  # by path, the one meant


def test_the_repository_directory_and_the_environment_name_where_connectors_are_found():
    import os
    import subprocess
    import sys
    code = "from nova import connectors; print(*connectors.CONNECTORS_DIRS, sep='\\n')"
    env = {k: v for k, v in os.environ.items() if k != "NOVA_CONNECTORS"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.stdout.split() == [str(ROOT / "connectors")], out.stderr
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**env, "NOVA_CONNECTORS": "/a:/b"},
                         capture_output=True, text=True)
    assert out.stdout.split() == ["/a", "/b", str(ROOT / "connectors")], out.stderr


def test_a_connector_names_its_needs_not_its_requires(tmp_path):
    _connector(tmp_path, lambda d: _sed(d / "connector.toml", 'needs = ["kit"]', 'requires = ["kit"]'))
    with pytest.raises(ValueError, match="says needs, not requires"):
        conn.load_connector("beacon", run_code=False)


@pytest.mark.parametrize("path, old, new, message", [
    ("workflows/beacon-follow.toml", 'id = "beacon-follow"', 'id = "follow"', "workflow ids start with 'beacon-'"),
    ("views/beacon-signals.toml", 'id = "beacon-signals"', 'id = "signals"', "view ids start with 'beacon-'"),
    ("skills/beacon-note.toml", 'id = "beacon-note"', 'id = "note"', "skill ids start with 'beacon-'"),
    ("types/BeaconSignal.toml", 'id = "BeaconSignal"', 'id = "Signal"', "type ids start with the connector's name"),
    ("connector.toml", 'id = "beacon"\nname', 'id = "beacon2"\nname', "calls itself beacon2"),
])
def test_a_connector_s_own_definitions_carry_its_name(tmp_path, path, old, new, message):
    _connector(tmp_path, lambda d: _sed(d / path, old, new))
    with pytest.raises(ValueError, match=message):
        conn.load_connector("beacon", run_code=False)


def test_a_connector_s_hook_ids_start_with_its_id(tmp_path):
    _connector(tmp_path, lambda d: _sed(d / "pack.py", '"beacon.sync"', '"other.sync"'))
    with pytest.raises(ValueError, match="must start with the module's id and a dot"):
        conn.load_connector("beacon")


def test_a_connector_adds_no_subjects(tmp_path):
    _connector(tmp_path, lambda d: (d / "connector.toml").write_text(
        (d / "connector.toml").read_text() + '\n[[subjects]]\ntype = "Widget"\n'))
    with pytest.raises(ValueError, match="adds to a practice"):
        conn.load_connector("beacon", run_code=False)


def test_a_connector_s_files_are_held_to_the_digest_that_was_reviewed(tmp_path):
    d = _connector(tmp_path)
    c = conn.load_connector("beacon")
    assert conn.load_connector("beacon", expect_sha256=c.module_sha256, expect_digest=c.digest).digest == c.digest
    (d / "lib" / "helper.py").write_text("def shout(word):\n    return 'changed'\n")
    with pytest.raises(packmod.ModuleChanged, match="not the ones that were reviewed"):
        conn.load_connector("beacon", expect_digest=c.digest)
    with pytest.raises(packmod.ModuleChanged, match="not the code that was installed"):
        conn.load_connector("beacon", expect_sha256=c.module_sha256)
    _sed(d / "views" / "beacon-signals.toml", "Signals", "Things")  # a definition, not code: the digest sees it
    with pytest.raises(packmod.ModuleChanged, match="not the ones that were reviewed"):
        conn.load_connector("beacon", expect_digest=c.digest, run_code=False)


# ------------------------------------------------------------------------------------------------ attaching
def test_an_overlay_attaches_a_connector_by_name(tmp_path):
    p = packmod.load(str(_overlay(tmp_path)))
    assert [c.id for c in p.connectors] == ["beacon"] and [m.id for m in p.modules] == ["kit"]
    assert p.all_parts()[-1].id == "beacon" and p.connector_settings == {}
    assert {"beacon-reader", "kit-lead"} <= p.role_ids() and "beacon-note" in p.all_skills()
    assert p.actions["beacon.ping"] and "beacon.sync" in p.ticks and "beacon.state" in p.panels
    assert "beacon.stand-in" in p.pages and p.outside["beacon-signals"]
    assert p.event_label("beacon.synced") == "Beacons synced"
    # a connector is not in the stack: nothing requires it, and it is not among the modules
    assert "beacon" not in p.requires and all(m.kind == "module" for m in p.modules)
    assert p.connectors[0].kind == "connector"


def test_an_overlay_gives_a_connector_its_settings_as_a_table(tmp_path):
    p = packmod.load(str(_overlay(tmp_path, attach="")), run_code=False)
    assert p.connectors == []  # the connector is not attached unless the overlay names it
    root = _overlay(tmp_path, attach='', name="withsettings")
    (root / "pack.toml").write_text((root / "pack.toml").read_text() + '\n[connectors.beacon]\nsite = "north"\nlimit = 3\n')
    p = packmod.load(str(root))
    assert [c.id for c in p.connectors] == ["beacon"]
    assert p.connector_settings == {"beacon": {"site": "north", "limit": 3}}
    assert conn.settings(p, "beacon") == {"site": "north", "limit": 3} and conn.settings(p, "other") == {}


@pytest.mark.parametrize("attach, message", [
    ('connectors = "beacon"\n', "connectors is a list"),
    ('connectors = ["beacon", "beacon"]\n', "names a connector twice"),
    ('connectors = ["Beacon!"]\n', "by id"),
    ('connectors = ["nothing-like-it"]\n', "no connector at nothing-like-it"),
    ('connectors = [3]\n', "by id"),
])
def test_a_badly_named_connector_is_refused_in_words(tmp_path, attach, message):
    with pytest.raises((ValueError, FileNotFoundError), match=message):
        packmod.load(str(_overlay(tmp_path, attach=attach)), run_code=False)


def test_a_table_of_settings_must_be_tables(tmp_path):
    root = _overlay(tmp_path, attach="")
    (root / "pack.toml").write_text((root / "pack.toml").read_text() + '\n[connectors]\nbeacon = 3\n')
    with pytest.raises(ValueError, match="connectors.beacon is a table"):
        packmod.load(str(root), run_code=False)


def test_a_connector_is_refused_by_an_overlay_without_the_modules_it_needs(tmp_path):
    _connector(tmp_path, lambda d: _sed(d / "connector.toml", 'needs = ["kit"]', 'needs = ["kit", "accounts"]'))
    with pytest.raises(ValueError, match=r"the connector beacon needs accounts, which the overlay does not require"):
        packmod.load(str(_overlay(tmp_path)), run_code=False)


def test_a_connector_is_refused_when_what_it_needs_is_too_old(tmp_path):
    _connector(tmp_path, lambda d: _sed(d / "connector.toml", 'needs = ["kit"]', 'needs = ["kit>=9"]'))
    with pytest.raises(ValueError, match=r"the connector beacon needs kit 1 \(needs 9 or later\)"):
        packmod.load(str(_overlay(tmp_path)), run_code=False)


def test_a_connector_may_not_have_a_modules_id(tmp_path, monkeypatch):
    modules = tmp_path / "modules"
    shutil.copytree(HERE / "thin-modules", modules, ignore=IGNORE)
    shutil.copytree(modules / "kit", modules / "beacon")
    (modules / "beacon" / "module.toml").write_text(
        '[module]\nid = "beacon"\nname = "Beacon"\nversion = "1"\nrequires_core = "1"\nrequires = []\n')
    shutil.rmtree(modules / "beacon" / "types"), shutil.rmtree(modules / "beacon" / "workflows")
    (modules / "beacon" / "pack.py").unlink()
    monkeypatch.setattr(packmod, "MODULES_DIR", modules)
    root = _overlay(tmp_path)
    _sed(root / "pack.toml", 'requires = ["kit"]', 'requires = ["kit", "beacon"]')
    with pytest.raises(ValueError, match="has the id of a module the practice has"):
        packmod.load(str(root), run_code=False)


def test_a_connector_adds_only_to_the_modules_it_needs(tmp_path, monkeypatch):
    modules = tmp_path / "modules"
    shutil.copytree(HERE / "thin-modules", modules, ignore=IGNORE)
    extra = modules / "extra"
    (extra / "types").mkdir(parents=True)
    (extra / "module.toml").write_text('[module]\nid = "extra"\nname = "Extra"\nversion = "1"\nrequires_core = "1"\n'
                                       'requires = []\n')
    (extra / "types" / "Gizmo.toml").write_text('id = "Gizmo"\nlabel = "Gizmo"\nextends = "Record"\n'
                                                '[[field]]\nname = "name"\nlabel = "Name"\ntype = "string"\n')
    monkeypatch.setattr(packmod, "MODULES_DIR", modules)
    root = _overlay(tmp_path)
    _sed(root / "pack.toml", 'requires = ["kit"]', 'requires = ["kit", "extra"]')

    def adds_to_gizmo(d):
        (d / "extends" / "types" / "Gizmo.toml").write_text('[[field]]\nname = "tag"\nlabel = "Tag"\ntype = "string"\n')
    _connector(tmp_path, adds_to_gizmo)
    # the overlay has the extra module, but the connector does not need it: refused
    with pytest.raises(ValueError, match=r"adds to the type Gizmo, which is the extra's: a connector adds only to "
                                         r"those of the modules it needs"):
        packmod.load(str(root), run_code=False)
    # once it needs it, it may
    _sed(tmp_path / "outside" / "beacon" / "connector.toml", 'needs = ["kit"]', 'needs = ["kit", "extra"]')
    assert [c.id for c in packmod.load(str(root), run_code=False).connectors] == ["beacon"]


def test_a_connector_may_not_add_to_what_no_module_it_needs_has(tmp_path):
    def adds(d):
        (d / "extends" / "types" / "Nothing.toml").write_text('[[field]]\nname = "x"\nlabel = "X"\ntype = "string"\n')
    _connector(tmp_path, adds)
    with pytest.raises(ValueError, match=r"adds to the type Nothing, which is no part of the practice's"):
        packmod.load(str(_overlay(tmp_path)), run_code=False)


def test_a_connector_may_not_add_to_the_overlay_s_own_definitions(tmp_path):
    root = _overlay(tmp_path)
    (root / "types").mkdir()
    (root / "types" / "Own.toml").write_text('id = "Own"\nlabel = "Own"\nextends = "Record"\n'
                                             '[[field]]\nname = "name"\nlabel = "Name"\ntype = "string"\n')

    def adds(d):
        (d / "extends" / "types" / "Own.toml").write_text('[[field]]\nname = "x"\nlabel = "X"\ntype = "string"\n')
    _connector(tmp_path, adds)
    with pytest.raises(ValueError, match=r"adds to the type Own, which is the practice's"):
        packmod.load(str(root), run_code=False)


def test_a_connector_may_not_add_what_the_practice_already_has(tmp_path):
    _connector(tmp_path, lambda d: _sed(d / "connector.toml", 'id = "beacon-reader"', 'id = "kit-lead"'))
    with pytest.raises(ValueError, match="roles kit-lead already exist"):
        packmod.load(str(_overlay(tmp_path)))


# ------------------------------------------------------------------------------------------------ in a hub
def _installed(tmp_path, attach='connectors = ["beacon"]\n'):
    root = _overlay(tmp_path, attach=attach)
    state = tmp_path / "state"
    hub = Hub(state, pack=str(root))
    hub.install(str(root))
    return state, root, hub


def test_an_installed_connector_brings_its_definitions_and_its_additions(tmp_path):
    _, _, hub = _installed(tmp_path)
    assert hub.db.get_setting("modules") == ["kit"] and hub.db.get_setting("connectors") == ["beacon"]
    assert hub._owner_of("type", "BeaconSignal") == "beacon" and hub._owner_of("workflow", "beacon-follow") == "beacon"
    assert hub._owner_of("skill", "beacon-note") == "beacon" and hub._owner_of("view", "beacon-signals") == "beacon"
    assert {r["id"] for r in hub.roles()} >= {"beacon-reader", "kit-lead"}
    widget = hub._def_row("type", "Widget")["source"]
    assert "beacon_state" in widget and "added by the beacon module" in widget  # what it adds to a module's type
    assert hub._owner_of("type", "Widget") == "kit"
    ev = hub.track.trusted({"action": "connector.installed"})
    assert [e["subject"] for e in ev] == ["connector:beacon"]
    assert ev[0]["data"]["digest"] == hub.pack.connectors[0].digest
    assert hub.module_requires("beacon") == ["kit"]  # its types stand on the module it needs
    assert hub.code_not_running("type", "BeaconSignal") is None
    assert hub.track.verify()["ok"]


def test_a_hub_opens_with_its_connector_running_as_reviewed(tmp_path):
    state, _, hub = _installed(tmp_path)
    again = Hub(state)
    assert again.connector_problems == {} and [c.id for c in again.pack.connectors] == ["beacon"]
    assert "beacon.ping" in again.pack.actions and "beacon.sync" in again.pack.ticks
    assert again.pack.connectors[0].digest == hub.pack.connectors[0].digest


def test_a_connector_that_changed_on_disk_is_not_run_until_reviewed(tmp_path):
    d = _connector(tmp_path)
    state, root, hub = _installed(tmp_path)
    (d / "lib" / "helper.py").write_text("def shout(word):\n    return 'changed'\n")
    again = Hub(state)
    assert "beacon" in again.connector_problems and "not run" in again.connector_problems["beacon"]
    assert "beacon.ping" not in again.pack.actions and again.pack.connectors[0].module is None
    assert "not the code that was installed" in again.code_not_running("type", "BeaconSignal") \
        or "beacon" in again.code_not_running("type", "BeaconSignal")
    assert "beacon connector" in again.provider_missing("beacon-signals")
    assert again.track.trusted({"action": "connector.refused"})
    assert Hub(state).connector_problems  # still, and said once on the track
    assert len(again.track.trusted({"action": "connector.refused"})) == 1


def test_a_connector_the_overlay_names_but_nobody_installed_is_left_out(tmp_path):
    state, root, hub = _installed(tmp_path, attach="")
    _sed(root / "pack.toml", 'requires_core = "1"', 'requires_core = "1"')  # the overlay file is read as it is
    (root / "pack.toml").write_text('connectors = ["beacon"]\n' + (root / "pack.toml").read_text())
    again = Hub(state)
    assert "never installed" in again.connector_problems["beacon"] and again.pack.connectors == []
    assert "beacon.ping" not in again.pack.actions


def test_the_connector_s_settings_are_pinned_with_the_overlay_s_own(tmp_path):
    root = _overlay(tmp_path, attach="")
    (root / "pack.toml").write_text((root / "pack.toml").read_text() + '\n[connectors.beacon]\nsite = "north"\n')
    state = tmp_path / "state"
    hub = Hub(state, pack=str(root))
    hub.install(str(root))
    assert hub.db.get_setting("pack_config")["connector_settings"] == {"beacon": {"site": "north"}}
    assert conn.settings(hub.pack, "beacon") == {"site": "north"}
    # the files then change: what was put into force holds until a reviewed upgrade
    _sed(root / "pack.toml", 'site = "north"', 'site = "south"')
    again = Hub(state)
    assert conn.settings(again.pack, "beacon") == {"site": "north"} and again.pack_problem


def test_a_changed_connector_is_reviewed_by_one_policy_owner_and_put_into_force_by_another(tmp_path):
    from conftest import M
    from nova.hub import Denied, Invalid
    d = _connector(tmp_path)
    state, root, hub = _installed(tmp_path)
    assert [(c["id"], c["changed"], c["running"]) for c in hub.connector_status()] == [("beacon", False, True)]
    # new code, and a new skill and a changed one on disk
    (d / "lib" / "helper.py").write_text("def shout(word):\n    return 'changed'\n")
    (d / "skills" / "beacon-extra.toml").write_text((d / "skills" / "beacon-note.toml").read_text()
                                                    .replace("beacon-note", "beacon-extra"))
    again = Hub(state)
    assert "beacon" in again.connector_problems and "beacon.ping" not in again.pack.actions
    (status,) = again.connector_status()
    assert status["changed"] and not status["running"] and status["reviewed_by"] == []
    owners = [m["id"] for m in again.members("person") if again.is_policy_owner(m)]
    assert len(owners) == 2
    with pytest.raises(Denied, match="has not been reviewed by another"):
        again.upgrade_connector(M(again, owners[1]), "beacon")
    again.approve_connector_code(M(again, owners[0]), "beacon")
    with pytest.raises(Denied, match="has not been reviewed by another"):
        again.upgrade_connector(M(again, owners[0]), "beacon")  # the reviewer does not also put it into force
    out = again.upgrade_connector(M(again, owners[1]), "beacon")
    assert out["connector"] == "beacon" and "skill beacon-extra" in out["added"]
    assert not again.connector_problems and \
        again.pack.actions["beacon.ping"](None, None, None, None, None) == {"said": "changed"}
    after = Hub(state)  # a later start runs the code that was reviewed and put into force
    assert after.connector_problems == {} and not after.connector_status()[0]["changed"]
    assert [e["subject"] for e in after.track.trusted({"action": "connector.upgraded"})] == ["connector:beacon"]
    assert after.track.verify()["ok"]
    with pytest.raises(Invalid, match="is the one in force"):
        after.upgrade_connector(M(after, owners[1]), "beacon")


def test_a_connector_the_overlay_names_later_is_reviewed_and_installed_by_two_policy_owners(tmp_path):
    from conftest import M
    from nova.hub import Denied
    state, root, hub = _installed(tmp_path, attach="")
    (root / "pack.toml").write_text('connectors = ["beacon"]\n' + (root / "pack.toml").read_text())
    again = Hub(state)
    assert "never installed" in again.connector_problems["beacon"]
    (status,) = again.connector_status()
    assert status["id"] == "beacon" and not status["running"] and status["installed"] is False
    owners = [m["id"] for m in again.members("person") if again.is_policy_owner(m)]
    with pytest.raises(Denied, match="has not been reviewed by another"):
        again.install_connector(M(again, owners[1]), "beacon")
    again.approve_connector_code(M(again, owners[0]), "beacon")
    again.install_connector(M(again, owners[1]), "beacon")
    assert not again.connector_problems and "beacon.ping" in again.pack.actions
    assert again._owner_of("type", "BeaconSignal") == "beacon" and "beacon_state" in again._def_row("type", "Widget")["source"]
    after = Hub(state)
    assert after.connector_problems == {} and [c.id for c in after.pack.connectors] == ["beacon"]
    assert after.db.get_setting("connectors") == ["beacon"] and after.track.verify()["ok"]


def test_a_connector_that_renames_a_type_keeps_its_records_through_the_upgrade(tmp_path):
    """``replaces_types`` in a connector's ``[connector]``: the upgrade turns each record of the old type into one of the
    new, in place (same id and key), and retires the old type."""
    from conftest import M
    d = _connector(tmp_path)
    state, root, hub = _installed(tmp_path)
    owners = [m["id"] for m in hub.members("person") if hub.is_policy_owner(m)]
    made = hub.create_record(M(hub, owners[0]), "BeaconSignal", {"name": "North light", "serial": "N-1", "strength": 3})
    old_ref, key = f"BeaconSignal/{made['id']}", hub.key_of(f"BeaconSignal/{made['id']}")
    for path in [d / "types" / "BeaconSignal.toml", d / "views" / "beacon-signals.toml"]:
        path.write_text(path.read_text().replace("BeaconSignal", "BeaconPing"))
    (d / "types" / "BeaconSignal.toml").rename(d / "types" / "BeaconPing.toml")
    _sed(d / "connector.toml", 'needs = ["kit"]', 'needs = ["kit"]\nreplaces_types = { BeaconPing = "BeaconSignal" }')
    again = Hub(state)
    again.approve_connector_code(M(again, owners[0]), "beacon")
    out = again.upgrade_connector(M(again, owners[1]), "beacon")
    assert out["retyped"] == {"BeaconPing": 1}
    new_ref = f"BeaconPing/{made['id']}"
    assert again.records.read("BeaconPing", made["id"])["resourceType"] == "BeaconPing"
    assert again.db.records.exists({"_id": new_ref}) and not again.db.records.exists({"_id": old_ref})
    assert again.key_of(new_ref) == key and again.renamed_type("BeaconSignal") == "BeaconPing"
    assert again.record_type("BeaconSignal") is None or again.record_type("BeaconSignal").id == "BeaconPing"
    assert again.track.verify()["ok"] and again.track.trusted({"action": "record.retyped"})
    assert not Hub(state).connector_problems


def test_nova_overlay_status_review_and_upgrade_cover_the_connectors(tmp_path, monkeypatch, capsys):
    from nova import cli
    d = _connector(tmp_path)
    state, root, hub = _installed(tmp_path)
    monkeypatch.setattr(cli, "build_hub", lambda args, pack=None: hub)
    monkeypatch.setattr(cli, "_need_overlay", lambda args: None)
    args = type("A", (), {"as_member": None})()
    cli.cmd_overlay_status(args)
    assert "connector beacon" in capsys.readouterr().out
    (d / "lib" / "helper.py").write_text("def shout(word):\n    return 'changed'\n")
    owners = [m["id"] for m in hub.members("person") if hub.is_policy_owner(m)]
    cli.cmd_overlay_status(args)
    assert "not reviewed yet" in capsys.readouterr().out
    args.as_member = owners[0]
    cli.cmd_overlay_review(args)
    assert "reviewed the beacon connector" in capsys.readouterr().out
    args.as_member = owners[1]
    cli.cmd_overlay_upgrade(args)
    assert "the beacon connector 1 is in force" in capsys.readouterr().out


def test_the_github_connector_is_found_as_a_connector_and_not_a_module(monkeypatch):
    monkeypatch.setattr(conn, "CONNECTORS_DIRS", [ROOT / "connectors"])
    c = conn.load_connector("github", run_code=False)
    assert c.kind == "connector" and c.id == "github" and c.requires == ["project-management"]
    assert set(c.type_sources) == {"GitHubPullRequest"} and set(c.extensions) >= {("type", "Issue")}
    monkeypatch.setattr(packmod, "MODULES_DIR", ROOT / "modules")
    with pytest.raises(FileNotFoundError):
        packmod.load_module("github")  # it is not a module any more
    p = packmod.load("openteams", run_code=False, run_modules=False)  # a shipped overlay attaches it, with its settings
    assert [c.id for c in p.connectors] == ["github"] and "github" in p.connector_settings
    assert "github" not in {m.id for m in p.modules}
    assert conn.settings(p, "github")["stand_in"] is True
