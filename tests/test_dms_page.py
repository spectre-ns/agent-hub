"""A controlled document is a page (the core's ``Page``): title, body, parent and keeper, in the one page tree. The
module's upgrade carries documents an older version stored (status words, the ``owner`` field) across."""

import pytest

from conftest import M, snapshot_onto
from test_module_workflows import install


@pytest.fixture
def dms(hub):
    def build(h):
        install(h, "dms")
        next(m for m in h.pack.modules if m.id == "dms").module.demo(h)
    snapshot_onto(hub, "dms-page", build, modules=["dms"])
    return hub


def test_a_document_is_a_page_with_a_keeper_and_its_own_states(dms):
    hub = dms
    rt = hub.record_type("Document")
    assert hub.is_a("Document", "Page") and rt.field("keeper") and not rt.field("owner")
    assert rt.field("status")["choices"] == ["draft", "review", "released", "retiring", "superseded"]
    assert rt.workflow["id"] == "dms-document" and rt.field("file")["office"] is True
    rana = M(hub, "rana")
    d = hub.create_record(rana, "Document", {"title": "Sharps", "keeper": "rana"})
    p = hub.create_record(rana, "Document", {"title": "Sharps annex", "parent": f"Document/{d['id']}"})
    assert hub.records.read("Document", p["id"])["parent"] == f"Document/{d['id']}"


def test_the_upgrade_carries_old_statuses_and_owners_across(dms):
    dmspack = next(m for m in dms.pack.modules if m.id == "dms").module
    hub = dms
    me = M(hub, "rana")
    old = hub.records.create("Document", {"resourceType": "Document", "title": "Filed before", "status": "approved",
                                          "owner": "rana", "revision": 2})
    ref = f"Document/{old['id']}"
    actor = {"id": "hub", "kind": "automation", "name": "Nova"}
    got = dmspack.upgrade_documents_to_pages(hub, actor)
    assert got and ref in " ".join(got["documents_moved"])
    rec = hub.records.read("Document", old["id"])
    assert (rec["status"], rec.get("keeper"), "owner" in rec) == ("released", "rana", False)
    assert hub.engine.runs(record=ref) and me
