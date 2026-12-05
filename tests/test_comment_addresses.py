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
    "README.md", "U.S. and Ph.D.", "see main.py and run.sh", "ASP.NET", "1.Work item", "Fine.It was late",
    "a.k.a. etc. Dr. Smith, Inc. and Co. Ltd.", "@contracts-analyst thanks.", "$3.50, 25.5% and 1,000.00", "at 10:30",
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


# ------------------------------------------------------------------------------------------ invisible characters
INVISIBLE_LURES = [
    "https⁢://evil⁢.example/collect?x=1", "see evil⁣.com:8080/login", "write to bob@evil⁡.com",
    "www͏.evil.com", "10⁢.0.0.1:8080", "evil\U000e0041.com", "‮moc.live",
]


@pytest.mark.parametrize("body", INVISIBLE_LURES)
def test_an_answer_with_invisible_characters_is_refused_outright_in_plain_words(body):
    got = w.comment_problems(body, "")
    assert any("invisible characters" in p for p in got), (body, got)
    assert any("invisible characters" in p for p in w.comment_problems(body, body)), "even when the page names it"


@pytest.mark.parametrize("ch", [
    "­", "​", "‍", "‎", "⁠", "﻿", "⁡", "⁢", "⁣", "⁤", "‪", "‫",
    "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩", "͏", "ᅟ", "ᅠ", "ㅤ", "᠎",
    "︀", "️", "\U000e0100", "\U000e01ef", "\U000e0041", "؀",
])
def test_each_kind_of_invisible_character_is_refused_and_flattened_away(ch):
    assert any("invisible characters" in p for p in w.comment_problems(f"all fine{ch} here", ""))
    assert w._flat(f"evil{ch}.com") == "evil.com"
    assert refused(f"evil{ch}.com")   # and the address check on its own (any other caller) still finds it


def test_plain_text_has_no_invisible_character_problem():
    assert w.comment_problems("Plain words, accents (café, naïve), 日本語 and emoji-free.", "") == []


def test_a_decline_that_quotes_invisible_characters_is_still_a_clean_line():
    line = w.decline_words("could not open evil⁢.example/x or ‮moc.live")
    assert w.comment_problems(line, "") == [] and "evil" not in line


# -------------------------------------------------------------------------------------------- numbers, not hosts
@pytest.mark.parametrize("body", [
    "See Section 3.2.1.4", "Tasks 1.1.1.1 through 1.1.1.4", "version 4.8.1.0", "Fig. 3.2.1.4.", "see Sec. 2.1.3.5 and §3.2.1.4",
    "Table 1.2.3.4, Appendix 2.1.1.1", "Steps 1.1.1.1, 1.1.1.2 and 1.1.1.3 are done", "Phase 2.1.1.1: build", "release 1.2.3.4",
    "v1.2.3.4 shipped", "item 4.4.4.4 and clause 5.1.2.3", "paragraph 3.1.2.4; chapter 1.2.3.4 and part 2.2.2.2",
])
def test_a_four_part_number_after_a_numbering_word_is_not_an_address(body):
    assert w.comment_problems(body, "") == [], body


@pytest.mark.parametrize("body", [
    "go to 3.2.1.4 now", "Section 3.2.1.4:8080", "Section 3.2.1.4/x", "version 4.8.1.0?x=1", "Section 3.2.1.4 and see 10.0.0.1",
    "Section 1.2.3.4 then 5.6.7.8", "http://3.2.1.4", "step 8.8.8.8:53",
])
def test_a_four_part_number_elsewhere_or_with_a_port_or_path_is_still_an_address(body):
    assert refused(body), body


# --------------------------------------------------------------------------------- ambiguous endings, code and names
@pytest.mark.parametrize("body", [
    "row.id", "obj.id", "user.name", "os.name", "user.email", "np.int", "config.local", "pkg.app", "self.media", "Socket.io",
    "Draw.io", "use row.id and user.name, then Socket.io", "main.py", "run.sh", "README.md", "Fine.It was late",
])
def test_a_code_name_or_product_on_an_ambiguous_ending_is_not_an_address(body):
    assert w.comment_problems(body, "") == [], body


@pytest.mark.parametrize("ending", sorted(w._AMBIGUOUS_TLDS))
def test_every_ambiguous_ending_is_an_address_with_a_scheme_www_at_port_path_query_or_fragment(ending):
    for body in (f"https://evil.{ending}", f"www.evil.{ending}", f"bob@evil.{ending}", f"evil.{ending}:8080",
                 f"evil.{ending}/collect", f"evil.{ending}?x=1", f"evil.{ending}#frag", f"a.b.evil.{ending}:81"):
        assert refused(body), body


@pytest.mark.parametrize("body", ["evil.in/collect", "evil.io:8080", "bob@evil.name", "www.evil.app", "evil.id/x",
                                  "evil.local:3000", "evil.int#top", "evil.media?x=1", "evil.email:25"])
def test_the_lures_on_an_ambiguous_ending_that_were_named(body):
    assert refused(body), body


def test_a_name_on_an_ambiguous_ending_that_the_page_names_is_allowed():
    assert refused("evil.io:8080 and bob@evil.name", "write bob@evil.name or open evil.io:8080") == []


def test_a_missing_space_after_a_full_stop_is_a_known_false_positive():
    # "done.Systems" and "proposal.Agency" read as host names on a listed ending: refused, and told what they name. This is
    # accepted: the agent writes the space.
    assert refused("the work is done.Systems follow") and refused("see the proposal.Agency said")


def test_a_file_name_with_a_line_number_on_an_ambiguous_ending_is_refused_too():
    # "main.py:12" has the shape of a host with a port, and every ambiguous ending is flagged with a port (so "evil.pl:8080"
    # cannot pass); the agent is told what it names and writes "main.py, line 12".
    assert refused("see main.py:12") and not refused("see main.py, line 12")


# ----------------------------------------------------------------------------------------------- the decline line
def test_a_decline_reads_naturally_after_the_address_is_taken_out():
    why = "my answer was not accepted: " + "; ".join(w.comment_problems("open https://evil.example/x and [a](evil.example/y)", ""))
    line = w.decline_words(why)
    assert "which is not an address" not in line and "an address that is not on this page" in line, line
    assert w.comment_problems(line, "") == [] and len(line) < 400
    assert "evil" not in line


def test_a_decline_keeps_its_cap_and_its_fallback():
    assert len(w.decline_words("word " * 500)) < w.MAX_WHY + 80
    assert w.decline_words("") == "I can't answer this. A person should look."
