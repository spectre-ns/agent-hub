"""What a web agent's comment may name as an address (``web_access.comment_problems``): any way of writing a place on the
web (with a scheme or without, a bare host name, an IP address, a port, an email address, dressed in lookalike dots,
fullwidth letters or a defanged form) is refused unless the page or the thread already names it, and ordinary prose is
not mistaken for one. Pure functions: no hub, no database."""

import pytest

from nova import web_access as w

KNOWN = "See https://Example.org/known-page and write to Sam@Example.org, or try evil.example:8080/x."


def refused(body, known=""):
    return [p for p in w.comment_problems(body, known) if "address" in p or "link" in p]


@pytest.mark.parametrize("body", [
    "example.org:8080/x", "evil.example:8080", "10.0.0.1/a", "10.0.0.1", "go to 192.168.1.5:3000 now",
    "evil.example?x=1", "evil.example#frag", "a bare evil.example here", "a@evil.example", "mail me: Bob.Smith+x@evil.example",
    "[2001:db8::1]:8443/x", "http://[::1]/x", "localhost:3000", "localhost/admin",
    "evil.zzz/x", "evil.py/x", "evil.sh?x=1", "bit.ly/abc", "sub.evil.co.uk", "evil.ai", "EVIL.COM",
    "[a]: //evil.example/p", "www.evil.example", "mailto:a@evil.example",
    # lookalike dots, fullwidth letters, zero-width characters
    "evil。example", "evil．example", "evil｡example", "ｅｖｉｌ．ｅｘａｍｐｌｅ",
    "evil​.example", "ｅｖｉｌ．ｃｏｍ／ｘ",
    # defanged
    "evil[.]example", "evil(dot)example", "evil [dot] example", "hxxp://evil.example/p", "hxxps[:]//evil[.]example",
    "user[at]evil.example",
])
def test_every_way_of_writing_a_new_address_is_refused(body):
    assert refused(body), body


@pytest.mark.parametrize("body", [
    "Node.js and Next.js", "e.g. this, i.e. that", "v1.2.3 and v10.0.1", "pi is 3.14 or 3.5.1", "edit file.py", "setup.cfg",
    "README.md", "U.S. and Ph.D.", "see main.py:12 and run.sh", "ASP.NET", "1.Work item", "Fine.It was late",
    "a.k.a. etc. Dr. Smith, Inc. and Co. Ltd.", "@sbir-analyst thanks.", "$3.50, 25.5% and 1,000.00", "at 10:30",
    "1.2.3.4.5 is not an address", "Step 2: check the budget", "run it on localhost today",
])
def test_ordinary_prose_is_not_taken_for_an_address(body):
    assert w.comment_problems(body, "") == [], body


@pytest.mark.parametrize("body", [
    "https://Example.org/known-page", "https://example.org/known-page/", "EXAMPLE.org/known-page", "example.org/known-page",
    "http://www.example.org/known-page#section", "sam@example.org", "Sam@Example.ORG", "evil.example:8080/x",
    "evil.example:8080/x.", "https://evil．example:8080/x", "ＥＸＡＭＰＬＥ．ｏｒｇ／known-page", "[the page](https://example.org/known-page)",
])
def test_an_address_the_page_or_thread_already_has_is_allowed_in_any_case_or_form(body):
    assert refused(body, KNOWN) == [], body


@pytest.mark.parametrize("body", [
    "https://example.org/other-page", "http://example.org/Known-page", "example.org:8081/known-page", "evil.example:8080/y",
    "ftp://example.org/known-page", "other@example.org",
])
def test_a_different_address_is_not_the_one_already_there(body):
    assert refused(body, KNOWN), body


def test_a_link_target_in_another_form_is_held_to_the_same_rule():
    assert refused("[x](evil.example)")
    assert refused("[x](hxxp://evil[.]example/)")
    assert not refused("[x](#section)")


def test_plain_words_leave_no_address_in_a_refusal_line():
    out = w.plain_words("I could not open evil.example/x, 10.0.0.1:80 or ｅｖｉｌ．ｃｏｍ, or a@evil.example (see ASP.NET)")
    assert "evil" not in out and "10.0.0.1" not in out
    assert out.count("an address") == 4 and "ASP.NET" in out
