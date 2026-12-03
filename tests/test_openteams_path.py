"""The OpenTeams overlay's whole path, on its demo: plan or research in a chat, a wiki page, an epic, its stories, the pull
requests that follow them, their review and the epic's closing. No model and no network: the models are stand-ins and
GitHub is the module's own stand-in (``stand_in = true``).

What they rely on: the overlay loads with every module it names; the planner (no internet access, direct writes in its
reviewed profile, a role that writes the wiki and nothing else) makes a draft wiki page itself in a chat with a person,
owned by that person, and cannot make or move an issue, publish a page or reach a project the person cannot; the
researcher (internet access) writes nothing in a chat and holds the role of the research step; the demo has a researcher's
kept answer, the planner's plan, an epic planned from it with its breakdown waiting, a question waiting for research,
pull requests in every state with their stories moved as GitHub's word says, and an epic one story from closing, which
closes by itself when the last is finished; and the review agent's run on the pull request with a review asked for ends
posted under the stand-in, with its findings in no record."""

import json

import pytest

from conftest import item_for, openteams_demo, quiet
from nova import pack as packmod
from nova import web_access
from nova.agents.runner import run_all_local
from nova.chat import Offer, chat_of
from nova.web.server import App
from test_fullchat_join import _talk

ETHAN, NOAH, OLIVIA, PRIYA, SOPHIE = "ethan", "noah", "olivia", "priya", "sophie"
PLANNER, RESEARCHER, REVIEWER = "projects-planner", "projects-researcher", "pr-reviewer"
PLAN = "Plan: faster plugin loading"
RESEARCH = "How other libraries load plugins"
QUESTION = "Which licences do plugin authors usually choose?"


@pytest.fixture
def team(monkeypatch):
    """OpenTeams as its demo leaves it (the same build as test_project_management's)."""
    return openteams_demo(monkeypatch)


def one(h, rtype, **where):
    """The one record of the type whose fields are these."""
    (rec,) = [r for r in h.records.search(rtype, limit=None) if all(r.get(k) == v for k, v in where.items())]
    return rec


def ref_of(rec):
    return f"{rec['resourceType']}/{rec['id']}"


def running(h, ref, *workflows):
    return [r for r in h.engine.runs(record=ref) if r["workflow_id"] in workflows and r["status"] == "running"]


def status(h, ref):
    return h.records.read(*ref.split("/", 1))["status"]


def standin(h, who):
    """The member answers with the test's stand-in model: the researcher and the reviewer name a real local one."""
    h.db.members.set(who, {"profile": {**h.member(who)["profile"], "model": "standin"}})


def tool_lines(h, who, cid):
    return [m for m in chat_of(h).messages(h.member(who), cid) if m["role"] == "tool"]


# ----------------------------------------------------------------------------------------------- the overlay loads
def test_the_overlay_loads_with_every_module_it_names_and_the_hub_installs_them():
    p = packmod.load("openteams")  # the code runs: the review's rule on unread words reads the github module's table
    assert [m.id for m in p.modules] == ["projects", "wiki", "dms", "crm", "wiki-epic", "wiki-research", "github"]
    assert p.modules[-1].module is not None and hasattr(p.modules[-1].module, "demo_pulls")
    assert set(p.internet["agents"]) == {RESEARCHER, REVIEWER} and PLANNER not in p.internet["agents"]
    assert p.practice["github"]["stand_in"] is True and p.practice["github"]["repo"][0]["project"] == "COMM"


def test_each_agent_has_a_title_that_says_what_it_does_and_the_skills_name_the_buttons_by_their_labels():
    p = packmod.load("openteams")
    titles = {m["id"]: m.get("title") for m in p.members if m.get("kind") == "agent"}
    assert titles == {
        "projects-assistant": "Triages issues and drafts stories, release notes and sprint summaries",
        "projects-agent": "Works the issues assigned to it",
        "config-assistant": "Explains how the organisation is set up and drafts changes to it",
        "projects-researcher": "Looks things up on the web and in Nova, and answers here",
        "projects-planner": "Plans work with you, then writes the plan up as a draft wiki page",
        "pr-reviewer": "Reads a pull request you name and says what it found"}
    assert len(set(titles.values())) == len(titles)
    words = {k: v.instructions for k, v in p.all_skills().items()}
    assert 'choose "Comment on this pull request"' in words["pr-reviewer"] and '"Send to GitHub"' in words["pr-reviewer"]
    assert 'with Publish on the page' in words["projects-planner"] and '"Plan an epic from this page"' in words["projects-planner"]


def test_the_hub_has_the_modules_their_types_and_workflows(team):
    assert [m.id for m in team.pack.modules] == ["projects", "wiki", "dms", "crm", "wiki-epic", "wiki-research", "github"]
    assert team.record_type("PullRequest") is not None
    for wid in ("wiki-epic-plan", "wiki-research-page", "github-follow", "github-review", "github-comment",
                "projects-epic-close"):
        assert team.workflow(wid)[0].id == wid, wid
    # the two web agents hold the roles of the steps that read outside words, and the check of their workflows passes
    assert {"wiki-researcher", "github-reviewer"} <= team.web_roles()
    for wid in ("wiki-research-page", "github-review"):
        assert web_access.checked(team, team.workflow(wid)[0]) == [], wid


def test_what_the_github_module_adds_to_the_projects_types_and_views_came_with_the_install(team):
    """The overlay bundles github: its additions to Issue and to the epic view are in as when it is installed alone,
    so the module has nothing to change and every story takes its pull request's state."""
    assert team.record_type("Issue").field("github_state") and team.record_type("Story").field("github_state")
    assert any(w.get("title") == "Pull requests" for w in team.view("projects-epic").widgets)
    plan = team.module_plan("github")
    assert not (plan["new"] or plan["changed"] or plan["kept"] or plan["pending"] or plan["clashes"]), plan
    assert {"type Issue", "view projects-epic"} <= set(plan["same"])
    assert not [n for n in team.db.notices.find({}) if "could not be written" in json.dumps(n, default=str)]


# ----------------------------------------------------------------------------------------------------- the planner
def test_the_planner_is_a_writing_agent_without_internet_and_the_pack_is_the_record_of_it(team):
    planner = team.member(PLANNER)
    assert planner["profile"]["direct_writes"] is True and planner["roles"] == [PLANNER]
    assert team.writes_directly(planner) and not team.is_web_agent(planner) and not team.is_answer_only(planner)
    assert team.may_write(planner, "WikiPage") and team.may_read(planner, "Story")
    assert not team.may_write(planner, "Story") and not team.may_write(planner, "Epic")
    assert not team.can(planner, "starter", "workflow:wiki-epic-plan")   # it plans the page; a lead plans the epic
    # the one agent here that writes directly
    assert [m["id"] for m in team.members("agent") if (m.get("profile") or {}).get("direct_writes")] == [PLANNER]
    assert planner["profile"]["skills"] == ["projects-planner"]


def test_the_planner_makes_the_wiki_page_itself_as_a_draft_owned_by_the_person(team):
    before = len(team.records.search("WikiPage", limit=None))
    fields = {"title": "Plan: a status page", "body": "## Goal\n\nShow clients what is running.\n\n## Sources\n\nNone",
              "owner": ETHAN}
    seen, cid, msgs = _talk(team, ETHAN, PLANNER, "The planning is complete: write it up.",
                            {"calls": [{"name": "create", "args": {"type": "WikiPage", "fields": fields}}]},
                            {"text": "Made it, as a draft."})
    (tool,) = tool_lines(team, ETHAN, cid)
    assert tool["tool"] == "create" and not tool.get("error"), tool["body"]
    pages = team.records.search("WikiPage", limit=None)
    assert len(pages) == before + 1
    page = one(team, "WikiPage", title="Plan: a status page")
    assert page["status"] == "draft" and page["owner"] == ETHAN
    assert page["body"].startswith("## Goal")
    # made by the agent, as itself, and said so on the track
    made = [e for e in team.db.events.find({"subject": ref_of(page), "action": "record.created"})]
    assert [e["actor"] for e in made] == [PLANNER] and tool["refs"] == [ref_of(page)]
    assert team.track.verify()["ok"]


def test_the_planner_is_told_its_skill_and_who_it_talks_with_though_it_has_no_internet(team):
    """Its whole behaviour is its chat skill (``chat = true``): said to an agent without internet access too, and the
    person's member id is in the prompt, so it sets them as the page's owner."""
    assert team.skill(PLANNER).chat is True and team.skill(RESEARCHER).chat is True and team.skill(REVIEWER).chat is True
    assert team.member(PLANNER)["title"] == "Plans work with you, then writes the plan up as a draft wiki page"
    seen, cid, _ = _talk(team, ETHAN, PLANNER, "Let us plan something.", {"text": "What is the goal?"})
    system = seen[0]["system"]
    skill = team.skill(PLANNER)
    assert f"{skill.title}: {skill.instructions[:80]}" in system
    assert "Owner is the person's member id" in system and "set owner to it" in system
    assert "cannot change anything in Nova" not in system   # no web agent's rules
    assert f"Their member id is `{ETHAN}`: use it for a field that names a member." in system


def test_a_web_agent_is_told_its_chat_skill_and_not_its_step_skill_unless_none_says_chat(team):
    researcher = team.member(RESEARCHER)
    assert researcher["profile"]["skills"] == ["projects-researcher", "wiki-research"] and team.is_web_agent(researcher)
    chat_words = team.skill("projects-researcher").instructions[:60]
    step_words = team.skill("wiki-research").instructions[:60]
    standin(team, RESEARCHER)
    seen, _, _ = _talk(team, ETHAN, RESEARCHER, "Hello.", {"text": "Hello."})
    system = seen[0]["system"]
    assert chat_words in system and step_words not in system and "cannot change anything in Nova" in system
    # with no skill that says chat = true, all of its skills are said, as before
    team.db.members.set(RESEARCHER, {"profile": {**team.member(RESEARCHER)["profile"], "skills": ["wiki-research"]}})
    assert not team.skill("wiki-research").chat
    seen, _, _ = _talk(team, ETHAN, RESEARCHER, "Hello.", {"text": "Hello."})
    assert step_words in seen[0]["system"]


def test_a_chat_with_the_planner_offers_a_page_to_make_and_no_issue_to_make_or_move(team):
    offer = Offer(team, team.member(ETHAN), team.member(PLANNER))
    assert "WikiPage" in offer.having("create") and "WikiPage" in offer.having("update")
    kinds = {"Story", "Epic", "Bug", "ProjectTask", "Subtask", "Project", "Sprint", "Release", "Component"}
    for what in ("create", "update", "move", "start"):
        assert not kinds & set(offer.having(what)), what
    assert "wiki-epic-plan" not in offer.having("start")   # the lead starts "Plan an epic from this page", not the planner
    assert {"Story", "Project"} <= set(offer.having("search"))   # it reads the work


def test_the_planner_cannot_make_or_move_an_issue_nor_publish_a_page(team):
    stories, pages = len(team.records.search("Story", limit=None)), len(team.records.search("WikiPage", limit=None))
    created = team.db.events.count({"actor": PLANNER, "action": "record.created"})
    draft = ref_of(one(team, "WikiPage", title=RESEARCH))
    proj = one(team, "Project", code="PLAT")
    seen, cid, msgs = _talk(
        team, ETHAN, PLANNER, "Make a story and publish the page.",
        {"calls": [{"name": "create", "args": {"type": "Story", "fields": {
            "title": "Sneaked in", "project": ref_of(proj)}}},
                   {"name": "move", "args": {"ref": draft, "version": "1", "to": "published"}},
                   {"name": "start", "args": {"workflow": "projects-breakdown"}}]},
        {"text": "I cannot."})
    lines = tool_lines(team, ETHAN, cid)
    assert [m["tool"] for m in lines] == ["create", "move", "start"] and all(m.get("error") for m in lines), lines
    assert len(team.records.search("Story", limit=None)) == stories
    assert len(team.records.search("WikiPage", limit=None)) == pages and status(team, draft) == "draft"
    assert team.db.events.count({"actor": PLANNER, "action": "record.created"}) == created


def _planner_says(h, who, *calls):
    """The planner's chat with ``who``: each call it makes (as ``(tool, args)``), and what each came back with."""
    _, cid, _ = _talk(h, who, PLANNER, "Do these.", {"calls": [{"name": n, "args": a} for n, a in calls]},
                      {"text": "Done."})
    lines = tool_lines(h, who, cid)
    assert [m["tool"] for m in lines] == [n for n, _ in calls]
    return lines


def _page(h, ref):
    return {k: v for k, v in h.records.read(*ref.split("/", 1)).items() if k != "meta"}


def test_the_planner_makes_a_draft_and_changes_it_while_it_is_a_draft(team):
    """Rule: an agent that writes directly writes a record only at its start: the planner makes a wiki page, a draft, and
    changes its title, text, parent and labels while it is a draft."""
    home = ref_of(one(team, "WikiPage", title=RESEARCH))
    made, = _planner_says(team, ETHAN, ("create", {"type": "WikiPage", "fields": {
        "title": "Plan: search", "body": "## Goal\n\nFind things.", "owner": ETHAN}}))
    assert not made.get("error"), made["body"]
    ref = made["refs"][0]
    version = json.loads(made["body"])["version"]
    changed, = _planner_says(team, ETHAN, ("update", {"ref": ref, "version": version, "fields": {
        "title": "Plan: faster search", "body": "## Goal\n\nFind things quickly.", "labels": ["plan"]}}))
    assert not changed.get("error"), changed["body"]
    page = _page(team, ref)
    assert page["status"] == "draft" and page["title"] == "Plan: faster search" and page["labels"] == ["plan"]
    assert page["body"].endswith("quickly.") and page["owner"] == ETHAN
    assert team.db.events.exists({"subject": ref, "action": "record.updated", "actor": PLANNER})
    assert team.track.verify()["ok"] and home


def _published(h):
    return next(r for r in h.records.search("WikiPage", limit=None) if r.get("status") == "published")


def test_the_planner_changes_nothing_of_a_page_that_is_published_flagged_or_archived(team):
    """Rule: an agent that writes directly changes a record only while it is at its start, whatever fields it names: a
    published page's title, text, parent, owner and labels are refused in words, and so is a page a person has flagged
    as out of date or archived. The page is as it was, and nothing is on the track as changed."""
    sophie = team.member(SOPHIE)
    pub = ref_of(_published(team))
    archived = ref_of(one(team, "WikiPage", title=RESEARCH))
    team.update_record(sophie, archived, {"status": "archived"})   # a person's move
    flagged = ref_of(next(r for r in team.records.search("WikiPage", limit=None)
                          if r["status"] == "published" and ref_of(r) != pub))
    team.update_record(sophie, flagged, {"status": "needs-check"})
    for ref, word in ((pub, "published"), (flagged, "needs a check"), (archived, "archived")):
        before = _page(team, ref)
        version = team.records.read(*ref.split("/", 1))["meta"]["versionId"]
        lines = _planner_says(team, ETHAN, *[("update", {"ref": ref, "version": version, "fields": f}) for f in (
            {"title": "Changed"}, {"body": "Rewritten by a stranger's words."}, {"parent": archived},
            {"owner": ETHAN}, {"labels": ["x"]})])
        assert all(m.get("error") for m in lines), lines
        assert all(f"a wiki page that is {word} is a person's to change" in m["body"] for m in lines), lines[0]["body"]
        assert "Ask a person to make the change" in lines[0]["body"]
        assert _page(team, ref) == before
        assert not team.db.events.exists({"subject": ref, "action": "record.updated", "actor": PLANNER})


def test_the_planner_cannot_publish_archive_flag_or_restore_a_page_and_has_no_move_to_try(team):
    """Rule: no move is offered to an agent that writes directly, so a call to one is refused as no tool it was given;
    the state is no field either. Over MCP the move tool is not its own to use. A person keeps every move."""
    from nova import mcp
    draft = ref_of(one(team, "WikiPage", title=RESEARCH))
    pub = _published(team)
    offer = Offer(team, team.member(ETHAN), team.member(PLANNER))
    assert "move" not in {t["name"] for t in chat_of(team).tools(offer)} and offer.having("move") == []
    rt = team.record_type("WikiPage")
    assert mcp.moves_for(rt, team.member(PLANNER)) == [] and mcp.moves_for(rt, team.member(ETHAN))
    for ref, to in ((draft, "published"), (draft, "archived"), (ref_of(pub), "needs-check"), (ref_of(pub), "archived")):
        before = _page(team, ref)
        lines = _planner_says(team, ETHAN, ("move", {"ref": ref, "version": "1", "to": to}),
                              ("update", {"ref": ref, "version": "1", "fields": {"status": to}}))
        move, status_field = lines
        assert move["error"] and "there is no tool called 'move'" in move["body"]
        assert status_field["error"] and "not fields you and the person may both write" in status_field["body"]
        assert _page(team, ref) == before
    version = team.records.read(*draft.split("/", 1))["meta"]["versionId"]
    out = mcp.call_tool(team, "wiki", team.member(PLANNER), "move_wikipage", {"id": draft.split("/")[1],
                                                                            "version": version, "to": "archived"})
    assert out["isError"] and "not one of the tools" in out["content"][0]["text"]
    with pytest.raises(mcp.Refused, match="a person moves a wiki page on, never an agent"):   # and if it were reached
        mcp._run(team, "wiki", team.member(PLANNER), "move", "WikiPage",
                 {"id": draft.split("/")[1], "version": version, "to": "archived"}, 0, "test")
    assert status(team, draft) == "draft"


def test_a_person_still_moves_and_edits_the_pages_the_planner_may_not(team):
    sophie = team.member(SOPHIE)
    ref = ref_of(_published(team))
    team.update_record(sophie, ref, {"body": "A person rewrote it."})
    assert _page(team, ref)["body"] == "A person rewrote it."
    team.update_record(sophie, ref, {"status": "archived"})
    assert _page(team, ref)["status"] == "archived"


def test_the_planner_reaches_a_private_project_only_with_a_person_who_may_too(team):
    private = next(r for r in team.records.search("Story", limit=None)
                   if r["title"] == "Stand up the new pipeline in staging")   # in the Lakeshore engagement
    ref = ref_of(private)
    assert PLANNER in one(team, "Project", code="LAKE")["members"]
    # Priya is on the engagement and so is the planner: it reads the story for her
    _, cid, _ = _talk(team, PRIYA, PLANNER, "What is in the staging story?", {"calls": [{"name": "read", "args": {"ref": ref}}]},
                      {"text": "It is the pipeline."})
    (line,) = tool_lines(team, PRIYA, cid)
    assert not line.get("error") and line["refs"] == [ref] and private["title"] in line["body"]
    # Noah is not: the planner may not read it for him, though it is a member of the project
    _, cid, _ = _talk(team, NOAH, PLANNER, "What is in the staging story?", {"calls": [{"name": "read", "args": {"ref": ref}}]},
                      {"text": "I cannot see it."})
    (line,) = tool_lines(team, NOAH, cid)
    assert line.get("error") and not line.get("refs") and private["title"] not in line["body"]
    _, cid, _ = _talk(team, NOAH, PLANNER, "Find the staging story.", {"calls": [{"name": "search", "args": {
        "type": "Story", "text": "staging"}}]}, {"text": "Nothing."})
    (line,) = tool_lines(team, NOAH, cid)
    assert private["title"] not in line["body"] and ref not in line["body"]


# --------------------------------------------------------------------------------------------------- the researcher
def test_the_researcher_writes_nothing_in_a_chat_and_holds_the_role_of_the_research_step(team, monkeypatch):
    monkeypatch.setenv(web_access.ENV, "1")
    researcher = team.member(RESEARCHER)
    assert researcher["roles"] == [RESEARCHER, "wiki-researcher"] and team.is_web_agent(researcher)
    assert not (researcher["profile"].get("direct_writes")) and not team.may_write(researcher, "WikiPage")
    offer = Offer(team, team.member(ETHAN), researcher)
    for what in ("create", "update", "move", "start"):
        assert offer.having(what) == [], what
    assert {"Story", "WikiPage"} <= set(offer.having("search"))   # it reads the work and the wiki
    # asked to make a page, it is given no tool to: the call is refused and nothing is made
    pages = len(team.records.search("WikiPage", limit=None))
    standin(team, RESEARCHER)
    _, cid, _ = _talk(team, ETHAN, RESEARCHER, "Make a page of that.",
                      {"calls": [{"name": "create", "args": {"type": "WikiPage", "fields": {"title": "Sneaked"}}}]},
                      {"text": "I cannot."})
    (line,) = tool_lines(team, ETHAN, cid)
    assert line.get("error") and len(team.records.search("WikiPage", limit=None)) == pages
    # an editor asks for research on the empty question page: the step waits for the role it holds
    question = ref_of(one(team, "WikiPage", title=QUESTION))
    assert "/start/wiki-research-page" in App(team, dev=False).start_buttons(team.member(ETHAN), "WikiPage", question)
    run = team.engine.start(team.member(ETHAN), "wiki-research-page", record=question,
                            inputs={"question": "Which licences do plugin authors usually choose?"})
    row = team.db.items.get(item_for(team, run, "draft"))
    assert row["role"] == "wiki-researcher" and row["status"] == "open"
    # nothing is on the page until the person who asked keeps the draft
    assert not team.records.read(*question.split("/", 1)).get("body")


# ------------------------------------------------------------------------------------------------ the demo's pages
def test_the_demo_has_a_researchers_kept_answer_as_a_draft_page(team):
    page = one(team, "WikiPage", title=RESEARCH)
    assert page["status"] == "draft" and page["owner"] in {m["id"] for m in team.members("person")}
    body = page["body"]
    assert body.startswith("> Kept from a conversation with Project researcher on ")
    assert "check what it says before you rely on it" in body        # it read the web
    assert body.count("https://") == 3 and "## Sources" in body
    assert "docs.example.org/plugins/entry-points" in body
    assert (page["parent"] or {}).get("reference") == ref_of(one(team, "WikiPage", title="Delivery handbook"))


def test_the_demo_has_the_planners_plan_made_by_the_planner(team):
    page = one(team, "WikiPage", title=PLAN)
    assert page["status"] == "draft" and page["owner"] == OLIVIA
    assert [e["actor"] for e in team.db.events.find({"subject": ref_of(page), "action": "record.created"})] == [PLANNER]
    for heading in ("Goal", "Scope", "Out of scope", "Stories in outline", "Risks", "Open questions", "Sources"):
        assert f"## {heading}" in page["body"], heading
    research = one(team, "WikiPage", title=RESEARCH)
    assert f"[[{team.key_of(ref_of(research))}]]" in page["body"]     # the page it read, named as a link


def test_the_demo_has_an_empty_question_ready_for_research(team):
    page = one(team, "WikiPage", title=QUESTION)
    assert page["status"] == "draft" and not page.get("body")
    app = App(team, dev=False)
    assert "/start/wiki-research-page" in app.start_buttons(team.member(ETHAN), "WikiPage", ref_of(page))
    assert "/start/wiki-research-page" not in app.start_buttons(team.member(ETHAN), "WikiPage",
                                                                ref_of(one(team, "WikiPage", title=PLAN)))


def test_the_epic_planned_from_the_plan_names_it_and_its_breakdown_waits_for_the_assistant(team):
    plan = ref_of(one(team, "WikiPage", title=PLAN))
    epic = one(team, "Epic", title="Faster plugin loading")
    ref = ref_of(epic)
    assert epic["source"]["reference"] == plan and epic["reporter"] == OLIVIA
    assert epic["project"]["reference"] == ref_of(one(team, "Project", code="COMM"))
    (run,) = running(team, ref, "projects-breakdown")
    row = team.db.items.get(item_for(team, run, "draft"))
    assert row["role"] == "project-assistant" and row["status"] == "open"
    # the assistant drafts it from the page; nothing is made until the lead approves
    stories = len(team.records.search("Story", limit=None))
    run_all_local(team, log=quiet)
    assert len(team.records.search("Story", limit=None)) == stories
    (run,) = running(team, ref, "projects-breakdown")      # drafted, and the lead's approval is what is left
    assert team.db.items.get(item_for(team, run, "approve"))["role"] == "project-lead"
    assert team.records.read("Epic", epic["id"])["breakdown"]
    assert team.track.verify()["ok"]


# -------------------------------------------------------------------------------- the pull requests and the stories
REPO = "sandpiper-demo/sandpiper"


def pulls(h):
    return {r["number"]: r for r in h.records.search("PullRequest", limit=None)}


def story(h, title):
    return one(h, "Story", title=title)


def under(h, epic):
    """The stories directly under an epic."""
    return [r for r in h.records.search("Story", limit=None) if (r.get("parent") or {}).get("reference") == ref_of(epic)]


# the stand-in's pull requests, in the order the demo names the stories for them: number, the story's title, how the pull
# request stands (state, review, checks), the story's GitHub state and its own state once the follow table has moved it
# (a simple project: no In review)
SCENARIOS = [
    (101, "Add a global --quiet flag", ("draft", "none", "none"), "draft", "in-progress"),
    (102, "Colour the error messages", ("open", "requested", "passing"), "review-requested", "in-progress"),
    (103, "Read settings from a config file", ("open", "changes-requested", "passing"), "changes-requested",
     "in-progress"),
    (104, "Complete flags in the shell", ("open", "approved", "passing"), "approved", "in-progress"),
    (105, "Print the version in the help text", ("merged", "approved", "passing"), "merged", "done"),
    (106, "Warn about deprecated flags", ("open", "none", "failing"), "open", "in-progress"),
    (107, "Rewrite the parser by hand", ("closed", "none", "passing"), "closed", "todo"),
    (108, "Document every flag", ("open", "none", "passing"), "open", "done"),
]


@pytest.mark.parametrize("number,title,says,github_state,story_state", SCENARIOS)
def test_each_pull_request_is_in_its_state_and_its_story_has_moved_as_the_follow_table_says(
        team, number, title, says, github_state, story_state):
    pr = pulls(team)[number]
    assert (pr["state"], pr["review"], pr["checks"]) == says
    assert pr["repo"] == REPO and pr["project"]["reference"] == ref_of(one(team, "Project", code="COMM"))
    s = story(team, title)
    assert [x["reference"] if isinstance(x, dict) else x for x in pr["stories"]] == [ref_of(s)]
    assert s["github_state"] == github_state and s["status"] == story_state


def test_the_stories_follow_their_pull_requests_and_the_ones_no_pull_request_names_are_left_alone(team):
    assert sorted(pulls(team)) == list(range(101, 109))
    # the author of a pull request is the one who has the story: its login is mapped to a member
    assert story(team, "Add a global --quiet flag")["assignee"] == ETHAN
    assert story(team, "Complete flags in the shell")["assignee"] == OLIVIA
    # a story no pull request names is not touched
    quiet_one = story(team, "Measure start-up time")
    assert quiet_one["status"] == "todo" and quiet_one.get("github_state") in (None, "none")
    # what needs a person (a pull request opened for a story already done, the one closed without merging) is told to the
    # project lead, not forced
    notes = [i for i in team.db.items.find({"kind": "notice", "assignee": OLIVIA})]
    assert len(notes) >= 2
    assert team.track.verify()["ok"]


def test_the_epic_of_the_pull_requests_has_nine_stories_and_is_still_open(team):
    epic = one(team, "Epic", title="Command line tool 4.0")
    assert epic["status"] == "in-progress"
    below = under(team, epic)
    assert len(below) == 9 and sum(r["points"] for r in below) == 26
    assert sorted(r["status"] for r in below).count("done") == 2


# ----------------------------------------------------------------------------------------------------- the closing
def test_finishing_the_last_story_of_the_nearly_done_epic_closes_the_epic_by_itself(team):
    epic = one(team, "Epic", title="Finish the plugin guide")
    ref = ref_of(epic)
    below = under(team, epic)
    assert sorted(r["status"] for r in below) == ["done", "done", "in-progress"] and epic["status"] == "in-progress"
    last = next(r for r in below if r["status"] == "in-progress")
    assert last["title"] == "Proofread the whole guide"
    (run,) = running(team, ref_of(last), "projects-simple")
    team.engine.complete(team.member(last["assignee"]), item_for(team, run, "work"),
                         {"outcome": "finished", "note": "Read it end to end."})
    assert status(team, ref_of(last)) == "done" and status(team, ref) == "done"
    assert [r["status"] for r in team.engine.runs(record=ref) if r["workflow_id"] == "projects-simple"] == ["completed"]
    assert team.track.verify()["ok"]


def test_the_other_epics_keep_their_open_work_and_stay_open(team):
    for title in ("Faster plugin loading", "Command line tool 4.0", "Migrate the reporting stack"):
        assert status(team, ref_of(one(team, "Epic", title=title))) in ("todo", "in-progress"), title


# -------------------------------------------------------------------------------------------- the review agent's run
def test_the_review_agents_run_on_the_pull_request_with_a_review_asked_for_ends_posted_under_the_stand_in(team):
    pr = pulls(team)[102]
    ref = ref_of(pr)
    (run,) = running(team, ref, "github-review")
    assert team.db.items.get(item_for(team, run, "review"))["role"] == "github-reviewer"
    # only the pull request with a review asked for, in the repository that opted in, has a run: not the draft, not the
    # one already approved, not the merged or the closed
    assert [n for n, r in pulls(team).items() if running(team, ref_of(r), "github-review")] == [102]
    standin(team, REVIEWER)
    run_all_local(team, log=quiet)
    assert team.engine.run(run["id"])["status"] != "running"
    got = team.records.read("PullRequest", pr["id"])
    assert got["reviews"] == 1 and not got.get("review_wanted")           # posted once, under the stand-in
    # nothing left Nova, and what the agent found is written into no record
    everything = json.dumps([r["data"] for r in team.db.records.find({})], default=str)
    assert "Demo review" not in everything
    assert team.track.verify()["ok"]
    # the agent that did it holds no write and no direct writes
    reviewer = team.member(REVIEWER)
    assert team.is_web_agent(reviewer) and not team.writes_directly(reviewer)


def test_the_reviewer_is_given_githubs_read_only_tools_and_the_planner_none_of_the_web(team, monkeypatch):
    monkeypatch.setenv(web_access.ENV, "1")
    web_access.forget_tools()
    server = next(s for s in team.pack.internet["mcp"] if s["id"] == "github")
    assert server["agents"] == [REVIEWER] and server["auth_env"] == "GITHUB_READ_TOKEN"
    assert server["tools"] and not [t for t in server["tools"] if not t.startswith("get_") or any(w in t for w in (
        "create", "merge", "comment", "update", "add", "delete"))]
    monkeypatch.setattr(web_access, "_outside_tools",
                        lambda srv: [{"name": t, "description": t} for t in srv["tools"] + ["add_issue_comment"]])
    names = {t["name"] for t in web_access.chat_tools(team, team.member(REVIEWER))}
    assert {f"mcp_github_{t}" for t in server["tools"]} <= names and "mcp_github_add_issue_comment" not in names
    assert web_access.chat_tools(team, team.member(PLANNER)) == []
    assert not {n for n in (t["name"] for t in web_access.chat_tools(team, team.member(RESEARCHER)))
                if n.startswith("mcp_github")}
    # whichever it is given, the chat offers the reviewer nothing that writes in Nova
    offer = Offer(team, team.member(ETHAN), team.member(REVIEWER))
    assert offer.having("create") == [] and offer.having("update") == [] and offer.having("start") == []
