"""The wiki's spaces: a space is a record (``WikiSpace``) that owns the pages at the top of its tree, and every wiki page is
owned by a space (a top page) or by the page it sits under. Naming the parent names the owner (and the other way round), a
page that disagrees with itself is refused in words, the navigator lists the spaces, and the module's upgrade makes one
space for each page tree an older version left and gives a page's member field Owner the name Keeper."""

import pytest

from conftest import a_space
from nova import schema
from nova.hub import Invalid
from test_wiki_publish import team  # noqa: F401 - the fixture

OLIVIA, DANIEL = "olivia", "daniel"


def ref_of(rec):
    return f"{rec['resourceType']}/{rec['id']}"


def pages(h):
    return {p["title"]: p for p in h.records.search("WikiPage", limit=None)}


def owner_of(h, rec):
    return schema.ref_of(rec.get("owned_by"))


def test_every_demo_page_is_owned_a_top_page_by_its_space_and_the_others_by_the_page_they_sit_under(team):
    h = team
    spaces = {ref_of(s) for s in h.records.search("WikiSpace", limit=None)}
    assert spaces and h.record_type("WikiSpace").is_a("Record")
    assert h.record_type("WikiPage").owner["target"] == ["WikiSpace", "WikiPage"] and h.record_type("WikiPage").part_of is None
    for page in h.records.search("WikiPage", limit=None):
        up = schema.ref_of(page.get("parent"))
        if up:
            assert owner_of(h, page) == up, page["title"]
        else:
            assert owner_of(h, page) in spaces, page["title"]
    assert h.owner_chain(pages(h)["Capability statement"])[-1] in spaces


def test_a_page_under_a_page_is_owned_by_it_and_one_owned_by_a_page_sits_under_it(team):
    h = team
    olivia = h.member(OLIVIA)
    space = a_space(h)
    top = h.create_record(olivia, "WikiPage", {"title": "Top of a space", "owned_by": space})
    assert not top.get("parent") and owner_of(h, top) == space
    under = h.create_record(olivia, "WikiPage", {"title": "Under it", "parent": ref_of(top)})
    assert owner_of(h, under) == ref_of(top) and h.direct_owner(under) == ref_of(top)
    owned = h.create_record(olivia, "WikiPage", {"title": "Owned by it", "owned_by": ref_of(top)})
    assert schema.ref_of(owned["parent"]) == ref_of(top)
    assert h.owner_chain(under) == [ref_of(top), space]
    assert set(h.owned_directly(space)) >= {ref_of(top)} and ref_of(under) in h.owned_below(space)


def test_a_page_with_no_owner_or_with_an_owner_that_disagrees_with_its_parent_is_refused_in_words(team):
    h = team
    olivia = h.member(OLIVIA)
    top = h.create_record(olivia, "WikiPage", {"title": "Top", "owned_by": a_space(h)})
    other = h.create_record(olivia, "WikiPage", {"title": "Other", "owned_by": a_space(h)})
    with pytest.raises(Invalid):
        h.create_record(olivia, "WikiPage", {"title": "Loose"})
    with pytest.raises(Invalid) as why:
        h.create_record(olivia, "WikiPage", {"title": "Mixed", "parent": ref_of(top), "owned_by": ref_of(other)})
    assert any("owned by it" in p for p in why.value.problems)
    third = h.create_record(olivia, "WikiPage", {"title": "Third", "owned_by": a_space(h)})
    with pytest.raises(Invalid) as why:   # a parent and a different owner changed together
        h.update_record(olivia, ref_of(top), {"parent": ref_of(other), "owned_by": ref_of(third)})
    assert any("owned by it" in p for p in why.value.problems)
    h.update_record(olivia, ref_of(top), {"owned_by": ref_of(other)})   # the owner alone: the page sits under it
    assert schema.ref_of(h.records.read("WikiPage", top["id"])["parent"]) == ref_of(other)


def test_moving_a_page_moves_its_owner_with_it_and_a_page_moved_to_a_space_sits_at_the_top(team):
    h = team
    olivia = h.member(OLIVIA)
    a = h.create_record(olivia, "WikiPage", {"title": "A", "owned_by": a_space(h)})
    b = h.create_record(olivia, "WikiPage", {"title": "B", "owned_by": a_space(h)})
    c = h.create_record(olivia, "WikiPage", {"title": "C", "parent": ref_of(a)})
    h.update_record(olivia, ref_of(c), {"parent": ref_of(b)})
    now = h.records.read("WikiPage", c["id"])
    assert owner_of(h, now) == ref_of(b) and schema.ref_of(now["parent"]) == ref_of(b)
    assert h.db.events.exists({"action": "record.owner_changed", "subject": ref_of(c)})
    other = h.create_record(h.member(DANIEL), "WikiSpace", {"name": "Elsewhere"})
    h.update_record(olivia, ref_of(c), {"owned_by": ref_of(other)})
    now = h.records.read("WikiPage", c["id"])
    assert owner_of(h, now) == ref_of(other) and not now.get("parent")


def test_the_navigator_lists_the_spaces_and_the_open_spaces_pages(team):
    h = team
    olivia = h.member(OLIVIA)
    space = h.create_record(h.member(DANIEL), "WikiSpace", {"name": "Zebra space", "description": "Stripes."})
    top = h.create_record(olivia, "WikiPage", {"title": "Zebra home", "owned_by": ref_of(space)})
    leaf = h.create_record(olivia, "WikiPage", {"title": "Zebra leaf", "parent": ref_of(top)})
    nav = h.navigator(olivia, "WikiPage", ref_of(leaf))
    assert nav["spaces"] and ref_of(space) in {ref_of(s) for s in nav["tops"]} and nav["top"] == ref_of(space)
    assert [(d, r["title"]) for d, r in nav["tree"]] == [(0, "Zebra home"), (1, "Zebra leaf")]
    from_space = h.navigator(olivia, "WikiSpace", ref_of(space))   # the space's own page has the same column
    assert from_space and from_space["top"] == ref_of(space) and len(from_space["tree"]) == 2
    other = h.navigator(olivia, "WikiPage", ref_of(pages(h)["Onboarding"]))
    assert other["top"] != ref_of(space) and "Zebra home" not in [r["title"] for _, r in other["tree"]]


def test_the_upgrade_makes_a_space_of_each_tree_and_renames_owner_to_keeper(team):
    h = team
    actor = {"id": "hub", "kind": "automation", "name": "Nova", "status": "active"}
    olivia = h.member(OLIVIA)
    home = h.create_record(olivia, "WikiPage", {"title": "Old handbook", "owned_by": a_space(h)})
    kid = h.create_record(olivia, "WikiPage", {"title": "Old chapter", "parent": ref_of(home)})
    for rec in (home, kid):   # as an older version stored them: no owner reference, and the keeper under its old name
        row = h.records.read("WikiPage", rec["id"])
        old = {k: v for k, v in row.items() if k != "owned_by"}
        old["owner"] = old.pop("keeper", OLIVIA)
        h.records.update("WikiPage", rec["id"], old)
    before = len(h.records.search("WikiSpace", limit=None))
    h.upgrade_state = {}
    got = h.pack.upgrades["wiki-14-spaces"](h, actor)
    assert got["more"] is False and ref_of(kid) in got["pages_owned"]
    home, kid = h.records.read("WikiPage", home["id"]), h.records.read("WikiPage", kid["id"])
    assert "owner" not in home and home["keeper"] == OLIVIA
    space = h.records.read(*owner_of(h, home).split("/", 1))
    assert space["resourceType"] == "WikiSpace" and space["name"] == "Old handbook"
    assert owner_of(h, kid) == f"WikiPage/{home['id']}"
    assert len(h.records.search("WikiSpace", limit=None)) >= before + 1
    again = h.pack.upgrades["wiki-14-spaces"](h, actor)   # a second pass changes nothing
    assert again["pages_owned"] == [] or ref_of(kid) not in again["pages_owned"]
