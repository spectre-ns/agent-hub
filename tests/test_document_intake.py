"""Accounting office 1.13: a client sends everything for their return, and the hub sorts it.

Each file sent is a document received (ReceivedDocument), sorted by its pages (document-intake): one already on file
is rejected; each slip, receipt or notice in it becomes a slip of its own, of its own pages of the file, which
slip-intake reads; a statement is kept for the books. A PDF whose pages have words is sorted from them, in code; a scan
of several pages by the documents agent, from what its models read of each page here; one that cannot be read here,
by a person. What the agent read of a slip is held, for a person, when the slip names someone else, carries another's
SIN, is for a year the firm is not doing, or is already on file: the model is not asked again to read it otherwise."""

import io
import zlib

import pytest

from conftest import quiet
from test_accounting_office import IMPORTER, LATE_T5, T4, _answers_on_ollama, _refused, _run_on, _signed_up
from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub
from practicehub import filetext
from practicehub.agents.runner import run_all_local
from practicehub.fields import FOR_A_PERSON
from practicehub.hub import Invalid

STATEMENT_1 = ("Scotiabank Chequing Account Statement\nStatement period: January 1 to January 31, 2025\n"
               "Account holder: Sarah MacNeil\nOpening balance: 1,200.00\nDeposit, payroll 2,150.00")
STATEMENT_2 = "Scotiabank Chequing, page 2\nGroceries 182.40\nRent 1,500.00\nClosing balance: 1,667.60"
GRAY = ("/Width 40 /Height 30 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode",
        zlib.compress(bytes(range(40)) * 30))


def _pdf(*texts) -> bytes:
    """A PDF of the pages of each text, in order: what a client saves of several slips at once."""
    from pypdf import PdfReader, PdfWriter
    out = PdfWriter()
    for t in texts:
        for page in PdfReader(io.BytesIO(_slip_pdf(t))).pages:
            out.add_page(page)
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def _slip_pdf(text):
    from practicehub import pdf
    head, *rest = text.split("\n")
    return pdf.render(head, "\n\n".join(rest))


def _send(firm, cref, data, name, ctype="application/pdf"):
    """The client sends a file on the portal: a document received about them, today, which document-intake sorts."""
    who = firm.member("client-portal")
    f = firm.add_file(who, "ReceivedDocument", data, name, ctype)
    return "ReceivedDocument/" + firm.create_record(who, "ReceivedDocument", {
        "client": cref, "status": "received", "source": "portal", "file": f,
        "received_on": firm.engine.now().date().isoformat()})["id"]


def _read(firm, ref):
    return firm.records.read(*ref.split("/"))


def _open_item(firm, ref, wid, step):
    return firm.db.items.find_one({"run_id": _run_on(firm, ref, wid)["id"], "step_id": step,
                                   "status": {"$in": ["open", "claimed"]}})


def test_a_pdf_of_several_slips_is_sorted_by_its_words_into_a_slip_of_each_and_its_statement_asked_for(firm):
    """Four pages: a T4, a T5, and a bank statement of two pages. The hub sorts them by their words, here: a slip of
    each slip, of its own page of the file (a PDF of one page), naming the document it came from. Each slip is then
    read by the documents agent, as any slip is. The statement's lines give no dates, so it cannot be read: it is an
    unread statement of the account and period it gives, for which the client is asked for the bank's export."""
    cref = _signed_up(firm)
    ref = _send(firm, cref, _pdf(T4, LATE_T5, STATEMENT_1, STATEMENT_2), "everything 2025.pdf")
    run_all_local(firm, log=quiet)
    doc = _read(firm, ref)
    assert (doc["status"], doc["pages"]) == ("sorted", 4)
    t4, t5 = doc["slips"]
    key = firm.key_of(ref)
    (st,) = doc["statements"]
    assert doc["parts"].splitlines() == [f"1: T4 → {firm.key_of(t4)}", f"2: T5 → {firm.key_of(t5)}",
                                         f"3-4: statement, not read (no line of it has both a date and an amount) → "
                                         f"{firm.key_of(st)}"]
    unread = _read(firm, st)
    assert (unread["status"], unread["institution"], unread["period_from"], unread["period_to"], unread["year"],
            unread["lines"]) == ("unread", "Scotiabank", "2025-01-01", "2025-01-31", 2025, [])
    assert unread["checked"].startswith("Not read: no line of it has both a date and an amount. Its lines are not")
    for sref, page, kind, words in ((t4, 1, "T4", "Harbour Logistics"), (t5, 2, "T5", "Scotiabank")):
        slip = _read(firm, sref)
        data, _ = firm.read_file(firm.member("sophie"), sref, slip["file"]["blob"])
        assert filetext.pdf_page_count(data) == 1 and words in slip["text"]
        assert slip["file"]["name"] == f"everything 2025 p{page}.pdf" and slip["file"]["blob"] != doc["file"]["blob"]
        assert (slip["document"], slip["source"], slip["note"]) == (ref, "portal",
                                                                    f"Page {page} of {key}, sorted as {kind}.")
        assert (slip["status"], slip["slip_type"]) == ("extracted", kind)
        parent = _run_on(firm, sref, "slip-intake")["ctx"]["run"]["parent"]
        assert parent == _run_on(firm, ref, "document-intake")["id"]
    assert firm.pack.module._summary_doc(doc) == "2 slip(s) made of it"


def test_the_same_file_sent_again_is_rejected_as_already_on_file(firm):
    """The client sends their T4, then the same file again (a second tap, a week later): the second is the same bytes
    as the first, on file already, and goes no further. A different file is sorted as any other."""
    cref = _signed_up(firm)
    data = _slip_pdf(T4)
    first = _send(firm, cref, data, "t4.pdf")
    run_all_local(firm, log=quiet)
    (slip,) = _read(firm, first)["slips"]
    again = _send(firm, cref, data, "T4 (1).pdf")
    run_all_local(firm, log=quiet)
    doc = _read(firm, again)
    assert (doc["status"], doc["duplicate_of"]) == ("rejected", first)
    assert doc["note"] == f"The same file as {firm.key_of(first)}, already on file: not sorted again."
    assert not doc.get("slips") and firm.pack.module._summary_doc(doc) == "already on file"
    other = _send(firm, cref, _slip_pdf(LATE_T5), "t5.pdf")
    run_all_local(firm, log=quiet)
    assert _read(firm, other)["status"] == "sorted" and _read(firm, other)["slips"][0] != slip


def test_a_photo_or_a_page_of_one_is_one_part_read_as_a_slip(firm):
    """A photo of a slip, or a PDF of one page, is one part: the slip is the whole file, read as any slip is."""
    mod = firm.pack.module
    cref = _signed_up(firm)
    photo = _send(firm, cref, mod.blurred_photo(), "IMG_0412.png", "image/png")
    run_all_local(firm, log=quiet)
    doc = _read(firm, photo)
    (sref,) = doc["slips"]
    assert (doc["status"], doc["pages"], doc["parts"]) == ("sorted", 1, f"1: document → {firm.key_of(sref)}")
    slip = _read(firm, sref)
    assert slip["file"] == doc["file"] and slip["note"] == f"The whole of {firm.key_of(photo)}, sorted as document."


class PageReader:
    """Stands for Ollama: GLM-OCR reading each page of a scan, and the documents agent's model sorting it from what
    was read (then escalating each slip it is asked to read: this test is about the sorting)."""
    external = False

    def __init__(self, pages, answer):
        self.pages, self.answer, self.reads, self.asked = pages, answer, [], []

    def read(self, model, prompt, pictures, ctx):
        self.reads.append((model, pictures[0].get("page"), ctx["keys"]))
        return "{}" if ctx["keys"] else self.pages[(pictures[0].get("page") or 1) - 1]

    def __call__(self, model, system, prompt, schema, ctx, pictures=(), thinking=None):
        self.asked.append((model, ctx["step"]["id"], prompt, list(pictures)))
        if ctx["step"]["id"] == "sort" and self.answer:
            got, self.answer = self.answer, None
            return {"answer": got, "escalate": False, "reason": "sorted"}
        return {"answer": {}, "escalate": True, "reason": "not in this test"}


def test_a_scan_of_several_pages_is_sorted_by_the_documents_agent_from_what_was_read_of_it_here(firm):
    """Three scanned pages, no words: the hub cannot sort them by their words, so the documents agent does. Its
    reading model reads each page, here, and its model sorts the pages from those words, page by page, shown no
    picture. The words read are kept on the document as read; each part that is a slip is a slip of its own."""
    from practicehub.models import ModelGateway
    from test_scans import scanned_pdf
    _answers_on_ollama(firm)
    cref = _signed_up(firm)
    ref = _send(firm, cref, scanned_pdf([GRAY, GRAY, GRAY]), "scan.pdf")
    words = ["T4 Statement of Remuneration Paid\nYear 2025\nEmployee's name MACNEIL SARAH\nEmployment income 14 "
             "64,500.00", "T5 Statement of Investment Income\nYear 2025\nRecipient SARAH MACNEIL\nBox 13 8,000.00",
             "Instructions for the recipient: keep this slip with your records"]
    r = PageReader(words, {"parts": ["1: T4", "2-3: T5"], "summary": "A T4, and a T5 with its instructions."})
    gw = ModelGateway(firm)
    gw.backends["ollama"] = r
    run_all_local(firm, gw, log=quiet)
    assert r.reads[:3] == [("glm-ocr", 1, None), ("glm-ocr", 2, None), ("glm-ocr", 3, None)]
    model, step, prompt, shown = r.asked[0]
    assert (model, step, shown) == ("qwen3.5:4b", "sort", []) and "read for you, here: scan.pdf" in prompt
    assert "[page 2]" in prompt and "T5 Statement of Investment Income" in prompt
    doc = _read(firm, ref)
    t4, t5 = doc["slips"]
    assert (doc["status"], doc["pages"]) == ("sorted", 3)
    assert doc["text"] == "\n\n".join(f"[page {n}]\n{w}" for n, w in enumerate(words, 1))
    assert doc["parts"].splitlines() == [f"1: T4 → {firm.key_of(t4)}", f"2-3: T5 → {firm.key_of(t5)}"]
    pages = {s: filetext.pdf_page_count(firm.read_file(firm.member("sophie"), s, _read(firm, s)["file"]["blob"])[0])
             for s in (t4, t5)}
    assert pages == {t4: 1, t5: 2}
    assert _read(firm, t5)["note"] == f"Pages 2-3 of {firm.key_of(ref)}, sorted as T5."


def test_a_scan_the_agent_cannot_sort_goes_to_a_person_who_sorts_it(firm):
    """The stand-in for the documents agent has no words to sort a scan from: it escalates, and a person (who sees
    the file) says what is on which page. A person may leave a part for the slip's reading to say what it is."""
    from test_scans import scanned_pdf
    cref = _signed_up(firm)
    ref = _send(firm, cref, scanned_pdf([GRAY, GRAY]), "scan.pdf")
    run_all_local(firm, log=quiet)
    assert _read(firm, ref)["status"] == "sorting"
    item = _open_item(firm, ref, "document-intake", "sort")
    assert item["persons_only"]
    ethan = firm.member("ethan")
    with _refused("page 2 is in no part"):
        firm.engine.complete(ethan, item["id"], {"parts": ["1: T4"], "summary": "A T4."})
    firm.engine.complete(ethan, item["id"], {"parts": ["1: T4", "2: document"], "summary": "A T4 and a receipt."})
    doc = _read(firm, ref)
    assert doc["status"] == "sorted" and len(doc["slips"]) == 2


def test_a_pdf_of_words_and_pictures_is_sorted_by_hand_or_rejected_with_why(firm):
    """A PDF whose first page has words and whose second is a scan: neither its words nor the agent's reading say
    what all of it is, so a person sorts it, by hand. One that is not the client's is rejected, with why."""
    from test_scans import scanned_pdf
    cref = _signed_up(firm)
    ref = _send(firm, cref, scanned_pdf([None, GRAY]), "mixed.pdf")
    run_all_local(firm, log=quiet)
    doc = _read(firm, ref)
    assert doc["status"] == "by-hand"
    assert doc["note"] == "To sort by hand: page 2 is a picture, and the rest have words: a person sorts it."
    item = _open_item(firm, ref, "document-intake", "hand")
    firm.engine.complete(firm.member("ethan"), item["id"], {"parts": ["1-2: T4"], "summary": "One T4, two pages."})
    doc = _read(firm, ref)
    (sref,) = doc["slips"]
    assert doc["status"] == "sorted" and _read(firm, sref)["file"] == doc["file"]
    other = _send(firm, cref, scanned_pdf([None, GRAY, GRAY]), "neighbour.pdf")
    run_all_local(firm, log=quiet)
    with pytest.raises(Invalid, match="Why it was rejected"):
        firm.update_record(firm.member("ethan"), other, {"status": "rejected"})
    firm.update_record(firm.member("ethan"), other, {"status": "rejected",
                                                     "rejected_because": "The neighbour's T4: sent back to them."})
    doc = _read(firm, other)
    assert (doc["status"], doc["rejected_because"]) == ("rejected", "The neighbour's T4: sent back to them.")
    assert _open_item(firm, other, "document-intake", "hand") is None


def _doc_ctx(pages, text=""):
    return {"context": {"record:client-documents": [{"pages": pages, "text": text}]}}


AGENT = {"by": {"kind": "agent", "id": "documents-agent"}}
PERSON = {"by": {"kind": "person", "id": "ethan"}}


def test_the_parts_are_every_page_once_in_order_and_an_agent_sorts_only_what_was_read(firm):
    """The guard on a sorting: parts written as parts, of a kind a part is, every page in one, in order, to the last.
    An agent says what each part is (``document`` is the hub's word for one it did not sort), and sorts only pages
    whose words it was given: a page not read here is for a person, at once."""
    guard = firm.pack.module.guard_document_sort
    read = "[page 1]\nT4\n\n[page 2]\nT5\n\n[page 3]\nmore"

    def problems(parts, by=AGENT, pages=3, text=read):
        return guard({"parts": parts, "text": text}, {**_doc_ctx(pages), **by})
    assert problems(["1: T4", "2-3: T5"]) == []
    assert problems(["1: T4", "3: T5"]) == ["page 2 is in no part: every page is in one"]
    assert "page 2 is in two parts: each page is in one, in order" in problems(["1-2: T4", "2-3: T5"])
    assert problems(["1-4: statement"]) == ["the document has 3 page(s), and the parts go to page 4"]
    assert problems(["1: T4"]) == ["pages 2-3 are in no part: every page is in one, to the last"]
    assert problems([]) == ["say what is on which pages: one part a line (1: T4)"]
    assert "is not a part" in problems(["T4 on page one", "2-3: T5"])[0]
    assert "'W2' is not a kind of part" in problems(["1: W2", "2-3: T5"])[0]
    assert "its pages run backwards" in problems(["3-1: T4"])[0]
    assert "'document' is the hub's word" in problems(["1: document", "2-3: T5"])[0]
    assert problems(["1: document", "2-3: T5"], PERSON) == []
    unread = problems(["1: T4", "2-3: T5"], text="[page 1]\nT4\n\n[page 3]\nmore")
    assert unread == [f"{FOR_A_PERSON}page 2 of 3 could not be read here, so the document is sorted by a person, who "
                      f"sees the file"]
    assert problems(["1: T4", "2-3: T5"], PERSON, text="") == [], "a person sees the file"


def test_pages_are_sorted_by_their_words_only_when_their_words_say_what_each_is(firm):
    mod = firm.pack.module
    t4, t5 = T4, LATE_T5
    assert mod.sort_by_words([t4, "Instructions: keep this slip"]) == [(1, 2, "T4")]
    assert mod.sort_by_words([t4, t4]) == [(1, 1, "T4"), (2, 2, "T4")], "two slips, two parts"
    assert mod.sort_by_words([STATEMENT_1, STATEMENT_2, t5]) == [(1, 2, "statement"), (3, 3, "T5")]
    assert mod.sort_by_words(["Cover letter", t4]) is None, "a first page that says nothing"
    assert mod.sort_by_words([t4, "Total 1,234.56"]) is None, "amounts that say nothing of what they are"
    parts, problems = mod.parse_parts("1: T4\n2-3 : Statement\n\n4: rrsp")
    assert (parts, problems) == ([(1, 1, "T4"), (2, 3, "statement"), (4, 4, "RRSP")], [])


def _slip(firm, cref, **kw):
    return {"id": "new", "client": cref, **kw}


def test_what_was_read_of_a_slip_is_held_for_a_person_when_it_may_not_be_the_client_s(firm):
    """Whose a slip is, whether it is on file, and its year are for a person: a T4 naming someone else (the client's
    spouse on file is theirs), a SIN not the family's, a year with no return, a year not ended, the same T4 twice."""
    mod = firm.pack.module
    cref = _signed_up(firm)
    rec = _read(firm, cref)
    firm.update_record(IMPORTER, cref, {**rec, "sin": "046454286"})
    t4 = {"slip_type": "T4", "year": 2025, "issuer": "Harbour Logistics Ltd.", "amount": 64500}

    def problems(values, words):
        return mod.slip_person_problems(values, _slip(firm, cref), words, firm)
    assert problems(t4, T4) == []
    other = problems(t4, T4.replace("Sarah MacNeil", "John Doucette"))
    assert other == [f"{FOR_A_PERSON}the T4 does not name Sarah MacNeil (or their family on file): it may be someone "
                     f"else's; a person sees whose it is"]
    spouse = firm.create_record(firm.member("sophie"), "Individual", {
        "name": "John Doucette", "email": "john@example.ca", "birth_date": "1979-05-06", "services": ["t1"],
        "partner_in_charge": "anne"})
    firm.create_record(IMPORTER, "Relationship", {"client": cref, "other": f"Individual/{spouse['id']}",
                                                  "kind": "spouse"})
    assert problems(t4, T4.replace("Sarah MacNeil", "John Doucette")) == [], "a slip of the spouse's is the family's"
    assert problems({**t4, "slip_type": "medical"}, "Pharmacy receipt 120.00") == [], "a receipt names no one"
    sin = problems(t4, T4 + "\nSocial insurance number 130 692 544")
    assert len(sin) == 1 and sin[0].startswith(FOR_A_PERSON) and "not Sarah MacNeil's" in sin[0]
    assert problems(t4, T4 + "\nSocial insurance number 046 454 286") == []
    assert "the firm has no 2023 return" in problems({**t4, "year": 2023}, T4)[0]
    assert "which has not ended" in problems({**t4, "year": firm.engine.now().year + 1}, T4)[0]
    firm.create_record(IMPORTER, "TaxSlip", {"client": cref, "year": 2025, "status": "extracted", "slip_type": "T4",
                                             "issuer": "Harbour Logistics Ltd.", "amount": 64500.0})
    (twice,) = problems(t4, T4)
    assert twice.startswith(f"{FOR_A_PERSON}the client already has this T4 on file")


def test_a_slip_naming_someone_else_goes_to_a_person_at_once(firm):
    """The documents agent read a T4 that names someone else: the guard says it is for a person, and it goes to one
    at once; the agent is not asked again (it would only read it otherwise to get past the check)."""
    cref = _signed_up(firm)
    sref = "TaxSlip/" + firm.create_record(firm.member("client-portal"), "TaxSlip", {
        "client": cref, "status": "received", "source": "portal",
        "text": T4.replace("Sarah MacNeil", "John Doucette")})["id"]
    run_all_local(firm, log=quiet)
    item = _open_item(firm, sref, "slip-intake", "extract")
    assert item["persons_only"] and not item["note"].startswith("answer refused")
    assert item["note"] == ("the T4 does not name Sarah MacNeil (or their family on file): it may be someone else's; "
                            "a person sees whose it is")
    assert _read(firm, sref)["status"] == "received"


def test_accounting_1_13_proposes_the_sorting_skill_to_a_documents_agent_without_it(firm):
    """A firm whose documents agent cannot sort yet is proposed the skill, for a policy owner to approve; one whose
    agent can, or has it waiting, is proposed nothing."""
    mod = firm.pack.module
    sophie = firm.member("sophie")
    skills = [s for s in firm.member("documents-agent")["profile"]["skills"] if s != "document-sort"]
    assert mod.upgrade_documents_agent_sorts(firm, sophie) == {"profiles_proposed": 0}
    assert firm.propose_agent_profile(sophie, "documents-agent", {"skills": skills})["status"] == "active", \
        "a skill taken away: its sponsor does it, in force at once"
    assert mod.upgrade_documents_agent_sorts(firm, sophie) == {"profiles_proposed": 1}
    waiting = firm.agent_profile_proposal("documents-agent")
    assert waiting["profile"]["skills"] == [*skills, "document-sort"] and "1.13" in waiting["note"]
    assert mod.upgrade_documents_agent_sorts(firm, sophie) == {"profiles_proposed": 0}, "waiting: not again"
