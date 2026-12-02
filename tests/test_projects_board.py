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
    code, page = call(web, "GET", f"/views/projects-sprint?of={one}", token(firm, "lee"))
    assert code == 200
    names = _lane_names(page)
    assert names == sorted([firm.member("kim")["name"], firm.member("lee")["name"]], key=str.casefold) + ["Unassigned"], names
    assert "kim" not in names and ">None<" not in page


def test_a_lane_of_a_reference_is_titled_by_the_record_it_points_at_and_a_lane_of_no_one_is_none(firm):
    """The rule is the core's: a lane field that is a reference or a person is named as a card names it."""
    lee = firm.member("lee")
    web_ = project(firm, lee, "WEB")
    ops = project(firm, lee, "OPS")
    issue(firm, lee, web_, "Alpha")
    issue(firm, lee, ops, "Beta")
    w, _ = viewmod.widget({"kind": "board", "type": "Story", "group_by": "status", "lanes": "project",
                           "columns": ["title"]}, 0)
    board = viewmod.compute(firm, lee, viewmod.View(id="t", title="T", widgets=[w]))[0]
    assert sorted(n.split(" ", 1)[1] for n in board["lane_names"].values()) == ["Project OPS", "Project WEB"]  # its key, then its title
    assert set(board["lane_names"]) == set(board["lanes_of"])
    by_member = viewmod.widget({"kind": "board", "type": "Story", "group_by": "status", "lanes": "assignee",
                                "columns": ["title"]}, 0)[0]
    got = viewmod.compute(firm, lee, viewmod.View(id="t", title="T", widgets=[by_member]))[0]
    assert got["lane_names"] == {"none": "Unassigned"}


def _board_columns(web, firm, ref, tab="view-projects-board"):
    code, page = call(web, "GET", f"/records/{ref}?tab={tab}", token(firm, "lee"))
    assert code == 200
    return _columns(page)


def test_a_board_has_no_column_for_a_state_its_issues_cannot_reach_but_a_review_project_s_has_it(firm, web):
    lee = firm.member("lee")
    plain = project(firm, lee, "WEB", "projects-simple")
    review = project(firm, lee, "OPS", "projects-review")
    empty_review = project(firm, lee, "REV", "projects-review")
    issue(firm, lee, plain, "Alpha")
    issue(firm, lee, review, "Beta")
    assert _board_columns(web, firm, plain) == ["To do", "In progress", "Done", "Won't do"]
    assert _board_columns(web, firm, review) == ["To do", "In progress", "In review", "Done", "Won't do"]
    # a project of the review workflow with no issue yet still offers where an issue will go
    assert "In review" in _board_columns(web, firm, empty_review)
    # the sprint board too: a sprint's issues are of the project's workflow
    for proj, wanted in ((plain, False), (review, True)):
        one = sprint(firm, lee, proj, "Sprint 1")
        issue(firm, lee, proj, "In it", sprint={"reference": one})
        code, page = call(web, "GET", f"/views/projects-sprint?of={one}", token(firm, "lee"))
        assert code == 200 and ("In review" in _columns(page)) is wanted, _columns(page)


def test_a_column_with_a_card_in_it_is_kept_whatever_the_states_its_workflow_has(firm):
    lee = firm.member("lee")
    plain = project(firm, lee, "WEB", "projects-simple")
    v = firm.view("projects-board")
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
    assert '<div class="issue">' in page and 'issue wide' not in page  # the side column sits at its right, as on Details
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
    for code, flow in (("WEB", "projects-simple"), ("OPS", "projects-review")):
        proj = project(firm, lee, code, flow)
        issue(firm, lee, proj, "Alpha")
        one = sprint(firm, lee, proj, f"Sprint {code}")
        issue(firm, lee, proj, "In it", sprint={"reference": one}, assignee="kim")
        for path in (f"/records/{proj}", f"/views/projects-sprint?of={one}"):
            _, page = call(web, "GET", path, token(firm, "lee"))
            page = page.replace("<head>", "<head><base href='http://127.0.0.1/'>")
            for width in (1360, 1700):
                got = _measure(page, width, READ)
                assert got["page"] <= got["inner"], (path, width, got)  # the page itself never clips or scrolls
                assert got["lastRight"] <= got["boxRight"] + 1, (path, width, got)  # the last column is whole
            phone = _measure(page, 500, READ)  # headless Chrome draws no window narrower than this
            assert phone["page"] <= phone["inner"] and phone["scrolls"] and phone["overflow"] == "auto", (path, phone)
