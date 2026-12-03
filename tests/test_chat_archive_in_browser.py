"""Archiving a conversation in the full-window chat, in headless Chrome (the real page and script, the hub's answers
stubbed as in tests/test_chat_page_in_browser.py).

What it holds to: each conversation in the list has Archive, and so has the open one's header; Archive asks first, in
words that say it leaves the list and Nova keeps it, with a plain (not danger) button; Cancel sends nothing; once
confirmed, the page posts ``/api/chats/<id>/archive`` and the conversation leaves the list; "Show archived", under the
list, shows it greyed with Restore, which posts ``/restore`` and brings it back; an open one that was archived gives
way to the list; and one opened by its address while archived is read only: a bar that says so, with Restore, and no
message box.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

from nova.web.chat_pages import ChatPages
from test_chat_page_in_browser import AGENTS, CHATS, CID, FACTS, MESSAGES, SCRIPT, _doc, _run, part

# archive and restore are answered here; the lists the page asks for again say where each conversation now is
STUB = r"""
const calls = window.calls = [];
window.shelf = [];
const before = window.fetch;
window.fetch = (url, opts) => {
  url = String(url);
  const m = /^\/api\/chats\/([^/]+)\/(archive|restore)$/.exec(url);
  if (m && opts && opts.method === "POST") {
    calls.push(url);
    const [, id, what] = m;
    if (what === "archive") { window.shelf.push(...CFG.chats.filter((c) => c.id === id)); CFG.chats = CFG.chats.filter((c) => c.id !== id); }
    else { CFG.chats.push(...window.shelf.filter((c) => c.id === id)); window.shelf = window.shelf.filter((c) => c.id !== id); }
    const gone = what === "archive" ? { at: "2026-12-02T10:00:00Z", by: "ethan" } : null;
    if (id === CFG.cid) CFG.openArchived = !!gone;
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ chat: { id, archived: gone } }) });
  }
  if (url === "/api/chats?archived=1")
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ agents: CFG.agents, chats: window.shelf }) });
  const got = before(url, opts);
  if (!url.startsWith("/api/chats/") || !CFG.openArchived) return got;
  return got.then((r) => ({ ...r, json: () => r.json().then((x) => (x.chat && (x.chat.archived = { at: "2026-12-02T10:00:00Z", by: "ethan" }), x)) }));
};
const dialog = () => document.querySelector("dialog.modal[open]");
const rows = () => [...document.querySelectorAll(".cp-items:not(.cp-archived-items) .cp-item-title")].map((t) => t.textContent);
const shelved = () => [...document.querySelectorAll(".cp-archived-items .cp-item-title")].map((t) => t.textContent);
const shown = (el) => !!el && el.getClientRects().length > 0;
"""

FROM_THE_LIST = SCRIPT + STUB + """
(async () => {
  try {
    await until(() => document.querySelectorAll(".cp-item-archive").length === 2, "an Archive on each conversation");
    out.before = rows();
    out.labels = [...document.querySelectorAll(".cp-item-archive")].map((b) => b.getAttribute("aria-label"));
    const other = () => [...document.querySelectorAll(".cp-items li")].find((li) => li.textContent.includes("Another"));
    other().querySelector(".cp-item-archive").click();
    await until(dialog, "the confirm");
    out.confirm = { title: dialog().querySelector("h2").textContent, body: dialog().querySelector(".modal-body").textContent,
                    buttons: [...dialog().querySelectorAll("button")].map((b) => b.textContent),
                    danger: !!dialog().querySelector("button.danger") };
    [...dialog().querySelectorAll("button")].find((b) => b.textContent === "Cancel").click();
    await until(() => !dialog(), "the confirm closing");
    await wait(100);
    out.afterCancel = { calls: calls.length, rows: rows() };
    other().querySelector(".cp-item-archive").click();
    await until(dialog, "the confirm again");
    [...dialog().querySelectorAll("button")].find((b) => b.textContent === "Archive").click();
    await until(() => rows().length === 1, "the list without it");
    out.archived = calls.slice();
    out.after = rows();
    out.focus = document.activeElement.className;
    out.shelfBefore = shelved();
    const show = document.querySelector(".cp-show-archived");
    out.show = { text: show.textContent, expanded: show.getAttribute("aria-expanded") };
    show.click();
    await until(() => shelved().length === 1, "the archived ones");
    out.shelf = shelved();
    out.hide = document.querySelector(".cp-show-archived").textContent;
    out.grey = getComputedStyle(document.querySelector(".cp-archived-items .cp-item")).opacity;
    document.querySelector(".cp-item-restore").click();
    await until(() => rows().length === 2, "the list with it again");
    out.restored = { calls: calls.slice(), rows: rows(), shelf: shelved() };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""

THE_OPEN_ONE = SCRIPT + STUB + """
(async () => {
  try {
    await until(() => document.querySelector(".chat-msg"), "the open conversation");
    const head = document.querySelector(".cp-archive");
    out.shown = shown(head) && head.textContent === "Archive";
    head.click();
    await until(dialog, "the confirm");
    [...dialog().querySelectorAll("button")].find((b) => b.textContent === "Archive").click();
    await until(() => location.pathname === "/chat" && rows().length === 1, "the list");
    out.archived = calls.slice();
    out.after = rows();
    out.view = page.dataset.view;
    out.headHidden = !shown(document.querySelector(".cp-archive"));
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""

BY_ITS_ADDRESS = SCRIPT + STUB + """
(async () => {
  try {
    // the page loaded before these answers were in place: it opens the address again, now that it is archived
    await until(() => document.querySelector(".chat-msg"), "the page");
    CFG.openArchived = true;
    for (const to of ["/chat", "/chat/" + CFG.cid]) { history.pushState({}, "", to); window.dispatchEvent(new PopStateEvent("popstate")); await wait(50); }
    await until(() => document.querySelector(".chat-msg") && shown(document.querySelector(".cp-archived-bar")), "the archived conversation", 150);
    const bar = document.querySelector(".cp-archived-bar");
    out.bar = bar.querySelector("p").textContent;
    out.form = shown(document.querySelector(".cp-say"));
    out.head = shown(document.querySelector(".cp-archive"));
    bar.querySelector("button").click();
    await until(() => shown(document.querySelector(".cp-say")), "the message box again", 150);
    out.calls = calls.slice();
    out.barAfter = shown(document.querySelector(".cp-archived-bar"));
    out.headAfter = shown(document.querySelector(".cp-archive"));
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def _cfg(**more) -> dict:
    return {"cid": CID, "messages": MESSAGES[:1], "chats": [dict(c) for c in CHATS], "agents": AGENTS, "facts": FACTS,
            "draft": part(), **more}


def test_archive_from_the_list_asks_first_and_show_archived_brings_it_back():
    got = _run(_doc(FROM_THE_LIST, ChatPages._chat_page_html(None, False, "list"), _cfg()), 1440, 900, "/chat")
    assert "error" not in got, got.get("error")
    assert len(got["before"]) == 2 and got["labels"][1] == "Archive Another"
    assert got["confirm"] == {"title": "Archive this conversation?",
                              "body": "It leaves your list. Nova keeps it, and a record of what the agent read in it, "
                                      "for the practice.",
                              "buttons": ["Cancel", "Archive"], "danger": False}
    assert got["afterCancel"] == {"calls": 0, "rows": got["before"]}   # Cancel sends nothing
    assert got["archived"] == ["/api/chats/ch-aaaaaaaaaaaa/archive"]
    assert got["after"] == [got["before"][0]] and "Another" not in got["after"]
    assert "cp-new" in got["focus"]
    assert got["shelfBefore"] == [] and got["show"] == {"text": "Show archived", "expanded": "false"}
    assert got["shelf"] == ["Another"] and got["hide"] == "Hide archived" and float(got["grey"]) < 1
    assert got["restored"] == {"calls": ["/api/chats/ch-aaaaaaaaaaaa/archive", "/api/chats/ch-aaaaaaaaaaaa/restore"],
                               "rows": got["before"][:1] + ["Another"], "shelf": []}


def test_archive_from_the_open_conversation_goes_back_to_the_list():
    got = _run(_doc(THE_OPEN_ONE, ChatPages._chat_page_html(CID, False, "chat"), _cfg()), 1440, 900, f"/chat/{CID}")
    assert "error" not in got, got.get("error")
    assert got["shown"]
    assert got["archived"] == [f"/api/chats/{CID}/archive"]
    assert got["after"] == ["Another"] and got["view"] == "list" and got["headHidden"]


def test_an_archived_conversation_opened_by_its_address_is_read_only_until_restored():
    got = _run(_doc(BY_ITS_ADDRESS, ChatPages._chat_page_html(CID, False, "chat"), _cfg()),
               1440, 900, f"/chat/{CID}")
    assert "error" not in got, got.get("error")
    assert got["bar"] == "This conversation is archived. Restore it to continue."
    assert not got["form"] and not got["head"]
    assert got["calls"] == [f"/api/chats/{CID}/restore"]
    assert not got["barAfter"] and got["headAfter"]
