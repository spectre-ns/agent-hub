"""The OpenTeams overlay's whole path, on its demo: plan or research in a chat, a wiki page, an epic, its stories, the pull
requests that follow them, their review and the epic's closing. No model and no network: the models are stand-ins and
GitHub is the module's own stand-in (``stand_in = true``).

What they rely on: the overlay loads with every module it names; the researcher (internet access, a role that only reads)
reads the web in a chat with a person, writes nothing, and gives the whole plan as its answer when asked to plan, which
the person keeps as a draft wiki page marked as written after the web was read; it cannot make or move an issue, make or
publish a page or reach a project the person cannot; there is no separate planner agent; an agent that writes directly (a
test's own) changes a page only while it is a draft; the researcher holds the role of the research step; the demo has a
researcher's kept answer, the researcher's plan, an epic planned from it with its breakdown waiting, a question waiting for research,
pull requests in every state with their stories moved as GitHub's word says, and an epic one story from closing, which
closes by itself when the last is finished; and the review agent's run on the pull request with a review asked for ends
posted under the stand-in, with its findings in no record."""

import json

import pytest

from conftest import a_space, item_for, openteams_demo, quiet
from nova import keep
from nova import pack as packmod
from nova import web_access
from nova.agents.runner import run_all_local
from nova.models import ModelGateway
from nova.chat import Offer, chat_of
from nova.web.server import App
from test_fullchat_join import _talk
from test_internet_isolation import fakes, internet_on, scripted  # noqa: F401  (fixtures)
from test_source_agents import _post

ETHAN, NOAH, OLIVIA, PRIYA, SOPHIE = "ethan", "noah", "olivia", "priya", "sophie"
RESEARCHER, REVIEWER = "projects-researcher", "pr-reviewer"
WRITER = "page-writer"   # a test's own agent that writes directly (no agent of the overlay does)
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
    """The member answers with the test's stand-in model: the researcher and the reviewer name a hosted one."""
    h.db.members.set(who, {"profile": {**h.member(who)["profile"], "model": "standin"}})


def tool_lines(h, who, cid):
    return [m for m in chat_of(h).messages(h.member(who), cid) if m["role"] == "tool"]


# ----------------------------------------------------------------------------------------------- the overlay loads
def test_the_overlay_loads_with_every_module_it_requires_and_the_connector_it_attaches():
    p = packmod.load("openteams")  # the code runs: the review's rule on unread words reads the github connector's table
    assert [m.id for m in p.modules] == ["wiki", "contracts", "project-management", "dms", "crm"]
    assert [c.id for c in p.connectors] == ["github"] and p.connectors[0].module is not None
    assert hasattr(p.connectors[0].module, "demo_pulls")
    assert set(p.internet["agents"]) == {RESEARCHER, REVIEWER, "contracts-analyst"}
    assert RESEARCHER not in p.internet.get("only", {})   # the researcher has both web tools, search and fetch
    github = p.connector_settings["github"]
    assert github["stand_in"] is True and github["repo"][0]["project"] == "COMM"


def test_there_is_one_researcher_on_opus_and_no_planner_as_a_member_a_role_a_skill_a_model_or_a_web_agent():
    p = packmod.load("openteams")
    gone = "projects-planner"
    assert gone not in [m["id"] for m in p.members] and gone not in [r["id"] for r in p.roles]
    assert gone not in p.all_skills() and gone not in p.grants and gone not in p.internet["agents"]
    assert not [m for m in p.members if gone in (m.get("roles") or []) or gone in (m.get("profile") or {}).get("skills", [])]
    assert not [t for t in p.models["hosted"] if gone in t["agents"]]
    on = {a: t["models"][0] for t in p.models["hosted"] for a in t["agents"]}
    assert on == {a: "anthropic/claude-opus-5-5" for a in ("projects-researcher", "project-management-assistant", "pr-reviewer", "contracts-analyst")}
    (researcher,) = [m for m in p.members if m["id"] == RESEARCHER]
    assert researcher["profile"]["model"] == "anthropic/claude-opus-5-5" and researcher["sponsor"] == "jacob"
    assert sorted(researcher["roles"]) == sorted([RESEARCHER, "project-management-researcher"])
    assert p.grants[RESEARCHER] == {"read": ["project-management", "project-management-work", "wiki", "directory", "relationships"]}


def test_each_agent_has_a_title_that_says_what_it_does_and_the_skills_name_the_buttons_by_their_labels():
    p = packmod.load("openteams")
    titles = {m["id"]: m.get("title") for m in p.members if m.get("kind") == "agent"}
    assert titles == {
        "project-management-assistant": "Triages issues and drafts stories, release notes and sprint summaries",
        "projects-agent": "Works the issues assigned to it",
        "config-assistant": "Explains how the organisation is set up and drafts changes to it",
        "projects-researcher": "Looks things up on the web and in Nova, plans work with you, and answers here",
        "pr-reviewer": "Reads a pull request you name and says what it found",
        "contracts-analyst": "Reviews each month's new SBIR topics against what the company has done, and drafts applications"}
    assert len(set(titles.values())) == len(titles)
    words = {k: v.instructions for k, v in p.all_skills().items()}
    assert 'choose "Comment on this pull request"' in words["pr-reviewer"] and '"Send to GitHub"' in words["pr-reviewer"]
    assert 'with Publish on the page' in words["projects-researcher"]
    assert '"Plan an epic from this page"' in words["projects-researcher"]


def test_the_hub_has_the_modules_their_types_and_workflows(team):
    assert [m.id for m in team.pack.modules] == ["wiki", "contracts", "project-management", "dms", "crm"]
    assert [c.id for c in team.pack.connectors] == ["github"] and not team.connector_problems
    assert team.record_type("GitHubPullRequest") is not None
    for wid in ("project-management-epic-plan", "project-management-research-page", "github-follow", "github-review", "github-comment",
                "project-management-epic-close"):
        assert team.workflow(wid)[0].id == wid, wid
    # the two web agents hold the roles of the steps that read outside words, and the check of their workflows passes
    assert {"project-management-researcher", "github-reviewer", "contracts-analyst"} <= team.web_roles()
    for wid in ("project-management-research-page", "github-review"):
        assert web_access.checked(team, team.workflow(wid)[0]) == [], wid


def test_what_the_github_connector_adds_to_the_projects_types_and_views_came_with_the_install(team):
    """The overlay attaches github: its additions to Issue and to the epic view are in with the install, and the files
    on disk are the ones put into force, so every story takes its pull request's state."""
    assert team.record_type("Issue").field("github_state") and team.record_type("Story").field("github_state")
    titles = [w.get("title") for w in team.view("project-management-epic").widgets]
    # the widgets say what they list: issues by where their pull requests stand (a widget titled just "Pull requests" would
    # promise pull requests, and these list issues); the column that holds each state is headed Pull requests
    assert "Issues by pull request state" in titles and "Pull request state of each issue" in titles
    by_title = {w.get("title"): w for w in team.view("project-management-epic").widgets}
    assert by_title["Issues by pull request state"]["empty"] == "No pull requests yet."
    assert [c["label"] for c in by_title["Pull request state of each issue"]["columns"]] == ["Title", "Pull requests"]
    (status,) = team.connector_status()
    assert status["id"] == "github" and not status["changed"] and status["running"] and not status["problem"]
    for kind, did in (("type", "Issue"), ("view", "project-management-epic")):
        assert "added by the github module" in team._def_row(kind, did)["source"]
    assert not [n for n in team.db.notices.find({}) if "could not be written" in json.dumps(n, default=str)]


# ---------------------------------------------------------------------------------------- the researcher, planning
def test_the_researcher_is_a_web_agent_whose_role_only_reads_and_the_pack_is_the_record_of_it(team):
    agent = team.member(RESEARCHER)
    assert "direct_writes" not in agent["profile"] and sorted(agent["roles"]) == sorted([RESEARCHER, "project-management-researcher"])
    assert team.is_web_agent(agent) and not team.writes_directly(agent)
    assert team.may_read(agent, "WikiPage") and team.may_read(agent, "Story")
    assert team.may_read(agent, "Organization")   # it keeps the reach it had: the client directory too
    for rtype in ("WikiPage", "Story", "Epic"):
        assert not team.may_write(agent, rtype), rtype
    assert not team.can(agent, "starter", "workflow:project-management-epic-plan")   # it plans the page; a lead plans the epic
    web_access.check_pack(team.pack)                                     # the web agents' check passes
    # no agent of the overlay writes directly
    assert [m["id"] for m in team.members("agent") if (m.get("profile") or {}).get("direct_writes")] == []
    assert agent["profile"]["skills"] == ["projects-researcher", "project-management-research"]


PLAN_ANSWER = """# Plan: a status page

## Goal

Show clients what is running, as https://example.org/nova does.

## Design

One page. Decisions:

- It reads the checks we already run.

## Stages

### Stage 1: Show the checks

- Builds the page. Checked by opening it.

## Out of scope

- Alerts

## Risks

- None known

## Open questions

- Who may see it?

## Verification

Open the page: every check is on it.

## Sources

- https://example.org/nova"""


def test_the_researcher_plans_reading_the_web_and_its_last_answer_is_the_page_a_person_keeps_as_a_marked_draft(
        team, fakes, internet_on):
    """The researcher searches and fetches in a chat and is given no tool that writes; asked to plan, its last answer is
    the whole plan, and the person keeps it with "Keep as a wiki page": a draft in the person's name, marked as written
    after the web was read (``meta.kept``), with the note to check it. The researcher itself writes nothing."""
    offer = Offer(team, team.member(ETHAN), team.member(RESEARCHER))
    names = {t["name"] for t in chat_of(team).tools(offer)} | set(offer.web)
    assert {"web_search", "web_fetch"} <= names and not {"create", "update", "move", "start"} & names
    for what in ("create", "update", "move", "start"):
        assert offer.having(what) == [], what
    pages = len(team.records.search("WikiPage", limit=None))
    scripted(team, {"calls": [{"name": "web_search", "args": {"query": "status pages"}},
                              {"name": "web_fetch", "args": {"url": "https://example.org/nova"}}]},
             {"text": PLAN_ANSWER})
    chat = chat_of(team)
    cid = chat.start(team.member(ETHAN), RESEARCHER)["id"]
    chat.say(team.member(ETHAN), cid, "The planning is complete: give me the plan.")
    msgs = chat.messages(team.member(ETHAN), cid)
    lines = [m for m in msgs if m["role"] == "tool"]
    assert [m["tool"] for m in lines] == ["web_search", "web_fetch"] and not [m for m in lines if m.get("error")]
    mid = [m for m in msgs if m["role"] == "agent"][-1]["id"]
    assert len(team.records.search("WikiPage", limit=None)) == pages          # the researcher made nothing
    assert not team.db.events.exists({"actor": RESEARCHER, "action": {"$in": ["record.created", "record.updated"]}})
    # the person keeps it: the form the keep bar opens, then the person's own create
    seeded = keep.seed(team, chat, team.member(ETHAN), mid, team.record_type("WikiPage"))
    assert seeded["title"] == "Plan: a status page" and seeded["keeper"] == ETHAN
    st, _, out = _post(App(team), "/records/WikiPage", ETHAN, team,
                       {"title": seeded["title"], "body": seeded["body"], "keeper": ETHAN, "owned_by": a_space(team), "_answer": mid})
    assert st in (302, 303), out[:300]
    page = one(team, "WikiPage", title="Plan: a status page")
    assert page["status"] == "draft" and page["keeper"] == ETHAN
    assert page["body"].startswith("> Kept from a conversation with Project researcher on ")
    assert keep.CHECK_WORDS in page["body"] and page["body"].count("## Sources") == 1
    for heading in ("Goal", "Design", "Stages", "Out of scope", "Risks", "Open questions", "Verification", "Sources"):
        assert f"## {heading}" in page["body"], heading
    mark = team.records.read("WikiPage", page["id"])["meta"]["kept"]
    assert mark["by"] == RESEARCHER and mark["outside"] is True
    made = [e["actor"] for e in team.db.events.find({"subject": ref_of(page), "action": "record.created"})]
    assert made == [ETHAN] and team.track.verify()["ok"]


def test_the_researcher_is_told_one_skill_that_answers_and_plans_and_the_rules_of_an_agent_that_reads_the_web(team):
    """Its whole behaviour in a chat is its chat skill (``chat = true``), said with a web agent's rules: it changes
    nothing in Nova, and its answer is all it writes. The one skill says plainly that it does both, keeps the short
    answer for a question and the plan's page for a plan, names the keep bar's button and never says it saved a page."""
    standin(team, RESEARCHER)
    assert team.skill(RESEARCHER).chat is True and team.skill(REVIEWER).chat is True
    assert team.member(RESEARCHER)["title"] == ("Looks things up on the web and in Nova, plans work with you, and "
                                                "answers here")
    seen, cid, _ = _talk(team, ETHAN, RESEARCHER, "Let us plan something.", {"text": "What is the goal?"})
    system = seen[0]["system"]
    skill = team.skill(RESEARCHER)
    assert f"{skill.title}: {skill.instructions[:80]}" in system
    assert "cannot change anything in Nova" in system and "Your answer here is all you write." in system
    words = skill.instructions
    assert words.startswith("You do two things in this chat") and "you plan a piece of work with" in words
    assert '"Keep as a wiki page"' in words
    assert "Never say you saved, made, published or changed a page" in words
    # a question is answered whole, with its sources (nothing says to keep it short); a plan is the page, and the two
    # write-ups do not collide
    assert "Keep it short" not in words and "Give the whole answer the question needs" in words
    assert "A plan is not this write-up" in words and "(not of a plan)" in words
    assert "`## Sources`" in words and "How deep to go" in words and "`### Stage N: title`" in words
    # the guidance for a plan came over whole
    for part in ("Design: name each part and what it owns", "When the work replaces something that already exists",
                 "Out of scope says both", "Verification says what is checked at every stage"):
        assert part in words, part


def test_a_web_agent_is_told_its_chat_skill_and_not_its_step_skill_unless_none_says_chat(team):
    researcher = team.member(RESEARCHER)
    assert researcher["profile"]["skills"] == ["projects-researcher", "project-management-research"] and team.is_web_agent(researcher)
    chat_words = team.skill("projects-researcher").instructions[:60]
    step_words = team.skill("project-management-research").instructions[:60]
    standin(team, RESEARCHER)
    seen, _, _ = _talk(team, ETHAN, RESEARCHER, "Hello.", {"text": "Hello."})
    system = seen[0]["system"]
    assert chat_words in system and step_words not in system and "cannot change anything in Nova" in system
    # with no skill that says chat = true, all of its skills are said, as before
    team.db.members.set(RESEARCHER, {"profile": {**team.member(RESEARCHER)["profile"], "skills": ["project-management-research"]}})
    assert not team.skill("project-management-research").chat
    seen, _, _ = _talk(team, ETHAN, RESEARCHER, "Hello.", {"text": "Hello."})
    assert step_words in seen[0]["system"]


def test_a_chat_with_the_researcher_offers_nothing_to_make_or_move_and_the_work_and_the_wiki_to_read(team):
    offer = Offer(team, team.member(ETHAN), team.member(RESEARCHER))
    for what in ("create", "update", "move", "start"):
        assert offer.having(what) == [], what
    assert "project-management-epic-plan" not in offer.having("start")   # the lead starts "Plan an epic from this page", not the researcher
    assert {"Story", "Project", "WikiPage"} <= set(offer.having("search"))   # it reads the work and the wiki


def test_the_researcher_cannot_make_or_move_an_issue_nor_make_or_publish_a_page(team):
    standin(team, RESEARCHER)
    stories, pages = len(team.records.search("Story", limit=None)), len(team.records.search("WikiPage", limit=None))
    created = team.db.events.count({"actor": RESEARCHER, "action": "record.created"})
    draft = ref_of(one(team, "WikiPage", title=RESEARCH))
    proj = one(team, "Project", code="PLAT")
    seen, cid, msgs = _talk(
        team, ETHAN, RESEARCHER, "Make a story and a page, and publish the page.",
        {"calls": [{"name": "create", "args": {"type": "Story", "fields": {
            "title": "Sneaked in", "owned_by": ref_of(proj)}}},
                   {"name": "create", "args": {"type": "WikiPage", "fields": {"title": "Sneaked", "keeper": ETHAN}}},
                   {"name": "move", "args": {"ref": draft, "version": "1", "to": "published"}},
                   {"name": "start", "args": {"workflow": "project-management-breakdown"}}]},
        {"text": "I cannot."})
    lines = tool_lines(team, ETHAN, cid)
    assert [m["tool"] for m in lines] == ["create", "create", "move", "start"] and all(m.get("error") for m in lines), lines
    assert len(team.records.search("Story", limit=None)) == stories
    assert len(team.records.search("WikiPage", limit=None)) == pages and status(team, draft) == "draft"
    assert team.db.events.count({"actor": RESEARCHER, "action": "record.created"}) == created


@pytest.fixture
def writer(team):
    """The demo with an agent that writes directly, a test's own (no agent of the overlay does): it edits the wiki and
    its approved profile lets it write without a step, so the core's rule holds it (``mcp.left_its_start``)."""
    team._create_member(team.member(SOPHIE), {
        "id": WRITER, "kind": "agent", "name": "Page writer", "sponsor": SOPHIE, "roles": ["team-member", "wiki-editor"],
        "profile": {"model": "standin", "direct_writes": True}})
    assert team.writes_directly(team.member(WRITER)) and team.may_write(team.member(WRITER), "WikiPage")
    return team


def _writer_says(h, who, *calls):
    """The writing agent's chat with ``who``: each call it makes (as ``(tool, args)``), and what each came back with."""
    _, cid, _ = _talk(h, who, WRITER, "Do these.", {"calls": [{"name": n, "args": a} for n, a in calls]},
                      {"text": "Done."})
    lines = tool_lines(h, who, cid)
    assert [m["tool"] for m in lines] == [n for n, _ in calls]
    return lines


def _page(h, ref):
    return {k: v for k, v in h.records.read(*ref.split("/", 1)).items() if k != "meta"}


def test_an_agent_that_writes_directly_makes_a_draft_and_changes_it_while_it_is_a_draft(writer):
    """Rule: an agent that writes directly writes a record only at its start: it makes a wiki page, a draft, and changes
    its title, text, parent and labels while it is a draft."""
    team = writer
    home = ref_of(one(team, "WikiPage", title=RESEARCH))
    made, = _writer_says(team, ETHAN, ("create", {"type": "WikiPage", "fields": {
        "title": "Plan: search", "body": "## Goal\n\nFind things.", "keeper": ETHAN, "owned_by": a_space(team)}}))
    assert not made.get("error"), made["body"]
    ref = made["refs"][0]
    version = json.loads(made["body"])["version"]
    changed, = _writer_says(team, ETHAN, ("update", {"ref": ref, "version": version, "fields": {
        "title": "Plan: faster search", "body": "## Goal\n\nFind things quickly.", "labels": ["plan"]}}))
    assert not changed.get("error"), changed["body"]
    page = _page(team, ref)
    assert page["status"] == "draft" and page["title"] == "Plan: faster search" and page["labels"] == ["plan"]
    assert page["body"].endswith("quickly.") and page["keeper"] == ETHAN
    assert team.db.events.exists({"subject": ref, "action": "record.updated", "actor": WRITER})
    assert team.track.verify()["ok"] and home


def _published(h):
    return next(r for r in h.records.search("WikiPage", limit=None) if r.get("status") == "published")


def test_an_agent_that_writes_directly_changes_nothing_of_a_page_that_is_published_flagged_or_archived(writer):
    """Rule: an agent that writes directly changes a record only while it is at its start, whatever fields it names: a
    published page's title, text, parent, owner and labels are refused in words, and so is a page a person has flagged
    as out of date or archived. The page is as it was, and nothing is on the track as changed."""
    team = writer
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
        lines = _writer_says(team, ETHAN, *[("update", {"ref": ref, "version": version, "fields": f}) for f in (
            {"title": "Changed"}, {"body": "Rewritten by a stranger's words."}, {"parent": archived},
            {"keeper": ETHAN}, {"labels": ["x"]})])
        assert all(m.get("error") for m in lines), lines
        assert all(f"a wiki page that is {word} is a person's to change" in m["body"] for m in lines), lines[0]["body"]
        assert "Ask a person to make the change" in lines[0]["body"]
        assert _page(team, ref) == before
        assert not team.db.events.exists({"subject": ref, "action": "record.updated", "actor": WRITER})


def test_an_agent_that_writes_directly_cannot_publish_archive_flag_or_restore_a_page_and_has_no_move(writer):
    """Rule: no move is offered to an agent that writes directly, so a call to one is refused as no tool it was given;
    the state is no field either. Over MCP the move tool is not its own to use. A person keeps every move."""
    team = writer
    from nova import mcp
    draft = ref_of(one(team, "WikiPage", title=RESEARCH))
    pub = _published(team)
    offer = Offer(team, team.member(ETHAN), team.member(WRITER))
    assert "move" not in {t["name"] for t in chat_of(team).tools(offer)} and offer.having("move") == []
    rt = team.record_type("WikiPage")
    assert mcp.moves_for(rt, team.member(WRITER)) == [] and mcp.moves_for(rt, team.member(ETHAN))
    for ref, to in ((draft, "published"), (draft, "archived"), (ref_of(pub), "needs-check"), (ref_of(pub), "archived")):
        before = _page(team, ref)
        lines = _writer_says(team, ETHAN, ("move", {"ref": ref, "version": "1", "to": to}),
                              ("update", {"ref": ref, "version": "1", "fields": {"status": to}}))
        move, status_field = lines
        assert move["error"] and "there is no tool called 'move'" in move["body"]
        assert status_field["error"] and "not fields you and the person may both write" in status_field["body"]
        assert _page(team, ref) == before
    version = team.records.read(*draft.split("/", 1))["meta"]["versionId"]
    out = mcp.call_tool(team, "wiki", team.member(WRITER), "move_wikipage", {"id": draft.split("/")[1],
                                                                            "version": version, "to": "archived"})
    assert out["isError"] and "not one of the tools" in out["content"][0]["text"]
    with pytest.raises(mcp.Refused, match="a person moves a wiki page on, never an agent"):   # and if it were reached
        mcp._run(team, "wiki", team.member(WRITER), "move", "WikiPage",
                 {"id": draft.split("/")[1], "version": version, "to": "archived"}, 0, "test")
    assert status(team, draft) == "draft"


def test_a_person_still_moves_and_edits_the_pages_an_agent_that_writes_directly_may_not(team):
    sophie = team.member(SOPHIE)
    ref = ref_of(_published(team))
    team.update_record(sophie, ref, {"body": "A person rewrote it."})
    assert _page(team, ref)["body"] == "A person rewrote it."
    team.update_record(sophie, ref, {"status": "archived"})
    assert _page(team, ref)["status"] == "archived"


def test_the_researcher_reaches_a_private_project_only_with_a_person_who_may_too(team):
    standin(team, RESEARCHER)
    private = next(r for r in team.records.search("Story", limit=None)
                   if r["title"] == "Stand up the new pipeline in staging")   # in the Lakeshore engagement
    ref = ref_of(private)
    assert RESEARCHER in one(team, "Project", code="LAKE")["members"]
    # Priya is on the engagement and so is the researcher: it reads the story for her
    _, cid, _ = _talk(team, PRIYA, RESEARCHER, "What is in the staging story?", {"calls": [{"name": "read", "args": {"ref": ref}}]},
                      {"text": "It is the pipeline."})
    (line,) = tool_lines(team, PRIYA, cid)
    assert not line.get("error") and line["refs"] == [ref] and private["title"] in line["body"]
    # Noah is not: the researcher may not read it for him, though it is a member of the project
    _, cid, _ = _talk(team, NOAH, RESEARCHER, "What is in the staging story?", {"calls": [{"name": "read", "args": {"ref": ref}}]},
                      {"text": "I cannot see it."})
    (line,) = tool_lines(team, NOAH, cid)
    assert line.get("error") and not line.get("refs") and private["title"] not in line["body"]
    _, cid, _ = _talk(team, NOAH, RESEARCHER, "Find the staging story.", {"calls": [{"name": "search", "args": {
        "type": "Story", "text": "staging"}}]}, {"text": "Nothing."})
    (line,) = tool_lines(team, NOAH, cid)
    assert private["title"] not in line["body"] and ref not in line["body"]


# --------------------------------------------------------------------------------------------------- the researcher
def test_the_researcher_writes_nothing_in_a_chat_and_holds_the_role_of_the_research_step(team, monkeypatch):
    monkeypatch.setenv(web_access.ENV, "1")
    researcher = team.member(RESEARCHER)
    assert sorted(researcher["roles"]) == sorted([RESEARCHER, "project-management-researcher"]) and team.is_web_agent(researcher)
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
    assert "/start/project-management-research-page" in App(team, dev=False).start_buttons(team.member(ETHAN), "WikiPage", question)
    run = team.engine.start(team.member(ETHAN), "project-management-research-page", record=question,
                            inputs={"question": "Which licences do plugin authors usually choose?"})
    row = team.db.items.get(item_for(team, run, "draft"))
    assert row["role"] == "project-management-researcher" and row["status"] == "open"
    # nothing is on the page until the person who asked keeps the draft
    assert not team.records.read(*question.split("/", 1)).get("body")


# ------------------------------------------------------------------------------------------------ the demo's pages
def test_the_demo_has_a_researchers_kept_answer_as_a_draft_page(team):
    page = one(team, "WikiPage", title=RESEARCH)
    assert page["status"] == "draft" and page["keeper"] in {m["id"] for m in team.members("person")}
    body = page["body"]
    assert body.startswith("> Kept from a conversation with Project researcher on ")
    assert "check what it says before you rely on it" in body        # it read the web
    assert body.count("https://") == 3 and "## Sources" in body
    assert "docs.example.org/plugins/entry-points" in body
    assert (page["parent"] or {}).get("reference") == ref_of(one(team, "WikiPage", title="Delivery handbook"))


def test_the_demo_has_the_researchers_plan_kept_by_the_lead_from_its_answer(team):
    page = one(team, "WikiPage", title=PLAN)
    # kept as a draft in the lead's name; she, its owner, published it before planning the epic from it
    assert page["status"] == "published" and page["keeper"] == OLIVIA
    assert [e["actor"] for e in team.db.events.find({"subject": ref_of(page), "action": "record.created"})] == [OLIVIA]
    mark = team.records.read("WikiPage", page["id"])["meta"]["kept"]
    assert mark["by"] == RESEARCHER and mark["outside"] is True              # kept from the researcher, after the web
    assert page["body"].startswith("> Kept from a conversation with Project researcher on ")
    assert keep.CHECK_WORDS in page["body"] and "# Plan" not in page["body"]
    for heading in ("Goal", "Design", "Stages", "Out of scope", "Risks", "Open questions", "Verification", "Sources"):
        assert f"## {heading}" in page["body"], heading
    assert "### Stage 1: " in page["body"] and page["body"].count("https://docs.example.org/plugins/entry-points") == 2
    research = one(team, "WikiPage", title=RESEARCH)
    assert f"[[{team.key_of(ref_of(research))}]]" in page["body"]     # the page it read, named as a link


def test_the_demo_has_an_empty_question_ready_for_research(team):
    page = one(team, "WikiPage", title=QUESTION)
    assert page["status"] == "draft" and not page.get("body")
    app = App(team, dev=False)
    assert "/start/project-management-research-page" in app.start_buttons(team.member(ETHAN), "WikiPage", ref_of(page))
    assert "/start/project-management-research-page" not in app.start_buttons(team.member(ETHAN), "WikiPage",
                                                                ref_of(one(team, "WikiPage", title=PLAN)))


def test_the_epic_planned_from_the_plan_names_it_and_is_in_drafting_stories_for_the_assistant(team):
    plan = ref_of(one(team, "WikiPage", title=PLAN))
    epic = one(team, "Epic", title="Faster plugin loading")
    ref = ref_of(epic)
    assert epic["source"]["reference"] == plan and epic["reporter"] == OLIVIA
    assert epic["owned_by"]["reference"] == ref_of(one(team, "Project", code="COMM"))
    assert epic["status"] == "drafting-stories"
    (run,) = running(team, ref, "project-management-epic")
    row = team.db.items.get(item_for(team, run, "draft"))
    assert row["role"] == "project-management-assistant" and row["status"] == "open"
    # the assistant drafts it from the page; nothing is made until the lead makes the stories
    stories = len(team.records.search("Story", limit=None))
    run_all_local(team, ModelGateway(team, scripted=True), log=quiet)  # the assistant is on hosted Claude
    assert len(team.records.search("Story", limit=None)) == stories
    (run,) = running(team, ref, "project-management-epic")      # drafted, so the epic is in Reviewing stories: the lead's turn
    assert team.db.items.get(item_for(team, run, "review"))["role"] == "project-management-lead"
    got = team.records.read("Epic", epic["id"])
    assert got["breakdown"] and got["status"] == "reviewing-stories"
    assert team.track.verify()["ok"]


# -------------------------------------------------------------------------------- the pull requests and the stories
REPO = "sandpiper-demo/sandpiper"


def pulls(h):
    return {r["number"]: r for r in h.records.search("GitHubPullRequest", limit=None)}


def story(h, title):
    return one(h, "Story", title=title)


def under(h, epic):
    """The stories directly under an epic."""
    return [r for r in h.records.search("Story", limit=None) if (r.get("owned_by") or {}).get("reference") == ref_of(epic)]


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
    assert sorted(pulls(team)) == list(range(101, 108))
    # the author of a pull request is the one who has the story: its login is mapped to a member
    assert story(team, "Add a global --quiet flag")["assignee"] == ETHAN
    assert story(team, "Complete flags in the shell")["assignee"] == OLIVIA
    # a story no pull request names is not touched
    quiet_one = story(team, "Measure start-up time")
    assert quiet_one["status"] == "todo" and quiet_one.get("github_state") in (None, "none")
    # what needs a person (the one closed without merging) is told to the project lead, not forced
    notes = [i for i in team.db.items.find({"kind": "notice", "assignee": OLIVIA})]
    assert len(notes) >= 1
    assert team.track.verify()["ok"]


# the one story the demo keeps out of step with its pull request on purpose, to show the lead's notice: it is still To do,
# and its pull request was closed without merging (its description says so)
ON_PURPOSE = {"Rewrite the parser by hand"}


def test_every_pull_request_the_demo_makes_agrees_with_the_story_it_names_but_the_one_kept_to_show_a_notice(team):
    out_of_step = set()
    for pr in team.records.search("GitHubPullRequest", limit=None):
        for x in pr["stories"]:
            s = team.records.read(*(x["reference"] if isinstance(x, dict) else x).split("/", 1))
            fits = {"done": pr["state"] == "merged",
                    "in-review": pr["state"] == "open" and pr["review"] == "requested",
                    "in-progress": pr["state"] in ("open", "draft"),
                    "todo": False}[s["status"]]
            if not fits:
                out_of_step.add(s["title"])
                assert (s["status"], pr["state"]) == ("todo", "closed"), (s["title"], s["status"], pr["state"])
    assert out_of_step == ON_PURPOSE
    assert "closed without merging" in story(team, "Rewrite the parser by hand")["description"]
    for s in team.records.search("Story", limit=None):   # and no story still to do or done is shown a pull request open
        if s["status"] in ("todo", "done"):
            assert s.get("github_state") not in ("open", "draft", "review-requested", "changes-requested", "approved"), s["title"]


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
    (run,) = running(team, ref_of(last), "project-management-simple")
    team.engine.complete(team.member(last["assignee"]), item_for(team, run, "work"),
                         {"outcome": "finished", "note": "Read it end to end."})
    assert status(team, ref_of(last)) == "done" and status(team, ref) == "done"
    assert [r["status"] for r in team.engine.runs(record=ref) if r["workflow_id"] == "project-management-epic"] == ["completed"]
    assert team.track.verify()["ok"]


def test_the_other_epics_keep_their_open_work_and_stay_open(team):
    for title, where in (("Faster plugin loading", "drafting-stories"), ("Command line tool 4.0", "in-progress"),
                         ("Migrate the reporting stack", "reviewing-stories"), ("Self-service environments", "in-progress")):
        assert status(team, ref_of(one(team, "Epic", title=title))) == where, title
    lake = one(team, "Epic", title="Migrate the reporting stack")  # drafted, and the lead's to make the stories
    assert lake["breakdown"] and len(lake["breakdown"]) == 2
    assert not one_epic_with_rows_in_progress(team)


def one_epic_with_rows_in_progress(h):
    """An epic that is in progress with Draft stories still on it: there must be none."""
    return [e for e in h.records.search("Epic", limit=None) if e["status"] == "in-progress" and e.get("breakdown")]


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
    got = team.records.read("GitHubPullRequest", pr["id"])
    assert got["reviews"] == 1 and not got.get("review_wanted")           # posted once, under the stand-in
    # nothing left Nova, and what the agent found is written into no record but the demo's: the comment kept on the pull
    # request, as it would have been posted, marked not sent
    kept = [r for r in team.db.records.find({}) if "Demo review" in json.dumps(r["data"], default=str)]
    assert [r["id"] for r in kept] == [pr["id"]]
    row = [c for c in got["comments_sent"] if "Demo review" in c["text"]][0]
    assert row["sent"] is False and row["note"] == "Review agent: Not sent: GitHub is not connected here."
    assert team.track.verify()["ok"]
    # the agent that did it holds no write and no direct writes
    reviewer = team.member(REVIEWER)
    assert team.is_web_agent(reviewer) and not team.writes_directly(reviewer)


def test_the_reviewer_is_given_githubs_read_only_tools_and_the_researcher_the_web_and_none_of_them(team, monkeypatch):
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
    # the researcher has the web and, through its own server on the same read token, GitHub's tools that read code and
    # nothing of the reviewer's pull request tools
    code = next(s for s in team.pack.internet["mcp"] if s["id"] == "github-code")
    assert code["agents"] == [RESEARCHER] and code["auth_env"] == "GITHUB_READ_TOKEN"
    monkeypatch.setattr(web_access, "_outside_tools",
                        lambda srv: [{"name": t, "description": t} for t in srv["tools"] + ["create_or_update_file"]])
    got = {t["name"] for t in web_access.chat_tools(team, team.member(RESEARCHER))}
    assert got == {"web_search", "web_fetch"} | {f"mcp_github_code_{t}" for t in code["tools"]}
    assert "mcp_github_code_create_or_update_file" not in got and not {n for n in got if n.startswith("mcp_github_get_")}
    # whichever it is given, the chat offers the reviewer nothing that writes in Nova
    offer = Offer(team, team.member(ETHAN), team.member(REVIEWER))
    assert offer.having("create") == [] and offer.having("update") == [] and offer.having("start") == []


# ------------------------------------------------------------------------------------- how much of a result a model reads
class Served:
    """The test's scripted models, as if each turn were served by the model ``spec``; whether it is off the premises is
    the real gateway's word (``ModelGateway.external``)."""

    def __init__(self, inner, spec):
        self.inner, self.spec = inner, spec

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def chat(self, *args, **kw):
        return {**self.inner.chat(*args, **kw), "model": self.spec}


@pytest.mark.parametrize("spec,room", [("standin", 4000), ("ollama/qwen3.5:4b", 4000),
                                       ("anthropic/claude-opus-5-5", 24000)])
def test_a_tool_result_is_cut_at_4000_characters_for_a_model_here_and_24000_for_one_off_the_premises(
        team, monkeypatch, spec, room):
    """A small local model is given 4000 characters of one tool's result; a hosted model, which has room for a long page,
    24000. Either way a longer result is cut and says so."""
    from nova import chat as chatmod
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    assert (chatmod.RESULT_CHARS, chatmod.HOSTED_RESULT_CHARS) == (4000, 24000)
    long = team.create_record(team.member(ETHAN), "WikiPage", {"title": "A long page", "keeper": ETHAN, "owned_by": a_space(team),
                                                                "body": "word " * 8000})   # 40000 characters
    scripted(team, {"calls": [{"name": "read", "args": {"ref": ref_of(long)}}]}, {"text": "Read it."})
    chat = chat_of(team)
    chat._gateway = Served(chat.gateway, spec)
    assert chat.room(spec) == room
    cid = chat.start(team.member(ETHAN), "project-management-assistant")["id"]
    chat.say(team.member(ETHAN), cid, "Read the long page.")
    (line,) = tool_lines(team, ETHAN, cid)
    assert not line.get("error") and room - 40 < len(line["body"]) <= room
    assert line["body"].endswith(" ... (cut: ask for less)")


@pytest.mark.parametrize("spec,room", [("ollama/qwen3.5:4b", web_access.LIMIT), ("anthropic/claude-opus-5-5", 24000)])
def test_a_page_the_researcher_fetches_is_read_as_far_as_the_model_serving_the_turn_has_room(
        team, fakes, internet_on, monkeypatch, spec, room):
    """A page from the web is read up to its own limit for a model here, and up to a hosted model's room."""
    import sys
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setattr(sys.modules["nova.internet"], "fetch", lambda url, cfg, **kw: {
        "url": url, "status": 200, "content_type": "text/html", "title": "Long", "text": "word " * 8000,
        "truncated": False})
    scripted(team, {"calls": [{"name": "web_fetch", "args": {"url": "https://example.org/long"}}]}, {"text": "Read."})
    chat = chat_of(team)
    chat._gateway = Served(chat.gateway, spec)
    cid = chat.start(team.member(ETHAN), RESEARCHER)["id"]
    chat.say(team.member(ETHAN), cid, "Read the long page.")
    (line,) = tool_lines(team, ETHAN, cid)
    assert not line.get("error") and room - web_access.FRAME < len(line["body"]) <= room
