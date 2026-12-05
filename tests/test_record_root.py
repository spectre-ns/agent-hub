"""Record is the root of every record type: ``nova/base/Record.toml`` is abstract and keeps no fields; the core's base
types (Page, Subject, Booking, Restriction) extend it; a type that extends nothing is under it; everything is a Record,
but Record is never a family root (keys and counters stay per chain); depth counts from Record everywhere."""

import tomllib

import pytest

from conftest import M
from nova import schema
from nova.hub import Invalid

THING = 'id = "Thing"\ndata_class = "clinic-clinical"\nkey = "THG"\n[[field]]\nname = "name"\n'


def _in_force(hub, src):
    tid = tomllib.loads(src)["id"]
    p = hub.propose("type", M(hub, "rana"), src)
    hub.approve(M(hub, "dr-amara"), "type", tid, p["version"])
    return hub.record_type(tid)


def _refused(hub, src):
    with pytest.raises(Invalid) as e:
        hub.propose("type", M(hub, "rana"), src)
    return e.value.problems


def test_record_is_an_abstract_root_with_no_fields():
    rec = schema.bases()["Record"]
    assert rec.abstract and rec.fields == [] and rec.extends is None and rec.depth == 0
    assert schema.ROOT == "Record" and rec.id == schema.ROOT


def test_core_base_types_extend_record_but_do_not_list_it_as_an_ancestor():
    for name in ("Page", "Subject", "Booking", "Restriction"):
        text = (schema.BASE_DIR / f"{name}.toml").read_text()
        assert tomllib.loads(text)["extends"] == "Record"
        b = schema.bases()[name]
        assert b.ancestors == () and b.base is None and b.depth == 1
        assert b.is_a("Record") and b.is_a("*") and b.is_a(name)


def test_a_core_base_type_extends_only_record():
    text = (schema.BASE_DIR / "Page.toml").read_text().replace('extends = "Record"', 'extends = "Subject"')
    with pytest.raises(schema.DefinitionError, match="extends only Record"):
        schema.parse(text, base_ok=True)


def test_a_type_with_no_extends_is_under_record_and_so_is_one_that_says_so():
    plain = schema.parse(THING)
    said = schema.parse(THING.replace('id = "Thing"\n', 'id = "Thing"\nextends = "Record"\n'))
    for rt in (plain, said):
        assert rt.extends is None and rt.base is None and rt.ancestors == () and rt.depth == 1
        assert rt.is_a("Record") and "extends" not in rt.doc


def test_a_type_under_a_core_base_counts_the_base_in_its_depth():
    rt = schema.parse('id = "Notice"\nextends = "Page"\ndata_class = "berths"\n')
    assert rt.base == "Page" and rt.ancestors == ("Page",) and rt.depth == 2 and rt.is_a("Record")


def test_a_type_may_not_take_a_core_type_s_id():
    for tid in ("Record", "Page"):
        with pytest.raises(schema.DefinitionError, match=f"id: {tid} is"):
            schema.parse(f'id = "{tid}"\ndata_class = "clinic-clinical"\n')


def _chain(n, base=None):
    src = {}
    for i in range(n):
        ext = f'extends = "T{i - 1}"\n' if i else (f'extends = "{base}"\n' if base else "")
        src[f"T{i}"] = f'id = "T{i}"\n{ext}data_class = "clinic-clinical"\n'
    return src


def test_parse_all_counts_depth_from_record():
    assert len(schema.parse_all(_chain(8))) == 8  # T7 is eight below Record
    with pytest.raises(schema.DefinitionError, match="at most 8 types counting from Record"):
        schema.parse_all(_chain(9))
    assert schema.parse_all(_chain(7, "Page"))["T6"].depth == 8  # Page is one of the eight
    with pytest.raises(schema.DefinitionError, match="at most 8 types counting from Record"):
        schema.parse_all(_chain(8, "Page"))


def test_parse_all_still_refuses_loops():
    with pytest.raises(schema.DefinitionError, match="under itself"):
        schema.parse_all({"A": 'id = "A"\nextends = "B"\n', "B": 'id = "B"\nextends = "A"\n'})


def test_every_type_is_a_record_but_record_is_no_family_root(hub):
    _in_force(hub, THING)
    thing = hub.record_type("Thing")
    assert thing.is_a("Record") and hub.root_of(thing) == "Thing"
    assert "Thing" in hub.family("Record") and set(hub.record_types()) <= set(hub.family("Record"))
    for rt in hub.record_types().values():
        assert hub.root_of(rt) != "Record" and "Record" not in rt.ancestors
    patient = hub.record_type("Patient")
    assert hub.root_of(patient) == "Patient" and "Record" not in hub.family("Patient")


def test_a_hub_type_may_extend_record_and_cannot_be_named_record(hub):
    rt = _in_force(hub, THING.replace('id = "Thing"\n', 'id = "Thing"\nextends = "Record"\n'))
    assert rt.extends is None and rt.is_a("Record")
    assert any("Record" in p and "root type" in p for p in _refused(hub, 'id = "Record"\ndata_class = "clinic-clinical"\n'))


def test_a_chain_under_a_core_base_is_checked_from_record_in_a_hub(hub):
    _in_force(hub, 'id = "T0"\nextends = "Page"\ndata_class = "clinic-clinical"\n')
    for i in range(1, 7):
        _in_force(hub, f'id = "T{i}"\nextends = "T{i - 1}"\n')
    assert hub.record_type("T6").depth == 8
    assert any("at most 8 types" in p for p in _refused(hub, 'id = "T7"\nextends = "T6"\n'))
