"""Answering work in a dialog, in headless Chrome, with the real script and style: while the answer is being sent the
button that was pressed says "Working…" (with the journey's spinner) and stays that way until the page moves on, however
long that takes; and the page it moves on to is drawn once. The server here is a stand-in that is slow to answer and says
where to go the way the real one does for a dialog's post (``X-Redirect``, tests/test_web_answer_speed.py).

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

import html as htmllib
import json
import os
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nova.web import assets
from test_wiki_editor import _chrome

HEAD = "<!doctype html><meta charset=utf-8><style>" + assets.CSS + "</style>"
JS = "<script>" + assets.JS.replace("</script", "<\\/script") + "</script>"

HOME = HEAD + """<body><main><a data-modal href="/answer">Keep it…</a></main>""" + JS + """<script>
window.addEventListener("load", async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  document.querySelector("a[data-modal]").click();
  for (let i = 0; i < 100 && !document.querySelector("dialog[open] form button"); i++) await wait(50);
  const b = document.querySelector("dialog[open] form button");
  // what a person looks at while they wait: written whenever the button changes (the page moves on before a timer would run)
  new MutationObserver(() => {
    sessionStorage.seen = JSON.stringify({ label: b.textContent.trim(), disabled: b.disabled,
                                           spinner: !!b.querySelector(".jr-spin"), busy: b.form.getAttribute("aria-busy") });
  }).observe(b, { childList: true, attributes: true, subtree: true });
  b.click();
});
</script></body>"""
ANSWER = HEAD + """<body><main><div data-modal-body><h1>Keep it</h1>
<form method="post" action="/post"><input type="hidden" name="outcome" value="keep"><button class="primary">Keep it</button></form>
</div></main></body>"""
DONE = HEAD + """<body><main><pre id="out"></pre></main><script>
document.getElementById("out").textContent = sessionStorage.seen || "";
</script></body>"""


def test_the_button_says_it_is_working_until_the_page_moves_on_and_the_page_is_drawn_once():
    exe = _chrome()
    if not exe:
        pytest.skip("no headless Chrome here")
    seen = {"done": 0, "posts": [], "modal": []}

    class One(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/done":
                seen["done"] += 1
            page = {"/": HOME, "/answer": ANSWER, "/done": DONE}.get(self.path.split("?")[0])
            self.send_response(200 if page else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((page or "").encode())

        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen["posts"].append(self.path)
            seen["modal"].append(self.headers.get("X-Modal"))
            time.sleep(1.5)  # slower than the old fifteen-second guard would matter here: the point is it is still busy
            self.send_response(204)
            self.send_header("X-Redirect", "/done#work")
            self.end_headers()

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), One)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ)
            if os.environ.get("NOVA_TEST_CHROME_LIBS"):
                env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
            said = ""
            for attempt in range(3):
                try:
                    ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox",
                                          f"--user-data-dir={tmp}/u{attempt}", "--window-size=1024,768",
                                          f"--virtual-time-budget={12000 * (attempt + 1)}", "--dump-dom",
                                          f"http://127.0.0.1:{server.server_port}/"],
                                         capture_output=True, text=True, timeout=90, env=env)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    pytest.skip(f"Chrome did not run: {exc}")
                if ran.returncode != 0:
                    pytest.skip("Chrome did not run: " + ran.stderr[-300:])
                if '<pre id="out">' in ran.stdout:
                    said = htmllib.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0])
                if said.strip():
                    break
                seen["done"], seen["posts"], seen["modal"] = 0, [], []
    finally:
        server.shutdown()
    assert said.strip(), "the answer never moved the page on"
    got = json.loads(said)
    assert got == {"label": "Working…", "disabled": True, "spinner": True, "busy": "true"}, got
    assert seen["posts"] == ["/post"] and seen["modal"] == ["1"] and seen["done"] == 1, seen
