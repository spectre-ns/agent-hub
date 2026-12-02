"""Custom agents on chosen documents (``nova/sources.py``): a policy owner proposes one, another approves it, and only
then is there an agent to talk to. It answers from the sources it was approved with and nothing else.

What is shown here: what is read from files (a PDF's pages, headings, long documents) and how passages are ranked; that
a passage reaches a conversation only if the person asking may read its source *now* (two people, a private project,
access taken away after the index was built, a source retired or gone); the authority (policy owners only, a different
one approves, the agent does not exist before); that a document agent is guarded to write nothing, take no work and
run on the premises; that what documents say reaches the model framed as content; and the pages."""

import json
import time

import pytest

from conftest import M, snapshot_hub
from nova import filetext, mcp, sources
from nova.chat import chat_of
from nova.hub import Denied, Invalid, NotFound, member_ref
from nova.models import ModelGateway
from nova.web.server import App
from pdfs import make_pdf
from test_web import token

SOPHIE, DANIEL, ETHAN, CHLOE, JACOB = "sophie", "daniel", "ethan", "chloe", "jacob"
PURPOSE = "Answer questions about how OpenTeams works, from the handbook and the pages chosen for you, and say so when they do not cover a question."


@pytest.fixture
def team(monkeypatch):
    """OpenTeams as its demo leaves it: Sophie and Daniel are its policy owners; the Lakeshore project is private to
    Priya, Ethan and Hannah."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("src:openteams", "openteams", lambda h: h.install("openteams", demo=True))


def page(hub, title, body, by=SOPHIE):
    return f"WikiPage/{hub.create_record(hub.member(by), 'WikiPage', {'title': title, 'body': body})['id']}"


def handbook(hub, pages=None, by=SOPHIE):
    """A controlled document whose text is its PDF."""
    pages = pages or [["OpenTeams employee handbook", "Version 3, for everyone who works here.", "Read it in your first week."],
                      ["Working hours", "The office is open from nine to five, Monday to Friday.",
                       "Nobody is expected to answer messages outside those hours."],
                      ["Vacation", "Every full-time employee gets twenty days of paid vacation a year.",
                       "Vacation is requested in the Leave tool at least two weeks ahead."]]
    pdf = make_pdf(pages)
    att = hub.add_file(hub.member(by), "Document", pdf, "Handbook.pdf", "application/pdf")
    rec = hub.create_record(hub.member(by), "Document", {"title": "Employee handbook", "number": "HB-001", "file": att})
    return f"Document/{rec['id']}"


def lake_story(hub):
    """A story in the private Lakeshore project, with a description only its people may read."""
    proj = next(p for p in hub.records.search("Project") if p.get("code") == "LAKE")
    s = next(r for r in hub.records.search("Story", limit=50) if r["project"]["reference"] == f"Project/{proj['id']}")
    ref = f"Story/{s['id']}"
    hub.update_record(hub.member("priya"), ref, {"description": "Lakeshore cutover happens on the weekend of the "
                                                               "fourteenth; the rollback codeword is marmalade."})
    return ref, proj


def propose(hub, srcs, by=SOPHIE, name="Handbook helper", roles=("everyone",), **kw):
    return hub.propose_custom_agent(hub.member(by), {"name": name, "instructions": PURPOSE, "sources": srcs,
                                                     "talk_roles": list(roles), "model": "standin", **kw}, "for staff")


def approve(hub, aid, by=DANIEL, version=1):
    return hub.approve_custom_agent(hub.member(by), aid, version)


def made(hub, srcs, **kw):
    row = propose(hub, srcs, **kw)
    approve(hub, row["agent_id"])
    return row["agent_id"]


def finds(hub, aid, person, q, **kw):
    return sources.search(hub, hub.member(person), aid, q, **kw)["hits"]


# ----------------------------------------------------------------------------------------------- what is read
def test_a_pdf_is_read_by_page_a_document_by_heading_and_a_long_one_in_passages():
    pdf = make_pdf([[f"Page {n} words about topic{n}"] for n in range(1, 61)])
    got = filetext.blocks_of(pdf, "long.pdf")
    assert got["pages"] == 60 and not got["cut"] and got["blocks"][-1]["page"] == 60  # beyond text_of's 50 pages
    pas = sources.passages([{**b, "level": 0} for b in got["blocks"]])
    assert pas[0]["where"].startswith("pp. 1") and pas[-1]["where"].endswith("60")
    assert all(len(p["text"]) <= sources.MAX_PASSAGE for p in pas)
    md = filetext.markdown_blocks("# Leave\n\nSick days are five.\n\n## Vacation\n\n" + "Twenty days. " * 120
                                  + "\n\n## Parental\n\nFifty-two weeks.\n")
    pas = sources.passages([{**b, "page": None} for b in md])
    wheres = [p["where"] for p in pas]
    assert wheres[0] == "Leave" and any(w == "Leave > Vacation" for w in wheres) and wheres[-1] == "Leave > Parental"
    assert all(len(p["text"]) <= sources.MAX_PASSAGE + 20 for p in pas)  # a long paragraph is cut at sentences
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/'
                                        'main"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Hours'
                                        '</w:t></w:r></w:p><w:p><w:r><w:t>Nine to five.</w:t></w:r></w:p></w:body>'
                                        '</w:document>')
    docx = filetext.blocks_of(b.getvalue(), "hours.docx")
    assert [(x["level"], x["text"]) for x in docx["blocks"]] == [(1, "Hours"), (0, "Nine to five.")]
    assert filetext.blocks_of(b"\x89PNG\r\n\x1a\n" + b"0" * 50, "pic.png") is None  # a picture has no words


def test_passages_are_ranked_by_bm25_and_a_question_the_sources_do_not_cover_finds_none(team):
    h = team
    a = page(h, "Vacation", "# Vacation\n\nEvery employee gets twenty days of paid vacation a year. Request it in the Leave tool.")
    b = page(h, "Offices", "# Offices\n\nThe Toronto office is on the fourth floor. The kitchen is shared.")
    c = page(h, "Expenses", "# Expenses\n\nSubmit expenses within thirty days with receipts attached.")
    aid = made(h, [f"record:{x}" for x in (a, b, c)])
    top = finds(h, aid, SOPHIE, "how many vacation days do employees get?")
    assert top and top[0]["ref"] == a and "twenty days" in top[0]["text"]
    assert finds(h, aid, SOPHIE, "when must expenses be submitted")[0]["ref"] == c
    assert finds(h, aid, SOPHIE, "what is the sabbatical policy for contractors") == []  # not covered: nothing
    assert finds(h, aid, SOPHIE, "the of and") == []  # nothing but common words
    assert sources.tokens("Vacations") == sources.tokens("vacation") and sources.tokens("Café") == ["cafe"]


def test_a_changed_source_is_read_again_by_its_content_hash(team):
    h = team
    a = page(h, "Parking", "Parking is free for staff in the north lot.")
    aid = made(h, [f"record:{a}"])
    assert finds(h, aid, SOPHIE, "parking lot")
    before = h.db.source_passages.count({"ref": a})
    h.update_record(h.member(SOPHIE), a, {"body": "Parking costs ten dollars a day in the south garage."})
    assert not finds(h, aid, SOPHIE, "free north lot")
    assert finds(h, aid, SOPHIE, "south garage dollars")[0]["ref"] == a
    assert h.db.source_passages.count({"ref": a}) == before  # replaced, not added to
    row = h.db.source_docs.get(f"{a}#body")
    h.update_record(h.member(SOPHIE), a, {"body": "Parking costs ten dollars a day in the south garage."})  # same text
    assert h.db.source_docs.get(f"{a}#body")["hash"] == row["hash"]


def test_a_pdf_answers_with_its_page(team):
    h = team
    hb = handbook(h)
    aid = made(h, [f"record:{hb}"])
    hit = finds(h, aid, CHLOE, "how many days of vacation")[0]
    assert hit["title"] == "Handbook.pdf" and hit["where"] == "p. 3" and "twenty days" in hit["text"]
    assert finds(h, aid, CHLOE, "office hours nine")[0]["where"] == "p. 2"


# ----------------------------------------------------------------------------------------------- authority
def test_only_a_policy_owner_proposes_and_a_different_one_approves_and_only_then_is_there_an_agent(team):
    h = team
    a = page(h, "Handbook page", "Staff get twenty days of vacation.")
    with pytest.raises(Denied):  # a person who is not a policy owner
        propose(h, [f"record:{a}"], by=ETHAN)
    with pytest.raises(Denied):  # an agent never proposes
        h.propose_custom_agent(h.member("projects-agent"), {"name": "x", "instructions": PURPOSE * 2,
                                                            "sources": [f"record:{a}"], "talk_roles": ["everyone"]})
    row = propose(h, [f"record:{a}"])
    aid = row["agent_id"]
    assert aid == "docs-handbook-helper" and row["status"] == "proposed" and row["sponsor"] == SOPHIE
    assert not h.db.members.exists({"_id": aid})  # no agent yet: nobody can talk to it
    assert aid not in {x["id"] for x in chat_of(h).agents(h.member(CHLOE))}
    with pytest.raises(NotFound):
        chat_of(h).start(h.member(SOPHIE), aid)
    with pytest.raises(Denied, match="does not approve"):  # the one who proposed it
        approve(h, aid, by=SOPHIE)
    with pytest.raises(Denied):  # not a policy owner
        approve(h, aid, by=ETHAN)
    assert [w["what"] for w in h.waiting_approvals(h.member(DANIEL))][0].startswith("The agent Handbook helper")
    assert h.waiting_approvals(h.member(SOPHIE)) == []
    ag = approve(h, aid)
    assert ag["kind"] == "agent" and ag["status"] == "active" and ag["sponsor"] == SOPHIE and ag["roles"] == []
    assert ag["profile"] == {"model": "standin", "max_risk": "low", "skills": []}
    assert h.is_document_agent(ag) and not h.is_web_agent(ag) and h.is_answer_only(ag)
    assert aid in {x["id"] for x in chat_of(h).agents(h.member(CHLOE))}
    kinds = [e["action"] for e in h.track.trusted({"subject": member_ref(aid)}, sort=[("seq", 1)])]
    assert "agent.source_proposed" in kinds and "agent.source_approved" in kinds and "member.added" in kinds
    ev = next(e for e in h.track.trusted({"action": "agent.source_approved"}))
    assert ev["actor"] == DANIEL and ev["data"]["asked_by"] == SOPHIE and ev["signature"]


def test_changing_its_instructions_or_sources_is_a_new_proposal_and_the_old_stays_in_force(team):
    h = team
    a, b = page(h, "One", "First page words."), page(h, "Two", "Second page words.")
    aid = made(h, [f"record:{a}"])
    with pytest.raises(Invalid, match="nothing to propose"):
        h.propose_custom_agent(h.member(SOPHIE), {"name": "Handbook helper", "instructions": PURPOSE,
                                                  "sources": [f"record:{a}"], "talk_roles": ["everyone"]}, agent_id=aid)
    row = h.propose_custom_agent(h.member(DANIEL), {"name": "Handbook helper", "instructions": PURPOSE + " Be brief.",
                                                    "sources": [f"record:{a}", f"record:{b}"],
                                                    "talk_roles": ["everyone"]}, "add the second page", agent_id=aid)
    assert row["version"] == 2 and row["based_on"] == 1
    assert [x["sources"] for x in [sources.active_version(h, aid)]] == [[{"kind": "record", "ref": a}]]  # still v1
    assert finds(h, aid, CHLOE, "second page words") == []
    with pytest.raises(Denied):
        h.approve_custom_agent(h.member(DANIEL), aid, 2)  # the proposer
    h.approve_custom_agent(h.member(SOPHIE), aid, 2)
    assert finds(h, aid, CHLOE, "second page words")[0]["ref"] == b
    assert [v["status"] for v in h.custom_agent_versions(aid)] == ["active", "retired"]
    # a proposal can be withdrawn by its author or declined by a policy owner, and then cannot be approved
    r3 = h.propose_custom_agent(h.member(DANIEL), {"name": "Handbook helper", "instructions": PURPOSE + " Be formal.",
                                                   "sources": [f"record:{a}"], "talk_roles": ["everyone"]}, agent_id=aid)
    h.withdraw_custom_agent(h.member(SOPHIE), aid, r3["version"], "no")
    with pytest.raises(Invalid):
        h.approve_custom_agent(h.member(SOPHIE), aid, r3["version"])


def test_a_model_off_the_premises_is_refused_when_it_is_proposed_and_after(team):
    h = team
    a = page(h, "One", "First page words.")
    with pytest.raises(Invalid, match="off the premises"):
        propose(h, [f"record:{a}"], model="anthropic/claude-sonnet-4")
    aid = made(h, [f"record:{a}"])
    with pytest.raises(Invalid, match="off the premises"):  # nor later, by the profile's own proposal
        h.propose_agent_profile(h.member(SOPHIE), aid, {"model": "anthropic/claude-sonnet-4"})
    with pytest.raises(Invalid):
        h.propose_agent_profile(h.member(SOPHIE), aid, {"direct_writes": True})


def test_the_creator_adds_only_what_they_may_read_and_the_approver_still_sees_the_whole_list(team):
    h = team
    ref, proj = lake_story(h)
    with pytest.raises(Invalid, match="not a record you may read"):  # Daniel is no one of the Lakeshore project
        propose(h, [f"record:{ref}"], by=DANIEL)
    with pytest.raises(Invalid, match="may not read"):  # nor all stories, which hold a private one
        propose(h, ["type:Story"], by=DANIEL)
    ok = propose(h, [f"record:{ref}"], by=SOPHIE)  # the managing director sees every project
    assert ok["sources"] == [{"kind": "record", "ref": ref}]
    app = App(h)
    st, _, body = app.handle("GET", f"/agents/{ok['agent_id']}", {"authorization": f"Bearer {token(h, DANIEL)}"}, b"")
    page_ = body.decode()
    assert st == 200 and ref in page_ and "Approve" in page_  # Daniel, who may not read it, still sees it listed
    assert "marmalade" not in page_  # and never its words


# ----------------------------------------------------------------------------------------------- the pages
def _get(app, path, who, hub):
    st, _, body = app.handle("GET", path, {"authorization": f"Bearer {token(hub, who)}"}, b"")
    return st, body.decode()


def _post(app, path, who, hub, form):
    import urllib.parse
    st, hd, body = app.handle("POST", path, {"authorization": f"Bearer {token(hub, who)}",
                                              "content-type": "application/x-www-form-urlencoded"},
                              urllib.parse.urlencode(form, doseq=True).encode())
    return st, hd, body.decode()


def test_the_pages_are_for_policy_owners_and_what_was_typed_is_escaped(team):
    h = team
    app = App(h)
    for who in (ETHAN, CHLOE):
        assert _get(app, "/agents/new", who, h)[0] == 403 and _get(app, "/agents", who, h)[0] == 403
    st, body = _get(app, "/agents/new", SOPHIE, h)
    assert st == 200 and "Propose the agent" in body and 'name="instructions"' in body and "standin" in body
    bad = "<script>alert(1)</script>"
    a = page(h, "Notes <b>bold</b>", "Some words about notes.")
    st, hd, out = _post(app, "/agents/new", SOPHIE, h, {
        "action": "propose", "name": f"Notes {bad}", "title": bad, "instructions": f"Answer from the notes. {bad} " * 2,
        "src": [f"record:{a}"], "roles": ["everyone"], "model": "standin", "note": bad})
    assert st in (302, 303), out[:300]
    aid = h.custom_agents()[0]
    st, rev = _get(app, f"/agents/{aid}", DANIEL, h)
    assert st == 200 and bad not in rev and "&lt;script&gt;" in rev and "Notes &lt;b&gt;bold&lt;/b&gt;" in rev
    assert "Approve version 1" in rev and "Nobody can talk with it" in rev
    st, rev = _get(app, f"/agents/{aid}", SOPHIE, h)  # the proposer may withdraw it, and not approve it
    assert "Approve version" not in rev and "Withdraw" in rev
    st, hd, out = _post(app, f"/agents/{aid}/approve", SOPHIE, h, {"version": "1"})
    assert st == 403
    st, hd, out = _post(app, f"/agents/{aid}/approve", DANIEL, h, {"version": "1"})
    assert st in (302, 303) and h.db.members.exists({"_id": aid})
    assert h.db.source_passages.count({"ref": a}) >= 1  # read into the index when it was approved
    # a form with an error keeps what was typed and says why
    st, hd, out = _post(app, "/agents/new", SOPHIE, h, {"action": "propose", "name": "Another", "instructions": "x" * 30,
                                                          "src": ["record:WikiPage/none"], "roles": ["everyone"]})
    assert st == 422 and "not a record you may read" in out and 'value="Another"' in out
    st, hd, out = _post(app, "/agents/new", SOPHIE, h, {"action": "find", "q": "notes", "name": "Typed"})
    assert st == 200 and "Notes &lt;b&gt;bold&lt;/b&gt;" in out and 'value="Typed"' in out


def test_the_approver_sees_the_whole_source_list_and_never_its_words(team):
    h = team
    ref, proj = lake_story(h)
    row = propose(h, [f"record:{ref}", "type:WikiPage"], by=SOPHIE)
    app = App(h)
    st, page_ = _get(app, f"/agents/{row['agent_id']}", DANIEL, h)  # Daniel is not on the Lakeshore project
    assert st == 200 and f"record:{ref}" in page_ and "you may not read it" in page_ and "All wiki pages" in page_
    assert "marmalade" not in page_ and "Lakeshore cutover" not in page_
