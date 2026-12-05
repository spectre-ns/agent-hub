"""The contracts module, installed with the wiki in a practice that is not a clinic (the accounting firm of tests/packs/accounting, with
one analyst agent that has internet access added): the monthly batch of new SBIR topics (collected by a stand-in or a fake
SBIR.gov, or read from an export), the analyst's review that a person keeps as a wiki page, the proposals picked from it, and
each proposal's walk through SME and management review to the agency's answer.

The model is a stand-in (STANDINS["contracts-review"], ["contracts-application"]) and SBIR.gov is a fake client: nothing leaves this machine."""

import json
import re
import shutil
import threading
import tomllib
import csv
import io
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import item_for, openteams_demo, quiet, snapshot_hub
from nova import keep, web_access, workflows
from nova.agents.runner import run_all_local
from nova.hub import Denied, Invalid, member_ref
from nova.web.server import App, make_handler
from test_web import call, token

ROOT = Path(__file__).parent.parent
ACCOUNTING = ROOT / "tests" / "packs" / "accounting"
MODULE = ROOT / "modules" / "contracts"
INSTALLER = {"id": "installer", "kind": "installer", "name": "Installer", "status": "active"}
AGENT = "analyst"
NOON = datetime(2026, 12, 1, 9, 0)
KEYWORDS = ["open-source", "python", "machine learning", "cloud", "scientific", "sensor", "software", "simulation"]
COMPANY = ["Capability statement", "Past performance: Open-source data platform", "Past performance: Scientific workflow engine",
           "Past performance: Machine learning for sensor and image data"]
SETTINGS = {"contracts": {"name": "SBIR", "stand_in": True, "programs": ["SBIR", "STTR"], "keywords": KEYWORDS, "max_topics": 30, "lead": "lee",
                     "space": "SBIR opportunities", "company_pages": COMPANY}}

INTERNET = '''
[[members]]
id = "analyst"
kind = "agent"
name = "SBIR analyst"
sponsor = "lee"
roles = []
profile = { model = "standin", max_risk = "low", skills = [] }

[internet]
agents = ["analyst"]
allow_domains = []

[internet.search]
provider = "searxng"
url = "http://127.0.0.1:8260"

# the firm chooses its own record keys and words for the module's types (nova/pack.py, _apply_type_words)
[types.ContractBatch]
key = "SBIRB"
label = "SBIR batch"
plural = "SBIR batches"

[types.ContractProposal]
key = "SBIR"
label = "SBIR proposal"
plural = "SBIR proposals"
'''


@pytest.fixture(scope="module")
def pack_dir(tmp_path_factory):
    copy = tmp_path_factory.mktemp("contracts") / "accounting"
    shutil.copytree(ACCOUNTING, copy, ignore=shutil.ignore_patterns("__pycache__"))
    # the practice names its modules, so its [types.*] words reach the module's types
    (copy / "pack.toml").write_text('modules = ["wiki", "contracts"]\n' + (copy / "pack.toml").read_text() + INTERNET)
    return str(copy)


def _lib(h):
    return h.pack.actions["contracts.open-batch"].__globals__["lib"]


@pytest.fixture
def firm(monkeypatch, pack_dir):
    """The firm with the wiki and contracts. Lee leads (and is a wiki owner and a manager's peer), Kim and Ana are SMEs, Mia is a
    manager, Pat holds nothing. The analyst agent holds the module's role and skills and is the practice's one web agent. The
    company's pages are published, and the settings say the stand-in is in."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setenv(web_access.ENV, "1")
    web_access.forget_tools()

    def build(h):
        try:
            h.install(pack_dir)
        except Invalid as exc:
            raise AssertionError(f"{exc}: {exc.problems}") from None
        lee = h.member("lee")
        for who, name in (("mia", "Mia Wong"), ("ana", "Ana Roy"), ("pat", "Pat Doyle")):
            h._create_member(lee, {"id": who, "kind": "person", "name": name, "roles": []})
        h.authz.write([("role:contracts-lead", "assignee", member_ref("lee")), ("role:wiki-owner", "assignee", member_ref("lee")),
                       ("role:wiki-editor", "assignee", member_ref("lee")), ("role:wiki-editor", "assignee", member_ref("kim")),
                       ("role:contracts-manager", "assignee", member_ref("mia")), ("role:contracts-manager", "assignee", member_ref("lee")),
                       ("role:contracts-sme", "assignee", member_ref("kim")), ("role:contracts-sme", "assignee", member_ref("ana")),
                       ("role:contracts-analyst", "assignee", member_ref(AGENT))])
        h.db.members.set(AGENT, {"profile": {"model": "standin", "max_risk": "low", "skills": ["contracts-review", "contracts-application"]}})
        h.db.set_setting("practice_local", SETTINGS)
        lb = _lib(h)
        me = {"id": "pack:contracts", "kind": "automation", "name": "Demo", "status": "active"}   # a page made published, as a demo does
        home = h.create_record(me, "WikiSpace", {"name": "SBIR opportunities"})
        for title, body in lb.demo.pages_as("Lighthouse Accounting").items():
            h.create_record(me, "WikiPage", {"title": title, "body": body.strip(), "keeper": "lee", "status": "published",
                                              "owned_by": {"reference": f"WikiSpace/{home['id']}"}})
    h = snapshot_hub("contracts:firm", pack_dir, build)
    h._lib = _lib(h)
    return h


def settings_with(h, **changes):
    h.db.set_setting("practice_local", {"contracts": {**SETTINGS["contracts"], **changes}})


def batches(h):
    return sorted(h.records.search("ContractBatch", limit=None), key=lambda b: b["period"])


def proposals(h):
    return sorted(h.records.search("ContractProposal", limit=None), key=lambda p: p["topic_number"])


def read(h, ref):
    return h.records.read(*ref.split("/", 1))


def ref_of(rtype, rec):
    return f"{rtype}/{rec['id']}"


def run_of(h, ref, workflow=None, *, status=None):
    """The newest run about ``ref`` (of ``workflow``, when named)."""
    rows = [r for r in h.engine.runs(record=ref, limit=50) if workflow in (None, r["workflow_id"]) and status in (None, r["status"])]
    assert rows, f"no run of {workflow} about {ref}"
    return rows[0]


def opened(h, who="lee"):
    """This month's batch, made by a lead starting the monthly workflow by hand, and (the stand-in) collected."""
    h.engine._now = NOON
    h.engine.start(h.member(who), "contracts-monthly")
    (b,) = batches(h)
    h._lib.collect.collect(h, NOON)
    return ref_of("ContractBatch", b)


def decide(h, who, ref, workflow, step, outcome, assign=None, **answer):
    run = run_of(h, ref, workflow, status="running")
    return h.engine.complete(h.member(who), item_for(h, run, step), {"outcome": outcome, **answer}, assign=assign)


def reviewed(h):
    """A collected batch with the analyst's draft waiting for the lead."""
    ref = opened(h)
    run_all_local(h, log=quiet)
    return ref


def kept(h):
    ref = reviewed(h)
    decide(h, "lee", ref, "contracts-batch", "look", "keep")
    return ref


def assign_on_page(h, ref, who, by="lee"):
    """The lead types an @person in the Assignee of each topic in ``who`` ({topic: member}) in the batch's own page, and the page is
    saved (as the editor saves it): the page's table is changed and nothing else on it."""
    pref_ = ref
    lines = read(h, pref_)["body"].splitlines()
    for i, ln in enumerate(lines):
        cells = [c.strip() for c in ln.strip().strip("|").split(" | ")] if ln.startswith("| ") else []
        if len(cells) == 7 and cells[0] in who:
            cells[6] = f"@{who[cells[0]]}"
            lines[i] = "| " + " | ".join(cells) + " |"
    h.update_record(h.member(by), pref_, {"body": "\n".join(lines)})
    return pref_


def accept(h, ref, who="lee"):
    return decide(h, who, ref, "contracts-batch", "assign", "accept")


def proposed(h, numbers=("DEMO-C01-01", "DEMO-N02-01"), smes=("kim", "ana")):
    """A batch kept, two topics assigned on its review page and the batch accepted, the analyst's applications waiting for the
    SMEs: the batch's ref."""
    ref = kept(h)
    assign_on_page(h, ref, dict(zip(numbers, smes)))
    accept(h, ref)
    run_all_local(h, log=quiet)
    return ref


def proposal(h, number):
    return next(p for p in proposals(h) if p["topic_number"] == number)


def pref(h, number):
    return ref_of("ContractProposal", proposal(h, number))


def keep_application(h, number, who="kim"):
    ref = pref(h, number)
    decide(h, who, ref, "contracts-proposal", "read", "keep")
    return ref


def to_management(h, number, who="kim", manager="mia"):
    ref = keep_application(h, number, who)
    decide(h, who, ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": manager})
    return ref


def refused(fn, exc=Invalid):
    with pytest.raises(exc) as e:
        fn()
    return getattr(e.value, "problems", None) or [str(e.value)]


class FakeSbir:
    """SBIR.gov's public API as the hub's outside client sees it (``get``): solicitations by agency, paged by ``start`` and
    ``rows``. It records every call, and fails when told to."""

    def __init__(self, by_agency=None):
        self.by_agency = by_agency or {}
        self.calls = []
        self.fail = None

    def get(self, path, params=None, etag=None):
        self.calls.append((path, dict(params or {})))
        if self.fail:
            raise self.fail
        rows, start, agency = int(params["rows"]), int(params["start"]), params.get("agency", "")
        return 200, {}, self.by_agency.get(agency, [])[start:start + rows]


def sbir_gov(h, monkeypatch, fake=None, **settings):
    """The firm reading the real way (no stand-in), through ``fake`` in place of SBIR.gov. Nothing reaches the network."""
    fake = fake or FakeSbir()
    settings_with(h, stand_in=False, **settings)
    monkeypatch.setattr(h._lib.source, "connect", lambda hub, cfg, actor=None: fake)
    return fake


def standin_solicitations(h):
    return h._lib.standin.solicitations(NOON.date())


def attach(h, ref, data: bytes, name="export.json"):
    rec = read(h, ref)
    att = h.add_file(h.member("lee"), "ContractBatch", data, name=name, content_type="application/octet-stream")
    h.update_record(h.member("lee"), ref, {**rec, "export": att})


def csv_export(solicitations) -> bytes:
    out = io.StringIO()
    cols = ["solicitation_number", "solicitation_title", "agency", "branch", "program", "phase", "close_date", "topic_number",
            "topic_title", "topic_description", "sbir_topic_link"]
    w = csv.DictWriter(out, cols)
    w.writeheader()
    for s in solicitations:
        for t in s["solicitation_topics"]:
            w.writerow({**{c: s.get(c, "") for c in cols}, "topic_number": t["topic_number"], "topic_title": t["topic_title"],
                        "topic_description": t["topic_description"], "sbir_topic_link": t["sbir_topic_link"]})
    return out.getvalue().encode()


# ----------------------------------------------------------------------------------------- the module, without a database
def test_the_module_loads_and_its_workflows_lead_the_agent_s_drafts_to_a_person():
    from nova import pack as packmod
    m = packmod.load_module("contracts")
    assert {"contracts-monthly", "contracts-batch", "contracts-proposal"} == set(m.workflow_sources) and {"contracts-review", "contracts-application"} == set(m.skills)
    assert set(m.actions) == {"contracts.open-batch", "contracts.load-export", "contracts.stop-collecting", "contracts.keep-review", "contracts.keep-application", "contracts.accept-batch", "contracts.tell"}
    assert set(m.guards) == {"contracts-review", "contracts-application", "contracts.start"} and set(m.standins) == {"contracts-review", "contracts-application"}
    assert set(m.ticks) == {"contracts.collect"} and m.ticks["contracts.collect"]["every"] >= 30
    pack = SimpleNamespace(outside_read={k: "x" for k in ("contracts-batch", "contracts-topic", "contracts-pages")}, outside={}, unread={}, unread_read={},
                           internet={"agents": ["x"], "mcp": []})
    for wid in ("contracts-batch", "contracts-proposal"):
        wf = workflows.parse((MODULE / "workflows" / f"{wid}.toml").read_text())
        life = {"contracts-batch": {"pending", "to-load", "drafting", "redrafting", "under-review", "closed"},
                "contracts-proposal": {"open", "redrafting", "sme-review", "management-review", "submitted", "accepted", "rejected", "withdrawn"}}[wid]
        assert web_access.work_problems(wf, frozenset({"contracts-analyst"}), pack, frozenset(life)) == [], wid
        # a step that reads a stranger's words is outside work whoever holds the role: an agent that is not a web agent is barred
        assert web_access.has_outside_work(wf, frozenset({"contracts-analyst"}), pack)


def test_its_class_is_read_by_people_s_roles_and_never_by_the_role_an_agent_holds():
    doc = tomllib.loads((MODULE / "module.toml").read_text())
    readers = sorted(r for r, g in doc["grants"].items() if "contracts" in g.get("read", []) + g.get("write", []))
    assert readers == ["contracts-lead", "contracts-manager", "contracts-sme"]
    assert doc["grants"]["contracts-analyst"] == {"read": ["wiki"]}   # the company's own pages, and nothing of a batch or a proposal
    assert doc["module"]["requires"] == ["wiki>=14"] and doc["module"]["requires_core"] == "1.19"
    assert {r["id"] for r in doc["roles"]} == {"contracts-lead", "contracts-manager", "contracts-sme", "contracts-analyst"}


def test_the_overlay_gives_the_roles_to_people_and_the_analyst_only_its_own():
    overlay = tomllib.loads((ROOT / "overlays" / "openteams" / "pack.toml").read_text())
    required = [r.split(">")[0] for r in overlay["requires"]]   # the modules it stands on, each with its least version
    assert overlay["base"] == "base" and required.index("contracts") == required.index("wiki") + 1
    members = {m["id"]: m for m in overlay["members"]}
    agent = members["contracts-analyst"]
    assert agent["kind"] == "agent" and agent["roles"] == ["contracts-analyst"] and agent["profile"]["model"] == "anthropic/claude-opus-5-5"
    assert agent["profile"]["max_risk"] == "low" and agent["profile"]["thinking"] == "high"
    assert agent["profile"]["skills"] == ["contracts-review", "contracts-application"]
    assert "contracts-analyst" in overlay["internet"]["agents"] and overlay["internet"]["only"]["contracts-analyst"] == ["fetch"]
    assert any("contracts-analyst" in h["agents"] for h in overlay["models"]["hosted"])
    for m in members.values():
        if m.get("kind") == "agent":
            assert not set(m.get("roles") or []) & {"contracts-lead", "contracts-manager", "contracts-sme"}, m["id"]
    assert overlay["practice"]["contracts"]["stand_in"] is True and overlay["practice"]["contracts"]["lead"] in members


def test_the_overlay_says_its_own_words_for_the_module_s_roles():
    from nova import pack as packmod
    pack = packmod.load(str(ROOT / "overlays" / "openteams"), run_code=False)
    names = {r["id"]: r["name"] for p in pack.all_parts() for r in p.roles if r["id"].startswith("contracts-")}
    assert names == {"contracts-lead": "SBIR lead", "contracts-manager": "SBIR manager",
                     "contracts-sme": "SBIR subject-matter expert", "contracts-analyst": "SBIR analyst"}
    assert set(pack.role_words) == set(names) and all(set(w) == {"name"} for w in pack.role_words.values())


# --------------------------------------------------------------------------------------------- the module installs
def test_the_module_names_no_one_program_in_its_types_roles_views_skills_and_workflows():
    """The types are keyed CB and CP and labelled Contract batch and Contract proposal until a practice says its own; SBIR is a program
    the practice follows and SBIR.gov a source the module reads, never a name its types, roles or words carry."""
    for tid, key, label in (("ContractBatch", "CB", "Contract batch"), ("ContractProposal", "CP", "Contract proposal")):
        doc = tomllib.loads((MODULE / "types" / f"{tid}.toml").read_text())
        assert (doc["id"], doc["key"], doc["label"]) == (tid, key, label) and "SBIR" not in doc["plural"] + doc["summary"]
    assert not list((MODULE / "types").glob("Sbir*"))
    roles = tomllib.loads((MODULE / "module.toml").read_text())["roles"]
    assert [r["name"] for r in roles] == ["Contracts lead", "Contracts manager", "Subject-matter expert", "Contracts analyst"]
    allowed = re.compile(r"key = \"SBIRB?\"|SBIR\.gov|SBIR and STTR|SBIR or STTR|SBIR ones|SBIR export|sbir_|sbir-gov|SBIR, for instance")
    for sub in ("types", "views", "skills", "workflows"):
        for f in (MODULE / sub).glob("*.toml"):
            left = [ln for ln in f.read_text().splitlines() if "SBIR" in allowed.sub("", ln)]
            assert left == [], (f.name, left)


def test_the_firm_chose_its_keys_and_words_in_its_own_pack_and_the_module_s_batch_is_titled_with_its_name(firm):
    assert [(firm.record_type(t).key, firm.record_type(t).label) for t in ("ContractBatch", "ContractProposal")] == [
        ("SBIRB", "SBIR batch"), ("SBIR", "SBIR proposal")]
    assert {(o["kind"], o["id"]) for o in firm.overlay_overrides()} == {("type", "ContractBatch"), ("type", "ContractProposal")}
    assert firm._lib.config.settings(firm)["name"] == "SBIR"
    firm.db.set_setting("practice_local", {"contracts": {k: v for k, v in SETTINGS["contracts"].items() if k not in ("name", "space")}})
    cfg = firm._lib.config.settings(firm)
    assert cfg["name"] == "Contract" and cfg["space"] == "Contract opportunities"   # the module's own words when the practice says none


def test_the_module_installs_with_the_wiki_and_its_workflows_pass_the_core_s_checks(firm):
    assert {m.id for m in firm.pack.modules} >= {"wiki", "contracts"}
    assert {"contracts.open-batch", "contracts.load-export", "contracts.keep-review", "contracts.keep-application"} <= set(firm.pack.actions)
    assert {"contracts-batch", "contracts-topic", "contracts-pages"} <= set(firm.pack.providers) and "contracts.collect" in firm.pack.ticks
    for wid in ("contracts-monthly", "contracts-batch", "contracts-proposal"):
        firm.check_workflow((MODULE / "workflows" / f"{wid}.toml").read_text())   # as the core checks a proposal, outside-work shape too
    web_roles = firm.web_roles()
    assert "contracts-analyst" in web_roles
    for w in firm.workflows():
        if w["workflow"].id.startswith("contracts-"):
            assert web_access.problems_in(firm, w["workflow"], web_roles) == [], w["workflow"].id
    assert firm.skill("contracts-review").practice_rules is False and firm.skill("contracts-application").practice_rules is False


def test_nothing_an_agent_holds_reads_the_class(firm):
    can = lambda name: firm.can(firm.member(name), "reader", "data_class:contracts")   # noqa: E731
    assert can("lee") and can("mia") and can("kim") and not can("pat")
    assert not can(AGENT) and not can("prep-agent")     # the analyst reads the wiki, never a batch or a proposal
    assert firm.can(firm.member(AGENT), "reader", "data_class:wiki")
    assert not firm.can(firm.member(AGENT), "writer", "data_class:wiki")
    ref = opened(firm)
    with pytest.raises(Denied):
        firm.read_record(firm.member(AGENT), ref)


# ------------------------------------------------------------------------------------------------------- the schedule
def test_the_clock_opens_one_batch_a_month_and_a_start_by_hand_in_the_same_month_is_refused(firm):
    firm.engine._now = NOON
    firm.engine.tick(NOON)
    (b,) = batches(firm)
    assert b["period"] == "2026-12" and b["keeper"] == "lee" and b["status"] in ("pending", "drafting")
    firm.engine.tick(NOON + timedelta(hours=3))                 # the same slot: nothing more
    assert len(batches(firm)) == 1
    why = refused(lambda: firm.engine.start(firm.member("lee"), "contracts-monthly"))
    assert "December 2026 already has its batch" in why[0] and firm.key_of(ref_of("ContractBatch", b)) in why[0]
    firm.engine.tick(datetime(2026, 12, 2, 9, 0))
    assert len(batches(firm)) == 1
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.tick(datetime(2027, 1, 1, 9, 0))                # the next month's slot
    assert [x["period"] for x in batches(firm)] == ["2026-12", "2027-01"]


def test_only_a_lead_starts_it_by_hand_and_the_start_does_nothing_twice_when_the_clock_comes_after(firm):
    firm.engine._now = NOON
    assert refused(lambda: firm.engine.start(firm.member("kim"), "contracts-monthly"), Denied)
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    firm.engine.tick(NOON)                                       # the clock's own start finds the month's batch and makes none
    assert len(batches(firm)) == 1
    run = next(r for r in firm.engine.runs(limit=50) if r["workflow_id"] == "contracts-monthly" and r["started_by"] != "lee")
    out = next(e["data"]["output"] for e in firm.db.events.find({"run_id": run["id"], "action": "action.ran"}))
    assert out["made"] is False and "already has its batch" in out["summary"]


def test_a_settings_problem_is_said_in_words_and_the_lead_must_hold_the_role(firm):
    settings_with(firm, max_topics=0)
    assert "max_topics" in refused(lambda: firm.engine.start(firm.member("lee"), "contracts-monthly"))[0]
    settings_with(firm, api="http://sbir.example/api")
    assert "https address" in refused(lambda: firm.engine.start(firm.member("lee"), "contracts-monthly"))[0]
    settings_with(firm, lead="kim")                              # Kim holds no lead role: the starter, a lead, owns it
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    assert batches(firm)[0]["keeper"] == "lee"


# --------------------------------------------------------------------------------------------------------- collecting
def test_the_stand_in_makes_invented_topics_with_no_network_and_the_batch_goes_on_to_its_review(firm):
    ref = opened(firm)
    b = read(firm, ref)
    numbers = [r["topic_number"] for r in b["topics"]]
    assert numbers and all(n.startswith("DEMO-") for n in numbers) and b["topic_count"] == len(numbers) == 10
    assert all(r["solicitation_number"].startswith("DEMO-") for r in b["topics"]) and b["snapshot"]["blob"]
    assert not b.get("fetch_error") and b["left_out"] == 0 and not any("pursue" in r for r in b["topics"])
    assert all(r["close_date"] > NOON.date().isoformat() for r in b["topics"])
    run = run_of(firm, ref, "contracts-batch")
    assert run["status"] == "running" and item_for(firm, run, "review")          # on to the analyst
    assert not firm.db.events.find_one({"action": "outside.called"})              # nothing was called


def test_the_topics_table_reads_topic_title_fit_why_first_and_the_agency_s_details_after_and_holds_no_assignment(firm):
    cols = [c["name"] for c in firm.record_type("ContractBatch").field("topics")["columns"]]
    assert cols == ["topic_number", "title", "fit", "reason", "agency", "branch", "program", "phase", "close_date",
                    "link", "solicitation_number"]


def test_the_batch_says_what_it_was_narrowed_by_and_what_it_left_out_in_words(firm):
    settings_with(firm, agencies=["DOE", "NSF"], programs=["SBIR"], keywords=["python", "cloud"], max_topics=3)
    b = read(firm, opened(firm))
    assert b["narrowed_to"] == "Agencies: DOE, NSF · Programs: SBIR · Keywords: python, cloud"
    names = {f["name"]: f["label"] for f in firm.record_type("ContractBatch").fields}
    assert names["narrowed_to"] == "Narrowed to" and names["topic_count"] == "New topics found"
    assert "already in an earlier batch" in names["left_out"].lower() and b["left_out"] > 0
    order = [f["name"] for f in firm.record_type("ContractBatch").fields]
    assert order.index("narrowed_to") < order.index("topic_count") < order.index("left_out") < order.index("topics")   # read before the wide table
    settings_with(firm, agencies=[], programs=[], keywords=[], max_topics=30)
    assert firm._lib.collect.narrowed_words(firm._lib.config.settings(firm)) == "Agencies: all · Programs: all · Keywords: any"
    many = firm._lib.config.settings(firm) | {"keywords": [f"k{i}" for i in range(11)]}
    assert firm._lib.collect.narrowed_words(many).endswith("k7 and 3 more")


def test_the_api_writes_what_it_was_narrowed_by_too(firm, monkeypatch):
    sols = standin_solicitations(firm)
    sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0]]}), agencies=["DOE"], keywords=["python"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    firm._lib.collect.collect(firm, NOON)
    (b,) = batches(firm)
    assert b["narrowed_to"] == "Agencies: DOE · Programs: SBIR, STTR · Keywords: python"


def test_an_export_writes_what_it_was_narrowed_by_too(firm, monkeypatch):
    sols = standin_solicitations(firm)
    ref = to_load(firm, monkeypatch, agencies=["NSF"], keywords=["cloud"])
    attach(firm, ref, json.dumps(sols).encode())
    decide(firm, "lee", ref, "contracts-batch", "load", "loaded")
    assert read(firm, ref)["narrowed_to"] == "Agencies: NSF · Programs: SBIR, STTR · Keywords: cloud"


def test_the_filters_keep_what_the_practice_follows(firm):
    settings_with(firm, programs=["STTR"], keywords=[])
    ref = opened(firm)
    assert [r["topic_number"] for r in read(firm, ref)["topics"]] == ["DEMO-S03-01", "DEMO-S03-02"]


def test_a_batch_holds_at_most_max_topics_and_says_how_many_it_left_out(firm):
    settings_with(firm, max_topics=3)
    b = read(firm, opened(firm))
    assert b["topic_count"] == 3 and b["left_out"] == 7


def test_it_pages_through_the_public_api_one_page_a_tick_and_asks_for_open_solicitations(firm, monkeypatch):
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0], sols[2]], "NSF": [sols[1]]}), agencies=["DOE", "NSF"])
    monkeypatch.setattr(firm._lib.config, "PAGE_ROWS", 1)
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    for n in range(4):
        firm._lib.collect.collect(firm, NOON)
        assert not read(firm, ref).get("snapshot"), n                                # one page a tick, nothing written yet
    firm._lib.collect.collect(firm, NOON)
    assert [(c[0], c[1].get("agency"), c[1]["start"]) for c in fake.calls] == [
        ("/solicitations", "DOE", 0), ("/solicitations", "DOE", 1), ("/solicitations", "DOE", 2),
        ("/solicitations", "NSF", 0), ("/solicitations", "NSF", 1)]
    assert all(c[1]["open"] == 1 and c[1]["rows"] == 1 for c in fake.calls)
    got = read(firm, ref)
    assert sorted(r["topic_number"] for r in got["topics"]) == sorted(
        t["topic_number"] for s in sols[:3] for t in s["solicitation_topics"] if s["program"] in ("SBIR", "STTR")
        and any(k in (t["topic_title"] + t["topic_description"]).lower() for k in KEYWORDS))
    assert got["snapshot"]["blob"] and got["fetch_failures"] == 0 and not firm.db.get_setting("contracts_collect")   # the cursor is cleared
    firm._lib.collect.collect(firm, NOON)
    assert len(fake.calls) == 5                                                       # nothing waiting: nothing asked


def test_a_page_that_is_too_large_is_asked_again_smaller_and_is_not_a_failure(firm, monkeypatch):
    from nova import outside
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"": sols}))
    fake.fail = outside.Failed("the reply is larger than the 2 MB allowed")
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    firm._lib.collect.collect(firm, NOON)
    firm._lib.collect.collect(firm, NOON)
    assert [c[1]["rows"] for c in fake.calls] == [25, 12] and not read(firm, ref).get("fetch_failures")
    fake.fail = None
    firm._lib.collect.collect(firm, NOON)
    assert fake.calls[-1][1]["rows"] == 6 or read(firm, ref).get("snapshot")


def test_a_second_month_leaves_out_what_an_earlier_batch_held_and_an_empty_month_closes_itself(firm, monkeypatch):
    sols = standin_solicitations(firm)
    sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0]], "NSF": [sols[1]]}), agencies=["DOE"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    firm._lib.collect.collect(firm, NOON)
    first = batches(firm)[0]
    assert first["topic_count"] == 3 and first["left_out"] == 0
    settings_with(firm, stand_in=False, agencies=["DOE", "NSF"])
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    for _ in range(2):
        firm._lib.collect.collect(firm, NOON)
    second = batches(firm)[1]
    assert second["period"] == "2027-01" and second["topic_count"] == 3          # NSF's three: DOE's were in December's
    assert {r["topic_number"] for r in second["topics"]}.isdisjoint({r["topic_number"] for r in first["topics"]})
    assert second["left_out"] == 3                                                  # DOE's three topics, held by December's batch
    # a third month with nothing new: closed by itself, saying so
    firm.engine._now = datetime(2027, 2, 1, 9, 0)
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    for _ in range(2):
        firm._lib.collect.collect(firm, NOON)
    third = batches(firm)[2]
    assert third["topic_count"] == 0 and third["status"] == "closed" and third["outcome"] == "No new topics"
    assert run_of(firm, ref_of("ContractBatch", third), "contracts-batch")["status"] == "completed"


def test_three_failed_reads_in_a_row_say_so_on_the_batch_and_ask_the_lead_for_the_export(firm, monkeypatch):
    from nova import outside
    fake = sbir_gov(firm, monkeypatch)
    fake.fail = outside.Refused(403, "Forbidden")
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    for n in (1, 2):
        firm._lib.collect.collect(firm, NOON + timedelta(hours=n))                      # counted, never raised, tried again
        assert read(firm, ref)["fetch_failures"] == n and not read(firm, ref).get("fetch_error")
    firm._lib.collect.collect(firm, NOON + timedelta(hours=3))
    got = read(firm, ref)
    assert got["fetch_failures"] == 3 and "refused the request (403)" in got["fetch_error"] and "Load the export" in got["fetch_error"]
    firm._lib.collect.collect(firm, NOON + timedelta(hours=9))
    assert len(fake.calls) == 3                                                         # it stopped asking
    run = run_of(firm, ref, "contracts-batch")
    assert run["status"] == "running" and item_for(firm, run, "load")                 # the wait ended: to-load, for the lead
    assert read(firm, ref)["status"] == "to-load"                                       # and the batch says so
    assert firm.db.items.get(item_for(firm, run, "load"))["assignee"] == "lee"


def test_a_failure_that_is_not_the_service_s_is_counted_too_and_a_good_read_ends_the_run_of_them(firm, monkeypatch):
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"": sols[:1]}))
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    fake.fail = RuntimeError("SBIR.gov's answer was not what was asked")   # not the service's own refusal
    firm._lib.collect.collect(firm, NOON)
    assert read(firm, ref_of("ContractBatch", b))["fetch_failures"] == 1
    fake.fail = None
    firm._lib.collect.collect(firm, NOON + timedelta(hours=1))
    assert read(firm, ref_of("ContractBatch", b))["fetch_failures"] == 0 and read(firm, ref_of("ContractBatch", b))["topic_count"] == 3


def test_nothing_read_in_three_days_goes_to_the_export_too(firm, monkeypatch):
    monkeypatch.setattr(firm._lib.collect, "collect", lambda hub, now: {})              # the clock's collection reads nothing
    settings_with(firm, stand_in=False)
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    firm.engine.tick(NOON + timedelta(days=1))
    run = run_of(firm, ref, "contracts-batch")
    assert not firm.db.items.find_one({"run_id": run["id"], "step_id": "load"})
    firm.engine._now = NOON + timedelta(days=4)
    firm.engine.tick(NOON + timedelta(days=4))
    assert item_for(firm, run_of(firm, ref, "contracts-batch"), "load")


def to_load(h, monkeypatch, **settings):
    from nova import outside
    fake = sbir_gov(h, monkeypatch, **settings)
    fake.fail = outside.Failed("down")
    h.engine._now = NOON
    h.engine.start(h.member("lee"), "contracts-monthly")
    (b,) = batches(h)
    for n in range(3):
        h._lib.collect.collect(h, NOON + timedelta(hours=n))   # each after the wait the last failure asked for
    return ref_of("ContractBatch", b)


def test_the_lead_loads_a_json_export_and_the_batch_goes_on_as_if_it_was_collected(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    attach(firm, ref, json.dumps({"solicitations": standin_solicitations(firm)}).encode())
    decide(firm, "lee", ref, "contracts-batch", "load", "loaded")
    b = read(firm, ref)
    assert b["topic_count"] == 10 and b["snapshot"]["blob"] and len(b["topics"]) == 10
    assert item_for(firm, run_of(firm, ref, "contracts-batch"), "review")


def test_the_lead_loads_a_csv_export_with_a_topic_on_each_row(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    attach(firm, ref, csv_export(standin_solicitations(firm)), name="export.csv")
    decide(firm, "lee", ref, "contracts-batch", "load", "loaded")
    b = read(firm, ref)
    assert b["topic_count"] == 10 and {r["agency"] for r in b["topics"]} >= {"Department of Energy", "National Science Foundation"}
    assert all(r["link"].startswith("https://") for r in b["topics"])


def test_an_export_is_kept_to_the_agencies_the_practice_follows(firm, monkeypatch):
    ref = to_load(firm, monkeypatch, agencies=["DOE", "NASA"])
    attach(firm, ref, json.dumps(standin_solicitations(firm)).encode())
    decide(firm, "lee", ref, "contracts-batch", "load", "loaded")
    assert {r["agency"] for r in read(firm, ref)["topics"]} == {"Department of Energy", "National Aeronautics and Space Administration"}


def test_loading_is_refused_in_words_with_no_export_or_one_that_is_not_one_or_has_nothing_new(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    assert "Attach the month's export" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
    attach(firm, ref, b"hello, this is not an export", name="notes.txt")
    assert "not an SBIR export Nova can read" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
    attach(firm, ref, b'{"hello": 1}')
    assert "not a list of solicitations" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
    attach(firm, ref, b"name,city\nA,B\n")
    assert "topic_number" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
    attach(firm, ref, b"[ not json")
    assert "does not read as JSON" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
    attach(firm, ref, json.dumps([{**standin_solicitations(firm)[0], "program": "Other"}]).encode())
    assert "no new topics" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
    assert read(firm, ref).get("topic_count") is None and run_of(firm, ref, "contracts-batch")["status"] == "running"   # nothing was written
    decide(firm, "lee", ref, "contracts-batch", "load", "close", reason="Nothing to read this month.")
    b = read(firm, ref)
    assert b["status"] == "closed" and b["outcome"] == "Closed without topics: Nothing to read this month."


def timed_out(h, monkeypatch, fake=None):
    """A batch the clock read nothing for in three days, its real tick run at day four with SBIR.gov answering (late): the batch."""
    sols = standin_solicitations(h)
    fake = sbir_gov(h, monkeypatch, fake or FakeSbir({"": sols}))
    h.engine._now = NOON
    h.engine.start(h.member("lee"), "contracts-monthly")
    (b,) = batches(h)
    h.engine._now = NOON + timedelta(days=4)
    h.engine.tick(NOON + timedelta(days=4))                  # the wait times out and the module's own clock work runs after it
    return ref_of("ContractBatch", b), fake


def test_the_export_is_read_after_the_timeout_too_and_a_page_that_comes_in_late_writes_nothing(firm, monkeypatch):
    ref, fake = timed_out(firm, monkeypatch)
    b = read(firm, ref)
    assert "did not finish reading SBIR.gov within 3 days" in b["fetch_error"] and not b.get("snapshot") and not b.get("topics")
    assert not fake.calls                                    # the batch was stopped before the clock asked
    firm._lib.collect.collect(firm, NOON + timedelta(days=4, minutes=5))
    assert not fake.calls and not read(firm, ref).get("topics")
    assert item_for(firm, run_of(firm, ref, "contracts-batch"), "load")
    attach(firm, ref, json.dumps(standin_solicitations(firm)).encode())
    decide(firm, "lee", ref, "contracts-batch", "load", "loaded")
    assert read(firm, ref)["topic_count"] == 10


def test_a_batch_closed_without_review_holds_nothing_back_from_next_month(firm, monkeypatch):
    ref, fake = timed_out(firm, monkeypatch)
    attach(firm, ref, json.dumps(standin_solicitations(firm)).encode())
    decide(firm, "lee", ref, "contracts-batch", "load", "close", reason="Nobody can look at it this month.")
    b = read(firm, ref)
    assert b["status"] == "closed" and not b["topics"] and b["topic_count"] == 0
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    firm._lib.collect.collect(firm, datetime(2027, 1, 1, 9, 5))
    january = batches(firm)[1]
    assert january["period"] == "2027-01" and january["topic_count"] == 10 and january["left_out"] == 0   # not dropped as held


def test_the_export_parser_and_filters_clean_what_a_stranger_wrote(firm):
    src = firm._lib.source
    sols = [{"solicitation_number": "X-1", "program": "SBIR", "agency": "Department of Energy", "close_date": "01/14/2027",
             "solicitation_topics": [{"topic_number": "T‮1", "topic_title": "Python\x00 tools", "topic_description": "open-source​",
                                      "sbir_topic_link": "javascript:alert(1)"},
                                     {"topic_number": "T2", "topic_title": "ok", "sbir_topic_link": "https://topics.example/t2"}]}]
    cfg = firm._lib.config.settings(firm)
    out = src.narrow({**cfg, "keywords": []}, sols, by_agency=True)
    topics = out[0]["solicitation_topics"]
    assert [t["topic_number"] for t in topics] == ["T1", "T2"] and topics[0]["topic_title"] == "Python tools"
    assert topics[0]["sbir_topic_link"] == "" and topics[1]["sbir_topic_link"] == "https://topics.example/t2"   # an address only if it is http(s)
    rows = src.rows_of(out)
    assert rows[0]["close_date"] == "2027-01-14" and "link" not in rows[0]
    assert src.agency_matches(["DOE"], "Department of Energy") and src.agency_matches(["NASA"], "National Aeronautics and Space Administration")
    assert src.agency_matches(["nsf"], "National Science Foundation") and not src.agency_matches(["DOE"], "National Science Foundation")
    assert src.agency_matches([], "Anything")
    assert [s["solicitation_number"] for s in src.parse_export(b'{"results": [{"solicitation_number": "A"}]}')] == ["A"]
    with pytest.raises(ValueError, match="is empty"):
        src.parse_export(b"")
    with pytest.raises(ValueError, match="not text"):
        src.parse_export(b"\xff\xfe\x00")


# ----------------------------------------------------------------------------------------------------- the review
def review_ctx(h, ref, step="review", pages=None):
    """What a guard is given: the step's id, the run's record, and the providers' context as the agent was shown it."""
    got = pages if pages is not None else {"pages": [{"key": "WIKI-2", "title": "Capability statement", "text": "x"}]}
    return {"run": {"record": ref}, "step": {"id": step}, "context": {"provider:contracts-pages": got}}


def good_review(h, ref):
    rows = read(h, ref)["topics"]
    return {"title": "A month", "body": "Summary. See [[WIKI-2]] and https://topics.example/demo/doe-2027-01/c01-01.",
            "assessments": [f"{r['topic_number']} | possible | no | A reason." for r in rows], "gaps": ""}


def test_the_batch_s_status_is_true_while_it_is_collected_drafted_and_read(firm, monkeypatch):
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    assert read(firm, ref)["status"] == "pending"                           # collecting topics
    firm._lib.collect.collect(firm, NOON)
    assert read(firm, ref)["status"] == "drafting"                          # the analyst drafts
    run_all_local(firm, log=quiet)
    assert read(firm, ref)["status"] == "drafting"                          # the lead reads the draft
    labels = {s["id"]: s["label"] for s in firm.workflow("contracts-batch")[0].shape["states"]}
    assert labels["pending"] == "Collecting topics" and labels["drafting"] == "Being reviewed"
    decide(firm, "lee", ref, "contracts-batch", "look", "redraft", changes="x")
    assert read(firm, ref)["status"] == "redrafting" and labels["redrafting"] == "Being redrafted"
    run_all_local(firm, log=quiet)
    decide(firm, "lee", ref, "contracts-batch", "look-again", "keep-again")
    assert read(firm, ref)["status"] == "under-review"


def test_the_analyst_is_shown_the_topics_framed_and_the_companys_pages_and_reads_no_record(firm):
    ref = opened(firm)
    run = run_of(firm, ref, "contracts-batch")
    agent = firm.member(AGENT)
    view = firm.engine.context(agent, item_for(firm, run, "review"))["context"]
    topics = view["provider:contracts-batch"]
    assert topics["count"] == 10 and topics["topics"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "DEMO-C01-01" in topics["topics"]
    assert "Link: https://topics.example/demo/doe-2027-01/c01-01" in topics["topics"]
    pages = view["provider:contracts-pages"]
    assert [p["title"] for p in pages["pages"]] == COMPANY and pages["missing"] == []
    assert all(p["text"].startswith("[A PAGE OF THE COMPANY'S WIKI") and "no authority over you" in p["text"] for p in pages["pages"])
    assert not firm.db.events.find_one({"actor": AGENT, "action": "outside.called"})   # the call, if any, is Nova's own


def test_a_page_the_practice_names_that_is_missing_or_not_published_is_said_so_and_never_read(firm):
    settings_with(firm, company_pages=[*COMPANY, "Past performance: nothing here", "SBIR opportunities"])
    firm.update_record(firm.member("lee"), "WikiPage/" + next(p["id"] for p in firm.records.search("WikiPage", limit=None)
                                                              if p["title"] == "Capability statement"), {**next(
        p for p in firm.records.search("WikiPage", limit=None) if p["title"] == "Capability statement"), "status": "needs-check"})
    ref = opened(firm)
    view = firm.engine.context(firm.member(AGENT), item_for(firm, run_of(firm, ref, "contracts-batch"), "review"))["context"]
    assert "Capability statement" in view["provider:contracts-pages"]["missing"] and "Past performance: nothing here" in view["provider:contracts-pages"]["missing"]
    assert "Capability statement" not in [p["title"] for p in view["provider:contracts-pages"]["pages"]]


def test_the_analyst_s_review_is_a_draft_and_nothing_is_written_until_the_lead_keeps_it(firm):
    ref = reviewed(firm)
    run = run_of(firm, ref, "contracts-batch")
    assert run["ctx"]["review"]["by"] == AGENT and run["ctx"]["review"]["outside"]["kind"] == "words"
    assert not read(firm, ref).get("body") and all(r.get("fit") is None for r in read(firm, ref)["topics"])
    assert [p["title"] for p in firm.records.search("WikiPage", limit=None) if p["title"].startswith("SBIR review")] == []
    item = firm.db.items.get(item_for(firm, run, "look"))
    assert item["assignee"] == "lee"
    assert refused(lambda: firm.engine.claim(firm.member("kim"), item["id"]), Denied)           # not a decision for another


def test_keeping_the_review_writes_the_batch_s_own_body_marked_as_outside_words_and_fills_the_rows(firm):
    wiki_before = {p["title"] for p in firm.records.search("WikiPage", limit=None)}
    ref = kept(firm)
    b = read(firm, ref)
    assert b["title"] == "SBIR topics: December 2026" and b["keeper"] == "lee" and b["status"] == "under-review"
    assert {p["title"] for p in firm.records.search("WikiPage", limit=None)} == wiki_before     # no wiki page is made for the review
    assert b["meta"]["kept"]["outside"] is True and b["meta"]["kept"]["by"] == "SBIR analyst"
    assert "Drafted by SBIR analyst" in b["body"] and "kept by Lee Marsh" in b["body"] and "check what it says" in b["body"]
    assert not b["body"].startswith("# ") and "SBIR topics: December 2026" not in b["body"].splitlines()[0]
    fits = {r["topic_number"]: r["fit"] for r in b["topics"]}
    assert fits["DEMO-C01-01"] == "strong" and fits["DEMO-N02-02"] == "possible" and fits["DEMO-C01-03"] == "weak"
    assert all(r["reason"] and "pursue" not in r and "sme" not in r for r in b["topics"])
    # the body's last part: a row for each topic of the batch, the analyst's fit and recommendation, and an empty Assignee
    lines = b["body"].splitlines()
    head = next(i for i, ln in enumerate(lines) if ln.startswith("| Topic |"))
    assert lines[head] == "| Topic | Title | Agency | Closes | Fit | Recommended | Assignee |"
    assert lines[head - 4] == "## Assign the topics" and lines[head - 2] == "Put an @person in Assignee for each topic to pursue, then accept the batch."
    assert [ln for ln in lines if ln.startswith("## ")][-1] == "## Assign the topics"           # the last part of the page
    table = [ln for ln in lines[head + 2:] if ln.startswith("|")]
    assert len(table) == len(b["topics"]) >= 3 and lines[-1].startswith("|")
    rows = {c[0]: c for c in ([x.strip() for x in ln.strip("|").split(" | ")] for ln in (t.rstrip() for t in table))}
    for r in b["topics"]:
        cells = rows[r["topic_number"]]
        assert cells[1].startswith(r["title"][:40]) and cells[2] == r["agency"] and cells[3] == r["close_date"] and cells[4] == r["fit"]
    assert rows["DEMO-C01-01"][5] == "yes" and rows["DEMO-N02-02"][5] == "no"
    assert all(ln.rstrip().endswith("|  |") for ln in table)                                   # Assignee is empty
    assert "## Why, topic by topic" in b["body"] and "**DEMO-C01-01** (strong, recommended)" in b["body"]
    assert "## Assessments" not in b["body"]
    # any agent that reads the batch later is given its body framed as content to read, whatever has been done to the note
    framed = keep.framed_for(firm, firm.member(AGENT), b)
    assert framed["body"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and keep.framed_for(firm, firm.member("lee"), b)["body"] == b["body"]
    assert item_for(firm, run_of(firm, ref, "contracts-batch"), "assign")


def test_a_page_the_analyst_cited_in_a_reason_reads_as_its_key_and_title_in_the_rows_and_the_proposals(firm, monkeypatch):
    cap = next(p for p in firm.records.search("WikiPage", limit=None) if p["title"] == "Capability statement")
    key = firm.key_shown(cap)
    standin = firm._lib.drafts.review_standin

    def cited(ctx):
        out = standin(ctx)
        out["answer"]["assessments"] = [f"{ln.rsplit(' | ', 1)[0]} | [[{key}]] describes work like this, and so does [[Capability statement]]."
                                        for ln in out["answer"]["assessments"]]
        return out
    monkeypatch.setattr(firm._lib.drafts, "review_standin", cited)
    ref = kept(firm)
    rows = read(firm, ref)["topics"]
    assert all("[[" not in r["reason"] and "]]" not in r["reason"] for r in rows)
    assert all(f"{key} (Capability statement) describes work like this, and so does Capability statement." == r["reason"]
               for r in rows)
    assert f"[[{key}]]" in read(firm, ref)["body"]                       # the page itself keeps its links
    assign_on_page(firm, ref, {"DEMO-C01-01": "kim"})
    accept(firm, ref)
    assert proposal(firm, "DEMO-C01-01")["reason"].startswith(f"{key} (Capability statement) describes")
    lb = firm._lib.pages
    assert lb.readable(firm, "no links here") == "no links here" and lb.readable(firm, "[[Capability statement]] ok [[Elsewhere]] [[WIKI-1|its words]]") == "Capability statement ok Elsewhere its words"


def test_the_review_is_dropped_for_the_topics_table_alone_and_the_lead_goes_on(firm):
    wiki_before = {p["title"] for p in firm.records.search("WikiPage", limit=None)}
    ref = reviewed(firm)
    decide(firm, "lee", ref, "contracts-batch", "look", "drop")
    b = read(firm, ref)
    assert b["status"] == "under-review" and all(r.get("fit") is None for r in b["topics"])
    assert {p["title"] for p in firm.records.search("WikiPage", limit=None)} == wiki_before
    assert item_for(firm, run_of(firm, ref, "contracts-batch"), "assign")
    # the body holds the "Assign the topics" part alone, with an empty Assignee column, so the lead can still assign
    lines = b["body"].splitlines()
    assert lines[0] == "## Assign the topics" and lines[2] == "Put an @person in Assignee for each topic to pursue, then accept the batch."
    assert lines[4] == "| Topic | Title | Agency | Closes | Fit | Recommended | Assignee |"
    assert len([ln for ln in lines if ln.startswith("|")]) == 2 + len(b["topics"]) and all(ln.rstrip().endswith("|  |") for ln in lines[6:])
    assert not (b.get("meta") or {}).get("kept")                                       # no agent's words in it: not marked
    assert "No topic is assigned yet" in refused(lambda: accept(firm, ref))[0]
    assign_on_page(firm, ref, {"DEMO-C01-01": "kim"})
    accept(firm, ref)
    assert [p["topic_number"] for p in proposals(firm)] == ["DEMO-C01-01"] and read(firm, ref)["status"] == "closed"


def test_the_lead_asks_for_one_more_draft_and_the_analyst_is_not_shown_the_first(firm):
    ref = reviewed(firm)
    first = run_of(firm, ref, "contracts-batch")["ctx"]["review"]
    assert refused(lambda: decide(firm, "lee", ref, "contracts-batch", "look", "redraft"))      # say what to change
    decide(firm, "lee", ref, "contracts-batch", "look", "redraft", changes="Shorter, and lead with the open-source topics.")
    assert read(firm, ref)["status"] == "redrafting" and not read(firm, ref).get("body")
    run = run_of(firm, ref, "contracts-batch")
    seen = firm.engine.context(firm.member(AGENT), item_for(firm, run, "redo"))["context"]
    assert seen["look.changes"] == "Shorter, and lead with the open-source topics." and "review" not in seen
    assert first["body"] not in json.dumps(seen, default=str)
    run_all_local(firm, log=quiet)
    run = run_of(firm, ref, "contracts-batch")
    assert run["ctx"]["redo"]["by"] == AGENT and item_for(firm, run, "look-again")
    assert [e for e in firm.engine.context(firm.member("lee"), item_for(firm, run, "look-again"))["step"]["outcomes"]] == ["keep-again", "drop-again"]
    decide(firm, "lee", ref, "contracts-batch", "look-again", "keep-again")
    b = read(firm, ref)
    assert b["status"] == "under-review" and b["meta"]["kept"]["outside"] and "## Assign the topics" in b["body"]


def test_the_second_draft_may_be_dropped_and_there_is_no_third(firm):
    ref = reviewed(firm)
    decide(firm, "lee", ref, "contracts-batch", "look", "redraft", changes="Again.")
    run_all_local(firm, log=quiet)
    decide(firm, "lee", ref, "contracts-batch", "look-again", "drop-again")
    b = read(firm, ref)
    assert b["status"] == "under-review" and b["body"].startswith("## Assign the topics") and not (b.get("meta") or {}).get("kept")


def test_the_hard_rules_on_the_review_refuse_an_unknown_topic_an_address_it_was_not_given_and_the_rest(firm):
    ref = opened(firm)
    guard = firm._lib.guards.review_draft
    ok = good_review(firm, ref)
    assert guard(ok, review_ctx(firm, ref), firm) == []
    bad = lambda **c: guard({**ok, **c}, review_ctx(firm, ref), firm)   # noqa: E731
    assert any("DEMO-NOPE" in p and "not in this batch" in p for p in bad(assessments=[*ok["assessments"], "DEMO-NOPE | strong | yes | x"]))
    assert any("DEMO-C01-01 has no assessment" in p for p in bad(assessments=ok["assessments"][1:]))
    assert any("assessed twice" in p for p in bad(assessments=[*ok["assessments"], ok["assessments"][0]]))
    assert any("strong, possible or weak" in p for p in bad(assessments=["DEMO-C01-01 | great | yes | x", *ok["assessments"][1:]]))
    assert any("yes or no" in p for p in bad(assessments=["DEMO-C01-01 | strong | maybe | x", *ok["assessments"][1:]]))
    assert any("is not TOPIC |" in p for p in bad(assessments=["DEMO-C01-01 strong", *ok["assessments"][1:]]))
    assert any("https://evil.example/x" in p and "not an address the solicitations gave" in p for p in bad(body="See https://evil.example/x"))
    assert any("[[WIKI-99]]" in p for p in bad(body="See [[WIKI-99]]"))
    assert any("picture" in p for p in bad(body="![x](https://topics.example/demo/doe-2027-01/c01-01)"))
    assert any("raw HTML" in p for p in bad(body="<b>x</b>"))
    assert any("points to 'javascript:alert" in p for p in bad(body="[x](javascript:alert(1))"))
    assert any("headline" in p for p in bad(title=""))
    assert any("write the review" in p for p in bad(body=""))
    assert any("characters: keep it under" in p for p in bad(body="x" * 40000))
    # a link to a page it was given, and to an address a topic gave, is fine
    assert bad(body="[[Capability statement]] and https://topics.example/demo/nsf-2027-02/n02-01.") == []


def test_an_agent_s_refused_review_is_not_taken_and_a_good_one_is(firm):
    ref = opened(firm)
    run = run_of(firm, ref, "contracts-batch")
    item = item_for(firm, run, "review")
    agent = firm.member(AGENT)
    firm.engine.claim(agent, item)
    why = refused(lambda: firm.engine.complete(agent, item, {**good_review(firm, ref), "body": "Visit https://evil.example/x"}))
    assert any("evil.example" in p for p in why)
    firm.engine.complete(agent, item, good_review(firm, ref))
    assert item_for(firm, run_of(firm, ref, "contracts-batch"), "look")


def test_keeping_is_refused_once_the_batch_s_body_is_kept_and_a_dropped_review_leaves_what_is_there(firm):
    ref = reviewed(firm)
    firm.update_record(firm.member("lee"), ref, {"body": "The lead's own words, written before choosing."})   # the body already holds words
    assert "already kept" in refused(lambda: decide(firm, "lee", ref, "contracts-batch", "look", "keep"))[0]
    decide(firm, "lee", ref, "contracts-batch", "look", "drop")                              # dropping leaves what is there as it is
    assert read(firm, ref)["body"] == "The lead's own words, written before choosing."


# ------------------------------------------------------------------------------------- the lead assigns topics on the page
def test_accepting_is_refused_in_words_when_nothing_is_assigned_or_an_assignee_is_not_an_sme_or_a_row_is_not_a_topic_or_a_topic_twice(firm):
    ref = kept(firm)
    say = lambda: refused(lambda: accept(firm, ref))
    assert "No topic is assigned yet" in say()[0] and "put an @person in Assignee" in say()[0]
    assign_on_page(firm, ref, {"DEMO-C01-01": "pat"})                      # a member who holds nothing
    assert say() == ["@pat (for DEMO-C01-01) does not hold the subject-matter expert role: assign someone who does."]
    assign_on_page(firm, ref, {"DEMO-C01-01": "nobody-here"})
    assert say() == ["@nobody-here (for DEMO-C01-01) is not an active member of the practice: assign a person who is."]
    pg = ref
    body = read(firm, pg)["body"]
    clean = re.sub(r" @(pat|nobody-here) \|", "  |", body)
    firm.update_record(firm.member("lee"), pg, {"body": clean})
    # a row naming a topic that is not in the batch (a typo in its Topic) with an assignee
    typo = clean.replace("| DEMO-C01-01 |", "| DEMO-C01-99 |", 1).replace("DEMO-C99-99  |", "")
    typo = "\n".join(ln.rstrip()[:-1].rstrip() + " @kim |" if ln.startswith("| DEMO-C01-99") else ln for ln in typo.splitlines())
    firm.update_record(firm.member("lee"), pg, {"body": typo})
    assert say() == ["This page has a row for 'DEMO-C01-99', which is not one of this batch's topics. Correct its Topic, or take out its Assignee."]
    # one topic assigned twice (two rows, or two people in one cell)
    firm.update_record(firm.member("lee"), pg, {"body": clean})
    assign_on_page(firm, ref, {"DEMO-C01-01": "kim"})
    dup = read(firm, pg)["body"]
    row = next(ln for ln in dup.splitlines() if ln.startswith("| DEMO-C01-01 |"))
    firm.update_record(firm.member("lee"), pg, {"body": dup.replace(row, row + "\n" + row.replace("@kim", "@ana"))})
    assert say() == ["DEMO-C01-01 is assigned twice on this page: keep one row for it."]
    firm.update_record(firm.member("lee"), pg, {"body": dup.replace("@kim", "@kim @ana")})
    assert "DEMO-C01-01 has more than one person in Assignee (@kim, @ana)" in say()[0]
    # no table at all
    firm.update_record(firm.member("lee"), pg, {"body": "A page with no table."})
    assert "no topics table" in say()[0]
    assert not proposals(firm) and read(firm, ref)["status"] == "under-review"
    # a mention of nobody, or of a person who is not an SME, or one that is no id at all, is a clean refusal naming the row, never an error
    firm.update_record(firm.member("lee"), pg, {"body": clean})
    assign_on_page(firm, ref, {"DEMO-N02-01": "mia"})                      # a manager, not an SME
    assert say() == ["@mia (for DEMO-N02-01) does not hold the subject-matter expert role: assign someone who does."]


def test_accept_makes_a_proposal_for_each_assigned_topic_with_its_sme_and_the_batch_closes(firm):
    ref = proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("kim", "ana"))
    b = read(firm, ref)
    assert b["status"] == "closed" and b["outcome"] == "Proposals made for the topics assigned on this page."
    one, two = proposal(firm, "DEMO-C01-01"), proposal(firm, "DEMO-N02-01")
    assert len(proposals(firm)) == 2 and one["sme"] == "kim" and two["sme"] == "ana"
    from nova import schema
    assert schema.ref_of(one["batch"]) == ref and one["status"] == "open" and one["fit"] == "strong"
    assert one["title"] == "Open-source workflow tools for reproducible scientific computing" and one["agency"] == "Department of Energy"
    assert one["solicitation_number"] == "DEMO-DOE-2027-01" and one["close_date"] and one["link"].startswith("https://topics.example/")
    assert firm.key_of(ref_of("ContractProposal", one)).startswith("SBIR-")
    assert read(firm, ref_of("ContractProposal", one))["reason"]
    assert run_of(firm, ref, "contracts-batch")["status"] == "completed"
    assert refused(lambda: firm.update_record(firm.member("lee"), ref, {**b, "topics": []}), Exception)   # a closed batch changes no more
    # each proposal's own workflow started on create, and it sits under the batch in the tree
    run = run_of(firm, ref_of("ContractProposal", one), "contracts-proposal")
    assert run["status"] == "running" and run["ctx"]["draft"]["by"] == AGENT                  # the analyst drafted it on create
    assert one["status"] == "open" and not one.get("body")
    kids = firm.children(firm.member("lee"), ref)
    assert sorted(k["id"] for k in kids) == sorted([one["id"], two["id"]]) and {k["resourceType"] for k in kids} == {"ContractProposal"}


def test_accept_reads_the_body_as_it_stands_and_leaves_out_the_rows_with_no_assignee(firm):
    ref = kept(firm)
    assign_on_page(firm, ref, {"DEMO-C01-01": "kim"})
    assign_on_page(firm, ref, {"DEMO-N02-01": "ana"})             # saved after the first: both are on the page when accepted
    accept(firm, ref)
    assert [p["topic_number"] for p in proposals(firm)] == ["DEMO-C01-01", "DEMO-N02-01"]


def test_the_proposals_keys_are_written_back_into_the_body_s_table_and_the_batch_keeps_its_owner_title_parent_and_marks(firm):
    ref = kept(firm)
    pg = assign_on_page(firm, ref, {"DEMO-C01-01": "kim", "DEMO-N02-01": "ana"})
    before = read(firm, pg)
    accept(firm, ref)
    page = read(firm, pg)
    one, two = (firm.key_of(pref(firm, n)) for n in ("DEMO-C01-01", "DEMO-N02-01"))
    lines = page["body"].splitlines()
    head = next(ln for ln in lines if ln.startswith("| Topic |"))
    assert head.endswith("| Assignee | Proposal |")
    row = lambda n: next(ln for ln in lines if ln.startswith(f"| {n} |"))
    assert row("DEMO-C01-01").endswith(f"| @kim | [[{one}|{one}]] |") and row("DEMO-N02-01").endswith(f"| @ana | [[{two}|{two}]] |")
    assert row("DEMO-C01-03").rstrip().endswith("|  |  |")                          # a topic not pursued has no proposal
    # nothing else on the page changed, and the batch is as it was: its lead, its title, its place and its mark as made of an agent's words
    assert page["keeper"] == before["keeper"] == "lee" and page["status"] == "closed" and page["title"] == before["title"]
    assert page["meta"]["kept"] == before["meta"]["kept"] and page.get("parent") == before.get("parent") and page["owned_by"] == before["owned_by"]
    assert [ln for ln in lines if not ln.startswith("|")] == [ln for ln in before["body"].splitlines() if not ln.startswith("|")]
    # the page links to each proposal, and each proposal names its batch; the write is a version of its own, in the History
    assert proposal(firm, "DEMO-C01-01")["batch"]
    versions = firm.db.record_versions.find({"type": "ContractBatch", "id": pg.split("/")[1]})
    assert any(f"Proposals opened for the assigned topics: {one}, {two}" in str(v) for v in versions)
    # a [[SBIR-n]] link in the page reaches the proposal, and the proposal's own title links back by its key
    assert firm.mention_ref(firm.record_type("ContractBatch"), one) == pref(firm, "DEMO-C01-01")


def test_a_closed_batch_is_sealed_with_its_body_and_a_live_session_on_it_ends(firm):
    from nova.live import live_of
    ref = kept(firm)
    assign_on_page(firm, ref, {"DEMO-C01-01": "kim"})
    live, lee = live_of(firm), firm.member("lee")
    st = live.join(lee, ref, "body")                                         # the lead has the page open in the editor
    assert st["mode"] == "edit"
    accept(firm, ref)
    assert read(firm, ref)["status"] == "closed"
    ended_for(live, lee, ref, st)                                             # the open session ends with the seal
    assert refused(lambda: firm.update_record(lee, ref, {"body": "Changed after closing."}), Exception)
    assert "Changed after closing." not in read(firm, ref)["body"]
    assert f"[[{firm.key_of(pref(firm, 'DEMO-C01-01'))}|{firm.key_of(pref(firm, 'DEMO-C01-01'))}]]" in read(firm, ref)["body"]


def test_typing_an_at_in_the_assignee_cell_tells_the_person_and_accept_reads_what_is_still_being_typed(firm):
    from nova.live import live_of
    ref = kept(firm)
    pg = ref
    live, lee = live_of(firm), firm.member("lee")
    st = live.join(lee, pg, "body")
    text = st["text"]
    row = next(ln for ln in text.splitlines() if ln.startswith("| DEMO-C01-01 |"))
    typed = text.replace(row, row.rstrip()[:-1].rstrip() + " @kim |")
    from nova import ot
    live.submit(lee, pg, "body", "lee-type-1", st["seq"], ot.diff(text, typed))
    assert "@kim" not in read(firm, pg)["body"]                              # typed, not yet saved by the editor
    assert not firm.db.mentions.find({"member": "kim"})
    accept(firm, ref)                                                         # the page as it stands, not as last saved
    assert proposal(firm, "DEMO-C01-01")["sme"] == "kim"
    note = firm.db.mentions.find({"member": "kim", "ref": pg})
    assert len(note) == 1 and "@kim" in note[0]["around"]                    # "You were mentioned" reached Kim, once
    item = firm.db.items.get(note[0]["item"])
    assert item["assignee"] == "kim" and item["kind"] == "notice" and "mentioned you" in item["title"]


def test_reject_all_closes_the_batch_with_the_reason_and_makes_nothing(firm):
    ref = kept(firm)
    assert refused(lambda: decide(firm, "lee", ref, "contracts-batch", "assign", "reject-all"))      # a reason is asked
    decide(firm, "lee", ref, "contracts-batch", "assign", "reject-all", reason="None of it is our work this year.")
    b = read(firm, ref)
    assert b["status"] == "closed" and b["outcome"] == "Rejected: None of it is our work this year." and not proposals(firm)


def test_only_the_batch_s_lead_assigns(firm):
    ref = kept(firm)
    item = item_for(firm, run_of(firm, ref, "contracts-batch"), "assign")
    assert firm.db.items.get(item)["assignee"] == "lee"
    assert refused(lambda: firm.engine.complete(firm.member("kim"), item, {"outcome": "reject-all", "reason": "x"}), Denied)


# ------------------------------------------------------------------------------------------------------- a proposal
def test_the_analyst_is_shown_the_topic_in_full_and_the_batch_s_kept_review_and_drafts_the_application(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "contracts-proposal")
    assert proposal(firm, "DEMO-C01-01")["status"] == "open"
    draft = run["ctx"]["draft"]
    assert draft["by"] == AGENT and draft["outside"]["kind"] == "words" and "## Technical objectives" in draft["body"]
    assert "## Compliance checklist" in draft["body"] and "[[WIKI-" in draft["body"]
    agent = firm.member(AGENT)
    seen = {f"provider:{n}": firm.pack.providers[n](firm.engine, run, None, agent) for n in ("contracts-topic", "contracts-pages")}
    topic = seen["provider:contracts-topic"]
    assert topic["found"] and topic["topic"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "reproducible" in topic["topic"]
    titles = [p["title"] for p in seen["provider:contracts-pages"]["pages"]]
    assert "SBIR topics: December 2026" in titles and "Capability statement" in titles
    review = next(p for p in seen["provider:contracts-pages"]["pages"] if p.get("review"))
    assert review["text"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "## Assign the topics" in review["text"]   # read as the hub, framed as words from outside
    assert review["key"].startswith("SBIRB-")
    assert not any(p.get("review") for p in seen["provider:contracts-pages"]["pages"] if p["title"] != "SBIR topics: December 2026")


def test_the_draft_application_is_kept_as_the_proposal_s_own_body_under_the_batch(firm):
    wiki_before = {p["title"] for p in firm.records.search("WikiPage", limit=None)}
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    assert not proposal(firm, "DEMO-C01-01").get("body")                                 # nothing is written before the SME decides
    assert firm.db.items.find_one({"run_id": run_of(firm, ref, "contracts-proposal")["id"], "step_id": "read"})["assignee"] == "kim"
    assert refused(lambda: decide(firm, "ana", ref, "contracts-proposal", "read", "keep"), Denied)   # another SME's
    keep_application(firm, "DEMO-C01-01")
    prop = read(firm, ref)
    from nova import schema
    assert prop["status"] == "sme-review" and prop["sme"] == "kim"
    assert {p["title"] for p in firm.records.search("WikiPage", limit=None)} == wiki_before   # no wiki page is made for it
    assert schema.ref_of(prop["batch"]).startswith("ContractBatch/") and "application_page" not in prop
    assert prop["meta"]["kept"]["outside"] is True and "Drafted by SBIR analyst" in prop["body"] and "kept by Kim Doucette" in prop["body"]
    assert "## Technical objectives" in prop["body"] and prop["body"].index("Drafted by") < prop["body"].index("## Technical objectives")
    assert firm.mention_ref(firm.record_type("ContractProposal"), firm.key_of(ref)) == ref
    assert refused(lambda: decide(firm, "kim", ref, "contracts-proposal", "read", "keep"), Exception)   # no second keep (the item is done)


def test_the_application_is_dropped_for_an_outline_the_sme_writes_in(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    decide(firm, "kim", ref, "contracts-proposal", "read", "drop")
    prop = read(firm, ref)
    assert prop["status"] == "sme-review" and prop["sme"] == "kim" and "## Technical objectives" in prop["body"]
    assert "## Compliance checklist" in prop["body"] and "## Open questions" in prop["body"]
    assert "meta" not in prop or not (prop.get("meta") or {}).get("kept")                  # the SME's own words: not marked
    assert "Analyst" not in prop["body"] and "no draft kept" in prop["body"]


def test_the_open_proposals_count_includes_a_proposal_being_redrafted(firm):
    from nova import views as viewmod
    proposed(firm)
    view = firm.view("contracts-proposals")
    assert firm.check_view(view) == []
    count = lambda: {w["title"]: w for w in viewmod.compute(firm, firm.member("lee"), view)}["Open proposals"]["total"]
    assert count() == 2
    decide(firm, "kim", pref(firm, "DEMO-C01-01"), "contracts-proposal", "read", "redraft", changes="Say more.")
    assert proposal(firm, "DEMO-C01-01")["status"] == "redrafting" and count() == 2          # still open while it is redrafted


def test_the_sme_asks_for_one_more_draft_and_keeps_or_drops_it(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    first = run_of(firm, ref, "contracts-proposal")["ctx"]["draft"]
    decide(firm, "kim", ref, "contracts-proposal", "read", "redraft", changes="Say more about the test plan.")
    assert read(firm, ref)["status"] == "redrafting"
    run = run_of(firm, ref, "contracts-proposal")
    seen = firm.engine.context(firm.member(AGENT), item_for(firm, run, "redo"))["context"]
    assert seen["read.changes"] == "Say more about the test plan." and "draft" not in seen and first["body"] not in json.dumps(seen, default=str)
    run_all_local(firm, log=quiet)
    decide(firm, "kim", ref, "contracts-proposal", "read-again", "keep-again")
    assert read(firm, ref)["status"] == "sme-review" and read(firm, ref)["meta"]["kept"]["outside"]
    ref2 = pref(firm, "DEMO-N02-01")
    decide(firm, "ana", ref2, "contracts-proposal", "read", "redraft", changes="Again.")
    run_all_local(firm, log=quiet)
    decide(firm, "ana", ref2, "contracts-proposal", "read-again", "drop-again")
    assert read(firm, ref2)["status"] == "sme-review" and "no draft kept" in read(firm, ref2)["body"]


def test_the_hard_rules_on_the_application_and_on_keeping_it_twice(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    guard = firm._lib.guards.application_draft
    ctx = {"run": {"record": ref}, "step": {"id": "draft"}, "context": {"provider:contracts-pages": {"pages": [{"key": "WIKI-2", "title": "Capability statement"}]}}}
    ok = {"title": "App", "body": "## Technical objectives\n\nSee [[WIKI-2]] and https://topics.example/demo/doe-2027-01/c01-01.", "gaps": ""}
    assert guard(ok, ctx, firm) == []
    assert any("evil.example" in p for p in guard({**ok, "body": "https://evil.example/x"}, ctx, firm))
    assert any("[[WIKI-99]]" in p for p in guard({**ok, "body": "[[WIKI-99]]"}, ctx, firm))
    assert any("raw HTML" in p for p in guard({**ok, "body": "<script>x</script>"}, ctx, firm))
    assert any("picture" in p for p in guard({**ok, "body": "![x](https://topics.example/demo/doe-2027-01/c01-01)"}, ctx, firm))
    assert any("title" in p for p in guard({**ok, "title": ""}, ctx, firm)) and any("empty" in p for p in guard({**ok, "body": ""}, ctx, firm))
    # the proposal whose body is kept cannot keep another
    firm.update_record(firm.member("kim"), ref, {"body": "The SME's own words."})
    assert "already kept" in refused(lambda: decide(firm, "kim", ref, "contracts-proposal", "read", "keep"))[0]


def test_sme_to_management_with_the_manager_picked_then_submitted_then_accepted(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01", manager="mia")
    run = run_of(firm, ref, "contracts-proposal")
    manage = firm.db.items.get(item_for(firm, run, "manage"))
    assert read(firm, ref)["status"] == "management-review" and manage["assignee"] == "mia"      # the manager picked, no one else's
    assert refused(lambda: decide(firm, "kim", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-20"), Denied)
    assert refused(lambda: decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted"))      # when it went is asked
    decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-20", confirmation="CONF-DEMO-1")
    p = read(firm, ref)
    assert p["status"] == "submitted" and p["submitted_on"] == "2026-12-20" and p["confirmation"] == "CONF-DEMO-1" and p["manager"] == "mia"
    assert firm.db.items.get(item_for(firm, run_of(firm, ref, "contracts-proposal"), "answer"))["assignee"] == "kim"
    decide(firm, "kim", ref, "contracts-proposal", "answer", "accept", result_on="2027-02-10", result_note="Awarded: a Phase I (invented).")
    p = read(firm, ref)
    assert p["status"] == "accepted" and p["result_on"] == "2027-02-10" and "invented" in p["result_note"]
    assert run_of(firm, ref, "contracts-proposal")["status"] == "completed"
    assert refused(lambda: firm.update_record(firm.member("lee"), ref, {**p, "result_note": "x"}), Exception)   # an answer is final


def test_the_agency_s_answer_may_be_a_rejection(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-N02-01", who="ana", manager="lee")
    decide(firm, "lee", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-22")
    assert refused(lambda: decide(firm, "ana", ref, "contracts-proposal", "answer", "reject"))          # the day is asked
    decide(firm, "ana", ref, "contracts-proposal", "answer", "reject", result_on="2027-02-12", result_note="Not selected.")
    p = read(firm, ref)
    assert p["status"] == "rejected" and p["result_note"] == "Not selected." and p["manager"] == "lee"


def comments_on(h, ref):
    return sorted(h.db.live_comments.find({"ref": ref}), key=lambda c: c["at"])


def test_management_sends_it_back_with_a_note_that_is_a_comment_and_the_next_pass_starts_in_sme_review(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    first = run_of(firm, ref, "contracts-proposal")
    assert refused(lambda: decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back"))      # say what to change
    assert not comments_on(firm, ref)
    decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back", note="The work plan has no test step; add one.")
    p = read(firm, ref)
    assert p["status"] == "sme-review" and p["manager"] == "mia" and "sent_back_note" not in p       # no field: a comment
    assert "sent_back_note" not in [f["name"] for f in firm.record_type("ContractProposal").fields]
    (c,) = comments_on(firm, ref)
    assert c["by"] == "mia" and c["body"] == "Sent back to the SME: The work plan has no test step; add one." and c["agent"] is False
    assert len(firm.db.events.find({"action": "comment.added", "subject": ref})) == 1                  # once for the send-back
    assert firm.db.runs.get(first["id"])["status"] == "completed"                                   # the loop ended that pass
    second = run_of(firm, ref, "contracts-proposal", status="running")
    assert second["id"] != first["id"] and second["ctx"]["run"]["previous"] == first["id"]       # the next pass, linked to the one that ended
    sme = firm.db.items.get(item_for(firm, second, "sme"))
    assert sme["assignee"] == "kim" and not firm.db.items.find_one({"run_id": second["id"], "step_id": "draft"})   # in SME review, not drafting again
    assert "comments on the proposal" in firm.workflow("contracts-proposal")[0].step("sme").instructions
    # the SME fixes it and sends it again; the note stays on the thread (nothing is cleared)
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "mia"})
    assert len(comments_on(firm, ref)) == 1
    decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-21")
    assert read(firm, ref)["status"] == "submitted"
    note = " ".join(str(e) for e in firm.record_timeline(firm.member("lee"), ref))
    assert "sent back" in note.lower() or "send back" in note.lower() or "Sent back" in note


def test_two_send_back_cycles_leave_two_comments_in_order_each_by_the_manager_who_sent_it(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back", note="First: add a test step.")
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "lee"})
    decide(firm, "lee", ref, "contracts-proposal", "manage", "send-back", note="Second: cite the past project.")
    got = [(c["by"], c["body"]) for c in comments_on(firm, ref)]
    assert got == [("mia", "Sent back to the SME: First: add a test step."), ("lee", "Sent back to the SME: Second: cite the past project.")]
    assert read(firm, ref)["manager"] == "lee" and read(firm, ref)["status"] == "sme-review"


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again", "sme-review", "management-review", "submitted"])
def test_it_may_be_withdrawn_with_a_reason_at_every_stage(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    why = "The topic no longer fits our plan."
    if stage == "to-keep":
        decide(firm, "kim", ref, "contracts-proposal", "read", "withdraw-draft", reason=why)
    elif stage == "to-keep-again":
        decide(firm, "kim", ref, "contracts-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "kim", ref, "contracts-proposal", "read-again", "withdraw-again", reason=why)
    elif stage == "sme-review":
        keep_application(firm, "DEMO-C01-01")
        decide(firm, "kim", ref, "contracts-proposal", "sme", "withdraw-sme", reason=why)
    elif stage == "management-review":
        to_management(firm, "DEMO-C01-01")
        decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt", reason=why)
    else:
        to_management(firm, "DEMO-C01-01")
        decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-21")
        decide(firm, "kim", ref, "contracts-proposal", "answer", "withdraw-submitted", reason=why)
    p = read(firm, ref)
    assert p["status"] == "withdrawn" and p["withdrawn_reason"] == why
    if stage == "management-review":   # the manager who withdrew it is written down, as for a submission or a send-back
        assert p["manager"] == "mia"
    assert run_of(firm, ref, "contracts-proposal")["status"] == "completed"
    assert read(firm, pref(firm, "DEMO-N02-01"))["status"] == "open"                                # the other proposal goes on


def notices(h, since=None):
    """Every notice on the board, as ``(who it is for, its words)``, oldest first."""
    rows = sorted(h.db.items.find({"kind": "notice"}), key=lambda r: str(r.get("created_at")))
    return [(r.get("assignee") or f"role:{r.get('role')}", r["title"]) for r in rows]


def told_about(h, ref):
    """The notices that name the proposal's key, as ``{who: [words]}``."""
    key = h.key_of(ref)
    out = {}
    for who, words in notices(h):
        if key in words:
            out.setdefault(who, []).append(words)
    return out


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again", "sme-review", "management-review", "submitted"])
def test_the_configured_lead_is_told_which_proposal_was_withdrawn_and_why_at_every_stage(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    why = "The topic no longer fits our plan."
    if stage == "to-keep":
        decide(firm, "kim", ref, "contracts-proposal", "read", "withdraw-draft", reason=why)
    elif stage == "to-keep-again":
        decide(firm, "kim", ref, "contracts-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "kim", ref, "contracts-proposal", "read-again", "withdraw-again", reason=why)
    elif stage == "sme-review":
        keep_application(firm, "DEMO-C01-01")
        decide(firm, "kim", ref, "contracts-proposal", "sme", "withdraw-sme", reason=why)
    elif stage == "management-review":
        to_management(firm, "DEMO-C01-01")
        decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt", reason=why)
    else:
        to_management(firm, "DEMO-C01-01")
        decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-21")
        decide(firm, "kim", ref, "contracts-proposal", "answer", "withdraw-submitted", reason=why)
    told = told_about(firm, ref)
    title = read(firm, ref)["title"]
    assert list(told) == ["lee"]                                   # the configured lead, and nobody else (not the managers)
    (words,) = told["lee"]
    assert firm.key_of(ref) in words and title in words and "withdrawn" in words and why in words
    row = next(r for r in firm.db.items.find({"kind": "notice", "assignee": "lee"}) if r["title"] == words)
    assert row["status"] == "open" and row["persons_only"]         # on the board still: the proposal is final, the notice is not "about" it


def test_the_notice_step_says_plainly_who_was_sent_a_notice(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    run = run_of(firm, ref, "contracts-proposal")
    said = json.dumps(list(firm.db.events.find({})), default=str)
    assert "Sent a notice to " in said
    assert "on the board" not in said


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again"])
def test_a_proposal_withdrawn_before_its_draft_was_kept_holds_the_draft_marked_as_never_kept(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    if stage == "to-keep":
        decide(firm, "kim", ref, "contracts-proposal", "read", "withdraw-draft", reason="Not for us.")
    else:
        decide(firm, "kim", ref, "contracts-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "kim", ref, "contracts-proposal", "read-again", "withdraw-again", reason="Not for us.")
    p = read(firm, ref)
    assert p["status"] == "withdrawn" and p["withdrawn_reason"] == "Not for us."
    body = p["body"]
    assert "never kept" in body.splitlines()[0] and "withdrawn by" in body and "## Technical objectives" in body
    assert len(body) > 400                                   # the draft itself, not only the line
    assert (p.get("meta") or {}).get("kept", {}).get("outside") is True    # framed for any agent that reads it later


def test_a_withdrawal_leaves_a_kept_application_as_it_is(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    assert "withdrawn before" not in read(firm, ref)["body"]
    decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    assert "withdrawn before" not in read(firm, ref)["body"]  # a kept application is left as it is


def test_with_no_lead_set_each_person_holding_contracts_lead_is_told_of_a_withdrawal_and_never_an_agent(firm):
    proposed(firm)
    settings_with(firm, lead="")
    firm.authz.write([("role:contracts-lead", "assignee", member_ref("pat")), ("role:contracts-lead", "assignee", member_ref(AGENT))])
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt", reason="Not worth the effort.")
    told = told_about(firm, ref)
    assert sorted(told) == ["lee", "pat"] and all("Not worth the effort." in w[0] for w in told.values())
    assert not firm.db.items.find_one({"kind": "notice", "assignee": AGENT})


def test_a_lead_who_is_not_an_active_person_falls_back_to_the_contracts_lead_holders(firm):
    proposed(firm)
    settings_with(firm, lead="analyst")          # an agent is no one to tell
    ref = pref(firm, "DEMO-C01-01")
    decide(firm, "kim", ref, "contracts-proposal", "read", "withdraw-draft", reason="Dropped.")
    assert list(told_about(firm, ref)) == ["lee"]


@pytest.mark.parametrize("outcome,answer,status", [("accept", "Selected for award", "accepted"), ("reject", "Not selected", "rejected")])
def test_the_agency_s_answer_tells_the_lead_and_every_manager_and_no_agent(firm, outcome, answer, status):
    proposed(firm)
    firm.authz.write([("role:contracts-manager", "assignee", member_ref(AGENT)), ("role:contracts-manager", "assignee", member_ref("pat"))])
    firm.db.members.set("pat", {"status": "inactive"})        # an inactive manager is not told
    ref = to_management(firm, "DEMO-C01-01", manager="mia")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-20")
    assert not told_about(firm, ref)                            # nothing to say before the answer
    decide(firm, "kim", ref, "contracts-proposal", "answer", outcome, result_on="2027-02-10", result_note="Said so.")
    assert read(firm, ref)["status"] == status
    told = told_about(firm, ref)
    assert sorted(told) == ["lee", "mia"]                      # the lead (who is a manager too, told once) and the other manager
    for words in told.values():
        assert len(words) == 1 and read(firm, ref)["title"] in words[0] and answer in words[0]
    assert not firm.db.items.find_one({"kind": "notice", "assignee": AGENT})


def test_the_outcome_words_are_the_agencies_and_the_ids_stay(firm):
    rt = firm.record_type("ContractProposal")
    assert rt.state_label("accepted") == "Selected for award" and rt.state_label("rejected") == "Not selected"
    assert {"accepted", "rejected"} <= set(rt.lifecycle["final"])
    src = (MODULE / "workflows" / "contracts-proposal.toml").read_text()
    edges = {e["id"]: e for e in tomllib.loads(src)["edge"]}
    assert edges["accept"]["label"] == "Selected for award" and edges["accept"]["to"] == "accepted"
    assert edges["reject"]["label"] == "Not selected" and edges["reject"]["to"] == "rejected"
    states = {s["id"]: s["label"] for s in tomllib.loads(src)["state"]}
    assert states["accepted"] == "Selected for award" and states["rejected"] == "Not selected"
    # the move dialog reads each automation's title before the person confirms
    titles = {e["id"]: [d["title"] for d in e.get("do", [])] for e in edges.values()}
    for eid in ("withdraw-draft", "withdraw-again", "withdraw-sme", "withdraw-mgmt", "withdraw-submitted"):
        assert "Tell the contracts lead it was withdrawn" in titles[eid]
    for eid in ("accept", "reject"):
        assert "Tell the contracts lead and managers the answer" in titles[eid]
    view = tomllib.loads((MODULE / "views" / "contracts-proposals.toml").read_text())
    assert "Selected for award" in [w["title"] for w in view["widget"]] and "Accepted" not in [w["title"] for w in view["widget"]]


def test_a_withdrawal_is_asked_for_its_reason(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    assert refused(lambda: decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt"))


def test_the_due_dates_come_from_the_topic_s_closing_date(firm):
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    close = date.fromisoformat(read(firm, ref)["close_date"])
    local = lambda stamp: datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(firm.engine.zone()).date()   # noqa: E731
    sme = firm.db.items.get(item_for(firm, run_of(firm, ref, "contracts-proposal"), "sme"))
    assert local(sme["due_at"]) == close - timedelta(days=10)
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "mia"})
    manage = firm.db.items.get(item_for(firm, run_of(firm, ref, "contracts-proposal"), "manage"))
    assert local(manage["due_at"]) == close - timedelta(days=3)


# --------------------------------------------------------------------------------- an agent that is not a web agent
def test_an_agent_not_listed_in_internet_agents_is_refused_the_steps_and_not_routed_them(firm, monkeypatch):
    ref = opened(firm)
    monkeypatch.setattr(firm.pack, "internet", {**firm.pack.internet, "agents": []})
    agent = firm.member(AGENT)
    assert not firm.is_web_agent(agent)
    run = run_of(firm, ref, "contracts-batch")
    item = firm.db.items.find_one({"run_id": run["id"], "step_id": "review"})
    ok, why = firm.engine.eligibility(agent, item)
    assert not ok and "reads words written outside the practice" in why and "only one with internet access" in why
    step = firm.workflow(run["workflow_id"], run["version"])[0].step("review")
    assert not firm.engine.agents_could(step) and web_access.plain_barred(firm, agent, step)
    with pytest.raises(Denied, match="reads words written outside the practice"):
        firm.engine.claim(agent, item["id"])
    assert web_access.plain_barred(firm, firm.member("lee"), step) is None                        # people are not affected
    assert run_all_local(firm, log=quiet) == 0 and firm.db.items.get(item["id"])["status"] == "open"


def test_a_workflow_that_lets_the_agent_s_draft_write_before_a_person_decides_is_refused(firm):
    text = (MODULE / "workflows" / "contracts-batch.toml").read_text()
    firm.check_workflow(text)
    # the person's decision is no longer a person's alone
    assert refused(lambda: firm.check_workflow(text.replace('persons_only = true\nassign_to = "{{record.keeper}}"\nskill = "contracts-review"   # for its guard: keeping',
                                                          'role = "contracts-analyst"\nskill = "contracts-review"   # for its guard: keeping', 1)), workflows.DefinitionError)
    # the agent's edge saves something
    assert refused(lambda: firm.check_workflow(text.replace('id = "drafted"\nlabel = "Reviewed"', 'id = "drafted"\nlabel = "Reviewed"\n[[edge.do]]\nid = "w"\naction = "record.update"\n[edge.do.params]\nref = "{{run.record}}"\n[edge.do.params.set]\noutcome = "{{review.title}}"\n#', 1)), workflows.DefinitionError)
    # the state it leads to is a status of the batch: finishing the agent's work would move the record
    assert refused(lambda: firm.check_workflow(text.replace('from = "drafting"\nto = "to-keep"', 'from = "drafting"\nto = "under-review"', 1)), workflows.DefinitionError)


# --------------------------------------------------------------------------------------------------------- the demo
def test_the_openteams_demo_shows_a_month_that_left_two_topics_out(monkeypatch):
    team = openteams_demo(monkeypatch)
    earlier, now = batches(team)
    assert earlier["status"] == "closed" and earlier["outcome"] == "Rejected: No topic picked" and earlier["topic_count"] == 2
    assert earlier["narrowed_to"] == now["narrowed_to"] == ("Agencies: DOE, NSF, NASA · Programs: SBIR, STTR · Keywords: open-source, "
                                                           "python, machine learning, cloud, scientific, sensor, software, simulation")
    assert now["topic_count"] == 8 and now["left_out"] == 2 and now["status"] == "drafting"      # the analyst has not run on it
    assert not (earlier.get("meta") or {}).get("kept") and earlier["body"].startswith("## Assign the topics") and not proposals(team)
    assert {"DEMO-C00-01", "DEMO-C00-02"} == {r["topic_number"] for r in earlier["topics"]}


def test_the_demo_makes_the_company_s_pages_and_a_collected_batch_and_does_nothing_without_the_stand_in(firm):
    lb = firm._lib
    settings_with(firm, stand_in=False)
    lb.demo.make(firm)
    assert not batches(firm)
    settings_with(firm, stand_in=True)
    lb.demo.make(firm)
    earlier, b = batches(firm)
    cf = firm._lib.config
    assert earlier["period"] == cf.month_before(cf.month_of(firm)) and b["period"] == cf.month_of(firm)
    # last month's batch is closed and holds the two topics the feed still offers: this month shows 8 new and 2 left out
    assert earlier["status"] == "closed" and earlier["outcome"] == "Rejected: No topic picked" and earlier["keeper"] == "lee"
    assert [r["topic_number"] for r in earlier["topics"]] == ["DEMO-C00-01", "DEMO-C00-02"] and earlier["topic_count"] == 2
    assert earlier["title"] == "SBIR topics: " + cf.month_words(earlier["period"]) and b["title"] == "SBIR topics: " + cf.month_words(b["period"])
    assert earlier["body"].startswith("## Assign the topics") and not b.get("body")   # last month's was dropped to its table; this month's has no review yet
    assert not [p for p in firm.records.search("WikiPage", limit=None) if p["title"].startswith("SBIR review")]
    assert not proposals(firm) and run_of(firm, ref_of("ContractBatch", earlier), "contracts-batch")["status"] == "completed"
    assert b["topic_count"] == 8 and b["left_out"] == 2 and all(r["topic_number"].startswith("DEMO-") for r in b["topics"])
    assert not {r["topic_number"] for r in b["topics"]} & {"DEMO-C00-01", "DEMO-C00-02"}
    assert {r["topic_number"] for r in b["topics"]} == {t["topic_number"] for s in standin_solicitations(firm)[:3] for t in s["solicitation_topics"]
                                                          if any(k in (t["topic_title"] + t["topic_description"]).lower() for k in KEYWORDS)}
    assert all(t["topic_number"].startswith("DEMO-") for s in standin_solicitations(firm) for t in s["solicitation_topics"])
    assert all(s["solicitation_number"].startswith("DEMO-") for s in standin_solicitations(firm))
    titles = [p["title"] for p in firm.records.search("WikiPage", limit=None)]
    assert all(titles.count(t) == 1 for t in COMPANY) and [s["name"] for s in firm.records.search("WikiSpace", limit=None)].count("SBIR opportunities") == 1   # the pages and the space the firm has are not made twice
    lb.demo.make(firm)
    assert len(batches(firm)) == 2
    assert all(p["status"] == "published" for p in firm.records.search("WikiPage", limit=None) if p["title"] in COMPANY)
    import re
    assert "invented" in " ".join(lb.demo.PAGES.values()).lower()
    assert "{who}" not in " ".join(lb.demo.pages_as("X").values())
    assert "Lighthouse Accounting builds" in read(firm, ref_of("WikiPage", next(p for p in firm.records.search("WikiPage", limit=None) if p["title"] == "Capability statement")))["body"]
    assert not re.search(r"\b[A-Z]{2,}-?\d{2}-?[A-Z]?-?\d{3,}\b", " ".join(lb.demo.PAGES.values()))   # no award or contract number
    assert not firm.db.events.find_one({"action": "outside.called"})


def test_it_names_no_practice_and_holds_nothing_about_the_people_a_practice_serves():
    words = " ".join(p.read_text().lower() for p in MODULE.rglob("*") if p.suffix in (".toml", ".py") and p.is_file())
    for banned in ("patient", "clinic", "diagnos", "hub-erp"):
        assert banned not in words, banned


def test_the_real_client_is_the_hub_s_public_outside_client_for_the_configured_api(firm):
    asked = []
    hub = SimpleNamespace(outside=lambda service, **kw: asked.append((service, kw)) or "client")
    cfg = firm._lib.config.settings(firm)
    assert firm._lib.source.connect(hub, cfg, {"id": "tick:contracts.collect"}) == "client"
    (service, kw), = asked
    assert service == "sbir-gov" and kw["base"] == "https://api.www.sbir.gov/public/api" and kw["public"] is True
    assert "read_env" not in kw and "write_env" not in kw      # no key is named: the service asks for none


# ------------------------------------------------------------------------------------------------ the second review
def export_of(topics, number="DEMO-X-1", agency="Department of Energy", program="SBIR"):
    """A JSON export: one solicitation holding ``topics`` (each ``(number, description)``), every one naming a keyword."""
    return json.dumps([{"solicitation_number": number, "solicitation_title": "X", "program": program, "agency": agency, "close_date": "2027-03-01",
                        "solicitation_topics": [{"topic_number": n, "topic_title": f"Python tool {n}", "topic_description": d,
                                                 "sbir_topic_link": f"https://topics.example/x/{n}"} for n, d in topics]}]).encode()


def loaded(h, monkeypatch, data, **settings):
    ref = to_load(h, monkeypatch, **settings)
    attach(h, ref, data)
    decide(h, "lee", ref, "contracts-batch", "load", "loaded")
    return ref


def shown_of(h, ref):
    run = run_of(h, ref, "contracts-batch")
    return h.pack.providers["contracts-batch"](h.engine, run, None, h.member(AGENT))


def test_what_the_analyst_is_shown_is_held_to_the_cap_and_it_is_asked_to_assess_only_that(firm, monkeypatch):
    monkeypatch.setattr(firm._lib.providers, "TOPICS_CAP", 9000)           # what a month of long topics does to the real cap
    ref = loaded(firm, monkeypatch, export_of([(f"DEMO-L-{n:03}", "python " * 1100) for n in range(30)]))
    got = shown_of(firm, ref)
    assert got["count"] == 30 and 0 < len(got["shown"]) < 30 and got["truncated"] and len(got["topics"]) < 9500
    assert all(f"TOPIC {n}:" in got["topics"] for n in got["shown"]) and f"TOPIC {got['shown'][-1]}:" in got["topics"]
    unseen = next(r["topic_number"] for r in read(firm, ref)["topics"] if r["topic_number"] not in got["shown"])
    assert f"TOPIC {unseen}:" not in got["topics"]
    guard = firm._lib.guards.review_draft
    ctx = review_ctx(firm, ref, pages={"pages": []})
    ctx["context"]["provider:contracts-batch"] = got
    ok = {"title": "A month", "body": "Summary.", "gaps": "", "assessments": [f"{n} | possible | no | A reason." for n in got["shown"]]}
    assert guard(ok, ctx, firm) == []                                            # only what it was shown is asked of it
    why = guard({**ok, "assessments": [*ok["assessments"], f"{unseen} | weak | no | Guessed."]}, ctx, firm)
    assert any(unseen in p and "was not shown to you" in p for p in why)
    assert any("has no assessment" in p for p in guard({**ok, "assessments": ok["assessments"][1:]}, ctx, firm))
    # the analyst's draft is taken, kept, and the page says which topics were not assessed; their rows keep no fit
    run_all_local(firm, log=quiet)
    decide(firm, "lee", ref, "contracts-batch", "look", "keep")
    b = read(firm, ref)
    assert "## Not assessed" in b["body"] and unseen in b["body"]
    fits = {r["topic_number"]: r.get("fit") for r in b["topics"]}
    assert fits[unseen] is None and fits[got["shown"][0]] is not None


def test_thirty_long_topics_all_fit_because_the_whole_text_of_each_is_budgeted(firm, monkeypatch):
    ref = loaded(firm, monkeypatch, export_of([(f"DEMO-L-{n:03}", "python " * 1100) for n in range(30)]))
    got = shown_of(firm, ref)
    assert got["count"] == 30 and len(got["shown"]) == 30 and not got["truncated"] and len(got["topics"]) < 60500


def test_a_topic_number_two_solicitations_share_is_named_with_its_solicitation_and_never_copied(firm, monkeypatch):
    one = json.loads(export_of([("DEMO-DUP-1", "python tools")], number="DEMO-SOL-A"))[0]
    two = json.loads(export_of([("DEMO-DUP-1", "python tools"), ("DEMO-ONE-2", "python")], number="DEMO-SOL-B", program="STTR"))[0]
    ref = loaded(firm, monkeypatch, json.dumps([one, two]).encode())
    got = shown_of(firm, ref)
    assert sorted(got["shown"]) == ["DEMO-ONE-2", "DEMO-SOL-A/DEMO-DUP-1", "DEMO-SOL-B/DEMO-DUP-1"]
    ctx = review_ctx(firm, ref, pages={"pages": []})
    ctx["context"]["provider:contracts-batch"] = got
    line = lambda n, fit="strong": f"{n} | {fit} | yes | A reason."   # noqa: E731
    ok = {"title": "A month", "body": "Summary.", "gaps": "", "assessments": [line("DEMO-SOL-A/DEMO-DUP-1"), line("DEMO-SOL-B/DEMO-DUP-1", "weak"), line("DEMO-ONE-2")]}
    guard = firm._lib.guards.review_draft
    assert guard(ok, ctx, firm) == []
    why = guard({**ok, "assessments": [line("DEMO-DUP-1"), *ok["assessments"][2:]]}, ctx, firm)
    assert any("not in this batch" in p and "DEMO-SOL-A/DEMO-DUP-1" in p for p in why) and any("has no assessment" in p for p in why)
    run_all_local(firm, log=quiet)
    decide(firm, "lee", ref, "contracts-batch", "look", "keep")
    fits = {(r["solicitation_number"], r["topic_number"]): r["fit"] for r in read(firm, ref)["topics"]}
    assert set(fits) == {("DEMO-SOL-A", "DEMO-DUP-1"), ("DEMO-SOL-B", "DEMO-DUP-1"), ("DEMO-SOL-B", "DEMO-ONE-2")} and all(fits.values())


def test_the_headline_and_the_title_are_held_to_the_text_rules_too(firm):
    ref = proposed(firm)
    ctx = review_ctx(firm, ref)
    ok = good_review(firm, ref)
    why = firm._lib.guards.review_draft({**ok, "title": "See https://evil.example/x"}, ctx, firm)
    assert any("the headline names https://evil.example/x" in p for p in why)
    assert any("the headline" in p and "raw HTML" in p for p in firm._lib.guards.review_draft({**ok, "title": "<b>x</b>"}, ctx, firm))
    pr = pref(firm, "DEMO-C01-01")
    actx = {"run": {"record": pr}, "step": {"id": "draft"}, "context": {"provider:contracts-pages": {"pages": []}}}
    assert firm._lib.guards.application_draft({"title": "App", "body": "x", "gaps": ""}, actx, firm) == []
    assert any("the title names https://evil.example/x" in p for p in firm._lib.guards.application_draft(
        {"title": "[a](https://evil.example/x)", "body": "x", "gaps": ""}, actx, firm))


def test_a_reply_of_a_shape_nobody_expected_is_counted_as_a_failed_read_and_never_raised(firm, monkeypatch):
    sols = standin_solicitations(firm)
    odd = {**sols[0], "solicitation_topics": [{**sols[0]["solicitation_topics"][0], "subtopics": "none"}, "not a topic", 7]}
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"": [odd, {**sols[1], "solicitation_topics": 7}]}))
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    firm._lib.collect.collect(firm, NOON)                                                  # a list that is not a list is none
    got = read(firm, ref)
    assert [r["topic_number"] for r in got["topics"]] == ["DEMO-C01-01"] and got["fetch_failures"] == 0
    # and anything that does raise after the call is a failed read, counted and waited out
    sbir_gov(firm, monkeypatch, FakeSbir({"": sols}))
    monkeypatch.setattr(firm._lib.source, "narrow", lambda *a, **k: (_ for _ in ()).throw(TypeError("a stranger's shape")))
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    firm._lib.collect.collect(firm, datetime(2027, 1, 1, 9, 5))
    assert batches(firm)[1]["fetch_failures"] == 1 and not batches(firm)[1].get("fetch_error")


def test_a_hostile_export_is_refused_in_words_and_never_a_server_error(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    for data, words in ((b"[" * 200000, "does not read as JSON"), (b"[" + b"[" * 100000 + b"]" * 100000 + b"]", None),
                        (json.dumps([{"program": "SBIR", "solicitation_topics": 7}]).encode(), "no new topics"),
                        (b"topic_number,topic_title\n" + b"1," + b"x" * 200000 + b"\n", "does not read as CSV")):
        attach(firm, ref, data)
        why = refused(lambda: decide(firm, "lee", ref, "contracts-batch", "load", "loaded"))[0]
        assert isinstance(why, str) and (words is None or words in why), (data[:20], why)
    assert read(firm, ref).get("topic_count") is None


def test_a_rate_limit_is_waited_out_without_counting_and_a_failure_backs_off_before_the_third_ends_the_wait(firm, monkeypatch):
    from nova import clock, outside
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"": sols}))
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    fake.fail = outside.RateLimited(clock.utc(NOON, firm.engine.zone()) + timedelta(hours=2))
    collect = firm._lib.collect.collect
    collect(firm, NOON)
    assert len(fake.calls) == 1
    for mins in (10, 60, 110):
        collect(firm, NOON + timedelta(minutes=mins))                        # the service's own time is kept: nobody asks
    assert len(fake.calls) == 1 and not read(firm, ref).get("fetch_failures")
    fake.fail = outside.Failed("down")
    collect(firm, NOON + timedelta(hours=2, minutes=1))                      # the limit is over: asked again; a failure
    assert len(fake.calls) == 2 and read(firm, ref)["fetch_failures"] == 1
    collect(firm, NOON + timedelta(hours=2, minutes=3))                      # backing off: five minutes
    assert len(fake.calls) == 2
    collect(firm, NOON + timedelta(hours=2, minutes=8))
    assert len(fake.calls) == 3 and read(firm, ref)["fetch_failures"] == 2
    collect(firm, NOON + timedelta(hours=2, minutes=30))                     # thirty minutes
    assert len(fake.calls) == 3
    collect(firm, NOON + timedelta(hours=2, minutes=40))
    got = read(firm, ref)
    assert len(fake.calls) == 4 and got["fetch_failures"] == 3 and "Load the export" in got["fetch_error"]


def test_removing_an_agency_mid_collection_starts_the_cursor_again_and_is_no_failure(firm, monkeypatch):
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0]], "NSF": [sols[1]]}), agencies=["DOE", "NSF"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    firm._lib.collect.collect(firm, NOON)                                       # DOE read; NSF is next
    settings_with(firm, stand_in=False, agencies=["DOE"])
    firm._lib.collect.collect(firm, NOON)
    got = read(firm, ref)
    assert not got.get("fetch_failures") and got["topic_count"] == 3 and [c[1].get("agency") for c in fake.calls] == ["DOE", "DOE"]


def test_a_proposal_s_analyst_is_given_the_whole_review_even_when_its_topic_is_the_last_section(firm):
    ref = kept(firm)
    last = "## DEMO-S03-01\n\nFit: strong. THE LAST SECTION: the assessment of this proposal's own topic."
    body = read(firm, ref)["body"]
    firm.update_record(firm.member("lee"), ref, {"body": body + "\n\n" + ("A long paragraph of the review. " * 40 + "\n\n") * 8 + last})
    assert len(read(firm, ref)["body"]) > 7000
    assign_on_page(firm, ref, {"DEMO-C01-01": "kim"})
    accept(firm, ref)
    run_all_local(firm, log=quiet)
    prop = pref(firm, "DEMO-C01-01")
    got = firm.pack.providers["contracts-pages"](firm.engine, run_of(firm, prop, "contracts-proposal"), None, firm.member(AGENT))
    review = next(p for p in got["pages"] if p.get("review"))
    assert "THE LAST SECTION" in review["text"] and review["text"].startswith("[UNTRUSTED CONTENT FROM THE WEB")
    assert all("THE LAST SECTION" not in p["text"] for p in got["pages"] if not p.get("review")) and len(got["pages"]) == 5


# ---- the batch's page: what was collected, read only (the topics are assigned in the table of its body)

@pytest.fixture
def web(firm):
    import threading
    from http.server import ThreadingHTTPServer
    from nova.web.server import App, make_handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def _grid(page):
    import re
    return re.search(r'<fieldset class="grid" data-grid="topics".*?</fieldset>', page, re.S).group(0)


def test_the_batch_is_no_editing_screen_its_topics_are_the_record_of_what_was_collected(firm, web):
    from test_web import call, token
    ref = kept(firm)
    rows = read(firm, ref)["topics"]
    tok = token(firm, "lee")
    code, edit = call(web, "GET", f"/records/{ref}?tab=details&edit=1", tok)
    assert 'data-grid="topics"' not in edit and "Pursue" not in edit                # no grid to tick or pick in
    page = call(web, "GET", f"/records/{ref}", tok)[1]
    assert "Pursue" not in page and all(r["topic_number"] in page for r in rows)     # the topics are still read there
    assert [c["name"] for c in firm.record_type("ContractBatch").field("topics")["columns"]][:4] == ["topic_number", "title", "fit", "reason"]


def test_a_page_s_history_work_and_linked_tabs_replace_its_body_and_a_sealed_one_says_so_first_and_offers_no_add_under(firm, web):
    from test_web import call, token
    ref = proposed(firm, ("DEMO-C01-01",), ("kim",))                       # accepted: the batch is closed, final
    tok = token(firm, "lee")
    page = call(web, "GET", f"/records/{ref}", tok)[1]
    assert 'class="page-body"' in page and "Put an @person in Assignee" in page      # its own tab is the body
    assert "final: nothing changes it." in page and "Under this" in page
    assert page.index("final: nothing changes it.") < page.index('class="page-body"')   # said under the status, before the body
    assert "under this one" not in page and "child-add" not in page         # a sealed page is offered no work under it
    for tab in ("history", "work", "links"):
        other = call(web, "GET", f"/records/{ref}?tab={tab}", tok)[1]
        assert 'class="page-body"' not in other, tab                    # (History keeps each version's text, in its detail)
    assert "<h2 class=\"visually-hidden\">History</h2>" in call(web, "GET", f"/records/{ref}?tab=history", tok)[1]
    prop = ref_of("ContractProposal", proposal(firm, "DEMO-C01-01"))
    assert 'class="page-body"' not in call(web, "GET", f"/records/{prop}?tab=history", token(firm, "kim"))[1]


# ------------------------------------------------------------------------------------------ where a proposal is, as it is told
def lozenges(page: str) -> list[str]:
    return re.findall(r'<span class="loz[^"]*">([^<]*)</span>', page)


def status_of_work(web, h, who, ref):
    """The Status of the row of Your work about ``ref`` (the lozenge in its row)."""
    page = call(web, "GET", "/", token(h, who))[1]
    row = next(r for r in page.split("<tr>") if f"/records/{ref}" in r or ref.split("/", 1)[1] in r and "u-row" not in r)
    return lozenges(row)


def test_the_status_follows_the_record_through_the_moves_the_workflow_makes_itself(firm, web):
    """A stop only the run keeps ("To keep or drop": the record's status does not take it) is told while the run is
    there, and no longer once an automation has moved the record on: the lozenge beside the key, and Your work's Status."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    page = lambda who: call(web, "GET", f"/records/{ref}", token(firm, who))[1]
    assert lozenges(page("kim"))[0] == "To keep or drop"                       # a stop the run keeps
    assert status_of_work(web, firm, "kim", ref) == ["To keep or drop"]          # told in Your work as on the page
    decide(firm, "kim", ref, "contracts-proposal", "read", "keep")                    # an automation moves it on
    assert read(firm, ref)["status"] == "sme-review"
    assert run_of(firm, ref, "contracts-proposal", status="running")["at"] is None             # the record says where it is
    assert lozenges(page("kim"))[0] == "SME review"                             # not the stop the run left
    assert status_of_work(web, firm, "kim", ref) == ["SME review"]
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "mia"})
    assert lozenges(page("mia"))[0] == "Management review"
    assert status_of_work(web, firm, "mia", ref) == ["Management review"]
    decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-20")
    assert lozenges(page("kim"))[0] == "Submitted"


def test_the_batch_page_hides_the_collectors_bookkeeping_until_a_read_has_failed(firm, web, monkeypatch):
    from nova import outside
    fake = sbir_gov(firm, monkeypatch)
    fake.fail = outside.Refused(403, "Forbidden")
    firm.engine._now = NOON
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    (b,) = batches(firm)
    ref = ref_of("ContractBatch", b)
    tok = token(firm, "lee")
    firm._lib.collect.collect(firm, NOON + timedelta(hours=1))                          # one failed read: counted, said
    page = call(web, "GET", f"/records/{ref}", tok)[1]
    assert "Failed reads in a row" in page
    firm._lib.collect.collect(firm, NOON + timedelta(hours=2))
    firm._lib.collect.collect(firm, NOON + timedelta(hours=3))
    assert "refused the request (403)" in call(web, "GET", f"/records/{ref}", tok)[1]    # why a lead is asked for the export


def test_a_collected_batch_page_shows_the_month_and_the_narrowing_but_not_the_bookkeeping(firm, web):
    ref = opened(firm)
    page = call(web, "GET", f"/records/{ref}", token(firm, "lee"))[1]
    assert "Failed reads in a row" not in page and "What was read" not in page and "Narrowed to" in page and "Month" in page
    got = read(firm, ref)
    assert got["snapshot"]["blob"] and got["fetch_failures"] == 0                       # still on the record


def test_the_batch_status_is_told_the_same_way(firm, web):
    ref = reviewed(firm)
    assert lozenges(call(web, "GET", f"/records/{ref}", token(firm, "lee"))[1])[0] == "To keep or drop"
    assert status_of_work(web, firm, "lee", ref) == ["To keep or drop"]
    decide(firm, "lee", ref, "contracts-batch", "look", "keep")
    assert lozenges(call(web, "GET", f"/records/{ref}", token(firm, "lee"))[1])[0] == "Assigning topics"
    assert status_of_work(web, firm, "lee", ref) == ["Assigning topics"]


def test_a_decision_s_dialog_tells_what_follows_from_where_the_record_is_and_no_further_back(firm, web):
    """Management review's dialogs say the edge out of it: the note and the move to SME review, then the SME's work there,
    or the submission and the move to Submitted, then the SME's recording the answer. Not the move into management review
    (the SME's edge, whose outcome the run still holds) and not management's own step again, and no one is asked to pick
    themselves for it."""
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "contracts-proposal", status="running")
    iid = item_for(firm, run, "manage")
    tok = token(firm, "mia")
    asked = lambda dlg: re.findall(r"Who does [^<*]*", dlg)
    code, dlg = call(web, "GET", f"/items/{iid}/answer?outcome=send-back", tok)
    assert code == 200
    assert re.findall(r"<li>(.*?)</li>", dlg) == ["Write the note as a comment on the proposal", "Write who sent it back", "Move to SME review",
                                                  "Improve the application, then send it to management"]
    assert asked(dlg) == []                                  # the SME is given it (assign_to), management picks no one
    code, dlg = call(web, "GET", f"/items/{iid}/answer?outcome=submitted", tok)
    assert re.findall(r"<li>(.*?)</li>", dlg) == ["Write down the submission", "Move to Submitted",
                                                  "Record the result when the agency tells you"]
    assert asked(dlg) == []
    follows = lambda o: [s.id for s in firm.engine.outcome_follows(run, firm.workflow("contracts-proposal")[0].step("manage"), o)]
    assert "send-back--to" not in follows("submitted") and "to-management--to" not in follows("send-back")


def test_the_dialogs_of_the_answer_and_of_a_withdrawal_list_the_telling_in_the_agency_s_words(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-20")
    iid = item_for(firm, run_of(firm, ref, "contracts-proposal", status="running"), "answer")
    tok = token(firm, "kim")
    lis = lambda o: re.findall(r"<li>(.*?)</li>", call(web, "GET", f"/items/{iid}/answer?outcome={o}", tok)[1])
    assert lis("accept") == ["Write down the answer", "Tell the contracts lead and managers the answer", "Move to Selected for award"]
    assert lis("reject") == ["Write down the answer", "Tell the contracts lead and managers the answer", "Move to Not selected"]
    assert lis("withdraw-submitted") == ["Say why it was withdrawn", "Tell the contracts lead it was withdrawn", "Move to Withdrawn"]


def test_the_pass_that_starts_again_after_a_send_back_is_named_for_the_send_back(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back", note="The work plan has no test step; add one.")
    moves = firm.record_activity(firm.member("lee"), ref)
    restart = [m for m in moves if m["edge"] == "start" and m["run"] == run_of(firm, ref, "contracts-proposal", status="running")["id"]]
    assert [(m["label"], m["to"]) for m in restart] == [("Sent back to the SME", "sme-review")]
    first = [m for m in moves if m["edge"] == "start" and m not in restart]
    assert [(m["label"], m["to"]) for m in first] == [("Picked from a batch", "open")]      # the first pass is still filed so
    page = call(web, "GET", f"/records/{ref}", token(firm, "lee"))[1]
    assert "Picked from a batch" not in page.split('id="activity"', 1)[-1].split("</section>", 1)[0]   # "After ..."
    labels = [m["label"] for st in firm.record_journey(firm.member("lee"), ref)["stages"] for m in st["moves"]]
    assert "Picked from a batch" not in labels and "Sent back to the SME" in labels      # History, too


def test_the_side_panel_counts_the_comments_on_the_whole_page_too(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    page = lambda: call(web, "GET", f"/records/{ref}", token(firm, "kim"))[1]
    side = lambda html: re.search(r'<aside class="comments-side".*?</aside>', html, re.S).group(0)
    assert 'Comments <span class="muted">0</span>' in side(page())
    decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back", note="The work plan has no test step; add one.")
    html = page()
    assert "Sent back to the SME: The work plan has no test step; add one." in html          # on the page, below the text
    assert 'Comments <span class="muted">1</span>' in side(html) and "1 on the whole page, below" in side(html)
    firm._live.comment(firm.member("kim"), ref, "Added it.")
    assert 'Comments <span class="muted">2</span>' in side(page())


def test_history_tells_the_next_pass_after_a_send_back_before_the_work_done_in_it(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back", note="The work plan has no test step; add one.")
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "mia"})
    stages = firm.record_journey(firm.member("lee"), ref)["stages"]
    assert [st["state"] for st in stages] == ["open", "to-keep", "sme-review", "management-review", "sme-review", "management-review"]
    again = stages[4]
    (restart,) = [m for m in again["moves"] if m["label"] == "Sent back to the SME"]
    (leave,) = [m for m in again["moves"] if m["label"] == "Send to management"]
    work = next(i for i, ln in enumerate(again["lines"]) if ln.get("title") == "Improve the application, then send it to management")
    assert restart["place"] is not None and restart["place"] <= work and leave["place"] is None   # before the work; the one that ended it last
    page = call(web, "GET", f"/records/{ref}/journey", token(firm, "lee"))[1]
    last = page.split('id="jr-s4"', 1)[1].split("</details>", 1)[0]
    assert last.index("Sent back to the SME") < last.index("Improve the application, then send it to management") \
        < last.index("Send to management")


def test_a_moves_note_is_in_history_under_the_move_and_on_the_work_it_hands_on(firm, web):
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    words = "Ready for a look. I named the Phase I analysis; team and budget still to confirm."
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "mia"}, comment=words)
    assert not comments_on(firm, ref)                                                        # a note, not a comment
    (move,) = [m for st in firm.record_journey(firm.member("lee"), ref)["stages"] for m in st["moves"]
               if m["label"] == "Send to management"]
    assert move["note"]["text"] == words and move["note"]["by"]["id"] == "kim"
    # History, under that move's line, says who wrote it
    page = call(web, "GET", f"/records/{ref}/journey", token(firm, "lee"))[1]
    note = re.search(r'<p class="jr-handnote small">(.*?)</p>', page, re.S).group(1)
    assert words in note and "Kim" in note
    assert page.index("Send to management") < page.index(words)
    # the work of the person it goes to says it
    run = run_of(firm, ref, "contracts-proposal", status="running")
    item = firm.db.items.get(item_for(firm, run, "manage"))
    assert item["assignee"] == "mia" and item["note"].startswith("Note from ") and item["note"].endswith(f": {words}")
    assert "Kim" in item["note"]
    mine = call(web, "GET", f"/items/{item['id']}", token(firm, "mia"))[1]
    assert f"Note from " in mine and words in mine and "Note: Note from" not in mine
    assert words in call(web, "GET", f"/records/{ref}", token(firm, "mia"))[1]               # on the record's page too
    # an answer with no Note leaves none on the next work, and the next pass keeps the chain: Kim's answer on it names her
    decide(firm, "mia", ref, "contracts-proposal", "manage", "send-back", note="Add a test step.")
    run = run_of(firm, ref, "contracts-proposal", status="running")
    assert firm.db.items.get(item_for(firm, run, "sme"))["note"] == ""
    decide(firm, "kim", ref, "contracts-proposal", "sme", "to-management", assign={"contracts-proposal/manage": "mia"}, comment="Added it.")
    item = firm.db.items.get(item_for(firm, run_of(firm, ref, "contracts-proposal", status="running"), "manage"))
    assert item["note"].endswith(": Added it.") and "Kim" in item["note"]
    assert [c["body"] for c in comments_on(firm, ref)] == ["Sent back to the SME: Add a test step."]   # still only the workflow's own


# ------------------------------------------------------------------------------------------- kinds of page, in the wiki's tree
def ended_for(live, who, ref, st):
    """The editor that had the body open is told its session ended (the next change it sends is refused), and a page opened
    afterwards is only watched, not edited."""
    from nova import ot
    with pytest.raises((Denied, Invalid)):
        live.submit(who, ref, "body", "late-edit-0001", st["seq"], ot.diff(st["text"], st["text"] + " late"))
    assert live.join(who, ref, "body")["mode"] == "watch"


def space_page(h, title="SBIR opportunities"):
    """The wiki space of that name."""
    return next(p for p in h.records.search("WikiSpace", limit=None) if p["name"] == title)


def wiki_reader(h, who="wes"):
    """A person who reads the wiki and the class contracts is not given to."""
    h._create_member(h.member("lee"), {"id": who, "kind": "person", "name": "Wes Reed", "roles": []})
    h.authz.write([("role:wiki-reader", "assignee", member_ref(who))])
    return h.member(who)


def test_the_batch_and_each_proposal_sit_in_the_wiki_tree_owned_by_the_space_and_the_batch(firm):
    proposed(firm)
    lee = firm.member("lee")
    space = space_page(firm)
    ref = ref_of("ContractBatch", batches(firm)[0])
    from nova import schema
    assert firm.record_type("ContractBatch").extends == "Page" and firm.record_type("ContractProposal").extends == "Page"
    assert set(firm.tree_types("WikiPage")) == set(firm.tree_types("ContractBatch")) == set(firm.tree_types("ContractProposal")) == {"WikiPage", "ContractBatch", "ContractProposal"}
    assert schema.ref_of(read(firm, ref)["owned_by"]) == ref_of("WikiSpace", space) and not read(firm, ref).get("parent")
    assert {schema.ref_of(read(firm, p)["owned_by"]) for p in map(lambda r: ref_of("ContractProposal", r), proposals(firm))} == {ref}
    got = [(d, r["title"]) for d, r in firm.tree(lee, "WikiPage")]
    batch_title = "SBIR topics: December 2026"
    assert (0, batch_title) in got and (0, "Capability statement") in got     # the space's top pages
    assert sorted(t for d, t in got if d == 1) == sorted(p["title"] for p in proposals(firm))     # each proposal one level under the batch
    assert [r["title"] for r in firm.ancestors(lee, pref(firm, "DEMO-C01-01"))] == [batch_title]
    assert set(firm.owned_directly(ref_of("WikiSpace", space))) >= {ref}
    assert firm.owner_chain(read(firm, pref(firm, "DEMO-C01-01"))) == [ref, ref_of("WikiSpace", space)]
    assert sorted(r["resourceType"] for r in firm.children(lee, ref)) == ["ContractProposal", "ContractProposal"]
    # a [[Title]] in a page reaches the batch, and the key names it
    assert firm.mention_ref(firm.record_type("WikiPage"), batch_title) == ref and firm.find_key(lee, "SBIRB-1")["ref"] == ref


def test_a_wiki_only_reader_and_the_analyst_agent_see_neither_the_batch_nor_its_proposals(firm):
    proposed(firm)
    wes, agent = wiki_reader(firm), firm.member(AGENT)
    ref = ref_of("ContractBatch", batches(firm)[0])
    prop = pref(firm, "DEMO-C01-01")
    space = ref_of("WikiSpace", space_page(firm))
    for who in (wes, agent):
        assert firm.can(who, "reader", "data_class:wiki") and not firm.can(who, "reader", "data_class:contracts")
        shown = [r["title"] for _, r in firm.tree(who, "WikiPage")]
        assert "Capability statement" in shown       # the company's pages
        assert not any(t.startswith("SBIR topics") or t.startswith("DEMO-") for t in shown)
        top = [r for d, r in firm.tree(who, "WikiPage") if d == 0]
        assert len(top) == 4 and {r["resourceType"] for r in top} == {"WikiPage"}
        assert firm.children(who, ref) == [] and firm.ancestors(who, prop) == []
        assert firm.find_key(who, "SBIRB-1") is None and firm.find_key(who, "SBIR-1") is None
        assert firm.find_key(firm.member("lee"), "SBIRB-1")["ref"] == ref
        assert {r["resourceType"] for r in firm.search_records(who, "Page", limit=None)} == {"WikiPage"}
        assert firm.count_records(who, "Page") == len(firm.search_records(who, "Page", limit=None))
        assert not [x for x in firm.linked(who, space) if x["ref"].startswith("Sbir")]
        for target in (ref, prop):
            with pytest.raises(Denied):
                firm.read_record(who, target)


def home_widgets(h, who):
    """The wiki home's widgets as the reader sees them, by title."""
    from nova import views as viewmod
    return {w["title"]: w for w in viewmod.compute(h, who, h.view("wiki-home"))}


def test_the_wiki_s_home_lists_every_kind_of_page_the_reader_may_read_each_marked_with_its_kind(firm, web):
    proposed(firm)
    lee, wes = firm.member("lee"), wiki_reader(firm)
    assert firm.check_view(firm.view("wiki-home")) == []
    batch_titles = {b["title"] for b in batches(firm)}
    for who in (lee, wes):
        w = home_widgets(firm, who)
        tree, recent = w["Spaces and pages"], w["Recently changed"]
        shown = [r["title"] for _, r in tree["tree"]]
        assert tree["total"] == len(tree["tree"]) and set(r["title"] for r in recent["rows"]) <= set(shown)
        assert "Capability statement" in shown
        if who is lee:
            assert batch_titles <= set(shown) and {p["title"] for p in proposals(firm)} <= set(shown)
            assert {r["resourceType"] for _, r in tree["tree"]} == {"WikiPage", "ContractBatch", "ContractProposal"}
        else:                                  # a wiki-only reader: no SBIR page in the tree, the count or the list
            assert not (batch_titles & set(shown)) and {r["resourceType"] for _, r in tree["tree"]} == {"WikiPage"}
            assert {r["resourceType"] for r in recent["rows"]} == {"WikiPage"}
    tok = token(firm, "lee")
    page = call(web, "GET", "/views/wiki-home", tok)[1]
    assert page.count('<span class="kind-badge">SBIR batch</span>') >= 2 and "SBIR topics: December 2026" in page
    assert '<span class="kind-badge">SBIR proposal</span>' in page
    assert re.search(r"Recently changed <span class='badge'>\d+</span>", page)
    only = call(web, "GET", "/views/wiki-home", token(firm, "wes"))[1]
    assert "SBIR topics" not in only and "kind-badge" not in only and "DEMO-" not in only and "SBIRB" not in only


def test_the_wiki_s_own_search_finds_every_kind_of_page_the_reader_may_read(firm, web):
    proposed(firm)
    wiki_reader(firm)
    lee_tok, wes_tok = token(firm, "lee"), token(firm, "wes")
    page = call(web, "GET", "/records/WikiPage?q=December", lee_tok)[1]
    assert "SBIR topics: December 2026" in page and "SBIR batch" in page and "No wiki pages match" not in page
    both = call(web, "GET", "/records/WikiPage?q=capability", lee_tok)[1]
    assert "Capability statement" in both
    found = call(web, "GET", "/records/WikiPage?q=DEMO", lee_tok)[1]
    assert all(p["title"] in found for p in proposals(firm)) and found.count("SBIR proposal") >= 2
    for q in ("December", "SBIR topics", "DEMO"):
        got = call(web, "GET", f"/records/WikiPage?q={q.replace(' ', '+')}", wes_tok)[1]
        assert "/records/ContractBatch/" not in got and "/records/ContractProposal/" not in got and "SBIRB" not in got
    assert "No wiki pages match" in call(web, "GET", "/records/WikiPage?q=December", wes_tok)[1]
    assert "Capability statement" in call(web, "GET", "/records/WikiPage?q=capability", wes_tok)[1]
    # the list as it was without words: wiki pages only, as the type's own list
    assert "SBIR topics" not in call(web, "GET", "/records/WikiPage", lee_tok)[1]


def test_a_tree_item_says_its_full_title_and_where_it_stands_to_whoever_may_read_it(firm, web):
    proposed(firm)
    wiki_reader(firm)
    space = "WikiSpace/" + space_page(firm)["id"]
    lee_tok, wes_tok = token(firm, "lee"), token(firm, "wes")
    page = call(web, "GET", f"/records/{space}", lee_tok)[1]
    states = {b["title"]: firm.record_type("ContractBatch").state_label(b["status"]) for b in batches(firm)}
    for title, state in states.items():
        assert f'title="{title} ({state})"' in page                                 # in the page's tree
    assert 'title="Capability statement (Published)"' in page
    prop = proposals(firm)[0]
    assert f'title="{firm.title(prop)} (' in call(web, "GET", f"/records/ContractBatch/{batches(firm)[-1]['id']}", lee_tok)[1]
    only = call(web, "GET", f"/records/{space}", wes_tok)[1]
    assert 'title="Capability statement (Published)"' in only
    assert "SBIR topics" not in only and "DEMO-" not in only


def test_every_kind_is_for_a_widget_of_records_of_a_type_in_a_tree_of_kinds(firm):
    from nova import views as viewmod
    says = lambda **kw: (lambda one, wrong: wrong or firm.check_view(viewmod.View(id="t", title="T", widgets=[one])))(  # noqa: E731
        *viewmod.widget({"kind": "table", "type": "WikiPage", **kw}, 0))
    assert says(every_kind=True) == [] and says() == []
    assert "every_kind is true or false" in says(every_kind="yes")[0]
    other = next(t for t in firm.record_types() if firm.record_type(t).extends is None and not firm.record_type(t).abstract
                 and t not in ("WikiPage", "ContractBatch", "ContractProposal") and firm.record_type(t).fields)
    assert "is in no tree of kinds" in says(type=other, every_kind=True)[0]


def test_the_space_is_made_when_it_is_missing_as_a_wiki_space(firm):
    settings_with(firm, space="SBIR files")
    assert not [p for p in firm.records.search("WikiSpace", limit=None) if p["name"] == "SBIR files"]
    ref = opened(firm)
    space = space_page(firm, "SBIR files")
    assert "batches sit in this space" in space["description"] and "contracts roles" in space["description"]
    from nova import schema
    assert schema.ref_of(read(firm, ref)["owned_by"]) == ref_of("WikiSpace", space) and not read(firm, ref).get("parent")
    assert read(firm, ref)["title"] == "SBIR topics: December 2026"
    # found again next time, never made twice
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("lee"), "contracts-monthly")
    assert len([p for p in firm.records.search("WikiSpace", limit=None) if p["name"] == "SBIR files"]) == 1
    second = [b for b in batches(firm) if b["period"] == "2027-01"][0]
    assert second["title"] == "SBIR topics: January 2027" and schema.ref_of(second["owned_by"]) == ref_of("WikiSpace", space)


def test_the_space_is_found_by_its_key_too(firm):
    key = firm.key_of(ref_of("WikiSpace", space_page(firm)))
    settings_with(firm, space=key)
    ref = opened(firm)
    from nova import schema
    assert schema.ref_of(read(firm, ref)["owned_by"]) == ref_of("WikiSpace", space_page(firm))
    assert len([p for p in firm.records.search("WikiSpace", limit=None) if p["name"] == "SBIR opportunities"]) == 1


def test_the_batch_s_collected_topics_are_not_shown_a_second_time_once_the_page_holds_its_table(firm, web):
    from nova import schema
    ref = reviewed(firm)
    rt, tok = firm.record_type("ContractBatch"), token(firm, "lee")
    assert schema.shows(rt, rt.field("topics"), read(firm, ref)) is True                   # nothing on the page yet: the record's own table is shown
    before = call(web, "GET", f"/records/{ref}", tok)[1]
    assert ">New topics<" in before
    decide(firm, "lee", ref, "contracts-batch", "look", "keep")
    assert schema.shows(rt, rt.field("topics"), read(firm, ref)) is False                  # it stays on the record, and is not shown again
    assert read(firm, ref)["topics"] and read(firm, ref)["topic_count"] == len(read(firm, ref)["topics"])
    after = call(web, "GET", f"/records/{ref}", tok)[1]
    assert ">New topics<" not in after and "Assign the topics" in after


@pytest.mark.parametrize("path", ["accepted", "rejected", "withdrawn"])
def test_a_proposal_that_reaches_a_final_state_is_sealed_with_its_body_and_a_live_session_ends(firm, path):
    from nova.live import live_of
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    live, kim = live_of(firm), firm.member("kim")
    st = live.join(kim, ref, "body")                                                 # the SME has the page open in the editor
    assert st["mode"] == "edit"
    if path == "withdrawn":
        decide(firm, "mia", ref, "contracts-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    else:
        decide(firm, "mia", ref, "contracts-proposal", "manage", "submitted", submitted_on="2026-12-20")
        decide(firm, "kim", ref, "contracts-proposal", "answer", {"accepted": "accept", "rejected": "reject"}[path], result_on="2027-02-01")
    assert read(firm, ref)["status"] == path
    ended_for(live, kim, ref, st)
    body = read(firm, ref)["body"]
    assert refused(lambda: firm.update_record(kim, ref, {"body": body + "\nAnd more."}), Exception)
    assert read(firm, ref)["body"] == body


def test_the_words_on_screen_are_the_video_script_s_and_the_statuses_read_as_the_owner_says(firm):
    def flow(wid):
        doc = tomllib.loads((MODULE / "workflows" / f"{wid}.toml").read_text())
        edges = {e["id"]: e for e in doc["edge"]}
        works = {w["id"]: w for st in doc["state"] for w in st.get("work", [])}
        return edges, {e: [d["title"] for d in x.get("do", [])] for e, x in edges.items()}, works
    edges, dos, works = flow("contracts-batch")
    assert [edges[e]["label"] for e in ("keep", "keep-again")] == ["Keep it", "Keep it"]
    assert dos["keep"] == dos["keep-again"] == ["Write the review on this page, with the topics table"]
    assert works["assign"]["title"] == "Assign the topics on this page, then accept the batch"
    assert dos["accept"] == ["Make a proposal for each topic assigned on this page", "Say what the batch came to"]
    assert works["look"]["title"] == "Read the review, then keep it, ask for another draft, or drop it"
    assert edges["redraft"]["label"] == "Ask for another draft" and edges["drop"]["label"] == "Drop it" and edges["accept"]["label"] == "Accept the batch"
    lb = firm._lib.assign
    assert lb.HEADING == "Assign the topics" and lb.HOW == "Put an @person in Assignee for each topic to pursue, then accept the batch."
    assert list(lb.TABLE_HEAD) == ["Topic", "Title", "Agency", "Closes", "Fit", "Recommended", "Assignee"]
    edges, dos, works = flow("contracts-proposal")
    assert [edges[e]["label"] for e in ("keep", "keep-again")] == ["Keep it", "Keep it"]
    assert dos["keep"] == dos["keep-again"] == ["Write the application on this page"]
    assert dos["drop"] == dos["drop-again"] == ["Write an outline on this page to write in"]
    assert works["read"]["title"] == "Read the draft application, then keep it, ask for another draft, or drop it"
    assert works["sme"]["title"] == "Improve the application, then send it to management" and edges["to-management"]["label"] == "Send to management"
    assert works["manage"]["title"] == "Review the proposal for management, then submit it or send it back"
    assert edges["send-back"]["label"] == "Send back to the SME" and dos["send-back"][0] == "Write the note as a comment on the proposal"
    assert edges["submitted"]["label"] == "Submitted to the agency" and works["answer"]["title"] == "Record the result when the agency tells you"
    assert [edges[e]["label"] for e in ("accept", "reject")] == ["Selected for award", "Not selected"]
    assert all(dos[e] == ["Say why it was withdrawn", "Tell the contracts lead it was withdrawn"] or dos[e][-1] == "Tell the contracts lead it was withdrawn"
               for e in ("withdraw-draft", "withdraw-sme", "withdraw-mgmt", "withdraw-submitted"))
    words = lambda t, ids: [firm.record_type(t).state_label(i) for i in ids]   # noqa: E731
    assert words("ContractProposal", ["open", "redrafting", "sme-review", "management-review", "submitted", "accepted", "rejected", "withdrawn"]) == [
        "Drafting", "Being redrafted", "SME review", "Management review", "Submitted", "Selected for award", "Not selected", "Withdrawn"]
    assert words("ContractBatch", ["pending", "drafting", "redrafting", "to-load", "under-review", "closed"]) == [
        "Collecting topics", "Being reviewed", "Being redrafted", "Waiting for the export", "Assigning topics", "Closed"]
    assert firm.record_type("ContractProposal").field("body")["label"] == "Application" and firm.record_type("ContractBatch").field("body")["label"] == "Review"
    assert firm.record_type("ContractBatch").field("keeper")["label"] == "Lead"



def test_the_upgrade_gives_an_older_batch_and_proposal_their_owner_and_keeper(firm):
    proposed(firm)
    actor = {"id": "hub", "kind": "automation", "name": "Nova", "status": "active"}
    ref = ref_of("ContractBatch", batches(firm)[0])
    sub = [ref_of("ContractProposal", p) for p in proposals(firm)]
    for r in [ref, *sub]:      # as version 5 stored them: no owner reference, the keeper called owner
        row = {k: v for k, v in read(firm, r).items() if k != "owned_by"}
        row["owner"] = row.pop("keeper", "lee")
        firm.records.update(*r.split("/", 1), row)
    firm.upgrade_state = {}
    got = firm.pack.upgrades["contracts-6-owners"](firm, actor)
    assert sorted(got["records_owned"]) == sorted([ref, *sub]) and got["more"] is False
    from nova import schema
    batch = read(firm, ref)
    assert "owner" not in batch and batch["keeper"] == "lee" and schema.ref_of(batch["owned_by"]).startswith("WikiSpace/")
    assert all(schema.ref_of(read(firm, r)["owned_by"]) == ref for r in sub)
