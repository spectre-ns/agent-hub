"""The relationships module (CRM), installed in a practice that is not a clinic: the accounting firm of
tests/packs/accounting. Organisations and contacts, their interactions, enquiries, follow-ups and consent (CASL)."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from conftest import item_for, quiet, snapshot_hub
from nova import export, fields, mcp, schema
from nova import views as viewmod
from nova.agents.runner import run_all_local
from nova.expr import shift_date
from nova.hub import Denied, Invalid, member_ref

ROOT = Path(__file__).parent.parent
PACK = str(Path(__file__).parent / "packs" / "accounting-crm")   # the accounting fixture, with crm installed with it
INSTALLER = {"id": "installer", "kind": "installer", "name": "Installer", "status": "active"}


@pytest.fixture
def firm(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(PACK)
        h.authz.write([("role:relationship-manager", "assignee", member_ref("lee"))])
    return snapshot_hub("crm:firm", PACK, build)


OFFICE = str(ROOT / "overlays" / "tidewater-crm")   # the accounting office with crm installed with it


@pytest.fixture
def office(monkeypatch):
    """The accounting office with crm: its [practice.crm] names its services, and what a won enquiry opens (a client,
    and the engagement for the service they asked about). Anne is a relationship manager."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")

    def build(h):
        h.install(OFFICE)
        h.authz.write([("role:relationship-manager", "assignee", member_ref("anne"))])
    return snapshot_hub("crm:office", OFFICE, build)


def make(h, actor, rtype, values):
    """A record from its fields' names (``phone`` goes to the telecom entry for phones), as a form would."""
    rt, rec = h.record_type(rtype), {}
    for name, v in values.items():
        f = rt.field(name)
        rec = schema.set_in(rec, schema.locate(rec, f["path"], f["with"]).split("."), v, f["with"])
    r = h.create_record(actor, rtype, rec)
    return f"{rtype}/{r['id']}"


def today(h):
    return h.engine.now().date().isoformat()


def morning(h):
    """09:00 today in the practice: after the daily sweeps (07:00), whatever time the tests run at."""
    return h.engine.now().replace(hour=9, minute=0, second=0, microsecond=0)


def drafter(h):
    h._create_member(h.member("lee"), {"id": "rel-agent", "kind": "agent", "name": "Relationship agent",
                                       "sponsor": "lee", "roles": ["follow-up-drafter"],
                                       "profile": {"model": "standin", "max_risk": "low",
                                                   "skills": ["crm-follow-up-draft"]}})
    return h.member("rel-agent")


def test_its_types_and_which_are_fhir(firm):
    rts = firm.record_types()
    assert {"Organization", "Person", "Interaction", "Enquiry"} <= set(rts)
    assert rts["Organization"].standard == "fhir-r4" and rts["Person"].standard == "fhir-r4"
    assert rts["Interaction"].standard is None and rts["Enquiry"].standard is None  # no FHIR resource fits
    assert rts["Organization"].label == "Organisation" and rts["Person"].label == "Contact"
    lee = firm.member("lee")
    org = make(firm, lee, "Organization", {"name": "Harbour Credit Union", "kind": "partner", "crm_status": "active",
                                           "phone": "902-555-0140", "account_owner": "lee"})
    res = export.fhir_resource(firm, rts["Organization"], firm.read_record(lee, org))
    assert res["type"] == [{"text": "partner"}] and res["telecom"] == [{"value": "902-555-0140", "system": "phone"}]
    ext = {x["url"].rsplit(":", 1)[1]: x for x in res["extension"]}
    assert ext["account_owner"] == {"url": "urn:nova:Organization:account_owner",
                                    "valueReference": {"reference": f"{firm.member_ref_type()}/lee"}}
    assert ext["crm_status"]["valueString"] == "active"
    assert all(schema.FHIR_ELEMENT.fullmatch(k) for k in res if k not in ("resourceType", "id", "meta"))


def test_an_interaction_is_part_of_its_contact_or_organisation(firm):
    lee = firm.member("lee")
    org = make(firm, lee, "Organization", {"name": "Bluenose Supply", "kind": "supplier", "crm_status": "active"})
    ana = make(firm, lee, "Person", {"name": "Ana Roy", "works_at": org, "job_title": "Account rep"})
    assert [rt.id for rt in firm.part_types("Organization")] == ["Interaction"]
    assert [rt.id for rt in firm.part_types("Person")] == ["Interaction"]
    it = make(firm, lee, "Interaction", {"with": org, "kind": "call", "at": f"{today(firm)}T09:30:00",
                                         "contact": ana, "summary": "Delivery dates for next quarter."})
    parts, _ = firm.parts(lee, org)
    assert [f"Interaction/{r['id']}" for r in parts["Interaction"]] == [it]
    rec = firm.read_record(lee, it)
    assert rec["logged_by"] == "lee"  # its workflow notes who logged it
    assert firm.owner_of(rec) == org
    # named by its kind's words, as its Details say it, not the code kept ("call: ...")
    assert firm.title(rec) == "Call: Delivery dates for next quarter."
    run = next(r for r in firm.engine.runs() if r["record"] == it)
    assert firm.run_title(lee, run) == "Follow up an interaction: Call: Delivery dates for next quarter."
    with pytest.raises(Invalid):  # an interaction stays with the one it was with
        firm.update_record(lee, it, {"with": ana})


def reader(h, sponsor="lee"):
    """The agent that reads enquiries, answered by the stand-in model."""
    h._create_member(h.member(sponsor), {"id": "enquiry-agent", "kind": "agent", "name": "Enquiry agent",
                                         "sponsor": sponsor, "roles": ["enquiry-reader"],
                                         "profile": {"model": "standin", "max_risk": "low",
                                                     "skills": ["crm-enquiry-read"]}})
    return h.member("enquiry-agent")


def enquiry(h, actor, **values):
    """An enquiry as one comes in, with who asked, how to reach them, what they asked, when, and their consent."""
    t = today(h)
    return make(h, actor, "Enquiry", {"title": "Bookkeeping for a café", "name": "Avery Boudreau",
                                      "email": "avery@example.org", "received": t, "source": "A call",
                                      "message": "We open a café in the spring. Can you keep our books?",
                                      "consent": "implied", "consent_date": t, "consent_source": "They called",
                                      **values})


def enquiry_run(h, ref):
    return next(r for r in h.engine.runs() if r["workflow_id"] == "crm-enquiry" and r["record"] == ref)


def walk_to(h, person, ref, stage, **win):
    """The enquiry read (the agent's work, done first), then answered another way, qualified and (``stage="won"``)
    won by ``person``, as they would on its page."""
    run_all_local(h, log=quiet)
    run = enquiry_run(h, ref)
    h.engine.complete(person, item_for(h, run, "reply"), {"outcome": "another-way", "owner": person["id"]})
    if stage in ("qualified", "won"):
        h.engine.complete(person, item_for(h, h.engine.run(run["id"]), "qualify"), {"value": 2400})
    if stage == "won":
        h.engine.complete(person, item_for(h, h.engine.run(run["id"]), "win"), win)
    return h.engine.run(run["id"])


def test_an_enquiry_is_read_answered_qualified_and_won_and_a_lost_one_says_why(firm):
    """An enquiry is walked by its workflow: the agent reads it, its owner answers it, qualifies it and wins it. A
    practice that sets nothing up for a won enquiry ([practice.crm] won) picks what it became by hand, as before."""
    lee, kim = firm.member("lee"), firm.member("kim")
    reader(firm)
    client = firm.create_record(kim, "Client", {"name": [{"text": "Avery Boudreau"}]})
    e = enquiry(firm, lee)
    assert firm.read_record(lee, e)["status"] == "new"
    run = enquiry_run(firm, e)
    assert firm.engine.item(item_for(firm, run, "read"))["role"] == "enquiry-reader"
    run = walk_to(firm, lee, e, "qualified")
    rec = firm.read_record(lee, e)
    assert (rec["status"], rec["owner"], str(rec["value"])) == ("qualified", "lee", "2400.00")
    assert rec["service"] == "other"  # the practice names no services: every enquiry is about something else
    with pytest.raises(Invalid):
        firm.update_record(lee, e, {"status": "new"})  # no move back
    firm.update_record(lee, e, {"status": "won", "became": f"Client/{client['id']}"})  # whatever type it became
    assert schema.ref_of(firm.read_record(lee, e)["became"]) == f"Client/{client['id']}"
    run = firm.engine.run(run["id"])
    assert run["status"] == "completed" and run["ctx"]["opened"] == {
        "made": [], "became": f"Client/{client['id']}", "how": "given by hand"}
    # won with nothing picked, where nothing is set up: nothing is opened, and Became stays empty
    other = enquiry(firm, lee, title="Payroll for a shop")
    run = walk_to(firm, lee, other, "won")
    assert run["status"] == "completed" and run["ctx"]["opened"]["how"] == "nothing set up"
    assert not firm.read_record(lee, other).get("became") and len(firm.records.search("Client", limit=None)) == 1
    lost = enquiry(firm, lee, title="Audit of a charity")
    with pytest.raises(Denied, match="is for the enquiry reader role"):  # not yet on its page: the agent reads it first
        firm.move_record(lee, lost, "lost", {"lost_reason": "Needs an auditor licensed elsewhere."})
    run_all_local(firm, log=quiet)
    with pytest.raises(Invalid):
        firm.move_record(lee, lost, "lost", {})  # Lost says why
    firm.move_record(lee, lost, "lost", {"lost_reason": "Needs an auditor licensed elsewhere."})
    assert enquiry_run(firm, lost)["status"] == "cancelled"  # Lost ends its work
    board = next(w for w in viewmod.compute(firm, lee, firm.view("crm-pipeline")) if w["kind"] == "board")
    assert board["counts"] == {"lost": 1, "won": 2}


def test_an_enquiry_that_stalls_after_the_first_reply_is_chased(firm):
    """Qualify the enquiry is due a week after it is answered, and Win the enquiry a month after it is qualified:
    past either, the work is overdue and the other relationship managers are told, so a stalled enquiry is chased."""
    lee = firm.member("lee")
    firm.authz.write([("role:relationship-manager", "assignee", member_ref("kim"))])  # a second relationship manager
    reader(firm)
    e = enquiry(firm, lee)

    def stamp(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))

    def due_in(iid):
        it = firm.engine.item(iid)
        return it["due_at"] and round((stamp(it["due_at"]) - stamp(it["created_at"])).total_seconds() / 3600)

    def told(iid):
        return [n["title"] for n in firm.engine.inbox(firm.member("kim"))
                if n["kind"] == "notice" and n["title"].startswith("Overdue")
                and n["run_id"] == firm.engine.item(iid)["run_id"]]

    run = walk_to(firm, lee, e, "contacted")
    qualify = item_for(firm, run, "qualify")
    assert firm.engine.item(qualify)["assignee"] == "lee" and due_in(qualify) == 7 * 24
    assert qualify not in firm.engine.tick(firm.engine.now() + timedelta(days=6))["overdue"]
    assert qualify in firm.engine.tick(firm.engine.now() + timedelta(days=7, hours=1))["overdue"]
    assert any("Qualify the enquiry" in t for t in told(qualify))
    firm.engine.complete(lee, qualify, {"value": 2400})
    win = item_for(firm, firm.engine.run(run["id"]), "win")
    assert due_in(win) == 30 * 24  # hours from when it was routed
    assert win in firm.engine.tick(firm.engine.now() + timedelta(days=30, hours=1))["overdue"]
    assert any("Win the enquiry" in t for t in told(win))


def test_the_agent_reads_kind_service_urgency_spam_and_a_match_and_drafts_a_reply(office):
    """The stand-in reads the practice's own services and whom it has on file; what it read is written on the enquiry
    as suggestions, and its draft waits for the person who answers it. Spam is only suggested: it stays to answer."""
    anne = office.member("anne")
    reader(office, "anne")
    on_file = make(office, anne, "Person", {"name": "Owen Fraser", "email": "owen@fraserjoinery.example"})
    tax = enquiry(office, anne, title="A new business", name="Owen Fraser", email="owen@fraserjoinery.example",
                  message="I started a joinery business and need my personal tax return done. Call me, urgent.")
    spam = enquiry(office, anne, title="Grow your firm", name="Sam Promo", email="sam@promo.example",
                   message="We can boost your SEO ranking with quality backlinks. Click here.")
    run_all_local(office, log=quiet)
    rec = office.read_record(anne, tax)
    assert (rec["status"], rec["kind"], rec["service"], rec["urgency"], rec["spam"]) == (
        "to-answer", "new-work", "t1", "today", False)
    assert schema.ref_of(rec["match"]) == on_file and not rec.get("from")  # a suggestion: From is a person's
    run = enquiry_run(office, tax)
    assert run["steps"]["read"]["by"] == "enquiry-agent"
    draft = run["ctx"]["read"]
    assert draft["subject"] == "Re: A new business" and "personal tax" in draft["body"]
    assert office.engine.context(anne, item_for(office, run, "reply"))["draft"]["body"] == draft["body"]
    rec = office.read_record(anne, spam)
    assert (rec["status"], rec["kind"], rec["spam"]) == ("to-answer", "supplier", True)
    assert "seo" in rec["spam_reason"] and rec["service"] == "other"


def test_what_an_enquiry_is_about_is_said_in_words_wherever_it_shows(office):
    """Its service is one of the practice's services, given by crm's provider ([practice.crm] services, the field's
    choices_from): kept as its code, said in the practice's words on its card, on its page, in the draft its owner
    reads (with the kind and urgency, under their fields' labels), and in what a won enquiry opens (the client's
    services, the engagement's title)."""
    import json
    from nova.web.server import App
    anne = office.member("anne")
    reader(office, "anne")
    service = office.record_type("Enquiry").field("service")
    assert service["choices"] == ["t1", "bookkeeping", "t2", "gst-hst", "payroll", "other"]
    assert (service["labels"]["bookkeeping"], service["labels"]["other"]) == ("Monthly bookkeeping", "Something else")
    with pytest.raises(Invalid) as exc:
        enquiry(office, anne, service="tarot")
    assert any("'tarot' is not one of t1, bookkeeping" in p for p in exc.value.problems), exc.value.problems
    cafe = enquiry(office, anne, title="Bookkeeping for a new café", name="Marisol Vega",
                   organisation="Driftwood Café", email="marisol@driftwood.example",
                   message="We open a café in the spring and need monthly bookkeeping soon. Can we talk?")
    run_all_local(office, log=quiet)
    rec = office.read_record(anne, cafe)
    assert (rec["service"], rec["kind"], rec["urgency"]) == ("bookkeeping", "new-work", "soon")
    app = App(office, dev=False)
    ctx = office.engine.context(anne, item_for(office, enquiry_run(office, cafe), "reply"))
    draft = app._values(ctx["draft"], anne, ctx["draft_fields"])
    for said in ("<th>Kind of enquiry</th><td>New work</td>", "<th>Service</th><td>Monthly bookkeeping</td>",
                 "<th>Urgency</th><td>This week</td>"):
        assert said in draft, draft
    assert "new-work" not in draft and ">bookkeeping<" not in draft and ">soon<" not in draft
    # and the agent's answer, where the reply step reads it, in the same words
    iid = item_for(office, enquiry_run(office, cafe), "reply")
    item = office.engine.item(iid)
    form = app._work_form(anne, item, iid, office.engine.step_of(item)[2])
    reads = form[form.index("What this step reads"):form.index("Draft by")]
    assert "<th>Kind of enquiry</th><td>New work</td>" in reads and "<th>Service</th><td>Monthly bookkeeping</td>" \
        in reads, reads
    assert "<td>new-work</td>" not in reads and "<td>bookkeeping</td>" not in reads
    board = next(w for w in viewmod.compute(office, anne, office.view("crm-pipeline")) if w["kind"] == "board")
    (card,) = [r for rows in board["groups"].values() for r in rows if r["id"] == cafe.split("/")[1]]
    assert "service" in [c["path"] for c in board["columns"]]
    assert (board["value"](card, "service"), board["value"](card, "urgency")) == ("Monthly bookkeeping", "This week")
    run = walk_to(office, anne, cafe, "won")
    client, engagement = run["ctx"]["opened"]["made"]
    biz = office.read_record(anne, client)
    assert biz["services"] == ["bookkeeping"] and office.facts(biz)["Services"] == "Monthly bookkeeping"
    eng = office.read_record(anne, engagement)
    assert eng["service"] == "bookkeeping"  # kept as its code; its title (made when it is read) says its words
    assert office.title(eng) == f"Bookkeeping {office.engine.now().year} · Driftwood Café"


def test_more_work_from_a_client_names_the_client_or_goes_to_a_person(office):
    """An agent that reads an enquiry as more work from a client names the client on file it is from (match). With
    someone on file it may be from, the model is asked again, and refused twice the work goes to a person. With nobody
    on file, no answer of the model's could name one: a person finds the client (or says what it is) at once."""
    from nova.models import ModelGateway
    anne = office.member("anne")
    reader(office, "anne")
    asked = []

    def answering(*fixes):
        def standin(ctx):
            out = crm_code(office).standin_enquiry_read(ctx)
            asked.append(ctx)
            out["answer"] = {**out["answer"], "kind": "more-work", **(fixes[len(asked) - 1] if len(asked) <= len(
                fixes) else {})}
            out["answer"].pop("match", None)
            return out
        return ModelGateway(office, standins={**crm_code(office).STANDINS, "crm-enquiry-read": standin})

    def read_item(ref):
        return office.db.items.find_one({"run_id": enquiry_run(office, ref)["id"], "step_id": "read"})

    # nobody on file: asked once, then a person's
    lone = enquiry(office, anne, title="More books", name="Gus Pyke", email="gus@example.org",
                   message="We are already a client: please add payroll to our work.")
    run_all_local(office, answering(), log=quiet)
    assert len(asked) == 1
    item = read_item(lone)
    assert item["status"] == "open" and item["persons_only"] and "nobody on file matches" in item["note"]
    assert office.read_record(anne, lone)["status"] == "new"
    # on file, named: asked again, told to name whom; the second answer, another kind, is taken
    asked.clear()
    make(office, anne, "Person", {"name": "Ada Pyke", "email": "ada@example.org"})
    ada = enquiry(office, anne, title="More books", name="Ada Pyke", email="ada@example.org",
                  message="We are already a client: please add payroll to our work.")
    run_all_local(office, answering({}, {"kind": "new-work"}), log=quiet)
    assert len(asked) == 2 and "match names nobody" in asked[1]["step"]["instructions"]
    assert (office.read_record(anne, ada)["status"], office.read_record(anne, ada)["kind"]) == ("to-answer",
                                                                                              "new-work")
    # refused twice: a person's
    asked.clear()
    again = enquiry(office, anne, title="Payroll too", name="Ada Pyke", email="ada@example.org",
                    message="We are already a client: please add payroll to our work.")
    run_all_local(office, answering(), log=quiet)
    assert len(asked) == 2
    item = read_item(again)
    assert item["status"] == "open" and item["persons_only"] and "answer refused twice" in item["note"]
    # a person may say it (they find the client on its page); the stand-in says it only naming whom on file
    code = crm_code(office)
    assert code.guard_enquiry_read({"kind": "more-work"}, {"by": {"kind": "person"}}) == []
    enq = {"resourceType": "Enquiry", "email": "gus@example.org", "message": "We are already a client: add payroll."}
    for on_file, kind in (([], "new-work"), ([{"value": "Person/p1", "label": "Gus Pyke <gus@example.org> (Person)"}],
                                             "more-work")):
        got = code.standin_enquiry_read({"context": {"record:relationships": [enq], "provider:crm-on-file": on_file,
                                                     "provider:crm-services": code.services(office)}})
        assert got["answer"]["kind"] == kind and got["answer"].get("match") == (on_file[0]["value"] if on_file
                                                                                else None)


@pytest.mark.parametrize("body,says", [
    ("Our fee for this is $450 a year.", "price"),
    ("We charge a flat fee for a café.", "price"),
    ("Someone will call you on Friday.", "date"),
    ("We will be in touch within 2 business days.", "date"),
    ("We guarantee you a bigger refund.", "outcome"),
    ("We will save you money on your taxes.", "outcome"),
    ("We have sent you our engagement letter.", "sent"),
    ("Please find our price list attached.", "sent"),
    ("We have closed your enquiry.", "only suggested"),
])
def test_a_draft_reply_promising_a_price_a_date_or_an_outcome_or_saying_it_was_sent_is_refused(firm, body, says):
    guard = firm.pack.guards["crm-enquiry-read"]
    ok = {"kind": "new-work", "service": "t1", "urgency": "routine", "spam": False, "subject": "Re: your enquiry",
          "body": "Hello Avery,\n\nThank you for getting in touch. Someone from our team will contact you.\n"}
    assert guard(ok, {}) == []
    problems = guard({**ok, "body": body}, {})
    assert problems and any(says in p for p in problems), problems


def test_spam_is_only_suggested_with_why_and_never_said_closed(firm):
    guard = firm.pack.guards["crm-enquiry-read"]
    ok = {"kind": "supplier", "service": "other", "urgency": "routine", "subject": "Re: SEO", "body": "Thank you."}
    assert guard({**ok, "spam": True, "spam_reason": "It is advertising."}, {}) == []
    assert any("spam_reason" in p for p in guard({**ok, "spam": True}, {}))
    assert any("only suggested" in p for p in guard({**ok, "spam": True, "spam_reason": "Rejected as spam."}, {}))


def test_the_guard_refuses_an_agent_s_reading_and_the_agent_never_decides_lost_or_won(firm):
    """The step's guard holds the agent's answer: a draft with a price is refused, in words. The agent reads and
    suggests; it is not eligible for the person's work (answering, qualifying, winning), and Lost, a move by hand, is
    refused to it, at the step it does and after."""
    lee = firm.member("lee")
    agent = reader(firm)
    e = enquiry(firm, lee)
    run = enquiry_run(firm, e)
    item = item_for(firm, run, "read")
    answer = {"kind": "new-work", "service": "other", "urgency": "routine", "spam": False,
              "subject": "Re: your café", "body": "Bookkeeping is $200 a month."}
    with pytest.raises(Invalid) as exc:
        firm.engine.complete(agent, item, answer)
    assert any("price" in p for p in exc.value.problems)
    for move in (lambda: firm.move_record(agent, e, "lost", {"lost_reason": "Spam."}),
                 lambda: firm.update_record(agent, e, {"status": "lost", "lost_reason": "Spam."})):
        with pytest.raises(Denied):
            move()
    run_all_local(firm, log=quiet)
    run = walk_to(firm, lee, e, "qualified")
    win = firm.engine.item(item_for(firm, run, "win"))
    assert win["persons_only"] and not firm.engine.eligibility(agent, win)[0]
    for to, values in (("won", {}), ("lost", {"lost_reason": "Spam."})):
        with pytest.raises(Denied):
            firm.move_record(agent, e, to, values)
    assert firm.read_record(lee, e)["status"] == "qualified"


def test_the_reply_goes_through_the_outbox_only_if_they_may_be_written_to(firm):
    """Send the reply: the email goes to the address they gave, as a commercial message, through the outbox. One who
    asked not to be emailed is refused there: the enquiry is Not sent, for its owner to answer another way."""
    lee = firm.member("lee")
    reader(firm)
    e = enquiry(firm, lee)
    no = enquiry(firm, lee, title="Payroll", email="nomail@example.org", consent="none")
    run_all_local(firm, log=quiet)
    for ref in (e, no):
        firm.engine.complete(lee, item_for(firm, enquiry_run(firm, ref), "reply"),
                             {"outcome": "send", "owner": "lee", "subject": "Your enquiry", "body": "Hello"})
    run = enquiry_run(firm, e)
    row = firm.db.outbox.find_one({"run_id": run["id"]})
    assert (row["recipient"], row["address"], row["purpose"]) == (e, "avery@example.org", "commercial")
    assert firm.read_record(lee, e)["status"] == "contacted" and firm.read_record(lee, e)["owner"] == "lee"
    run = enquiry_run(firm, no)
    assert firm.db.outbox.find_one({"run_id": run["id"]}) is None
    assert firm.read_record(lee, no)["status"] == "not-sent"
    answer = item_for(firm, run, "answer")
    assert firm.engine.item(answer)["assignee"] == "lee"
    # refused when queued, it has no Outbox row: the step's words send its owner to where the reason is, beside the
    # automation that did not go through (the block above the step, and the History), never to the Outbox
    said = " ".join(firm.engine.context(lee, answer)["step"]["instructions"].split())
    assert "beside “Email the reply” above, and in the History" in said and "outbox says" not in said.lower()
    from nova.web.server import App
    block = App(firm, dev=False)._activity_html(lee, no, "/x")
    assert "Email the reply" in block and "did not go through" in block and "does not permit commercial" in block
    firm.engine.complete(lee, answer, {"how": "Called them back."})
    assert firm.read_record(lee, no)["status"] == "contacted"


def test_an_enquiry_comes_in_from_the_website_as_an_event_by_a_service_with_a_token(firm):
    """POST /api/events {"type": "crm.enquiry"} with a service member's token, the member holding enquiry-intake:
    the enquiry is filed with who asked, how to reach them, what they asked, when and their consent, and its own work
    starts. No one else files it this way."""
    import json
    from nova.web.server import App
    lee, kim = firm.member("lee"), firm.member("kim")
    firm._create_member(lee, {"id": "web-form", "kind": "service", "name": "Website enquiry form", "sponsor": "lee",
                              "roles": ["enquiry-intake"]})
    token = firm.issue_token(lee, "web-form", "website")
    data = {"name": "Priya Nair", "email": "priya@example.org", "phone": "902-555-0101", "organisation": "",
            "consent": "express", "source": "The practice's website",
            "message": "I moved here this year. Can you do my tax return?"}
    status, _, body = App(firm, dev=False).handle("POST", "/api/events", {
        "authorization": f"Bearer {token}", "content-type": "application/json"},
        json.dumps({"type": "crm.enquiry", "data": data}).encode())
    assert status == 200 and json.loads(body)["handled"], body
    (rec,) = firm.records.search("Enquiry", limit=None)
    ref, t = f"Enquiry/{rec['id']}", today(firm)
    rec = firm.read_record(lee, ref)
    assert (rec["title"], rec["name"], rec["email"], rec["message"], rec["received"]) == (
        "Enquiry from Priya Nair", "Priya Nair", "priya@example.org", data["message"], t)
    assert (rec["consent"], rec["consent_date"], rec["status"]) == ("express", t, "new")
    assert rec["consent_source"] == f"the enquiry they sent on {t}" and not rec.get("organisation")
    assert enquiry_run(firm, ref)["steps"]["read"]["state"] == "active"
    with pytest.raises(Denied):  # reception holds no enquiry-intake
        firm.engine.emit(kim, "crm.enquiry", data=data)
    assert len(firm.records.search("Enquiry", limit=None)) == 1


# ------------------------------------------------------------------------------- in the accounting office: Won opens
def crm_code(h):
    """The module's own code (its pack.py), as the hub loaded it."""
    return next(p for p in h.pack.modules if p.id == "crm").module


def test_won_opens_the_client_and_the_engagement_the_practice_sets_up(office):
    """accounting-office's [practice.crm] won: an enquiry for a business opens a Business with its name, how to reach
    them and their consent, and the engagement for the service they asked about, whose own workflow starts (a partner
    accepts it); Became points at the client. One from a person opens an Individual; one about no service the
    practice offers opens the client only. crm names none of these types: the practice's setting does."""
    import json
    anne = office.member("anne")
    reader(office, "anne")
    assert crm_code(office).won_problems(office) == []
    year = office.engine.now().year
    cafe = enquiry(office, anne, title="Bookkeeping for a new café", name="Marisol Vega",
                   organisation="Driftwood Café", email="marisol@driftwood.example", phone="902-555-0123",
                   message="We open a café in the spring and need monthly bookkeeping. Can we talk?")
    run = walk_to(office, anne, cafe, "won")
    assert run["status"] == "completed"
    rec = office.read_record(anne, cafe)
    made = run["ctx"]["opened"]["made"]
    assert rec["status"] == "won" and rec["service"] == "bookkeeping" and len(made) == 2
    client, engagement = made
    assert schema.ref_of(rec["became"]) == client and client.startswith("Business/")
    biz = office.read_record(anne, client)
    said = json.dumps(biz)
    assert office.title(biz).startswith("Driftwood Café") and biz["services"] == ["bookkeeping"]
    assert "marisol@driftwood.example" in said and "902-555-0123" in said
    assert cafe.split("/")[1] in said or "ENQ-" in said  # the note says which enquiry it came from
    assert "Consent to messages: A reply only (implied)" in said and "Marisol Vega" in said
    eng = office.read_record(anne, engagement)
    assert (schema.ref_of(eng["client"]), eng["service"], eng["year"], eng["status"]) == (
        client, "bookkeeping", year, "acceptance")
    (erun,) = [r for r in office.engine.runs() if r["record"] == engagement]
    assert erun["workflow_id"] == "accounting-engagement" and erun["status"] == "running"
    # the enquiry's page says what Won opened: the client and the engagement, each a link, not only "done"
    from nova.web.server import App
    app = App(office, dev=False)
    (opened,) = [r for m in office.record_activity(anne, cafe) for r in m["ran"] if r["step"] == "opened"]
    assert [s["ref"] for s in opened["started"]] == [client, engagement]
    assert opened["started"][1]["run"] == erun["id"] and all(s["readable"] for s in opened["started"])
    block = app._activity_html(anne, cafe, "/x")
    assert "After “Won”" in block and "2 records started" in block
    for ref in (client, engagement):
        assert f'href="{app.record_href(ref)}"' in block
    # a person, for a service the practice offers: an Individual, and its engagement
    t1 = enquiry(office, anne, title="My tax return", name="Owen Fraser", email="owen@example.org",
                 message="I need my personal tax return done this spring.")
    made = walk_to(office, anne, t1, "won")["ctx"]["opened"]["made"]
    assert [m.split("/")[0] for m in made] == ["Individual", "Engagement"]
    assert office.title(office.read_record(anne, made[0])).startswith("Owen Fraser")
    assert office.read_record(anne, made[1])["service"] == "t1"
    # about something the practice does not offer: the client alone
    talk = enquiry(office, anne, title="A talk for our members", organisation="Harbour Credit Union",
                   message="Would you give an evening talk on budgets?")
    made = walk_to(office, anne, talk, "won")["ctx"]["opened"]["made"]
    assert [m.split("/")[0] for m in made] == ["Business"]


def test_won_with_what_it_became_picked_opens_nothing(office):
    """Became given by hand on the Won move (a client already on file) is kept: nothing more is opened."""
    anne = office.member("anne")
    reader(office, "anne")
    known = make(office, anne, "Business", {"name": "Fraser Joinery"})
    before = len(office.records.search("Engagement", limit=None))
    e = enquiry(office, anne, title="More bookkeeping", organisation="Fraser Joinery",
                message="We need monthly bookkeeping as well.")
    run = walk_to(office, anne, e, "won", became=known)
    assert run["ctx"]["opened"] == {"made": [], "became": known, "how": "given by hand"}
    assert schema.ref_of(office.read_record(anne, e)["became"]) == known
    # the client it names was on file already: the move lists it as nothing it opened
    (opened,) = [r for m in office.record_activity(anne, e) for r in m["ran"] if r["step"] == "opened"]
    assert opened["state"] == "done" and opened["started"] == []
    assert len(office.records.search("Engagement", limit=None)) == before and len(office.records.search("Business", limit=None)) == 1


@pytest.mark.parametrize("rules,says", [
    ([{"id": "client", "type": "Client", "values": {"name": "x"}}], "only a kind of record"),
    ([{"id": "client", "type": "Nope", "values": {"name": "x"}}], "not a record type"),
    ([{"id": "client", "type": "Business", "values": {"colour": "x"}}], "no field colour"),
    ([{"id": "record", "type": "Business", "values": {"name": "x"}}], "placeholder's own name"),
    ([{"id": "client", "type": "Business", "when": "record.service ===", "values": {"name": "x"}}], "does not read"),
    ([{"id": "client", "type": "Business", "values": {"name": "x"}, "then": "y"}], "not then"),
    ({"id": "client"}, "a list of tables"),
])
def test_a_won_setting_that_cannot_be_used_says_why(office, rules, says):
    practice = office.db.get_setting("practice", {})
    office.db.set_setting("practice", {**practice, "crm": {**practice["crm"], "won": rules}})
    problems = crm_code(office).won_problems(office)
    assert problems and any(says in p for p in problems), problems


# ----------------------------------------------------------------------------- in the accounting office: the portal
def intake(h):
    """The practice turns on its portal's enquiry form: the portal's member files enquiries, so its sponsor (who
    issues its token) is a relationship manager, who reaches them; a member admin (the partner) names him."""
    h.authz.write([("role:relationship-manager", "assignee", member_ref("rob"))])
    h.set_sponsor(h.member("anne"), "client-portal", "rob")
    h.authz.write([("role:enquiry-intake", "assignee", member_ref("client-portal"))])
    with pytest.raises(Denied, match="only its sponsor"):  # its old sponsor issues it no token now
        h.issue_token(h.member("sophie"), "client-portal", "x", scope="portal")


def _sent(**values):
    return {"name": "Owen Fraser", "email": "owen@fraserjoinery.example", "phone": "902-555-0199",
            "organisation": "Fraser Joinery", "consent": "implied",
            "message": "I started a joinery business and need my personal tax return done. Could someone call me?",
            **values}


def test_the_portal_s_enquiry_form_files_an_enquiry_with_their_consent_once_its_member_may(office):
    """crm adds an ask to the practice's portal ([portal.asks.enquiry]): anyone may send it without signing in. It
    is offered once the practice gives its portal's member enquiry-intake, and each one sent is an Enquiry with who
    asked, how to reach them, what they asked, the day and their consent, filed as the portal's member, so its own
    work starts on it. Only the choices the ask offers may be picked (never none: they are asking for a reply)."""
    from nova.portal import Portal
    anne = office.member("anne")
    assert "enquiry" not in Portal(office, dev=True).asks()
    intake(office)
    p = Portal(office, dev=True)
    a = p.ask_kind("enquiry")
    fields = p.ask_fields(a)
    assert [f["name"] for f in fields] == ["name", "email", "phone", "organisation", "message", "consent"]
    consent = next(f for f in fields if f["name"] == "consent")
    assert consent["type"] == "choice" and [c for c, _ in consent["choices"]] == ["implied", "express"]
    # each field's help is the ask's own, said to whoever asks (never the type's, written for staff)
    assert consent["help"] == "we only ever write to you about what you asked, unless you ask for our news as well"
    assert next(f for f in fields if f["name"] == "name")["help"] == ""  # the ask gives none; the type's is not shown
    assert "implied:" not in " ".join(f["help"] for f in fields)
    assert next(x for x in p.public()["asks"] if x["id"] == "enquiry")["label"] == "Ask about our services"
    with pytest.raises(Invalid) as exc:
        p.ask("enquiry", {"name": "Owen", "consent": "none"}, client="10.0.2.1")
    assert {"Your email: required", "What you would like to ask: required",
            "What we may email you: choose one"} <= set(exc.value.problems)
    assert len(office.records.search("Enquiry", limit=None)) == 0
    got = p.ask("enquiry", _sent(), client="10.0.2.1")
    t = today(office)
    rec = office.read_record(anne, got["record"])
    assert (rec["title"], rec["name"], rec["email"], rec["phone"], rec["organisation"]) == (
        "Enquiry from Owen Fraser", "Owen Fraser", "owen@fraserjoinery.example", "902-555-0199", "Fraser Joinery")
    assert (rec["received"], rec["consent"], rec["consent_date"], rec["source"]) == (
        t, "implied", t, "The portal's enquiry form")
    assert rec["consent_source"] == f"They asked through the portal's enquiry form on {t}"
    assert rec["status"] == "new" and office.revision_authors(got["record"]) == {"client-portal"}
    assert enquiry_run(office, got["record"])["steps"]["read"]["state"] == "active"
    # the agent reads it as any other
    reader(office, "anne")
    run_all_local(office, log=quiet)
    rec = office.read_record(anne, got["record"])
    assert (rec["status"], rec["service"]) == ("to-answer", "t1")


def test_the_portal_s_pages_offer_the_enquiry_form_and_send_it(office):
    """The portal's home page lists what anyone may send; the form asks its fields, refuses one sent incomplete
    (saying why, keeping what was written), files one sent whole once however often it is sent, and says so."""
    import re
    from test_portal import Browser
    from nova.web.portal_app import LocalClient, PortalApp
    from nova.web.server import App
    intake(office)
    token = office.issue_token(office.member("rob"), "client-portal", "portal process", scope="portal")
    b = Browser(PortalApp(LocalClient(App(office, dev=True), token), dev=True))
    status, _, page = b.go("GET", "/")
    assert status == 200 and 'href="/ask/enquiry"' in page and "Ask about our services" in page
    status, _, page = b.go("GET", "/ask/enquiry")
    assert status == 200 and 'type="email"' in page and 'name="message"' in page and "<script" not in page
    submit = re.search(r'name="_submit" value="([^"]+)"', page).group(1)
    status, _, page = b.go("POST", "/ask/enquiry", {"_submit": submit, **_sent(email="")})
    assert status == 422 and "Your email: required" in page and "Fraser Joinery" in page
    form = {"_submit": submit, **_sent()}
    status, h, _ = b.go("POST", "/ask/enquiry", form)
    assert status == 303 and h["Location"].startswith("/done/")
    assert b.go("POST", "/ask/enquiry", form)[1]["Location"] == h["Location"]
    assert len(office.records.search("Enquiry", limit=None)) == 1, "one enquiry, however often sent"
    page = b.go("GET", h["Location"])[2]
    assert "someone at the practice will reply" in page and "Enquiry/" not in page


def test_a_portal_ask_the_portal_could_not_file_is_refused_with_a_clear_problem(office):
    """Rule (nova/portal.py): an ask names a record type the portal's member may write, whose own workflow
    takes in what is sent; it asks fields a person fills in (words or a choice), never one a workflow or a move
    writes, and gives or asks every field the type requires. A module's ask is offered once the practice lets its
    portal's member write it, so it is not a problem before then."""
    import copy
    import dataclasses
    from nova.portal import check_config
    assert check_config(office.pack) == []

    def pack_with(ask, intake=True):
        members = [dict(m, roles=[*m.get("roles", []), "enquiry-intake"]) if intake and m["id"] == "client-portal"
                   else m for m in office.pack.members]
        portal = copy.deepcopy(office.pack.portal)
        portal["asks"] = {"question": ask}
        return dataclasses.replace(office.pack, portal=portal, members=members)

    ok = {"label": "Ask us", "type": "Enquiry", "fields": ["name", {"field": "message", "required": True}],
          "values": {"title": "From {{ask.name}} on {{today}}"}, "today": ["received"]}
    assert check_config(pack_with(ok)) == []
    for change, says in (
            ({"fields": ["name", "kind"]}, "kind is written by workflow"),
            ({"fields": ["name", "status"]}, "status is written by a move"),
            ({"fields": ["name", "became"]}, "a person fills in words or picks a choice"),
            ({"fields": ["name", "favourite"]}, "has no field 'favourite'"),
            ({"fields": [{"field": "consent", "choices": {"maybe": "Maybe"}}]}, "no choice 'maybe'"),
            ({"type": "Nope"}, "no record type"),
            ({"type": "Client"}, "abstract"),
            ({"values": {"title": "From {{ask.phone}}"}}, "names no field the ask asks"),
            ({"values": {"title": "From {{run.today}}"}}, "only {{ask.<field>}} and {{today}}"),
            ({"values": {}}, "needs title"),
            ({"today": ["name"]}, "no date field 'name'"),
            ({"colour": "teal"}, "colour")):
        problems = check_config(pack_with({**ok, **change}))
        assert problems and any(says in p for p in problems), (change, problems)
    problems = check_config(pack_with(ok, intake=False))
    assert any("may not write relationships" in p for p in problems), problems


def test_a_new_enquiry_asks_what_is_known_and_won_picks_what_it_became(firm):
    """The form for a new enquiry asks what is known when it comes in, not why it was lost or what it became (those
    are the Lost and Won screens'). What it became is any record, picked from those the member reads by name or key,
    not an address typed."""
    import re
    from nova.web.server import App
    lee, kim = firm.member("lee"), firm.member("kim")
    client = firm.create_record(kim, "Client", {"name": [{"text": "Avery Boudreau"}]})
    ref = f"Client/{client['id']}"
    app = App(firm, dev=False)
    page = app.page_record_new({"me": lee, "query": {}, "path": "/records/Enquiry/new"}, "Enquiry")
    asked = set(re.findall(r'name="([a-z_]+)"', page))
    assert {"title", "from", "received", "owner", "value"} <= asked and not {"lost_reason", "became"} & asked
    became = firm.record_type("Enquiry").field("became")
    app._local.me = lee
    html = app._input(became, None, lee)
    assert 'list="dl-' in html and "Avery Boudreau (Client) · " in html and "Type/id" not in html
    picked = next(o for o in re.findall(r'<option value="([^"]+)">', html) if o.startswith("Avery Boudreau"))
    assert app._coerce(became, picked) == app._coerce(became, ref) == app._coerce(became, "Avery Boudreau")
    assert schema.ref_of(app._coerce(became, firm.key_of(ref))) == ref
    with pytest.raises(Invalid, match="no record is called"):
        app._coerce(became, "Nobody at all")


def test_reception_reads_the_directory_and_not_the_pipeline(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    org = make(firm, lee, "Organization", {"name": "Maritime Mutual", "kind": "insurer", "crm_status": "prospect"})
    e = make(firm, lee, "Enquiry", {"title": "Payroll", "from": org})
    assert firm.read_record(kim, org)["name"] == "Maritime Mutual"
    with pytest.raises(Denied):
        firm.read_record(kim, e)
    with pytest.raises(Denied):
        make(firm, kim, "Organization", {"name": "X", "kind": "other", "crm_status": "active"})


def _follow_up(firm, consent: dict):
    lee = firm.member("lee")
    org = make(firm, lee, "Organization", {"name": "South Shore League", "kind": "referrer", "crm_status": "active",
                                           "account_owner": "lee"})
    raj = make(firm, lee, "Person", {"name": "Raj Pillai", "works_at": org, "email": "raj@example.com", **consent})
    make(firm, lee, "Interaction", {"with": org, "kind": "meeting", "at": f"{today(firm)}T08:00:00", "contact": raj,
                                    "summary": "Three members asked for a call.", "follow_up": today(firm)})
    return raj


def test_finding_whom_to_follow_up_with_says_who_it_found_never_the_interactions_summary(firm, monkeypatch):
    """Rule: crm.follow-up-who's ``summary`` is its own sentence, as an action's is (``said_of``): the record's page
    and its History say who follows the interaction up and with whom, each named as far as the reader may see them
    (the contact a link by its name, or by its kind for one who may not read contacts), never the interaction's own
    summary as if the step had done that; the draft reads that as ``interaction_summary``."""
    import html
    import re
    from nova.web.server import App
    lee = firm.member("lee")
    raj = _follow_up(firm, {})
    firm.engine.tick(morning(firm))
    run = next(r for r in firm.engine.runs() if r["workflow_id"] == "crm-follow-up")
    who = run["ctx"]["who"]
    assert who["interaction_summary"] == "Three members asked for a call."
    assert who["summary"] == f"{lee['name']} follows it up with {raj}."
    app = App(firm, dev=False)

    def line(me):
        block = html.unescape(app._activity_html(me, run["record"], "/x"))
        return re.search(r"<b>Find the owner and whom to write to</b>: (.*?)</li>", block).group(1)
    said = line(lee)
    assert "Three members" not in said, said
    assert f'{lee["name"]} follows it up with <a href="{app.record_href(raj)}">Raj Pillai</a>.' in said, said
    assert f'follows it up with <a href="{app.record_href(raj)}">Raj Pillai</a>.' in \
        app._values(who, lee)  # the task's context says it as the page does
    label = firm.record_type("Person").label
    monkeypatch.setattr(firm, "may_read", lambda viewer, rtype: rtype != "Person")  # one kept from contacts
    assert f'follows it up with <a href="{app.record_href(raj)}">{label}</a>.' in line(lee)


def test_a_due_follow_up_goes_to_the_owner_an_agent_drafts_and_a_person_sends(firm):
    agent = drafter(firm)
    lee = firm.member("lee")
    raj = _follow_up(firm, {"consent": "express", "consent_date": shift_date(today(firm), "-", 30, "d"),
                            "consent_source": "Signed form"})
    due = next(w for w in viewmod.compute(firm, lee, firm.view("crm-follow-ups")) if w["title"] == "Due now")
    assert due["total"] == 1
    firm.engine.tick(morning(firm))
    run = next(r for r in firm.engine.runs() if r["workflow_id"] == "crm-follow-up")
    assert run["ctx"]["who"]["owner"] == "lee" and run["ctx"]["who"]["to"] == raj
    run_all_local(firm, log=quiet)
    run = firm.engine.run(run["id"])
    assert run["steps"]["draft"]["by"] == "rel-agent" and "Three members" in run["ctx"]["draft"]["body"]
    send = item_for(firm, run, "send")
    assert firm.engine.item(send)["assignee"] == "lee"
    assert not firm.engine.eligibility(agent, firm.engine.item(send))[0]  # an agent never sends
    firm.engine.complete(lee, send, {"outcome": "emailed", "subject": "Following up", "body": "Hello Raj"})
    row = firm.db.outbox.find_one({"run_id": run["id"]})
    assert row["recipient"] == raj and row["purpose"] == "commercial" and row["status"] == "queued"
    assert row["address"] == "raj@example.com"  # the contact's email, copied on: a connector can deliver it
    assert firm.engine.run(run["id"])["status"] == "completed"
    firm.engine.tick(morning(firm))  # asked once for this date: the next run waits for its next date
    runs = [r for r in firm.engine.runs() if r["workflow_id"] == "crm-follow-up"]
    assert len(runs) == 2 and runs[0]["status"] == "running" and runs[0]["ctx"]["run"]["previous"] == run["id"]
    assert firm.engine.run(runs[0]["id"])["steps"]["due"]["state"] == "waiting"
    due = next(w for w in viewmod.compute(firm, lee, firm.view("crm-follow-ups")) if w["title"] == "Due now")
    assert due["total"] == 0


def test_a_follow_up_to_a_contact_without_consent_is_refused_and_the_person_told(firm):
    drafter(firm)
    lee = firm.member("lee")
    _follow_up(firm, {})
    firm.engine.tick(morning(firm))
    run_all_local(firm, log=quiet)
    run = next(r for r in firm.engine.runs() if r["workflow_id"] == "crm-follow-up")
    firm.engine.complete(lee, item_for(firm, run, "send"), {"outcome": "emailed", "subject": "Hi", "body": "Hello"})
    run = firm.engine.run(run["id"])
    assert run["steps"]["email"]["state"] == "failed" and "no consent" in run["steps"]["email"]["error"]
    assert run["steps"]["email"]["error"].startswith("Raj Pillai has no consent")  # why, in words: no action's name
    assert firm.db.outbox.find_one({"run_id": run["id"]}) is None
    told = [i["title"] for i in firm.engine.inbox(lee) if i["kind"] == "notice" and "no consent" in i["title"]]
    assert told and all("“Not sent”" in t and "retry" not in t for t in told)  # where it went, not "try again"
    assert not any("message.send" in t or "refused:" in t for t in told), told
    # not followed up: it is Not sent, the Done mark skipped, and its owner answers again
    intr = run["record"]
    assert firm.read_record(lee, intr)["status"] == "not-sent" and run["status"] == "running"
    assert run["steps"]["done"]["state"] == "skipped" and run["steps"]["emailed--to"]["state"] == "skipped"
    answer = item_for(firm, run, "answer")
    assert firm.engine.item(answer)["assignee"] == "lee"
    # its page: Not sent, the email did not go through (why), no Stuck banner and no "Try it again" for a policy owner
    from nova.web.server import App
    app = App(firm, dev=False)
    rt = firm.record_type("Interaction")
    for who in (lee, firm.member(next(m["id"] for m in firm.members("person") if firm.is_policy_owner(m)))):
        head, body = app.record_work({"me": who}, intr, rt, firm.records.read(*intr.split("/", 1)), "not-sent", "/x")
        assert "Not sent" in head and "Stuck" not in body and "Try it again" not in body
    block = app._activity_html(lee, intr, "/x")
    assert "After “Send it by email”" in block and "did not go through" in block and "no consent" in block
    # the step's words say where that reason is (beside the automation, above and in the History), not the Outbox,
    # which has no row for a message refused when it was queued
    said = " ".join(firm.engine.context(lee, answer)["step"]["instructions"].split())
    assert "beside “Email the contact” above, and in the History" in said and "outbox says" not in said.lower()
    assert "Email the contact" in block
    firm.engine.complete(lee, answer, {"outcome": "not-needed-instead"})
    run = firm.engine.run(run["id"])
    assert run["status"] == "completed" and firm.read_record(lee, intr)["status"] == "logged"
    nxt = [r for r in firm.engine.runs() if r["workflow_id"] == "crm-follow-up" and r["id"] != run["id"]]
    assert len(nxt) == 1 and nxt[0]["ctx"]["run"]["previous"] == run["id"]


def test_a_follow_up_email_refused_at_delivery_shows_on_the_interaction_linked_to_the_outbox(firm):
    """Consent withdrawn after the email was queued: delivering it by hand is refused, the outbox page says so at
    its row (not an error page), and the interaction, though its next follow-up has begun, still shows its last
    email's outcome, linked to the message."""
    from nova.web.server import App, Redirect
    drafter(firm)
    lee = firm.member("lee")
    raj = _follow_up(firm, {"consent": "express", "consent_date": shift_date(today(firm), "-", 30, "d"),
                            "consent_source": "Signed form"})
    firm.engine.tick(morning(firm))
    run_all_local(firm, log=quiet)
    run = next(r for r in firm.engine.runs() if r["workflow_id"] == "crm-follow-up")
    firm.engine.complete(lee, item_for(firm, run, "send"), {"outcome": "emailed", "subject": "Hi", "body": "Hello"})
    intr, row = run["record"], firm.db.outbox.find_one({"run_id": run["id"]})
    assert firm.engine.run(run["id"])["status"] == "completed"
    rt = firm.record_type("Person")
    rec = firm.records.read(*raj.split("/", 1))
    f = rt.field("consent_withdrawn")
    firm.update_record(lee, raj, schema.set_in(dict(rec), schema.locate(rec, f["path"], f["with"]).split("."),
                                               today(firm), f["with"]))
    app = App(firm, dev=False)
    # the firm names no message class: lee reads what the message holds, and the outbox
    firm.authz.write([(f"data_class:{c}", "reader", member_ref("lee"))
                      for c in {*row["classes"], "correspondence"}])
    lee = firm.member("lee")
    with pytest.raises(Redirect) as went:
        app.post_outbox_delivered({"me": lee, "body": b"note=phoned+him", "query": {}}, str(row["id"]))
    assert went.value.to == f"/outbox?refused={row['id']}#msg-{row['id']}"
    assert firm.db.outbox.get(row["id"])["status"] == "refused"
    page = app.page_outbox({"me": lee, "query": {"refused": str(row["id"])}, "path": "/outbox", "headers": {}})
    assert "was not delivered: it is refused" in page and "withdrew consent" in page
    assert "Refused: no consent" in page and "Raj Pillai" in page  # worded, and the contact named
    moves = firm.record_activity(lee, intr)
    assert moves[-1]["after_person"] is False  # the next pass's start follows on from the last follow-up
    email = next(r for m in moves for r in m["ran"] if r["step"] == "email")
    assert email["message"] == "refused" and email["message_id"] == row["id"] and "withdrew" in email["message_why"]
    block = app._activity_html(lee, intr, "/x")
    assert "Email the contact" in block and "refused, not delivered" in block
    assert f'href="/outbox?msg={row["id"]}#msg-{row["id"]}"' in block and "<details class=\"ra-fold\" open>" in block


def test_implied_consent_lapsing_within_30_days_is_flagged_for_its_owner(firm):
    lee = firm.member("lee")
    t = today(firm)
    soon = make(firm, lee, "Person", {"name": "Soon", "account_owner": "lee", "consent": "implied",
                                      "consent_date": shift_date(shift_date(t, "-", 2, "y"), "+", 20, "d"),
                                      "consent_source": "Contract"})
    later = make(firm, lee, "Person", {"name": "Later", "account_owner": "lee", "consent": "implied",
                                       "consent_date": shift_date(shift_date(t, "-", 2, "y"), "+", 40, "d"),
                                       "consent_source": "Contract"})
    make(firm, lee, "Person", {"name": "Express", "consent": "express", "consent_source": "Form",
                               "consent_date": shift_date(t, "-", 3, "y")})
    firm.engine.tick(morning(firm))
    runs = [r for r in firm.engine.runs() if r["workflow_id"] == "crm-consent-expiry"]
    assert [r["record"] for r in runs] == [soon]
    assert firm.read_record(lee, soon)["consent_flag"].startswith("implied consent lapses ")
    assert "consent_flag" not in firm.read_record(lee, later)
    task = item_for(firm, runs[0], "renew")
    assert firm.engine.item(task)["assignee"] == "lee" and firm.engine.item(task)["persons_only"]
    # due as it lapses (the end of its last day, as the hub reads it), not 30 days from the sweep
    from datetime import datetime, timedelta
    from nova import clock
    from nova import workflows as wfmod
    lapses = shift_date(firm.read_record(lee, soon)["consent_date"], "+", 2, "y")
    assert firm.consent_problem(soon, "commercial", shift_date(lapses, "-", 1, "d")) is None
    assert "lapsed on " + lapses in firm.consent_problem(soon, "commercial", lapses)
    tz = firm.engine.zone()
    end = clock.utc(datetime.fromisoformat(lapses + "T23:59:00"), tz) - timedelta(days=1)
    assert firm.engine.item(task)["due_at"] == clock.stamp(end, tz)
    labels = {f["name"]: f["label"] for f in firm.record_type("Person").fields}
    assert wfmod.due_words(firm.workflow("crm-consent-expiry")[0].step("renew").due, labels) == \
        "1 day before the date in Consent given on plus 2 years"
    firm.engine.complete(lee, task, {"outcome": "express", "date": t, "source": "Email reply"})
    rec = firm.read_record(lee, soon)
    assert rec["consent"] == "express" and rec["consent_date"] == t and not rec.get("consent_flag")
    assert firm.consent_problem(soon, "commercial") is None


def test_a_lapsing_consent_is_renewed_only_with_when_and_how_and_lapses_asking_nothing(firm):
    lee, t = firm.member("lee"), today(firm)
    given = shift_date(shift_date(t, "-", 2, "y"), "+", 10, "d")
    renewed, left = (make(firm, lee, "Person", {"name": n, "account_owner": "lee", "consent": "implied",
                                                "consent_date": given, "consent_source": "Contract"})
                     for n in ("Renewed", "Left"))
    firm.engine.tick(morning(firm))
    run = {r["record"]: r for r in firm.engine.runs() if r["workflow_id"] == "crm-consent-expiry"}
    task = item_for(firm, run[renewed], "renew")
    flagged = firm.read_record(lee, renewed)
    for outcome in ("express", "implied"):  # a renewal with nothing recorded is no renewal
        with pytest.raises(Invalid) as exc:
            firm.engine.complete(lee, task, {"outcome": outcome})
        assert exc.value.problems == ["Given on is required", "How it was given is required"]
    assert firm.read_record(lee, renewed) == flagged and firm.engine.run(run[renewed]["id"])["at"] == "to-renew"
    firm.engine.complete(lee, task, {"outcome": "implied", "date": t, "source": "Engagement letter signed"})
    rec = firm.read_record(lee, renewed)
    assert (rec["consent"], rec["consent_date"], rec["consent_source"]) == ("implied", t, "Engagement letter signed")
    assert not rec.get("consent_flag") and firm.engine.run(run[renewed]["id"])["at"] == "renewed"
    # letting it lapse asks neither, and takes neither
    step = firm.workflow("crm-consent-expiry")[0].step("renew")
    assert [f["name"] for f in step.fields if fields.asked(f, "lapse")] == []
    firm.engine.complete(lee, item_for(firm, run[left], "renew"), {"outcome": "lapse", "date": t, "source": "x"})
    rec = firm.read_record(lee, left)
    assert (rec["consent_date"], rec["consent_source"]) == (given, "Contract")
    assert rec["consent_flag"].endswith(": not renewed") and firm.engine.run(run[left]["id"])["at"] == "lapsing"


def test_its_mcp_server_offers_records_moves_and_views_never_sending(firm):
    agent = drafter(firm)
    names = {t["name"] for t in mcp.tools(firm, "crm", firm.member("lee"))}
    assert {"create_organization", "update_person", "create_interaction", "move_enquiry",
            "view_crm_pipeline", "view_crm_follow_ups"} <= names
    assert not any("send" in n or "sign" in n for n in names)
    # the drafting agent reads, and changes nothing
    assert {t["name"] for t in mcp.tools(firm, "crm", agent)} == {
        "search_organization", "read_organization", "search_person", "read_person",
        "search_interaction", "read_interaction", "search_enquiry", "read_enquiry"}


def test_it_holds_no_health_information_and_names_no_practice():
    mod = ROOT / "modules" / "crm"
    assert "NO PERSONAL HEALTH INFORMATION" in (mod / "module.toml").read_text()
    text = "\n".join(p.read_text() for p in mod.rglob("*") if p.is_file() and p.suffix in (".toml", ".py"))
    for word in ("patient", "diagnos", "physician", "Patient", "Practitioner", "Observation", "lighthouse"):
        assert word not in text, word
    # optional: no shared pack installs it by default (a custom overlay names the modules its own practice runs)
    import tomllib
    for p in [*(ROOT / "packs").rglob("pack.toml"), *(ROOT / "overlays").rglob("pack.toml")]:
        doc = tomllib.loads(p.read_text())
        assert doc.get("base") or "crm" not in doc.get("modules", []), p


def test_the_demo_s_refused_follow_up_is_to_someone_with_no_consent_anywhere(office):
    """The demo's call with Dana Comeau is followed up today, and the email is refused: she has no consent on record
    anywhere (no enquiry of hers gives one). The members' workshop enquiry is Simone Landry's, a colleague of hers."""
    import json
    code = crm_code(office)
    code.demo(office)
    rt = office.record_type("Person")
    people = {schema.first(r, rt.field("name")["path"]): r for r in office.records.search("Person", limit=None)}
    dana, simone = people["Dana Comeau"], people["Simone Landry"]
    assert all(schema.first(dana, rt.field(k)["path"]) in (None, "") for k in ("consent", "consent_date"))
    dref, sref = f"Person/{dana['id']}", f"Person/{simone['id']}"
    enquiries = office.records.search("Enquiry", limit=None)
    assert not [q for q in enquiries if dref in json.dumps(q, default=str) or "dana@" in json.dumps(q, default=str)]
    (workshop,) = [q for q in enquiries if q["title"] == "Workshop series for members"]
    assert workshop["name"] == "Simone Landry" and sref in json.dumps(workshop, default=str)
    (call,) = [i for i in office.records.search("Interaction", limit=None) if dref in json.dumps(i, default=str)]
    office.engine.tick(morning(office))
    run_all_local(office, log=quiet)
    run = next(r for r in office.engine.runs() if r["workflow_id"] == "crm-follow-up"
               and r["record"] == f"Interaction/{call['id']}" and r["status"] == "running")
    send = item_for(office, run, "send")
    # what the owner reads: the action's answer (who to write to) by the interaction's own fields, in words
    from nova.web.server import App
    item = office.engine.item(send)
    form = App(office, dev=False)._work_form(office.member(item["assignee"]), item, send,
                                             office.engine.step_of(item)[2])
    assert "<th>Kind</th><td>Call</td>" in form and "<td>call</td>" not in form, form
    office.engine.complete(office.member(office.engine.item(send)["assignee"]), send,
                           {"outcome": "emailed", "subject": "A referral card", "body": "Hello Dana"})
    run = office.engine.run(run["id"])
    assert run["steps"]["email"]["state"] == "failed"
    assert run["steps"]["email"]["error"].startswith("Dana Comeau · Branch lead has no consent to commercial"), run[
        "steps"]["email"]["error"]


def test_tidewater_crm_says_what_is_true_of_it_on_its_portal_and_beside_its_hub():
    """The overlay's own portal says what an enquiry is used for (a reply and, with consent, the firm's news) and that
    its agents run on the firm's own model in Canada; it names no company it does not use (it sends nothing off the
    premises: no [[models.hosted]]). [portal] is a whole table, so the overlay copies the base's: it is the base's but
    for those two lines."""
    import tomllib
    from nova.pack import load
    base, mine = load(str(ROOT / "packs" / "accounting-office")), load(str(ROOT / "overlays" / "tidewater-crm"))
    assert mine.version == base.version and (mine.models or {}).get("hosted", []) == []
    text = (ROOT / "overlays" / "tidewater-crm" / "pack.toml").read_text()
    for name in ("Anthropic", "Claude", "OpenAI", "Google", "Microsoft", "Amazon", "AWS"):
        assert name not in text, name
    privacy = mine.portal["privacy"]
    assert "to reply to it" in privacy and "our news, if you ask for it" in privacy
    assert "the firm's own model, in Canada" in privacy and "PIPEDA" in privacy
    assert "the firm's own model, in Canada" in mine.portal["uploads"]["slips"]["notice"]
    raw = tomllib.loads(text)
    assert set(raw["portal"]) == set(tomllib.loads((ROOT / "packs" / "accounting-office" / "pack.toml").read_text())[
        "portal"]), "the overlay's [portal] has every key the base's has"

    def but_its_own(portal):
        out = {**portal, "privacy": None, "uploads": {**portal["uploads"],
                                                      "slips": {**portal["uploads"]["slips"], "notice": None}}}
        return out
    assert but_its_own(mine.portal) == but_its_own(base.portal), "the rest of [portal] is the base's"


def test_tidewater_crm_s_hub_says_its_data_stays_in_canada():
    """Beside the hub (the sidebar's legal line, from the pack's [[models.hosted]]): with no model off the premises,
    its data stays in Canada; the base, whose tax agents run on a hosted model, says by whom its values are worked on."""
    from types import SimpleNamespace
    from nova.pack import load
    from nova.web.server import App
    for name, says, not_said in (("tidewater-crm", "data stays in Canada", "worked on by"),
                                 ("accounting-office", "some values are worked on by", "data stays in")):
        pack = load(str(ROOT / ("overlays" if name == "tidewater-crm" else "packs") / name))
        app = App.__new__(App)  # the line is the policy's, which the hub (the one place that knows the pack's list and
        # what a second policy owner approved) hands over: the stub's is the pack's alone, and the line does not guess
        app.hub = SimpleNamespace(pack=pack, hosted_policy=lambda: list((pack.models or {}).get("hosted") or []))
        line = app._residency_line(pack.practice)
        assert says in line and not_said not in line, (name, line)


def test_a_condition_moves_a_date_by_days_weeks_months_or_years():
    from nova import expr
    ctx = {"run": {"today": "2026-11-21"}, "record": {"given": "2024-12-10", "none": None}}
    assert expr.holds("record.given + 2y > run.today and record.given + 2y <= run.today + 30d", ctx)
    assert not expr.holds("record.given + 2y <= run.today", ctx)
    assert not expr.holds("record.none + 2y <= run.today", ctx)  # no date: no comparison holds
    assert expr.holds("run.today - 1w == '2026-11-14' and run.today + 3m == '2027-02-21'", ctx)
    assert expr.holds("-3 < 2", ctx)  # a minus sign before a number is still a number
