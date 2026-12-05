"""A module's ``extends/types/<Type>.toml`` may add the type-level keys the type leaves unset (``[also]``), and only
those: what the type says itself is never changed."""

import pytest

from nova import pack as packmod, schema
from nova.workflows import DefinitionError

HEAD = '''id = "Thing"
extends = "Record"
label = "Thing"
data_class = "stuff"
{own}
[[field]]
name = "status"
type = "choice"
choices = ["new", "done"]
'''


def _under(mid: str, also: str) -> str:
    """What the hub files: each module's [also] under its id."""
    return "\n".join(f"{ln[:ln.index('also')]}also.{mid}{ln[ln.index('also') + 4:]}" if ln.lstrip("[").startswith("also") else ln
                     for ln in also.splitlines())


def test_a_module_adds_a_key_the_type_leaves_unset():
    src = HEAD.format(own="strict = true\n") + _under("shop", '[also]\nactive = "record.status != \'done\'"\n')
    rt = schema.parse(src)
    assert rt.active == "record.status != 'done'"


def test_a_module_adds_a_lifecycle_and_a_workflow():
    also = ('[also]\nworkflow = { id = "shop-flow", when = "record.status == \'new\'" }\n'
            '[also.lifecycle]\nfield = "status"\ninitial = "new"\n'
            '[[also.lifecycle.transition]]\nfrom = ["new"]\nto = "done"\nlabel = "Finish"\n')
    rt = schema.parse(HEAD.format(own="") + _under("shop", also))
    assert rt.lifecycle["initial"] == "new" and rt.workflow["id"] == "shop-flow"
    assert [t["to"] for t in rt.lifecycle["transition"]] == ["done"]


def test_a_key_the_type_already_has_is_refused():
    own = 'active = "record.status == \'new\'"\n'
    with pytest.raises(DefinitionError) as e:
        schema.parse(HEAD.format(own=own) + _under("shop", '[also]\nactive = "true"\n'))
    assert "only adds what the type leaves unset" in " ".join(e.value.problems)


def test_two_modules_may_not_both_add_one_key():
    src = HEAD.format(own="") + _under("a", '[also]\nactive = "true"\n') + _under("b", '[also]\nactive = "false"\n')
    with pytest.raises(DefinitionError):
        schema.parse(src)


def test_a_key_that_is_not_type_level_is_refused():
    with pytest.raises(DefinitionError) as e:
        schema.parse(HEAD.format(own="") + _under("shop", '[also]\nlabel = "Other"\n'))
    assert "also.label" in " ".join(e.value.problems)


def test_the_clinic_message_is_the_correspondence_modules_with_the_clinic_added(tmp_path):
    mods = {m.id: m for m in packmod.load("general-practice", run_code=False).modules}
    assert "Communication" not in mods["clinic"].type_sources   # nothing replaces the module's type
    assert ("type", "Communication") in mods["clinic"].extensions
    assert "[also]" in mods["clinic"].extensions[("type", "Communication")]
