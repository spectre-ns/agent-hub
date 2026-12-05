"""A field's ``change_by``: once its record exists, only a member named in one of the fields it names (as the record
stood before the write) or holding one of its roles changes the field. Whoever may write the record changes the rest."""

import pytest

from conftest import M
from nova.hub import Denied, Invalid
from nova.workflows import DefinitionError

FOLDER = '''id = "Folder"
title = "{name}"
data_class = "clinic-visits"
[[field]]
name = "name"
required = true
[[field]]
name = "owner"
type = "member"
[[field]]
name = "sharers"
type = "member"
list = true
change_by = { fields = ["owner"], roles = ["clinic-physician"] }
'''


def _folders(hub, src=FOLDER):
    hub.approve(M(hub, "dr-amara"), "type", "Folder", hub.propose("type", M(hub, "rana"), src)["version"])


def _folder(hub):
    _folders(hub)
    return f"Folder/{hub.create_record(M(hub, 'jo'), 'Folder', {'name': 'a', 'owner': 'noor', 'sharers': ['jo']})['id']}"


def test_a_field_with_change_by_is_changed_only_by_who_it_names_or_a_holder_of_its_roles(hub):
    ref = _folder(hub)  # made with its list by anyone who may write it
    jo, noor, amara = M(hub, "jo"), M(hub, "noor"), M(hub, "dr-amara")
    with pytest.raises(Denied) as no:  # Jo may write a folder, but is not its owner and holds no physician role
        hub.update_record(jo, ref, {"sharers": ["jo", "dr-liam"]})
    assert str(no.value) == "Sharers: only the owner or a physician may change it"
    hub.update_record(jo, ref, {"name": "b"})  # the rest of the record she may change
    hub.update_record(jo, ref, {"name": "c", "sharers": ["jo"]})  # a list that stays as it is is not a change
    hub.update_record(noor, ref, {"sharers": ["jo", "noor"]})  # the owner
    hub.update_record(amara, ref, {"sharers": ["noor"]})  # a holder of a role it names
    assert hub.records.read(*ref.split("/"))["sharers"] == ["noor"]


def test_it_reads_the_record_as_it_stood_so_a_write_cannot_make_its_writer_the_one_who_may(hub):
    ref = _folder(hub)
    jo = M(hub, "jo")
    with pytest.raises(Denied):  # naming herself the owner and changing the list in one write is still refused
        hub.update_record(jo, ref, {"owner": "jo", "sharers": ["jo", "dr-liam"]})
    assert hub.records.read(*ref.split("/"))["owner"] == "noor"


def test_a_workflow_s_write_and_nova_s_own_are_not_limited(hub):
    ref = _folder(hub)
    auto = {"id": "module:test", "kind": "automation", "name": "Test", "status": "active"}
    hub.update_record(auto, ref, {"sharers": ["dr-liam"]})
    assert hub.records.read(*ref.split("/"))["sharers"] == ["dr-liam"]
    hub.update_record(M(hub, "jo"), ref, {"sharers": ["noor"]}, run_id="r-1")
    assert hub.records.read(*ref.split("/"))["sharers"] == ["noor"]


def test_change_by_is_checked_when_the_type_is_proposed(hub):
    def refused(src):
        try:
            _folders(hub, src)
        except (DefinitionError, Invalid) as exc:
            return str(exc) + " ".join(getattr(exc, "problems", []) or [])
        return ""
    assert "no field 'boss'" in refused(FOLDER.replace('fields = ["owner"]', 'fields = ["boss"]'))
    assert "name is string" in refused(FOLDER.replace('fields = ["owner"]', 'fields = ["name"]'))
    assert "there is no role 'wizard'" in refused(FOLDER.replace('roles = ["clinic-physician"]', 'roles = ["wizard"]'))
    assert "change_by is a table" in refused(FOLDER.replace('{ fields = ["owner"], roles = ["clinic-physician"] }', '"owner"'))
    assert "change_by is a table" in refused(FOLDER.replace('{ fields = ["owner"], roles = ["clinic-physician"] }', '{}'))
    assert refused(FOLDER) == ""


def test_the_projects_module_gives_private_and_lead_the_same_change_by_as_members(hub):
    """Whoever may open a private project or name its lead may change who is in it: one rule on all three fields, so a
    member cannot open the project or make themselves its lead to get round the member list. (tests/test_projects.py
    takes the real path with people, the API and the form.)"""
    import tomllib
    from pathlib import Path
    fields = {f["name"]: f for f in tomllib.loads(
        (Path(__file__).resolve().parent.parent / "modules/project-management/types/Project.toml").read_text())["field"]}
    want = {"fields": ["lead"], "roles": ["project-management-admin"]}
    assert [fields[n].get("change_by") for n in ("members", "private", "lead")] == [want] * 3

    # and a type that gives two fields the one rule: a member who may write the record changes neither
    src = FOLDER.replace('name = "sharers"', 'name = "shared"\ntype = "boolean"\nchange_by = { fields = ["owner"], roles = ["clinic-physician"] }\n'
                         '[[field]]\nname = "sharers"')
    _folders(hub, src)
    ref = f"Folder/{hub.create_record(M(hub, 'jo'), 'Folder', {'name': 'a', 'owner': 'noor', 'sharers': ['jo']})['id']}"
    jo, noor = M(hub, "jo"), M(hub, "noor")
    for change in ({"shared": True}, {"owner": "jo", "shared": True}, {"owner": "jo", "shared": True, "sharers": ["jo", "noor"]}):
        with pytest.raises(Denied):
            hub.update_record(jo, ref, change)
    hub.update_record(noor, ref, {"shared": True})
