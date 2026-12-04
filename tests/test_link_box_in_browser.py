"""The editors' link box (``[[``) and selection, in headless Chrome, with the page's own script and only the hub's answers
stubbed (as in tests/test_chat_attach_in_browser.py).

What it holds to: the box lists a title that starts with the words first, then other titles, then what was found by key
or in a body, whatever order the hub found them in; Enter picks the highlighted row, also when it is pressed before the
list has caught up with the last words typed, and only when nothing is offered are the words taken as typed; a link goes
into the text at the caret, inside the sentence, never as a paragraph of its own; and a triple click selects its own
block, so typing over it does not join the next one.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

from conftest import UNTIL_JS  # noqa: F401
from test_chat_page_in_browser import CID, _doc, _run

BODY = """
<div id="box" style="position:relative"><input id="ask" type="text"><datalist id="own">
<option value="Release checklist"><option value="Checklists we keep"><option value="Onboarding"></datalist></div>
<div id="ed" contenteditable="true"><p id="sentence">This month we bid on&nbsp;</p><h2>Approach and work plan</h2>
<ul><li id="item">First item<ul><li>Nested</li></ul></li><li>Second item</li></ul></div>
"""

SCRIPT = UNTIL_JS + """
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
const ask = document.getElementById("ask"), ed = document.getElementById("ed");
const shown = () => [...document.querySelectorAll(".link-menu li")].map((li) => li.querySelector("b").textContent);
const key = (k) => { const ev = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }); ask.dispatchEvent(ev); return ev; };
const typeIn = (t) => { ask.value = t; ask.dispatchEvent(new Event("input", { bubbles: true })); };
const words = {}, done = [];
const picker = PH.linkPicker(ask, "WikiPage", "own", words, () => done.push(ask.value), { first: true, settle: true });
const row = (target, w) => ({ target, words: w, about: "x" });
(async () => {
  try {
    picker.open(true);
    // the order: a title that starts with the words, then others, then what was found by key or in a body
    CFG.suggest = [row("SBIR-1", "Proposal for the agency (SBIR topics: December 2026)"),
                   row("SBIRB-2", "SBIR topics: December 2026"),
                   row("SBIR-7", "Something else"),
                   row("WIKI-3", "SBIR topics: a plan")];
    typeIn("sbir topics: dec");
    await until(() => shown().length, "the list");
    out.ranked = shown();
    out.first = document.querySelector(".link-menu li[aria-selected=true] b").textContent;
    // the pages of the editor's own kind take part: those starting with the words go first
    CFG.suggest = [row("WIKI-9", "Weekly check-in notes"), row("SBIR-1", "Proposal"), row("CHK-1", "A thing")];
    typeIn("check");
    await until(() => shown()[0] === "Checklists we keep", "the own pages");
    out.mixed = shown();
    // a record named by its key exactly stays first
    CFG.suggest = [row("DOC-1", "Checklists of the day"), row("DOC-7", "Unrelated title")];
    typeIn("doc-7");
    await until(() => shown().length === 2 && shown()[0] === "Unrelated title", "the key first");
    out.byKey = shown();
    // Enter takes the highlighted row; it does not add the words as typed
    CFG.suggest = [row("SBIRB-2", "SBIR topics: December 2026"), row("SBIR-1", "Proposal")];
    typeIn("SBIR topics: Dec");
    await wait(400);
    const e1 = key("Enter");
    out.enter = { prevented: e1.defaultPrevented, value: ask.value, done: done.slice(), shown: words["SBIRB-2"], hidden: document.querySelector(".link-menu").hidden };
    // Enter pressed at once, before the list has been asked, waits for it and takes its first row
    done.length = 0;
    typeIn("SBIR topics: Dec");
    const e2 = key("Enter");
    await until(() => done.length, "the pick");
    out.early = { prevented: e2.defaultPrevented, value: ask.value, done: done.slice() };
    // nothing offered: the words as they were typed are what is added
    CFG.suggest = [];
    done.length = 0;
    typeIn("A page not made yet");
    key("Enter");
    await until(() => done.length, "the free words");
    out.nothing = { value: ask.value, done: done.slice() };
    picker.open(false);

    // a link goes in at the caret, inside the sentence
    const p = document.getElementById("sentence");
    ed.focus();
    const r = document.createRange(); r.setStart(p.firstChild, p.firstChild.length); r.collapse(true);
    const s = getSelection(); s.removeAllRanges(); s.addRange(r);
    document.execCommand("insertHTML", false, PH.mentionHtml("SBIR topics: December 2026", "SBIR topics: December 2026"));
    document.execCommand("insertText", false, "and won.");
    PH.freezeMentions(ed);
    out.blocks = [...ed.children].map((c) => c.tagName);
    out.sentence = ed.children[0].textContent.replace(/\\u00a0/g, " ");
    const m = ed.querySelector("#sentence [data-mention]");
    out.link = { inSentence: !!m, frozen: m && m.getAttribute("contenteditable"), target: m && m.dataset.mention };

    // a triple click selects the block it began in
    PH.clampTripleClick(ed);
    const triple = (from, toNode, toOff) => {
      const q = document.createRange(); q.setStart(from, 0); q.setEnd(toNode, toOff);
      const t = getSelection(); t.removeAllRanges(); t.addRange(q);
      ed.dispatchEvent(new MouseEvent("mouseup", { detail: 3, bubbles: true }));
      return getSelection().getRangeAt(0);
    };
    const para = ed.children[0], h2 = ed.children[1];
    let g = triple(para.firstChild, h2, 0);  // what Chrome selects: to the start of the next block
    out.paraEnd = { inPara: para.contains(g.endContainer), covers: g.toString().startsWith("This month") };
    document.execCommand("insertText", false, "Replaced.");
    out.afterType = [...ed.children].map((c) => c.tagName + ":" + c.textContent.replace(/\\u00a0/g, " ")).slice(0, 2);
    // an item that holds a list: the nested list is not part of its text
    const item = document.getElementById("item");
    g = triple(item.firstChild, item.querySelector("ul li"), 0);
    out.item = { text: g.toString(), nestedKept: !g.toString().includes("Nested") };
    // a selection that is not a triple click is left as it is
    const q2 = document.createRange(); q2.setStart(para.firstChild, 0); q2.setEnd(h2.firstChild, 3);
    getSelection().removeAllRanges(); getSelection().addRange(q2);
    ed.dispatchEvent(new MouseEvent("mouseup", { detail: 1, bubbles: true }));
    out.drag = getSelection().getRangeAt(0).endContainer === h2.firstChild;
    say();
  } catch (e) { out.error = e.message; say(); }
})();
"""


def test_the_link_box_ranks_titles_first_enter_takes_the_highlighted_row_and_a_link_goes_in_at_the_caret():
    cfg = {"cid": CID, "messages": [], "chats": [], "agents": [], "suggest": []}
    got = _run(_doc(SCRIPT, BODY, cfg), 1024, 768)
    assert got["ranked"] == ["SBIR topics: December 2026", "Proposal for the agency (SBIR topics: December 2026)",
                             "Something else", "SBIR topics: a plan"]
    assert got["first"] == "SBIR topics: December 2026"
    assert got["mixed"][:3] == ["Checklists we keep", "Release checklist", "Weekly check-in notes"]
    assert got["byKey"] == ["Unrelated title", "Checklists of the day"]
    assert got["enter"] == {"prevented": True, "value": "SBIRB-2", "done": ["SBIRB-2"],
                            "shown": "SBIR topics: December 2026", "hidden": True}
    assert got["early"] == {"prevented": True, "value": "SBIRB-2", "done": ["SBIRB-2"]}
    assert got["nothing"] == {"value": "A page not made yet", "done": ["A page not made yet"]}
    assert got["blocks"] == ["P", "H2", "UL"]
    assert got["sentence"] == "This month we bid on SBIR topics: December 2026 and won."
    assert got["link"] == {"inSentence": True, "frozen": "false", "target": "SBIR topics: December 2026"}
    assert got["paraEnd"] == {"inPara": True, "covers": True}
    assert got["afterType"] == ["P:Replaced.", "H2:Approach and work plan"]
    assert got["item"] == {"text": "First item", "nestedKept": True}
    assert got["drag"] is True
