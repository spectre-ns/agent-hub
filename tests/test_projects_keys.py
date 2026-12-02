"""Round-5: a record page names the records related to it the way every list does, by key before title (WEB-3
Guest checkout): its children, what links to it, its parents in the breadcrumb. Each takes the real path: records made
through the web form, pages read through the web."""

import re

from test_projects import (firm, project, web)  # noqa: F401 - fixtures
from test_web import call, token


def made(web_, tok, kind, **form):
    code, body = call(web_, "POST", f"/records/{kind}", tok, form=form)
    assert code in (200, 303), body
    return code


def web_made_epic(firm, web_):
    """A project, an epic and three stories under it, all made by the web form, as a person at the site would."""
    lee, tok = firm.member("lee"), token(firm, "lee")
    proj = project(firm, lee, "WEB")
    made(web_, tok, "Epic", title="Customer accounts", project=proj)
    epic = next(f"Epic/{r['id']}" for r in firm.records.search("Epic", limit=None))
    for title in ("Change Password", "Create Account", "User Authentication"):
        made(web_, tok, "Story", title=title, project=proj, parent=epic)
    return proj, epic, tok


def section(page: str, head: str) -> str:
    return page.split(head, 1)[1].split("</section>", 1)[0]


def test_an_epics_under_this_epic_names_each_story_by_its_key_before_its_title(firm, web):
    proj, epic, tok = web_made_epic(firm, web)
    code, page = call(web, "GET", f"/records/{epic}", tok)
    assert code == 200
    under = section(page, "Under this epic")
    for title in ("Change Password", "Create Account", "User Authentication"):
        story = next(r for r in firm.records.search("Story", limit=None) if r["title"] == title)
        key = story["meta"]["key"]
        assert re.fullmatch(r"WEB-\d+", key), key
        assert re.search(rf'<span class="key">{key}</span> <a href="[^"]*{story["id"]}">{title}</a>', under), under


def test_a_stories_breadcrumb_and_a_subtasks_name_the_epic_above_them_by_key(firm, web):
    proj, epic, tok = web_made_epic(firm, web)
    story = next(f"Story/{r['id']}" for r in firm.records.search("Story", limit=None) if r["title"] == "Create Account")
    made(web, tok, "Subtask", title="Write the form", project=proj, parent=story)
    sub = next(f"Subtask/{r['id']}" for r in firm.records.search("Subtask", limit=None))
    epic_key, story_key = firm.key_of(epic), firm.key_of(story)
    code, page = call(web, "GET", f"/records/{sub}", tok)
    crumbs = page.split('class="crumbs"', 1)[1].split("</div>", 1)[0]
    assert f"{epic_key} Customer accounts</a>" in crumbs and f"{story_key} Create Account</a>" in crumbs, crumbs
    code, page = call(web, "GET", f"/records/{story}", tok)
    assert f"{epic_key} Customer accounts</a>" in page.split('class="crumbs"', 1)[1].split("</div>", 1)[0]


def test_what_links_to_a_record_is_named_by_key_in_linked_here_and_the_linked_tab(firm, web):
    proj, epic, tok = web_made_epic(firm, web)
    code, page = call(web, "GET", f"/records/{proj}?tab=details", tok)  # the project's own page: its epics and stories link to it
    assert code == 200 and "Linked here" in page
    linked = page.split('id="links"', 1)[1]
    story = next(r for r in firm.records.search("Story", limit=None) if r["title"] == "Create Account")
    assert re.search(rf'<span class="key">{story["meta"]["key"]}</span> <a href="[^"]*">Create Account</a>', linked), linked
    code, page = call(web, "GET", f"/records/{epic}?tab=links", tok)
    assert re.search(rf'<span class="key">{story["meta"]["key"]}</span> <a href="[^"]*">Create Account</a>', page), page


def test_linked_here_names_a_record_that_a_type_keys_none_by_its_title_alone(firm, web):
    proj, epic, tok = web_made_epic(firm, web)
    lee = firm.member("lee")
    firm.create_record(lee, "Release", {"project": {"reference": proj}, "name": "2.0"})
    code, page = call(web, "GET", f"/records/{proj}?tab=details", tok)
    assert code == 200
    assert '<span class="key"></span>' not in page  # an empty key tag is never drawn


def test_the_add_under_buttons_sit_in_a_row_below_the_heading_with_the_usual_child_first(firm, web):
    proj, epic, tok = web_made_epic(firm, web)
    story = next(f"Story/{r['id']}" for r in firm.records.search("Story", limit=None) if r["title"] == "Create Account")

    def buttons(ref):
        page = call(web, "GET", f"/records/{ref}", tok)[1]
        under = section(page, "<section class='children'>")
        head = re.search(r"<h2>.*?</h2>", under, re.S).group(0)
        assert "Add " not in head, head  # the buttons are no part of the heading
        return re.findall(r"Add an? (\w+) under this one", under)

    assert buttons(epic)[:4] == ["story", "task", "bug", "subtask"]  # then any other kind of the tree, by label
    assert buttons(story)[0] == "subtask"


def test_adds_is_a_list_of_type_ids():
    import pytest
    from nova import schema
    good = 'id = "Job"\nkey = "JOB"\ndata_class = "clinical"\nadds = ["Page", "Procedure"]\n[[field]]\nname = "title"\n'
    assert schema.parse(good).doc["adds"] == ["Page", "Procedure"]
    with pytest.raises(Exception) as why:
        schema.parse(good.replace('["Page", "Procedure"]', '"Page"'))
    assert "adds: a list of record type ids" in str(why.value)
