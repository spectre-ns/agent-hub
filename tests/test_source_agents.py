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
    s = next(r for r in hub.records.search("Story", limit=50) if r["project"]["reference"] == proj["id"])
    ref = f"Story/{s['id']}"
    hub.update_record(hub.member(SOPHIE), ref, {"description": "Lakeshore cutover happens on the weekend of the "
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
