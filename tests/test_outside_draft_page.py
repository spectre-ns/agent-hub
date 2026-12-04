"""How a draft an agent wrote after reading words from outside the practice is shown to the person who decides on it:
read BEFORE it is decided on (its note, then the text, open, then the buttons), formatted by the same safe renderer as
every page, its sources as links that open in a new tab, the hub's own mark not a row (the note says it), and what the
agent wrote never markup. The page is neutral: any workflow that leads such a draft to a person is shown so (the wiki
research module is the one the tests use)."""

import re

from conftest import item_for, quiet
from nova.agents.runner import run_all_local
from nova.web.server import App
from test_source_agents import _get
from test_wiki_research import GUIDE, OTHER, a_page, ask, firm, internet, pack_dir  # noqa: F401  (fixtures)

NOTE = ("Research agent wrote this draft after reading the web. No person has checked it. Read it and "
        "open its sources before you decide.")


def drafted(h, **draft):
    """Research asked for on a page and the agent's draft waiting for Kim; ``draft`` is written over it."""
    ref = a_page(h)
    run = ask(h, "kim", ref)
    run_all_local(h, log=quiet)
    if draft:
        h.db.runs.update({"_id": run["id"]}, {"$set": {f"ctx.draft.{k}": v for k, v in draft.items()}})
    return ref, run["id"]


def page_of_work(h, ref):
    st, body = _get(App(h), f"/records/{ref}", "kim", h)
    assert st == 200
    return body


def test_the_draft_is_open_above_do_it_with_its_note_on_the_record_page(firm, internet):
    ref, run_id = drafted(firm)
    body = page_of_work(firm, ref)
    note, fold, buttons = (body.index(NOTE), body.index("What this step reads"), body.index("<h2>Do it</h2>"))
    assert note < fold < buttons                                     # the note, the text, then the buttons
    assert '<details class="section" open><summary><b>What this step reads' in body
    assert 'class="flash info outside-draft" role="note"' in body
    # the same words, said as finished work, in History
    assert App.outside_words({"web": 2, "kind": "web"}, "Research agent", said=True) == \
        "Written by Research agent after reading the web."


def test_the_hub_s_own_mark_is_not_a_row_and_the_sources_are_links_that_open_in_a_new_tab(firm, internet):
    ref, _ = drafted(firm)
    reads = page_of_work(firm, ref).split("What this step reads", 1)[1].split("<h2>Do it</h2>", 1)[0]
    assert "<th>Outside</th>" not in reads and "Kind" not in reads and "<th>By</th>" in reads
    assert (f'<a href="{GUIDE}" target="_blank" rel="noopener noreferrer">{GUIDE}</a>'
            f'<span class="visually-hidden"> (opens in a new tab)</span>') in reads
    assert 'class="prose"' in reads and "\n## " not in reads        # the text is formatted, not shown as typed


def test_the_text_is_formatted_and_nothing_the_agent_wrote_becomes_markup(firm, internet):
    ref, _ = drafted(firm, body="## What the pages say\n\nWash **well**.\n\n<script>window.x=1</script>\n\n"
                                "[a](javascript:window.x=1) and [b](https://example.org/b)\n\n- one\n- two",
                     sources=["javascript:window.x=1", GUIDE, "https://example.org/x onerror=y"])
    body = page_of_work(firm, ref)
    reads = body.split("What this step reads", 1)[1]
    assert "<h2" in reads and "What the pages say</h2>" in reads and "<strong>well</strong>" in reads
    assert "<li>one</li>" in reads and '<a href="https://example.org/b" rel="noopener noreferrer">b</a>' in reads
    assert "<script>window.x" not in body and "&lt;script&gt;window.x=1&lt;/script&gt;" in reads
    assert 'href="javascript:' not in body                          # a link is only ever http(s), mailto or a path
    assert "<li>javascript:window.x=1</li>" in reads                # an address that is not http(s) stays words
    assert f'<a href="{GUIDE}" target="_blank"' in reads
    assert not re.search(r'<a href="https://example.org/x', reads)  # an "address" with words after it is not one link


def test_a_draft_a_person_wrote_is_read_as_before_closed_on_the_record_page_and_below_the_buttons(firm, internet):
    ref, run_id = drafted(firm)
    h = firm
    row = h.engine.run(run_id)
    ctx = {k: v for k, v in row["ctx"]["draft"].items() if k != "outside"}  # no mark: a person's own words
    h.db.runs.update({"_id": run_id}, {"$set": {"ctx.draft": ctx}})
    body = page_of_work(h, ref)
    assert "outside-draft" not in body and "Research agent, an agent" not in body
    assert '<details class="section"><summary><b>What this step reads' in body       # folded, as any step's reading
    assert body.index("<h2>Do it</h2>") < body.index("What this step reads")
    assert item_for(h, h.engine.run(run_id), "approve")


def test_the_words_of_the_note_for_both_kinds_and_for_an_agent_with_no_name():
    words = App.outside_words
    assert words({"kind": "web"}, "Research agent") == NOTE
    assert words({"kind": "words"}, "Review agent") == (
        "Review agent wrote this draft after reading text written outside the practice. No person has "
        "checked it. Read it before you decide.")
    # a name that does not say "agent" keeps the apposition; one that does (or "Agent Smith") is said as it is
    assert words({"kind": "words"}, "Ravi") == (
        "Ravi, an agent, wrote this draft after reading text written outside the practice. No person has "
        "checked it. Read it before you decide.")
    assert words({"kind": "words"}, "Agentic helper").startswith("Agentic helper, an agent, wrote")
    assert words({"kind": "words"}, "Agent Smith").startswith("Agent Smith wrote")
    assert words({"kind": "web"}) == ("An agent wrote this draft after reading the web. No person has checked it. "
                                      "Read it and open its sources before you decide.")
    assert words({"kind": "words"}, "Review agent", said=True) == \
        "Written by Review agent after reading text written outside the practice."


def test_a_web_agent_s_draft_says_web_only_when_the_step_gave_it_the_web(firm, internet):
    """The kind follows the step, not the agent's standing grant: a step that names no ``internet`` brought no page,
    so its draft is of outside words (no sources to open); one that names it is of the web."""
    ref, run_id = drafted(firm)
    h = firm
    run = h.engine.run(run_id)
    wf = h.workflow(run["workflow_id"], run["version"])[0]
    step = next(s for s in wf.steps if (run["ctx"].get("draft") or {}).get("outside") and s.id == "draft")
    agent = h.db.members.get(run["steps"]["draft"]["by"])
    assert h.is_web_agent(agent) and step.internet
    assert h.engine._outside_kind(agent, step) == "web"
    import dataclasses
    plain = dataclasses.replace(step, internet=[])
    assert h.engine._outside_kind(agent, plain) == "words"
    assert "open its sources" not in App.outside_words({"kind": "words"}, "Research agent")


def test_a_step_naming_internet_done_by_an_agent_outside_the_web_list_is_still_outside_work_and_held(firm, internet):
    """The backstop: the label changed, not whether a draft counts as outside work."""
    import dataclasses
    ref, run_id = drafted(firm)
    h = firm
    run = h.engine.run(run_id)
    wf = h.workflow(run["workflow_id"], run["version"])[0]
    step = wf.step("draft")
    agent = dict(h.db.members.get(run["steps"]["draft"]["by"]))
    assert step.internet
    h.is_web_agent = lambda member: False          # an agent the pack does not list as a web agent
    assert h.engine._outside_kind(agent, step) == "web"
    marked = h.engine._outside_marked(agent, {"id": "x", "calls": 0}, run, step, {"body": "x"})
    assert marked["outside"]["kind"] == "web"
    assert h.engine._outside_work_behind(run, step)  # its move is still held for a person
    assert h.engine._outside_kind(agent, dataclasses.replace(step, internet=[])) is None  # as before: not outside work
