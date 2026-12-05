"""A thin root: a pack that is only the practice (its words, people, portal, calendar and subjects) over a domain
module it requires (``[practice] requires``), which holds the trade: the subject type, roles, data classes, grants,
workflows and code. Every setting of the root that names a role, a data class, a type or a workflow may name the
module's, the module's ``facts`` answers for its own subjects, and a root with no pack.py is reviewed, installed and
upgraded as one with code is. The fixtures: tests/packs/thin-root (marina) over tests/packs/thin-modules/kit."""

import shutil
from pathlib import Path

import pytest

from conftest import M, quiet
from nova import pack as packmod
from nova.hub import Denied, Hub, Invalid

HERE = Path(__file__).parent / "packs"
THIN = str(HERE / "thin-root")
FORM = {"content-type": "application/x-www-form-urlencoded"}


@pytest.fixture(autouse=True)
def modules_on_offer(monkeypatch):
    """The module a thin root names is found where the loader looks for modules."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setattr(packmod, "MODULES_DIR", HERE / "thin-modules")


@pytest.fixture
def marina():
    h = Hub(None, pack=THIN)
    h.install(THIN)
    return h


def _app(hub):
    from nova.web.server import App
    return App(hub, dev=True)


def test_a_thin_root_loads_over_the_module_it_requires():
    p = packmod.load(THIN)
    assert p.requires == ["kit"] and [m.id for m in p.modules] == ["kit"]
    # the root defines nothing of the trade itself; the module does
    assert p.roles == [] and p.data_classes == [] and set(p.grants) == {"kit-desk"} and not p.type_sources and p.workflow_sources == {}
    assert p.module is None and p.module_sha256 == "" and p.actions == {}
    assert {"kit-lead", "kit-worker"} <= p.role_ids() and p.record_types() == ["Widget"]
    assert p.subject_type == "Widget" and p.subject_decl("Widget/3")["path"] == "widgets"
    assert p.event_label("widget.registered") == "Widget registered"


def test_the_modules_facts_answer_for_its_subjects_and_the_core_s_take_over_for_others(marina):
    from_module = marina.facts({"resourceType": "Widget", "id": "w1", "serial": "S-1"})
    assert from_module == {"Kit says": "widget w1"}
    # the module says nothing of another type: the core shows that type's own ``fact = true`` fields instead
    assert marina.pack.facts({"resourceType": "Other", "id": "x"}) is None


def test_the_practice_s_facts_still_come_when_no_module_has_them():
    import types
    code = lambda fn: types.SimpleNamespace(facts=fn)  # noqa: E731
    root = packmod.load(THIN, run_code=False)
    root.module = code(lambda rec, **_: {"practice": rec["id"]})
    root.modules[0].module = code(lambda rec: None)
    assert root.facts({"id": "7"}) == {"practice": "7"}
    root.modules[0].module = code(lambda rec: {"module": 1})
    assert root.facts({"id": "7"}) == {"module": 1}  # a module's answer comes before the practice's
    root.modules[0].module = code(lambda rec: 1 / 0)
    assert root.facts({"id": "7"}) == {"practice": "7"}  # a facts that raises is cosmetic: the next is asked


def test_a_thin_root_installs_into_a_hub_with_its_module_first(marina):
    assert marina.db.get_setting("modules") == ["kit"]
    assert marina.pack.practice["escalation_role"] == "kit-lead" and marina.message_class == "kit-notes"
    assert {r["id"] for r in marina.roles()} >= {"kit-lead", "kit-worker", "kit-desk", "kit-online"}
    assert marina.member("wren")["roles"] == ["kit-worker"]
    assert marina.subject_types() == {"Widget"}
    install = [r for r in marina.db.events.find({"action": {"$in": ["practice.installed", "module.installed"]}})]
    assert [r["action"] for r in sorted(install, key=lambda r: r["seq"])] == ["practice.installed", "module.installed"]
    assert next(r for r in install if r["action"] == "practice.installed")["data"]["pack_py_sha256"] == ""


def test_a_thin_root_opens_again_from_its_own_database(tmp_path):
    state = tmp_path / "state"
    Hub(state, pack=THIN).install(THIN)
    again = Hub(state)
    assert again.pack.id == "marina" and again.pack_problem is None
    assert [m.id for m in again.pack.modules] == ["kit"] and again.module_problems == {}
    assert again.facts({"resourceType": "Widget", "id": "w2"}) == {"Kit says": "widget w2"}  # the module's code runs


def test_the_subject_pages_run_and_a_widget_is_registered(marina):
    app = _app(marina)
    dale = {"cookie": "nova_as=dale", "sec-fetch-site": "same-origin"}
    code, _, body = app.handle("GET", "/widgets", dale, b"")
    assert code == 200 and "Register a widget" in body.decode()
    code, headers, _ = app.handle("POST", "/widgets", {**dale, **FORM}, b"name=Bell&serial=S-9&phone=902+555+0100")
    assert code == 303 and headers["Location"].startswith("/widgets/")
    made = marina.records.read("Widget", headers["Location"].rsplit("/", 1)[1])
    assert made["name"] == "Bell"
    code, _, body = app.handle("GET", headers["Location"], dale, b"")
    page = body.decode()
    assert code == 200 and "Kit says" in page and f"widget {made['id']}" in page  # the module's facts head the page


def test_a_workflow_of_the_module_is_started_on_a_subject_and_done_by_the_module_s_role(marina):
    dale, wren = M(marina, "dale"), M(marina, "wren")
    w = marina.create_record(dale, "Widget", {"name": "Bell", "serial": "S-9", "phone": "902 555 0100"})
    run = marina.engine.start(dale, "kit-inspect", record=f"Widget/{w['id']}")
    item = marina.db.items.find_one({"run_id": run["id"], "status": {"$in": ["open", "claimed"]}})
    assert item["role"] == "kit-worker"
    with pytest.raises(Denied):  # the desk holds none of the worker's role
        marina.engine.complete(dale, item["id"], {"finding": "fine"})
    marina.engine.claim(wren, item["id"])
    marina.engine.complete(wren, item["id"], {"finding": "Sound"})
    assert marina.engine.run(run["id"])["status"] == "completed"


def test_the_workflow_editor_offers_the_module_s_roles_data_classes_and_skills(marina):
    app = _app(marina)
    cat = app._catalog()
    assert {"kit-lead", "kit-worker"} <= {r["id"] for r in cat["roles"]}
    assert {"widgets", "kit-notes"} <= {d["id"] for d in cat["data_classes"]}
    lee = {"cookie": "nova_as=lee", "sec-fetch-site": "same-origin"}
    code, _, body = app.handle("GET", "/workflows/new", lee, b"")
    assert code == 200 and "kit-worker" in body.decode()


def test_the_portal_names_the_module_s_workflow_and_subject(marina):
    from nova import portal
    assert portal.check_config(marina.pack) == []


def test_each_setting_of_the_root_that_names_a_module_s_thing_is_checked_against_the_module(tmp_path):
    """The names are checked, not waved through: a role or a workflow neither the root nor its module has is
    refused as it is for any pack."""
    def broken(edit):
        d = tmp_path / "thin"
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(THIN, d)
        (d / "pack.toml").write_text(edit((d / "pack.toml").read_text()))
        return packmod.load(str(d), run_code=False)
    with pytest.raises(ValueError, match="workflow"):
        broken(lambda t: t.replace('workflow = "kit-inspect"', 'workflow = "kit-nothing"'))
    with pytest.raises(FileNotFoundError, match="kit-missing"):
        broken(lambda t: t.replace('requires = ["kit"]', 'requires = ["kit-missing"]'))
    with pytest.raises(ValueError, match="Gadget"):
        broken(lambda t: t.replace('type = "Widget"\nlabel', 'type = "Gadget"\nlabel'))


def test_a_subject_naming_a_type_nobody_defines_is_refused_as_the_practice_loads(tmp_path, monkeypatch):
    """A practice's ``[[subjects]]`` name types, each defined by the practice itself or by a module it requires or
    names: one that nobody defines is refused when the practice loads, naming it, not only when the first page of it
    is asked for. (Here the portal names no workflow of the subject, so nothing else would catch it.)"""
    d = tmp_path / "thin"
    shutil.copytree(THIN, d)
    toml = (d / "pack.toml").read_text()
    portal = toml.index("[portal]")
    cut = toml[:portal] + toml[toml.index("[calendar]"):]  # no portal: nothing else names the subject's type
    (d / "pack.toml").write_text(cut)
    assert packmod.load(str(d), run_code=False).subject_type == "Widget"  # the module's type, as it is
    (d / "pack.toml").write_text(cut.replace('type = "Widget"\nlabel', 'type = "Gadget"\nlabel'))
    with pytest.raises(ValueError, match=r"\[\[subjects\]\] Gadget: no record type of that name is defined by the "
                                         r"practice or by any module it requires or names"):
        packmod.load(str(d), run_code=False)
    # a second subject is checked as the first is; a near miss is offered
    (d / "pack.toml").write_text(cut + '\n[[subjects]]\ntype = "Widgit"\nlabel = "Widgit"\n')
    with pytest.raises(ValueError, match=r"Widgit: no record type.*did you mean 'Widget'"):
        packmod.load(str(d), run_code=False)
    # an overlay on a shipped pack is held to it too
    (tmp_path / "northside").mkdir()
    (tmp_path / "northside" / "pack.toml").write_text(
        'base = "general-practice"\n[[subjects]]\ntype = "Patient"\n[[subjects]]\ntype = "Boat"\n')
    real = Path(__file__).resolve().parent.parent / "modules"   # general-practice runs the clinic module
    monkeypatch.setattr(packmod, "MODULES_DIR", real)
    with pytest.raises(ValueError, match="Boat: no record type"):
        packmod.load(str(tmp_path / "northside"), run_code=False, run_modules=False)


# ------------------------------------------------------------------------------------- review, digest, upgrade
def test_a_root_with_no_code_is_reviewed_and_upgraded_like_one_with_code(marina, tmp_path, monkeypatch):
    lee, kai = M(marina, "lee"), M(marina, "kai")
    p = marina.pack
    assert p.module_sha256 == "" and p.digest
    # the root as installed is the one in force: nothing to upgrade, nothing to review into force
    with pytest.raises(Invalid, match="is the one in force"):
        marina.upgrade_pack(lee)
    # the reviewed record carries the digest and an empty code hash
    data = marina.review_pack(lee)
    assert data["pack_py_sha256"] == "" and data["digest"] == p.digest
    # a root changed on disk (a copy: the fixture stays as it is) is a new digest, reviewed by one owner and put into
    # force by the other, with no pack.py anywhere in it
    copy = tmp_path / "thin"
    shutil.copytree(THIN, copy)
    (copy / "pack.toml").write_text((copy / "pack.toml").read_text().replace("Marina Kit Shop", "Marina Kit Shop Ltd"))
    marina.db.set_setting("pack", str(copy))
    changed = packmod.load(str(copy), run_code=False)
    assert changed.digest != p.digest and not (copy / "pack.py").exists()
    with pytest.raises(Denied, match="has not been reviewed by another"):
        marina.upgrade_pack(kai)
    marina.review_pack(lee)
    done = marina.upgrade_pack(kai)
    assert done is not None
    assert marina.db.get_setting("practice")["name"] == "Marina Kit Shop Ltd"
    assert marina._pack_in_force()["digest"] == changed.digest and marina._pack_in_force()["pack_py_sha256"] == ""


def test_a_root_with_no_code_opens_with_no_problem_about_code(tmp_path):
    state = tmp_path / "state"
    Hub(state, pack=THIN).install(THIN)
    again = Hub(state)
    assert again.pack_problem is None and again.pack.module is None


# ------------------------------------------------------------------------------------------------- an overlay
def test_an_overlay_on_a_thin_root_loads(tmp_path):
    d = tmp_path / "harbour"
    d.mkdir()
    (d / "pack.toml").write_text(f'base = "{THIN}"\n[practice]\nname = "Harbour Kit Shop"\n')
    p = packmod.load(str(d), run_code=False)
    assert p.base and p.practice["name"] == "Harbour Kit Shop" and p.requires == ["kit"]
    assert [m.id for m in p.modules] == ["kit"] and p.subject_type == "Widget" and "kit-lead" in p.role_ids()
    full = packmod.load(str(d))  # and with the module's code run
    assert full.facts({"resourceType": "Widget", "id": "z"}) == {"Kit says": "widget z"}


def test_a_grant_the_root_gives_a_module_s_role_is_taken_back_when_a_reviewed_upgrade_drops_it(marina, tmp_path):
    """The root's own grants (here, on the module's role and data class) are the root's to give and to drop; the
    module's grants to the same role stay."""
    lee, kai = M(marina, "lee"), M(marina, "kai")
    held = lambda: {tuple(t) for t in marina.authz.read()}  # noqa: E731
    root_grant = ("data_class:kit-notes", "reader", "role:kit-desk#assignee")
    module_grant = ("data_class:widgets", "reader", "role:kit-desk#assignee")
    assert root_grant in held() and module_grant in held()
    copy = tmp_path / "thin"
    shutil.copytree(THIN, copy)
    toml = copy / "pack.toml"
    toml.write_text(toml.read_text().replace('[grants.kit-desk]\nread = ["kit-notes"]\n', ""))
    marina.db.set_setting("pack", str(copy))
    marina.review_pack(lee)
    marina.upgrade_pack(kai)
    assert root_grant not in held() and module_grant in held()


def test_a_root_that_gains_code_after_it_was_reviewed_without_any_does_not_run_it(tmp_path):
    """A root installed with no pack.py has an empty code hash sealed; a pack.py that turns up later is code nobody
    reviewed: it is not run, and the hub says so until the owners review and upgrade."""
    state, root = tmp_path / "state", tmp_path / "root"
    shutil.copytree(THIN, root)
    Hub(state, pack=str(root)).install(str(root))
    (root / "pack.py").write_text("def facts(rec):\n    return {'Root says': 'hello'}\n")
    again = Hub(state)
    assert again.pack_problem and again.pack.module is None
