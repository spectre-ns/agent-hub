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
    if (keepOn && CFG.keepFail) return json({ error: "No record has the key \u201c" + JSON.parse(opts.body).to + "\u201d. A record's key is at the top of its page." }, false, 404);
    if (keepOn && CFG.slow) return new Promise((ok) => setTimeout(() => { window.slowDone = true; ok({ ok: true, status: 200, json: () => Promise.resolve({ part: { kind: "kept", how: "comment", ref: "WikiPage/w1", label: "WIKI-1 \u00b7 A page", href: "/records/WikiPage/w1", at: "2026-12-02T10:00:00Z" } }) }); }, 300));
    if (keepOn) return json({ part: { kind: "kept", how: "comment", ref: "WikiPage/w1", label: "WIKI-1 \u00b7 A page",
                                      href: "/records/WikiPage/w1", at: "2026-12-02T10:00:00Z" } });
    const m = /drafts\\/([^/]+)\\/(propose|discard)$/.exec(url);
    if (m && CFG.fail) return json({ error: "That draft is no longer valid" }, false, 422);
    if (m) return json(Object.assign({}, CFG.draft, { state: m[2] === "propose" ? "proposed" : "withdrawn",
                                                       proposal: m[2] === "propose" ? "/workflows/bug/proposals/9" : "" }));
    return json({ chat: { id: CFG.cid } });
  }
  if (url.startsWith("/api/links/suggest")) { window.asked = (window.asked || []).concat(url); return json({ records: CFG.suggest || [] }); }
  if (url.startsWith("/records/")) {  // the create form a keep link opens in a dialog
    return Promise.resolve({ ok: true, status: 200, redirected: false, url, text: () => Promise.resolve("<main><h1>New wiki page</h1><form data-modal-body method=post action=/records/WikiPage><input name=title><button>Create</button></form></main>") });
  }
  if (url.startsWith("/api/chats/")) {
    if (CFG.cid && !url.includes(CFG.cid)) return json({ error: "there is no such conversation" }, false, 404);
    const more = [];
    let busy = false;
    if (window.turn === 1) { window.turn = 2; busy = true; }
    else if (window.turn === 2) { window.turn = 3; more.push({ n: 90, role: "tool", tool: "read", line: "Read PRJ-1", body: "x" }, { n: 91, role: "agent", body: "All **done** now." }); }
    return json({ chat: { id: CFG.cid, agent: "a1", agent_name: "Config assistant", title: "A conversation", busy,
                         resources: [{ ref: "Project/x", how: "read", label: "PRJ-1 · A project", href: "/records/Project/x" }],
                         agent_facts: CFG.facts, keep: CFG.keep || [], context: CFG.context || null, can_attach: CFG.canAttach }, messages: window.turn ? more : CFG.messages });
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
            # on a loaded machine (the whole suite in shards) Chrome may dump the page before its script has written
            # what it saw: an empty result is run again, up to three times; a script that fails still says so
            for attempt in range(3):
                try:
                    ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox",
                                          f"--user-data-dir={tmp}/u{attempt}", f"--window-size={width},{height}",
                                          f"--virtual-time-budget={8000 * (attempt + 1)}", "--dump-dom",
                                          f"http://127.0.0.1:{server.server_port}{path}"],
                                         capture_output=True, text=True, timeout=90, env=env)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    pytest.skip(f"Chrome did not run: {exc}")
                if ran.returncode != 0 or '<pre id="out">' not in ran.stdout:
                    pytest.skip("Chrome did not run: " + ran.stderr[-300:])
                said = htmllib.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0])
                if said.strip():
                    break
    finally:
        server.shutdown()
    assert said.strip(), "the page's script wrote nothing in three runs"
    got = json.loads(said)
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
    {"id": "cm-6", "n": 6, "role": "agent", "body": "Which space should it go under?"},
]
SUGGEST = [{"target": "WIKI-1", "words": "Faster plugin loading", "about": "Wiki page \u00b7 WIKI-1"},
           {"target": "WIKI-2", "words": "Faster start", "about": "Wiki page \u00b7 WIKI-2"}]
KEEP_CFG = {"cid": CID, "messages": KEEP_MESSAGES, "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part(),
            "keep": KEEP_TYPES, "suggest": SUGGEST}
KEEP_PAGE = SCRIPT + """
const bars = () => [...document.querySelectorAll(".chat-keep")];
const bar = () => bars()[0];
const toggle = () => bar().querySelector(".chat-keep-open");
const writeUps = () => [...document.querySelectorAll("button")].filter((b) => b.textContent === "Ask for a write-up");
const kept = () => [...document.querySelectorAll(".chat-kept")].map((p) => ({ text: p.textContent, links: [...p.querySelectorAll("a")].map((a) => a.getAttribute("href")) }));
const typed = (input, words) => { input.value = words; input.dispatchEvent(new Event("input", { bubbles: true })); };
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    out.bars = [...document.querySelectorAll(".chat-msg")].map((m) => ({ role: m.className, bar: !!m.querySelector(".chat-keep") }));
    out.links = [...bar().querySelectorAll("a[data-modal]")].map((a) => [a.textContent, a.getAttribute("href")]);
    out.buttons = bars().map((b) => [...b.querySelectorAll(":scope > button")].map((x) => x.textContent));  // one control per answer
    out.kept = kept();
    out.unsafe = { injected: !!window.injected, js: [...document.querySelectorAll("a")].some((a) => /^(javascript|data):/i.test(a.getAttribute("href") || "")) };
    out.spill = { page: scrollsSideways(), bar: outsiders(bar(), SCROLL()) };
    out.writeUps = writeUps().length;
    out.writeUpInForm = !!writeUps()[0].closest("form");
    // the ways to keep are put away until the button asks: it says so, and names what it shows
    const t = toggle(), panel = bar().querySelector(".chat-keep-panel"), form = bar().querySelector("form"), input = form.querySelector("input");
    out.closed = { expanded: t.getAttribute("aria-expanded"), hidden: panel.hidden, label: t.textContent, tag: t.tagName };
    t.click();
    out.opened = { expanded: t.getAttribute("aria-expanded"), hidden: panel.hidden, focus: document.activeElement === input,
                   controls: t.getAttribute("aria-controls") === panel.id, links: panel.querySelectorAll("a").length };
    out.field = { label: form.querySelector("label").textContent, labelFor: form.querySelector("label").getAttribute("for") === input.id,
                  hint: document.getElementById(input.getAttribute("aria-describedby")).textContent, placeholder: input.placeholder, ariaInvalid: input.getAttribute("aria-invalid") };
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    out.escaped = { expanded: t.getAttribute("aria-expanded"), hidden: panel.hidden, focus: document.activeElement === t };
    // an empty box is told, tied to the box, not posted
    t.click();
    form.requestSubmit();
    const said = bar().querySelector(".chat-problem");
    out.empty = { said: (said || {}).textContent, posts: window.posts.length, invalid: input.getAttribute("aria-invalid"),
                  describedBy: input.getAttribute("aria-describedby"), errId: (said || {}).id, role: (said || {}).getAttribute("role") };
    // by typing: the key or the name is looked for as it is typed, and a pick puts its key in the box
    typed(input, "faster");
    await until(() => form.querySelector("[role=option]"), "the suggestions");
    out.menu = { options: [...form.querySelectorAll("[role=option]")].map((o) => o.textContent), asked: window.asked.slice(),
                 combobox: input.getAttribute("role"), cleared: input.getAttribute("aria-invalid"), described: input.getAttribute("aria-describedby") };
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    out.picked = input.value;
    // posted to the contract's address, and the part that comes back is drawn above the bar
    form.requestSubmit();
    await until(() => kept().length === 3, "the new part");
    await wait(150);
    out.posts = window.posts.slice();
    out.after = { kept: kept(), closed: panel.hidden, value: input.value, focus: document.activeElement === t, label: t.textContent,
                  problem: !!bar().querySelector(".chat-problem") };
    out.said = document.querySelector("[data-chat-announce]").textContent;
    // the write-up button, beside the message box, fills it and sends nothing
    const text = document.querySelector("#cp-text"), sent = window.posts.length;
    writeUps()[0].click();
    out.write = { value: text.value, focus: document.activeElement === text, posts: window.posts.length - sent };
    text.value = "Mine first";
    writeUps()[0].click();
    out.again = text.value;
    out.page = scrollsSideways();
    out.second = bars()[1].querySelector(".chat-keep-open").textContent;  // an answer not kept yet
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
    assert bars == [("person", False), ("tool", False), ("agent", True), ("agent failed", False), ("agent", False),
                    ("agent", True)]
    assert got["spill"]["bar"] == [] and got["spill"]["page"] <= 0 and got["page"] <= 0


def test_an_answer_has_one_keep_button_and_ask_for_a_write_up_is_once_beside_the_message_box():
    got = _keep_page(1024, 768)
    assert got["buttons"] == [["Keep it again\u2026"], ["Keep\u2026"]]   # one tab stop an answer; the first was kept already
    assert got["writeUps"] == 1 and got["writeUpInForm"] is True
    assert got["closed"] == {"expanded": "false", "hidden": True, "label": "Keep it again\u2026", "tag": "BUTTON"}
    assert got["second"] == "Keep\u2026"


def test_the_keep_links_are_built_from_the_type_s_own_words_and_open_its_form_with_the_answer():
    got = _keep_page(1024, 768)
    assert got["links"] == [["Keep as a wiki page", "/records/WikiPage/new?answer=cm-3"],
                            ["Keep as an SOP", "/records/SOP/new?answer=cm-3"]]
    other = _keep_page(1024, 768, keep=[{"type": "Thing", "label": "Thing", "href": "/records/Thing/new"}])
    assert other["links"] == [["Keep as a thing", "/records/Thing/new?answer=cm-3"]]   # no phrase sent: built from the label
    none = _keep_page(1024, 768, keep=[])
    assert none["links"] == []                                                          # nothing to keep as: only the record box
    assert none["opened"]["links"] == 0 and none["opened"]["hidden"] is False


def test_the_keep_links_open_the_create_form_in_a_dialog_on_the_full_window_page():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    out.fullWindow = !!document.querySelector("[data-chat-page]") && !document.querySelector("[data-chat-dock]");
    document.querySelector(".chat-keep-open").click();
    const link = document.querySelector(".chat-keep a[data-modal]");
    link.click();
    await until(() => document.querySelector("dialog[open] input[name=title]"), "the dialog");
    out.dialog = { title: document.querySelector("dialog #fm-title").textContent, left: location.pathname };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    got = _keep_page(1024, 768, script=script)
    assert got["fullWindow"] is True and got["dialog"] == {"title": "New wiki page", "left": "/chat/" + CID}


def test_where_an_answer_went_is_drawn_through_the_safe_link_and_an_unsafe_address_is_plain_words():
    got = _keep_page(1024, 768)
    assert got["kept"][0] == {"text": "Kept as WIKI-9 \u00b7 Nova", "links": ["/records/WikiPage/w9"]}
    assert got["kept"][1] == {"text": "Kept as a comment on STY-1", "links": []}
    assert got["unsafe"] == {"injected": False, "js": False}


def test_keep_on_a_record_is_found_by_typing_and_the_field_carries_its_help_and_its_errors():
    got = _keep_page(1024, 768)
    assert got["opened"] == {"expanded": "true", "hidden": False, "focus": True, "controls": True, "links": 2}
    assert got["escaped"] == {"expanded": "false", "hidden": True, "focus": True}
    f = got["field"]
    assert f["label"] == "Record (its key, or start typing its name)" and f["labelFor"] is True
    assert f["hint"] == "It is added as a comment in your name. An @name in the answer notifies no one."
    assert f["placeholder"] == "" and f["ariaInvalid"] is None
    e = got["empty"]
    assert e["said"] == "Say which record: type its key, or start typing its name and pick it." and e["posts"] == 0 and e["role"] == "alert"
    assert e["invalid"] == "true" and e["describedBy"].endswith(" " + e["errId"]) and e["describedBy"].startswith(f["hint"] and e["describedBy"].split()[0])
    m = got["menu"]
    assert m["options"] == ["Faster plugin loadingWiki page \u00b7 WIKI-1", "Faster startWiki page \u00b7 WIKI-2"] and m["combobox"] == "combobox"
    assert m["asked"] == ["/api/links/suggest?type=&q=faster"]
    assert m["cleared"] is None and " " not in m["described"]                      # the refusal is put away when the person types
    assert got["picked"] == "WIKI-1"
    assert got["posts"] == [{"url": f"/api/chats/{CID}/messages/cm-3/keep-on", "body": json.dumps({"to": "WIKI-1"}, separators=(",", ":"))}]
    assert got["after"] == {"kept": got["after"]["kept"], "closed": True, "value": "", "focus": True, "label": "Keep it again\u2026", "problem": False}
    assert got["after"]["kept"][-1] == {"text": "Kept as a comment on WIKI-1 \u00b7 A page", "links": ["/records/WikiPage/w1"]}
    assert "WIKI-1" in got["said"]


def test_a_refused_keep_on_is_said_in_the_form_tied_to_the_box_and_adds_no_part():
    script = KEEP_PAGE.split("// the write-up")[0].split("// by typing")[0] + """
    input.value = "NOPE-9";
    form.requestSubmit();
    await until(() => bar().querySelector(".chat-problem"), "the refusal");
    const p = bar().querySelector(".chat-problem");
    out.said = p.textContent;
    out.still = { open: !panel.hidden, kept: kept().length, value: input.value, enabled: !input.disabled && !input.readOnly,
                  invalid: input.getAttribute("aria-invalid"), described: input.getAttribute("aria-describedby").endsWith(p.id), focus: document.activeElement === input };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    got = _keep_page(1024, 768, script=script, keepFail=True)
    assert got["said"] == "No record has the key \u201cNOPE-9\u201d. A record's key is at the top of its page."
    assert got["still"] == {"open": True, "kept": 2, "value": "NOPE-9", "enabled": True, "invalid": "true", "described": True, "focus": True}


def test_while_it_is_kept_no_control_that_has_focus_is_disabled_and_it_is_said_that_it_is_working():
    script = KEEP_PAGE.split("// the write-up")[0].split("// by typing")[0] + """
    input.value = "WIKI-1";
    const go = form.querySelector("button[type=submit]");
    go.focus();
    form.requestSubmit();
    await wait(60);
    out.working = { disabled: go.disabled, ariaDisabled: go.getAttribute("aria-disabled"), busy: form.getAttribute("aria-busy"),
                    focus: document.activeElement === go, readOnly: input.readOnly, said: document.querySelector("[data-chat-announce]").textContent };
    form.requestSubmit();   // a second press while it works is ignored
    await until(() => window.slowDone, "the answer");
    await until(() => kept().length === 3, "the part");
    await wait(100);
    out.after = { posts: window.posts.length, ariaDisabled: go.getAttribute("aria-disabled"), readOnly: input.readOnly, focus: document.activeElement === toggle() };
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    got = _keep_page(1024, 768, script=script, slow=True)
    assert got["working"] == {"disabled": False, "ariaDisabled": "true", "busy": "true", "focus": True, "readOnly": True, "said": "Keeping it\u2026"}
    assert got["after"] == {"posts": 1, "ariaDisabled": None, "readOnly": False, "focus": True}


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
    bar.querySelector(".chat-keep-open").click();
    out.spill = { bar: outsiders(bar, body), body: body.scrollWidth - body.clientWidth, page: scrollsSideways() };
    const writes = [...document.querySelectorAll("button")].filter((b) => b.textContent === "Ask for a write-up");
    out.writes = writes.length;
    writes[0].click();
    out.write = { value: document.querySelector("#chat-text").value.slice(0, 20), focus: document.activeElement.id, posts: window.posts.length };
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
        assert got["bars"] == 2 and got["links"] == ["/records/WikiPage/new?answer=cm-3", "/records/SOP/new?answer=cm-3"]
        assert got["kept"] == [["/records/WikiPage/w9", "_blank"]]                  # the panel opens a record in a new tab
        assert got["spill"]["bar"] == [] and got["spill"]["body"] <= 0 and got["spill"]["page"] <= 0
        assert got["writes"] == 1 and got["write"] == {"value": "Please write this up", "focus": "chat-text", "posts": 0}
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


def test_the_meter_shows_how_much_of_the_models_window_the_last_call_used_and_what_was_left_out():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    out.before = document.querySelector(".chat-context") ? document.querySelector(".chat-context").hidden : "none";
    document.querySelector(".cp-item").click();
    await until(() => document.querySelector(".chat-context") && !document.querySelector(".chat-context").hidden, "the meter");
    const m = document.querySelector(".chat-context");
    out.text = m.innerText.trim();
    out.bar = m.querySelector(".chat-context-bar i").style.width;
    out.near = m.dataset.near;
    out.spill = outsiders(document.querySelector(".cp-col"), document.querySelector(".cp-col")).length + scrollsSideways();
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    ctx = {"used": 182345, "window": 1000000, "model": "claude-opus-5-5", "trimmed": ["results"], "source": "usage",
           "at": "2026-12-03T10:00:00Z"}
    for width in (1024, 390):
        cfg = {"cid": CID, "messages": MESSAGES[:2], "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part(),
               "context": ctx}
        got = _run(_doc(script, ChatPages._chat_page_html(None, False, "list"), cfg), width, 800, "/chat")
        assert got["text"] == "Context 182k / 1M tokens (18%) \u00b7 older tool results left out", got["text"]
        assert got["bar"] == "18%" and got["near"] == "" and got["spill"] <= 0


def test_the_keep_bar_is_under_an_answer_and_not_under_nova_s_note_that_there_was_none():
    script = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector(".cp-item"), "the list");
    document.querySelector(".cp-item").click();
    await until(() => document.querySelectorAll(".chat-msg").length >= 3, "the messages");
    await wait(100);
    out.bars = document.querySelectorAll(".chat-keep").length;
    out.texts = [...document.querySelectorAll(".chat-msg")].map((m) => !!m.querySelector(".chat-keep"));
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""
    messages = MESSAGES[:2] + [{"id": "cm-9", "n": 9, "role": "agent", "notice": True,
                                "body": "I used as many tools as I may for one answer. What I looked up: read X. Ask me to go on."}]
    cfg = {"cid": CID, "messages": messages, "chats": CHATS, "agents": AGENTS, "facts": FACTS, "draft": part()}
    got = _run(_doc(script, ChatPages._chat_page_html(None, False, "list"), cfg), 1024, 800, "/chat")
    assert got["bars"] == 1 and got["texts"][-1] is False and got["texts"][-2] is True
