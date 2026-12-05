"""Your work, finished work, the History of a handed-over story, and a record label's article: the small things the
phone walk-through found. The pages are the real ones, served as a browser reads them."""

import re

import pytest

from nova import schema
from nova.hub import Denied
from test_projects import do, firm, issue, project, run_of, web  # noqa: F401 - fixtures and helpers
from test_web import call, token


def _section(page: str, title: str) -> str:
    """The inbox's block headed ``title ( n )``: from its heading to the next one."""
    at = page.index(f"<h2>{title} (")
    nxt = page.find("<h2>", at + 4)
    return page[at:nxt if nxt > 0 else None]


def _text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]*>", " ", html).split())


def test_work_given_to_you_on_a_story_that_is_in_progress_is_in_progress_with_you_and_says_so(firm, web):
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    begun = issue(firm, lee, proj, "Begun", assignee="kim")
    waiting = issue(firm, lee, proj, "Waiting", assignee="kim")
    do(firm, kim, begun, "begin", "started")
    code, page = call(web, "GET", "/", token(firm, "kim"))
    assert code == 200
    mine = _section(page, "In progress with you")
    assert "In progress with you (1)" in _text(mine) and firm.key_of(begun) in mine and firm.key_of(waiting) not in mine
    assert "given, not yet taken" in mine                                      # nobody took it: that is still said
    row = _text(mine[mine.index("<tr><td"):])
    assert "In progress" in row and "To do" not in row                         # the record's state, not the task's "To do"
    ready = _section(page, "Ready for you")
    assert firm.key_of(waiting) in ready and firm.key_of(begun) not in ready
    assert "To do" in _text(ready[ready.index(firm.key_of(waiting)):])        # a story still to do says To do
    # the rule does not change who may take what: the item is as open to kim as before
    item = run_of(firm, begun)
    assert firm.engine.eligibility(kim, firm.engine.item(next(
        r["id"] for r in firm.db.items.find({"run_id": item["id"], "status": "open"}))))[0]


def test_a_follow_notice_says_the_state_of_the_record_it_is_about(firm, web):
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    story = issue(firm, lee, proj, "Followed", assignee="kim")
    firm.following.follow(kim, story)
    do(firm, kim, story, "begin", "started")                                    # lee's changes tell kim (kim made this one)
    firm.update_record(lee, story, {"title": "Followed, renamed"})
    firm.update_record(lee, story, {"title": "Followed, renamed again"})
    code, page = call(web, "GET", "/", token(firm, "kim"))
    notices = _section(page, "Notices")
    row = _text(notices[notices.index(firm.key_of(story)):])
    assert "changes" in row[:40] and "In progress" in row and "To do" not in row, row[:300]


def test_a_second_move_on_work_that_is_finished_says_it_was_done_by_whom_and_when_with_a_way_back(firm, web):
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    story = issue(firm, lee, proj, "Once", assignee="kim")
    item_id = next(r["id"] for r in firm.db.items.find({"run_id": run_of(firm, story)["id"], "status": "open"}))
    do(firm, kim, story, "begin", "started")
    do(firm, kim, story, "work", "finished")                                   # the walk is over: its one item is done
    assert firm.engine.item(item_id)["status"] == "done"
    tok = token(firm, "kim")
    for verb in ("claim", "complete", "decide", "release"):
        code, page = call(web, "POST", f"/items/{item_id}/{verb}", tok, {"outcome": "approved", "_back": f"/records/{story}"})
        assert code == 409, (verb, code)
        words = _text(page)
        assert "Already done" in words and "was already done by" in words and "Kim" in words, (verb, words[:400])
        assert "That did not work" not in words and "may not take" not in words
        assert f'href="/records/{story}' in page and re.search(r"\d{4}-\d\d-\d\d", words), verb  # back to its record


def test_a_record_label_takes_a_or_an_by_how_it_is_said(firm):
    """The refusal to close an epic by hand says "an epic" (it said "a epic"): every message that names a record by its
    label asks ``schema.a_an``. The hub's own refusal is checked on a type with a vowel label in tests/test_rules.py."""
    assert schema.a_an("epic") == "an epic" and schema.a_an("story") == "a story" and schema.a_an("hour") == "an hour"
    import pathlib
    import re as _re
    root = pathlib.Path(__file__).parent.parent / "nova"
    said = [f"{p.name}:{n}" for p in root.rglob("*.py") for n, line in enumerate(p.read_text().splitlines(), 1)
            if _re.search(r"""f["'].*\ba \{[a-z]*\.?label(\.lower\(\))?\}""", line)]
    assert not said, f"a record's label after a bare 'a': {said} (use schema.a_an)"


def test_work_stopped_when_a_story_was_handed_to_another_workflow_stays_in_the_stage_it_was_stopped_in(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web_ = project(firm, lee, "WEB")
    b = issue(firm, lee, web_, "Beta", assignee="kim")
    do(firm, kim, b, "begin", "started")
    firm.update_record(lee, web_, {"workflow": "project-management-review"})             # handed to the review workflow in progress
    do(firm, kim, b, "work", "finished", assign={"project-management-review/review": "lee"})
    do(firm, lee, b, "review", "approved")
    assert firm.read_record(lee, b)["status"] == "done"
    j = firm.record_journey(lee, b)
    last = j["stages"][-1]
    assert last["label"] == "Done"
    stopped = [ln for st in j["stages"] for ln in st["lines"] if ln["kind"] == "work" and ln["status"] == "cancelled"]
    assert stopped, "the old workflow's stopped work is still told"
    assert all(ln["status"] != "cancelled" for ln in last["lines"] if ln["kind"] == "work")   # not at the foot, under Done
    assert not any(ln["kind"] == "work" and ln["title"] == "Do the work" and ln["status"] == "cancelled"
                   for ln in last["lines"])
