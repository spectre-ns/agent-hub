"""The agent's research list in the chat page, in headless Chrome (``nova/settle.py``, core contract 1.13): the questions the
agent wrote for itself, drawn from a message's ``research`` part with a mark for each (settled, open, not settled), filling
in as the turn goes (each poll brings more messages: the page keeps only the latest list of a turn open and folds the
earlier ones to their count), the list's own lines left out of the message's words, nothing the agent wrote becoming
markup, and no sideways scroll at a desktop, a laptop and a phone. The page and its script are the real ones; the hub's
answers are stubbed. Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_chat_page_in_browser.py."""

import json

import pytest

from nova.web import assets
from nova.web.chat_pages import ChatPages
from test_chat_page_in_browser import AGENTS, CHATS, CID, FACTS, LONG, SCRIPT, _run

HOSTILE = "<img src=x onerror=\"window.injected=1\"> does the spec say " + LONG


def part(*marks):
    qs = ["What does the spec say?", "Does the code agree?", HOSTILE]
    return {"kind": "research", "items": [{"text": q, "state": s} for q, s in zip(qs, marks)]}


def listing(*marks):
    box = {"settled": "x", "open": " ", "dropped": "-"}
    qs = ["What does the spec say?", "Does the code agree?", HOSTILE]
    return "\n".join(f"- [{box[s]}] {q}" for q, s in zip(qs, marks))


# one turn, as it grows: the list is written with the first look-up, rewritten as questions are settled, then the answer
FIRST = [{"id": "cm-1", "n": 11, "role": "person", "body": "Does the spec match the code?"},
         {"id": "cm-2", "n": 12, "role": "agent", "body": "I need to settle three things.\n" + listing("open", "open", "open"),
          "parts": [part("open", "open", "open")]},
         {"id": "cm-3", "n": 13, "role": "tool", "tool": "web_fetch", "line": "Fetched the spec", "body": "x"}]
SECOND = FIRST + [
    {"id": "cm-4", "n": 14, "role": "agent", "body": "The spec is read.\n" + listing("settled", "open", "open"),
     "parts": [part("settled", "open", "open")]},
    {"id": "cm-5", "n": 15, "role": "tool", "tool": "get_file_contents", "line": "Read the code", "body": "x"}]
THIRD = SECOND + [
    {"id": "cm-6", "n": 16, "role": "agent", "body": listing("settled", "settled", "dropped") + "\n\nThe spec and the code agree.",
     "parts": [part("settled", "settled", "dropped")]}]
# a list on its own, with no words, and an earlier turn that ended with its list
EARLIER = [{"id": "cm-0", "n": 1, "role": "person", "body": "An earlier question"},
           {"id": "cm-0a", "n": 2, "role": "agent", "body": listing("settled", "settled", "settled"),
            "parts": [part("settled", "settled", "settled")]},
           {"id": "cm-0b", "n": 3, "role": "agent", "body": listing("open", "open", "open"),
            "parts": [part("open", "open", "open")]}]

PRE = """
const CFG = %s;
const json = (x, ok = true, status = 200) => Promise.resolve({ ok, status, json: () => Promise.resolve(x) });
window.snaps = [];
window.fetch = (url, opts) => {
  url = String(url);
  if (opts && opts.method === "POST" && /\\/messages$/.test(url)) { window.turn = 1; return json({ message: { n: 99, role: "person", body: "hi" } }); }
  if (url.startsWith("/api/chats/")) {
    let rows = CFG.messages, busy = false;
    if (window.turn && CFG.steps) {  // a turn being answered: each poll is one step further, and the page is looked at before the next
      const i = window.step = (window.step || 0);
      window.snaps.push([...document.querySelectorAll(".chat-research")].map((d) => (d.open ? "open " : "folded ") + d.querySelector("summary").textContent));
      rows = CFG.steps[Math.min(i, CFG.steps.length - 1)];
      busy = i < CFG.steps.length - 1;
      window.step = i + 1;
    }
    return json({ chat: { id: CFG.cid, agent: "a1", agent_name: "Researcher", title: "A conversation", busy, resources: [],
                         agent_facts: CFG.facts, keep: [] }, messages: rows });
  }
  return json({ agents: CFG.agents, chats: CFG.chats });
};
"""

PAGE = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelectorAll(".chat-msg").length >= CFG.messages.length, "the messages");
    await wait(100);
    const col = document.querySelector(".cp-col");
    const lists = () => [...document.querySelectorAll(".chat-research")];
    const look = () => lists().map((d) => ({ open: d.open, head: d.querySelector("summary").textContent,
                                              rows: [...d.querySelectorAll("li")].map((li) => ({ cls: li.className, text: li.textContent, mark: li.querySelector(".chat-research-mark").textContent,
                                                                                               hidden: li.querySelector(".visually-hidden").textContent })) }));
    out.before = look();
    out.words = [...document.querySelectorAll(".chat-msg.agent")].map((m) => ({ text: m.querySelector(".chat-text") ? m.querySelector(".chat-text").textContent : null, hasList: !!m.querySelector(".chat-research") }));
    out.unsafe = { img: !!document.querySelector(".chat-research img, .chat-msg img"), injected: !!window.injected };
    out.spill = { page: scrollsSideways(), col: outsiders(col, col) };
    if (CFG.steps) {
      document.querySelector("#cp-text").value = "go";
      document.querySelector(".cp-say").requestSubmit();
      await until(() => window.snaps.length >= CFG.steps.length && !document.querySelector(".cp-say").disabled, "the turn");
      await wait(100);
      out.snaps = window.snaps.slice();
      out.after = look();
      out.spill2 = { page: scrollsSideways(), col: outsiders(col, col) };
    }
    await wait(100);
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


def _cfg(messages, **more) -> dict:
    return {"cid": CID, "messages": messages, "chats": CHATS, "agents": AGENTS, "facts": FACTS, **more}


@pytest.mark.parametrize("width,height", [(1440, 900), (1024, 768), (390, 844)])
def test_the_research_list_marks_each_question_keeps_its_lines_out_of_the_words_and_is_inert(width, height):
    got = _run(_doc(_cfg([THIRD[0], THIRD[-1]])), width, height, f"/chat/{CID}")
    (lst,) = got["before"]
    assert lst["open"] is True and lst["head"] == "Research: 2 settled, 1 left open"  # one was let go: not "all 3 settled"
    assert [r["cls"] for r in lst["rows"]] == ["chat-research-settled", "chat-research-settled", "chat-research-dropped"]
    assert [r["mark"] for r in lst["rows"]] == ["✓", "✓", "–"]
    assert [r["hidden"] for r in lst["rows"]] == ["Settled: ", "Settled: ", "Not settled: "]
    assert lst["rows"][0]["text"] == "✓Settled: What does the spec say?"
    # what the agent wrote in the list is text, never markup
    assert lst["rows"][2]["text"].startswith("–Not settled: <img src=x onerror=") and got["unsafe"] == {"img": False, "injected": False}
    # the words of an answer that holds a list are its words; the list's own lines are the list's
    assert [w["text"] for w in got["words"]] == ["The spec and the code agree."] and got["words"][-1]["hasList"] is True
    assert got["spill"]["page"] <= 0 and got["spill"]["col"] == []


def test_the_list_fills_in_as_the_turn_goes_and_only_the_latest_of_a_turn_stays_open():
    got = _run(_doc(_cfg(EARLIER, steps=[FIRST, SECOND, THIRD])), 1024, 768, f"/chat/{CID}")
    # an earlier turn's lists were folded to the last of that turn when the page opened
    assert [(d["open"], d["head"]) for d in got["before"]] == [(False, "Research: all 3 settled"), (True, "Research: 0 of 3 settled")]
    # looked at before each poll: the list the agent wrote with its first look-up, rewritten, then rewritten again with the
    # answer; each turn keeps only its latest list open (the earlier turn's last stays open, as its own turn ended there)
    assert got["snaps"] == [
        ["folded Research: all 3 settled", "open Research: 0 of 3 settled"],
        ["folded Research: all 3 settled", "open Research: 0 of 3 settled", "open Research: 0 of 3 settled"],
        ["folded Research: all 3 settled", "open Research: 0 of 3 settled", "folded Research: 0 of 3 settled",
         "open Research: 1 of 3 settled"]]
    assert [(d["open"], d["head"]) for d in got["after"]] == [
        (False, "Research: all 3 settled"), (True, "Research: 0 of 3 settled"), (False, "Research: 0 of 3 settled"),
        (False, "Research: 1 of 3 settled"), (True, "Research: 2 settled, 1 left open")]
    assert got["spill2"]["page"] <= 0 and got["spill2"]["col"] == []


def test_the_count_says_all_settled_only_when_every_question_is_and_counts_a_given_up_one_as_left_open():
    def head(*marks):
        got = _run(_doc(_cfg([{"id": "cm-1", "n": 1, "role": "person", "body": "q"},
                              {"id": "cm-2", "n": 2, "role": "agent", "body": listing(*marks), "parts": [part(*marks)]}])),
                   1024, 768, f"/chat/{CID}")
        return got["before"][0]["head"]
    assert head("settled", "settled", "settled") == "Research: all 3 settled"
    assert head("settled", "open", "open") == "Research: 1 of 3 settled"
    assert head("settled", "settled", "dropped") == "Research: 2 settled, 1 left open"
    assert head("settled", "open", "dropped") == "Research: 1 of 3 settled, 1 left open"
    assert head("dropped", "dropped", "dropped") == "Research: 0 settled, 3 left open"
