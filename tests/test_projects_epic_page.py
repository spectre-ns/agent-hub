"""An epic's page, Jira-like: how far it is (a bar by issue and one by points), its issues at every level as a table
(key, title, status, assignee, points) with "Add a story", its own words when it has none, and the roadmap's bar
saying how much of each epic is done. The numbers, the bars, the chart and the table agree. The view options under
them (a stacked chart, a widget's ``add`` and ``empty``, a timeline's ``progress``) are checked as any view's are."""

import contextlib
import html
import re
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

from nova import views as viewmod
from nova.web.server import App, make_handler
from test_drag_in_browser import _in_chrome
from test_projects import do, firm, issue, project, web  # noqa: F401 - fixtures
from test_web import call, token


@contextlib.contextmanager
def served(firm):
    """The firm's pages on a port of their own, as the ``web`` fixture serves them (for the rules' statements)."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()


def _three_levels(firm):
    """Epic > story (5 points, done) and story (3) > two subtasks (2 and 4): the epic's subtree is four issues deep."""
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    epic = issue(firm, lee, proj, "Checkout", kind="Epic", points=50)  # the epic's own points are never its own subtree's
    first = issue(firm, lee, proj, "Pay by card", kind="Story", parent={"reference": epic}, points=5, assignee="kim")
    second = issue(firm, lee, proj, "Saved carts", kind="Story", parent={"reference": epic}, points=3)
    task = issue(firm, lee, proj, "Keep the cart", kind="Subtask", parent={"reference": second}, points=2)
    bug = issue(firm, lee, proj, "Cart is empty", kind="Subtask", parent={"reference": second}, points=4)
    other = issue(firm, lee, proj, "Search", kind="Epic")
    issue(firm, lee, proj, "Index titles", kind="Story", parent={"reference": other}, points=8)  # not under the epic
    do(firm, kim, first, "begin", "started")
    do(firm, kim, first, "work", "finished", note="Done")
    return proj, epic, {"first": first, "second": second, "task": task, "bug": bug}


def _epic_widgets(firm, who, epic):
    v = firm.view("project-management-epic")
    return {w["title"]: w for w in viewmod.compute(firm, who, v, viewmod.context(firm, who, v, epic))}


def _section(page: str, title: str) -> str:
    """The view's card titled ``title``, from its heading to the next card."""
    at = re.search(r"<h2>" + re.escape(title) + r"(?: <span class='badge'>|</h2>)", page).start()
    return page[at:page.find('<div class="dash-cell', at) if '<div class="dash-cell' in page[at:] else None]


def _started(firm, epic_parts):
    """Saved carts (3 points) is begun, so the epic has a story done, one in progress and two to do."""
    firm.update_record(firm.member("lee"), epic_parts["second"], {"assignee": "kim"})
    do(firm, firm.member("kim"), epic_parts["second"], "begin", "started")


def test_the_epic_says_how_far_it_is_by_issue_and_by_points_and_the_bars_agree_with_its_numbers(firm, web):
    lee = firm.member("lee")
    _, epic, made = _three_levels(firm)
    _started(firm, made)
    got = _epic_widgets(firm, lee, epic)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    assert code == 200
    by_issue = html.unescape(re.search(r"<div class='stackbar' role='img' aria-label='([^']*)'",
                                       _section(page, "Progress")).group(1))
    by_points = html.unescape(re.search(r"<div class='stackbar' role='img' aria-label='([^']*)'",
                                        _section(page, "Progress in story points")).group(1))
    assert by_issue == "Progress: Done 1, In progress 1, To do 2", by_issue
    assert by_points == "Progress in story points: Done 5, In progress 3, To do 6", by_points
    legend = re.findall(r"<li><span class='stack-key \w+'></span>([^<]+) <b>(\d+)</b></li>", _section(page, "Progress"))
    assert legend == [("Done", "1"), ("In progress", "1"), ("To do", "2")], legend  # no "Won't do 0": a part of none is left out
    # the bar's parts are as wide as their share, each in its state's tone
    parts = re.findall(r"<span class='stack-part (\w+)' style='width:([\d.]+)%'", _section(page, "Progress"))
    assert [(c, round(float(w))) for c, w in parts] == [("success", 25), ("inprogress", 25), ("default", 50)], parts
    # the same numbers as the counts, the chart by status and the table of its issues
    assert got["Under it, at every level"]["total"] == 4 == len(got["Its issues"]["tree"])
    assert got["Not done yet, at every level"]["total"] == 3
    assert got["Points in total"]["number"] == 14 and got["Points done"]["number"] == 5
    chart = _section(page, "By status")
    assert re.findall(r"<th scope='row'>([^<]+)</th>", chart) == ["To do", "In progress", "Done"]  # lifecycle order
    points = _section(page, "Points by status")
    assert re.findall(r"<th scope='row'>([^<]+)</th>", points) == ["To do", "In progress", "Done"]


def test_the_legend_lists_a_part_with_none_only_when_every_part_has_none(firm):
    from nova.web.records_pages import RecordPages
    from nova.web import records_pages
    parts = [{"states": ["done"], "label": "Done"}, {"states": ["wont-do"], "label": "Won't do"}]
    w = {"board_columns": parts, "empty": "Nothing under it yet.", "texts": {}}
    srt = firm.record_type("Epic")
    bar = RecordPages._stack_bar(object.__new__(RecordPages), w, srt, {"done": 3, "wont-do": 0}, str, "Progress")
    assert "Done <b>3</b>" in bar and "Won&#x27;t do" not in bar and "Won't do" not in bar
    nothing = RecordPages._stack_bar(object.__new__(RecordPages), w, srt, {"done": 0, "wont-do": 0}, str, "Progress")
    assert "Nothing under it yet." in nothing and "stack-legend" not in nothing  # all none: its own words, no legend
    assert records_pages


def test_an_epic_s_outline_puts_stage_2_before_stage_10(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    epic = issue(firm, lee, proj, "Plan", kind="Epic")
    for n in (10, 2, 0, 11, 1):
        issue(firm, lee, proj, f"Stage {n}: part", kind="Story", parent={"reference": epic})
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    titles = re.findall(r'<a href="[^"]*">(Stage \d+: part)</a>', _section(page, "Its issues"))
    assert code == 200 and titles == [f"Stage {n}: part" for n in (0, 1, 2, 10, 11)], titles


def test_the_epic_s_issues_are_a_table_of_key_title_status_assignee_and_points_at_every_level(firm, web):
    lee = firm.member("lee")
    _, epic, made = _three_levels(firm)
    _started(firm, made)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    tree = _section(page, "Its issues")
    assert code == 200 and "<ul class='tree cols'>" in tree
    head = re.search(r"<li class='tree-head' aria-hidden='true'>(.*?)</li>", tree).group(1)
    assert re.findall(r"<span[^>]*>([^<]+)</span>", head) == ["Name", "Status", "Assignee", "Points"], head
    rows = re.findall(r'<li style="--depth:(\d)"><span class="key">([A-Z]+-\d+)</span> <a href="[^"]*">([^<]+)</a>(.*?)</li>',
                      tree)
    assert [(d, t) for d, _, t, _ in rows][:2] == [("0", "Pay by card"), ("0", "Saved carts")]
    assert sorted((d, t) for d, _, t, _ in rows[2:]) == [("1", "Cart is empty"), ("1", "Keep the cart")]  # under Saved carts
    first = rows[0][3]  # its status as a lozenge, who has it, its points; each column named for a screen reader
    assert re.search(r"<span class=\"vh\">Status: </span><span class=['\"]loz[^>]*>Done<", first), first
    assert "<span class=\"vh\">Assignee: </span>" in first and ">5</span>" in first
    assert re.search(r">In progress<", rows[1][3]) and re.search(r">To do<", rows[2][3])


def test_add_a_story_opens_the_create_with_the_epic_filled_in(firm, web):
    lee = firm.member("lee")
    proj, epic, _ = _three_levels(firm)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    tree = _section(page, "Its issues")
    link = re.search(r'<a class="btn secondary" href="([^"]+)" data-modal>Add a story</a>', tree)
    assert code == 200 and link, tree[:600]
    href = html.unescape(link.group(1))
    assert href == "/records/Story/new?" + urllib.parse.urlencode({"owned_by": epic})
    code, form = call(web, "GET", href, token(firm, "lee"))
    assert code == 200 and epic.split("/")[1] in form  # the epic (its project is the epic's)
    # made as any create: the new story is under the epic
    story = issue(firm, lee, proj, "Pay later", kind="Story", parent={"reference": epic})
    assert story.split("/")[1] in _section(call(web, "GET", f"/records/{epic}?tab=view-project-management-epic",
                                                token(firm, "lee"))[1], "Its issues")


def test_add_is_offered_only_to_someone_who_may_create_one(firm, web, monkeypatch, epic=None):
    epic = epic or _three_levels(firm)[1]
    from nova.web.records_pages import RecordPages
    monkeypatch.setattr(RecordPages, "_may_create", lambda self, me, rtype: me["id"] != "lee")
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    assert code == 200 and "Add a story" not in _section(page, "Its issues")


def test_an_epic_with_no_stories_says_so_in_its_own_words_and_still_offers_to_add_one(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    epic = issue(firm, lee, proj, "Empty", kind="Epic")
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    tree = _section(page, "Its issues")
    assert code == 200 and "No stories yet. Plan them from a page, or add one." in tree and "Add a story" in tree
    assert "Nothing under it yet." in _section(page, "Progress")
    assert "No story points yet." in _section(page, "Progress in story points")


def test_the_board_and_the_backlog_say_each_issue_s_epic(firm, web):
    lee = firm.member("lee")
    proj, epic, _ = _three_levels(firm)
    tok = token(firm, "lee")
    for tab in ("view-project-management-board", "view-project-management-backlog"):
        code, page = call(web, "GET", f"/records/{proj}?tab={tab}", tok)
        assert code == 200
        card = page[page.index("Saved carts</"):][:1500]  # open, so on the backlog too
        assert "Checkout" in card, (tab, card)  # the epic it is under


def test_the_roadmap_says_how_much_of_each_epic_is_done_of_what_the_reader_may_read(firm, web):
    lee, ana = firm.member("lee"), firm.member("ana")
    proj, epic, made = _three_levels(firm)
    firm.update_record(lee, epic, {"starts": "2026-11-01", "due": "2026-12-31"})
    dropped = issue(firm, lee, proj, "Gift cards", kind="Story", parent={"reference": epic})
    do(firm, lee, dropped, "begin", "dropped", reason="Not this year")  # not counted: it will not be done
    v = firm.view("project-management-roadmap")

    def bar(who):
        return next(b for w in viewmod.compute(firm, who, v, viewmod.context(firm, who, v, None))
                    if w["title"] == "Epics" for b in w["bars"] if b["title"] == "Checkout")
    assert (bar(lee)["done"], bar(lee)["of"]) == (1, 4)  # every level under it, as its page counts them
    # a part of the tree in a private project the reader is no member of is not counted for her: the subtasks of a
    # story in another project's scope (a part takes its owner's scope) are left out of her count
    private = project(firm, lee, "SEC", members=["lee"], private=True)
    row = firm.db.records.get(made["second"])
    firm.db.records.set(made["second"], {"data": row["data"], "scope": private})
    assert (bar(lee)["done"], bar(lee)["of"]) == (1, 4) and (bar(ana)["done"], bar(ana)["of"]) == (1, 2)
    code, page = call(web, "GET", "/views/project-management-roadmap", token(firm, "lee"))
    said = html.unescape(page)
    assert code == 200 and "1 of 4 done" in said and "tl-done" in page, said[said.find("Epics"):][:2000]


def _check(firm, **kw):
    of = kw.pop("_of", "Epic")
    w, wrong = viewmod.widget({"source": "records", **kw}, 0)
    return wrong or firm.check_view(viewmod.View(id="t", title="T", of=of, widgets=[w]))


def test_the_new_view_options_are_checked_as_any_view_s_are(firm):
    ok = dict(kind="tree", type="Issue", via="owned_by", columns=["status"])
    assert _check(firm, **ok, add="Story", empty="None yet.") == []
    assert "add: there is no record type 'Storey'" in " ".join(_check(firm, **ok, add="Storey"))
    assert "is a family of types" in " ".join(_check(firm, **ok, add="Issue"))
    assert "add is for a widget of records with via" in " ".join(
        _check(firm, kind="tree", type="Issue", add="Story"))
    assert "empty is the words" in " ".join(_check(firm, **ok, empty=" "))
    chart = dict(kind="chart", type="Issue", via="owned_by", group_by="status")
    assert _check(firm, **chart, stack=True, column=[{"label": "Done", "states": ["done"]}]) == []
    assert "stack" in " ".join(_check(firm, **chart, stack="yes"))
    assert "wip" in " ".join(_check(firm, **chart, stack=True, column=[{"label": "Done", "states": ["done"], "wip": 2}]))
    assert "column is for a board" in " ".join(_check(firm, **chart, column=[{"label": "Done", "states": ["done"]}]))
    good = {"type": "Issue", "via": "owned_by", "done": "record.status == 'done'"}
    w, wrong = viewmod.widget({"source": "records", "kind": "timeline", "type": "Epic", "start": "starts",
                               "end": "due", "progress": good}, 0)
    assert wrong == [] and firm.check_view(viewmod.View(id="t", title="T", widgets=[w])) == []
    for bad, said in (({**good, "type": "Nope"}, "Nope"), ({**good, "via": "project"}, "project"),
                      ({**good, "done": "record.colour == 'red'"}, "colour"), ({"type": "Issue"}, "needs via")):
        w, wrong = viewmod.widget({"source": "records", "kind": "timeline", "type": "Epic", "start": "starts",
                                   "end": "due", "progress": bad}, 0)
        problems = wrong or firm.check_view(viewmod.View(id="t", title="T", widgets=[w]))
        assert any(said in p for p in problems), (bad, problems)
    assert "progress is for a timeline" in " ".join(_check(firm, **chart, progress=good))


def test_the_epic_page_in_the_browser_draws_its_bars_as_wide_as_their_shares_and_lines_up_its_table(firm, web):
    """Run in headless Chrome (NOVA_TEST_CHROME_LIBS=<dir>) on the epic's own markup: the progress bar's parts fill it
    in their shares, side by side; each column of the issues lines up under its name; "Add a story" is shown."""
    _, epic, made = _three_levels(firm)
    _started(firm, made)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    grid = page[page.index('<div class="dash-grid">'):]
    end = grid.index("</ul>", grid.index("<ul class='tree cols'>")) + len("</ul>")
    grid = grid[:end] + "</div></div></div>"  # through the tree's card
    assert code == 200 and "stackbar" in grid and "tree cols" in grid
    got = _in_chrome(f'<div style="width:1100px">{grid}</div>', """
    const bar = document.querySelector(".stackbar"), parts = [...bar.querySelectorAll(".stack-part")];
    out.bar = Math.round(rect(bar).width);
    out.parts = parts.map((p) => Math.round(rect(p).width));
    out.row = parts.map((p) => Math.round(rect(p).top));
    out.filled = parts.map((p) => getComputedStyle(p).backgroundColor);
    const lefts = (i) => [...document.querySelectorAll("ul.tree.cols li")].map((li) =>
      Math.round(rect(li.querySelectorAll(".tree-c")[i]).left));
    out.status = lefts(0); out.points = lefts(2);
    const add = [...document.querySelectorAll("a.btn")].find((a) => a.textContent === "Add a story");
    out.add = add ? rect(add).width > 0 : false;
    say();
    """)
    assert abs(sum(got["parts"]) - got["bar"]) <= 2, got  # the parts fill the bar
    assert [round(p / got["bar"] * 4) for p in got["parts"]] == [1, 1, 2], got  # in their shares
    assert len(set(got["row"])) == 1, got  # side by side
    assert len(set(got["filled"])) == 3 and "rgba(0, 0, 0, 0)" not in got["filled"], got  # each in its own colour
    assert len(set(got["status"])) == 1 and len(set(got["points"])) == 1, got  # columns line up, head included
    assert got["add"], got


def test_a_bar_s_progress_is_drawn_as_its_done_share_and_kept_whole_when_its_name_is_cut():
    from datetime import date
    from nova.web import timeline
    bars = [{"ref": "Epic/a", "title": "Checkout", "start": date(2026, 3, 1), "end": date(2026, 3, 31),
             "group": "", "done": 1, "of": 4},
            {"ref": "Epic/b", "title": "Later", "start": date(2026, 5, 1), "end": date(2026, 5, 31), "group": ""}]
    svg = timeline.draw(bars, date(2026, 3, 15), title="Epics", href=lambda r: "/records/" + r)
    part = re.search(r"<rect class='tl-mark tl-part[^>]*width='([\d.]+)'", svg) or re.search(
        r'<rect class="tl-mark tl-part[^>]*width="([\d.]+)"', svg)
    done = re.search(r"<rect class=['\"]tl-done['\"][^>]*width=['\"]([\d.]+)['\"]", svg)
    assert part and done, svg[:1500]
    assert abs(float(done.group(1)) / float(part.group(1)) - 0.25) < 0.02  # a quarter of the bar is solid
    said = html.unescape(svg)  # in its name (cut to the room it has), its tooltip and a Done column of its dates
    assert "(1 of 4 done)" in said and ", 1 of 4 done" in said and ">Done</th>" in svg, said
    # a name with too little room beside it is cut, and its progress is kept whole after it
    x, anchor, text = timeline._name_at({"title": "Self-service environments", "x0": 20.0, "x1": 700.0,
                                         "done": 0, "of": 5}, 16, 884)
    assert text.endswith(" (0 of 5 done)") and "…" in text, text
