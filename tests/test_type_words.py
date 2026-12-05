"""An overlay may say a module's type's key, label, plural and summary (``[types.<TypeId>]`` in its pack.toml) without
replacing the type: the practice chooses the "ID" (the prefix of its records' keys) and the words, the module's text is
otherwise kept. It is installed as the overlay's replacement of the type (flagged, left alone by a module upgrade); a
key another family has, or a bad one, or a change of the key once records hold the old one, is refused."""

import pytest

from conftest import M
from nova import pack as packmod
from nova.hub import Hub, Invalid
from test_load_order import installed, make_module, make_root, modules_dir  # noqa: F401  (fixture)


def overlay(tmp_path, types: str, modules=("alpha",), extra_files: dict | None = None):
    root = make_root(tmp_path, list(modules), requires=list(modules), extra="\n" + types)
    for name, text in (extra_files or {}).items():
        (root / "types").mkdir(exist_ok=True)
        (root / "types" / name).write_text(text)
    return root


WORDS = '''[types.Alpha]
key = "ALP"
label = "Alpha thing"
plural = "Alpha things"
summary = "What the practice calls it."
'''


@pytest.fixture
def hub(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, WORDS)
    h = Hub(None, pack=str(root))
    h.install(str(root))
    return h


def test_the_practice_chooses_the_key_the_label_the_plural_and_the_summary(hub):
    rt = hub.record_type("Alpha")
    assert (rt.key, rt.label, rt.plural, rt.summary) == ("ALP", "Alpha thing", "Alpha things", "What the practice calls it.")
    a = hub.create_record(M(hub, "lee"), "Alpha", {"name": "First"})
    b = hub.create_record(M(hub, "lee"), "Alpha", {"name": "Second"})
    assert [hub.key_of(f"Alpha/{r['id']}") for r in (a, b)] == ["ALP-1", "ALP-2"]
    assert hub.type_keys()["ALP"] == "Alpha thing"


def test_the_rest_of_the_module_s_type_is_kept(hub, modules_dir):  # noqa: F811
    own = packmod.load_module("alpha", run_code=False).type_sources["Alpha"]
    mine = hub._active_row("type", "Alpha")["source"]
    assert mine != own
    drop = {"key", "label", "plural", "summary"}
    import tomllib
    was, now = tomllib.loads(own), tomllib.loads(mine)
    assert {k: v for k, v in was.items() if k not in drop} == {k: v for k, v in now.items() if k not in drop}
    assert [f["name"] for f in hub.record_type("Alpha").fields][:3] == ["serial", "phone", "name"]


def test_it_is_the_overlay_s_replacement_of_the_type_and_is_flagged(hub):
    table, col = hub.KINDS["type"]
    rows = sorted(hub.db[table].find({col: "Alpha"}), key=lambda r: r["version"])
    assert [(r["version"], r["module"]) for r in rows] == [(1, "alpha"), (2, "")]
    assert installed(hub, "type.overridden")
    got = {(o["kind"], o["id"]): o for o in hub.overlay_overrides()}
    assert set(got) == {("type", "Alpha")} and got[("type", "Alpha")]["module"] == "alpha"
    assert not got[("type", "Alpha")]["newer"]
    assert hub.module_plan("alpha")["overridden"] == ["type Alpha"]


def test_a_reopened_hub_keeps_the_words(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, WORDS)
    state = tmp_path / "state"
    Hub(state, pack=str(root)).install(str(root))
    again = Hub(state)
    assert again.record_type("Alpha").key == "ALP" and again.record_type("Alpha").label == "Alpha thing"


def test_a_type_with_no_words_set_keeps_the_module_s(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = make_root(tmp_path, ["alpha"], requires=["alpha"])
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert h.record_type("Alpha").label == "Alpha" and h.overlay_overrides() == []


def test_only_some_of_the_words_may_be_set(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, '[types.Alpha]\nkey = "AA"\n')
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert h.record_type("Alpha").key == "AA" and h.record_type("Alpha").label == "Alpha"


@pytest.mark.parametrize("types, message", [
    ('[types.Alpa]\nkey = "AA"\n', r"no module the practice builds on brings a type of that id \(did you mean 'Alpha'\?\)"),
    ('[types.Alpha]\nextends = "Subject"\n', r"say key, label, plural, summary, number \(not extends\)"),
    ('[types.Alpha]\n', r"say key, label, plural, summary, number"),
    ('[types.Alpha]\nkey = "alp"\n', r"key is one to eight capital letters and digits"),
    ('[types.Alpha]\nkey = "ABCDEFGHI"\n', r"key is one to eight capital letters and digits"),
    ('[types.Alpha]\nlabel = 3\n', r"label is a line of words"),
    ('[types.Alpha]\nlabel = ""\n', r"label is a line of words"),
    ('types = 3\n', r"\[types\] holds one table for each type"),
])
def test_a_bad_table_is_refused_in_words(tmp_path, modules_dir, types, message):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, types) if not types.startswith("types = ") else make_root(tmp_path, ["alpha"], requires=["alpha"])
    if types.startswith("types = "):
        (root / "pack.toml").write_text(types + (root / "pack.toml").read_text())
    with pytest.raises(ValueError, match=message):
        packmod.load(str(root), run_code=False)


def test_two_types_may_not_be_given_one_key(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta")
    root = overlay(tmp_path, '[types.Alpha]\nkey = "AA"\n[types.Beta]\nkey = "AA"\n', modules=("alpha", "beta"))
    with pytest.raises(ValueError, match="key AA is also Alpha's"):
        packmod.load(str(root), run_code=False)


def test_a_type_the_practice_defines_itself_is_changed_in_its_file(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    text = (modules_dir / "alpha" / "types" / "Alpha.toml").read_text()
    root = overlay(tmp_path, '[types.Alpha]\nkey = "AA"\n', extra_files={"Alpha.toml": text})
    with pytest.raises(ValueError, match=r"the practice defines Alpha itself \(types/Alpha.toml\)"):
        packmod.load(str(root), run_code=False)


def test_a_key_another_family_has_is_refused_when_the_type_goes_in(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta")
    beta = (modules_dir / "beta" / "types" / "Beta.toml")
    beta.write_text(beta.read_text().replace('id = "Beta"', 'id = "Beta"\nkey = "BE"'))
    root = overlay(tmp_path, '[types.Alpha]\nkey = "BE"\n', modules=("alpha", "beta"))
    h = Hub(None, pack=str(root))
    with pytest.raises(Invalid) as err:
        h.install(str(root))
    assert any("already has the key 'BE'" in p for p in err.value.problems), err.value.problems


def test_the_key_stays_once_records_hold_it(hub, tmp_path):
    hub.create_record(M(hub, "lee"), "Alpha", {"name": "First"})
    src = hub._active_row("type", "Alpha")["source"]
    with pytest.raises(Invalid) as err:
        hub._check_source("type", "Alpha", packmod.type_with_words(src, {"key": "ZZZ"}, "test"))
    assert any("a type keeps its key" in p and 'write key = "ALP"' in p for p in err.value.problems), err.value.problems
    hub._check_source("type", "Alpha", packmod.type_with_words(src, {"label": "Another word"}, "test"))  # words are free


def test_a_module_upgrade_leaves_the_words_and_says_the_module_moved_on(hub, modules_dir):  # noqa: F811
    d = modules_dir / "alpha"
    (d / "module.toml").write_text((d / "module.toml").read_text().replace('version = "1"', 'version = "2"'))
    (d / "types" / "Alpha.toml").write_text((d / "types" / "Alpha.toml").read_text() + '\n[[field]]\nname = "size"\ntype = "string"\n')
    assert hub.module_plan("alpha")["overridden_newer"] == ["type Alpha"]
    hub.approve_module_code(M(hub, "kai"), "alpha")
    assert hub.upgrade_module(M(hub, "lee"), "alpha")["proposed"] == []
    assert hub.record_type("Alpha").key == "ALP" and hub.record_type("Alpha").label == "Alpha thing"
    # the overlay on disk is the module's new text with the words, so the overlay's own upgrade brings the field in
    again = packmod.load(str(hub._pack_path()), run_code=False)
    assert 'name = "size"' in again.type_sources["Alpha"] and 'key = "ALP"' in again.type_sources["Alpha"]


def test_the_text_edit_keeps_comments_and_other_lines_and_sets_missing_ones():
    src = '# a type\nid = "T"\nkey = "OLD"   # was\nlabel = "Old"\nextends = "Subject"\n\n[base]\nlabel = "inner"\n'
    out = packmod.type_with_words(src, {"key": "NEW", "plural": "News"}, "t")
    assert 'key = "NEW"\n' in out and 'plural = "News"\n' in out and 'label = "Old"' in out and 'label = "inner"' in out
    assert out.startswith("# a type\n")
    with pytest.raises(ValueError, match="cannot be set this way"):
        packmod.type_with_words('id = "T"\nsummary = """two\nlines"""\n', {"summary": "one"}, "t")


# ------------------------------------------------------------------------------------- the pattern of a number series
NUMBERED = '\n[number]\nfield = "serial"\npattern = "AL-{seq:04}"\n'


def _numbered(modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    a = modules_dir / "alpha" / "types" / "Alpha.toml"
    a.write_text(a.read_text() + NUMBERED)


def _serials(h, n=2):
    return [h.create_record(M(h, "lee"), "Alpha", {"name": f"N{i}"})["serial"] for i in range(n)]


def test_the_practice_says_the_pattern_of_a_module_s_number_series(tmp_path, modules_dir):  # noqa: F811
    _numbered(modules_dir)
    plain = make_root(tmp_path / "a", ["alpha"], requires=["alpha"])
    h = Hub(None, pack=str(plain))
    h.install(str(plain))
    assert _serials(h) == ["AL-0001", "AL-0002"]  # the module's own
    root = overlay(tmp_path / "b", '[types.Alpha]\nnumber = "TW-{seq:04}"\n')
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert _serials(h) == ["TW-0001", "TW-0002"]
    # only the pattern is the practice's: the type is not replaced, and nothing is flagged as overridden
    assert h.overlay_overrides() == [] and h.record_type("Alpha").number["pattern"] == "TW-{seq:04}"


def test_the_pattern_may_come_with_the_other_words(tmp_path, modules_dir):  # noqa: F811
    _numbered(modules_dir)
    root = overlay(tmp_path, '[types.Alpha]\nkey = "ALP"\nnumber = "TW-{seq:04}"\n')
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert h.record_type("Alpha").key == "ALP" and _serials(h, 1) == ["TW-0001"]


def test_the_pattern_of_a_series_a_module_adds_to_another_s_type(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    make_module(modules_dir, "beta", requires=["alpha"])
    ext = modules_dir / "beta" / "extends" / "types"
    ext.mkdir(parents=True)
    (ext / "Alpha.toml").write_text('[also.number]\nfield = "serial"\npattern = "B-{seq:04}"\n')
    root = overlay(tmp_path / "a", "", modules=("alpha", "beta"))
    h = Hub(None, pack=str(root))
    h.install(str(root))
    assert _serials(h, 1) == ["B-0001"]  # the module's own, from its [also.number]
    root = overlay(tmp_path / "b", '[types.Alpha]\nnumber = "TW-{seq:04}"\n', modules=("alpha", "beta"))
    state = tmp_path / "state"
    h = Hub(state, pack=str(root))
    h.install(str(root))
    assert _serials(h) == ["TW-0001", "TW-0002"]
    again = Hub(state)  # a reopened hub: the pattern is pinned with the practice
    assert _serials(again, 1) == ["TW-0003"]


def test_a_type_with_no_number_series_has_no_pattern_to_set(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = overlay(tmp_path, '[types.Alpha]\nnumber = "TW-{seq:04}"\n')
    with pytest.raises(ValueError, match=r"number: no module the practice builds on gives Alpha a number series"):
        packmod.load(str(root), run_code=False)


@pytest.mark.parametrize("pattern", ["TW-0001", "TW-{seq}-{seq}", "TW {seq}", "{seq:04", "A" * 41 + "{seq}"])
def test_a_bad_pattern_is_refused_in_words(tmp_path, modules_dir, pattern):  # noqa: F811
    _numbered(modules_dir)
    root = overlay(tmp_path, f'[types.Alpha]\nnumber = "{pattern}"\n')
    with pytest.raises(ValueError, match=r"number is a pattern naming \{seq\} once"):
        packmod.load(str(root), run_code=False)


def test_a_pattern_that_names_a_date_the_type_does_not_have_is_refused_when_it_goes_in(tmp_path, modules_dir):  # noqa: F811
    _numbered(modules_dir)
    root = overlay(tmp_path, '[types.Alpha]\nnumber = "TW-{year}-{seq:04}"\n')
    with pytest.raises(Invalid) as err:
        Hub(None, pack=str(root)).install(str(root))
    assert any("date" in p for p in err.value.problems), err.value.problems
