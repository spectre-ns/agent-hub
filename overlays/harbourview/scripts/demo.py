"""Harbourview Family Medicine's demo: fictional patients and some work in progress, written for this practice's own
members (Jo at the front desk, Dr. Okafor, the lab feed...) so every inbox has something in it. It runs after the
modules' own demos. The clinic module's own code (actions, guards, stand-ins, summaries, the signing text of a
prescription) is the module's; this is one practice's."""

from __future__ import annotations

from datetime import datetime, timedelta


def _rx_signed(hub) -> str:
    """What a physician signs to issue a prescription written by hand: the clinic module's own text."""
    clinic = next(m for m in hub.pack.modules if m.id == "clinic")
    return clinic.module.RX_SIGNED


# ---------------------------------------------------------------------------------------------------------- demo
ICD9 = "http://hl7.org/fhir/sid/icd-9-cm"
CLINICAL_STATUS = "http://terminology.hl7.org/CodeSystem/condition-clinical"
ALLERGY_STATUS = "http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical"
INTERPRETATION = "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"


def _cc(code: str, system: str, text: str | None = None) -> dict:
    return {"coding": [{"system": system, "code": code}], "text": text or code}


def _patient_rec(given, family, born, gender, *, card=None, phone=None, street="", postal="", contact=None, gp=None):
    rec = {"name": [{"given": [given], "family": family}], "birthDate": born, "gender": gender,
           "address": [{"use": "home", "line": [street] if street else [], "city": "Halifax", "state": "NS",
                        "postalCode": postal, "country": "CA"}]}
    if card:
        rec["identifier"] = [{"system": "https://novascotia.ca/health-card", "value": card}]
    if phone:
        rec["telecom"] = [{"system": "phone", "value": phone}]
    if contact:
        name, rel, tel = contact
        rec["contact"] = [{"relationship": [{"text": rel}], "name": {"text": name},
                           "telecom": [{"system": "phone", "value": tel}]}]
    if gp:
        rec["generalPractitioner"] = [{"reference": f"Practitioner/{gp}"}]
    return rec


def _order(subj, text, dosage, qty, unit, repeats, days, authored, gp="dr-amara"):
    return {"status": "active", "intent": "order", "subject": subj, "authoredOn": authored,
            "medicationCodeableConcept": {"text": text},
            "dosageInstruction": [{"text": dosage}],
            "dispenseRequest": {"quantity": {"value": qty, "unit": unit}, "numberOfRepeatsAllowed": repeats,
                                "expectedSupplyDuration": {"value": days, "unit": "days"}},
            "requester": {"reference": f"Practitioner/{gp}"}}


def demo(hub):
    """Fictional patients and some work in progress, so every inbox has something in it."""
    jo, amara, portal, lab = (hub.member(m) for m in ("jo", "dr-amara", "portal", "lab-feed"))
    rx_signed = _rx_signed(hub)
    now = hub.engine.now().replace(second=0, microsecond=0)  # the practice's wall time, as its calendar keeps it
    today = now.date()

    def ago(days):
        return (today - timedelta(days=days)).isoformat()

    # A patient who asked that her mental-health care be kept from everyone but her own physician (a consent
    # directive, PHIA): the rest of the practice sees that something is withheld at her request, never what.
    rana, liam = hub.member("rana"), hub.member("dr-liam")
    nadia = hub.create_record(jo, "Patient", _patient_rec(
        "Nadia", "Rahimi", "1979-05-08", "female", card="4444 222 111", phone="902-555-0166",
        street="88 Quinpool Road", postal="B3L 1A2", gp="dr-liam"))
    nref = {"reference": f"Patient/{nadia['id']}"}
    hub.create_record(liam, "Condition", {
        "subject": nref, "clinicalStatus": _cc("active", CLINICAL_STATUS),
        "verificationStatus": _cc("confirmed", "http://terminology.hl7.org/CodeSystem/condition-ver-status"),
        "category": [{"text": "problem-list-item"}], "code": _cc("311", ICD9, "Depressive disorder"),
        "onsetDateTime": ago(400), "recordedDate": ago(400), "recorder": {"reference": "Practitioner/dr-liam"}})
    rx = hub.create_record(liam, "MedicationRequest", {**_order(nref, "Sertraline 50 mg daily", "1 tablet by mouth daily",
                                                                30, "tablet", 2, 30, ago(60)), "status": "draft"})
    hub.sign_record(liam, f"MedicationRequest/{rx['id']}", rx_signed)
    hub.create_record(rana, "Consent", {
        "patient": nref, "status": "active", "received": ago(30),
        "request": "Only Dr. Fraser should see my mental-health care. Not the front desk, not other staff.",
        "withhold_classes": ["clinic-clinical"], "allow_members": [{"reference": "Practitioner/dr-liam"}],
        "told": "Other staff, and the practice's agents, will see that information is withheld but not what it is. "
                "In an emergency a physician or nurse may open it; each time is reviewed by the privacy officer."})

    # An established patient with a history: an allergy, an active problem, active medications, results.
    ellen = hub.create_record(jo, "Patient", _patient_rec(
        "Ellen", "MacLeod", "1958-03-14", "female", card="1234 567 890", phone="902-555-0142",
        street="12 Inglis Street", postal="B3H 1K1", contact=("Fiona MacLeod", "Daughter", "902-555-0100"),
        gp="dr-amara"))
    ref = f"Patient/{ellen['id']}"
    subj = {"reference": ref}
    # the chart's history came from the practice's old system: imported as it was, in the states it had reached
    imported = {"id": "import:harbourview", "kind": "automation", "name": "Chart import", "status": "active"}
    for order in (_order(subj, "Ramipril 5 mg daily", "1 capsule by mouth once daily", 90, "capsule", 3, 90, ago(170)),
                  _order(subj, "Atorvastatin 20 mg daily", "1 tablet by mouth once daily at bedtime", 90, "tablet", 3,
                         90, ago(170))):
        rx = hub.create_record(amara, "MedicationRequest", {**order, "status": "draft"})  # written, then signed
        hub.sign_record(amara, f"MedicationRequest/{rx['id']}", rx_signed)  # issued by its prescriber's signature
    hub.create_record(amara, "AllergyIntolerance", {
        "patient": subj, "clinicalStatus": _cc("active", ALLERGY_STATUS),
        "verificationStatus": _cc("confirmed", "http://terminology.hl7.org/CodeSystem/allergyintolerance-verification"),
        "type": "allergy", "category": ["medication"], "criticality": "high", "code": {"text": "Penicillin"},
        "reaction": [{"manifestation": [{"text": "Hives"}], "severity": "moderate"}],
        "recordedDate": ago(3000), "recorder": {"reference": "Practitioner/dr-amara"}})
    hub.create_record(amara, "Condition", {
        "subject": subj, "clinicalStatus": _cc("active", CLINICAL_STATUS),
        "verificationStatus": _cc("confirmed", "http://terminology.hl7.org/CodeSystem/condition-ver-status"),
        "category": [{"text": "problem-list-item"}], "code": _cc("401", ICD9, "Essential hypertension"),
        "onsetDateTime": "2016-05-10", "recordedDate": "2016-05-10", "recorder": {"reference": "Practitioner/dr-amara"}})
    hub.create_record(amara, "Immunization", {
        "status": "completed", "patient": subj, "vaccineCode": {"text": "Influenza vaccine (seasonal)"},
        "occurrenceDateTime": ago(40), "primarySource": True, "performer": [{"actor": {"reference": "Practitioner/dr-amara"}}]})
    hub.create_record(imported, "Observation", {  # from the old chart: reviewed there long ago
        "status": "final", "review": "closed", "category": [{"text": "laboratory"}], "subject": subj,
        "code": {"text": "HbA1c"},
        "effectiveDateTime": ago(200), "valueQuantity": {"value": 5.9, "unit": "%"},
        "referenceRange": [{"low": {"value": 4.0, "unit": "%"}, "high": {"value": 6.0, "unit": "%"}, "text": "4.0-6.0 %"}],
        "interpretation": [{**_cc("N", INTERPRETATION), "text": "normal"}]})
    hub.create_record(imported, "Encounter", {
        "status": "finished", "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB",
                                        "display": "ambulatory"},
        "subject": subj, "plannedStartDate": ago(170) + "T10:00", "plannedEndDate": ago(170) + "T10:30",
        "period": {"start": ago(170) + "T10:00", "end": ago(170) + "T10:30"},
        "type": [{"text": "complete"}], "participant": [{"individual": {"reference": "Practitioner/dr-amara"}}],
        "reasonCode": [_cc("401", ICD9, "401")], "length": {"value": 30, "unit": "min"}})

    # Ellen's pharmacy asks for a renewal; a lab result arrives (abnormal, awaiting the physician's review).
    hub.engine.start(portal, "clinic-prescription-renewal", record=ref,
                     inputs={"medication": "Ramipril 5 mg", "pharmacy": "Spring Garden Pharmacy, fax 902-555-0177"})
    obs = hub.create_record(lab, "Observation", {
        "status": "registered", "category": [{"text": "laboratory"}], "subject": subj, "code": {"text": "HbA1c"},
        "effectiveDateTime": today.isoformat(), "valueQuantity": {"value": 6.6, "unit": "%"},
        "referenceRange": [{"low": {"value": 4.0, "unit": "%"}, "high": {"value": 6.0, "unit": "%"}, "text": "4.0-6.0 %"}],
        "interpretation": [{**_cc("H", INTERPRETATION), "text": "abnormal"}]})
    obs = hub.update_record(lab, f"Observation/{obs['id']}", {"status": "preliminary"})  # the lab's first report
    hub.engine.emit(lab, "lab.result", record=ref,
                    data={"test": "HbA1c", "value": "6.6", "unit": "%", "range": "4.0-6.0", "flag": "abnormal",
                          "observation": f"Observation/{obs['id']}"})

    # A new patient registers on the portal, with paperwork that is not quite complete (no emergency contact yet).
    omar = hub.create_record(portal, "Patient", _patient_rec("Omar", "Haddad", "1990-07-02", "male",
                                                             card="9876 543 210", phone="902-555-0199",
                                                             street="301 Robie Street", postal="B3L 3B9"))
    hub.create_record(portal, "QuestionnaireResponse", {  # his registration: filing it starts the intake
        "status": "completed", "subject": {"reference": f"Patient/{omar['id']}"}, "authored": today.isoformat(),
        "questionnaire": "registration", "registration": "received",
        "item": [{"linkId": "medications", "answer": [{"valueString": "none"}]},
                 {"linkId": "allergies", "answer": [{"valueString": "none"}]},
                 {"linkId": "current-physician", "answer": [{"valueString": "none"}]},
                 {"linkId": "urgent-concern", "answer": [{"valueString": "no"}]},
                 {"linkId": "privacy-consent", "answer": [{"valueBoolean": True}]}]})

    # A visit just ended with Dr. Okafor.
    priya = hub.create_record(jo, "Patient", _patient_rec(
        "Priya", "Nair", "1984-11-20", "female", card="5555 123 456", phone="902-555-0123",
        street="45 Spring Garden Road", postal="B3J 1E7", contact=("Arjun Nair", "Spouse", "902-555-0124"),
        gp="dr-amara"))
    # she was booked, checked in and seen, on the visit's own page; its workflow waited on each, and now the physician
    # ends the visit with the transcript, for the note to be drafted, edited and signed before the visit is completed
    visit = _book(hub, jo, priya, "dr-amara", now - timedelta(minutes=15), "Sore throat")
    for st in ("arrived", "in-progress"):
        hub.update_record(amara, f"Encounter/{visit['id']}", {"status": st})
    run = hub.db.runs.find_one({"record": f"Encounter/{visit['id']}", "status": "running"})
    end = hub.db.items.find_one({"run_id": run["id"], "step_id": "end", "status": {"$in": ["open", "claimed"]}})
    hub.engine.complete(amara, end["id"], {
        "visit_type": "minor", "minutes": 15,
        "start": (now - timedelta(minutes=15)).isoformat(timespec="minutes"),
        "end": now.isoformat(timespec="minutes"),
        "transcript": "\n".join([
            "Patient: Sore throat for four days, no fever, eating and drinking fine.",
            "Patient: No cough. Partner had a cold last week.",
            "Exam: Temp 37.1. Throat mildly red, no exudate. No neck nodes.",
            "Assessment: Viral pharyngitis.",
            "Plan: Fluids, rest, lozenges, acetaminophen as needed. No antibiotics.",
            "Follow-up: if not better in a week or if fever develops."])})

    # The calendar for the next working days: booked visits with both physicians, and one cancelled.
    hours = (hub.pack.calendar or {}).get("hours", {}) if hub.pack else {}
    days, day = [], today
    while len(days) < 3 and hours:
        day += timedelta(days=1)
        if day.strftime("%a").lower()[:3] in hours:
            days.append(day)
    if days:
        def at(d, hm):
            return datetime.combine(d, datetime.strptime(hm, "%H:%M").time())
        for d, hm, who, patient, reason, kind in (
                (0, "09:00", "dr-amara", ellen, "Blood pressure review", "follow-up"),
                (0, "09:30", "dr-liam", omar, "New patient visit", "check-up"),
                (0, "10:30", "dr-amara", priya, "Follow-up: sore throat", "follow-up"),
                (0, "11:00", "dr-liam", ellen, "Flu shot", "immunization"),
                (1, "09:15", "dr-amara", omar, "Back pain", "new-concern"),
                (1, "14:00", "dr-liam", priya, "Travel vaccines", "immunization"),
                (2, "10:00", "dr-amara", ellen, "Medication review", "prescription-renewal")):
            _book(hub, jo, patient, who, at(days[min(d, len(days) - 1)], hm), reason, kind=kind)
        # Dr. Okafor squeezes Priya in over Ellen's visit: she called with a worsening cough and fever
        hub.create_record(amara, "Encounter", {
            "status": "planned", "class": AMBULATORY, "subject": {"reference": f"Patient/{priya['id']}"},
            "plannedStartDate": at(days[0], "09:00").isoformat(timespec="minutes"),
            "plannedEndDate": at(days[0], "09:15").isoformat(timespec="minutes"),
            "participant": [{"individual": {"reference": "Practitioner/dr-amara"}}],
            "serviceType": [{"concept": {"text": "new-concern"}}], "reasonCode": [{"text": "Cough and fever"}]},
            overbook="worse since the throat visit, fever 39 overnight: seen before the weekend")
        off = _book(hub, jo, omar, "dr-amara", at(days[0], "11:30"), "Annual physical", kind="check-up")
        hub.update_record(jo, f"Encounter/{off['id']}", {"status": "cancelled", "extension": [
            {"url": CANCEL_REASON, "valueString": "the patient called to cancel"}]})


def _book(hub, member, patient, who, start, reason, minutes=15, kind=None):
    """The front desk books the time and what it is for; the reason is clinical, so the physician writes it on the
    visit."""
    visit = hub.create_record(member, "Encounter", {
        "status": "planned", "class": AMBULATORY, "subject": {"reference": f"Patient/{patient['id']}"},
        **({"serviceType": [{"concept": {"text": kind}}]} if kind else {}),
        "plannedStartDate": start.isoformat(timespec="minutes"),
        "plannedEndDate": (start + timedelta(minutes=minutes)).isoformat(timespec="minutes"),
        "participant": [{"individual": {"reference": f"Practitioner/{who}"}}]})
    return hub.update_record(hub.member(who), f"Encounter/{visit['id']}", {"reasonCode": [{"text": reason}]})


AMBULATORY = {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "AMB", "display": "ambulatory"}
CANCEL_REASON = "https://harbourview.example/fhir/cancellation-reason"
