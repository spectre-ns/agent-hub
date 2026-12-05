"""The projects boards on the page: a sprint board's rows are titled by the people and records they stand for, a board
has a column only for the states its issues can reach, the board is what a project's page opens on, and a board fits
the page (columns share the width; too many scroll in the board's own box)."""
import html
import json
import os
import re
import subprocess
import tempfile

import pytest

from nova import views as viewmod
from nova.web import assets
from test_projects import firm, issue, project, sprint, today, web  # noqa: F401 - the fixtures
from test_web import call, token


def _lane_names(page: str) -> list[str]:
    return [html.unescape(n) for n in re.findall(r"<h3 class='lane-name'>(.*?) <span class='badge'>", page)]


def _columns(page: str) -> list[str]:
    return [html.unescape(n) for n in re.findall(r'<span class="col-name">([^<]*)</span>', page)]


def test_a_sprint_board_s_rows_are_titled_by_the_member_s_name_and_the_row_of_no_one_is_unassigned(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    one = sprint(firm, lee, proj, "Sprint 1", starts=today(firm), ends=today(firm))
    issue(firm, lee, proj, "Alpha", sprint={"reference": one}, assignee="kim")
    issue(firm, lee, proj, "Beta", sprint={"reference": one}, assignee="lee")
    issue(firm, lee, proj, "Gamma", sprint={"reference": one})
    code, page = call(web, "GET", f"/views/project-management-sprint?of={one}", token(firm, "lee"))
    assert code == 200
    names = _lane_names(page)
    assert names == sorted([firm.member("kim")["name"], firm.member("lee")["name"]], key=str.casefold) + ["Unassigned"], names
    assert "kim" not in names and ">None<" not in page


def test_a_lane_of_a_reference_is_titled_by_the_record_it_points_at_and_a_lane_of_no_one_is_none(firm):
    """The rule is the core's: a lane field that is a reference or a person is named as a card names it."""
    lee = firm.member("lee")
    web_ = project(firm, lee, "WEB")
    ops = project(firm, lee, "OPS")
    issue(firm, lee, web_, "Alpha", kind="Bug")
    issue(firm, lee, ops, "Beta", kind="Bug")
    w, _ = viewmod.widget({"kind": "board", "type": "Bug", "group_by": "status", "lanes": "owned_by",
                           "columns": ["title"]}, 0)
    board = viewmod.compute(firm, lee, viewmod.View(id="t", title="T", widgets=[w]))[0]
    assert sorted(n.split(" ", 1)[1] for n in board["lane_names"].values()) == ["Project OPS", "Project WEB"]  # its key, then its title
    assert set(board["lane_names"]) == set(board["lanes_of"])
    by_member = viewmod.widget({"kind": "board", "type": "Bug", "group_by": "status", "lanes": "assignee",
                                "columns": ["title"]}, 0)[0]
    got = viewmod.compute(firm, lee, viewmod.View(id="t", title="T", widgets=[by_member]))[0]
    assert got["lane_names"] == {"none": "Unassigned"}


def _board_columns(web, firm, ref, tab="view-project-management-board"):
    code, page = call(web, "GET", f"/records/{ref}?tab={tab}", token(firm, "lee"))
    assert code == 200
    return _columns(page)


def test_a_board_has_no_column_for_a_state_its_issues_cannot_reach_but_a_review_project_s_has_it(firm, web):
    lee = firm.member("lee")
    plain = project(firm, lee, "WEB", "project-management-simple")
    review = project(firm, lee, "OPS", "project-management-review")
    empty_review = project(firm, lee, "REV", "project-management-review")
    issue(firm, lee, plain, "Alpha", kind="ProjectTask")  # (a task: a story would be under an epic, and the board has its states)
    issue(firm, lee, review, "Beta", kind="ProjectTask")
    assert _board_columns(web, firm, plain) == ["To do", "In progress", "Done", "Won't do"]
    assert _board_columns(web, firm, review) == ["To do", "In progress", "In review", "Done", "Won't do"]
    # a project of the review workflow with no issue yet still offers where an issue will go
    assert "In review" in _board_columns(web, firm, empty_review)
    # the sprint board too: a sprint's issues are of the project's workflow
    for proj, wanted in ((plain, False), (review, True)):
        one = sprint(firm, lee, proj, "Sprint 1")
        issue(firm, lee, proj, "In it", kind="ProjectTask", sprint={"reference": one})
        code, page = call(web, "GET", f"/views/project-management-sprint?of={one}", token(firm, "lee"))
        assert code == 200 and ("In review" in _columns(page)) is wanted, _columns(page)


def test_a_column_with_a_card_in_it_is_kept_whatever_the_states_its_workflow_has(firm):
    lee = firm.member("lee")
    plain = project(firm, lee, "WEB", "project-management-simple")
    v = firm.view("project-management-board")
    board = next(w for w in viewmod.compute(firm, lee, v, viewmod.context(firm, lee, v, plain)) if w["kind"] == "board")
    assert board["reach"] == ["todo", "in-progress", "done", "wont-do"]  # no issue yet: the project's own workflow
    labels = lambda groups: [c["label"] for c in viewmod.board_columns(board["board_columns"], groups,
                                                                       {k: len(r) for k, r in groups.items()}, board["reach"])]
    assert "In review" not in labels({})
    assert "In review" in labels({"in-review": [{"id": "x"}]})  # a card is there: its column stays


def test_a_project_s_page_opens_on_its_board_and_its_details_are_the_next_tab(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB", description="Rebuild the public website")
    issue(firm, lee, proj, "Alpha")
    tok = token(firm, "lee")
    code, page = call(web, "GET", f"/records/{proj}", tok)
    assert code == 200
    tabs = re.findall(r'<a href="\?tab=([^"]+)"( aria-current=page)?>([^<]+)</a>', page.split('<nav class="tabs"', 1)[1]
                      .split("</nav>", 1)[0])
    assert [t[2] for t in tabs][:2] == ["Board", "Details"], tabs
    assert tabs[0][1] and not tabs[1][1]  # the board is the one open
    first = page.index("Issues by status")
    assert first < page.index("Alpha") and "<table class='kv'>" not in page and "Rebuild the public website" not in page
    assert '<div class="issue wide">' in page  # it has the page's width; the side column is below it
    code, details = call(web, "GET", f"/records/{proj}?tab=details", tok)
    assert "<table class='kv'>" in details and "Issues by status" not in details
    code, edit = call(web, "GET", f"/records/{proj}?edit=1", tok)  # Edit still opens the form
    assert 'class="card stack editing"' in edit and "Issues by status" not in edit


def test_a_view_that_leads_is_of_one_record_and_is_true_or_false():
    base = 'id = "client-work"\ntitle = "Work"\n'
    widget = '\n[[widget]]\nkind = "table"\ntype = "Job"\n'
    assert viewmod.parse(base + 'of = "Job"\nlead = true\n' + widget).lead is True
    assert viewmod.parse(base + 'of = "Job"\n' + widget).lead is False
    for text, said in ((base + "lead = true\n" + widget, "lead: a view that leads is of one record"),
                       (base + 'of = "Job"\nlead = "yes"\n' + widget, "lead: true or false")):
        with pytest.raises(Exception) as exc:
            viewmod.parse(text)
        assert said in str(exc.value.args[0] if exc.value.args else exc.value), exc.value
    assert viewmod.to_toml(viewmod.doc_of(base + 'of = "Job"\nlead = true\n' + widget)).count("lead = true") == 1


# ------------------------------------------------------------------------------------------------- in a browser
def _measure(page: str, width: int, script: str) -> dict:
    """The page drawn at ``width`` in headless Chrome with its own stylesheet; ``script`` returns what to read."""
    from test_wiki_editor import _chrome
    exe = _chrome()
    if not exe:
        pytest.skip("no headless Chrome here")
    doc = re.sub(r'<link rel="stylesheet" href="/static/app.css">', lambda m: f"<style>{assets.CSS}</style>", page)
    doc = re.sub(r"<script[^>]*src=[^>]*></script>", "", doc)
    doc = doc.replace("</body>", "<pre id=out></pre><script>window.addEventListener('load', () => {"
                      "document.getElementById('out').textContent = JSON.stringify((() => {" + script + "})());});</script></body>")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        env = dict(os.environ)
        if os.environ.get("NOVA_TEST_CHROME_LIBS"):
            env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
        try:
            ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/u",
                                  f"--window-size={width},900", "--virtual-time-budget=5000", "--dump-dom",
                                  "file://" + path], capture_output=True, text=True, timeout=90, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            pytest.skip(f"Chrome did not run: {exc}")
    if ran.returncode != 0 or '<pre id="out">' not in ran.stdout:
        pytest.skip("Chrome did not run: " + ran.stderr[-300:])
    return json.loads(html.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0]))


READ = """
const b = document.querySelector('.board'), cols = [...b.querySelectorAll('.col')], box = b.getBoundingClientRect();
const last = cols[cols.length - 1].getBoundingClientRect();
return {inner: window.innerWidth, page: document.documentElement.scrollWidth, n: cols.length,
        lastRight: last.right, boxRight: box.right, scrolls: b.scrollWidth > b.clientWidth + 1,
        overflow: getComputedStyle(b).overflowX};
"""


def test_in_a_browser_the_last_column_of_each_board_is_whole_in_view_or_the_board_scrolls_in_its_own_box(firm, web):
    lee = firm.member("lee")
    for code, flow in (("WEB", "project-management-simple"), ("OPS", "project-management-review")):
        proj = project(firm, lee, code, flow)
        issue(firm, lee, proj, "Alpha")
        one = sprint(firm, lee, proj, f"Sprint {code}")
        issue(firm, lee, proj, "In it", sprint={"reference": one}, assignee="kim")
        for path in (f"/records/{proj}", f"/views/project-management-sprint?of={one}"):
            _, page = call(web, "GET", path, token(firm, "lee"))
            page = page.replace("<head>", "<head><base href='http://127.0.0.1/'>")
            for width in (1360, 1700):
                got = _measure(page, width, READ)
                assert got["page"] <= got["inner"], (path, width, got)  # the page itself never clips or scrolls
                assert got["lastRight"] <= got["boxRight"] + 1, (path, width, got)  # the last column is whole
            phone = _measure(page, 500, READ)  # headless Chrome draws no window narrower than this
            assert phone["page"] <= phone["inner"] and phone["scrolls"] and phone["overflow"] == "auto", (path, phone)


def _lane_columns(page: str) -> list[str]:
    """The columns of a board with lanes: each lane repeats them, so the first lane's."""
    cols = _columns(page)
    return cols[:cols.index(cols[0], 1)] if cols.count(cols[0]) > 1 else cols


def _column_counts(page: str) -> dict[str, list[str]]:
    """How many each column says it holds, in each lane."""
    found: dict[str, list[str]] = {}
    for n, c in re.findall(r'<span class="col-name">([^<]*)</span><span class="n[^"]*"[^>]*>(\d+)', page):
        found.setdefault(html.unescape(n), []).append(c)
    return found


def test_a_completed_sprint_s_board_has_the_columns_of_its_project_s_board_and_won_t_do_is_not_done(firm, web):
    from test_projects import do, sprint_work
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    one = sprint(firm, lee, proj, "Sprint 2")
    finished = issue(firm, lee, proj, "Finished", kind="ProjectTask", sprint={"reference": one}, assignee="kim")
    dropped = issue(firm, lee, proj, "Dropped", kind="ProjectTask", sprint={"reference": one}, assignee="kim")
    issue(firm, lee, proj, "Still open", kind="ProjectTask", sprint={"reference": one}, assignee="kim")
    do(firm, kim, finished, "begin", "started")
    do(firm, kim, finished, "work", "finished", note="Done")
    do(firm, kim, dropped, "begin", "dropped", reason="Not needed")
    sprint_work(firm, lee, one, "start", "started")
    sprint_work(firm, lee, one, "complete", "completed", carry_to=None)  # the open one goes back to the backlog
    code, page = call(web, "GET", f"/views/project-management-sprint?of={one}", token(firm, "lee"))
    assert code == 200
    board = _board_columns(web, firm, proj)  # the project board's columns: the workflow's states, in order
    assert _lane_columns(page) == board == ["To do", "In progress", "Done", "Won't do"]
    counts = _column_counts(page)  # a column says how many it holds in all the lanes
    assert set(counts["Done"]) == {"1"} and set(counts["Won't do"]) == {"1"}, counts
    sections: dict[str, str] = {}  # each column's cards, from every lane
    for n, body in re.findall(r'<section class="col[^"]*"[^>]*aria-label="([^"]*)">(.*?)</section>', page, re.S):
        sections[html.unescape(n)] = sections.get(html.unescape(n), "") + body
    assert "Dropped" in sections["Won't do"] and "Dropped" not in sections["Done"]
    assert "Finished" in sections["Done"]


def test_a_sprint_board_of_a_review_project_has_in_review_between_in_progress_and_done_and_won_t_do_last(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "OPS", "project-management-review")
    one = sprint(firm, lee, proj, "Sprint 1")
    issue(firm, lee, proj, "In it", kind="ProjectTask", sprint={"reference": one})
    code, page = call(web, "GET", f"/views/project-management-sprint?of={one}", token(firm, "lee"))
    assert _lane_columns(page) == ["To do", "In progress", "In review", "Done", "Won't do"] == _board_columns(web, firm, proj)


def test_the_dialog_that_completes_a_sprint_names_its_empty_choice_back_to_the_backlog(firm, web):
    from conftest import item_for
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    one, two = sprint(firm, lee, proj, "Sprint 1"), sprint(firm, lee, proj, "Sprint 2")
    from test_projects import sprint_work
    sprint_work(firm, lee, one, "start", "started")
    run = next(r for r in firm.engine.runs(record=one) if r["workflow_id"] == "project-management-sprint" and r["status"] == "running")
    code, page = call(web, "GET", f"/items/{item_for(firm, run, 'complete')}/answer", token(firm, "lee"))
    assert code == 200
    options = re.findall(r'name="carry_to" value="([^"]*)"[^>]*> <span>([^<]*)</span>', page)
    assert options == [("", "Back to the backlog"), (two, "Sprint 2")], options
    assert ">None<" not in page and "none: the backlog" not in page
    # leaving it as it is sends the unfinished issues to the backlog (the stored value is still empty)
    left = issue(firm, lee, proj, "Left", sprint={"reference": one})
    sprint_work(firm, lee, one, "complete", "completed", carry_to="")
    assert firm.read_record(lee, left).get("sprint") in (None, {}, "")


def test_the_sprint_page_says_why_it_cannot_be_started_as_the_dialog_does(firm, web):
    from test_projects import sprint_work
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    one, two = sprint(firm, lee, proj, "Sprint 1"), sprint(firm, lee, proj, "Sprint 2")
    sprint_work(firm, lee, one, "start", "started")
    code, page = call(web, "GET", f"/records/{two}", token(firm, "lee"))
    assert code == 200
    panel = html.unescape(page.split("What you may not do here, and why</summary>", 1)[1].split("</details>", 1)[0])
    assert "<li>Can't start the sprint: Sprint 1 of this project is still active.</li>" in panel, panel
    assert "to move a sprint to active" not in panel and "<b>Active</b>" not in panel
    # the dialog's refusal says the same
    with pytest.raises(Exception) as caught:
        sprint_work(firm, lee, two, "start", "started")
    assert "Can't start the sprint: Sprint 1 of this project is still active." in str(caught.value)
