"""Deleting a conversation in the full-window chat, in headless Chrome (the real page and script, the hub's answers
stubbed as in tests/test_chat_page_in_browser.py).

What it holds to: each conversation in the list has Delete, and so has the open one's header; Delete asks first, in
words that say the messages go for good and what was kept stays; Cancel sends nothing; once confirmed, the page sends
``DELETE /api/chats/<id>``, the conversation leaves the list, and an open one that was deleted gives way to the list.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

from nova.web.chat_pages import ChatPages
from test_chat_page_in_browser import AGENTS, CHATS, CID, FACTS, MESSAGES, SCRIPT, _doc, _run, part

# DELETE is answered here, and the list the page asks for again no longer has what was deleted
STUB = """
const deletes = window.deletes = [];
const before = window.fetch;
window.fetch = (url, opts) => {
  url = String(url);
  if (opts && opts.method === "DELETE") {
    deletes.push(url);
    const id = url.split("/").pop();
    CFG.chats = CFG.chats.filter((c) => c.id !== id);
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ deleted: id, messages: 2 }) });
  }
  return before(url, opts);
};
const dialog = () => document.querySelector("dialog.modal[open]");
const rows = () => [...document.querySelectorAll(".cp-item-title")].map((t) => t.textContent);
"""

FROM_THE_LIST = SCRIPT + STUB + """
(async () => {
  try {
    await until(() => document.querySelectorAll(".cp-item-delete").length === 2, "a Delete on each conversation");
    out.before = rows();
    out.labels = [...document.querySelectorAll(".cp-item-delete")].map((b) => b.getAttribute("aria-label"));
    const other = () => [...document.querySelectorAll(".cp-items li")].find((li) => li.textContent.includes("Another"));
    other().querySelector(".cp-item-delete").click();
    await until(dialog, "the confirm");
    out.confirm = { title: dialog().querySelector("h2").textContent, body: dialog().querySelector(".modal-body").textContent,
                    buttons: [...dialog().querySelectorAll("button")].map((b) => b.textContent) };
    [...dialog().querySelectorAll("button")].find((b) => b.textContent === "Cancel").click();
    await until(() => !dialog(), "the confirm closing");
    await wait(100);
    out.afterCancel = { deletes: deletes.length, rows: rows() };
    other().querySelector(".cp-item-delete").click();
    await until(dialog, "the confirm again");
    [...dialog().querySelectorAll("button")].find((b) => b.textContent === "Delete").click();
    await until(() => rows().length === 1, "the list without it");
    out.deletes = deletes.slice();
    out.after = rows();
    out.focus = document.activeElement.className;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""

THE_OPEN_ONE = SCRIPT + STUB + """
(async () => {
  try {
    await until(() => document.querySelector(".chat-msg"), "the open conversation");
    const head = document.querySelector(".cp-delete");
    out.shown = !!head && head.getClientRects().length > 0;
    head.click();
    await until(dialog, "the confirm");
    [...dialog().querySelectorAll("button")].find((b) => b.textContent === "Delete").click();
    await until(() => location.pathname === "/chat" && rows().length === 1, "the list");
    out.deletes = deletes.slice();
    out.after = rows();
    out.view = page.dataset.view;
    out.headHidden = document.querySelector(".cp-delete").getClientRects().length === 0;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def _cfg() -> dict:
    return {"cid": CID, "messages": MESSAGES[:1], "chats": [dict(c) for c in CHATS], "agents": AGENTS, "facts": FACTS,
            "draft": part()}


def test_delete_from_the_list_asks_first_and_the_conversation_leaves_the_list():
    got = _run(_doc(FROM_THE_LIST, ChatPages._chat_page_html(None, False, "list"), _cfg()), 1440, 900, "/chat")
    assert len(got["before"]) == 2 and got["labels"][1] == "Delete Another"
    assert got["confirm"] == {"title": "Delete this conversation?",
                              "body": "Its messages are removed for good. Pages or comments kept from it stay.",
                              "buttons": ["Cancel", "Delete"]}
    assert got["afterCancel"] == {"deletes": 0, "rows": got["before"]}   # Cancel sends nothing
    assert got["deletes"] == ["/api/chats/ch-aaaaaaaaaaaa"]
    assert got["after"] == [got["before"][0]] and "Another" not in got["after"]
    assert "cp-new" in got["focus"]


def test_delete_from_the_open_conversation_goes_back_to_the_list():
    got = _run(_doc(THE_OPEN_ONE, ChatPages._chat_page_html(CID, False, "chat"), _cfg()), 1440, 900, f"/chat/{CID}")
    assert got["shown"]
    assert got["deletes"] == [f"/api/chats/{CID}"]
    assert got["after"] == ["Another"] and got["view"] == "list" and got["headHidden"]
