"""A page's tables and its full-window editor's title.

A table in a page's text keeps a link's alias bar in its cell (``[[SBIR-1|SBIR-1]]``, as the SBIR batch writes it), wraps between
words, breaks inside a word only when that word alone is wider than the cell, and fits the page: one wider than the page's column
takes the comments margin's width too when no comment is there, and one still wider scrolls and says so.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

import re

from nova import markup
from nova.web import assets
from test_projects_board import _measure

HEAD = ["Topic", "Title", "Agency", "Closes", "Fit", "Recommended", "Assignee", "Proposal"]
ROWS = [["DEMO-C01-01", "Open-source workflow tools for reproducible scientific computing", "Department of Energy", "2027-01-25", "strong", "yes", "@ethan", "[[SBIR-1|SBIR-1]]"],
        ["DEMO-C01-02", "Machine learning for noisy sensor data in energy systems", "Department of Energy", "2027-01-25", "strong", "yes", "@ethan", "[[SBIR-2|SBIR-2]]"],
        ["DEMO-N02-01", "Research data pipelines on shared cloud infrastructure", "National Science Foundation", "2027-02-08", "strong", "yes", "", ""]]
ADDRESS = ["DEMO-N02-02", "A cell with an address", "Docs", "2027-02-08", "weak", "no", "", "https://example.org/a/very/long/address/that/does/not/break/anywhere/at/all/0123456789/index.html"]


def RESOLVE(target):                                    # a page's own links: the words are the title unless the link has its own
    return f"/records/SbirProposal/{target.lower()}", "DEMO-C01-01 Open-source workflow tools for reproducible scientific computing", True


def table_md(rows=ROWS) -> str:
    return "\n".join(["| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)] + ["| " + " | ".join(r) + " |" for r in rows])


def page(thread: bool = False, rows=ROWS) -> str:
    """A page as the record page draws it: the text in its article, the comments margin beside it, in a main of the width the
    1440 px window gives it after the two navigation columns."""
    side = ('<aside class="comments-side"><h2>Comments <span class="muted">%d</span></h2>%s</aside>'
            % (int(thread), '<ul class="threads"><li class="thread"><p>A comment.</p></li></ul>' if thread else
               '<p class="muted">Select words on the page, then Comment, to comment on them.</p>'))
    return ('<!doctype html><meta charset=utf-8><link rel="stylesheet" href="/static/app.css"><body>'
            '<main style="margin:0;padding:0;width:876px"><div class="page-with-side">'
            f'<article class="page-body"><div class="prose">{markup.render(table_md(rows), RESOLVE)}</div></article>{side}</div></main>'
            "<script>" + assets.JS.replace("</script", "<\\/script") + "</script></body>")


READ = """
const art = document.querySelector('article.page-body'), box = art.querySelector('.tablewrap'), side = art.parentElement;
const probe = document.createElement('span');
probe.style.cssText = 'display:inline-block;white-space:nowrap;position:absolute;visibility:hidden';
document.body.appendChild(probe);
const broken = []; let addr = 0;
for (const td of box.querySelectorAll('td, th')) {
  if (/^https?:/.test(td.textContent)) { addr = td.getBoundingClientRect().width; continue; }   // an address may break, at the cell's cap
  const cs = getComputedStyle(td), room = td.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  for (const w of td.textContent.match(/[^\\s-]+-?/g) || []) {                // a hyphen is a place to break between words
    probe.style.font = cs.font; probe.textContent = w;
    if (probe.getBoundingClientRect().width > room + 1) broken.push([w, room]);
  }
}
const hint = box.nextElementSibling;
return {addr, wide: side.classList.contains('wide'), scrolls: box.scrollWidth > box.clientWidth + 1, broken,
        hint: !!(hint && hint.classList.contains('table-hint')), page: document.documentElement.scrollWidth,
        cells: box.querySelectorAll('tbody tr:first-child td').length,
        links: [...box.querySelectorAll('a.mention, span.mention')].map((a) => a.textContent)};
"""


def test_an_alias_link_stays_in_its_cell_and_shows_its_words():
    html = markup.render("| Topic | Proposal |\n|---|---|\n| DEMO-1 | [[SBIR-1|SBIR-1]] |", RESOLVE)
    assert html.count("<td>") == 2 and 'data-mention="SBIR-1|SBIR-1"' in html and ">SBIR-1</a>" in html
    assert markup._cells("| a | [[K-1|k one]] | b |") == ["a", "[[K-1|k one]]", "b"]
    assert markup._cells("| a | [[K-1]] | b |") == ["a", "[[K-1]]", "b"]


def test_the_visual_editor_reads_a_table_cell_the_same_way_as_the_server():
    # the same cut of a row in the editor's script (nova/web/assets.py, MD) as in markup.py
    assert r'split(/\|(?![^\[\]\n]*\]\])/)' in assets.JS
    assert markup.CELL_BREAK.pattern == r"\|(?![^\[\]\n]*\]\])"


def test_a_pages_tables_wrap_between_words_and_the_editors_title_wraps_too():
    rule = assets.CSS.split(".prose th,.prose td{", 1)[1].split("}", 1)[0]
    assert "overflow-wrap:break-word" in rule and "anywhere" not in rule and "break-all" not in rule and "max-width:32em" in rule
    t = assets.CSS.split("textarea.live-title{", 1)[1].split("}", 1)[0]
    assert "overflow:hidden" in t and "resize:none" in t and "white-space:pre-wrap" in t
    assert 'el("textarea", { class: "live-title", rows: "1"' in assets.JS and "function growTitle()" in assets.JS
    assert 'el("input", { type: "text", class: "live-title"' not in assets.JS            # no one-line box that cuts a long title


def test_in_a_browser_a_pages_table_fits_its_column_by_taking_the_free_margin_and_keeps_every_word_whole():
    got = _measure(page(), 1440, READ)
    assert got["cells"] == len(HEAD) and got["links"][:2] == ["SBIR-1", "SBIR-2"], got
    assert got["broken"] == [], got["broken"]                       # no cell is narrower than its widest word (an address apart)
    assert got["wide"] and not got["scrolls"] and not got["hint"], got
    assert got["page"] <= 1440, got


def test_in_a_browser_with_a_comment_in_the_margin_the_margin_stays_and_a_table_too_wide_scrolls_and_says_so():
    got = _measure(page(thread=True), 1440, READ)
    assert not got["wide"] and got["scrolls"] and got["hint"], got
    assert got["page"] <= 1440, got


def test_in_a_browser_an_address_alone_wider_than_a_cell_breaks_at_the_cells_cap_and_other_words_stay_whole():
    got = _measure(page(rows=ROWS + [ADDRESS]), 1440, READ)
    assert got["broken"] == [], got["broken"]
    assert 0 < got["addr"] < 560, got                               # the address breaks at the cap (32em); it does not make the table as wide as itself
