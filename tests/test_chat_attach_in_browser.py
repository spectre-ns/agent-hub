"""The chat's message box, in headless Chrome: ``@`` (or ``[[``) opens the editor's link picker, asked about the chat
(``/api/links/suggest?...&chat=<id>``); choosing a row puts a chip above the box (and takes what was typed to find it out
of the message); a chip is removed with its button; sending posts the words and the refs only; a sent message draws each
part as a chip that links to the record, or says why it was not added; the meter says what was left out or cut. The page,
the panel and their script are the real ones; only the hub's answers are stubbed (as in tests/test_chat_page_in_browser.py)."""

import pytest

from conftest import UNTIL_JS  # noqa: F401
from nova.web.chat_pages import ChatPages
from test_chat_page_in_browser import AGENTS, CHATS, CID, FACTS, SCRIPT, _doc, _run, part

ROWS = [{"target": "WIKI-1", "ref": "WikiPage/w1", "key": "WIKI-1", "words": "Faster plugin loading",
         "about": "Wiki page · WIKI-1", "href": "/records/WikiPage/w1"},
        {"target": "COMM-12", "ref": "Communication/c12", "key": "COMM-12", "words": "Call back about the invoice",
         "about": "Communication · COMM-12", "href": "/records/Communication/c12"}]
SENT = [{"id": "cm-1", "n": 1, "role": "person", "body": "What do these say?", "parts": [
    {"kind": "attached", "ref": "WikiPage/w1", "label": "WIKI-1 · Faster plugin loading", "type": "Wiki page",
     "href": "/records/WikiPage/w1"},
    {"kind": "attached", "ref": "Observation/o9", "label": "Observation/o9",
     "why": "Observation/o9 is not one you and Dr. Amara may both read"},
    {"kind": "attached", "ref": "Wiki/evil", "label": "<img src=x onerror=window.injected=1>", "href": "javascript:window.injected=1"}]},
    {"id": "cm-2", "n": 2, "role": "agent", "body": "Here you are."}]

COMPOSE = SCRIPT + """
const box = document.querySelector("#cp-text");
const typeIn = (text) => { box.value = text; box.setSelectionRange(text.length, text.length); box.dispatchEvent(new Event("input", { bubbles: true })); };
const menu = () => document.querySelector(".link-menu");
const key = (k, extra) => { const ev = new KeyboardEvent("keydown", Object.assign({ key: k, bubbles: true, cancelable: true }, extra || {})); box.dispatchEvent(ev); return ev; };
const chips = () => [...document.querySelectorAll(".cp-say .chat-attached:not(.sent) .chat-chip")].map((c) => c.textContent.replace(/\\u00d7$/, ""));
(async () => {
  try {
    await until(() => document.querySelector("#cp-text") && !document.querySelector(".cp-say").hidden, "the message box");
    out.start = { chips: chips().length, tray: document.querySelector(".cp-say .chat-attached").hidden, menu: menu().hidden };
    // a mail address is not an @ to pick with
    typeIn("write to ann@example.com");
    await wait(450);
    out.mail = { asked: (window.asked || []).length, hidden: menu().hidden };
    // @ and some words: the picker asks the hub about this chat
    typeIn("what about @fast");
    await until(() => !menu().hidden, "the picker");
    out.picker = { asked: window.asked.slice(), options: [...menu().querySelectorAll("li")].map((li) => li.textContent),
                   selected: [...menu().querySelectorAll("li")].map((li) => li.getAttribute("aria-selected")),
                   aria: { role: box.getAttribute("role"), popup: box.getAttribute("aria-haspopup"), controls: box.getAttribute("aria-controls") === menu().id },
                   above: menu().getBoundingClientRect().bottom <= box.getBoundingClientRect().top + 1,
                   spill: document.documentElement.scrollWidth - document.documentElement.clientWidth };
    const enter = key("Enter");
    await wait(50);
    out.first = { prevented: enter.defaultPrevented, chips: chips(), text: box.value, hidden: menu().hidden,
                  posts: window.posts.length, focus: document.activeElement === box,
                  href: document.querySelector(".cp-say .chat-attached .chat-chip a").getAttribute("href") };
    // [[ does the same, and a row picked with the pointer
    typeIn(box.value + "and [[call");
    await until(() => !menu().hidden, "the picker again");
    // the list puts the title that starts with the words first, so the row is found by its words
    [...menu().querySelectorAll("li")].find((li) => /^Call back/.test(li.textContent)).dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    await wait(50);
    out.second = { chips: chips(), text: box.value };
    // the same record again is not a second chip
    typeIn(box.value + "@fast");
    await until(() => !menu().hidden, "the picker a third time");
    key("Enter");
    await wait(50);
    out.again = { chips: chips().length, text: box.value };
    // Escape puts the list away and keeps what was typed
    typeIn(box.value + "@zzz");
    await until(() => !menu().hidden, "the picker a fourth time");
    const esc = key("Escape");
    out.escape = { hidden: menu().hidden, prevented: esc.defaultPrevented, text: box.value };
    typeIn("Summarise them");
    // remove the second chip with its button
    document.querySelectorAll(".cp-say .chat-chip-x")[1].click();
    out.removed = { chips: chips(), label: document.querySelector(".cp-say .chat-chip-x").getAttribute("aria-label") };
    // send: the words and the refs, nothing else
    document.querySelector(".cp-say").requestSubmit();
    await until(() => window.posts.length, "the post");
    out.posts = window.posts.slice();
    await until(() => box.value === "", "the box emptied");
    out.after = { chips: chips().length, tray: document.querySelector(".cp-say .chat-attached").hidden, text: box.value };
    out.page = scrollsSideways();
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def _page(script, width=1024, height=768, **more):
    cfg = {"cid": CID, "messages": [], "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part(), "suggest": ROWS, **more}
    return _run(_doc(script, ChatPages._chat_page_html(CID, False, "chat"), cfg), width, height, f"/chat/{CID}")


@pytest.mark.parametrize("width,height", [(1280, 800), (390, 844)])
def test_at_opens_the_picker_a_row_becomes_a_chip_and_sending_posts_the_refs_only(width, height):
    got = _page(COMPOSE, width, height)
    assert got["start"] == {"chips": 0, "tray": True, "menu": True}
    assert got["mail"] == {"asked": 0, "hidden": True}
    p = got["picker"]
    assert p["asked"] == [f"/api/links/suggest?type=&q=fast&chat={CID}"]
    assert p["options"] == ["Faster plugin loadingWiki page · WIKI-1", "Call back about the invoiceCommunication · COMM-12"]
    assert p["selected"] == ["true", "false"]  # the first is chosen, so Enter picks it
    assert p["aria"] == {"role": None, "popup": "listbox", "controls": True}
    assert p["above"] is True and p["spill"] <= 0
    f = got["first"]
    assert f["prevented"] is True and f["chips"] == ["WIKI-1 · Faster plugin loading"] and f["text"] == "what about "
    assert f["hidden"] is True and f["posts"] == 0 and f["focus"] is True and f["href"] == "/records/WikiPage/w1"
    assert got["second"] == {"chips": ["WIKI-1 · Faster plugin loading", "COMM-12 · Call back about the invoice"],
                             "text": "what about and "}
    assert got["again"]["chips"] == 2 and got["again"]["text"] == "what about and "
    assert got["escape"] == {"hidden": True, "prevented": True, "text": "what about and @zzz"}
    assert got["removed"]["chips"] == ["WIKI-1 · Faster plugin loading"]
    assert got["removed"]["label"] == "Remove WIKI-1 · Faster plugin loading"
    assert len(got["posts"]) == 1 and got["posts"][0]["url"] == f"/api/chats/{CID}/messages"
    assert got["posts"][0]["body"] == '{"body":"Summarise them","attach":["WikiPage/w1"]}'
    assert got["after"] == {"chips": 0, "tray": True, "text": ""}
    assert got["page"] <= 0


def test_a_sent_message_shows_each_attachment_as_a_chip_or_says_why_it_was_not_added():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelectorAll(".chat-msg").length >= 2, "the messages");
    const li = [...document.querySelectorAll(".chat-attached.sent li")];
    out.chips = li.map((c) => ({ text: c.textContent, refused: c.classList.contains("refused"), href: (c.querySelector("a") || {}).href ? c.querySelector("a").getAttribute("href") : null }));
    out.unsafe = { img: !!document.querySelector(".cp-col img"), injected: !!window.injected };
    out.label = document.querySelector(".chat-attached.sent").getAttribute("aria-label");
    out.page = scrollsSideways();
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    got = _page(script, 390, 844, messages=SENT)
    assert got["chips"] == [
        {"text": "WIKI-1 · Faster plugin loading", "refused": False, "href": "/records/WikiPage/w1"},
        {"text": "Observation/o9Not added: Observation/o9 is not one you and Dr. Amara may both read", "refused": True, "href": None},
        {"text": "<img src=x onerror=window.injected=1>", "refused": False, "href": None}]
    assert got["unsafe"] == {"img": False, "injected": False} and got["label"] == "Attached to this message"
    assert got["page"] <= 0


def test_an_agent_that_answers_from_documents_offers_no_picker_and_the_meter_says_what_was_left_out_or_cut():
    script = COMPOSE.split("    // a mail address")[0].replace("out.start = {", "out.start0 = {") + """
    typeIn("what about @fast");
    await wait(450);
    out.closed = { asked: (window.asked || []).length, hidden: menu().hidden };
    out.meter = document.querySelector(".chat-context").textContent;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    got = _page(script, 1024, 768, canAttach=False, context={
        "used": 90000, "window": 100000, "model": "x", "trimmed": ["attached", "cut"], "source": "estimate"})
    assert got["closed"] == {"asked": 0, "hidden": True}
    assert "earlier attachments not repeated" in got["meter"] and "attached text cut to fit" in got["meter"]
