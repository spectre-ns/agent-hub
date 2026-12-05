"""Publishing a draft wiki page: its owner does, or a holder of the Wiki owner role when the owner has left; another
person who writes in the wiki does not, is told who may, and is not offered Publish. A move's ``only_by`` is the core's
way to say it; the demo's kept research page is marked as an agent's words read from outside."""

import pytest

from conftest import a_space, snapshot_hub
from nova import keep
from nova.hub import Denied, Invalid

OLIVIA, ETHAN, DANIEL, SOPHIE = "olivia", "ethan", "daniel", "sophie"


@pytest.fixture
def team(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("wikipub:openteams", "openteams", lambda h: h.install("openteams", demo=True))


def draft(h, owner=OLIVIA, title="Plugin loading notes"):
    return f"WikiPage/{h.create_record(h.member(owner), 'WikiPage', {'title': title, 'body': 'Words.', 'keeper': owner, 'owned_by': a_space(h)})['id']}"


def status(h, ref):
    return h.read_record(h.member(DANIEL), ref)["status"]


def moves(h, who, ref):
    screen = h.transition_screen(h.member(who), ref)
    return {m["label"] for m in screen["may"]}, {m["label"]: m["why"] for m in screen["may_not"]}


def test_the_owner_publishes_their_own_draft(team):
    h = team
    ref = draft(h)
    assert "Publish" in moves(h, OLIVIA, ref)[0]
    h.move_record(h.member(OLIVIA), ref, "published")
    assert status(h, ref) == "published"


def test_a_wiki_owner_publishes_a_draft_whose_owner_is_someone_else(team):
    h = team
    assert {"wiki-owner"} <= set(h.roles_of(DANIEL)) and "wiki-owner" in h.roles_of(SOPHIE)  # the directors
    ref = draft(h)
    assert "Publish" in moves(h, DANIEL, ref)[0]
    h.move_record(h.member(DANIEL), ref, "published")
    assert status(h, ref) == "published"
    gone = draft(h, title="Left page")
    h.update_record(h.member(OLIVIA), gone, {"keeper": None})  # the owner left: nobody is named
    h.move_record(h.member(SOPHIE), gone, "published")
    assert status(h, gone) == "published"


def test_another_wiki_editor_is_refused_in_words_that_say_who_may_and_is_not_offered_publish(team):
    h = team
    assert "wiki-editor" in h.roles_of(ETHAN) and "wiki-owner" not in h.roles_of(ETHAN)
    ref = draft(h)
    may, may_not = moves(h, ETHAN, ref)
    assert "Publish" not in may and "keeper" in may_not["Publish"]
    for how in (lambda: h.move_record(h.member(ETHAN), ref, "published"),                       # the page's own move
                lambda: h.update_record(h.member(ETHAN), ref, {"status": "published"})):        # a PATCH of the state
        with pytest.raises(Denied) as e:
            how()
        assert str(e.value) == "only the keeper or the wiki owner role may move it to published (Publish)"
    assert status(h, ref) == "draft"
    h.move_record(h.member(ETHAN), ref, "archived")  # the other moves stay every editor's


def test_a_page_with_nobody_named_is_published_by_a_wiki_owner_alone(team):
    h = team
    ref = f"WikiPage/{h.create_record(h.member(ETHAN), 'WikiPage', {'title': 'Nobody’s page', 'owned_by': a_space(h)})['id']}"
    assert "Publish" not in moves(h, ETHAN, ref)[0]
    with pytest.raises(Denied):
        h.move_record(h.member(ETHAN), ref, "published")
    h.move_record(h.member(DANIEL), ref, "published")


def test_the_demo_s_kept_research_page_is_marked_so_agents_read_it_framed(team):
    h = team
    page = next(r for r in h.records.search("WikiPage", limit=None) if r["title"] == "How other libraries load plugins")
    assert (page.get("meta") or {}).get("kept", {}).get("outside") is True
    agent = h.member("project-management-assistant")
    assert "[" in keep.framed_for(h, agent, page)["body"] and keep.framed_for(h, agent, page)["body"] != page["body"]
    plan = next(r for r in h.records.search("WikiPage", limit=None) if r["title"].startswith("Plan: faster plugin"))
    assert plan["status"] == "published"  # an epic was planned from it: only a published page is
