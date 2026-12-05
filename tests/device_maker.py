"""The device maker: a rich practice for the rules tests that need one (tests/packs/device-maker, a fixture; it was the
medical-device pack until that was withdrawn). A fixture ``company``, its demo as the pack leaves it: a released
spirometer, a device in design, two lots built, and two complaints (one decided reportable, its reports drafted; one
waiting for the decision); and the helpers that walk it."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from conftest import quiet, snapshot_hub
from nova.agents.runner import run_all_local
from nova.models import ModelGateway

PACK = str(Path(__file__).parent / "packs" / "device-maker")
DECIDED = "Reportability decided"
FILED = "Filed with the regulator"


@pytest.fixture
def company(monkeypatch):
    """The device maker, as its demo leaves it."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("device_maker", PACK, lambda h: h.install(PACK, demo=True))


def _agents(hub):
    run_all_local(hub, ModelGateway(hub, scripted=True), log=quiet)


def _today(hub) -> date:
    return hub.engine.now().date()


def _ref(rtype, rec) -> str:
    return f"{rtype}/{rec['id']}"


def _one(hub, rtype, **match):
    rows = [r for r in hub.records.search(rtype) if all(r.get(k) == v for k, v in match.items())]
    assert len(rows) == 1, (rtype, match, len(rows))
    return _ref(rtype, rows[0])


def _item(hub, ref, step):
    """The open item at ``step`` on the record's running work."""
    for run in hub.db.runs.find({"record": ref, "status": "running"}):
        row = hub.db.items.find_one({"run_id": run["id"], "step_id": step, "status": {"$in": ["open", "claimed"]},
                                     "kind": {"$ne": "notice"}})
        if row:
            return row
    raise AssertionError(f"no open {step} on {ref}")


def _complaint(hub, received: date, **over):
    """A complaint about the released spirometer: its mouthpiece broke and a patient was hurt."""
    data = {"summary": "Mouthpiece broke during a test; patient's gum cut", "device": _one(hub, "Device",
                                                                                         model_number="SL-100"),
            "received": received.isoformat(), "source": "clinician", "patient_involved": True,
            "description": "The mouthpiece broke as the patient blew out. Their gum was cut and needed stitches."}
    return _ref("Complaint", hub.create_record(hub.member("kayla"), "Complaint", {**data, **over}))


def _decided(hub, ref, us="fda-30", ca="hc-10"):
    hub.move_record(hub.member("omar"), ref, "investigation", {
        "us_report": us, "ca_report": ca,
        "reportability_reason": "A malfunction that contributed to an injury needing medical intervention."},
        signature=DECIDED, assign={"md-complaint/investigate": "kayla"})


def _at_closing(hub) -> str:
    """A complaint decided not reportable and investigated by Kayla (a corrective action is needed): at Closing."""
    omar, kayla = hub.member("omar"), hub.member("kayla")
    ref = _complaint(hub, _today(hub) - timedelta(days=2), summary="Mouthpiece cracked; no one hurt",
                     patient_involved=False, description="The mouthpiece cracked on unpacking. No one was hurt.")
    _agents(hub)
    hub.move_record(omar, ref, "investigation", {
        "us_report": "none", "ca_report": "none",
        "reportability_reason": "Cracked before use, on unpacking: it could not have contributed to an injury, and "
                                "the label's inspection before use would find it again."},
        signature=DECIDED, assign={"md-complaint/investigate": "kayla"})
    hub.engine.complete(kayla, _item(hub, ref, "investigate")["id"], {
        "investigation": "Wall 0.9 mm at the crack.", "root_cause": "Mould wear on cavity 3.", "capa_needed": True,
        "reply": "Told the clinic and sent a replacement."})
    return ref
