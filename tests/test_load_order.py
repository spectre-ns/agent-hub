"""The install order is explicit: the modules a practice names, each after the ones it ``requires`` (whatever order
they are listed in), then the practice itself (the base organization with its overlay) last. A role or code
id two modules both bring still refuses the later one and leaves the practice as it was."""

from pathlib import Path

import pytest

from conftest import M
from nova import pack as packmod
from nova.hub import Hub, Invalid

TOML = """[module]
requires_core = "1"
id = "{id}"
name = "{id}"
version = "{version}"
summary = "A module of the load-order tests."
requires = {requires}

[[roles]]
id = "{role}"
name = "{role}"
description = "x"

[[data_classes]]
id = "{id}-data"
name = "{id}"
record_types = ["{type}"]

[grants.{role}]
read = ["{id}-data"]
write = ["{id}-data"]
policy_owner = true
member_admin = true
"""
TYPE = """id = "{type}"
label = "{type}"
plural = "{type}s"
data_class = "{id}-data"
extends = "Subject"
strict = true
title = "{{name}}"

[base]
identifier = "serial"
contact = "phone"
responsible = false

[[field]]
name = "serial"
label = "Serial"
type = "string"

[[field]]
name = "phone"
label = "Phone"
type = "string"

[[field]]
name = "name"
label = "Name"
type = "string"
required = true
match = true
"""


def make_module(root: Path, mid: str, *, requires=(), role=None, type=None, version="1") -> Path:
    """A small module ``mid`` in ``root`` with one role, one data class and one record type."""
    d = root / mid
    (d / "types").mkdir(parents=True)
    tid = type or mid.title().replace("-", "")
    fields = dict(id=mid, role=role or f"{mid}-lead", type=tid, version=version,
                  requires="[" + ", ".join(f'"{r}"' for r in requires) + "]")
    (d / "module.toml").write_text(TOML.format(**fields))
    (d / "types" / f"{tid}.toml").write_text(TYPE.format(**fields))
    return d


def make_root(where: Path, modules, *, extra: str = "", requires=()) -> Path:
    """A thin root over ``modules``: only the practice, and one owner."""
    d = where / "root"
    d.mkdir(parents=True, exist_ok=True)
    listed = "[" + ", ".join(f'"{m}"' for m in modules) + "]"
    reqs = "[" + ", ".join(f'"{m}"' for m in requires) + "]"
    (d / "pack.toml").write_text(
        f'base = "base"\nmodules = {listed}\n[practice]\nrequires_core = "1"\nid = "order"\nkind = "order"\nname = "Order"\n'
        f'timezone = "America/Halifax"\nrequires = {reqs}\n\n[[members]]\nid = "lee"\nname = "Lee Fraser"\n'
        f'roles = ["{modules[0]}-lead"]\nowner = true\n[[members]]\nid = "kai"\nname = "Kai Murray"\n'
        f'roles = ["{modules[0]}-lead"]\nowner = true\n'
        f'\n[[subjects]]\ntype = "{modules[0].title().replace("-", "")}"\nlabel = "Thing"\nplural = "Things"\n'
        f'path = "things"\n' + extra)
    return d


@pytest.fixture
def modules_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    d = tmp_path / "modules"
    d.mkdir()
    monkeypatch.setattr(packmod, "MODULES_DIR", d)
    return d


def installed(h, action):
    rows = sorted(h.db.events.find({"action": action}), key=lambda r: r["seq"])
    return rows


def test_modules_install_after_what_they_require_whatever_the_order_listed(tmp_path, modules_dir):
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", requires=["alpha"])
    make_module(modules_dir, "gamma", requires=["beta"])
    root = make_root(tmp_path, ["gamma", "beta", "alpha"])  # listed the wrong way round
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert [r["data"]["module"] for r in installed(h, "module.installed")] == ["alpha", "beta", "gamma"]
    # the definitions went in the same order, the practice's own (it has none here) after them
    types = [r["subject"] for r in installed(h, "type.installed")]
    assert types == ["type:Alpha", "type:Beta", "type:Gamma"]


def test_the_order_is_the_same_each_time(tmp_path, modules_dir):
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", requires=["alpha"])
    make_module(modules_dir, "delta")
    root = make_root(tmp_path, ["beta", "delta", "alpha"])
    runs = []
    for _ in range(2):
        h = Hub(None, pack=str(root))
        h.install(str(root))
        runs.append([r["subject"] for r in installed(h, "module.installed")])
    assert runs[0] == runs[1] == ["module:alpha", "module:beta", "module:delta"]


def test_the_practice_goes_in_after_every_module(tmp_path, modules_dir):
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", requires=["alpha"])
    root = make_root(tmp_path, ["beta", "alpha"], requires=["beta"])
    (root / "types").mkdir()
    (root / "types" / "Own.toml").write_text(
        'id = "Own"\nlabel = "Own"\nplural = "Owns"\ndata_class = "alpha-data"\nextends = "Alpha"\n'
        '[[field]]\nname = "mine"\ntype = "string"\n')
    h = Hub(None, pack=str(root))
    h.install(str(root))
    seq = {r["subject"]: r["seq"] for r in installed(h, "type.installed")}
    assert seq["type:Alpha"] < seq["type:Beta"] < seq["type:Own"]  # a type of the practice may extend a module's
    assert h.db.type_versions.find_one({"type_id": "Own"})["module"] == "" and h.db.type_versions.find_one({"type_id": "Beta"})["module"] == "beta"


def test_a_module_that_brings_a_role_another_module_has_is_refused_and_the_practice_stays_as_it_was(tmp_path, modules_dir):
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", role="alpha-lead")  # the role alpha has
    root = make_root(tmp_path, ["alpha"])
    h = Hub(None, pack=str(root))
    h.install(str(root))
    before = (h.db.get_setting("modules"), sorted(r["id"] for r in h.roles()), [m.id for m in h.pack.modules])
    h.approve_module_code(M(h, "kai"), "beta")
    with pytest.raises(Invalid, match="alpha-lead"):
        h.install_module(M(h, "lee"), "beta")
    assert (h.db.get_setting("modules"), sorted(r["id"] for r in h.roles()), [m.id for m in h.pack.modules]) == before
    assert not h.db.type_versions.find_one({"type_id": "Beta"})


def test_a_module_that_brings_a_type_another_module_has_is_refused_not_replaced(tmp_path, modules_dir):
    """Only the practice's overlay replaces a module's definition: another module's never does."""
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", type="Alpha")
    root = make_root(tmp_path, ["alpha"])
    h = Hub(None, pack=str(root))
    h.install(str(root))
    h.approve_module_code(M(h, "kai"), "beta")
    with pytest.raises(Invalid, match="Alpha"):
        h.install_module(M(h, "lee"), "beta")
    assert h.db.get_setting("modules") == ["alpha"]
    assert [r["version"] for r in h.db.type_versions.find({"type_id": "Alpha"})] == [1]
    assert h.overlay_overrides() == []


def test_two_modules_in_one_practice_with_the_same_role_refuse_the_install(tmp_path, modules_dir):
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", role="alpha-lead")
    root = make_root(tmp_path, ["alpha", "beta"])
    with pytest.raises(ValueError, match="alpha-lead"):
        Hub(None, pack=str(root))
