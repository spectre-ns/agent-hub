"""A card on a view's grid is as tall as what it shows: a bar chart's height follows its number of bars, and a card is
not stretched to the height of the one beside it. Each takes the real path (the epic's tab, the view's own page)."""

import re

from nova.web import assets
from test_drag_in_browser import _in_chrome
from test_projects import firm, issue, project, web  # noqa: F401 - fixtures
from test_web import call, token


def rule(css: str, selector: str) -> str:
    """What the stylesheet says for exactly this selector."""
    found = re.search(r"(?:^|[}/])\s*" + re.escape(selector) + r"\{([^}]*)\}", css)
    assert found, f"no rule for {selector}"
    return re.sub(r"\s+", "", found.group(1))


def an_epic_with_two_stories(firm, who="lee"):
    lee = firm.member(who)
    proj = project(firm, lee, "WEB")
    epic = issue(firm, lee, proj, "Checkout", kind="Epic")
    for title in ("Pay by card", "Pay by cheque"):
        issue(firm, lee, proj, title, kind="Story", parent={"reference": epic})
    return epic


def test_a_views_rows_hold_no_height_of_their_own_and_its_cards_are_not_stretched_to_one_another():
    grid = rule(assets.CSS, ".dash-grid")
    assert "grid-auto-rows:auto" in grid and "align-items:start" in grid, grid
    assert "56px" not in grid and "stretch" not in grid, grid


def test_the_epic_s_chart_sits_in_the_row_of_the_numbers_beside_it_and_the_issues_under_that(firm, web):
    epic = an_epic_with_two_stories(firm)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    assert code == 200
    cells = re.findall(r'<div class="dash-cell k-(\w+)" style="grid-column:(\d+)/span (\d+);grid-row:(\d+)/span (\d+)"',
                       page)
    assert [(k, row, high) for k, _, _, row, high in cells] == [
        ("chart", "1", "1"), ("chart", "1", "1"),                        # how far it is: by issue and by points
        ("count", "2", "1"), ("count", "2", "1"), ("chart", "2", "1"),   # the issues under it, by status
        ("count", "3", "1"), ("count", "3", "1"), ("chart", "3", "1"),   # and their points
        ("tree", "4", "1")], cells
    by_status = page.split("Points by status", 1)[0]
    assert by_status.count("<tr><th scope='row'>") == 1  # the two stories are both to do: one bar


def test_the_views_that_chart_beside_numbers_ask_the_chart_for_one_row_like_the_numbers(firm):
    """A widget's rows place it; no view asks a chart for a row of its own that nothing else is in."""
    for vid in ("project-management-epic", "project-management-release"):
        grids = {w["title"]: w["grid"] for w in firm.view(vid).widgets}
        numbers = [g for t, g in grids.items() if t != "By status" and g["x"] < grids["By status"]["x"]
                   and g["y"] == grids["By status"]["y"]]
        assert grids["By status"]["h"] == 1 and numbers and all(g["h"] == 1 for g in numbers), (vid, grids)


def test_each_bar_has_its_label_and_its_value_on_its_own_row(firm, web):
    epic = an_epic_with_two_stories(firm)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    row = re.search(r"<tr><th scope='row'>To do</th><td><div class='bar-row'><span class='bar-track'>"
                    r"<span class='bar' style='width:100%'></span></span><span class='bar-n'>2</span></div></td></tr>",
                    page)
    assert code == 200 and row, page[page.index("class='chart'"):][:400]
    css = assets.CSS
    assert "display:flex" in rule(css, ".bar-row") and "flex:none" in rule(css, ".bar-n")


def test_a_bar_chart_is_as_tall_as_its_bars_and_the_numbers_beside_it_keep_their_own_height(firm, web):
    """Run in headless Chrome (NOVA_TEST_CHROME_LIBS=<dir>) on the epic's own markup: one bar leaves no block under it;
    five more bars make the chart's card taller and leave the card beside it as tall as it was."""
    epic = an_epic_with_two_stories(firm)
    code, page = call(web, "GET", f"/records/{epic}?tab=view-project-management-epic", token(firm, "lee"))
    grid = page[page.index('<div class="dash-grid">'):]
    end = "</tbody></table></div></div>"  # the chart's cell: the tree's follows it
    grid = grid[:grid.index(end) + len(end)] + "</div>"
    assert code == 200 and "k-chart" in grid and "k-count" in grid
    got = _in_chrome(f'<div style="width:1000px">{grid}</div>', """
    // the chart of bars beside the numbers ("By status"), not the stacked progress bar above them
    const chart = [...document.querySelectorAll(".dash-cell.k-chart")].find((c) => c.querySelector(".chart"));
    const count = document.querySelector(".dash-cell.k-count");
    const size = (n) => Math.round(rect(n).height);
    const under = () => Math.round(rect(chart).bottom - rect(chart.querySelector(".chart")).bottom);
    out.one = { chart: size(chart), count: size(count), under: under() };
    const mid = (n) => Math.round((rect(n).top + rect(n).bottom) / 2);
    const bar = chart.querySelector(".bar"), n = chart.querySelector(".bar-n"), label = chart.querySelector("th");
    out.line = { bar: mid(bar), value: mid(n), label: mid(label), full: rect(bar).right <= rect(n).left };
    const row = chart.querySelector(".chart tbody tr");
    for (let i = 0; i < 5; i++) row.parentNode.appendChild(row.cloneNode(true));
    out.six = { chart: size(chart), count: size(count), under: under() };
    say();
    """)
    one, six = got["one"], got["six"]
    assert one["under"] <= 13, got  # the card's own padding under the bar, and no block
    assert one["chart"] <= one["count"] + 24, got  # one bar is about as tall as a number
    assert six["chart"] > one["chart"] + 100 and six["under"] <= 13, got  # more bars, a taller card
    assert six["count"] == one["count"], got  # the number's card is not stretched to it
    line = got["line"]  # a full-width bar, its label and its value are on one line, the value after the bar
    assert abs(line["bar"] - line["value"]) <= 2 and abs(line["bar"] - line["label"]) <= 2 and line["full"], got


def test_the_rows_a_view_asks_for_are_closed_up_so_no_row_is_left_empty_between_its_cards(firm, web):
    """The Issues view asks for 2, 8 and 4 rows for its parts: the page has a row for each part, one after
    another, not fourteen rows of which most hold nothing."""
    code, page = call(web, "GET", "/views/project-management-issues", token(firm, "lee"))
    cells = re.findall(r'class="dash-cell k-(\w+)" style="grid-column:\d+/span \d+;grid-row:(\d+)/span (\d+)"', page)
    assert code == 200 and [(k, row, span) for k, row, span in cells] == [
        ("count", "1", "1"), ("count", "1", "1"), ("board", "2", "1"), ("table", "3", "1")], cells
