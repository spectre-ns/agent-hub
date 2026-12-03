"""The Thinking control beside the message box, in headless Chrome: shown with the levels the agent's model takes and
its default named, not shown for a model with no thinking setting, and a choice posted and still there after the page
is loaded again. The page and its script are the real ones; the hub's answers are stubbed (the stub keeps the level as
the hub would, across the reload). Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>."""

import json

from nova.web import assets
from nova.web.chat_pages import ChatPages
from test_chat_page_in_browser import AGENTS, CHATS, CID, FACTS, SCRIPT, _run

CHOICES = {"levels": ["low", "medium", "high"], "labels": {"low": "Low", "medium": "Medium", "high": "High"},
           "cap": None, "default": "medium"}
MESSAGES = [{"id": "cm-1", "n": 1, "role": "person", "body": "What changed this week?"},
            {"id": "cm-2", "n": 2, "role": "agent", "body": "Two policies were approved, and one workflow."}]

PRE = """
const CFG = %s;
const json = (x, ok = true, status = 200) => Promise.resolve({ ok, status, json: () => Promise.resolve(x) });
const keptLevel = () => sessionStorage.getItem("level") || null;
const stubChat = () => ({ id: CFG.cid, agent: "a1", agent_name: "Config assistant", title: "A conversation", busy: false,
                      resources: [], agent_facts: CFG.facts, keep: [], thinking_choices: CFG.choices,
                      thinking_level: keptLevel() });
window.fetch = (url, opts) => {
  url = String(url);
  if (opts && opts.method === "POST" && /\\/thinking$/.test(url)) {
    const level = JSON.parse(opts.body).level;
    sessionStorage.setItem("posted", JSON.stringify(JSON.parse(sessionStorage.getItem("posted") || "[]").concat([[url, level]])));
    if (level) sessionStorage.setItem("level", level); else sessionStorage.removeItem("level");
    return json({ chat: stubChat() });
  }
  if (url.startsWith("/api/chats/")) return json({ chat: stubChat(), messages: CFG.messages });
  return json({ agents: CFG.agents, chats: CFG.chats });
};
"""

PAGE = SCRIPT + """
(async () => {
  try {
    const box = () => document.querySelector(".chat-thinking");
    await until(() => document.querySelectorAll(".chat-msg").length >= 2, "the messages");
    await new Promise((ok) => setTimeout(ok, 100));
    if (!CFG.choices.levels.length) { out.shown = !!box() && !box().hidden; say(); return; }
    await until(() => box() && !box().hidden, "the thinking control");
    const sel = box().querySelector("select"), row = box().getBoundingClientRect(), send = document.querySelector(".cp-say");
    const look = () => ({ value: sel.value, options: [...sel.options].map((o) => o.textContent),
                          label: box().textContent.split(sel.textContent)[0].trim() || box().querySelector("span").textContent });
    if (!sessionStorage.getItem("first")) {
      sessionStorage.setItem("first", JSON.stringify({ ...look(), inside: row.right <= send.getBoundingClientRect().right + 1 && row.left >= send.getBoundingClientRect().left - 1 }));
      sel.value = sel.options[sel.options.length - 1].value;  // the most it may choose
      sel.dispatchEvent(new Event("change", { bubbles: true }));
      await until(() => sessionStorage.getItem("level") === sel.value, "the post");
      await new Promise((ok) => setTimeout(ok, 50));
      location.reload();
      return;
    }
    await until(() => sel.options.length > 1, "the control again");
    Object.assign(out, { first: JSON.parse(sessionStorage.getItem("first")), after: look(),
                         posted: JSON.parse(sessionStorage.getItem("posted") || "[]") });
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def _doc(cfg: dict) -> str:
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'>"
            "<style>" + assets.CSS + "</style><body><main class=bleed>" + ChatPages._chat_page_html(CID, False, "chat")
            + "<pre id=out></pre></main><script>"
            "const out = {}; const say = () => { document.getElementById('out').textContent = JSON.stringify(out); };"
            "window.onerror = (m, u, l) => { out.error = String(m) + ' @' + l; say(); };"
            + PRE % json.dumps(cfg).replace("</", "<\\/") + "</script><script>"
            + assets.JS.replace("</script", "<\\/script") + "</script><script>"
            "window.addEventListener('load', () => {" + PAGE + "});</script></body>")


def _cfg(**more) -> dict:
    return {"cid": CID, "messages": MESSAGES, "chats": CHATS, "agents": AGENTS, "facts": FACTS, "choices": CHOICES, **more}


def test_the_thinking_control_names_the_agent_s_default_and_a_choice_is_kept_across_a_reload():
    got = _run(_doc(_cfg()), 1440, 900, f"/chat/{CID}")
    assert got["first"]["value"] == "" and got["first"]["inside"] is True
    assert got["first"]["options"] == ["Agent's default (Medium)", "Low", "Medium", "High"]
    assert got["posted"] == [[f"/api/chats/{CID}/thinking", "high"]]
    assert got["after"]["value"] == "high"  # the page loaded again shows the level the hub kept


def test_the_thinking_control_is_not_shown_for_a_model_with_no_thinking_setting_and_says_the_model_s_default():
    assert _run(_doc(_cfg(choices={**CHOICES, "levels": []})), 1024, 768, f"/chat/{CID}")["shown"] is False
    on_off = {"levels": ["low", "medium"], "labels": {"low": "Off", "medium": "On", "high": "On"}, "cap": None,
              "default": None}
    got = _run(_doc(_cfg(choices=on_off)), 390, 844, f"/chat/{CID}")
    assert got["first"]["options"] == ["Model's default", "Off", "On"] and got["first"]["inside"] is True
    assert got["posted"] == [[f"/api/chats/{CID}/thinking", "medium"]] and got["after"]["value"] == "medium"

