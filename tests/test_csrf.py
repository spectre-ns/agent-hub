"""A request that changes something, made on a session cookie, must come from the server's own pages (a cookie alone is
not enough: SameSite still sends it from another port on the same host or a sibling subdomain). A request with a bearer
token is not a cookie session and is not asked."""

import json
import urllib.error
import urllib.request

import pytest

from conftest import M
from test_web import opener, server  # noqa: F401


def post(base, path, headers, body=b'{"type": "nothing.happened"}'):
    req = urllib.request.Request(base + path, data=body, method="POST", headers=headers)
    try:
        with opener.open(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


@pytest.fixture
def session(hub, server):
    cookie = f"nova_session={hub.start_session(M(hub, 'jo'))}"
    return server, cookie


def test_a_post_on_a_session_cookie_from_another_origin_is_refused(session):
    base, cookie = session
    for extra in ({"Origin": "http://127.0.0.1:9999", "Sec-Fetch-Site": "same-site"},  # another port, same host
                  {"Origin": "http://evil.example.org"},
                  {"Origin": "null"},
                  {"Referer": "http://127.0.0.1:9999/page"},  # no Origin: the Referer is asked
                  {}):  # nothing says where it came from: not a browser's own page
        code, said = post(base, "/api/events", {"Cookie": cookie, "Content-Type": "text/plain", **extra})
        assert code == 403 and "did not come from this site" in said, (extra, code, said)
        code, said = post(base, "/api/events", {"Cookie": cookie, "Content-Type": "application/json", **extra})
        assert code == 403, (extra, code, said)
    code, _ = post(base, "/me/passphrase", {"Cookie": cookie, "Origin": "http://127.0.0.1:9999",
                                            "Content-Type": "application/x-www-form-urlencoded"}, b"x=1")
    assert code == 403  # a form from another page is refused too, not only the API


def test_a_post_on_a_session_cookie_from_the_servers_own_origin_passes(session):
    base, cookie = session
    host = base.split("//", 1)[1]
    for extra in ({"Origin": base}, {"Referer": base + "/records"}, {"Sec-Fetch-Site": "same-origin"},
                  {"Origin": "http://127.0.0.1:9999", "Sec-Fetch-Site": "same-origin"}):
        code, said = post(base, "/api/events", {"Cookie": cookie, "Content-Type": "application/json", "Host": host,
                                                **extra})
        assert code == 200 and json.loads(said)["handled"] is False, (extra, code, said)


def test_a_page_s_json_call_needs_a_json_content_type_on_a_session_cookie_only(session, hub):
    base, cookie = session
    code, said = post(base, "/api/events", {"Cookie": cookie, "Origin": base, "Content-Type": "text/plain"})
    assert code == 422 and "application/json" in said, (code, said)
    token = hub.issue_token(M(hub, "jo"), "jo", "test")
    code, said = post(base, "/api/events", {"Authorization": f"Bearer {token}", "Content-Type": "text/plain"})
    assert code == 200, (code, said)  # an API client's own: no content type is asked


def test_a_request_with_a_bearer_token_is_not_asked_where_it_came_from(session, hub):
    base, _ = session
    token = hub.issue_token(M(hub, "jo"), "jo", "test")
    for extra in ({}, {"Origin": "http://127.0.0.1:9999", "Sec-Fetch-Site": "cross-site"}):
        code, said = post(base, "/api/events", {"Authorization": f"Bearer {token}",
                                                "Content-Type": "application/json", **extra})
        assert code == 200, (extra, code, said)


def test_a_read_on_a_session_cookie_from_another_origin_is_not_refused(session):
    base, cookie = session
    req = urllib.request.Request(base + "/api/me", headers={"Cookie": cookie, "Origin": "http://127.0.0.1:9999"})
    with opener.open(req) as r:
        assert r.status == 200


def test_the_json_content_type_is_the_media_type_not_a_word_in_the_header(session):
    base, cookie = session
    for ctype, code in (("application/json; charset=utf-8", 200), ("APPLICATION/JSON", 200),
                        ("application/vnd.api+json", 200), ("text/plain; x=application/json", 422),
                        ("text/json", 422), ("multipart/form-data; boundary=json", 422)):
        got, said = post(base, "/api/events", {"Cookie": cookie, "Origin": base, "Content-Type": ctype})
        assert got == code, (ctype, got, said)


def test_a_forwarded_host_is_believed_only_from_a_proxy_and_its_first_item_and_the_scheme_is_asked():
    from nova.web.server import App, PROXIED_HEADER
    same = App.same_origin
    base = {"host": "nova.internal:8200", "origin": "https://nova.example.org"}
    assert not same(base)  # the Host it was reached by is another; nothing says otherwise
    assert not same({**base, "x-forwarded-host": "nova.example.org"})  # not from a proxy: not believed
    proxied = {**base, "x-forwarded-host": "nova.example.org, nova.internal:8200", PROXIED_HEADER: "1"}
    assert same(proxied)  # the first of a list, from a proxy; no scheme said: either
    assert same({**proxied, "x-forwarded-proto": "https"})
    assert not same({**proxied, "x-forwarded-proto": "http"})  # the proxy speaks http to this site: https is another
    assert not same({**proxied, "x-forwarded-host": "evil.example.org, nova.example.org"})  # only the first is read
    assert not same({"host": "127.0.0.1:8200", "origin": "https://127.0.0.1:8200"})  # direct: http only
    assert same({"host": "127.0.0.1:8200", "origin": "http://127.0.0.1:8200"})


def test_the_live_editor_leaves_with_a_text_plain_beacon_which_a_browser_sends_cross_safelisted():
    from nova.web import assets
    assert 'sendBeacon(base + "/leave", new Blob(["{}"], { type: "text/plain" }))' in assets.JS
