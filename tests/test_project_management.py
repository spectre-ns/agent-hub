"""The project-management pack (a project-based organisation, lean, naming no module) and the OpenTeams overlay, which
stands on the base organization: the project-management (which carries work from a page to finished work: it plans an epic
from a page and researches a draft), wiki, contracts, document control and relationships modules, the github connector
it attaches, its people and its agents (the project-management module's two, a researcher that plans and a
pull request reviewer), and a demo of a client engagement (private to the people on it), an internal platform and a
community release. The path from a plan to closed work is tested in test_openteams_path.py.

What they rely on is stated here: the pack installs alone and names no module; the overlay's demo makes three projects,
one private, and a person who is not on the private one is shown none of it (nor anything in it) while a project admin
and its members are; the agents are members of the private project only where it says so; and a won enquiry opens a
client of the organisation."""

import tomllib
from pathlib import Path

import pytest

from conftest import item_for, openteams_demo, quiet, snapshot_hub
from nova import pack as packmod
from nova.agents.runner import run_all_local
from nova.hub import Denied, Invalid
from nova.web.server import App

ROOT = Path(__file__).parent.parent
BASE, OVERLAY = "project-management", "openteams"
INSTALLER = {"id": "installer", "kind": "installer", "name": "Installer", "status": "active"}


@pytest.fixture
def shop(monkeypatch):
    """The base pack alone, with its demo (no module installed: its clients only)."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("pm:base", BASE, lambda h: h.install(BASE, demo=True))


@pytest.fixture
def team(monkeypatch):
    """OpenTeams as its demo leaves it."""
    return openteams_demo(monkeypatch)


def _seen(h, who, rtype="Issue"):
    """The titles (or names) of the records of ``rtype`` that ``who`` is shown, as a list shows them."""
    return sorted((r.get("title") or r.get("name")) for r in h.search_records(who, rtype, limit=None)
                  if not (r.get("meta") or {}).get("withheld"))


def _in(h, rec):
    """The project an issue (or a sprint, release...) belongs to: the end of its chain of owners."""
    chain = h.owner_chain(rec)
    return chain[-1] if chain else None


def _project(h, code):
    (rec,) = [r for r in h.records.search("Project", limit=None) if r["code"] == code]
    return f"Project/{rec['id']}", rec


# ------------------------------------------------------------------------------------------------- the base pack
def test_the_pack_requires_only_crm_and_asks_the_core_for_what_every_pack_does():
    p = packmod.load(str(ROOT / "packs" / BASE))
    assert p.requires == ["crm"] and [m.id for m in p.modules] == ["crm"] and p.practice["kind"] == BASE
    assert p.subject["type"] == "Client" and p.practice["escalation_role"] in {r["id"] for r in p.roles}
    owners = [m for m in p.members if m.get("owner")]
    assert len(owners) == 1
    keepers = [m for m in p.members if "director" in m.get("roles", [])]  # policy owners: a proposer and an approver
    assert len(keepers) >= 2 and all(p.grants["director"].get("policy_owner") for _ in keepers)
    # the work is the project-management module's: the pack names none of its roles, so it loads without it
    assert not {"project-management-lead", "project-management-member", "project-management-admin"} & {r["id"] for r in p.roles}
    assert {r["id"] for r in p.roles} == {"director", "account-manager", "team-member"}


def test_it_installs_alone_with_its_demo_and_sets_up_a_client(shop):
    assert sorted(r["kind"] for r in shop.records.search("Client")) == ["client", "community", "internal"]
    assert shop.record_type("Project") is None  # no module: no project
    ava, chloe = shop.member("ava"), shop.member("chloe")
    made = shop.create_record(chloe, "Client", {"name": "Marlow Press", "kind": "client", "active": True})
    assert shop.title(made).startswith("Marlow Press") and made["meta"]["key"].startswith("CLI-")
    ethan = shop.member("ethan")  # a team member reads clients and does not keep them
    assert shop.may_read(ethan, "Client")
    with pytest.raises(Denied):
        shop.create_record(ethan, "Client", {"name": "Another", "kind": "client"})
    assert shop.track.verify()["ok"] and ava["id"] == "ava"


def test_the_project_module_installs_on_it_beside_its_own_roles(monkeypatch):
    """A module installs on the pack in its own time (tests install modules themselves): its roles are its own, held
    by whoever the practice gives them to, and a project is made and walked."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    from nova.hub import member_ref

    def build(h):
        h.install(BASE)
        for name in ("wiki", "project-management"):
            h.install_module(INSTALLER, name)
        h.authz.write([("role:project-management-lead", "assignee", member_ref("ben")),
                       ("role:project-management-member", "assignee", member_ref("ben"))])
    h = snapshot_hub("pm:base-projects", BASE, build, modules=["wiki", "project-management"])
    ben = h.member("ben")
    proj = h.create_record(ben, "Project", {"name": "Site", "code": "SITE", "workflow": "project-management-simple",
                                            "lead": "ben"})
    task = h.create_record(ben, "ProjectTask", {"title": "A page", "owned_by": {"reference": f"Project/{proj['id']}"}})
    assert (task["meta"].get("key") or h.records.read("ProjectTask", task["id"])["meta"]["key"]) == "SITE-1"
    assert h.track.verify()["ok"]


# ------------------------------------------------------------------------------------------------ the overlay
def test_the_overlay_stands_on_the_base_organization_with_the_modules_it_requires_and_github_attached():
    p = packmod.load(str(ROOT / "overlays" / OVERLAY))
    assert p.base == "base" and p.requires == ["wiki", "contracts", "project-management", "dms", "crm"]
    assert [m.id for m in p.modules] == ["wiki", "contracts", "project-management", "dms", "crm"]
    assert [c.id for c in p.connectors] == ["github"] and set(p.connector_settings) == {"github"}  # from outside, not a module
    assert p.requires_version == {"wiki": "14", "contracts": "7", "project-management": "15", "dms": "11", "crm": "14"}
    assert p.id == OVERLAY and p.practice["name"] == "OpenTeams" and p.practice["timezone"] == "America/Toronto"
    assert p.subject["type"] == "Client" and p.practice["escalation_role"] == "director"
    # the company's own roles and grants, with two more, each read-only: the researcher's (the work,
    # the wiki and the client directory; it plans too) and the pull request reviewer's (the work and the pull requests)
    added = ["projects-researcher", "pr-reviewer"]
    assert [r["id"] for r in p.roles] == ["director", "account-manager", "team-member", *added]
    assert p.grants["director"]["policy_owner"] and p.grants["team-member"] == {"read": ["crm-clients"]}
    assert not p.grants["projects-researcher"].get("write") and not p.grants["pr-reviewer"].get("write")
    assert p.internet["agents"] == ["contracts-analyst", "pr-reviewer", "projects-researcher"]
    # the researcher reads the work, the wiki and the client directory and writes nothing: it has internet access
    assert p.grants["projects-researcher"] == {"read": ["project-management", "project-management-work", "wiki", "directory", "relationships"]}
    # its people replace the base's whole: two directors who are policy owners, one owner, every agent sponsored
    people = [m for m in p.members if m.get("kind", "person") == "person"]
    assert sum(1 for m in people if "director" in m["roles"]) == 2 and sum(1 for m in p.members if m.get("owner")) == 1
    agents = [m for m in p.members if m.get("kind") == "agent"]
    assert sorted(a["id"] for a in agents) == ["config-assistant", "contracts-analyst", "pr-reviewer",
                                                "project-management-assistant", "projects-agent", "projects-researcher"]
    # the projects agent is on the default model; the assistant, the researcher and the reviewer are on hosted Claude
    # (the practice's decision, in [[models.hosted]])
    works = [a for a in agents if a["id"] not in ("projects-researcher", "pr-reviewer", "config-assistant",
                                                   "project-management-assistant", "contracts-analyst")]
    (cfg,) = [a for a in agents if a["id"] == "config-assistant"]
    assert cfg["roles"] == [] and cfg["profile"]["drafts_config"] is True
    assert all(a["sponsor"] in {m["id"] for m in people} for a in agents)
    assert all("model" not in a["profile"] for a in works) and only_project_roles(works)
    (web,) = [a for a in agents if a["id"] == "projects-researcher"]
    assert web["profile"]["model"] == "anthropic/claude-opus-5-5" and sorted(web["roles"]) == ["project-management-researcher", "projects-researcher"]
    # the researcher has internet access and so no direct writes (no agent here has them); the reviewer reads
    assert "direct_writes" not in web["profile"] and web["profile"]["skills"] == ["projects-researcher", "project-management-research"]
    assert not [a for a in agents if a["profile"].get("direct_writes")]
    (reviewer,) = [a for a in agents if a["id"] == "pr-reviewer"]
    assert reviewer["roles"] == ["pr-reviewer", "github-reviewer"] and "direct_writes" not in reviewer["profile"]
    assert reviewer["profile"]["skills"] == ["github-review", "pr-reviewer"]
    assert len({m["id"] for m in p.members}) == len(p.members)
    assert not (ROOT / "overlays" / OVERLAY / "pack.py").exists()  # an overlay brings no code


def only_project_roles(agents):
    allowed = {"project-management-assistant": {"project-management-triage", "project-management-breakdown", "project-management-release-notes",
                                     "project-management-sprint-summary"}, "project-management-member": {"project-management-work"}}
    return all(set(a["roles"]) <= set(allowed) and set(a["profile"]["skills"]) <= set().union(
        *(allowed[r] for r in a["roles"])) for a in agents)


def test_the_overlay_says_nothing_but_its_name_of_the_company():
    """It will be shown to the company: its files name it and nothing of what it makes or sells, and say nothing against
    anyone."""
    text = " ".join((p.read_text() for p in (ROOT / "overlays" / OVERLAY).rglob("*") if p.is_file())).lower()
    for word in ("collab", "competitor", "worse", "unlike", "instead of", "replace openteams", "problem with"):
        assert word not in text, word


def test_the_overlay_makes_no_claim_about_where_its_data_stays(team, shop):
    """Nothing has been checked of the company's data, so its sidebar and settings name no jurisdiction and no
    residency; the base pack's placeholder organisation keeps its own."""
    p = packmod.load(str(ROOT / "overlays" / OVERLAY)).practice
    assert not p.get("data_residency") and not p.get("jurisdiction")
    app = App(team, dev=False)
    req = {"me": team.member("jacob"), "query": {}, "path": "/"}
    side = app._sidebar(req, req["me"])
    # it does say who works on its data off the premises (the hosted models its pack lists), and where: not a claim about
    # where its own data stays
    assert "data stays" not in side and "data is kept" not in side
    assert 'class="legal">some values are worked on by Anthropic, outside Canada<' in side
    assert side.replace("outside Canada", "").count("Canada") == 0
    assert app._residency_line(team.practice) == "some values are worked on by Anthropic, outside Canada"
    page = str(app.page_practice({**req, "me": team.member("sophie"), "path": "/settings/practice"}))
    assert "Ontario" not in page and "Data stays in" not in page
    # no residency is claimed, so no "Data is kept in" row stands empty: the one row says whose words go where
    assert "Data is kept in" not in page and "<th>Data" not in page
    named = [team.member(a)["name"] for r in team.pack.models["hosted"] for a in r["agents"]]
    assert named and "Worked on off the premises by" in page and "Anthropic, outside Canada: " in page
    assert all(n in page for n in named)
    assert "<td></td>" not in str(app.page_admin({**req, "me": team.member("sophie"), "path": "/settings"}))
    assert "Jurisdiction" not in page and "Canada</td>" not in page  # (the time zone list has its own Canada/ zones)
    base = App(shop, dev=False)
    assert "data stays in Canada" in base._sidebar({"path": "/", "query": {}}, shop.member("ava"))


def test_the_subject_is_listed_once_in_the_sidebar(team, shop):
    """The clients are the pack's subject: its own entry, and no second one for the Client record type."""
    import re
    for hub in (team, shop):
        app = App(hub, dev=False)
        me = hub.member("sophie" if hub is team else "ava")
        side = app._sidebar({"path": "/", "query": {}}, me)
        # the subject's own entry, once (the base organization also lists a generated view of every type, /views/base-client-list)
        assert side.count('href="/clients"') == 1, hub.pack.name
        assert 'href="/records/Client"' not in side


def test_its_demo_makes_three_projects_one_of_them_private_with_epics_stories_bugs_and_a_sprint(team):
    projects = {r["code"]: r for r in team.records.search("Project", limit=None)}
    assert sorted(projects) == ["COMM", "LAKE", "PLAT"]
    assert [c for c, r in sorted(projects.items()) if r["private"]] == ["LAKE"]
    assert all(r["lead"] in r["members"] for r in projects.values())
    for kind, at_least in (("Epic", 2), ("Story", 3), ("Bug", 4), ("ProjectTask", 4), ("Sprint", 3), ("Release", 3)):
        assert len(team.records.search(kind, limit=None)) >= at_least, kind
    sprints = {s["name"]: s["status"] for s in team.records.search("Sprint", limit=None)
               if s["owned_by"]["reference"] == _project(team, "PLAT")[0]}
    assert sprints == {"Sprint 1": "closed", "Sprint 2": "active", "Sprint 3": "planned"}
    assert sorted(r["status"] for r in team.records.search("Release", limit=None)
                  if r["owned_by"]["reference"] == _project(team, "COMM")[0]) == ["released", "unreleased"]
    # a client engagement, an internal platform and a community release: each for one of its clients
    assert sorted(c["kind"] for c in team.records.search("Client", limit=None)) == ["client", "community", "internal"]
    # the modules it runs have their own records (a handbook, a statement of work, the client's organisation)
    assert {p["title"] for p in team.records.search("WikiPage", limit=None)} >= {"Delivery handbook", "Onboarding"}
    assert "Statement of work" in {d["title"] for d in team.records.search("Document", limit=None)}
    assert "Lakeshore Credit Union" in {o["name"] for o in team.records.search("Organization", limit=None)}
    assert team.track.verify()["ok"]


def test_a_private_project_is_shown_only_to_its_members_and_a_project_admin(team):
    lake, rec = _project(team, "LAKE")
    assert sorted(rec["members"]) == ["ethan", "hannah", "priya", "project-management-assistant", "projects-researcher"]
    sophie, ethan, noah, chloe = (team.member(m) for m in ("sophie", "ethan", "noah", "chloe"))
    everything = {r["title"] for r in team.search_records(sophie, "Issue", limit=None)}
    private = {r["title"] for r in team.search_records(sophie, "Issue", limit=None)
               if _in(team, r) == lake}
    assert "Inventory the old reporting jobs" in private and len(private) >= 5 and private < everything
    for who in (sophie, ethan):  # the project admin, and a member of the engagement
        assert _seen(team, who, "Project") == ["Community release", "Internal platform", "Lakeshore reporting migration"]
        assert private <= set(_seen(team, who))
    for who in (noah, chloe):  # on the open projects, not on the engagement
        assert _seen(team, who, "Project") == ["Community release", "Internal platform"]
        assert not private & set(_seen(team, who))
        for kind in ("Component", "Release", "Sprint"):
            assert not {r["name"] for r in team.search_records(who, kind, limit=None)
                        if (r.get("owned_by") or {}).get("reference") == lake and not (r.get("meta") or {}).get("withheld")}
    key = next(r["meta"]["key"] for r in team.records.search("Bug", limit=None) if _in(team, r) == lake)
    assert team.find_key(noah, key) is None and team.find_key(ethan, key) is not None
    hidden = next(r for r in team.records.search("Bug", limit=None) if _in(team, r) == lake)
    with pytest.raises(Denied) as e:
        team.read_record(noah, f"Bug/{hidden['id']}")
    assert "not a member of this project" in str(e.value) and hidden["title"] not in str(e.value)
    # being a director or the owner opens nothing: only the project's members and its admins see it
    daniel = team.member("daniel")
    assert "daniel" not in rec["members"] and "Lakeshore reporting migration" not in _seen(team, daniel, "Project")
    assert not private & set(_seen(team, daniel)) and "project-management-lead" in daniel["roles"]
    # the agents: the assistant is on the engagement and sees it; the other agent is not and does not
    assistant, worker = team.member("project-management-assistant"), team.member("projects-agent")
    assert private <= set(_seen(team, assistant))
    assert not private & set(_seen(team, worker))


def test_only_the_lead_or_a_project_admin_changes_who_is_on_a_private_project(team):
    lake, _ = _project(team, "LAKE")
    with pytest.raises(Denied):  # a member who works issues does not write projects
        team.update_record(team.member("ethan"), lake, {"members": ["priya", "ethan", "hannah", "noah"]})
    with pytest.raises(Denied):  # a project lead of another project is not on it, so is shown nothing of it
        team.update_record(team.member("olivia"), lake, {"members": ["priya", "ethan", "hannah", "olivia"]})
    team.update_record(team.member("priya"), lake, {"members": ["priya", "ethan", "hannah", "noah"]})
    assert "Inventory the old reporting jobs" in _seen(team, team.member("noah"))


def test_its_agents_work_the_demo_and_the_track_still_verifies(team):
    from nova.models import ModelGateway
    run_all_local(team, ModelGateway(team, scripted=True), log=quiet)  # the project-management module's stand-in answers
    assert team.track.verify()["ok"]
    # each draft is written, and what is left of the four helper workflows waits for a project lead, a person
    helpers = {"project-management-triage", "project-management-release-notes", "project-management-sprint-summary"}
    # all of the runs: the demo makes more than the newest hundred a list gives, and the first sprint's summary is old
    runs = {r["id"]: r for r in team.engine.runs(limit=100000) if r["workflow_id"] in helpers}
    assert {r["workflow_id"] for r in runs.values()} == helpers
    waiting = [i for i in team.db.items.find({"status": {"$in": ["open", "claimed"]}}) if i["run_id"] in runs]
    assert waiting and all(i["kind"] != "notice" and i["role"] == "project-management-lead" for i in waiting)
    assert all(not i.get("assignee") or team.member(i["assignee"])["kind"] == "person" for i in waiting)
    # an epic's draft is its own workflow's: written, it waits in Reviewing stories for the lead
    epics = [r["id"] for r in team.engine.runs(limit=100000) if r["workflow_id"] == "project-management-epic"]
    review = [i for i in team.db.items.find({"status": {"$in": ["open", "claimed"]}}) if i["run_id"] in epics
              and i.get("step_id") == "review"]
    assert review and all(i["role"] == "project-management-lead" and team.member(i["assignee"])["kind"] == "person" for i in review)


def test_a_won_enquiry_opens_a_client_of_the_organisation(team):
    from nova import schema
    crm = next(m.module for m in team.pack.modules if m.id == "crm")
    assert crm.won_problems(team) == []
    assert [s["value"] for s in crm.services(team)] == ["delivery", "support", "training", "other"]
    jacob = team.member("jacob")
    t = team.engine.now().date().isoformat()
    rt, rec = team.record_type("Enquiry"), {}
    for name, v in {"title": "Reporting on open tools", "name": "Marie Dubois", "organisation": "Brightwater Systems",
                    "email": "marie@brightwater.example", "received": t, "source": "A call", "consent": "implied",
                    "consent_date": t, "consent_source": "They called",
                    "message": "Could you move our reports?"}.items():
        f = rt.field(name)
        rec = schema.set_in(rec, schema.locate(rec, f["path"], f["with"]).split("."), v, f["with"])
    enq = f"Enquiry/{team.create_record(jacob, 'Enquiry', rec)['id']}"
    run = next(r for r in team.engine.runs() if r["workflow_id"] == "crm-enquiry" and r["record"] == enq)
    team.engine.complete(jacob, item_for(team, run, "read"), {"kind": "new-work", "service": "delivery",
                                                              "urgency": "soon", "spam": False,
                                                              "subject": "Re: your enquiry", "body": "Thanks."})
    team.engine.complete(jacob, item_for(team, team.engine.run(run["id"]), "reply"),
                         {"outcome": "another-way", "owner": "jacob"})
    team.engine.complete(jacob, item_for(team, team.engine.run(run["id"]), "qualify"), {"value": 4000})
    team.engine.complete(jacob, item_for(team, team.engine.run(run["id"]), "win"), {})
    made = team.engine.run(run["id"])["ctx"]["opened"]["made"]
    assert [m.split("/")[0] for m in made] == ["Client"]
    client = team.read_record(jacob, made[0])
    assert client["kind"] == "client" and team.title(client).startswith("Brightwater Systems")
