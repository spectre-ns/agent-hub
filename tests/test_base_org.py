"""The base organization (``base/``, ``base = "base"``) and an overlay's ``requires``: an overlay stands on the shared
base with no pack under it, installs the modules it requires (id and least version) first, and names its
``[[subjects]]`` types from them. The fixtures: tests/packs/base-modules (``gadgets``, ``tags``)."""

import shutil
from pathlib import Path

import pytest

from nova import pack as packmod
from nova.hub import Hub

ROOT = Path(__file__).resolve().parent.parent
MODS = Path(__file__).parent / "packs" / "base-modules"
SUBJECT = '\n[[subjects]]\ntype = "Gadget"\nlabel = "Gadget"\nplural = "Gadgets"\npath = "gadgets"\n' \
          'registered_event = "gadget.registered"\nregister_label = "Register a gadget"\n'


@pytest.fixture(autouse=True)
def modules_on_offer(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setattr(packmod, "MODULES_DIR", MODS)


def _overlay(where: Path, head: str = 'requires = ["gadgets>=2"]\n', practice: str = "", subjects: str = SUBJECT,
             name: str = "shopfront") -> Path:
    d = where / name
    d.mkdir(parents=True)
    members = ('\n[[members]]\nid = "ola"\nname = "Ola Reid"\nroles = ["gadget-keeper"]\nowner = true\n')
    (d / "pack.toml").write_text(f'base = "base"\n{head}\n[practice]\nname = "Shopfront"\ntimezone = "America/Halifax"\n'
                                 f'escalation_role = "gadget-keeper"\n{practice}{subjects}{members}')
    return d


def test_the_base_organization_ships_with_nova_and_brings_no_types():
    d = packmod.find_base()
    assert d == ROOT / "base" and (d / "base.toml").exists()
    assert not (d / "types").exists() and not (d / "pack.py").exists()
    b = packmod.load_base()
    assert b.dir == d and b.version and b.practice["requires_core"] and b.requires == []
    assert b.digest == packmod.load_base().digest  # the same files read the same


@pytest.mark.parametrize("name", ["types", "lib", "scripts", "blocks"])
def test_a_base_with_types_or_code_is_refused(tmp_path, monkeypatch, name):
    base = tmp_path / "base"
    shutil.copytree(ROOT / "base", base)
    (base / name).mkdir()
    monkeypatch.setattr(packmod, "BASE_DIR", base)
    with pytest.raises(ValueError, match=f"brings no {name}"):
        packmod.find_base()
    d = _overlay(tmp_path / "client")
    with pytest.raises(ValueError, match=f"brings no {name}"):
        packmod.load(str(d), run_code=False)


def test_a_base_with_a_pack_py_or_subjects_is_refused(tmp_path, monkeypatch):
    base = tmp_path / "base"
    shutil.copytree(ROOT / "base", base)
    monkeypatch.setattr(packmod, "BASE_DIR", base)
    (base / "pack.py").write_text("X = 1\n")
    with pytest.raises(ValueError, match="brings no code"):
        packmod.find_base()
    (base / "pack.py").unlink()
    (base / "base.toml").write_text((ROOT / "base" / "base.toml").read_text() + SUBJECT)
    with pytest.raises(ValueError, match="names no subjects"):
        packmod.find_base()


def test_a_missing_base_organization_is_named(tmp_path, monkeypatch):
    monkeypatch.setattr(packmod, "BASE_DIR", tmp_path / "nowhere")
    with pytest.raises(FileNotFoundError, match="no base organization"):
        packmod.find_base()


def test_an_overlay_stands_on_the_base_with_the_modules_it_requires(tmp_path):
    d = _overlay(tmp_path)
    p = packmod.load(str(d), run_code=False)
    assert p.base == "base" and p.kind == "practice" and p.id == "shopfront"
    assert p.requires == ["gadgets"] and p.requires_version == {"gadgets": "2"}
    assert [m.id for m in p.modules] == ["gadgets"] and p.subject_type == "Gadget"
    assert p.role_ids() >= {"gadget-keeper"} and p.practice["requires_core"] == "1"  # the base's setting reaches it
    assert not p.type_sources and "Gadget" in p.modules[0].type_sources  # the types are the module's
    assert p.module is None and p.module_sha256 == ""


def test_the_overlay_s_digest_covers_the_base_too(tmp_path, monkeypatch):
    d = _overlay(tmp_path / "client")
    before = packmod.digest(d)
    base = tmp_path / "base"
    shutil.copytree(ROOT / "base", base)
    monkeypatch.setattr(packmod, "BASE_DIR", base)
    assert packmod.digest(d) == before
    (base / "base.toml").write_text((ROOT / "base" / "base.toml").read_text() + "\n# changed\n")
    assert packmod.digest(d) != before


def test_requires_merge_with_the_base_s_and_the_practice_table(tmp_path, monkeypatch):
    base = tmp_path / "base"
    shutil.copytree(ROOT / "base", base)
    (base / "base.toml").write_text((ROOT / "base" / "base.toml").read_text().replace(
        'version = "1"', 'version = "1"\nrequires = ["gadgets"]'))
    monkeypatch.setattr(packmod, "BASE_DIR", base)
    assert packmod.load_base().requires == ["gadgets"]
    d = _overlay(tmp_path / "client", head='requires = ["tags>=1", "gadgets>=2"]\n')
    p = packmod.load(str(d), run_code=False)
    # the base's and the overlay's, no module twice, the later least version kept; each installs, gadgets before tags
    assert sorted(p.requires) == ["gadgets", "tags"] and p.requires_version == {"gadgets": "2", "tags": "1"}
    assert sorted(m.id for m in p.modules) == ["gadgets", "tags"]
    why = packmod.module_reasons(p, ["gadgets", "tags"])
    assert ("requires", "shopfront") in why["tags"] and ("requires", "shopfront") in why["gadgets"]


def test_a_requires_in_the_practice_table_is_the_same_as_one_at_the_top(tmp_path):
    d = _overlay(tmp_path, head="", practice='requires = ["gadgets>=2"]\n')
    p = packmod.load(str(d), run_code=False)
    assert p.requires == ["gadgets"] and p.requires_version == {"gadgets": "2"}


def test_modules_is_still_an_alias_and_adds_to_requires(tmp_path):
    d = _overlay(tmp_path, head='requires = ["gadgets>=2"]\nmodules = ["tags"]\n')
    p = packmod.load(str(d), run_code=False)
    assert [m.id for m in p.modules] == ["gadgets", "tags"]
    why = packmod.module_reasons(p, ["gadgets", "tags"])
    assert ("overlay", "shopfront") in why["tags"] and ("requires", "shopfront") in why["gadgets"]


def test_a_module_older_than_the_overlay_asks_is_refused(tmp_path):
    d = _overlay(tmp_path, head='requires = ["gadgets>=3"]\n')
    with pytest.raises(ValueError, match=r"gadgets 2 \(needs 3 or later\)"):
        packmod.load(str(d), run_code=False)


def test_a_module_that_is_not_there_is_named(tmp_path):
    d = _overlay(tmp_path, head='requires = ["gadgets>=2", "nothere"]\n')
    with pytest.raises(FileNotFoundError, match="nothere"):
        packmod.load(str(d), run_code=False)


def test_a_malformed_requires_is_refused_in_words(tmp_path):
    d = _overlay(tmp_path, head='requires = ["Gadgets 2"]\n')
    with pytest.raises(ValueError, match="requires = 'Gadgets 2'"):
        packmod.load(str(d), run_code=False)


def test_a_subject_must_come_from_a_module_the_overlay_requires(tmp_path):
    d = _overlay(tmp_path, head="")  # requires nothing, so Gadget is defined nowhere
    with pytest.raises(ValueError, match=r"\[\[subjects\]\] Gadget: no record type of that name"):
        packmod.load(str(d), run_code=False)
    d2 = _overlay(tmp_path, head='requires = ["gadgets>=2"]\n', subjects=SUBJECT.replace("Gadget\"", "Gadgett\"", 1),
                  name="typo")
    with pytest.raises(ValueError, match="did you mean 'Gadget'"):
        packmod.load(str(d2), run_code=False)


def test_an_overlay_on_the_base_brings_no_code(tmp_path):
    d = _overlay(tmp_path)
    (d / "pack.py").write_text("ACTIONS = {}\n")
    with pytest.raises(ValueError, match="brings no pack.py"):
        packmod.load(str(d), run_code=False)


def test_an_overlay_can_not_stand_on_itself_as_the_base(tmp_path, monkeypatch):
    base = tmp_path / "base"
    shutil.copytree(ROOT / "base", base)
    monkeypatch.setattr(packmod, "BASE_DIR", base)
    (base / "pack.toml").write_text('base = "base"\n')
    with pytest.raises(ValueError, match="base names itself"):
        packmod.load(str(base), run_code=False)


def test_base_as_a_pack_name_is_still_a_pack_when_one_is_named_so(tmp_path, monkeypatch):
    """``base = "<pack>"`` is as it was: a pack on the packs directory is the base, and a base that is an overlay is
    refused."""
    monkeypatch.setattr(packmod, "MODULES_DIR", ROOT / "modules")  # the pack requires a shipped module
    d = tmp_path / "client" / "northside"
    d.mkdir(parents=True)
    (d / "pack.toml").write_text('base = "general-practice"\n[practice]\nname = "Northside"\n')
    p = packmod.load(str(d), run_code=False, run_modules=False)
    assert p.base == "general-practice" and p.subject_type == "Patient"
    over = tmp_path / "client" / "other"
    over.mkdir()
    (over / "pack.toml").write_text(f'base = "{d}"\n[practice]\nname = "Other"\n')
    with pytest.raises(ValueError, match="custom overlay itself"):
        packmod.load(str(over), run_code=False)


def test_an_overlay_on_the_base_installs_its_modules_and_runs(tmp_path):
    d = _overlay(tmp_path, head='requires = ["gadgets>=2", "tags>=1"]\n')
    state = tmp_path / "state"
    hub = Hub(state, pack=str(d))
    hub.install(str(d))
    assert hub.pack.base == "base" and hub.subject_types() == {"Gadget"}
    assert hub.db.get_setting("modules") == ["gadgets", "tags"]
    assert {r["id"] for r in hub.roles()} >= {"gadget-keeper"}
    assert hub.member("ola")["roles"] == ["gadget-keeper"]
    owner = hub.member("ola")
    g = hub.create_record(owner, "Gadget", {"name": "Dial", "serial": "G-1"})
    assert hub.records.read("Gadget", g["id"])["name"] == "Dial"
    # it opens again from its own database, the base and the modules as they were put into force
    again = Hub(state)
    assert again.pack_problem is None and not again.module_problems and again.pack.base == "base"
    assert [m.id for m in again.pack.modules] == ["gadgets", "tags"] and again.track.verify()["ok"]


def test_a_generated_list_adds_no_second_sidebar_entry_for_a_type_that_has_one(tmp_path):
    """The base organization's list of every type stays out of the sidebar where a subject or a shortcut already
    gives that type its entry; the types with none keep theirs."""
    from nova.web.server import App
    d = _overlay(tmp_path, head='requires = ["gadgets>=2", "tags>=1"]\n', practice='shortcuts = ["Tag"]\n')
    hub = Hub(tmp_path / "state", pack=str(d))
    hub.install(str(d))
    ola = hub.member("ola")
    assert {"base-gadget-list", "base-tag-list"} <= {v.id for v in hub.views_for(ola)}  # generated, in the hub's views
    side = App(hub, dev=False)._sidebar({"path": "/", "query": {}}, ola)
    assert 'href="/gadgets"' in side and 'href="/records/Tag"' in side  # the subject's entry, the shortcut's entry
    assert "/views/base-gadget-list" not in side and "/views/base-tag-list" not in side
