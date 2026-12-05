"""An overlay may say the name and the description of a role a module brings (``[role_words.<role id>]``) without replacing the
role: its id and its grants stay the module's. The words show where role names show (the members page, a transition's picker),
and an overlay upgrade puts new words into force on a hub that had the old ones (reviewed by a second policy owner)."""

import pytest

from conftest import M
from nova import pack as packmod
from nova.hub import Hub
from test_load_order import installed, make_module, make_root, modules_dir  # noqa: F401  (fixture)

WORDS = '''[role_words.alpha-lead]
name = "Thing lead"
description = "Leads the things of this practice."
'''


def overlay(tmp_path, words: str, modules=("alpha",)):
    return make_root(tmp_path, list(modules), requires=list(modules), extra="\n" + words)


def test_the_practice_says_the_name_and_the_description_of_a_module_s_role(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, WORDS)
    h = Hub(None, pack=str(root))
    h.install(str(root))
    role = h.role("alpha-lead")
    assert (role["name"], role["description"], role["module"]) == ("Thing lead", "Leads the things of this practice.", "alpha")
    assert "Thing lead" in [r["name"] for r in h.roles()]
    assert {r["id"]: r["name"] for p in h.pack.all_parts() for r in p.roles}["alpha-lead"] == "Thing lead"
    # the id and what it is granted are the module's
    assert h.can(M(h, "lee"), "writer", "data_class:alpha-data")
    assert h.roles_of("lee") == ["alpha-lead"]


def test_a_reopened_hub_keeps_them(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, WORDS)
    state = tmp_path / "state"
    Hub(state, pack=str(root)).install(str(root))
    again = Hub(state)
    assert again.role("alpha-lead")["name"] == "Thing lead"
    assert again.pack.role_words == {"alpha-lead": {"name": "Thing lead", "description": "Leads the things of this practice."}}


def test_only_the_name_may_be_said_and_the_rest_is_kept(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, '[role_words.alpha-lead]\nname = "Boss"\n')
    h = Hub(None, pack=str(root))
    h.install(str(root))
    role = h.role("alpha-lead")
    assert role["name"] == "Boss" and role["description"] == "x"  # make_module's description stays


def test_the_words_come_with_an_upgrade_that_a_second_owner_reviews(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = make_root(tmp_path, ["alpha"], requires=["alpha"])
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert h.role("alpha-lead")["name"] == "alpha-lead"
    (root / "pack.toml").write_text((root / "pack.toml").read_text() + "\n" + WORDS)
    h.review_pack(M(h, "kai"))
    done = h.upgrade_pack(M(h, "lee"))
    assert "role_words" in installed(h, "practice.upgraded")[-1]["data"]["changed"] and done["pack"] == "order"
    assert h.role("alpha-lead")["name"] == "Thing lead"
    ev = installed(h, "role.words_set")
    assert [(e["subject"], e["data"]["was"]["name"]) for e in ev] == [("role:alpha-lead", "alpha-lead")]


@pytest.mark.parametrize("words, message", [
    ('[role_words.alpha-lea]\nname = "x"\n', r"no module the practice builds on brings a role of that id \(did you mean 'alpha-lead'\?\)"),
    ('[role_words.alpha-lead]\nid = "other"\n', r"say name, description \(not id\)"),
    ('[role_words.alpha-lead]\ngrants = ["x"]\nname = "x"\n', r"say name, description \(not grants\)"),
    ('[role_words.alpha-lead]\n', r"say name, description \(not nothing\)"),
    ('[role_words.alpha-lead]\nname = ""\n', r"name is a line of words"),
    ('[role_words.alpha-lead]\nname = 3\n', r"name is a line of words"),
    ('[role_words.alpha-lead]\nname = "a\\nb"\n', r"name is a line of words"),
])
def test_a_bad_table_is_refused_in_words(tmp_path, modules_dir, words, message):  # noqa: F811
    make_module(modules_dir, "alpha")
    with pytest.raises(ValueError, match=message):
        packmod.load(str(overlay(tmp_path, words)), run_code=False)


def test_roles_written_as_a_table_are_told_to_be_role_words(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    with pytest.raises(ValueError, match=r"roles are written \[\[roles\]\].*\[role_words.<role id>\]"):
        packmod.load(str(overlay(tmp_path, '[roles.alpha-lead]\nname = "x"\n')), run_code=False)


def test_the_words_sit_beside_roles_of_the_overlay_s_own(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, '[[roles]]\nid = "own"\nname = "Own"\ndescription = "x"\n\n' + WORDS)
    pack = packmod.load(str(root), run_code=False)
    assert [r["id"] for r in pack.roles] == ["own"] and pack.role_words["alpha-lead"]["name"] == "Thing lead"
    clash = overlay(tmp_path, '[[roles]]\nid = "alpha-lead"\nname = "Own"\ndescription = "x"\n\n' + WORDS)
    with pytest.raises(ValueError):
        packmod.load(str(clash), run_code=False)


def test_a_role_the_practice_defines_itself_is_changed_where_it_is_defined(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = make_root(tmp_path, ["alpha"], requires=["alpha"])
    (root / "pack.toml").write_text(
        (root / "pack.toml").read_text() + '\n[[roles]]\nid = "own"\nname = "Own"\ndescription = "x"\n')
    pack = packmod.load(str(root), run_code=False)
    assert [r["id"] for r in pack.roles] == ["own"]  # a practice's own roles are still a list of tables
