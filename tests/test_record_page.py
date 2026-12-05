"""The record's own page is where its work is done, as an issue is in a tracker: its state beside the title, the
moves the member may make (a move that asks for something on its transition screen), the step it is at, cancelling
it, and its steps told in its history. A run's page is only for work about no record; every link to work about a
record opens the record."""

import html
import json
import re
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

import pytest

from conftest import M, follow_up_run, item_for, quiet, visit_run
from nova.agents.runner import AgentRunner, HttpClient
from nova.web.server import App, make_handler
from test_crm import firm  # noqa: F401 - a fixture: an accounting firm with the relationships module
from device_maker import company  # noqa: F401 - a fixture: the device maker's hub (tests/device_maker.py)
from test_rules import PAPER, _first, _in_force, _jobs
from test_web import _ellen, _moves, addr, call, follow, passphrase, server, token  # noqa: F401 - server is a fixture


def _job(hub, title="Fix the autoclave"):
    _jobs(hub, walked=False)
    rec = hub.create_record(M(hub, "dr-amara"), "Job", {"title": title})
    return f"Job/{rec['id']}"


def test_a_move_that_asks_opens_its_screen_with_the_fields_the_required_marked_and_what_was_typed_kept(hub, server):
    ref = _job(hub)
    amara = token(hub, "dr-amara")
    url = f"/records/{ref}"
    code, _ = call(server, "POST", f"{url}/move", amara, form={"to": "doing"})  # asks nothing: made at once
    assert code == 303 and hub.records.read(*ref.split("/"))["status"] == "doing"
    page = call(server, "GET", url, amara)[1]
    status = page.split('class="rec-status"', 1)[1].split("</div>", 1)[0]
    assert "Doing" in status  # its state, beside the title
    moves = page.split('class="rw-moves"', 1)[1].split("</div>", 1)[0]
    assert f'href="{url}/move?to=done" data-modal>Finish…</a>' in moves  # it asks: its screen first
    code, screen = call(server, "GET", f"{url}/move?to=done", amara)
    assert code == 200 and 'name="outcome"' in screen and 'name="hours"' in screen
    outcome = screen.split('name="outcome"', 1)[0].rsplit("<label", 1)[1]
    assert "Outcome" in outcome and ("required" in screen.split('name="outcome"', 1)[1].split(">", 1)[0]
                                     or "*" in outcome)
    # refused (the required one left empty): the same screen, saying why, with what was typed kept, nothing moved
    code, again = call(server, "POST", f"{url}/move", amara, form={"to": "done", "hours": "3", "_screen": "1"})
    assert code == 422 and 'role="alert"' in again and "Outcome" in again and 'value="3"' in again
    assert hub.records.read(*ref.split("/"))["status"] == "doing"
    code, _ = call(server, "POST", f"{url}/move", amara, form={"to": "done", "outcome": "New seal", "hours": "3",
                                                                "_screen": "1"})
    rec = hub.records.read(*ref.split("/"))
    assert code == 303 and rec["status"] == "done" and rec["outcome"] == "New seal"


def test_a_signed_move_says_what_is_signed_and_takes_the_signers_confirmation(hub, server):
    ref = _job(hub)
    amara = M(hub, "dr-amara")
    hub.move_record(amara, ref, "doing")
    hub.move_record(amara, ref, "done", {"outcome": "Done"})
    tok, words = token(hub, "dr-amara"), passphrase(hub, "dr-amara")
    url = f"/records/{ref}"
    screen = call(server, "GET", f"{url}/move?to=approved", tok)[1]
    assert "“Approved”" in screen and 'name="_sign_ok"' in screen and 'name="_seen"' in screen
    seen = re.search(r'name="_seen" value="([^"]+)"', screen).group(1)
    code, page = call(server, "POST", f"{url}/move", tok, form={"to": "approved", "_screen": "1", "_seen": seen,
                                                                 "_comment": "Checked the log"})
    assert code == 422 and "tick that you have read it" in page and "Checked the log" in page  # the comment kept
    code, page = call(server, "POST", f"{url}/move", tok, form={"to": "approved", "_screen": "1", "_seen": seen,
                                                                 "_sign_ok": "1", "passphrase": "wrong words",
                                                                 "_comment": "Checked the log"})
    assert code in (403, 422) and 'role="alert"' in page and "Checked the log" in page
    assert hub.records.read(*ref.split("/"))["status"] == "done"
    code, _ = call(server, "POST", f"{url}/move", tok, form={"to": "approved", "_screen": "1", "_seen": seen,
                                                              "_sign_ok": "1", "passphrase": words})
    assert code == 303 and hub.records.read(*ref.split("/"))["status"] == "approved"
    assert [s["meaning"] for s in hub.signatures(amara, ref)] == ["Approved"]
    hist = call(server, "GET", f"{url}?tab=history", tok)[1]
    assert "signed 'Approved' by Dr. Amara Okafor" in html.unescape(hist)


def test_the_sign_tab_leaves_out_a_meaning_its_not_by_keeps_you_from_and_says_why(hub, server):
    _in_force(hub, PAPER)
    rec = hub.create_record(M(hub, "jo"), "Paper", {"title": "A-1", "prepared_by": "dr-liam", "team": ["noor"]})
    url = f"/records/Paper/{rec['id']}?tab=signatures"
    page = html.unescape(call(server, "GET", url, token(hub, "dr-liam"))[1])
    assert "You do not sign it “Reviewed”: whoever prepared it does not also do this." in page
    assert 'value="Reviewed"' not in page and 'value="Seen"' in page  # what they may sign is still offered
    page = html.unescape(call(server, "GET", url, token(hub, "dr-amara"))[1])
    assert 'value="Reviewed"' in page and "You do not sign it" not in page


def test_a_run_about_a_record_opens_the_record_and_one_about_none_keeps_its_page(hub, server):
    run = visit_run(hub)
    amara = token(hub, "dr-amara")
    code, _ = call(server, "GET", f"/runs/{run['id']}", amara)
    assert code == 303
    code, page = follow(server, f"/runs/{run['id']}", amara)
    assert code == 200 and 'id="work"' in page
    from nova.web.server import App
    app = App(hub, dev=False)
    assert app.run_href(run) == f"{app.record_href(run['record'])}#work"
    assert app.run_href({"id": "run-x"}) == "/runs/run-x"
    hub.db.runs.update({"_id": run["id"]}, {"$set": {"record": None}})  # work about no record
    code, page = call(server, "GET", f"/runs/{run['id']}", amara)
    assert code == 200 and "run-head" in page


def test_no_page_links_work_about_a_record_to_the_run(hub, server):
    run = visit_run(hub)
    pid = run["subject"].split("/")[1]
    for who in ("dr-amara", "jo", "rana"):
        tok = token(hub, who)
        for path in ("/", "/board", f"/patients/{pid}", f"/records/{run['record']}", "/schedule",
                     "/search?q=" + urllib.parse.quote("Priya")):
            code, page = call(server, "GET", path, tok)
            if code != 200:
                continue
            assert not re.search(r'href="/runs/run-', page), (who, path)
    api = call(server, "GET", f"/api/runs/{run['id']}", token(hub, "dr-amara"))[1]
    assert f'"href": "{addr(hub, run["record"])}#work"' in api.replace('":"', '": "')


def test_the_history_tells_the_steps_and_folds_what_the_member_may_not_read(hub, server):
    run = visit_run(hub)
    url = f"/records/{run['record']}?tab=history"
    page = call(server, "GET", url, token(hub, "dr-amara"))[1]
    journey = html.unescape(page.split('<section id="journey"', 1)[1].split("</section>", 1)[0])
    assert 'class="jr-strip"' in journey and journey.count('<li class="jr-stage') >= 3  # nested by stage
    assert "<b>End the visit</b>" in journey and "done" in journey
    assert 'class="jr-move jr-edge jr-done"' in journey  # a move along its workflow's edge, with what it ran
    jo = call(server, "GET", url, token(hub, "jo"))[1]
    shown = jo.split('<section id="journey"', 1)[1].split("</section>", 1)[0]
    assert "not shown to you" in shown and "Draft the note" not in shown  # a clinical step, folded to one line
    assert shown.count('<li class="jr-stage') == journey.count('<li class="jr-stage')  # where it went is its own


def test_work_is_cancelled_from_the_record_and_a_refusal_says_why_there(hub, server):
    run = hub.engine.start(M(hub, "jo"), "clinic-appointment-request", record=_ellen(hub),
                           inputs={"reason": "a form for my employer", "kind": "forms", "urgency": "routine"})
    run = hub.engine.run(run["id"])
    back = addr(hub, run['record']) + "#work"
    page = call(server, "GET", back.split("#")[0], token(hub, "jo"))[1]
    cancel = page.split('class="cancel-work"', 1)[1].split("</details>", 1)[0]
    assert f'action="/runs/{run["id"]}/cancel"' in cancel and f'name="_back" value="{back}"' in cancel
    refuser = next((m for m in ("sam", "noor", "dr-liam")
                    if hub.engine.cancel_refusal(M(hub, m), run)), None)
    assert refuser
    if refuser:  # someone the work is not theirs to cancel: the record's page again, saying why
        code, page = call(server, "POST", f"/runs/{run['id']}/cancel", token(hub, refuser),
                          form={"reason": "not needed", "_back": back})
        assert code == 403 and "you may not cancel it" in page and 'id="work"' in page
        assert hub.engine.run(run["id"])["status"] == "running"
    code, _ = call(server, "POST", f"/runs/{run['id']}/cancel", token(hub, "jo"),
                   form={"reason": "booked by phone", "_back": back})
    assert code == 303 and hub.engine.run(run["id"])["status"] == "cancelled"


def test_a_step_is_done_on_the_record_and_its_verbs_return_there(hub, server):
    run = hub.engine.start(M(hub, "jo"), "clinic-appointment-request", record=_ellen(hub),
                           inputs={"reason": "a form for my employer", "kind": "forms", "urgency": "routine"})
    run = hub.engine.run(run["id"])
    iid = item_for(hub, run, "propose")
    back = addr(hub, run['record']) + "#work"
    page = call(server, "GET", back.split("#")[0], token(hub, "jo"))[1]
    step = page.split('class="rw-step"', 1)[1]
    assert f'action="/items/{iid}/claim"' in step and f'name="_back" value="{back}"' in step
    code, _ = call(server, "POST", f"/items/{iid}/claim", token(hub, "jo"), form={"_back": back})
    assert code == 303 and hub.engine.item(iid)["status"] == "claimed"


def test_a_visit_is_under_its_patient_in_the_crumbs_of_its_page_and_its_move_screen(hub, server):
    run = visit_run(hub)
    pid = run["subject"].split("/")[1]
    amara = token(hub, "dr-amara")
    page = call(server, "GET", f"/records/{run['record']}", amara)[1]
    crumbs = page.split('class="crumbs"', 1)[1].split("</nav>", 1)[0] if 'class="crumbs"' in page else \
        page.split("aria-label=\"Breadcrumb\"", 1)[1].split("</nav>", 1)[0]
    assert f'href="/patients/{pid}"' in crumbs and "Records" not in crumbs
    screen = call(server, "GET", f"/records/{run['record']}/move?to=entered-in-error", amara)[1]
    crumbs = screen.split('class="crumbs"', 1)[1].split("</nav>", 1)[0] if 'class="crumbs"' in screen else \
        screen.split("aria-label=\"Breadcrumb\"", 1)[1].split("</nav>", 1)[0]
    assert f'href="/patients/{pid}"' in crumbs and f'href="/records/{run["record"]}"' in crumbs


def test_visits_are_listed_in_time_order_with_a_today_filter(hub, server):
    tok = token(hub, "jo")
    page = call(server, "GET", "/records/Encounter", tok)[1]
    assert 'href="/records/Encounter?when=today"' in page and "All, latest first" in page
    code, today = call(server, "GET", "/records/Encounter?when=today", tok)
    assert code == 200 and 'aria-current=page>Today' in today
    day = hub.engine.now().date()
    shown = re.findall(r"<time datetime=\"(\d{4}-\d\d-\d\d)", today.split("<table", 1)[-1])
    assert all(d == day.isoformat() for d in shown)


def test_a_patients_lab_results_and_prescriptions_are_sections_of_their_chart(hub, server):
    pid = _ellen(hub).split("/")[1]
    page = call(server, "GET", f"/patients/{pid}", token(hub, "dr-amara"))[1]
    # lab results and prescriptions are parts of the patient (Patient > Lab results > Lab result)
    for t in ("Observation", "MedicationRequest"):
        assert page.count(f'id="part-{t}"') == 1 and f'id="link-{t}"' not in page
    own = page.split('class="subnav owner-rail"', 1)[1].split("</nav>", 1)[0].split('<div class="sec">Linked here', 1)[0]
    assert 'href="#part-Observation"' in own and 'href="#part-MedicationRequest"' in own


def test_a_lab_result_is_under_its_patient_in_its_crumbs(hub, server):
    pid = _ellen(hub).split("/")[1]
    lab = next(o for o in hub.records.search("Observation", limit=None)
               if (o.get("subject") or {}).get("reference") == f"Patient/{pid}")
    page = call(server, "GET", f"/records/Observation/{lab['id']}", token(hub, "dr-amara"))[1]
    crumbs = page.split('class="crumbs"', 1)[1].split("</div>", 1)[0]
    ptitle = hub.short_title(hub.records.read("Patient", pid))
    assert crumbs.index(ptitle) < crumbs.index("Lab results") < crumbs.index(hub.short_title(lab)), crumbs


def test_on_the_record_a_decision_leads_its_step_before_the_request_it_is_about(worked, server):
    hub = worked
    run = next(r for r in hub.engine.runs(limit=1000) if r["workflow_id"] == "clinic-prescription-renewal"
               and r["steps"].get("decide", {}).get("state") == "active")
    page = call(server, "GET", f"/records/{run['record']}", token(hub, "dr-amara"))[1]
    step = page.split('class="rw-step"', 1)[1]
    assert "<h2>Decide</h2>" in step and "<h2>The request</h2>" in step
    assert step.index("<h2>Decide</h2>") < step.index("<h2>The request</h2>") < step.index("What this step reads")
    # the request's own status is where its renewal is, said in the workflow's words and tone
    assert hub.records.read(*run["record"].split("/", 1))["status"] == "deciding" and run.get("at") is None
    head = page.split('class="rw-step"', 1)[0]
    assert '<span class="loz moved">To decide</span>' in head and ">Draft</span>" not in head


def test_a_long_parts_section_shows_the_latest_fifty_and_lists_every_one(hub, server):
    pid = _ellen(hub).split("/")[1]
    ref = f"Patient/{pid}"
    amara = M(hub, "dr-amara")
    have = [o for o in hub.records.search("Observation", limit=None) if (o.get("subject") or {}).get("reference") == ref]
    tmpl = {k: v for k, v in have[0].items() if k not in ("id", "meta", "review")}
    for _ in range(51 - len(have)):
        hub.create_record(amara, "Observation", {**tmpl, "status": "final", "subject": {"reference": ref}})
    tok = token(hub, "dr-amara")
    page = call(server, "GET", f"/patients/{pid}", tok)[1]
    q = urllib.parse.quote(ref, safe="")
    section = page.split('id="part-Observation"', 1)[1].split("</section>", 1)[0]
    assert f'href="/records/Observation?linked={q}">Show all ' in section
    code, all_ = call(server, "GET", f"/records/Observation?linked={q}", tok)
    assert code == 200 and all_.count('<tr><td class="key">') >= 51  # a row each, its key first


def test_a_decision_on_the_record_is_a_button_per_outcome_each_opening_its_own_dialog(hub, server):
    """On the record's page each outcome of a decision is a button, like a move. Each opens a dialog for that outcome
    alone: the sentence it signs, what it sets going (booking a visit books one; filing it normal tells the patient),
    a comment and the signature. Deciding from it moves the work on and comes back to the record."""
    from tests.test_clinic_records import LAB, _pat
    run = hub.engine.start(M(hub, "lab-feed"), "clinic-lab-result-review", record=_pat(hub),
                           inputs={**LAB, "value": "131", "flag": "abnormal"})
    hub.engine.complete(M(hub, "clinical-admin-agent"), item_for(hub, run, "sort"),
                        {"category": "abnormal", "rationale": "low"})
    ref = hub.engine.run(run["id"])["record"]
    tok = token(hub, "dr-amara")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    step = page.split('class="rw-step"', 1)[1]
    assert 'name="outcome"' not in step  # no radios on the record: a button each
    iid = item_for(hub, run, "review")
    assert f'href="/items/{iid}/decide?outcome=file-normal' not in step  # an edge not offered: it is abnormal
    for o in ("no-action-needed", "call-patient", "book-visit"):
        assert f'href="/items/{iid}/decide?outcome={o}' in step
    code, book = call(server, "GET", f"/items/{iid}/decide?outcome=book-visit", tok)
    assert code == 200 and "data-modal-body" in book and "Book a visit" in book and "Tell the patient" not in book
    assert "I have reviewed this result" in book and 'name="outcome" value="book-visit"' in book
    code, fine = call(server, "GET", f"/items/{iid}/decide?outcome=no-action-needed", tok)
    assert "Tell the patient their result was reviewed" in fine and "Book a visit" not in fine
    assert call(server, "GET", f"/items/{iid}/decide?outcome=launch", tok)[0] == 422
    seen = re.search(r'name="seen" value="([0-9a-f]+)"', book).group(1)
    form = {"outcome": "book-visit", "comment": "talk it over", "seen": seen, "_dialog": "1",
            "_back": f"/records/{ref}#work"}
    code, again = call(server, "POST", f"/items/{iid}/decide", tok, form=form)  # signing asks for the passphrase
    assert code == 403 and "data-modal-body" in again and ">talk it over</textarea>" in again
    assert 'name="outcome" value="book-visit"' in again
    words = passphrase(hub, "dr-amara")
    code, _ = call(server, "POST", f"/items/{iid}/decide", tok, form={**form, "passphrase": words})
    assert code in (200, 303) and hub.engine.item(iid)["status"] == "done"


def test_a_call_to_the_patient_ends_with_a_button_per_outcome_each_opening_its_dialog(hub, server):
    """A task leads its step as a decision does: on the record's page, a button for each way it can end (a call:
    the patient reached, or not), each opening a dialog with the step's fields and what that ending sets going; no
    answer form trails under what the step reads. Not reached goes to a physician; refused, the dialog comes back
    with what was typed."""
    from tests.test_clinic_records import LAB, _pat
    run = hub.engine.start(M(hub, "lab-feed"), "clinic-lab-result-review", record=_pat(hub),
                           inputs={**LAB, "value": "131", "flag": "abnormal"})
    hub.engine.complete(M(hub, "clinical-admin-agent"), item_for(hub, run, "sort"),
                        {"category": "abnormal", "rationale": "low"})
    amara = M(hub, "dr-amara")
    flagged = item_for(hub, run, "review")
    hub.engine.decide(amara, flagged, "call-patient", "", seen=hub.engine.shown_digest(amara, flagged))
    run = follow_up_run(hub, run)  # the call is the follow-up's: a record of its own
    ref = run["record"]
    iid = item_for(hub, run, "call")
    tok = token(hub, "noor")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    step = page.split('class="rw-step"', 1)[1]
    assert "Your answer" not in page and 'name="notes"' not in step  # the fields are in the dialogs
    buttons = step.split('class="rw-moves"', 1)[1].split("</div>", 1)[0]
    assert f'href="/items/{iid}/answer?outcome=patient-reached' in buttons and ">Patient reached…<" in buttons
    assert f'href="/items/{iid}/answer?outcome=could-not-reach' in buttons and ">Could not reach…<" in buttons
    assert step.index('class="rw-moves"') < step.index("What this step reads")  # the buttons lead the step
    code, dlg = call(server, "GET", f"/items/{iid}/answer?outcome=could-not-reach", tok)
    assert code == 200 and "data-modal-body" in dlg and 'name="notes"' in dlg
    assert 'name="outcome" value="could-not-reach"' in dlg and "could not be reached" in dlg  # what follows
    assert call(server, "GET", f"/items/{iid}/answer?outcome=gone-fishing", tok)[0] == 422
    form = {"outcome": "could-not-reach", "_dialog": "1", "_back": f"/records/{ref}#work"}
    code, again = call(server, "POST", f"/items/{iid}/complete", tok, form=form)  # notes are required
    assert code == 422 and "data-modal-body" in again and 'name="outcome" value="could-not-reach"' in again
    # who does the work it sets going is chosen in the dialog, one person each (here: the physician's follow-up)
    needs = hub.engine.assignments_needed(hub.engine.run(run["id"]), hub.engine.step_of(hub.engine.item(iid))[2],
                                          "could-not-reach")
    assert needs and all(f'name="assign:{n["key"]}"' in dlg for n in needs)
    form = {**form, **{f"assign:{n['key']}": n["people"][0]["id"] for n in needs}}
    code, _ = call(server, "POST", f"/items/{iid}/complete", tok, form={**form, "notes": "no answer, voicemail"})
    assert code == 303 and hub.engine.item(iid)["output"]["outcome"] == "could-not-reach"
    assert hub.engine.run(run["id"])["steps"]["not-reached"]["state"] == "active"


def test_a_part_is_addressed_under_its_owner_layer_by_layer(hub, server):
    """A part's address is its owner's, then its kind (the pack's plural, as a slug) and its id, to any depth: a
    result is /patients/<id>/lab-results/<id>, a visit's note /patients/<id>/visits/<id>/notes/<id>. Its own
    address goes there; a part named under a record that does not own it is not found."""
    from tests.test_clinic_records import LAB, _pat
    run = hub.engine.start(M(hub, "lab-feed"), "clinic-lab-result-review", record=_pat(hub),
                           inputs={**LAB, "value": "131", "flag": "abnormal"})
    ref = hub.engine.run(run["id"])["record"]
    pid = hub.owner_of(hub.records.read(*ref.split("/", 1))).split("/", 1)[1]
    oid = ref.split("/", 1)[1]
    tok = token(hub, "dr-amara")
    nested = f"/patients/{pid}/lab-results/{oid}"
    import urllib.error
    import urllib.request
    from test_web import opener
    try:
        opener.open(urllib.request.Request(server + f"/records/{ref}", headers={"Authorization": f"Bearer {tok}"}))
        raise AssertionError("its own address is not where it is shown")
    except urllib.error.HTTPError as exc:
        assert exc.code == 303 and exc.headers["Location"] == nested
    code, page = call(server, "GET", nested, tok)
    assert code == 200
    crumbs = page.split('class="crumbs"', 1)[1].split("</nav>", 1)[0]
    assert f'href="/patients/{pid}"' in crumbs and "Lab results" in crumbs and "Records" not in crumbs
    # it is read inside its patient: the patient's sections beside it, its own kind marked; its actions nested too
    rail = page.split('class="subnav owner-rail"', 1)[1].split("</nav>", 1)[0]
    assert f'href="/patients/{pid}#part-Encounter"' in rail
    assert f'href="/patients/{pid}#part-Observation" aria-current="page"' in rail
    assert f'href="{nested}/export"' in page and f'/records/{ref}/export' not in page
    assert call(server, "GET", f"{nested}/export", tok)[0] == 200
    other = next(p["id"] for p in hub.records.search("Patient", limit=None) if p["id"] != pid)
    assert call(server, "GET", f"/patients/{other}/lab-results/{oid}", tok)[0] == 404  # not theirs
    assert call(server, "GET", f"/patients/{pid}/visits/{oid}", tok)[0] == 404


def test_a_referral_is_linked_by_hand_on_its_page_to_its_patients_records_and_unlinked_there(hub, server):
    """A type's ``[[link]]`` is a section of its page: Link opens a dialog listing what it may link to (the same
    patient's records), and each linked record has Unlink. The API does the same."""
    amara = token(hub, "dr-amara")
    pat = "Patient/" + next(iter(hub.records.search("Patient", limit=None)))["id"]
    ref = "ServiceRequest/" + hub.create_record(M(hub, "dr-amara"), "ServiceRequest", {
        "status": "draft", "intent": "order", "subject": {"reference": pat}, "code": {"text": "Cardiology"}},
        start_workflow=False)["id"]
    rep = "DiagnosticReport/" + hub.create_record(M(hub, "dr-amara"), "DiagnosticReport", {
        "status": "final", "code": {"text": "Echo"}, "subject": {"reference": pat}})["id"]
    url = addr(hub, ref)
    page = call(server, "GET", url, amara)[1]
    links = page.split('id="links"', 1)[1].split("</section>", 1)[0]
    assert "Specialist&#x27;s report" in links and "Sent with the letter" in links and "None linked yet" in links
    assert f'{url}/link?rel=report' in links
    code, dialog = call(server, "GET", f"{url}/link?rel=report", amara)
    assert code == 200 and f'value="{rep}"' in dialog                # the patient's report is offered
    other = [r for r in hub.records.search("DiagnosticReport", limit=None)
             if (r.get("subject") or {}).get("reference") != pat]
    assert all(f'value="DiagnosticReport/{r["id"]}"' not in dialog for r in other)  # another patient's is not
    code, page = call(server, "POST", f"{url}/link", amara, form={"rel": "nope", "to": rep})
    assert code == 422
    code, _ = call(server, "POST", f"{url}/link", amara, form={"rel": "report", "to": rep})
    assert code == 303 and hub.hand_links(M(hub, "dr-amara"), ref) == {"report": [rep]}
    links = call(server, "GET", url, amara)[1].split('id="links"', 1)[1].split("</section>", 1)[0]
    assert "Echo" in links and f'{url}/link?rel=report' not in links  # a single link, made: no second
    code, _ = call(server, "POST", f"{url}/unlink", amara, form={"rel": "report", "to": rep})
    assert code == 303 and hub.hand_links(M(hub, "dr-amara"), ref) == {}
    t, _, rid = ref.partition("/")
    assert call(server, "POST", f"/api/records/{t}/{rid}/link", amara, body={"rel": "report", "to": rep})[0] == 200
    got = json.loads(call(server, "GET", f"/api/records/{t}/{rid}/links", amara)[1])
    assert {x["rel"]: x["linked"] for x in got} == {"sent-with": [], "report": [rep]}


def test_the_record_structure_is_drawn_and_each_change_is_a_proposal_another_policy_owner_approves(hub, server):
    """/define/structure draws every type under the one it is part of, with its hand links as arcs; moving a type
    under another, adding a link and removing one each propose a version of that type, in force once approved."""
    amara, rana = token(hub, "dr-amara"), token(hub, "rana")
    code, page = call(server, "GET", "/define/structure", rana)
    assert code == 200 and 'class="st-svg"' in page
    assert 'data-type="ServiceRequest"' in page and 'data-from="ServiceRequest" data-to="DiagnosticReport"' in page
    panel = call(server, "GET", "/define/structure?type=ServiceRequest", rana)[1].split('id="st-panel"', 1)[1]
    assert "Specialist&#x27;s report" in panel and 'value="drop-link"' in panel
    # a type is never made part of its own part
    code, page = call(server, "POST", "/define/structure", rana, form={"type": "Patient", "op": "owner",
                                                                        "owner": "Encounter"})
    assert code == 422 and "its own part" in page
    code, _ = call(server, "POST", "/define/structure", rana, form={
        "type": "ServiceRequest", "op": "add-link", "label": "Follow-up visit", "to": "Encounter", "help": "x"})
    assert code == 303
    ver = hub.definition_versions("type", "ServiceRequest")[0]
    assert ver["status"] == "proposed" and "[[link]]" in ver["source"] and 'rel = "follow-up-visit"' in ver["source"]
    assert "# A referral to a specialist" in ver["source"]  # an added link keeps the text's comments
    assert hub.record_type("ServiceRequest").link("follow-up-visit") is None  # not before it is approved
    hub.approve(M(hub, "dr-amara"), "type", "ServiceRequest", ver["version"])
    x = hub.record_type("ServiceRequest").link("follow-up-visit")
    assert x["to"] == ["Encounter"] and x["many"] is False
    code, _ = call(server, "POST", "/define/structure", amara, form={
        "type": "ServiceRequest", "op": "drop-link", "rel": "follow-up-visit", "note": "not needed"})
    assert code == 303
    ver = hub.definition_versions("type", "ServiceRequest")[0]
    assert ver["status"] == "proposed" and "follow-up-visit" not in ver["source"]


def test_moving_a_type_under_another_proposes_a_required_reference_to_its_new_owner(hub, server):
    import tomllib
    rana = token(hub, "rana")
    code, page = call(server, "POST", "/define/structure", rana,
                      form={"type": "AllergyIntolerance", "op": "owner", "owner": "Encounter"})
    assert code == 303, page
    doc = tomllib.loads(hub.definition_versions("type", "AllergyIntolerance")[0]["source"])
    f = next(x for x in doc["field"] if x["name"] == doc["part_of"])
    assert f["type"] == "reference" and f["required"] and "Encounter" in str(f["target"])
    code, page = call(server, "POST", "/define/structure", rana,
                      form={"type": "Immunization", "op": "owner", "owner": ""})
    assert code == 303, page
    assert "part_of" not in tomllib.loads(hub.definition_versions("type", "Immunization")[0]["source"])


def _called_back(hub):
    """A lab result a physician sent on by "Call the patient": (its ref, the run that walked it)."""
    from tests.test_clinic_records import LAB, _pat
    run = hub.engine.start(M(hub, "lab-feed"), "clinic-lab-result-review", record=_pat(hub),
                           inputs={**LAB, "value": "131", "flag": "abnormal"})
    hub.engine.complete(M(hub, "clinical-admin-agent"), item_for(hub, run, "sort"),
                        {"category": "abnormal", "rationale": "low"})
    amara = M(hub, "dr-amara")
    iid = item_for(hub, run, "review")
    hub.engine.decide(amara, iid, "call-patient", "", seen=hub.engine.shown_digest(amara, iid))
    return hub.engine.run(run["id"])["record"], run


def test_the_history_tells_a_move_once_with_what_it_ran_and_nothing_of_the_edges_not_taken(hub, server):
    """History tells a move once, with what the move ran and started nested under it. The automations of edges the
    record did not take are not lines ("skipped"); an automated state's own work keeps its line. The page nests
    the same history by stage (``Hub.record_journey``): the move out of a stage, then its automations."""
    ref, _ = _called_back(hub)
    rows = hub.record_timeline(M(hub, "dr-amara"), ref)
    (moved,) = [r for r in rows if r["text"].startswith("Moved from in review to closed")]
    titles = [a["title"] for a in moved["ran"] if not a.get("hidden")]
    assert "Ask a nurse to call the patient" in titles and "Note who reviewed the result, and when" in titles
    assert "Ask a nurse to call the patient now (critical result)" not in titles  # its own when did not hold
    assert all(a["state"] == "done" for a in moved["ran"])
    assert sum(len(a.get("started") or []) for a in moved["ran"]) == 1  # the follow-up Task
    said = " | ".join(r["text"] for r in rows)
    assert "'Check the value against its range' done" in said  # the checking state's own automation
    for gone in ("Tell the patient it is normal", "Tell the patient their result was reviewed", "Ask for a visit",
                 "Move to Closed", "Page the physicians"):
        assert gone not in said, gone  # edges not taken, and the move itself, are no lines of their own
    assert sum(1 for r in rows if r.get("ran")) == 1  # the other moves ran nothing
    page = call(server, "GET", f"/records/{ref}?tab=history", token(hub, "dr-amara"))[1]
    journey = html.unescape(page.split('<section id="journey"', 1)[1].split("</section>", 1)[0])
    # the move out of "In review": the edge the physician chose, where it went, and what it ran under it
    review = journey.split('<li class="jr-stage', )[-2]  # the stage before the one it is in now
    assert ">In review<" in review.split("</summary>", 1)[0]
    move = review.split('<div class="jr-move jr-edge jr-done">', 1)[1]
    assert "<b>Call the patient</b>" in move.split("</div>", 1)[0] and ">Closed<" in move.split("</div>", 1)[0]
    listed = move.split('<ul class="plain ra-list">', 1)[1].split("</details>", 1)[0]
    assert "Ask a nurse to call the patient" in listed and "Note who reviewed the result, and when" in listed
    assert 'class="plain ra-started"' in listed  # the follow-up it started, as it is now
    assert "other ways out not taken" in move and "not needed" in move
    for gone in ("Tell the patient it is normal", "Ask for a visit", "Page the physicians"):
        assert gone not in journey, gone  # automations of the edges not taken are told nowhere
    assert "skipped" not in journey and not re.search(r'href="/runs/run-', journey)


def test_a_move_named_by_the_state_it_enters_says_that_word_once_in_the_history(hub, server):
    """An edge whose label is the state it enters (the visit's "Booked", into Booked) heads its move in History with
    that state once, never "Booked → Booked"; a move with words of its own still says them and where it went."""
    from test_journey import _visit
    _, ref = _visit(hub, upto="planned")  # asked for, read by a nurse, booked by the scheduling agent
    page = call(server, "GET", f"/records/{ref}?tab=history", token(hub, "dr-amara"))[1]
    journey = page.split('<section id="journey"', 1)[1].split("</section>", 1)[0]
    heads = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()
             for h in re.findall(r'<div class="jr-move-head">(.*?)</div>', journey, flags=re.S)]
    (booked,) = [h for h in heads if "Booked" in h]
    assert booked.split()[:2] == ["↓", "Booked"] and booked.count("Booked") == 1 and "→" not in booked
    asked = heads[0]
    assert asked.split()[:5] == ["↓", "Asked", "for", "→", "Being"]  # its own words, then where it went


def test_a_move_summary_counts_what_ran_what_did_not_go_through_and_what_it_started():
    from nova.web.records_pages import ran_summary
    ran = [{"state": "done", "started": [{"ref": "Task/1"}]}, {"state": "done"}, {"state": "failed"},
           {"state": "held"}, {"state": "done", "hidden": True, "started": [{"ref": "Task/2"}]}]
    assert ran_summary(ran) == ("3 automations ran, 1 automation did not go through, 1 automation waiting, "
                                "1 record started")  # a hidden one counts, but names no record it started
    assert ran_summary([{"state": "done"}]) == "1 automation ran"


def _block(page: str) -> str:
    """The work section's block for the latest move (``rw-activity``), as the page has it."""
    return page.split('<section id="activity"', 1)[1].split("</section>", 1)[0]


def test_a_closed_result_shows_what_its_last_move_set_going_and_the_follow_up_as_it_is_now(
        hub, server):
    """The block in the work section: after "Call the patient", every automation on that edge with its outcome and
    the follow-up Task as it is now (its link, its state, who holds it), and nothing of the edges not taken. The
    result is closed, yet the section is there while the Task is open. A Task only waiting for a person is theirs to
    move on, not something the move is still doing: settled, no ``data-live``, no Refresh, before and after."""
    from test_web import addr
    ref, run = _called_back(hub)
    fu = follow_up_run(hub, run)
    tok = token(hub, "dr-amara")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    assert page.index('id="work"') < page.index('<section id="activity" class="rw-activity"')
    block = _block(page)
    said = html.unescape(block)
    assert "After “Call the patient”" in said
    for line in ("Note who reviewed the result, and when", "File the review on the result",
                 "Ask a nurse to call the patient"):
        assert f"<b>{line}</b>: " in said, line
    assert block.count('<span class="ra-word">done</span>') == 3
    assert "did not go through" not in said and "waiting on" not in said
    for gone in ("now (critical result)", "Tell the patient", "Ask for a visit", "Page the physicians"):
        assert gone not in said, gone  # skipped by its own when, or on an edge not taken
    assert f'href="{addr(hub, fu["record"])}"' in block  # the Task, linked to its own page
    assert "1 record started" in said
    # the Task waits for a nurse: theirs to do, nothing of this move is going on, so no notice and no Refresh
    assert "data-live" not in block and "Refresh" not in block and "still going on" not in block
    assert "<details class=\"ra-fold\" open>" in block  # the record's own move, just made: open
    assert not re.search(r'href="/runs/', block)
    hub.db.runs.update({"_id": fu["id"]}, {"$set": {"status": "completed"}})  # the call made and the Task done
    block = _block(call(server, "GET", f"/records/{ref}", tok)[1])
    assert "data-live" not in block and "Refresh" not in block
    # the Task's own state is shown beside it, so its finished run says nothing more ("Done" after "To call" would
    # contradict the state)
    assert ">Done<" not in block and "To call" in block and "Ask a nurse to call the patient" in html.unescape(block)


def test_a_record_started_by_a_move_names_that_move_and_is_listed_on_the_record_that_made_it(hub, server):
    """``workflow.start`` spawns are family: the lab result lists the follow-up Task under "Started from this…"
    (beside ``record.child`` sub-records), and the Task says "Started by “Call the patient” on <the result>", the
    result linked. Neither page links work about a record to a run's own page."""
    from test_web import addr
    ref, run = _called_back(hub)
    fu = follow_up_run(hub, run)
    tok = token(hub, "noor")
    lab = call(server, "GET", f"/records/{ref}", tok)[1]
    kids = lab.split('class="children started-from"', 1)[1].split("</section>", 1)[0]
    assert f'href="{addr(hub, fu["record"])}"' in kids
    code, task = call(server, "GET", f"/records/{fu['record']}", tok)
    assert code == 200
    by = html.unescape(task.split('class="wp-parent wp-started-by"', 1)[1].split("</p>", 1)[0])
    assert "Started by" in by and "“Call the patient”" in by and f'href="{addr(hub, ref)}"' in by
    for page in (lab, task, call(server, "GET", f"/records/{ref}/activity", tok)[1]):
        assert not re.search(r'href="/runs/run-', page)


def test_a_move_that_ran_nothing_shows_no_block(hub, server):
    """A result still in its sort has moved only by the lab's filing, which ran nothing on its edges: no block, and
    the work section is as it was."""
    from tests.test_clinic_records import LAB, _pat
    run = hub.engine.start(M(hub, "lab-feed"), "clinic-lab-result-review", record=_pat(hub),
                           inputs={**LAB, "value": "131", "flag": "abnormal"})
    ref = hub.engine.run(run["id"])["record"]
    page = call(server, "GET", f"/records/{ref}", token(hub, "dr-amara"))[1]
    assert 'class="rw-activity"' not in page


def test_open_work_s_own_address_goes_to_its_record_s_page_and_work_that_is_over_keeps_its_own(hub, server):
    from test_web import opener
    import urllib.error
    import urllib.request

    def get(path, who):
        req = urllib.request.Request(server + path, headers={"Authorization": f"Bearer {token(hub, who)}"})
        try:
            with opener.open(req) as r:
                return r.status, ""
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get("Location", "")

    run = hub.engine.start(M(hub, "jo"), "clinic-appointment-request", record=_ellen(hub),
                           inputs={"reason": "a form for my employer", "kind": "forms", "urgency": "routine"})
    run = hub.engine.run(run["id"])
    iid = item_for(hub, run, "propose")
    # the step, who has it and what it asks are on the record's page: one place for the work, not two
    assert get(f"/items/{iid}", "jo") == (303, addr(hub, run["record"]) + "#work")
    assert get(f"/items/{iid}/answer", "jo")[0] == 200  # what the step asks for still opens by the item
    hub.engine.cancel(M(hub, "jo"), run["id"], "asked for by mistake")
    assert get(f"/items/{iid}", "jo")[0] == 200  # over: what was done with it is told on its own page


def test_a_final_record_offers_reverse_it_and_the_form_holds_a_copy(hub, server):
    """A final record's page says nothing changes it and offers "Reverse it" (for a type with ``reverses``): the new
    record's form holds the record's values and the reference, never its state."""
    from test_rules import POSTING, _posted, _type
    _type(hub, POSTING, "Posting")
    ref = _posted(hub, M(hub, "dr-amara"), memo="Consulting fees")
    amara = token(hub, "dr-amara")
    page = call(server, "GET", f"/records/{ref}", amara)[1]
    assert "is <b>Posted</b> is final: nothing changes it." in page
    link = f'/records/Posting/new?reversal_of={urllib.parse.quote(ref, safe="")}'
    assert html.escape(link) in page
    form = call(server, "GET", link, amara)[1]
    assert 'value="Consulting fees"' in form and 'value="120"' in form and html.escape(ref) in form


def test_reverse_it_leaves_out_a_unique_keys_optional_fields(hub, server):
    """A copy that reverses a record would repeat its unique key, and be refused as it: a key's fields that are not
    required (a key from elsewhere, say) are left empty in the copy; the rest are copied."""
    from test_rules import POSTING, _posted, _type
    src = POSTING.replace('reverses = "reversal_of"\n', 'reverses = "reversal_of"\nunique = [["memo", "theirs"]]\n')
    src += '[[field]]\nname = "theirs"\ntype = "string"\n'
    _type(hub, src.replace('name = "memo"\ntype = "string"', 'name = "memo"\ntype = "string"\nrequired = true'),
          "Posting")
    ref = _posted(hub, M(hub, "dr-amara"), memo="Consulting fees", theirs="gl-0001")
    amara = token(hub, "dr-amara")
    form = call(server, "GET", f'/records/Posting/new?reversal_of={urllib.parse.quote(ref, safe="")}', amara)[1]
    assert 'value="Consulting fees"' in form and 'value="120"' in form and "gl-0001" not in form


def test_a_pin_behind_its_record_offers_use_version_m(hub, server):
    """A pinned reference shows the version it keeps; once its record has changed, the version now and a button that
    moves the pin on."""
    from test_rules import _packet
    amara_m, chit, ref = _packet(hub)
    amara = token(hub, "dr-amara")
    assert "version 1</span>" in call(server, "GET", f"/records/{ref}", amara)[1]
    hub.update_record(amara_m, chit, {"amount": 11})
    page = call(server, "GET", f"/records/{ref}", amara)[1]
    assert "version 1 (now 2)" in page and "Use version 2</button>" in page
    code, _ = call(server, "POST", f"/records/{ref}/repin", amara, form={"field": "counted", "target": chit})
    assert code == 303 and hub.read_record(amara_m, ref)["counted"][0]["version"] == 2


def test_a_pin_names_its_record_s_own_version_number(hub, server):
    """A pin to a record whose type numbers its versions (``version``: a document's revision) says that number as
    the pin keeps it, "edition 3", not the hub's count of the record's writes; behind, the number now and "Use
    edition 4", or, where the number is the same, "(changed since)" and "Use it as it is now"."""
    from test_rules import CHIT, FILE, _type
    _type(hub, CHIT.replace('key = "CHT"\n', 'key = "CHT"\nversion = "edition"\n')
          + '[[field]]\nname = "edition"\ntype = "number"\n', "Chit")
    _type(hub, FILE.replace('covers = ["Entry"]\n', ''), "Packet")
    amara_m = M(hub, "dr-amara")
    chit = f"Chit/{hub.create_record(amara_m, 'Chit', {'amount': 10, 'edition': 3})['id']}"
    hub.update_record(amara_m, chit, {"amount": 11})  # the hub's count is 2
    ref = f"Packet/{hub.create_record(amara_m, 'Packet', {'title': '2025', 'counted': [chit]})['id']}"
    amara = token(hub, "dr-amara")
    page = call(server, "GET", f"/records/{ref}", amara)[1]
    assert "edition 3</span>" in page and "version 2" not in page
    hub.update_record(amara_m, chit, {"amount": 12})
    page = call(server, "GET", f"/records/{ref}", amara)[1]
    assert "edition 3 (changed since)</span>" in page and "Use it as it is now</button>" in page
    hub.update_record(amara_m, chit, {"edition": 4})
    page = call(server, "GET", f"/records/{ref}", amara)[1]
    assert "edition 3 (now 4)</span>" in page and "Use edition 4</button>" in page


def _posted_to(server, path, tok, form):  # noqa: F811
    """Where a form posted to ``path`` sends the browser back to."""
    import urllib.error
    import urllib.request
    from test_web import opener
    req = urllib.request.Request(server + path, data=urllib.parse.urlencode(form).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {tok}",
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        opener.open(req)
    except urllib.error.HTTPError as exc:
        assert exc.code == 303, exc.read().decode()
        return exc.headers["Location"]
    raise AssertionError("a comment's form goes back to a page")


def test_every_record_page_has_its_comments_and_a_comment_comes_back_to_that_page(hub, server):
    """Any record's page, not only a page of text, has its comments: a plain record's, a part's under its owner and
    a subject's own page. Anyone who reads it comments there, mentioning a person or an agent, and comes back to the
    page they were on, at the thread."""
    from tests.test_clinic_records import LAB, _pat
    tok = token(hub, "dr-amara")
    job = _job(hub)
    url = f"/records/{job}"
    page = call(server, "GET", url, tok)[1]
    assert 'class="page-comments record-comments"' in page and f'action="{url}/comments"' in page
    assert f'data-at="{job}"' in page  # the @ picker, for this record
    back = _posted_to(server, f"{url}/comments", tok, {"body": "Parts are on order, @dr-amara."})
    c = hub.db.live_comments.find_one({"ref": job})
    assert back == f"{url}#{c['id']}" and c["mentions"] == ["dr-amara"]
    page = call(server, "GET", url, tok)[1]
    assert f'id="{c["id"]}"' in page and "Parts are on order" in page
    assert _posted_to(server, f"{url}/comments/{c['id']}/reply", tok, {"body": "Thanks."}) == f"{url}#{c['id']}"
    # a part: read under its owner, and back there
    run = hub.engine.start(M(hub, "lab-feed"), "clinic-lab-result-review", record=_pat(hub),
                           inputs={**LAB, "value": "131", "flag": "abnormal"})
    lab = hub.engine.run(run["id"])["record"]
    pid = hub.owner_of(hub.records.read(*lab.split("/", 1))).split("/", 1)[1]
    nested = f"/patients/{pid}/lab-results/{lab.split('/', 1)[1]}"
    assert 'class="page-comments record-comments"' in call(server, "GET", nested, tok)[1]
    back = _posted_to(server, f"/records/{lab}/comments", tok, {"body": "Repeat in a week."})
    assert back.split("#", 1)[0] == nested
    # a subject's own page
    pref = f"Patient/{pid}"
    assert 'class="page-comments record-comments"' in call(server, "GET", f"/patients/{pid}", tok)[1]
    back = _posted_to(server, f"/records/{pref}/comments", tok, {"body": "Prefers mornings."})
    assert back.split("#", 1)[0] == f"/patients/{pid}"
    assert "Prefers mornings." in call(server, "GET", f"/patients/{pid}", tok)[1]


def test_a_view_of_one_patient_is_a_tab_on_their_file_and_its_own_page_asks_which(hub, server):
    from test_view_numbers import BOOKS_OF, _books
    p1, p2, cash, sales = _books(hub)
    p = hub.propose("view", M(hub, "rana"), BOOKS_OF)
    hub.approve(M(hub, "dr-amara"), "view", "patient-books", p["version"])
    amara, pid = token(hub, "dr-amara"), p2.split("/")[1]
    page = call(server, "GET", f"/patients/{pid}", amara)[1]
    assert 'href="?view=patient-books"' in page and ">Books</a>" in page  # a tab on the file
    assert 'href="/views/patient-books"' not in page  # and in no sidebar
    q = urllib.parse.urlencode({"view": "patient-books", "from": "2026-02-01", "through": "2026-02-28"})
    code, page = call(server, "GET", f"/patients/{pid}?{q}", amara)
    assert code == 200 and 'name="from" value="2026-02-01"' in page and 'name="through" value="2026-02-28"' in page
    assert 'name="view" value="patient-books"' in page and 'name="of"' not in page  # the period, kept on the file
    assert "1.50" in page and "2.50" in page and "10.00" not in page  # p2's February; p1's January is not theirs
    code, page = call(server, "GET", f"/patients/{pid}?view=patient-books&from=2026-03-01&through=2026-02-01", amara)
    assert code == 200 and "a period runs from a day to one on or after it" in html.unescape(page)
    # on its own page it asks which patient, and shows the one chosen
    code, page = call(server, "GET", "/views/patient-books", amara)
    assert code == 200 and '<select name="of"' in page and "Choose a patient to see it." in page
    q = urllib.parse.urlencode({"of": p1, "from": "2026-01-01", "through": "2026-01-31"})
    code, page = call(server, "GET", f"/views/patient-books?{q}", amara)
    assert code == 200 and f'<option value="{p1}" selected' in page and "10.00" in page
    code, page = call(server, "GET", f"/views/patient-books?of={cash}", amara)
    assert code == 200 and "this view is of one patient, and" in html.unescape(page)


# ------------------------------------------------------------------------------------------- refusals and pickers
@pytest.fixture
def company_web(company):
    """The device maker's hub (tests/device_maker.py's ``company``), served."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(company, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield company, f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def _options(page: str, name: str) -> list[str]:
    """The values a select offers (its empty "Choose…" left out)."""
    select = page.split(f'<select name="{name}"', 1)[1].split("</select>", 1)[0]
    return [v for v in re.findall(r'<option value="([^"]*)"', select) if v]


def test_a_refused_move_says_each_of_its_reasons_not_only_that_the_record_has_problems(company_web):
    hub, web = company_web
    ref = _first(hub, "Audit", status="planned")
    paul = token(hub, "paul")  # its lead auditor, who holds its preparation
    code, page = call(web, "POST", f"/records/{ref}/move", paul,
                      form={"to": "in-progress", "lead_auditor": "kayla", "auditee": "kayla", "_screen": "1"})
    alert = html.unescape(page.split('role="alert"', 1)[1].split("</div>", 1)[0])
    assert code == 422 and "the lead auditor is not the auditee: auditors do not audit their own work" in alert
    assert '<ul class="problems">' in alert and hub.records.read(*ref.split("/"))["status"] == "planned"


def test_a_member_picker_offers_people_and_a_field_that_allows_agents_offers_them_too(company_web, firm):
    hub, web = company_web
    people = {m["id"] for m in hub.members("person")}
    ref = _first(hub, "Audit", status="planned")
    screen = call(web, "GET", f"/records/{ref}/move?to=in-progress", token(hub, "paul"))[1]  # its lead auditor
    offered = _options(screen, "lead_auditor")
    assert "omar" in offered and set(offered) <= people and "complaint-agent" not in offered
    # a list of members (a management review's attendees, as chips or a list to pick several in): people too
    mr = _first(hub, "ManagementReview")
    screen = call(web, "GET", f"/records/{mr}/move?to=held", token(hub, "omar"))[1]
    attendees = ([v for v in re.findall(r'name="attendees" value="([^"]*)"', screen) if v]
                 or _options(screen, "attendees"))
    assert "ruth" in attendees and set(attendees) <= people and "complaint-agent" not in attendees
    # a module's member field on another practice's hub: the enquiry's owner is a person
    from test_crm import drafter
    drafter(firm)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        page = call(f"http://127.0.0.1:{httpd.server_port}", "GET", "/records/Enquiry/new", token(firm, "lee"))[1]
    finally:
        httpd.shutdown()
    owners = _options(page, "owner")
    assert owners == ["lee"], "a person, and only one holding the field's role (a relationship manager)"
    assert "kim" in {m["id"] for m in firm.members("person")} and "rel-agent" not in owners


def test_a_move_that_asks_for_a_table_opens_a_wide_dialog_and_its_words_get_the_room(company_web):
    """A table field's grid asks the dialog it opens in for room (``data-wide``, as a broad map does), so a move
    whose screen holds one (a management review's "Record as held": its inputs and outputs) is not squeezed into the
    form's 720 pixels; a move that asks no table keeps the narrow dialog. In the grid a choice or a date is as wide as
    what it shows, and the room left goes to the cells words are typed in."""
    hub, web = company_web
    omar = token(hub, "omar")
    screen = call(web, "GET", f"/records/{_first(hub, 'ManagementReview')}/move?to=held", omar)[1]
    grids = re.findall(r'<fieldset class="grid"[^>]*>', screen)
    assert len(grids) == 2 and all(" data-wide" in g for g in grids), grids  # inputs reviewed, outputs and decisions
    screen = call(web, "GET", f"/records/{_first(hub, 'Audit', status='planned')}/move?to=in-progress", omar)[1]
    assert "data-wide" not in screen
    js, css = (call(web, "GET", f"/static/app.{x}", omar)[1] for x in ("js", "css"))
    assert 'dlg.classList.toggle("wide", !!body.querySelector("[data-wide]"))' in js
    assert "dialog.form-modal.wide{width:min(1120px," in css
    assert "fieldset.grid td:has(>select,>input[type=date],>input[type=datetime-local]){width:1px}" in css


def test_a_work_list_names_the_work_and_the_record_it_is_on(company_web):
    """A view's table of work that names no columns shows each row's work (the step it is at), the record it is on
    (its key and title) and who holds it: not the workflow's name, which every row of it shares."""
    hub, web = company_web
    page = html.unescape(call(web, "GET", "/views/qms-audits", token(hub, "omar"))[1])
    table = page.split("Audit work open", 1)[1].split("</table>", 1)[0]
    assert "<th scope='col'>Work</th><th scope='col'>Record</th><th scope='col'>Held by</th>" in table
    work = [hub.engine.item(r["id"]) for r in hub.db.items.find({"status": {"$in": ["open", "claimed"]},
                                                                  "kind": {"$ne": "notice"}}, fields=["id"])]
    work = [it for it in work if hub.engine.run(it["run_id"])["workflow_id"] == "qms-audit"]
    assert work
    for it in work:
        ref = hub.engine.run(it["run_id"])["record"]
        named = f"{hub.key_of(ref)} {hub.short_title(hub.records.read(*ref.split('/')))}"
        assert f'href="/items/{it["id"]}">{it["step_title"]}</a></td><td>{named}</td>' in table


def test_a_record_page_says_each_place_its_workflow_moves_it_once_and_names_records_kept_as_text_in_words(
        company_web):
    """Where its workflow moves it is each state once, though two of its edges lead there; a decision on a record
    whose lifecycle has no state in use says nothing of versions in use; a record a field keeps as text (what posted
    a stock move) is named by its key and title, not ``Type/id``."""
    hub, web = company_web
    eco = _first(hub, "ChangeOrder", status="review")
    page = html.unescape(call(web, "GET", f"/records/{eco}", token(hub, "ruth"))[1])
    assert "Its workflow moves it to Approved, Rejected." in page
    assert "<h2>Decide</h2>" in page and "in use before" not in page and "all of it is new" not in page
    dp = _first(hub, "DesignProject", status="inputs")
    page = html.unescape(call(web, "GET", f"/records/{dp}", token(hub, "june"))[1])
    assert "Its workflow moves it to Design inputs review." in page
    assert page.count("Can't define the design inputs: every requirement") == 1  # the step's dialog says it so
    held = _first(hub, "StockMove", kind="hold")
    rec = hub.records.read(*held.split("/"))
    page = html.unescape(call(web, "GET", f"/records/{held}", token(hub, "kayla"))[1])
    for label, field in (("Posted under", "policy"), ("Posted for", "authority")):
        ref = rec[field]
        row = page.split(f"<th>{label}</th>", 1)[1].split("</td>", 1)[0]
        named = f"{hub.key_of(ref)} {hub.short_title(hub.records.read(*ref.split('/')))}"
        assert re.sub(r"<[^>]+>", "", row) == named and f'href="/records/{ref}"' in row, row


def test_the_move_screen_offers_the_work_it_sets_going_only_to_whom_it_would_let_take_it(company_web):
    hub, web = company_web
    ref = _first(hub, "Verification", status="planned")
    june = token(hub, "june")
    screen = html.unescape(call(web, "GET", f"/records/{ref}/move?to=executed", june)[1])
    (name,) = [n for n in re.findall(r'<select name="(assign:[^"]+)"', screen)]
    assert _options(screen, name) == ["paul"]
    assert "Not June Pyke: whoever did 'Run the verification and record the result' does not also do this" in screen
    code, page = call(web, "POST", f"/records/{ref}/move", june,
                      form={"to": "executed", "result": "pass", "findings": "All five within 2 g", name: "june",
                            "_screen": "1"})
    assert code == 422 and "may not go to June Pyke" in html.unescape(page)
    assert hub.records.read(*ref.split("/"))["status"] == "planned"


def test_a_board_offers_a_card_only_the_moves_its_record_page_offers_this_member(company_web):
    hub, web = company_web
    ref = _first(hub, "Document", status="approved")
    for who in ("kayla", "ken"):
        tok = token(hub, who)
        board = _moves(call(web, "GET", "/views/dms-documents", tok)[1], ref)
        options = hub.move_options(hub.member(who), hub.record_type("Document"), ref, hub.records.read(*ref.split("/")))
        assert set(board) == {o["t"]["to"] for o in options if not o["why"] and o["t"]["by"] != "workflow"}, who
        assert "in-review" not in board  # its workflow's: no one's to make from a board
    assert set(_moves(call(web, "GET", "/views/dms-documents", token(hub, "kayla"))[1], ref)) == {"draft", "retiring"}
    assert _moves(call(web, "GET", "/views/dms-documents", token(hub, "ken"))[1], ref) == {}  # no document role
    # what it offers is made: kayla revises it from the board
    ver = str(hub.records.read(*ref.split("/"))["meta"]["versionId"])
    code, _ = call(web, "POST", f"/records/{ref}/move", token(hub, "kayla"),
                   form={"to": "draft", "_version": ver, "_back": "/views/dms-documents", "_ask": "1"})
    assert code == 303 and hub.records.read(*ref.split("/"))["status"] == "draft"


def test_an_agent_s_refused_answer_from_a_remote_runner_is_in_the_record_s_history(company_web):
    from test_rules import _triage_refused_once
    hub, web = company_web
    ref, gw, item = _triage_refused_once(hub)
    agent = hub.member("complaint-agent")
    AgentRunner(HttpClient(web, token(hub, "complaint-agent")), gw, quiet).handle(agent, hub.engine.item(item["id"]))
    assert hub.engine.run(item["run_id"])["steps"]["read"]["state"] == "done"
    (ev,) = hub.db.events.find({"action": "item.answer_refused", "subject": f"item:{item['id']}"})
    assert ev["actor"] == "complaint-agent" and ev["data"]["attempt"] == 1
    page = call(web, "GET", f"/records/{ref}?tab=history", token(hub, "kayla"))[1]
    journey = html.unescape(page.split('<section id="journey"', 1)[1].split("</section>", 1)[0])
    said = journey.split('class="jr-refused', 1)[1].split("</span>", 1)[0]
    assert "Nova refused Complaint agent’s first answer" in said
    assert "the complaint says someone was hurt: harm is not none" in said


# ------------------------------------------------------------------------------------------- a record read in words
def test_a_record_reads_in_words_who_wrote_each_line_its_text_as_written_and_its_title_with_its_dates_whole(
        company_web):
    """What a record holds reads as a person writes it: who did a step by name ("Kayla Doucet: ..."), text of several
    lines in the page's own type with its breaks kept (never a code box), a text not led again by the label beside
    it, a title whose date is never broken across lines, and a record it points at named by the field that holds it.
    A linked record's state is said once in its row, and where its workflow moves a record is said once a state."""
    hub, web = company_web
    omar = token(hub, "omar")
    capa = call(web, "GET", f"/records/{_first(hub, 'CAPA')}", omar)[1]
    assert "Kayla Doucet: Revise SOP-110" in html.unescape(capa)
    cut = _first(hub, "Complaint", status="investigation")
    was = hub.records.read(*cut.split("/"))
    told = hub.create_record(hub.member("omar"), "Complaint", {
        **{k: was[k] for k in ("summary", "device", "received", "source") if k in was},
        "description": "The mouthpiece cracked.\nIt was in its case.\n\nNo other lot."})
    page = call(web, "GET", f"/records/Complaint/{told['id']}", omar)[1]
    assert "<pre" not in page  # text of several lines: a paragraph each, its line breaks kept
    assert '<div class="paras"><p>The mouthpiece cracked.<br>It was in its case.</p><p>No other lot.</p></div>' in page
    page = call(web, "GET", f"/records/{cut}", omar)[1]
    parts = page.split('<table class="parts">', 1)[1].split("</table>", 1)[0]
    for row in parts.split('<tr><td class="t">')[1:]:
        cells = row.split("</details>", 1)[-1]  # (what the row's peek says is the record's own words)
        assert cells.lower().count("review") == 1, cells  # its state, not its flag besides
    links = html.unescape(call(web, "GET", f"/records/{cut}?tab=links", omar)[1])
    assert "FDA report" in links and "fda_report" not in links
    aer = _first(hub, "AdverseEventReport", kind="fda-30")
    page = call(web, "GET", f"/records/{aer}", omar)[1]
    h1 = page.split("<h1", 1)[1].split("</h1>", 1)[0]
    assert re.search(r'due <span class="nobr">\d{4}-\d{2}-\d{2}</span>$', h1), h1
    said = html.unescape(page)
    assert "The reporter's contact" in said and "Not yet known: the reporter" not in said
    dp = call(web, "GET", f"/records/{_first(hub, 'DesignProject')}", omar)[1]
    auto = dp.split("Its workflow moves it to", 1)[1].split("</span>", 1)[0]
    assert auto == " Design inputs review."


def test_who_viewed_a_record_says_how_in_words_never_an_id(company_web):
    """A policy owner reads who opened a record and how: in a piece of work by its title (a link), from a record by
    its title, never the item's, run's or record's id."""
    hub, web = company_web
    capa = _first(hub, "CAPA")
    (item,) = [i for r in hub.db.runs.find({"record": capa, "status": "running"})
               for i in hub.db.items.find({"run_id": r["id"], "status": {"$in": ["open", "claimed"]}})]
    audit = _first(hub, "Audit", status="closed")
    hub.note_view(hub.member("kayla"), capa, how=f"work item {item['id']}")
    hub.note_view(hub.member("paul"), capa, how=f"linked to {audit}")
    page = call(web, "GET", f"/records/{capa}?tab=history", token(hub, "omar"))[1]
    viewed = page.split("<h3>Who viewed it</h3>", 1)[1].split("</table>", 1)[0]
    assert f'In the work item <a href="/items/{item["id"]}">{html.escape(item["title"])}</a>' in viewed
    assert "Linked from <a href=" in viewed and f"linked to {audit}" not in viewed
    assert "work item item-" not in viewed


def test_a_review_approved_tells_its_preparation_done_and_its_signature_with_its_comment(company_web):
    """The management review prepared, held and approved: its history tells the preparation done by the move that
    asked for it (never "stopped"), nothing of a change that changed nothing, and its signatures say the approver's
    comment and, in words, that the signature covers the version shown. A signature from before an edit says so in
    words (never a shouted tag), with the version it does not cover."""
    hub, web = company_web
    omar, ruth = hub.member("omar"), hub.member("ruth")
    mr = _first(hub, "ManagementReview", status="preparing")
    laid_out = hub.records.read(*mr.split("/")).get("inputs") or []  # a row for each input the practice names
    inputs = [{**row, "summary": row.get("summary") or f"Reviewed: nothing new on {row['topic']}."} for row in laid_out]
    inputs = [r for r in inputs if r["topic"] != "complaints"] + [{"topic": "complaints",
                                                                   "summary": "Two received; one reportable."}]
    hub.update_record(omar, mr, {
        "inputs": inputs,
        "outputs": [{"decision": "Revise SOP-110", "kind": "improvement", "owner": "omar",
                     "due": "2027-01-31"}]})
    hub.move_record(omar, mr, "held", {"held_on": hub.engine.now().date().isoformat()})
    (run,) = hub.db.runs.find({"record": mr, "status": "running"})
    gate = item_for(hub, run, "approve")
    hub.engine.claim(ruth, gate)
    hub.engine.decide(ruth, gate, "approve", "Approved as written; Omar owns the SOP-110 revision.")
    assert hub.records.read(*mr.split("/"))["status"] == "approved"
    prepare = hub.workflow("qms-management-review")[0].step("prepare").title
    lines = [ln for st in hub.record_journey(ruth, mr)["stages"] for ln in st["lines"]
             if ln["kind"] == "work" and ln["title"] == prepare]
    assert lines and all(ln["status"] == "done" for ln in lines), lines
    history = html.unescape(call(web, "GET", f"/records/{mr}?tab=history", token(hub, "ruth"))[1])
    assert "its work was stopped" not in history and "No longer returned" not in history
    assert "Nothing you can see changed" not in history
    sigs = html.unescape(call(web, "GET", f"/records/{mr}?tab=signatures", token(hub, "ruth"))[1])
    row = sigs.split("I approve the outputs of this management review", 1)[1].split("</tr>", 1)[0]
    assert "This version" in row and "Approved as written; Omar owns the SOP-110 revision." in row
    word = App(hub, dev=False).outcome_word(hub.workflow("qms-management-review")[0].step("approve"), "approve")
    assert f"decided <b>{word}</b>" in row and 'class="loz"' not in row  # the decision in its own words, no tag
    # a requirement approved, then verified: the verification its workflow traces on it (linked, its result) is the
    # workflow's note, not what was approved, so the approval is still on this version
    req = _first(hub, "Requirement", title="Weighs under 120 g")
    sigs = html.unescape(call(web, "GET", f"/records/{req}?tab=signatures", token(hub, "omar"))[1])
    from nova.schema import ref_of
    rec = hub.records.read(*req.split("/"))
    assert rec["status"] == "approved" and ref_of(rec["verification"]) and rec["verification_result"]
    assert [s["current"] for s in hub.signatures(hub.member("omar"), req)] == [True]
    row = sigs.split("I approve this requirement", 1)[1].split("</tr>", 1)[0]
    assert "This version" in row and "Signed version" not in row and "Verification result" not in row
    assert "1 on this version</p>" in sigs and "on earlier ones" not in sigs
    assert "Clear, verifiable, and traced to the need." in row and "earlier version</span>" not in sigs


def test_the_track_says_an_event_in_words_its_states_its_fields_and_the_step_it_is_on_named_once(company_web):
    """The track a policy owner audits says each event as a reader would: a move between states by their names, the
    fields changed by their labels, the step an event is on by its title (once, not again among its words) and an
    automation by its step, not its action's id."""
    hub, web = company_web
    audit = _first(hub, "Audit", status="planned")
    rt = hub.record_type("Audit")
    # started by its lead auditor, who holds its preparation, handing the lead on
    hub.move_record(hub.member("paul"), audit, "in-progress", {"lead_auditor": "omar", "auditee": "kayla"})
    track = call(web, "GET", "/track", token(hub, "omar"))[1]

    def row(action, **match):
        (ev,) = hub.db.events.find({"action": action, **match}, sort=[("seq", -1)], limit=1)
        tr = track.split(f'<a href="/track/{ev["seq"]}">', 1)[1].split("</tr>", 1)[0]
        return ev, html.unescape(tr.split("<details>", 1)[0])  # (its raw data, folded under Details, left out)

    _, moved = row("record.transitioned", subject=audit)
    assert f"{rt.state_label('planned')}" in moved and f"{rt.state_label('in-progress')}" in moved
    assert "in-progress" not in moved
    _, changed = row("record.updated", subject=audit)
    assert "Lead auditor" in changed and "lead_auditor" not in changed
    ev, done = row("step.done", run_id={"$in": [r["id"] for r in hub.db.runs.find({"record": audit})]})
    step = hub.engine.run(ev["run_id"])  # the step the move did, named by its title in the "on" column only
    title = hub.workflow(step["workflow_id"])[0].step(ev["data"]["step"]).title
    assert done.count(title) == 1 and f"step:{ev['data']['step']}" not in done
    # a condition is said in words, never as written: the record and each record it waits on by their types and
    # states, a list by its field's label, a decision by the step's title and the edge's own words
    def said(tr):  # the words a reader reads
        return " ".join(re.sub(r"<[^>]+>", " ", tr).split())

    ev, waiting = row("step.waiting", **{"data.until": {"$regex": "each_record"}, "data.for_each": "{{record.documents}}"})
    waiting = said(waiting)
    doc, over = hub.record_type("Document"), hub.record_type(hub.engine.run(ev["run_id"])["record"].split("/")[0])
    assert (f"Until: each {doc.label.lower()} is {doc.state_label('approved')} or {doc.state_label('obsolete')}"
            in waiting and "each_record" not in waiting and "{{" not in waiting)
    assert f"For each: {over.field('documents')['label']}" in waiting
    ev, skipped = row("step.skipped", **{"data.when": {"$regex": r"\.outcome == "}})
    skipped = said(skipped)
    wf = hub.workflow(hub.engine.run(ev["run_id"])["workflow_id"])[0]
    decide, outcome = re.fullmatch(r"(\S+)\.outcome == '([^']+)'", ev["data"]["when"]).groups()
    words = App(hub, dev=False).outcome_word(wf.step(decide), outcome)
    assert f"When: the decision on {wf.step(decide).title} is {words}" in skipped and ".outcome" not in skipped


def test_a_value_naming_a_member_says_their_name_and_text_keeps_its_lines_and_its_dates_whole(company_web):
    """Who a notice or an event is about, by or for is said by name (never the member's id); a text of several lines
    keeps them in the page's own type; a text its own label leads loses that label beside it; a date in a title is
    never broken across lines."""
    from nova import schema
    from nova.web.records_pages import keep_dates, lines_html
    hub, _ = company_web
    app = App(hub, dev=False)
    said = html.unescape(app._values({"about": "complaint-agent", "by": "kayla", "summary": "kayla"}, hub.member("omar")))
    assert hub.member("complaint-agent")["name"] in said and hub.member("kayla")["name"] in said
    text = re.sub(r"<[^>]+>", " ", said)  # (the words read, not a link's address)
    assert "complaint-agent" not in text and "<td>kayla</td>" in said  # (a summary that says "kayla" is its words)
    assert lines_html("First line\nsecond <line>") == '<div class="lines">First line\nsecond &lt;line&gt;</div>'
    assert lines_html("one line") == "one line"
    assert schema.unlabelled("Not yet known: the reporter's contact.", "Not yet known") == "The reporter's contact."
    assert schema.unlabelled("Known: the lot.", "Not yet known") == "Known: the lot."
    assert schema.unlabelled("Not yet known", "Not yet known") == "Not yet known"
    assert keep_dates("Report <FDA>, due 2026-12-26") == 'Report &lt;FDA&gt;, due <span class="nobr">2026-12-26</span>'


GAUGE = ('id = "Gauge"\ndata_class = "clinic-clinical"\nflag = "{flag}"\n[[field]]\nname = "level"\ntype = "choice"\n'
         'choices = ["normal", "high", "odd"]\n{tones}[[field]]\nname = "note"\n{note}')


def test_a_list_draws_a_flag_in_its_tone_and_a_good_value_never_as_an_alarm(company_web):
    """A type's flag beside each of its records in a list reads as beside the record's own title: a choice its field
    gives a tone (``tones``) in it, any other in the tone of its word (a lot available is done, one held wants
    attention), so a test passed, a lot available or an instrument found in tolerance is never drawn as an alarm. A
    result's own words keep the flag (high is critical, normal is quiet), and so does free text written there. A tone
    that is not one, for a value that is not one of the choices or on a field with none is refused."""
    from nova import schema
    from nova.workflows import DefinitionError
    from device_maker import _one, _ref, _today
    hub, web = company_web
    omar, ken = token(hub, "omar"), hub.member("ken")

    def flags(ref):
        """Each listed record's title on ``ref``'s page, with the lozenges and flags its row draws."""
        page = call(web, "GET", f"/records/{ref}", omar)[1]
        assert "flag-abnormal" not in page, ref
        return {html.unescape(re.sub(r"<[^>]+>", "", title)):
                re.findall(r'<span class="(loz [a-z]+|flag flag-[a-z]+)">([^<]*)</span>', row)
                for title, row in re.findall(r'<tr><td class="t">(?:<span class="key">[^<]*</span> )?<a href="[^"]*">(.*?)</a>(.*?)</tr>', page, re.S)}

    lots = flags(_one(hub, "Part", code="SL-120"))  # its lots, by their status (a choice the hub knows the word of)
    assert (lots["SL-120 lot BM-2410"], lots["SL-120 lot BM-2411"], lots["SL-120 lot BM-2409"]) == (
        [("loz success", "Available")], [("loz inprogress", "Inspection")], [("loz moved", "Quarantined")])
    passed = flags(_one(hub, "StockItem", lot="BM-2410"))  # its tests, by their result: its state, then its flag
    assert passed["Wall thickness: pass"] == [("loz success", "Recorded"), ("loz success", "Pass")]
    lot = _one(hub, "StockItem", lot="BM-2411")
    hub.create_record(ken, "TestResult", {"lot": lot, "template": _one(hub, "TestTemplate", name="Wall thickness"),
                                          "value": "0.95", "tested_on": _today(hub).isoformat(),
                                          "instrument": _one(hub, "Equipment", asset_tag="FMI-EQ-003")})
    assert flags(lot)["Wall thickness: fail"] == [("loz success", "Recorded"), ("loz moved", "Fail")]
    flow, day = _one(hub, "Equipment", asset_tag="FMI-EQ-001"), _today(hub)
    found = {}
    for result, more in (("in-tolerance", {}), ("out-of-tolerance", {"impact": "Nothing it measured was out."})):
        rec = hub.create_record(ken, "Calibration", {"equipment": flow, "calibrated_on": day.isoformat(),
                                                     "result": result, "standard": "RS-3", **more,
                                                     "next_due": day.replace(year=day.year + 1).isoformat()})
        found[result] = _ref("Calibration", rec)
    calibrations = flags(flow)  # each named by its result's words (its labels), drawn in its result's tone
    assert [calibrations[f"Calibration of {day}: {said}"] for said in ("In tolerance", "Out of tolerance")] == [
        [("loz success", "In tolerance")], [("loz moved", "Out of tolerance")]]
    page = call(web, "GET", f"/records/{found['out-of-tolerance']}", omar)[1]
    status = page.split('class="rec-status"', 1)[1].split("</div>", 1)[0]
    assert '<span class="loz moved">Out of tolerance</span>' in status  # as beside its own title
    # a result's words keep the flag; free text written there is something to look at
    app = App(hub, dev=False)
    gauge, noted = (schema.parse(GAUGE.format(flag=f, tones="", note="")) for f in ("level", "note"))
    assert [app._flag_of(gauge, {"level": v}) for v in ("high", "normal", "odd")] == [
        '<span class="flag flag-critical">High</span>', '<span class="flag flag-normal">Normal</span>',
        '<span class="loz default">Odd</span>']
    assert app._flag_of(noted, {"note": "Over the risk line"}) == \
        '<span class="flag flag-abnormal">Over the risk line</span>'
    toned = schema.parse(GAUGE.format(flag="level", tones='tones = { high = "done" }\n', note=""))
    assert app._flag_of(toned, {"level": "high"}) == '<span class="loz success">High</span>'  # its own tone first
    for tones, note, said in (
            ('tones = { odd = "loud" }\n', "", "field level: tones: odd is 'loud', not one of waiting, active, "
                                                "attention, done, ended"),
            ('tones = { gone = "done" }\n', "", "field level: tones: 'gone' is not one of its choices"),
            ("", 'tones = { a = "done" }\n', "field note: tones say how its choices read; it has none")):
        with pytest.raises(DefinitionError) as exc:
            schema.parse(GAUGE.format(flag="level", tones=tones, note=note))
        assert said in exc.value.problems


def test_a_date_in_a_view_is_never_broken_across_lines(firm):
    """A view's dates and times are kept whole, in its tables, lists, trees and cards alike: a narrow first column
    once broke "Due now"'s follow-up date at its hyphen ("2026-11-" over "30")."""
    from nova import views as viewmod
    from test_crm import _follow_up, today
    lee, day = firm.member("lee"), today(firm)
    _follow_up(firm, {})  # a meeting at 08:00 today, to be followed up today
    app = App(firm, dev=False)
    req = {"me": lee, "query": {}, "path": "/views/crm-follow-ups"}
    page = app.page_view(req, "crm-follow-ups")
    table = page.split("Due now", 1)[1].split("</table>", 1)[0]
    assert re.search(rf'<td><a href="[^"]+"><span class="nobr">{day}</span></a></td>', table), table
    for kind, more in (("table", {}), ("list", {}), ("board", {"group_by": "kind"})):
        one, wrong = viewmod.widget({"kind": kind, "type": "Interaction", "columns": ["follow_up", "at"], **more}, 0)
        assert not wrong, wrong
        shown = app.view_widget(req, lee, viewmod.compute(firm, lee, viewmod.View(id="t", title="T", widgets=[one]))[0],
                                live=False)
        assert f'<span class="nobr">{day}</span>' in shown and f'<span class="nobr">{day} 08:00</span>' in shown, shown


HELPER_FLOW = """id = "job-check"
title = "Check the job"
record = "Job"
[trigger]
starters = ["clinic-physician"]
[start]
to = "checking"
[[state]]
id = "checking"
label = "Being checked"
tone = "waiting"
[[state.work]]
id = "look"
title = "Look the job over"
kind = "task"
role = "clinic-physician"
context = ["record:clinic-clinical"]
[[state.work.fields]]
name = "seen"
type = "boolean"
[[edge]]
id = "looked"
from = "checking"
to = "checked"
[[state]]
id = "checked"
label = "Checked"
tone = "done"
"""


def test_a_record_reads_its_own_status_while_work_about_it_shows_where_it_is_apart(hub, server):
    """The status lozenge is the record's own: what its type's workflow (the one the type names) says. Work about the
    record that is not that workflow (a check of it, a draft) never takes it: its stop shows as that work's name and
    where it is, beside the status, so a record reads Open while its check waits to be looked at."""
    _jobs(hub)
    rana, amara = M(hub, "rana"), M(hub, "dr-amara")
    hub.approve_workflow(amara, "job-check", hub.propose_workflow(rana, HELPER_FLOW, "helper")["version"])
    ref = "Job/" + hub.create_record(amara, "Job", {"title": "Fix the autoclave"})["id"]
    helper = hub.engine.start(amara, "job-check", record=ref)
    assert hub.engine.run(helper["id"])["at"] == "checking"  # a stop the record's own field has no value for
    tok = token(hub, "dr-amara")

    def head():
        page = call(server, "GET", f"/records/{ref}", tok)[1]
        status = page.split('class="rec-status"', 1)[1].split("</div>", 1)[0]
        return re.findall(r'<span class="loz [\w ]*">([^<]*)</span>', status), html.unescape(re.sub(r"<[^>]+>", " ", status))
    lozenges, said = head()
    assert lozenges == ["Open"]  # the record's own status, not "Being checked"
    assert "Check the job:" in said and "Being checked" in said  # the check, apart
    assert hub.records.read(*ref.split("/"))["status"] == "open"
    # the check done, nothing of it is left beside the status
    hub.engine.complete(amara, item_for(hub, hub.engine.run(helper["id"]), "look"), {"seen": True})
    assert hub.engine.run(helper["id"])["status"] == "completed"
    assert head()[0] == ["Open"] and "Check the job" not in head()[1]  # the check is over: nothing of it left
