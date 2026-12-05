"""Answering work takes as long as it takes to write the answer, not to draw pages (what the SBIR walk showed: an answer
in a dialog took six to eleven seconds, the move itself under two). A dialog's own post is told where to go
(204, ``X-Redirect``), and not sent there as a 303 that a fetch follows, which drew the whole next page for nothing before the
browser asked for it again. And inside one request the same definition rows (a type's, a workflow's) are read from the
database once, not once for each record, notice and menu entry the page names."""

import threading
from http.server import ThreadingHTTPServer

import pytest

from conftest import M, item_for, quiet, visit_run
from nova.web.server import App, make_handler
from test_web import browser, passphrase


@pytest.fixture
def web(hub):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(hub, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


NOTE = {"subjective": "Sore throat 4 days", "objective": "", "assessment": "Viral pharyngitis", "plan": "Fluids, rest",
        "diagnosis_codes": "462", "assign:clinic-appointment-request/sign": "dr-amara"}


def sign_in(hub, web):
    from nova.agents.runner import run_all_local
    run_all_local(hub, log=quiet)
    page = browser(web)
    assert page("POST", "/login", {"member": "dr-amara", "passphrase": passphrase(hub, "dr-amara")})[0] == 303
    return page


def post_answer(hub, web, extra):
    """Dr. Amara answers the visit note's step with a form, as a browser posts it: nothing followed, what came back."""
    import urllib.error
    import urllib.parse
    import urllib.request
    page = sign_in(hub, web)
    edit = item_for(hub, visit_run(hub), "edit")
    req = urllib.request.Request(
        f"{web}/items/{edit}/complete", method="POST", data=urllib.parse.urlencode(NOTE).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Origin": web, "Cookie": page.jar["cookie"], **extra})

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    try:
        with urllib.request.build_opener(Stay).open(req) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


def test_a_dialog_s_answer_is_told_where_to_go_not_sent_there(hub, web):
    code, headers, body = post_answer(hub, web, {"X-Modal": "1"})  # the modal's fetch says so
    assert code == 204 and body == b"" and "Location" not in headers
    assert headers["X-Redirect"].startswith("/")
    assert item_for(hub, visit_run(hub), "sign")  # and the answer was taken: the next step is open


def test_a_post_that_is_not_a_dialog_s_is_sent_on_as_before(hub, web):
    code, headers, body = post_answer(hub, web, {})
    assert code == 303 and headers["Location"].startswith("/") and "X-Redirect" not in headers


def test_the_script_asks_for_the_redirect_and_stays_busy_till_the_page_moves_on():
    from nova.web.assets import JS
    assert 'headers: { "X-Modal": "1" }' in JS and 'res.headers.get("X-Redirect")' in JS
    assert "function sayWorking" in JS and "Working…" in JS and 'class="jr-spin"' in JS
    assert "if (!f.dataset.posted) setTimeout" in JS  # a dialog's form is not freed by the old fifteen-second guard


def test_definition_rows_are_read_once_in_a_request_and_a_change_in_it_ends_the_keeping(hub, monkeypatch):
    from nova import store
    reads = []
    real = store.Collection.find

    def counting(self, *a, **k):
        if self.name in ("type_versions", "workflow_versions"):
            reads.append(self.name)
        return real(self, *a, **k)
    monkeypatch.setattr(store.Collection, "find", counting)
    first = list(hub.record_types())
    reads.clear()
    for _ in range(5):
        hub.record_types()
    outside = len(reads)
    assert outside >= 5  # outside a request every read asks the database, so a change made elsewhere is in force at once
    reads.clear()
    with hub.definitions_read_once():
        for _ in range(5):
            assert list(hub.record_types()) == first
        with hub.definitions_read_once():  # a request inside it (a page that draws another) shares it
            hub.record_types()
        inside = len(reads)
        assert inside * 3 <= outside, (inside, outside)
        # a definition's table written in this request (what a rollback puts back counts too): what is read from then
        # on is the database's, every time
        hub.db.type_versions.update({"_id": "no-such-type@1"}, {"$set": {"note": "x"}})
        reads.clear()
        hub.record_types()
        once = len(reads)
        hub.record_types()
        assert once > 0 and len(reads) == 2 * once
    reads.clear()
    hub.record_types()
    assert len(reads) == once  # and the next request starts from the database again
