"""A workflow's page in headless Chrome: its graph opens the details of what is clicked (nova/web/flow_details.py, the
graph in nova/web/assets.py). The page is the real one, served by the app over a hub with the shipped workflows; the
test script drives the graph as a person would, by a click and by the keyboard.

What it holds to: the graph marks the states an agent works in (the agent's name on hover), a way out that is taken with
no one's click (dotted, "auto"), and one that runs automations; a click on a state or a way out opens its details beside
the graph, marked as selected, with the words the hub says; Enter and Space open them from the keyboard and give focus
to them; Escape puts them away and gives focus back; the proposed version drawn under the active one does the same;
and at a phone's width nothing scrolls sideways and the details sit under the graph.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import UNTIL_JS
from nova.web import assets
from nova.web.server import App, make_handler
from test_chat_page_in_browser import _run
from test_flow_details import firm  # noqa: F401 - the fixture: the accounting firm with projects, github and documents

SCRIPT = UNTIL_JS + """
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
const click = (n) => n.dispatchEvent(new MouseEvent("click", { bubbles: true }));
const key = (n, k) => n.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true }));
const sideways = () => document.documentElement.scrollWidth - document.documentElement.clientWidth;
"""

BREAKDOWN = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector("[data-wf-view] .wf-canvas svg"), "the graph");
    const view = document.querySelector("[data-wf-view]"), panel = view.querySelector(".wf-detail");
    const pick = (k) => view.querySelector(`[data-pick="${k}"]`) || (() => { throw new Error("nothing to pick: " + k + " among " + [...view.querySelectorAll("[data-pick]")].map((n) => n.dataset.pick)); })();
    out.start = { hidden: panel.hidden, hint: !!view.querySelector(".wf-hint"), legend: view.querySelector(".legend").textContent };
    // what is focusable: each state, each way out, each automation, where a record enters; with a role and a label
    out.pickable = [...view.querySelectorAll("[data-pick]")].map((n) => ({ k: n.dataset.pick, role: n.getAttribute("role"),
      tab: n.getAttribute("tabindex"), label: n.getAttribute("aria-label") }));
    // the AI mark names the agent that could take the work
    out.ai = [...view.querySelectorAll(".wf-row title")].map((t) => t.textContent).filter((t) => /agent here could/.test(t));
    out.aiMark = view.querySelectorAll(".wf-row .ai-t").length;
    // a way out that runs automations carries the automation mark, with how many
    const edge = pick("edge:approved").closest("g.wf-elabel");
    out.marks = { n: edge.querySelector(".n-t").textContent, a: !!edge.querySelector(".ki-t"), title: edge.querySelector("title").textContent };

    // a click on a state opens its details beside the graph, and marks the state
    click(pick("state:drafting-stories"));
    await until(() => !panel.hidden, "the panel");
    out.state = { title: panel.querySelector("h3").textContent, text: panel.textContent, pressed: pick("state:drafting-stories").getAttribute("aria-pressed"),
      marked: !!pick("state:drafting-stories").closest("g.wf-node.sel"), region: panel.getAttribute("role"), named: !!panel.getAttribute("aria-labelledby"),
      says: view.querySelector("[data-wf-say]").textContent, beside: panel.getBoundingClientRect().left >= view.querySelector(".wf-canvas").getBoundingClientRect().right - 2,
      graphStill: !!view.querySelector(".wf-canvas svg"), agentTag: [...panel.querySelectorAll(".wf-tag.ai")].map((x) => x.textContent) };

    // a click on a way out: its automations in order, in words, with the action ids small
    click(pick("edge:approved"));
    await until(() => panel.querySelector("h3").textContent === "Make the stories and start", "the way out");
    out.edge = { text: panel.textContent, items: [...panel.querySelectorAll(".wf-item.do")].map((li) => li.textContent),
      marked: !!pick("edge:approved").closest("g.wf-elabel.sel"), stateUnmarked: !pick("state:drafting-stories").closest("g.wf-node.sel"),
      links: [...panel.querySelectorAll("button.wf-link")].map((b) => b.textContent) };

    // a link in the panel goes to what it names
    const toState = [...panel.querySelectorAll("button.wf-link")].find((b) => /^To: /.test(b.textContent));
    click(toState);
    await until(() => panel.querySelector("h3").textContent === "In progress", "the state the way out leads to");
    out.followed = panel.querySelector("h3").textContent;

    // a click on an automation box opens its way out with that automation marked
    const doBox = [...view.querySelectorAll("[data-pick^='do:approved:']")][0];
    click(doBox);
    await until(() => panel.querySelector("h3").textContent === "Make the stories and start" && panel.querySelector(".wf-item.hl"), "the automation");
    out.doBox = { marked: panel.querySelector(".wf-item.hl").dataset.anchor, key: doBox.dataset.pick };

    // the keyboard: Enter on a state, Space on a way out; focus goes to the details; Escape puts them away and focus returns
    const start = pick("start");
    start.focus(); key(start, "Enter");
    await until(() => panel.querySelector("h3").textContent === "Raised" && document.activeElement === panel.querySelector("h3"), "Enter");
    out.enter = { focus: document.activeElement.tagName, text: panel.textContent };
    const s2 = pick("state:reviewing-stories");
    s2.focus(); key(s2, " ");
    await until(() => panel.querySelector("h3").textContent === "Reviewing stories", "Space");
    out.space = { title: panel.querySelector("h3").textContent, text: panel.textContent, focus: document.activeElement === panel.querySelector("h3") };
    key(document.activeElement, "Escape");
    await until(() => panel.hidden, "Escape");
    out.escape = { hidden: panel.hidden, emptied: panel.textContent === "", focusBack: document.activeElement.dataset.pick, unmarked: !view.querySelector("g.wf-node.sel, g.wf-elabel.sel, .wf-row.sel, path.fl-edge.sel"),
      says: view.querySelector("[data-wf-say]").textContent };
    // the Close button does the same
    click(pick("state:reviewing-stories")); await until(() => !panel.hidden, "reopened");
    click(panel.querySelector("button[aria-label='Close the details']")); await until(() => panel.hidden, "Close");
    out.close = { hidden: panel.hidden, focusBack: document.activeElement.dataset.pick };
    // a click on the same again puts it away
    click(pick("state:drafting-stories")); await until(() => !panel.hidden, "again"); click(pick("state:drafting-stories")); await until(() => panel.hidden, "toggled");
    out.toggled = true;
    out.page = sideways();
    out.under = null;
    click(pick("state:drafting-stories")); await until(() => !panel.hidden, "for the layout");
    out.layout = { panelTop: panel.getBoundingClientRect().top, canvasBottom: view.querySelector(".wf-canvas").getBoundingClientRect().bottom,
      panelRight: panel.getBoundingClientRect().right, viewport: document.documentElement.clientWidth, page: sideways() };
  } catch (e) { out.error = String(e) + " | done: " + Object.keys(out) + " | " + JSON.stringify(out.edge && out.edge.links); }
  document.getElementById("out").textContent = JSON.stringify(out);
})();
"""

DMS = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector("[data-wf-view] .wf-canvas svg"), "the graph");
    const view = document.querySelector("[data-wf-view]"), panel = view.querySelector(".wf-detail");
    const pick = (k) => view.querySelector(`[data-pick="${k}"]`) || (() => { throw new Error("nothing to pick: " + k + " among " + [...view.querySelectorAll("[data-pick]")].map((n) => n.dataset.pick)); })();
    // ways out of an automated state are dotted and say auto; a person's way out says neither
    const said = (g) => [...g.querySelectorAll("text")].map((t) => t.textContent).join(" ");  // what is drawn, not its hover title
    const autos = [...view.querySelectorAll("g.wf-elabel.auto")].map(said);
    out.autos = autos;
    out.dotted = view.querySelectorAll("path.fl-edge.auto").length;
    out.plain = [...view.querySelectorAll("g.wf-elabel:not(.auto):not(.muted)")].map(said);
    out.legend = view.querySelector(".legend").textContent;
    click(pick("edge:revised"));
    await until(() => !panel.hidden, "the panel");
    out.auto = { title: panel.querySelector("h3").textContent, chips: [...panel.querySelectorAll(".wf-chip")].map((c) => c.textContent), text: panel.textContent };
    click(pick("state:in-review"));
    await until(() => panel.querySelector("h3").textContent === "In review", "the decision");
    out.gate = { text: panel.textContent, ways: [...panel.querySelectorAll("button.wf-link")].map((b) => b.textContent) };
  } catch (e) { out.error = String(e) + " | done: " + Object.keys(out) + " | " + JSON.stringify(out.edge && out.edge.links); }
  document.getElementById("out").textContent = JSON.stringify(out);
})();
"""

PROPOSED = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelectorAll("[data-wf-view] .wf-canvas svg").length === 2, "both graphs");
    const views = [...document.querySelectorAll("[data-wf-view]")];
    out.ids = views.map((v) => v.dataset.wfView);
    const view = views[1], panel = view.querySelector(".wf-detail");
    const pick = (k) => view.querySelector(`[data-pick="${k}"]`) || (() => { throw new Error("nothing to pick: " + k + " among " + [...view.querySelectorAll("[data-pick]")].map((n) => n.dataset.pick)); })();
    click(pick("edge:drafted"));
    await until(() => !panel.hidden, "the proposed way out");
    out.proposed = { text: panel.textContent, activeOpen: !views[0].querySelector(".wf-detail").hidden };
    key(document.activeElement.isConnected ? document.activeElement : panel, "Escape");
    await until(() => panel.hidden, "Escape on the proposed graph");
    out.closed = true;
  } catch (e) { out.error = String(e) + " | done: " + Object.keys(out) + " | " + JSON.stringify(out.edge && out.edge.links); }
  document.getElementById("out").textContent = JSON.stringify(out);
})();
"""


def served(hub, path, script, width, height, propose=None):
    """The page at ``path`` as the app gives it to Lee, with its stylesheet and script inline, and ``script`` run on load."""
    app = App(hub, dev=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}{path}", headers={"Cookie": "nova_as=lee"})
        page = urllib.request.urlopen(req).read().decode()
    finally:
        httpd.shutdown()
    page = page.replace('<link rel="stylesheet" href="/static/app.css">', "<style>" + assets.CSS + "</style>")
    page = page.replace('<script src="/static/app.js" defer></script>', "")
    out = ("<pre id=out></pre><script>const out = {}; window.onerror = (m, u, l) => { out.error = String(m) + ' @' + l;"
           " document.getElementById('out').textContent = JSON.stringify(out); };</script>"
           "<script>" + assets.JS.replace("</script", "<\\/script") + "</script>"
           "<script>window.addEventListener('load', () => {" + script + "});</script></body>")
    return _run(page.replace("</body>", out), width, height, path)


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_a_click_or_a_key_on_a_state_or_a_way_out_opens_its_details_beside_the_graph(firm, width, height):  # noqa: F811
    got = served(firm, "/workflows/project-management-epic", BREAKDOWN, width, height)
    assert got.get("error") is None, got.get("error")
    assert got["start"]["hidden"] and got["start"]["hint"]
    for words in ("agent here could do", "taken with no one", "runs 2 automations"):
        assert words in got["start"]["legend"]
    # what can be reached: states, ways out, automations and where a record enters, each a button with a name
    picks = {p["k"]: p for p in got["pickable"]}
    assert {"start", "state:drafting-stories", "state:reviewing-stories", "state:in-progress", "edge:drafted", "edge:approved", "edge:dropped"} <= set(picks)
    assert all(p["role"] == "button" and p["tab"] == "0" and p["label"] for p in picks.values())
    assert any(k.startswith("do:approved:") for k in picks)
    # the AI mark says which agent
    assert got["aiMark"] == 1 and got["ai"] and "Project assistant" in got["ai"][0]
    assert got["marks"]["n"] == "5" and got["marks"]["a"] and "runs 5 automations" in got["marks"]["title"]
    # a state: the work, the agent by name with its skill, model, thinking and risk; marked; the graph stays
    st = got["state"]
    assert st["title"] == "Drafting stories" and st["region"] == "region" and st["named"] and st["marked"] and st["pressed"] == "true"
    assert st["graphStill"] and "Details of Drafting stories are open" in st["says"]
    for words in ("Draft the stories of the epic", "Project assistant", "Skill: Projects breakdown", "Thinking: medium",
                  "Highest risk it may take: low", "Due: in 1 day", "Ways out", "Drafted"):
        assert words in st["text"], words
    assert st["agentTag"] == ["AI"]
    # a way out: its automations in order, in plain English, with the raw action id small
    ed = got["edge"]
    assert ed["marked"] and ed["stateUnmarked"]
    assert len(ed["items"]) == 5
    assert "Makes one Story for each row of Draft stories." in ed["items"][0] and "action: record.create" in ed["items"][0]
    assert "clears Draft stories" in ed["items"][1] and "Waits for" in ed["items"][1]
    assert "Whoever does the work in Reviewing stories" in ed["text"] and "Then the record moves to In progress" in ed["text"]
    assert got["followed"] == "In progress"
    assert got["doBox"]["marked"] == "make" and got["doBox"]["key"] == "do:approved:make"
    # the keyboard
    assert got["enter"]["focus"] == "H3" and "No one starts it by hand" in got["enter"]["text"]
    assert got["space"]["title"] == "Reviewing stories" and got["space"]["focus"] and "Keep, change or drop the drafted stories" in got["space"]["text"]
    assert got["escape"]["hidden"] and got["escape"]["emptied"] and got["escape"]["focusBack"] == "state:reviewing-stories"
    assert got["escape"]["unmarked"] and got["escape"]["says"] == "Details closed."
    assert got["close"] == {"hidden": True, "focusBack": "state:reviewing-stories"} and got["toggled"]
    # the layout: the page never scrolls sideways; beside the graph on a wide page, under it on a phone
    lay = got["layout"]
    assert got["page"] <= 0 and lay["page"] <= 0 and lay["panelRight"] <= lay["viewport"] + 1
    if width >= 1000:
        assert st["beside"]
    else:
        assert lay["panelTop"] >= lay["canvasBottom"] - 1


def test_a_way_out_taken_with_no_click_is_dotted_and_says_auto_and_a_decision_says_who_signs(firm):  # noqa: F811
    got = served(firm, "/workflows/dms-document", DMS, 1440, 900)
    assert got.get("error") is None, got.get("error")
    assert got["autos"] and all(a.startswith("auto") for a in got["autos"]) and got["dotted"] >= len(got["autos"])
    assert not any(p.startswith("auto") for p in got["plain"])
    assert "taken with no one" in got["legend"]
    a = got["auto"]
    assert a["title"] == "Revise" and "automatic" in a["chips"]
    assert "No one clicks it" in a["text"] and "of 4 ways out" in a["text"] and "Number the new revision" in a["text"]
    g = got["gate"]["text"]
    for words in ("A decision that is signed", "Signed by", "A person, with their passphrase", "Signing says", "Decides between",
                  "Approve and Return to the author"):
        assert words in g, words
    assert got["gate"]["ways"] and "Approve" in got["gate"]["ways"][0]


def test_the_proposed_version_is_drawn_the_same_and_opens_its_details(firm):  # noqa: F811
    source = firm.workflow("project-management-epic")[1]["source"].replace("Put the drafted stories on the epic",
                                                                      "Put the drafted rows on the epic")
    firm.propose_workflow(firm.member("lee"), source, "Say it differently")
    got = served(firm, "/workflows/project-management-epic", PROPOSED, 1440, 900)
    assert got.get("error") is None, got.get("error")
    assert got["ids"] == ["wf-boot", "v2-boot"]
    assert "Put the drafted rows on the epic" in got["proposed"]["text"] and not got["proposed"]["activeOpen"] and got["closed"]


# the picture's lines: sampled along each path, against the boxes drawn, by what the page itself says (data-from,
# data-to, data-node), so a line that runs through a box is found whatever way it is built
ROUTES = SCRIPT + """
(async () => {
  try {
    await until(() => document.querySelector("[data-wf-view] .wf-canvas svg"), "the graph");
    const svg = document.querySelector("[data-wf-view] .wf-canvas svg");
    const boxes = [...svg.querySelectorAll("g.wf-node[data-node]")].map((g) => {
      const m = /translate\\(([-\\d.]+) ([-\\d.]+)\\)/.exec(g.getAttribute("transform")), r = g.querySelector("rect.box");
      return { id: g.dataset.node, x: +m[1], y: +m[2], w: +r.getAttribute("width"), h: +r.getAttribute("height"),
        words: [...g.querySelectorAll("text")].map((t) => t.textContent).join(" ") };
    });
    const IN = 3;  // a point is inside a box when it is this far in from every side
    out.boxes = boxes.length;
    out.lines = [...svg.querySelectorAll("path.fl-edge[data-from]")].map((p) => {
      const from = p.dataset.from, to = p.dataset.to, len = p.getTotalLength(), through = [];
      for (let at = 0; at <= len; at += 2) {
        const pt = p.getPointAtLength(at);
        for (const b of boxes) if (pt.x > b.x + IN && pt.x < b.x + b.w - IN && pt.y > b.y + IN && pt.y < b.y + b.h - IN && !through.includes(b.id)) through.push(b.id);
      }
      return { from, to, through };
    });
    out.words = Object.fromEntries(boxes.map((b) => [b.id, b.words]));
  } catch (e) { out.error = String(e) + " | done: " + Object.keys(out); }
  document.getElementById("out").textContent = JSON.stringify(out);
})();
"""


def test_no_arrow_of_the_epic_workflow_runs_through_a_box_and_the_way_back_goes_round_the_automations(firm):  # noqa: F811
    """"Draft again" goes back to Drafting stories from an automation that sits beside "Make a story for each row"
    in its row: the line out of its side ran through that box and out of the other side, so it read as if making the
    stories sent the epic back to drafting. A way that would pass through a box of its row leaves by the gap between
    the rows instead."""
    got = served(firm, "/workflows/project-management-epic", ROUTES, 1440, 900)
    assert got.get("error") is None, got.get("error")
    words = got["words"]
    assert got["lines"] and got["boxes"] > 10
    through = {f'{ln["from"]} > {ln["to"]}': [words[b] for b in ln["through"]] for ln in got["lines"] if ln["through"]}
    assert not through, through
    back = [ln for ln in got["lines"] if ln["to"] == "s:drafting-stories" and ln["from"].startswith("a:")]
    assert back, "the way back to Drafting stories, from the automation that says what to change"
    assert "Say what to change" in words[back[0]["from"]]
    assert any("Make a story for each row" in w for w in words.values())  # the box it used to run through is there
