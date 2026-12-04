"""The move dialog's "Discard what you typed?" question, in headless Chrome with the real script: a refusal the person
typed nothing into closes silently; a refusal that holds their typing, and typing with no refusal, ask first.

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

import html as htmllib
import json
import os
import subprocess
import tempfile

import pytest

from conftest import UNTIL_JS
from nova.web import assets
from test_wiki_editor import _chrome

FORM = ('<main><h1>Move</h1><div data-modal-body><form method="post" action="/move">{alert}'
        '<textarea name="note">{note}</textarea></form></div></main>')

SCRIPT = UNTIL_JS + """
const out = {asked: []};
window.confirm = (m) => { out.asked.push(m); return false; };   // answering no keeps the dialog, so it shows
const FORM = %s;
let typed = "";
window.fetch = (url, opts) => {
  if (opts && opts.method === "POST") {
    const note = new URLSearchParams(opts.body).get("note") || "";
    const html = FORM.replace("{alert}", '<p role="alert">Refused.</p>').replace("{note}", note);
    return Promise.resolve({ ok: false, status: 409, redirected: false, text: () => Promise.resolve(html) });
  }
  return Promise.resolve({ ok: true, status: 200, redirected: false, url: String(url), text: () => Promise.resolve(FORM.replace("{alert}", "").replace("{note}", "")) });
};
const dlg = () => document.querySelector("dialog.form-modal");
const open = async () => { document.getElementById("go").click(); await until(() => dlg() && dlg().querySelector("textarea"), "the form"); };
const refuse = async () => { dlg().querySelector("form").requestSubmit(); await until(() => dlg() && dlg().querySelector("[role=alert]"), "the refusal"); };
const type = (t) => { const a = dlg().querySelector("textarea"); a.value = t; a.dispatchEvent(new Event("input", { bubbles: true })); };
const x = () => { const n = out.asked.length; dlg().querySelector(".fm-close").click(); return out.asked.length - n; };
const say = () => { document.getElementById("out").textContent = JSON.stringify(out); };
(async () => {
  try {
    await open(); await refuse(); out.refusedUntyped = x();
    dlg() && dlg().querySelector(".fm-close") && (dlg().close(), dlg().remove());
    await new Promise((r) => setTimeout(r, 50));
    await open(); type("a long note"); await refuse(); out.refusedTyped = x();
    dlg().close(); await new Promise((r) => setTimeout(r, 50));
    await open(); type("hello"); out.typedOnly = x();
  } catch (e) { out.error = e.message; }
  say();
})();
""" % json.dumps(FORM)


def test_discard_question_only_when_something_was_typed():
    exe = _chrome()
    if not exe:
        pytest.skip("no headless Chrome here")
    doc = ("<!doctype html><meta charset=utf-8><body><a id=go href='/move' data-modal>Move</a><pre id=out></pre><script>"
           + assets.JS.replace("</script", "<\\/script") + "</script><script>window.addEventListener('load', () => {"
           + SCRIPT + "});</script></body>")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        env = dict(os.environ)
        if os.environ.get("NOVA_TEST_CHROME_LIBS"):
            env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
        try:
            ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/u",
                                  "--virtual-time-budget=300000", "--dump-dom", "file://" + path],
                                 capture_output=True, text=True, timeout=60, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            pytest.skip(f"Chrome did not run: {exc}")
    if ran.returncode != 0 or '<pre id="out">' not in ran.stdout:
        pytest.skip("Chrome did not run: " + ran.stderr[-300:])
    said = htmllib.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0])
    assert said.strip(), "the page said nothing before Chrome dumped it; Chrome's stderr ended: " + ran.stderr[-500:]
    got = json.loads(said)
    assert "error" not in got, got["error"]
    assert got["refusedUntyped"] == 0
    assert got["refusedTyped"] == 1
    assert got["typedOnly"] == 1
