"""The agent chat panel, laid out in headless Chrome at a wide desktop, a laptop and a phone: every message, from the
person or the agent, sits inside its box. A long unbroken string, a long link, a record id, a code block, a table, a
long conversation title and a one-word message must not spill out of the panel, be clipped by it, or make the page
or the panel scroll sideways. The panel and its script are the real ones; only the hub's answers are stubbed.

An agent's words are drawn as the text it wrote (paragraphs, lists, code, tables), built from nodes: nothing it says
becomes markup, and only an http or https address becomes a link.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

import html as htmllib
import json
import os
import subprocess
import tempfile

import pytest

from conftest import UNTIL_JS
from nova.web import assets
from nova.web.chat_pages import ChatPages
from test_wiki_editor import _chrome

LONG = "Z" * 240
ID = "Project/prj-" + "0123456789abcdef" * 6
URL = "https://example.com/openteams/projects/" + "a1b2c3d4e5f6/" * 10 + "report.pdf?token=" + "x" * 90
CODE = ("def summarise(project, *, include_closed=False, limit=50, order_by='updated_at'):\n"
        "    return hub.records.search('Project', {'status': {'$ne': 'closed'}}, limit=limit, order=(order_by, 'asc'))\n"
        "    # " + "c" * 200)
TABLE = ("| Type | Purpose | Typical fields |\n|---|---|---|\n"
         "| Project | The unit of work a team delivers | title, owner, status, " + "f" * 90 + " |\n"
         "| Task | One thing to do | title, assignee |")
AGENT = ("Here is " + ID + " and " + URL + " and " + LONG + "\n\n## A heading\n\n- an item with a long word " + LONG
         + "\n- second\n\n1. one\n2. two\n\n```python\n" + CODE + "\n```\n\n" + TABLE
         + "\n\nSome **bold**, *italic* and `inline_" + "q" * 120 + "` and [a link](https://example.com/x).\n\n"
         "<img src=x onerror=\"window.injected=1\"> and [bad](javascript:window.injected=1)")
MESSAGES = [
    {"id": "cm-1", "n": 1, "role": "person", "body": "Hi"},
    {"id": "cm-2", "n": 2, "role": "agent", "body": "Hello!"},
    {"id": "cm-3", "n": 3, "role": "person", "body": "Where is " + ID + " and " + URL + " and " + LONG},
    {"id": "cm-4", "n": 4, "role": "tool", "tool": "read", "line": "Read " + ID, "body": LONG + "\n" + CODE,
     "links": [{"ref": ID, "href": "/records/Project/x"}]},
    {"id": "cm-5", "n": 5, "role": "agent", "body": AGENT,
     "thinking": {"text": LONG + "\n" + "thinking " * 80, "seconds": 3, "end": "answered"}},
    {"id": "cm-6", "n": 6, "role": "agent", "body": "I could not finish: " + LONG, "error": True},
    {"id": "cm-7", "n": 7, "role": "person", "body": "ok"},
]

SCRIPT = UNTIL_JS + """
const CHAT = %s;
const json = (x) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(x) });
window.fetch = (url) => {
  url = String(url);
  if (url.startsWith("/api/chats/ch-1")) return json({ chat: { id: "ch-1", agent_name: "Project assistant", busy: false, resources: [
      { ref: CHAT.id, how: "read", label: CHAT.id }] }, messages: CHAT.messages });
  return json({ agents: [{ id: "a", name: "Project assistant", title: "" }],
                chats: [{ id: "ch-1", title: "M".repeat(90), agent_name: "Project assistant", updated_at: "2026-12-02T10:00:00Z" }] });
};
const inside = (el, box, slack = 0.5) => { const r = el.getBoundingClientRect(), b = box.getBoundingClientRect();
  return r.left >= b.left - slack && r.right <= b.right + slack; };
// every element under the panel's body that sticks out of it, or is wider than its content box, or scrolls sideways
// while it is not meant to (a table's own wrapper, and a pre, may)
const spill = (body) => {
  const bad = [];
  for (const el of body.querySelectorAll("*")) {
    if (!el.getClientRects().length) continue;
    if (!inside(el, body)) bad.push("outside " + el.tagName + "." + el.className);
    const own = el.closest(".chat-text, .chat-pick, .chat-tool, .chat-think");
    if (own && !inside(el, own)) bad.push("outside its box: " + el.tagName + "." + el.className);
    if (el.clientWidth && el.scrollWidth > el.clientWidth + 1 && !el.classList.contains("chat-table-wrap")
        && getComputedStyle(el).display !== "inline") bad.push("scrolls " + el.tagName + "." + el.className);
  }
  return bad;
};
const panel = document.querySelector(".chat-panel"), body = panel.querySelector(".chat-body");
const look = (what) => ({ what, bad: spill(body), body: body.scrollWidth - body.clientWidth,
                          page: document.documentElement.scrollWidth - document.documentElement.clientWidth });
document.querySelector(".chat-fab").click();
until(() => document.querySelector(".chat-pick"), "the conversations")
  .then(() => { out.list = look("list"); document.querySelectorAll(".chat-list")[1].querySelector(".chat-pick").click(); })
  .then(() => until(() => document.querySelectorAll(".chat-msg").length >= CHAT.messages.length, "the messages"))
  .then(() => {
    document.querySelectorAll(".chat-panel details").forEach((d) => { d.open = true; });
    const text = [...document.querySelectorAll(".chat-msg .chat-text")];
    out.chat = look("chat");
    out.width = innerWidth;
    out.blocks = { pre: !!panel.querySelector(".chat-rich pre code"), table: !!panel.querySelector(".chat-rich table"),
                   li: panel.querySelectorAll(".chat-rich li").length, h: !!panel.querySelector(".chat-rich .chat-h") };
    out.unsafe = { img: !!panel.querySelector("img"), injected: !!window.injected,
                   js: [...panel.querySelectorAll("a")].some((a) => a.getAttribute("href").startsWith("javascript")),
                   links: [...panel.querySelectorAll(".chat-rich a")].map((a) => a.getAttribute("href")).length };
    out.cells = [...panel.querySelectorAll(".chat-table th")].map((c) => c.getBoundingClientRect().width);
    out.fits = text.every((t) => inside(t, body));
    out.wide = [...panel.querySelectorAll(".chat-tool pre, .chat-code")].every((p) => p.scrollWidth <= p.clientWidth + 1);
    say();
  }).catch((e) => { out.error = e.message; say(); });
"""


def _run(width: int, height: int) -> dict:
    exe = _chrome()
    if not exe:
        pytest.skip("no headless Chrome here")
    dock = ChatPages.chat_dock(object(), {"kind": "person", "id": "p"})
    script = SCRIPT % json.dumps({"id": "Project/x", "messages": MESSAGES})
    doc = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'>"
           "<style>" + assets.CSS + "</style><body><main><h1>A page</h1>" + dock + "<pre id=out></pre></main><script>"
           + assets.JS.replace("</script", "<\\/script") + "</script><script>"
           "const out = {}; const say = () => { document.getElementById('out').textContent = JSON.stringify(out); };"
           "window.onerror = (m, u, l) => { out.error = String(m) + ' @' + l; say(); };"
           "window.addEventListener('load', () => {" + script + "});</script></body>")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        env = dict(os.environ)
        if os.environ.get("NOVA_TEST_CHROME_LIBS"):
            env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
        try:
            ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/u",
                                  f"--window-size={width},{height}", "--virtual-time-budget=6000", "--dump-dom",
                                  "file://" + path], capture_output=True, text=True, timeout=90, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            pytest.skip(f"Chrome did not run: {exc}")
    if ran.returncode != 0 or '<pre id="out">' not in ran.stdout:
        pytest.skip("Chrome did not run: " + ran.stderr[-300:])
    got = json.loads(htmllib.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0]))
    assert "error" not in got, got["error"]
    return got


@pytest.mark.parametrize("width,height", [(1440, 900), (1024, 768), (390, 844)])
def test_every_message_sits_inside_its_box_and_nothing_scrolls_sideways(width, height):
    got = _run(width, height)
    if width < 640:
        assert got["width"] <= 640, "the phone layout was not the one measured"
    for seen in (got["list"], got["chat"]):
        assert seen["bad"] == [], (seen["what"], seen["bad"])
        assert seen["body"] <= 0, f"the {seen['what']} scrolls sideways by {seen['body']}px"
        assert seen["page"] <= 0, f"the page scrolls sideways by {seen['page']}px with the {seen['what']} open"
    assert got["fits"] and got["wide"]


def test_an_agent_s_words_are_drawn_as_blocks_and_never_as_markup():
    got = _run(1024, 768)
    assert got["blocks"] == {"pre": True, "table": True, "li": 4, "h": True}
    assert got["unsafe"]["img"] is False and got["unsafe"]["injected"] is False and got["unsafe"]["js"] is False
    assert all(w >= 30 for w in got["cells"]), got["cells"]  # a table's columns are not squeezed to a letter each
