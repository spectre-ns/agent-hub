"""Custom overlays live apart from the packs: ``overlays/`` beside the source holds the examples and demos, and a
client's own normally live in the client's repository, found through ``NOVA_OVERLAYS`` (a path list) or passed by
path. A name is looked up in ``packs/`` then the overlays and is refused if both hold it; a pack that names a base is
not kept among the packs, nor an overlay that names none among the overlays; an overlay by path works anywhere; and a
hub installed from an overlay's old place opens from where it is now, held to the digest put into force."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from nova import pack as packmod
from nova.hub import Hub

ROOT = Path(__file__).resolve().parent.parent
IGNORE = shutil.ignore_patterns("__pycache__")


def _overlay(where: Path, name: str = "northside", base: str | None = "general-practice") -> Path:
    d = where / name
    d.mkdir(parents=True)
    (d / "pack.toml").write_text((f'base = "{base}"\n' if base else "") + '[practice]\nname = "Northside"\n')
    return d


def test_a_name_is_found_among_the_packs_and_among_the_overlays():
    assert packmod.find("general-practice") == ROOT / "packs" / "general-practice"
    for name in ("harbourview", "tidewater-crm", "openteams"):
        assert packmod.find(name) == ROOT / "overlays" / name
        assert not (ROOT / "packs" / name).exists()
        p = packmod.load(name, run_code=False, run_modules=False)
        assert p.base and p.name == name  # shown by its name, not its place


def test_a_name_in_both_is_refused_not_picked(tmp_path, monkeypatch):
    packs, overlays = tmp_path / "packs", tmp_path / "overlays"
    shutil.copytree(ROOT / "packs" / "general-practice", packs / "twin", ignore=IGNORE)
    _overlay(overlays, "twin")
    monkeypatch.setattr(packmod, "PACKS_DIR", packs)
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [overlays])
    with pytest.raises(ValueError, match="more than one place"):
        packmod.find("twin")
    # naming the one meant, by path, is how it is done
    assert packmod.find(str(packs / "twin")) == (packs / "twin").resolve()
    assert packmod.find(str(overlays / "twin")) == (overlays / "twin").resolve()


def test_the_same_name_in_two_overlay_directories_is_refused_too(tmp_path, monkeypatch):
    one, two = tmp_path / "one", tmp_path / "two"
    _overlay(one), _overlay(two)
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [one, two])
    with pytest.raises(ValueError, match="more than one place"):
        packmod.find("northside")


def test_a_pack_that_names_a_base_does_not_belong_among_the_packs(tmp_path, monkeypatch):
    packs = tmp_path / "packs"
    shutil.copytree(ROOT / "packs" / "general-practice", packs / "general-practice", ignore=IGNORE)
    shutil.copytree(ROOT / "overlays" / "harbourview", packs / "harbourview")
    monkeypatch.setattr(packmod, "PACKS_DIR", packs)
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [tmp_path / "none"])
    for how in ("harbourview", str(packs / "harbourview")):
        with pytest.raises(ValueError, match="belongs among the overlays"):
            packmod.find(how)
    assert packmod.find("general-practice").name == "general-practice"  # the pack itself is as it was


def test_an_overlay_directory_holds_overlays_only(tmp_path, monkeypatch):
    overlays = tmp_path / "overlays"
    shutil.copytree(ROOT / "packs" / "general-practice", overlays / "clinic", ignore=IGNORE)
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [overlays])
    for how in ("clinic", str(overlays / "clinic")):
        with pytest.raises(ValueError, match="is a pack, not an overlay"):
            packmod.find(how)


def test_an_overlay_by_path_works_anywhere(tmp_path):
    for where in (tmp_path / "client" / "repo", tmp_path / "packs", tmp_path / "overlays"):
        d = _overlay(where)
        p = packmod.load(str(d), run_code=False, run_modules=False)
        assert p.base == "general-practice" and p.practice["name"] == "Northside" and p.name == str(d.resolve())
        shutil.rmtree(d)


def test_overlays_outside_the_repository_are_found_through_NOVA_OVERLAYS(tmp_path):
    """The directories are read when the core starts: a client's own, one or several (a path list), found by name."""
    one, two = tmp_path / "client-a", tmp_path / "client-b"
    _overlay(one, "northside"), _overlay(two, "southside")
    code = ("from nova import pack; "
            "print(*(pack.find(n).parent.name for n in ('northside', 'southside')), pack.OVERLAYS_DIR.name)")
    env = {**os.environ, "NOVA_OVERLAYS": f"{one}{os.pathsep}{two}"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.stdout.split() == ["client-a", "client-b", "client-a"], out.stderr
    # set, it replaces the directory beside the source: the examples are then reached by path
    code = ("from nova import pack\n"
            "try: pack.find('harbourview')\n"
            "except FileNotFoundError: print('not found')\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert out.stdout.strip() == "not found", out.stderr
    unset = {k: v for k, v in os.environ.items() if k != "NOVA_OVERLAYS"}
    out = subprocess.run([sys.executable, "-c", "from nova import pack; print(pack.OVERLAYS_DIR)"], cwd=ROOT, env=unset,
                         capture_output=True, text=True)
    assert out.stdout.strip() == str(ROOT / "overlays"), out.stderr


def test_a_hub_installed_from_an_overlay_s_old_place_opens_from_where_it_is_now(tmp_path, monkeypatch):
    """Rule: a hub keeps the directory it was installed from; when that is gone (the overlays moved out of ``packs/``,
    or into a client's repository) the pack of that name is found again, and the hub opens with its pack in force:
    no problem, the subject it was installed with, its track whole. The digest covers the files and their names inside
    the pack, never where the pack is, so nothing reads as changed."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    old, new = tmp_path / "old" / "packs", tmp_path / "new" / "overlays"
    shutil.copytree(ROOT / "overlays" / "harbourview", old / "harbourview")
    state = tmp_path / "state"
    hub = Hub(state, pack=str(old / "harbourview"))
    hub.install(str(old / "harbourview"))
    stored = hub.db.get_setting("pack")
    assert stored == str((old / "harbourview").resolve())
    forced, subject = hub._pack_in_force(), hub.pack.subject_type

    new.parent.mkdir(parents=True)
    shutil.copytree(old / "harbourview", new / "harbourview")
    shutil.rmtree(old / "harbourview")  # moved
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [new])

    again = Hub(state)
    assert again.pack_problem is None and not again.module_problems
    assert again.pack.subject_type == subject == "Patient" and again.pack.base == "general-practice"
    assert again._pack_in_force()["digest"] == forced["digest"] == again.pack.digest
    assert again.db.get_setting("pack") == str((new / "harbourview").resolve())  # remembered: found once
    assert again.track.verify()["ok"]
    assert Hub(state).pack_problem is None


def test_a_different_pack_of_the_same_name_is_still_a_change_waiting_for_review(tmp_path, monkeypatch):
    """The review rule holds: only the place is looked up again. Files that are not those put into force, wherever
    they are found, wait for a policy owner's review and another's upgrade."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    old, new = tmp_path / "old", tmp_path / "new"
    shutil.copytree(ROOT / "overlays" / "harbourview", old / "harbourview")
    state = tmp_path / "state"
    hub = Hub(state, pack=str(old / "harbourview"))
    hub.install(str(old / "harbourview"))
    shutil.copytree(old / "harbourview", new / "harbourview")
    toml = new / "harbourview" / "pack.toml"
    toml.write_text(toml.read_text() + "\n# another practice's file of the same name\n")
    shutil.rmtree(old / "harbourview")
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [new])
    again = Hub(state)
    assert again.pack_problem and "changed on disk" in again.pack_problem


def test_the_digest_does_not_cover_where_a_pack_is(tmp_path):
    a, b = tmp_path / "a" / "harbourview", tmp_path / "elsewhere" / "deeper" / "harbourview"
    for d in (a, b):
        shutil.copytree(ROOT / "overlays" / "harbourview", d)
    assert packmod.digest(a) == packmod.digest(b) == packmod.digest(ROOT / "overlays" / "harbourview")


def test_an_overlay_on_the_base_organization_is_kept_among_the_overlays(tmp_path, monkeypatch):
    """``base = "base"`` names the base organization shipped with Nova, so the practice is an overlay: found by name among
    the overlays, refused among the packs, and by path anywhere."""
    mods = Path(__file__).parent / "packs" / "base-modules"
    monkeypatch.setattr(packmod, "MODULES_DIR", mods)
    packs, overlays = tmp_path / "packs", tmp_path / "overlays"
    (packs / "general-practice").mkdir(parents=True)
    for where in (packs, overlays):
        d = where / "shopfront"
        d.mkdir(parents=True)
        (d / "pack.toml").write_text(
            'base = "base"\nrequires = ["gadgets>=2"]\n[practice]\nname = "Shopfront"\ntimezone = "America/Halifax"\n'
            '[[subjects]]\ntype = "Gadget"\n')
    monkeypatch.setattr(packmod, "PACKS_DIR", packs)
    monkeypatch.setattr(packmod, "OVERLAYS_DIRS", [overlays])
    with pytest.raises(ValueError, match="belongs among the overlays"):
        packmod.find(str(packs / "shopfront"))
    (packs / "shopfront" / "pack.toml").unlink()
    (packs / "shopfront").rmdir()
    assert packmod.find("shopfront") == (overlays / "shopfront").resolve()
    p = packmod.load("shopfront", run_code=False)
    assert p.base == "base" and p.name == "shopfront" and p.subject_type == "Gadget"
    # the base organization is found where Nova ships it, whichever directory the overlays are kept in
    assert packmod.find_base() == ROOT / "base"


def test_the_base_organization_directory_is_found_through_NOVA_BASE(tmp_path):
    other = tmp_path / "elsewhere"
    shutil.copytree(ROOT / "base", other)
    code = "from nova import pack; print(pack.find_base())"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "NOVA_BASE": str(other)},
                         capture_output=True, text=True)
    assert out.stdout.strip() == str(other.resolve()), out.stderr
    unset = {k: v for k, v in os.environ.items() if k != "NOVA_BASE"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=unset, capture_output=True, text=True)
    assert out.stdout.strip() == str(ROOT / "base"), out.stderr
