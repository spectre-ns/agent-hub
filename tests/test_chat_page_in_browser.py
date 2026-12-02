"""The full-window chat, and the parts of a message, laid out in headless Chrome at a wide desktop, a laptop and a
phone. The page, the panel and their script are the real ones; only the hub's answers are stubbed (as in
tests/test_chat_layout_in_browser.py), so the stubs can carry the parts the feature branches produce: a drafted change
(``draft``) and the sources an answer used (``sources``).

What it holds to: the page never scrolls sideways; the draft card and its diff stay inside their box (the diff wraps, and
scrolls inside the card, never the page); Propose asks for a note, posts to the contract's address and swaps the card
for the part the hub sends back; only a draft with no problems has Propose and Discard; Escape and the keys work; the
empty states read; and nothing a model or a document says becomes markup, a link only http, https or a path here.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

import html as htmllib
import json
import os
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import UNTIL_JS
from nova.web import assets
from nova.web.chat_pages import ChatPages
from test_wiki_editor import _chrome

CID = "ch-0123456789ab"
LONG = "Z" * 220
URL = "https://example.com/" + "a1b2c3d4e5f6/" * 12 + "x" * 80
DIFF = ("--- workflow/bug (in force)\n+++ workflow/bug (drafted)\n@@ -1,4 +1,9 @@\n [[state]]\n id = \"open\"\n"
        "+[[state]]\n+id = \"blocked\"\n+title = \"" + LONG + " and a title with many words so it must wrap rather than run on\"\n"
        "+to = \"" + URL + "\"\n-[[edge]]\n-to = \"closed\"\n" + "\n".join(f" line {i}" for i in range(40)))


def part(state="drafted", problems=(), **more):
    return {"kind": "draft", "id": "df-0123456789ab", "what": "workflow", "target": "bug",
            "title": "Add a 'blocked' state " + LONG, "summary": "Bugs can be parked as Blocked. " + LONG,
            "diff": DIFF, "problems": list(problems), "state": state,
            "proposal": "/workflows/bug/proposals/3" if state == "proposed" else "", **more}


SOURCES = {"kind": "sources", "items": [
    {"ref": "Document/d1", "title": "Release process", "href": "/records/Document/d1", "where": "p. 3"},
    {"ref": "Wiki/w2", "title": LONG, "href": URL, "where": "heading: " + LONG},
    {"ref": "Wiki/w3", "title": "<img src=x onerror=\"window.injected=1\">", "href": "javascript:window.injected=1"},
    {"ref": "Wiki/w4", "title": "Protocol relative", "href": "//evil.example/x"}]}

MESSAGES = [
    {"id": "cm-1", "n": 1, "role": "person", "body": "Add a blocked state"},
    {"id": "cm-2", "n": 2, "role": "agent", "body": "Here is the change, and where I looked.\n\n| a | b |\n|---|---|\n| 1 | 2 |",
     "parts": [part(), SOURCES, {"kind": "unknown", "x": "<img src=x onerror=window.injected=1>"}, "junk", None]},
    {"id": "cm-3", "n": 3, "role": "agent", "body": "This one has problems.",
     "parts": [part("invalid", ["states: 'blocked' has no edge out of it <b>x</b>", LONG])]},
    {"id": "cm-4", "n": 4, "role": "agent", "body": "A draft with a problem and a state that would otherwise offer Propose.",
     "parts": [part("drafted", ["still wrong"])]},
    {"id": "cm-5", "n": 5, "role": "agent", "body": "Filed.", "parts": [part("proposed")]},
    {"id": "cm-6", "n": 6, "role": "agent", "body": "Gone.", "parts": [part("withdrawn")]},
]
CHATS = [{"id": CID, "agent": "a1", "title": "A conversation " + LONG, "agent_name": "Config assistant",
          "updated_at": "2026-12-02T10:00:00Z"},
         {"id": "ch-aaaaaaaaaaaa", "agent": "a2", "title": "Another", "agent_name": "Researcher", "updated_at": "2026-12-01T10:00:00Z"}]
AGENTS = [{"id": "a1", "name": "Config assistant", "title": "", "about": "Drafts changes to how this practice is set up. " + LONG,
           "kinds": [{"id": "configuration", "label": "Configuration"}]},
          {"id": "a2", "name": "Researcher", "title": "Reads the web", "about": "Reads the web",
           "kinds": [{"id": "internet", "label": "Internet"}]},
          {"id": "a3", "name": "Policy docs", "title": "", "about": "Answers from chosen documents",
           "kinds": [{"id": "documents", "label": "Documents"}]}]
FACTS = {"id": "a1", "name": "Config assistant", "title": "", "kinds": AGENTS[0]["kinds"], "may": ["Reads the records you may read."],
         "skills": ["Draft a change"], "sources": 3, "href": "/team/a1"}

# the hub's answers, in place before the app's own script runs (the page asks for its conversations as it loads)
PRE = """
const CFG = %s;
window.posts = [];
const json = (x, ok = true, status = 200) => Promise.resolve({ ok, status, json: () => Promise.resolve(x) });
window.fetch = (url, opts) => {
  url = String(url);
  if (opts && opts.method === "POST") {
    window.posts.push({ url, body: opts.body });
    if (/\\/messages$/.test(url)) { window.turn = 1; return json({ message: { n: 99, role: "person", body: "hi" } }); }
    const keepOn = /\\/messages\\/([^/]+)\\/keep-on$/.exec(url);
    if (keepOn && CFG.keepFail) return json({ error: "there is no record " + JSON.parse(opts.body).to }, false, 404);
    if (keepOn) return json({ part: { kind: "kept", how: "comment", ref: "WikiPage/w1", label: "WIKI-1 \u00b7 A page",
                                      href: "/records/WikiPage/w1", at: "2026-12-02T10:00:00Z" } });
    const m = /drafts\\/([^/]+)\\/(propose|discard)$/.exec(url);
    if (m && CFG.fail) return json({ error: "That draft is no longer valid" }, false, 422);
    if (m) return json(Object.assign({}, CFG.draft, { state: m[2] === "propose" ? "proposed" : "withdrawn",
                                                       proposal: m[2] === "propose" ? "/workflows/bug/proposals/9" : "" }));
    return json({ chat: { id: CFG.cid } });
  }
  if (url.startsWith("/api/chats/")) {
    if (CFG.cid && !url.includes(CFG.cid)) return json({ error: "there is no such conversation" }, false, 404);
    const more = [];
    let busy = false;
    if (window.turn === 1) { window.turn = 2; busy = true; }
    else if (window.turn === 2) { window.turn = 3; more.push({ n: 90, role: "tool", tool: "read", line: "Read PRJ-1", body: "x" }, { n: 91, role: "agent", body: "All **done** now." }); }
    return json({ chat: { id: CFG.cid, agent: "a1", agent_name: "Config assistant", title: "A conversation", busy,
                         resources: [{ ref: "Project/x", how: "read", label: "PRJ-1 · A project", href: "/records/Project/x" }],
                         agent_facts: CFG.facts, keep: CFG.keep || [] }, messages: window.turn ? more : CFG.messages });
  }
  return json({ agents: CFG.agents, chats: CFG.chats });
};
"""
SCRIPT = UNTIL_JS + """
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
const page = document.querySelector("[data-chat-page]");
const scrollsSideways = () => document.documentElement.scrollWidth - document.documentElement.clientWidth;
const outsiders = (root, box) => [...root.querySelectorAll("*")].filter((el) => el.getClientRects().length &&
  (el.getBoundingClientRect().right > box.getBoundingClientRect().right + 1 || el.getBoundingClientRect().left < box.getBoundingClientRect().left - 1))
  .map((el) => el.tagName + "." + el.className);
"""

PAGE = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-agent"), "the picker");
    out.picker = { agents: document.querySelectorAll(".cp-agent").length, chips: [...document.querySelectorAll(".cp-chip")].map((c) => c.textContent),
                   spill: outsiders(document.querySelector(".cp-pick"), document.querySelector(".cp-col")), page: scrollsSideways() };
    out.rail = { groups: [...document.querySelectorAll(".cp-group")].map((g) => g.textContent),
                 spill: outsiders(document.querySelector(".cp-rail-list"), document.querySelector(".cp-rail")) };
    document.querySelector(".cp-item").click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    await wait(100);
    const col = document.querySelector(".cp-col"), cards = [...document.querySelectorAll(".chat-draft")];
    out.url = location.pathname;
    out.cards = cards.map((c) => ({ state: c.className.replace("chat-draft ", ""), buttons: [...c.querySelectorAll(".chat-draft-actions > .chat-draft-row button")].map((b) => b.textContent),
                                    spill: outsiders(c, col), diffOpen: c.querySelector("details").open }));
    out.diffs = [...document.querySelectorAll("pre.chat-diff")].map((p) => ({ x: p.scrollWidth - p.clientWidth, scroll: p.scrollHeight > p.clientHeight, focusable: p.tabIndex === 0 }));
    out.sources = { n: document.querySelectorAll(".chat-sources li").length, links: [...document.querySelectorAll(".chat-sources a")].map((a) => a.getAttribute("href")),
                    spill: outsiders(document.querySelector(".chat-sources"), col) };
    out.unsafe = { img: !!document.querySelector(".cp-col img, .cp-side img"), injected: !!window.injected, b: !!document.querySelector(".chat-draft-problems b"),
                   js: [...document.querySelectorAll("a")].some((a) => /^(javascript|data):/i.test(a.getAttribute("href") || "")) };
    out.col = { right: col.getBoundingClientRect().right - document.querySelector(".cp-scroll").getBoundingClientRect().right, width: col.getBoundingClientRect().width };
    out.side = { spill: outsiders(document.querySelector(".cp-side"), document.querySelector(".cp-side")), open: page.dataset.details };
    out.page = scrollsSideways();
    out.dockOnPage = !!document.querySelector("[data-chat-dock]");
    // Propose: a note is asked for, Escape puts it away, the post goes to the contract's address
    const first = cards[0];
    first.querySelector(".chat-draft-actions > .chat-draft-row .btn.primary").click();
    const note = first.querySelector("input[name=note]");
    out.noteFocus = document.activeElement === note;
    note.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    out.escaped = first.querySelector(".chat-draft-form").hidden && document.activeElement.textContent === "Propose";
    first.querySelector(".chat-draft-actions > .chat-draft-row .btn.primary").click();
    note.value = "Blocked is real";
    first.querySelector(".chat-draft-form").requestSubmit();
    await until(() => window.posts.length, "the propose post");
    await until(() => document.querySelectorAll(".chat-state.proposed").length > 1, "the swapped card");
    out.posts = window.posts.slice();
    out.proposed = { links: [...document.querySelectorAll(".chat-draft.proposed .chat-draft-note a")].map((a) => a.getAttribute("href")),
                     focus: document.activeElement.className };
    // Discard on the next drafted card is not offered (it has a problem); discard the first one's twin by hand
    const lone = Object.assign({}, CFG.draft);
    out.discardOffered = [...document.querySelectorAll(".chat-draft")].filter((c) => c.querySelector(".chat-draft-actions")).length;
    // Enter and Shift+Enter in the composer
    const t = document.querySelector("#cp-text");
    const enter = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
    const shift = new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true });
    t.dispatchEvent(shift); t.dispatchEvent(enter);
    out.keys = { shiftPrevented: shift.defaultPrevented, enterPrevented: enter.defaultPrevented };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def _doc(script: str, body: str, cfg: dict) -> str:
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'>"
            "<style>" + assets.CSS + "</style><body><main class=bleed>" + body + "<pre id=out></pre></main><script>"
            "const out = {}; const say = () => { document.getElementById('out').textContent = JSON.stringify(out); };"
            "window.onerror = (m, u, l) => { out.error = String(m) + ' @' + l; say(); };"
            + PRE % json.dumps(cfg).replace("</", "<\\/") + "</script><script>"
            + assets.JS.replace("</script", "<\\/script") + "</script><script>"
            "window.addEventListener('load', () => {" + script + "});</script></body>")


def _run(doc: str, width: int, height: int, path: str = "/chat?new=1") -> dict:
    """The page ``doc`` served at ``path`` on a local port (so the script's history calls work as on the real site)."""
    exe = _chrome()
    if not exe:
        pytest.skip("no headless Chrome here")

    class One(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = doc.encode() if not self.path.startswith("/favicon") else b""
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), One)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            if os.environ.get("NOVA_TEST_CHROME_LIBS"):
                env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
            try:
                ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/u",
                                      f"--window-size={width},{height}", "--virtual-time-budget=8000", "--dump-dom",
                                      f"http://127.0.0.1:{server.server_port}{path}"],
                                     capture_output=True, text=True, timeout=90, env=env)
            except (OSError, subprocess.TimeoutExpired) as exc:
                pytest.skip(f"Chrome did not run: {exc}")
    finally:
        server.shutdown()
    if ran.returncode != 0 or '<pre id="out">' not in ran.stdout:
        pytest.skip("Chrome did not run: " + ran.stderr[-300:])
    got = json.loads(htmllib.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0]))
    assert "error" not in got, got["error"]
    return got


def _page(width: int, height: int, **more) -> dict:
    cfg = {"cid": CID, "messages": MESSAGES, "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part(), **more}
    body = ChatPages._chat_page_html(None, True, "pick")
    return _run(_doc(PAGE, body, cfg), width, height)


@pytest.mark.parametrize("width,height", [(1440, 900), (1024, 768), (390, 844)])
def test_the_page_and_its_cards_sit_inside_their_boxes_and_nothing_scrolls_sideways(width, height):
    got = _page(width, height)
    assert got["picker"]["agents"] == 3 and got["picker"]["spill"] == [] and got["picker"]["page"] <= 0
    assert got["picker"]["chips"] == ["Configuration", "Internet", "Documents"]
    assert got["rail"]["groups"] == ["Config assistant", "Researcher"] and got["rail"]["spill"] == []
    assert got["page"] <= 0, f"the page scrolls sideways by {got['page']}px"
    assert got["url"] == f"/chat/{CID}"
    for card in got["cards"]:
        assert card["spill"] == [], card
    for d in got["diffs"]:
        assert d["x"] <= 0, "a diff scrolls sideways"
        assert d["focusable"]
    assert any(d["scroll"] for d in got["diffs"]), "a long diff scrolls inside its card"
    assert got["sources"]["spill"] == [] and got["side"]["spill"] == []
    assert got["col"]["right"] <= 1 and got["col"]["width"] <= 42 * 16 + 48 + 1  # a readable measure
    assert got["dockOnPage"] is False
    if width < 640:
        assert got["col"]["width"] <= width


def test_only_a_draft_with_no_problems_offers_propose_and_discard():
    got = _page(1024, 768)
    states = [(c["state"], c["buttons"]) for c in got["cards"]]
    assert states[0] == ("drafted", ["Propose", "Discard"])
    assert states[1][0] == "invalid" and states[1][1] == []
    assert states[2][0] == "drafted" and states[2][1] == []  # a problem found: nothing to propose
    assert states[3] == ("proposed", []) and states[4] == ("withdrawn", [])
    assert [c["diffOpen"] for c in got["cards"]][:1] == [True]  # a fresh draft shows its change


def test_propose_asks_for_a_note_posts_to_the_contract_s_address_and_draws_what_came_back():
    got = _page(1440, 900)
    assert got["noteFocus"] is True and got["escaped"] is True
    assert got["posts"] == [{"url": f"/api/chats/{CID}/drafts/df-0123456789ab/propose",
                             "body": json.dumps({"note": "Blocked is real"}, separators=(",", ":"))}]
    assert got["proposed"]["links"][0] == "/workflows/bug/proposals/9" and got["proposed"]["focus"] == "chat-draft-title"
    assert got["keys"] == {"shiftPrevented": False, "enterPrevented": True}


def test_nothing_a_model_or_a_document_says_becomes_markup_or_a_script_link():
    got = _page(1024, 768)
    assert got["unsafe"] == {"img": False, "injected": False, "b": False, "js": False}
    hrefs = got["sources"]["links"]
    assert "/records/Document/d1" in hrefs and not any(h.startswith(("javascript", "//")) for h in hrefs)
    assert got["sources"]["n"] == 4  # the unsafe ones are still listed, as text


def test_a_refused_propose_is_said_on_the_card_and_keeps_it():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelector(".chat-draft-row"), "the card");
    const card = document.querySelector(".chat-draft");
    card.querySelector(".chat-draft-actions > .chat-draft-row .btn.primary").click();
    card.querySelector("input[name=note]").value = "why";
    card.querySelector(".chat-draft-form").requestSubmit();
    await until(() => card.querySelector(".chat-problem"), "the refusal");
    out.said = card.querySelector(".chat-problem").textContent;
    out.still = !!document.querySelector(".chat-state.drafted") && !card.querySelector("input[name=note]").disabled;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    cfg = {"cid": CID, "messages": MESSAGES[:2], "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part(), "fail": True}
    got = _run(_doc(script, ChatPages._chat_page_html(None, False, "list"), cfg), 1024, 768, "/chat")
    assert got["said"] == "That draft is no longer valid" and got["still"] is True


def test_the_empty_states_read_and_a_conversation_that_is_not_there_says_so():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-empty"), "the empty rail");
    out.rail = document.querySelector(".cp-rail-list").innerText;
    out.pick = document.querySelector(".cp-pick").innerText;
    out.newAgent = !!document.querySelector(".cp-empty.big a[href='/agents/new']");
    out.page = scrollsSideways();
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    for owner in (False, True):
        cfg = {"cid": CID, "messages": [], "chats": [], "agents": [], "facts": FACTS, "draft": part()}
        got = _run(_doc(script, ChatPages._chat_page_html(None, owner, "pick"), cfg), 390, 844)
        assert "No conversations yet" in got["rail"] and "no agent you may talk with" in got["pick"].lower()
        assert got["newAgent"] is owner and got["page"] <= 0


def test_a_deep_link_to_a_conversation_that_is_not_there_says_so_and_offers_the_way_back():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-empty.big"), "the message");
    out.said = document.querySelector(".cp-col").innerText;
    out.composer = document.querySelector(".cp-say").hidden;
    out.back = document.querySelector(".cp-col a").getAttribute("href");
    out.page = scrollsSideways();
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    cfg = {"cid": CID, "messages": [], "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part()}
    got = _run(_doc(script, ChatPages._chat_page_html("ch-ffffffffffff", False, "chat"), cfg), 390, 844, "/chat/ch-ffffffffffff")
    assert "not available" in got["said"] and got["composer"] is True and got["back"] == "/chat" and got["page"] <= 0


def test_the_dock_draws_the_same_parts_in_compact_form():
    script = SCRIPT + """
(async () => {
  try {
    document.querySelector(".chat-fab").click();
    await until(() => document.querySelector(".chat-pick"), "the list");
    out.link = document.querySelector(".chat-full").getAttribute("href");
    [...document.querySelectorAll(".chat-pick")].find((b) => b.textContent.includes("A conversation")).click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    const body = document.querySelector(".chat-body");
    out.link2 = document.querySelector(".chat-full").getAttribute("href");
    out.compact = document.querySelectorAll(".chat-draft.compact").length;
    out.sourcesFolded = document.querySelector(".chat-sources").tagName;
    out.diffOpen = document.querySelector(".chat-draft details").open;
    document.querySelectorAll(".chat-panel details").forEach((d) => { d.open = true; });
    out.spill = outsiders(body, body);
    out.body = body.scrollWidth - body.clientWidth;
    out.page = scrollsSideways();
    out.injected = !!window.injected;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    dock = ChatPages.chat_dock(object(), {"kind": "person", "id": "p"})
    cfg = {"cid": CID, "messages": MESSAGES, "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part()}
    for width, height in ((1440, 900), (390, 844)):
        got = _run(_doc(script, dock, cfg), width, height, "/board")
        assert got["link"] == "/chat" and got["link2"] == f"/chat/{CID}"
        assert got["compact"] >= 4 and got["sourcesFolded"] == "DETAILS" and got["diffOpen"] is False
        assert got["spill"] == [] and got["body"] <= 0 and got["page"] <= 0 and got["injected"] is False


def test_a_finished_answer_is_announced_once_and_not_every_tool_line():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    const live = document.querySelector("[data-chat-announce]");
    out.region = { role: live.getAttribute("role"), live: live.getAttribute("aria-live"), before: live.textContent };
    document.querySelector("#cp-text").value = "go";
    document.querySelector(".cp-say").requestSubmit();
    await until(() => live.textContent, "the announcement");
    out.said = live.textContent;
    out.liveInLog = !!document.querySelector(".chat-log[aria-live], .chat-log [aria-live], .cp-col[aria-live]");
    out.tools = document.querySelectorAll(".chat-msg.tool").length;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    cfg = {"cid": CID, "messages": MESSAGES[:2], "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part()}
    got = _run(_doc(script, ChatPages._chat_page_html(None, False, "list"), cfg), 1024, 768, "/chat")
    assert got["region"] == {"role": "status", "live": "polite", "before": ""}
    assert got["said"] == "Config assistant answered: All done now."  # once, the words of the answer; not the tool line
    assert got["liveInLog"] is False and got["tools"] >= 1
    assert "data-chat-announce" in ChatPages.chat_dock(object(), {"kind": "person", "id": "p"})


# ---- keeping an answer (nova/keep.py): the bar under an agent's answer, in the page and in the dock
KEEP_TYPES = [{"type": "WikiPage", "label": "Wiki page", "phrase": "a wiki page", "href": "/records/WikiPage/new"},
              {"type": "SOP", "label": "SOP", "phrase": "an SOP", "href": "/records/SOP/new"}]
KEPT_NEW = {"kind": "kept", "how": "new", "ref": "WikiPage/w9", "label": "WIKI-9 \u00b7 Nova", "href": "/records/WikiPage/w9",
            "at": "2026-12-02T10:00:00Z"}
KEPT_UNSAFE = {"kind": "kept", "how": "comment", "ref": "Story/x", "label": "STY-1", "href": "javascript:window.injected=1",
               "at": "2026-12-02T10:00:00Z"}
KEEP_MESSAGES = [
    {"id": "cm-1", "n": 1, "role": "person", "body": "Write up Nova"},
    {"id": "cm-2", "n": 2, "role": "tool", "tool": "read", "line": "Read PRJ-1", "body": "x"},
    {"id": "cm-3", "n": 3, "role": "agent", "body": "# Nova\n\nA platform. " + LONG, "parts": [KEPT_NEW, KEPT_UNSAFE]},
    {"id": "cm-4", "n": 4, "role": "agent", "body": "I can't answer this: my model did not answer.", "error": True},
    {"id": "cm-5", "n": 5, "role": "agent", "body": "   "},
]
KEEP_CFG = {"cid": CID, "messages": KEEP_MESSAGES, "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part(),
            "keep": KEEP_TYPES}
KEEP_PAGE = SCRIPT + """
const bar = () => document.querySelector(".chat-keep");
const toggle = () => [...bar().querySelectorAll("button")].find((b) => b.textContent.startsWith("Keep on a record"));
const writeUp = () => [...bar().querySelectorAll("button")].find((b) => b.textContent === "Ask for a write-up");
const kept = () => [...document.querySelectorAll(".chat-kept")].map((p) => ({ text: p.textContent, links: [...p.querySelectorAll("a")].map((a) => a.getAttribute("href")) }));
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    out.bars = [...document.querySelectorAll(".chat-msg")].map((m) => ({ role: m.className, bar: !!m.querySelector(".chat-keep") }));
    out.links = [...bar().querySelectorAll("a[data-modal]")].map((a) => [a.textContent, a.getAttribute("href")]);
    out.kept = kept();
    out.unsafe = { injected: !!window.injected, js: [...document.querySelectorAll("a")].some((a) => /^(javascript|data):/i.test(a.getAttribute("href") || "")) };
    out.spill = { page: scrollsSideways(), bar: outsiders(bar(), SCROLL()) };
    // the form opens on the button, with focus in the key box; Escape puts it away and the focus returns
    const t = toggle();
    out.closed = { expanded: t.getAttribute("aria-expanded"), hidden: bar().querySelector("form").hidden };
    t.click();
    const input = bar().querySelector("form input");
    out.opened = { expanded: t.getAttribute("aria-expanded"), hidden: bar().querySelector("form").hidden, focus: document.activeElement === input,
                   controls: t.getAttribute("aria-controls") === bar().querySelector("form").id };
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    out.escaped = { expanded: t.getAttribute("aria-expanded"), hidden: bar().querySelector("form").hidden, focus: document.activeElement === t };
    // an empty box is told, not posted
    t.click();
    bar().querySelector("form").requestSubmit();
    out.empty = { said: (bar().querySelector(".chat-problem") || {}).textContent, posts: window.posts.length };
    // posted to the contract's address, and the part that comes back is drawn above the bar
    input.value = " WIKI-1 ";
    bar().querySelector("form").requestSubmit();
    await until(() => kept().length === 3, "the new part");
    await wait(150);
    out.posts = window.posts.slice();
    out.after = { kept: kept(), closed: bar().querySelector("form").hidden, value: input.value, focus: document.activeElement === t,
                  problem: !!bar().querySelector(".chat-problem") };
    out.said = document.querySelector("[data-chat-announce]").textContent;
    // the write-up button fills the message box and sends nothing
    const text = document.querySelector("#cp-text"), sent = window.posts.length;
    writeUp().click();
    out.write = { value: text.value, focus: document.activeElement === text, posts: window.posts.length - sent };
    text.value = "Mine first";
    writeUp().click();
    out.again = text.value;
    out.page = scrollsSideways();
    say();
  } catch (e) { out.error = e.message; say(); }
})();
""".replace("ROOT()", "document.querySelector('.cp-col')").replace("SCROLL()", "document.querySelector('.cp-col')")


def _keep_page(width, height, script=KEEP_PAGE, **more):
    cfg = {**KEEP_CFG, **more}
    return _run(_doc(script, ChatPages._chat_page_html(None, False, "list"), cfg), width, height, "/chat")


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_the_keep_bar_is_under_an_agent_s_answer_only_and_stays_in_the_page(width, height):
    got = _keep_page(width, height)
    bars = [(" ".join(b["role"].split()[1:]), b["bar"]) for b in got["bars"]]
    assert bars == [("person", False), ("tool", False), ("agent", True), ("agent failed", False), ("agent", False)]
    assert got["spill"]["bar"] == [] and got["spill"]["page"] <= 0 and got["page"] <= 0


def test_the_keep_links_are_built_from_the_type_s_own_words_and_open_its_form_with_the_answer():
    got = _keep_page(1024, 768)
    assert got["links"] == [["Keep as a wiki page", "/records/WikiPage/new?answer=cm-3"],
                            ["Keep as an SOP", "/records/SOP/new?answer=cm-3"]]
    other = _keep_page(1024, 768, keep=[{"type": "Thing", "label": "Thing", "href": "/records/Thing/new"}])
    assert other["links"] == [["Keep as a thing", "/records/Thing/new?answer=cm-3"]]   # no phrase sent: built from the label
    none = _keep_page(1024, 768, keep=[])
    assert none["links"] == []                                                          # nothing to keep as: only the other two


def test_where_an_answer_went_is_drawn_through_the_safe_link_and_an_unsafe_address_is_plain_words():
    got = _keep_page(1024, 768)
    assert got["kept"][0] == {"text": "Kept as WIKI-9 \u00b7 Nova", "links": ["/records/WikiPage/w9"]}
    assert got["kept"][1] == {"text": "Kept as a comment on STY-1", "links": []}
    assert got["unsafe"] == {"injected": False, "js": False}


def test_keep_on_a_record_opens_by_the_button_and_the_keyboard_posts_and_swaps_in_the_part():
    got = _keep_page(1024, 768)
    assert got["closed"] == {"expanded": "false", "hidden": True}
    assert got["opened"] == {"expanded": "true", "hidden": False, "focus": True, "controls": True}
    assert got["escaped"] == {"expanded": "false", "hidden": True, "focus": True}
    assert got["empty"]["said"].startswith("Say which record") and got["empty"]["posts"] == 0
    assert got["posts"] == [{"url": f"/api/chats/{CID}/messages/cm-3/keep-on", "body": json.dumps({"to": "WIKI-1"}, separators=(",", ":"))}]
    assert got["after"] == {"kept": got["after"]["kept"], "closed": True, "value": "", "focus": True, "problem": False}
    assert got["after"]["kept"][-1] == {"text": "Kept as a comment on WIKI-1 \u00b7 A page", "links": ["/records/WikiPage/w1"]}
    assert "WIKI-1" in got["said"]


def test_a_refused_keep_on_is_said_in_the_form_and_adds_no_part():
    script = KEEP_PAGE.split("// the write-up")[0].split("// posted to the contract")[0] + """
    input.value = "NOPE-9";
    bar().querySelector("form").requestSubmit();
    await until(() => bar().querySelector(".chat-problem"), "the refusal");
    out.said = bar().querySelector(".chat-problem").textContent;
    out.still = { open: !bar().querySelector("form").hidden, kept: kept().length, value: input.value, enabled: !input.disabled };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    got = _keep_page(1024, 768, script=script, keepFail=True)
    assert got["said"] == "there is no record NOPE-9"
    assert got["still"] == {"open": True, "kept": 2, "value": "NOPE-9", "enabled": True}


def test_ask_for_a_write_up_fills_the_message_box_and_sends_nothing():
    got = _keep_page(1024, 768)
    w = got["write"]
    assert "# Title" in w["value"] and "## heading" in w["value"] and "Sources" in w["value"] and "full address" in w["value"]
    assert w["focus"] is True and w["posts"] == 0                                  # filled, never sent
    assert got["again"].startswith("Mine first\n\n") and "# Title" in got["again"]  # what was typed is kept


def test_the_dock_has_the_same_bar_and_the_write_up_fills_its_box():
    script = SCRIPT + """
(async () => {
  try {
    document.querySelector(".chat-fab").click();
    await until(() => document.querySelector(".chat-pick"), "the list");
    [...document.querySelectorAll(".chat-pick")].find((b) => b.textContent.includes("A conversation")).click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    const body = document.querySelector(".chat-body"), bar = document.querySelector(".chat-keep");
    out.bars = document.querySelectorAll(".chat-keep").length;
    out.links = [...bar.querySelectorAll("a[data-modal]")].map((a) => a.getAttribute("href"));
    out.kept = [...document.querySelectorAll(".chat-kept a")].map((a) => [a.getAttribute("href"), a.getAttribute("target")]);
    out.spill = { bar: outsiders(bar, body), body: body.scrollWidth - body.clientWidth, page: scrollsSideways() };
    [...bar.querySelectorAll("button")].find((b) => b.textContent === "Ask for a write-up").click();
    out.write = { value: document.querySelector("#chat-text").value.slice(0, 20), focus: document.activeElement.id, posts: window.posts.length };
    [...bar.querySelectorAll("button")].find((b) => b.textContent.startsWith("Keep on a record")).click();
    bar.querySelector("form input").value = "WIKI-1";
    bar.querySelector("form").requestSubmit();
    await until(() => document.querySelectorAll(".chat-kept").length === 3, "the new part");
    await wait(150);
    out.said = document.querySelector(".chat-panel [data-chat-announce]").textContent;
    out.newTab = [...document.querySelectorAll(".chat-kept a")].map((a) => a.getAttribute("target"));
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    dock = ChatPages.chat_dock(object(), {"kind": "person", "id": "p"})
    for width, height in ((1440, 900), (390, 844)):
        got = _run(_doc(script, dock, KEEP_CFG), width, height, "/board")
        assert got["bars"] == 1 and got["links"] == ["/records/WikiPage/new?answer=cm-3", "/records/SOP/new?answer=cm-3"]
        assert got["kept"] == [["/records/WikiPage/w9", "_blank"]]                  # the panel opens a record in a new tab
        assert got["spill"]["bar"] == [] and got["spill"]["body"] <= 0 and got["spill"]["page"] <= 0
        assert got["write"] == {"value": "Please write this up", "focus": "chat-text", "posts": 0}
        assert "WIKI-1" in got["said"] and got["newTab"] == ["_blank", "_blank"]


# ---- the join: a drafted change's card is drawn on the line of the tool that made it; the details of an agent that
# answers from documents list the sources the viewer may read and count the rest
TOOL_LINE = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the rail");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelector(".chat-msg.tool .chat-draft"), "the card on the tool line");
    const tool = document.querySelector(".chat-msg.tool");
    out.card = { inTool: !!tool.querySelector(".chat-draft"), buttons: [...tool.querySelectorAll(".chat-draft-actions > .chat-draft-row .btn")].map((b) => b.textContent),
                 sourcesOnTool: tool.querySelectorAll(".chat-sources").length, sourcesOnAnswer: document.querySelectorAll(".chat-msg.agent .chat-sources").length,
                 cards: document.querySelectorAll(".chat-draft").length };
    await until(() => document.querySelector(".cp-sources"), "the sources in the details");
    const box = document.querySelector(".cp-sources");
    out.docs = { items: [...box.querySelectorAll("li")].map((li) => li.textContent), hrefs: [...box.querySelectorAll("a")].map((a) => a.getAttribute("href")),
                 text: box.textContent, heading: [...document.querySelectorAll(".cp-sec h3")].map((h) => h.textContent) };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def test_a_card_is_drawn_on_its_tool_line_and_a_document_agent_lists_the_sources_the_viewer_may_read():
    facts = {**FACTS, "kinds": [{"id": "documents", "label": "Documents"}], "may": ["Answers only from the documents listed here."],
             "documents": {"items": [{"id": "record:Document/d1", "kind": "record", "label": "Controlled document: POL-001 Handling client data",
                                      "href": "/records/Document/d1", "documents": 1},
                                     {"id": "type:WikiPage", "kind": "type", "label": "All wiki pages", "href": "", "documents": 4},
                                     {"id": "x", "kind": "record", "label": "Bad link", "href": "javascript:window.injected=1", "documents": None}],
                           "hidden": 2}}
    tool = {"id": "cm-t", "n": 2, "role": "tool", "tool": "draft_change", "line": "Drafted a change to the workflow bug", "body": "Draft ok",
            "parts": [part()]}
    answer = {"id": "cm-a", "n": 3, "role": "agent", "body": "Drafted.", "parts": [SOURCES]}
    messages = [{"id": "cm-1", "n": 1, "role": "person", "body": "Add a blocked state"}, tool, answer]
    cfg = {"cid": CID, "messages": messages, "chats": CHATS, "agents": AGENTS, "facts": facts, "draft": part()}
    got = _run(_doc(TOOL_LINE, ChatPages._chat_page_html(None, True, "pick"), cfg), 1440, 900)
    assert "error" not in got, got
    assert got["card"]["inTool"] and got["card"]["buttons"] == ["Propose", "Discard"] and got["card"]["cards"] == 1
    assert got["card"]["sourcesOnTool"] == 0 and got["card"]["sourcesOnAnswer"] == 1
    assert got["docs"]["heading"].count("Its sources (5)") == 1                    # three listed and two more
    assert got["docs"]["items"][0].startswith("Controlled document: POL-001") and "1 document" in got["docs"]["items"][0]
    assert got["docs"]["hrefs"] == ["/records/Document/d1"]                         # a link that is not safe is text
    assert "2 more sources you may not read" in got["docs"]["text"]
