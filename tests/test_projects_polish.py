"""Round-4 polish of the project-management module and the pages under it: form defaults, the sidebar, list columns, a key's
address with its query, the issue page's followers and links, the step's heading, the roadmap's axis and the card
grip. Each takes the real path (the web form or route, the real workflow)."""

import re
from datetime import date

import pytest

from nova import schema
from nova.web import assets, timeline
from nova.web.server import App
from conftest import item_for, quiet
from nova.agents.runner import run_all_local
from test_projects import (assistant, do, firm, issue, plan_of, project, run_of, sprint, sprint_work, start, today,  # noqa: F401 - fixtures
                           web)
from test_web import call, token


def selected(page: str, name: str) -> str:
    """The value a form's select starts on."""
    sel = re.search(rf'<select name="{name}".*?</select>', page, re.S)
    assert sel, f"no select {name}"
    got = re.search(r'<option value="([^"]*)" selected', sel.group(0))
    return got.group(1) if got else ""


def test_a_new_work_log_form_starts_on_today_and_on_whoever_is_logging(firm, web):
    lee = firm.member("lee")
    story = issue(firm, lee, project(firm, lee, "WEB"))
    code, page = call(web, "GET", f"/records/WorkLog/new?owned_by={story}", token(firm, "lee"))
    assert code == 200
    assert re.search(rf'<input[^>]*type="date"[^>]*name="on"[^>]*value="{today(firm)}"', page) or \
        re.search(rf'<input[^>]*name="on"[^>]*value="{today(firm)}"', page), page
    assert selected(page, "who") == "lee"
    code, page = call(web, "GET", f"/records/WorkLog/new?owned_by={story}", token(firm, "kim"))
    assert selected(page, "who") == "kim"  # whoever is making it, not a fixed person


def test_a_form_shown_again_after_a_refusal_keeps_what_was_typed_not_the_defaults(firm, web):
    lee = firm.member("lee")
    story = issue(firm, lee, project(firm, lee, "WEB"))
    code, page = call(web, "POST", "/records/WorkLog", token(firm, "lee"),
                      form={"owned_by": story, "hours": "", "on": "2026-01-05", "who": ""})
    assert code in (200, 422) and "2026-01-05" in page and f'value="{today(firm)}"' not in page
    assert selected(page, "who") == ""


def test_a_new_issue_form_starts_with_its_reporter_so_it_has_a_follower(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    tok = token(firm, "lee")
    plan = plan_of(firm, lee, proj)
    code, page = call(web, "GET", f"/records/Story/new?owned_by={plan}", tok)
    assert code == 200 and selected(page, "reporter") == "lee"
    code, _ = call(web, "POST", "/records/Story", tok,
                   form={"title": "Saved carts", "owned_by": plan, "reporter": selected(page, "reporter")})
    assert code in (200, 303)
    made = next(r for r in firm.records.search("Story", limit=None) if r["title"] == "Saved carts")
    assert [m["id"] for m in firm.following.followers(f"Story/{made['id']}", made)] == ["lee"]


def test_a_default_is_for_a_date_or_a_member_field_and_says_which_in_words():
    bad = '''id = "Job"
key = "JOB"
data_class = "clinical"
[[field]]
name = "title"
default = "today"
'''
    with pytest.raises(Exception) as why:
        schema.parse(bad)
    assert 'default is for a date field (default = "today") or a member field (default = "me"' in str(why.value)
    good = bad.replace('name = "title"\ndefault = "today"', 'name = "title"\n[[field]]\nname = "on"\ntype = "date"\n'
                       'default = "today"\n[[field]]\nname = "who"\ntype = "member"\ndefault = "me"')
    rt = schema.parse(good)
    assert {f["name"]: f["form_default"] for f in rt.fields} == {"title": None, "on": "today", "who": "me"}


def test_the_sidebar_links_epics_beside_stories_bugs_and_tasks(firm, web):
    code, page = call(web, "GET", "/records", token(firm, "lee"))
    side = re.search(r'<aside class="side".*?</aside>|<nav[^>]*class="side[^"]*".*?</nav>', page, re.S)
    links = re.findall(r'href="/records/(Epic|Story|Bug|ProjectTask)"', side.group(0) if side else page)[:4]
    assert links == ["Epic", "Story", "Bug", "ProjectTask"], links


def test_a_list_does_not_repeat_the_title_and_an_issue_list_names_the_project():
    job = '''id = "Job"
key = { from = "client.code" }
title = "{name}"
data_class = "clinical"
[[field]]
name = "client"
type = "reference"
target = ["Client"]
required = true
[[field]]
name = "name"
required = true
[[field]]
name = "stage"
[[field]]
name = "owner"
'''
    client = '''id = "Client"
key = "CLI"
title = "{name}"
data_class = "clinical"
[[field]]
name = "name"
required = true
[[field]]
name = "code"
key_code = true
required = true
'''
    docs = schema.parse_all({"Client": client, "Job": job})
    assert [f["name"] for f in schema.list_columns(docs["Job"])] == ["client", "stage", "owner"]
    assert [f["name"] for f in schema.list_columns(docs["Client"])] == ["code"]  # its name is the title column


def test_the_project_and_epic_lists_show_no_summary_column_and_epics_say_their_project(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    issue(firm, lee, proj, "Checkout", kind="Epic")
    tok = token(firm, "lee")
    code, page = call(web, "GET", "/records/Epic", tok)
    heads = re.findall(r"<th>([^<]*)</th>", page)
    assert code == 200 and "Summary" not in heads and "Project" in heads, heads
    assert "Project WEB" in page
    code, page = call(web, "GET", "/records/Project", tok)
    heads = re.findall(r"<th>([^<]*)</th>", page)
    assert heads.count("Project") == 1 and "Code" in heads, heads


def test_a_key_address_carries_its_query_to_the_page(firm):
    lee = firm.member("lee")
    story = issue(firm, lee, project(firm, lee, "WEB"))
    app = App(firm, dev=False)
    auth = {"authorization": f"Bearer {token(firm, 'lee')}"}
    for query in ("tab=history", "edit=1", "tab=links&x=1"):
        status, headers, _ = app.handle("GET", f"/{firm.key_of(story)}?{query}", auth, b"")
        assert status == 303 and headers["Location"] == f"/records/{story}?{query}", headers
    status, headers, _ = app.handle("GET", f"/{firm.key_of(story)}", auth, b"")
    assert headers["Location"] == f"/records/{story}"


def test_an_issue_page_lists_its_followers_by_name(firm, web):
    lee = firm.member("lee")
    story = issue(firm, lee, project(firm, lee, "WEB"), reporter="lee", assignee="kim")
    code, page = call(web, "GET", f"/records/{story}", token(firm, "lee"))
    side = page.split('<aside class="issue-side">', 1)[1]
    assert "<h2>Followers</h2>" in side and 'href="/team/lee"' in side and 'href="/team/kim"' in side
    lone = issue(firm, lee, project(firm, lee, "OPS"), "No reporter")
    code, page = call(web, "GET", f"/records/{lone}", token(firm, "lee"))
    assert "No one follows it yet." in page


def test_a_view_s_tab_keeps_the_page_wide_with_the_side_column_as_a_row_of_cards_and_details_keeps_it_at_the_right(firm, web):
    lee = firm.member("lee")
    epic = issue(firm, lee, project(firm, lee, "WEB"), "Customer accounts", kind="Epic")
    pages = {}
    for tab in ("details", "view-project-management-epic", "signatures", "links", "history", "work"):
        code, pages[tab] = call(web, "GET", f"/records/{epic}?tab={tab}", token(firm, "lee"))
        assert code == 200, tab
    assert 'aria-current=page>Epic<' in pages["view-project-management-epic"]  # the view's own tab
    assert '<div class="issue wide"><div>' in pages["view-project-management-epic"]  # a view has the page's width
    for tab in ("details", "signatures", "links", "history", "work"):
        assert '<div class="issue"><div>' in pages[tab] and "issue wide" not in pages[tab], tab  # the column at the right
    for tab, page in pages.items():
        assert page.count('<aside class="issue-side">') == 1, tab
        side = page.split('<aside class="issue-side">', 1)[1].split("</aside>", 1)[0]
        for head, value in (("Followers", "<"), ("Signatures", "<p>0 on this version"), ("Record", '<p class="muted">Epic')):
            block = re.search(r'<section class="side-block">(?:(?!</section>).)*?<h2>%s</h2>(?:(?!</section>).)*</section>' % head, side)
            assert block and value in block.group(0), (tab, head)  # a block's heading and its value are together
            assert block.group(0).count("<h2>") == 1, (tab, head)  # and no other block's
    css = assets.CSS
    assert ".issue.wide>.issue-side{" in css and "repeat(auto-fit,minmax(220px,1fr))" in css  # even cards, top aligned


def _side_children(aside: str) -> list[str]:
    """The direct children of an aside's HTML, each as its own markup (balanced on section/p/div/ul/h2 tags)."""
    out, depth, start, tag = [], 0, 0, re.compile(r"<(/?)(\w+)[^>]*?(/?)>")
    for m in tag.finditer(aside):
        name, closing, selfclosed = m.group(2).lower(), m.group(1), m.group(3)
        if name in ("br", "input", "img", "hr") or selfclosed:
            if depth == 0:
                out.append(m.group(0))
            continue
        if not closing:
            if depth == 0:
                start = m.start()
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                out.append(aside[start:m.end()])
    return out + ([aside[start:]] if depth else []) + ([aside] if not out and aside.strip() else [])


def test_every_direct_child_of_the_side_column_is_a_side_block_section_on_a_record_made_by_a_breakdown(firm, web):
    """"Made for" and "Started by" were bare paragraphs, so each was its own uncarded cell under a wide view tab, apart
    from the block it belongs with. Every child of the aside is one ``side-block`` section."""
    lee = firm.member("lee")
    assistant(firm)
    proj = project(firm, lee, "WEB")  # no triage: the story has the one run, the one the breakdown started
    epic = issue(firm, lee, proj, "New checkout", kind="Epic",
                 description="A guest can pay without an account. A saved cart is kept for a week.")
    run_all_local(firm, log=quiet)
    do(firm, lee, epic, "review", "approved", assignee="kim")
    story = f"Story/{firm.search_records(lee, 'Story', limit=None)[0]['id']}"
    tok = token(firm, "lee")
    seen = set()
    for ref in (story, epic):
        for tab in ("details", "view-project-management-epic", "view-project-management-story", "signatures", "links", "history", "work"):
            code, page = call(web, "GET", f"/records/{ref}?tab={tab}", tok)
            if code != 200:
                continue
            assert page.count('<aside class="issue-side">') == 1, (ref, tab)
            side = page.split('<aside class="issue-side">', 1)[1].split("</aside>", 1)[0]
            kids = _side_children(side)
            assert kids and all(re.match(r'<section class="side-block">.*</section>$', k, re.S) for k in kids), (ref, tab, kids)
            assert all(k.count("<section") == k.count("</section>") for k in kids), (ref, tab)
            for k in kids:
                assert "wp-parent" not in k or ("Made for" in k or "Started by" in k), (ref, tab)
                seen.update(w for w in ("Made for", "Started by") if w in k)
    assert seen == {"Started by"}, seen  # the story the breakdown made says which move started it
    code, page = call(web, "GET", f"/records/{story}?tab=details", tok)
    side = page.split('<aside class="issue-side">', 1)[1].split("</aside>", 1)[0]
    assert re.search(r'<section class="side-block"><p class="wp-parent', side)  # the family lines, in one card


def test_the_sprint_that_carried_an_issue_is_linked_as_carried_over_and_offers_no_new_sprint(firm, web):
    lee, kim = firm.member("lee"), firm.member("kim")
    proj = project(firm, lee, "WEB")
    one, two = sprint(firm, lee, proj, "Sprint 1"), sprint(firm, lee, proj, "Sprint 2")
    half = issue(firm, lee, proj, "Half done", sprint={"reference": one})
    sprint_work(firm, lee, one, "start", "started")
    sprint_work(firm, lee, one, "complete", "completed", carry_to=two)
    code, page = call(web, "GET", f"/records/{half}?tab=details", token(firm, "lee"))
    assert code == 200 and "Linked here" in page
    link = page.split('id="link-Sprint-h"', 1)[1].split("</header>", 1)[0]
    assert "carried over" in link and "New sprint" not in link and "/records/Sprint/new" not in link


def test_a_step_s_instructions_are_headed_apart_from_the_record_s_own_description(firm, web):
    lee = firm.member("lee")
    story = issue(firm, lee, project(firm, lee, "WEB"), description="A cart is kept for a returning visitor.")
    code, page = call(web, "GET", f"/records/{story}", token(firm, "lee"))
    assert "<h2>About this step</h2>" in page and "<h2>Description</h2>" not in page


def test_the_roadmap_puts_today_above_the_axis_and_keeps_the_last_day_inside_the_drawing():
    bars = [{"start": date(2027, 1, 4), "end": date(2027, 1, 18), "group": "", "ref": "T/1", "title": "Ship"}]
    out = timeline.draw(bars, date(2027, 1, 12), title="t", href=lambda r: "/" + r)
    today_y = float(re.search(r'class="tl-todaylabel"[^>]*y="([\d.]+)"', out).group(1))
    ticks = re.findall(r'<text class="tl-tick" x="([\d.]+)" y="([\d.]+)" text-anchor="(\w+)">([^<]*)</text>', out)
    assert ticks and all(float(y) - 12 > today_y for _, y, _, _ in ticks)  # a line of its own: no overlap
    lay = timeline.layout(bars, date(2027, 1, 12))
    for x, anchor, words in ((float(a), c, d) for a, _, c, d in ticks):
        half = len(words) * timeline.GLYPH / 2
        lo, hi = (x, x + 2 * half) if anchor == "start" else (x - 2 * half, x) if anchor == "end" else (x - half, x + half)
        assert 0 <= lo and hi <= lay["width"], (words, x, anchor)


def test_the_roadmap_sets_a_name_at_the_edge_against_it():
    bars = [{"start": date(2027, 1, 1), "end": date(2027, 1, 18), "group": "", "ref": "T/1", "title": "Ship"}]
    lay = timeline.layout(bars, date(2027, 1, 5))
    edge = max(x for x, _ in lay["ticks"])
    out = timeline.draw(bars, date(2027, 1, 5), title="t", href=lambda r: "/" + r)
    anchors = re.findall(r'class="tl-tick" x="([\d.]+)" y="[\d.]+" text-anchor="(\w+)"', out)
    assert any(a != "middle" for _, a in anchors) or edge + 20 <= lay["width"]


def test_what_can_be_dragged_shows_a_grip():
    css = assets.CSS
    assert ".tile[draggable=true]::before" in css and "[data-ranked] .rank-row[draggable=true]::before" in css
    assert "radial-gradient" in css.split(".tile[draggable=true]::before", 1)[1].split("}", 1)[0]


def test_the_views_of_charts_and_timelines_leave_no_empty_block_under_them(firm):
    """A widget's grid height is a minimum: a chart or timeline given more rows than it needs leaves an empty block in its
    card, so each says one row and grows to what it draws."""
    for vid, kinds in (("project-management-roadmap", ("timeline",)), ("project-management-reports", ("chart", "history")),
                       ("project-management-sprint-report", ("history", "chart")), ("project-management-epic", ("chart", "tree")),
                       ("project-management-release", ("chart", "table"))):
        v = firm.view(vid)
        for w in v.widgets:
            if w["kind"] in kinds:
                assert w["grid"]["h"] <= 2, (vid, w["title"], w["grid"])


def test_a_card_and_a_row_that_can_be_dragged_draw_a_grip_in_the_browser():
    """Run in headless Chrome (NOVA_TEST_CHROME_LIBS=<dir>): the grip is a drawn mark on what is draggable, and not on a
    card that is not."""
    from test_drag_in_browser import _in_chrome
    page = ('<div class="board"><div class="tile movable" id="a" draggable="true"><a class="tile-link" href="/x" '
            'draggable="false">Card</a></div><a class="tile" id="b" href="/y">Fixed</a></div>'
            '<ul data-ranked><li class="rank-row" id="r" data-place="T/1" draggable="true">Row</li></ul>')
    got = _in_chrome(page, """
    const grip = (id) => { const s = getComputedStyle(document.getElementById(id), "::before");
                           return { content: s.content, width: s.width, image: s.backgroundImage.slice(0, 15) }; };
    out.a = grip("a"); out.b = grip("b"); out.r = grip("r");
    say();
    """)
    for k in ("a", "r"):
        assert got[k]["content"] == '""' and got[k]["width"] == "10px" and got[k]["image"] == "radial-gradient", got
    assert got["b"]["content"] in ("none", "normal"), got


# ------------------------------------------------------------------------------------- round 5: the backlog's drag
def _backlog(firm, web, proj, tok):
    """The project's backlog page as it is drawn, and the places its rows offer (``data-place``, by the title
    each row shows)."""
    code, page = call(web, "GET", f"/records/{proj}?tab=view-project-management-backlog", tok)
    assert code == 200, page
    rows = {}
    for m in re.finditer(r'<li data-place="([^"]+)" data-version="([^"]*)"[^>]*class="rank-row"[^>]*>(.*?)</li>', page, re.S):
        rows[re.sub(r"<[^>]+>", "", m.group(3)).split()[1]] = (m.group(1), m.group(2))
    return page, rows


def _kinds_backlog(firm):
    lee = firm.member("lee")
    proj = project(firm, lee, "WEB")
    one = sprint(firm, lee, proj, "Sprint 1")
    a = issue(firm, lee, proj, "Alpha", kind="Story")
    b = issue(firm, lee, proj, "Beta", kind="Bug")
    c = issue(firm, lee, proj, "Gamma", kind="Story")
    return lee, proj, one, a, b, c


def test_a_row_of_the_backlog_is_placed_by_the_record_it_is_not_the_family_its_list_is_of(firm, web):
    """Stories and bugs sit in a list of Issue (the family): each row's place names its own type, and the drop the
    page makes with that value, to the real route, places it (and sets its sprint when dropped in a section)."""
    lee, proj, one, a, b, c = _kinds_backlog(firm)
    tok = token(firm, "lee")
    page, rows = _backlog(firm, web, proj, tok)
    assert {k: v[0] for k, v in rows.items() if k != "Plan"} == {"Alpha": a, "Beta": b, "Gamma": c}, rows  # (Plan: the epic they are in)
    assert "data-place=\"Issue/" not in page
    titles = lambda: [r["title"] for r in sorted(firm.search_records(lee, "Issue", limit=None), key=lambda r: r["rank"])  # noqa: E731
                      if r["title"] != "Plan"]  # (the epic the stories are in is no part of what is dragged)
    # Gamma dropped above Alpha (a story above a story, with a bug below them): the page's own values
    place, ver = rows["Gamma"]
    code, got = call(web, "POST", f"/records/{place}/place", tok,
                     form={"before": rows["Alpha"][0], "rank": "rank", "_version": ver, "_back": f"/records/{proj}"})
    assert code == 303, got
    assert titles() == ["Gamma", "Alpha", "Beta"]
    # a story dropped below a bug: its neighbour is another kind of issue, and it still is a place beside it
    page, rows = _backlog(firm, web, proj, tok)
    place, ver = rows["Gamma"]
    code, got = call(web, "POST", f"/records/{place}/place", tok,
                     form={"after": rows["Beta"][0], "rank": "rank", "_version": ver, "_back": f"/records/{proj}"})
    assert code == 303, got
    assert titles() == ["Alpha", "Beta", "Gamma"]
    # a bug dropped in the sprint's section: its place and its sprint in one write
    page, rows = _backlog(firm, web, proj, tok)
    place, ver = rows["Beta"]
    code, got = call(web, "POST", f"/records/{place}/place", tok,
                     form={"sections": "sprint", "section": one, "rank": "rank", "_version": ver,
                           "view": "project-management-backlog", "widget": "1", "of": proj, "_back": f"/records/{proj}"})
    assert code == 303, got
    assert schema.ref_of(firm.read_record(lee, b)["sprint"]) == one


def test_a_place_addressed_to_the_family_is_the_place_of_the_record_it_names(firm, web):
    """As the page of a record named by the type above it opens the record, a drop addressed to ``Issue/<id>`` places
    the story or bug of that id."""
    lee, proj, one, a, b, c = _kinds_backlog(firm)
    tok = token(firm, "lee")
    code, got = call(web, "POST", f"/records/Issue/{c.split('/')[1]}/place", tok,
                     form={"before": a, "rank": "rank", "_back": f"/records/{proj}"})
    assert code == 303, got
    assert [r["title"] for r in sorted(firm.search_records(lee, "Issue", limit=None), key=lambda r: r["rank"])
            if r["title"] != "Plan"] == ["Gamma", "Alpha", "Beta"]
    code, got = call(web, "POST", "/records/Issue/nosuchid/place", tok, form={"before": a})
    assert code in (404, 422) and "nosuchid" in got


def test_a_story_and_a_bug_dragged_in_the_backlog_in_the_browser_are_placed_by_the_real_route(firm, web):
    """Run in headless Chrome (NOVA_TEST_CHROME_LIBS=<dir>): the project-management module's own backlog page, drawn by the
    server, with the real script; a story dragged above a bug and a bug dragged into a sprint post to the record's own
    type, and the real route writes what the drop asks."""
    from test_drag_in_browser import _form, _in_chrome
    lee, proj, one, a, b, c = _kinds_backlog(firm)
    tok = token(firm, "lee")
    code, page = call(web, "GET", f"/records/{proj}?tab=view-project-management-backlog", tok)
    assert code == 200
    ranked = re.search(r"<div class='ranked'.*?</section></div>(?=</div>)", page, re.S)
    assert ranked, "the backlog draws no list in manual order"
    got = _in_chrome(ranked.group(0), f"""
    const row = (ref) => document.querySelector('[data-place="' + ref + '"]');
    const gamma = row("{c}"), beta = row("{b}"), sec = document.querySelector('[data-section="{one}"]');
    // Gamma (a story, last) dropped on the upper half of Beta (a bug): between the top of the list and Beta
    drag(gamma, beta, rect(beta).top + 2, () => {{
      out.first = posted.length;
      // and Beta, a bug, dropped on Sprint 1's empty section
      drag(beta, sec, rect(sec).top + 1, say);
    }});
    """)
    assert len(got["posted"]) == 2 and got["first"] == 1, got
    for post in got["posted"]:
        assert re.fullmatch(r"/records/(Story|Bug)/[0-9a-f]+/place", post["url"]), post["url"]
    mine, theirs = (_form(p) for p in got["posted"])
    assert got["posted"][0]["url"] == f"/records/{c}/place" and mine["before"] == b
    assert got["posted"][1]["url"] == f"/records/{b}/place" and theirs["section"] == one
    titles = lambda: [r["title"] for r in sorted(firm.search_records(lee, "Issue", limit=None), key=lambda r: r["rank"])  # noqa: E731
                      if r["title"] != "Plan"]  # (the epic the stories are in is no part of what is dragged)
    for post, asked in zip(got["posted"], (mine, theirs)):
        code, text = call(web, "POST", post["url"], tok, form={**asked, "_back": f"/records/{proj}"})
        assert code == 303, text
    assert titles() == ["Alpha", "Gamma", "Beta"]
    assert schema.ref_of(firm.read_record(lee, b)["sprint"]) == one


def test_a_yes_or_no_field_may_start_a_new_form_at_yes_and_no_other_field_may():
    """``default = true`` on a boolean field: the form (not the API) starts at Yes; a string field is refused."""
    src = 'id = "Job"\nkey = "JOB"\ndata_class = "clinical"\n[[field]]\nname = "title"\n[[field]]\nname = "open"\ntype = "boolean"\n'
    rt = schema.parse(src + "default = true\n")
    assert rt.field("open")["form_default"] is True
    assert schema.parse(src + "default = false\n").field("open")["form_default"] is False
    for bad in (src + 'default = "yes"\n', src.replace('type = "boolean"', 'type = "string"') + "default = true\n"):
        with pytest.raises(Exception) as why:
            schema.parse(bad)
        assert "a yes-or-no field (default = true or false)" in str(why.value)


# ------------------------------------------------------------------------------------- round 7: polish after the walk
def test_a_list_search_that_finds_nothing_says_nothing_matches_and_an_empty_list_says_none_yet(firm, web):
    lee = firm.member("lee")
    proj = project(firm, lee, "OPS")
    issue(firm, lee, proj, "Office move", kind="Epic")
    tok = token(firm, "lee")
    code, page = call(web, "GET", "/records/Epic?q=OPS-1", tok)
    assert code == 200 and "No epics match 'OPS-1'." in page, page
    assert "No epics yet" not in page
    code, page = call(web, "GET", "/records/Epic?q=Office", tok)
    assert code == 200 and "Office move" in page and "No epics" not in page
    code, page = call(web, "GET", "/records/Bug", tok)  # a type with no records at all, and no filter on it
    assert "No bugs yet." in page


def test_a_long_card_title_wraps_clear_of_the_grip_in_the_browser():
    """Run in headless Chrome (NOVA_TEST_CHROME_LIBS=<dir>): the text of a draggable card, with and without a Move to…
    list under it, ends left of the grip, in a wide column and a narrow one."""
    from test_drag_in_browser import _in_chrome
    title = "WEB-4 Write the checkout tests for every one of the coupon and shipping rules"
    page = "".join(
        f'<div class="board"><a class="tile" id="p{w}" draggable="true" href="/x" style="width:{w}px; display:block">'
        f'<div class="t">{title}</div></a>'
        f'<div class="tile movable" id="m{w}" draggable="true" style="width:{w}px">'
        f'<a class="tile-link" href="/x" draggable="false"><div class="t">{title}</div></a></div></div>' for w in (270, 160))
    got = _in_chrome(page, """
    for (const id of ["p270", "p160", "m270", "m160"]) {
      const tile = document.getElementById(id), r = document.createRange();
      r.selectNodeContents(tile.querySelector(".t"));
      const right = Math.max(...[...r.getClientRects()].map((x) => x.right));
      out[id] = { text: right, grip: rect(tile).right - 16 };
    }
    say();
    """)
    for k, v in got.items():
        if k != "posted":
            assert v["text"] <= v["grip"], (k, got)
