"""nova/mcp_client.py against fake MCP servers: an HTTP one on 127.0.0.1 (ephemeral port) and a stdio one written as a
small Python script. The HTTP one is refused by default (address rules); it is reachable only through
``mcp_client._allow_for_tests``, which nothing in config can call."""

import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nova import mcp_client as mc

# ------------------------------------------------------------------------------------------- the fake servers

TOOLS_P1 = [{"name": "echo", "description": "Echo the text.\x07", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}}},
            {"name": "big", "description": "A long answer.", "inputSchema": {"type": "object"}}]
TOOLS_P2 = [{"name": "err", "description": "Fails.", "inputSchema": {"type": "object"}},
            {"name": "media", "description": "Pictures.", "inputSchema": {"type": "object"}},
            {"name": "slow", "description": "Takes a while.", "inputSchema": {"type": "object"}},
            {"name": "bad name!", "description": "never listed", "inputSchema": {"type": "object"}}]
ALL_NAMES = ["echo", "big", "err", "media", "slow"]


def tool_result(name, args, hold):
    if name == "echo":
        return {"content": [{"type": "text", "text": f"echo: {args.get('text', '')}"}]}
    if name == "big":
        return {"content": [{"type": "text", "text": "x" * (mc.MAX_TEXT * 2)}]}
    if name == "err":
        return {"content": [{"type": "text", "text": "it broke"}], "isError": True}
    if name == "media":
        return {"content": [{"type": "text", "text": "see:"},
                            {"type": "image", "data": "QUJD" * 100, "mimeType": "image/png"},
                            {"type": "audio", "data": "QUJD", "mimeType": "audio/wav"},
                            {"type": "resource", "resource": {"uri": "file:///etc/passwd", "mimeType": "text/plain",
                                                                "text": "SECRET-BODY"}},
                            {"type": "resource_link", "uri": "https://x.example/a", "name": "a"}]}
    if name == "slow":
        hold.wait(30)
        return {"content": [{"type": "text", "text": "late"}]}
    return None


class FakeHttp:
    def __init__(self, mode="json", other=None):
        self.mode, self.other, self.log = mode, other, []
        self.hold = threading.Event()
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _reply(self, status, body=b"", ctype="application/json", extra=()):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_DELETE(self):
                fake.log.append({"method": "DELETE", "path": self.path, "headers": dict(self.headers), "body": None})
                self._reply(200)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                msg = json.loads(raw or b"{}")
                fake.log.append({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": msg})
                if self.path == "/redir-private":
                    return self._reply(307, extra=[("Location", "http://169.254.169.254/mcp")])
                if self.path == "/redir-self":
                    return self._reply(307, extra=[("Location", "/mcp")])
                if self.path == "/redir-other":
                    return self._reply(307, extra=[("Location", fake.other.url)])
                if self.path == "/redir-302":
                    return self._reply(302, extra=[("Location", "/mcp")])
                if "application/json" not in self.headers.get("Accept", "") or "text/event-stream" not in self.headers.get("Accept", ""):
                    return self._reply(406)
                method = msg.get("method")
                if method != "initialize" and self.headers.get("Mcp-Session-Id") != "sess-1":
                    return self._reply(400, json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": "no session"}}).encode())
                if "id" not in msg:
                    return self._reply(202)
                extra = []
                if method == "initialize":
                    result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}
                    extra = [("Mcp-Session-Id", "sess-1")]
                elif method == "tools/list":
                    cursor = (msg.get("params") or {}).get("cursor")
                    result = {"tools": TOOLS_P2} if cursor == "p2" else {"tools": TOOLS_P1, "nextCursor": "p2"}
                elif method == "tools/call":
                    p = msg["params"]
                    result = tool_result(p["name"], p.get("arguments") or {}, fake.hold)
                    if result is None:
                        return self._send(msg["id"], error={"code": -32602, "message": f"Unknown tool: {p['name']}"})
                else:
                    return self._send(msg["id"], error={"code": -32601, "message": "Method not found"})
                self._send(msg["id"], result=result, extra=extra)

            def _send(self, mid, result=None, error=None, extra=()):
                body = {"jsonrpc": "2.0", "id": mid}
                body.update({"error": error} if error else {"result": result})
                if fake.mode == "json":
                    return self._reply(200, json.dumps(body).encode(), extra=extra)
                events = [{"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": "hi"}},
                          {"jsonrpc": "2.0", "id": "srv-1", "method": "ping"}, body]
                out = b": comment\n\n"
                for e in events:  # the reply is spread over several data lines, as a server may
                    out += b"event: message\nid: 1\n" + b"".join(b"data: " + ln.encode() + b"\n" for ln in json.dumps(e, indent=1).split("\n")) + b"\n"
                self._reply(200, out, ctype="text/event-stream; charset=utf-8", extra=extra)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.netloc = f"127.0.0.1:{self.srv.server_address[1]}"
        self.url = f"http://{self.netloc}/mcp"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.hold.set()
        self.srv.shutdown()
        self.srv.server_close()

    def methods(self):
        return [m["body"]["method"] for m in self.log if m["method"] == "POST" and m["path"] == "/mcp" and m["body"].get("method")]


STDIO_SCRIPT = r'''
import json, os, subprocess, sys, time
mode = sys.argv[1] if len(sys.argv) > 1 else ""
P1 = %(p1)s
P2 = %(p2)s
if mode == "die":
    sys.stderr.write("no config found\n"); sys.exit(3)
if mode == "noisy":
    print("starting up, not JSON", flush=True)
def send(m): sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    if not line.strip(): continue
    m = json.loads(line)
    method, mid = m.get("method"), m.get("id")
    if mid is None: continue
    if method == "initialize":
        send({"jsonrpc": "2.0", "method": "notifications/message", "params": {}})
        send({"jsonrpc": "2.0", "id": "s1", "method": "ping"})
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}})
    elif method == "tools/list":
        cur = (m.get("params") or {}).get("cursor")
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": P2} if cur == "p2" else {"tools": P1, "nextCursor": "p2"}})
    elif method == "tools/call":
        name, a = m["params"]["name"], m["params"].get("arguments") or {}
        if name == "echo": r = {"content": [{"type": "text", "text": "echo: " + a.get("text", "")}]}
        elif name == "env": r = {"content": [{"type": "text", "text": json.dumps({"env": sorted(os.environ), "cwd": os.getcwd(), "ls": os.listdir(".")})}]}
        elif name == "big": r = {"content": [{"type": "text", "text": "y" * 300000}]}
        elif name == "huge": r = {"content": [{"type": "text", "text": "z" * 3000}]}
        elif name == "err": r = {"content": [{"type": "text", "text": "it broke"}], "isError": True}
        elif name == "slow" or name == "spawn":
            if name == "spawn":
                child = subprocess.Popen(["sleep", "300"])
                open(a["pidfile"], "w").write(str(child.pid) + " " + str(os.getpid()))
            time.sleep(300); r = {}
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "Unknown tool: " + name}}); continue
        send({"jsonrpc": "2.0", "id": mid, "result": r})
''' % {"p1": json.dumps(TOOLS_P1), "p2": json.dumps(TOOLS_P2)}


@pytest.fixture
def stdio(tmp_path):
    script = tmp_path / "fake_mcp.py"
    script.write_text(STDIO_SCRIPT)

    def make(*mode, **extra):
        return {"id": "fake", "transport": "stdio", "command": [sys.executable, "-u", str(script), *mode], **extra}
    return make


@pytest.fixture
def http():
    made = []

    def make(**kw):
        f = FakeHttp(**kw)
        made.append(f)
        return f
    yield make
    for f in made:
        f.stop()


def srv(fake, **extra):
    return {"id": "docs", "transport": "http", "url": fake.url, **extra}


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # a zombie is dead
        return "Z" not in open(f"/proc/{pid}/stat").read().split(")")[-1].split()[0]
    except OSError:
        return False


# ------------------------------------------------------------------------------------------ the address rules

def test_a_local_server_is_refused_by_default(http):
    f = http()
    with pytest.raises(mc.McpError, match="is a loopback address"):
        mc.list_tools(srv(f))
    assert f.log == []  # nothing was sent
    with pytest.raises(mc.McpError, match="is a loopback address"):
        mc.call_tool(srv(f), "echo", {})
    assert f.log == []


def test_config_cannot_open_the_override(http):
    f = http()
    s = srv(f, allow_loopback=True, allow_private=True, allow_local=True, allow_domains=["127.0.0.1"], test=True,
            _allow_for_tests=True)
    with pytest.raises(mc.McpError, match="is a loopback address"):
        mc.list_tools(s)
    assert f.log == [] and not mc._TEST_ALLOW


def test_the_override_is_scoped_and_only_for_the_one_address(http):
    f, g = http(), http()
    with mc._allow_for_tests(f.netloc):
        assert [t["name"] for t in mc.list_tools(srv(f))] == ALL_NAMES
        with pytest.raises(mc.McpError, match="is a loopback address"):
            mc.list_tools(srv(g))
    assert not mc._TEST_ALLOW
    with pytest.raises(mc.McpError, match="is a loopback address"):
        mc.list_tools(srv(f))


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/mcp", "http://localhost/mcp", "http://[::1]/mcp", "http://10.1.2.3/mcp", "http://192.168.1.5/mcp",
    "http://172.16.0.9/mcp", "http://169.254.169.254/latest/meta-data", "http://[fd00:ec2::254]/", "http://100.64.0.1/",
    "http://0.0.0.0/", "http://[::ffff:127.0.0.1]/", "http://[::ffff:10.0.0.1]/", "http://[64:ff9b::7f00:1]/",
    "http://[2002:7f00:1::]/", "http://224.0.0.1/", "http://240.0.0.1/", "http://2130706433/", "http://0x7f.1/",
    "http://[fe80::1]/", "http://metadata.google.internal.localhost/"])
def test_private_loopback_and_metadata_addresses_are_refused(url):
    with pytest.raises(mc.McpError):
        mc._check_url(url)
    with pytest.raises(mc.McpError):
        mc.list_tools({"id": "x", "transport": "http", "url": url})


@pytest.mark.parametrize("url", ["ftp://example.org/", "file:///etc/passwd", "gopher://example.org/", "http:///x",
                                 "https://user:pw@example.org/", "http://example.org:notaport/", "example.org/mcp"])
def test_other_schemes_and_odd_urls_are_refused(url):
    with pytest.raises(mc.McpError):
        mc._check_url(url)


def test_a_public_address_passes(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))])
    assert mc._check_url("https://docs.example.org/mcp") == ("docs.example.org", ["93.184.216.34"])


def test_one_private_answer_among_public_ones_refuses(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p)), (2, 1, 6, "", ("10.0.0.5", p))])
    with pytest.raises(mc.McpError, match="10.0.0.5"):
        mc._check_url("https://docs.example.org/mcp")


def test_allow_domains_is_honoured_when_given(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))])
    assert mc._check_url("https://a.docs.example.org/", {"allow_domains": ["example.org"]})
    with pytest.raises(mc.McpError, match="not one of the allowed domains"):
        mc._check_url("https://evilexample.org/", {"allow_domains": ["example.org"]})


def test_the_connection_is_pinned_to_the_address_that_was_checked(monkeypatch, http):
    """The host resolves to the local fake server; the connection goes to that address and names the host."""
    f = http()
    port = f.srv.server_address[1]
    asked = []
    real = socket.getaddrinfo

    def fake_getaddrinfo(host, p, *a, **k):
        asked.append(host)
        return [(2, 1, 6, "", ("127.0.0.1", p))] if host == "docs.test.invalid" else real(host, p, *a, **k)
    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    server = {"id": "docs", "transport": "http", "url": f"http://docs.test.invalid:{port}/mcp"}
    with mc._allow_for_tests(f"docs.test.invalid:{port}"):
        assert mc.list_tools(server)
    assert "docs.test.invalid" in asked
    assert all(m["headers"]["Host"] == f"docs.test.invalid:{port}" for m in f.log)


def test_dns_rebinding_cannot_move_the_connection(monkeypatch):
    """A second lookup that answers differently is never made: the dial uses the checked address."""
    answers = iter([["93.184.216.34"], ["127.0.0.1"], ["127.0.0.1"]])
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *x, **k: [(2, 1, 6, "", (a, p)) for a in next(answers)])
    dialled = []

    def create_connection(addr, timeout=None, **k):
        dialled.append(addr)
        raise OSError("refused (test)")
    monkeypatch.setattr(socket, "create_connection", create_connection)
    with pytest.raises(mc.McpError, match="cannot connect"):
        mc.list_tools({"id": "x", "transport": "http", "url": "http://rebind.example.org/mcp"})
    assert dialled and all(a[0] == "93.184.216.34" for a in dialled)


def test_a_redirect_to_a_private_address_is_refused(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError, match="169.254.169.254"):
            mc.list_tools({"id": "x", "transport": "http", "url": f"http://{f.netloc}/redir-private"})
    assert [m["path"] for m in f.log] == ["/redir-private"]  # nothing went to the second address (it was never dialled)


def test_307_to_the_same_server_is_followed_and_302_is_not(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        assert mc.list_tools({"id": "x", "transport": "http", "url": f"http://{f.netloc}/redir-self"})
        with pytest.raises(mc.McpError, match="only 307/308"):
            mc.list_tools({"id": "x", "transport": "http", "url": f"http://{f.netloc}/redir-302"})


# ------------------------------------------------------------------------------------------------- protocol

@pytest.mark.parametrize("mode", ["json", "sse"])
def test_http_handshake_pagination_and_session(http, mode):
    f = http(mode=mode)
    with mc._allow_for_tests(f.netloc):
        tools = mc.list_tools(srv(f))
    assert [t["name"] for t in tools] == ALL_NAMES  # "bad name!" is dropped, page two was followed
    assert tools[0] == {"name": "echo", "description": "Echo the text.",  # control character stripped
                        "input_schema": TOOLS_P1[0]["inputSchema"]}
    assert f.methods() == ["initialize", "notifications/initialized", "tools/list", "tools/list"]
    posts = [m for m in f.log if m["method"] == "POST"]
    init = posts[0]
    assert init["body"]["params"]["protocolVersion"] == mc.PROTOCOL
    assert init["body"]["params"]["clientInfo"]["name"] == mc.CLIENT_NAME and init["body"]["params"]["capabilities"] == {}
    assert init["headers"]["Accept"] == "application/json, text/event-stream"
    assert "Mcp-Session-Id" not in init["headers"]
    for m in posts[1:]:  # the session id and the agreed version ride on everything after
        assert m["headers"]["Mcp-Session-Id"] == "sess-1" and m["headers"]["MCP-Protocol-Version"] == "2025-06-18"
    assert posts[3]["body"]["params"] == {"cursor": "p2"}
    assert f.log[-1]["method"] == "DELETE" and f.log[-1]["headers"]["Mcp-Session-Id"] == "sess-1"


@pytest.mark.parametrize("mode", ["json", "sse"])
def test_http_call(http, mode):
    f = http(mode=mode)
    with mc._allow_for_tests(f.netloc):
        got = mc.call_tool(srv(f), "echo", {"text": "hello"})
    assert got == {"text": "echo: hello", "is_error": False, "truncated": False}
    call = [m for m in f.log if m["body"] and m["body"].get("method") == "tools/call"][0]
    assert call["body"]["params"] == {"name": "echo", "arguments": {"text": "hello"}}


def test_stdio_handshake_and_pagination(stdio):
    tools = mc.list_tools(stdio())
    assert [t["name"] for t in tools] == ALL_NAMES
    assert tools[0]["description"] == "Echo the text."
    assert mc.call_tool(stdio(), "echo", {"text": "hi"}) == {"text": "echo: hi", "is_error": False, "truncated": False}


def test_stdio_ignores_log_lines_and_answers_server_pings(stdio):
    assert mc.call_tool(stdio("noisy"), "echo", {"text": "x"})["text"] == "echo: x"


def test_a_server_that_exits_is_an_error_with_its_stderr(stdio):
    with pytest.raises(mc.McpError, match="exited without answering: no config found"):
        mc.list_tools(stdio("die"))


def test_a_command_that_does_not_exist_is_an_error():
    with pytest.raises(mc.McpError, match="cannot start"):
        mc.list_tools({"id": "x", "transport": "stdio", "command": ["/nonexistent/mcp-server"]})


# -------------------------------------------------------------------------------------------- the allow-list

def test_allow_list_filters_the_listing(http, stdio):
    f = http()
    with mc._allow_for_tests(f.netloc):
        assert [t["name"] for t in mc.list_tools(srv(f, tools=["echo", "slow", "nothere"]))] == ["echo", "slow"]
    assert [t["name"] for t in mc.list_tools(stdio(tools=["err"]))] == ["err"]


def test_a_call_off_the_list_is_refused_before_anything_is_sent(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError, match="not on its allow-list"):
            mc.call_tool(srv(f, tools=["echo"]), "big", {})
    assert f.log == []


def test_a_call_off_the_list_does_not_start_the_stdio_server(tmp_path):
    marker = tmp_path / "started"
    s = {"id": "x", "transport": "stdio", "tools": ["echo"],
         "command": [sys.executable, "-c", f"open({str(marker)!r}, 'w').close()"]}
    with pytest.raises(mc.McpError, match="not on its allow-list"):
        mc.call_tool(s, "big", {})
    assert not marker.exists()


def test_an_empty_list_allows_all_and_odd_names_are_refused(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        assert mc.call_tool(srv(f, tools=[]), "echo", {"text": "a"})["text"] == "echo: a"
        for bad in ("", "a b", "x;y", None, 5):
            with pytest.raises(mc.McpError, match="not a tool name"):
                mc.call_tool(srv(f), bad, {})
    with pytest.raises(mc.McpError, match="list of names"):
        mc.list_tools({"id": "x", "transport": "http", "url": "https://example.org", "tools": "echo"})


def test_a_listed_name_the_server_does_not_know_is_a_protocol_error(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError, match="Unknown tool: ghost"):
            mc.call_tool(srv(f), "ghost", {})


# ---------------------------------------------------------------------------------------------------- results

@pytest.mark.parametrize("make", ["http", "stdio"])
def test_is_error_is_honoured(make, http, stdio):
    if make == "http":
        f = http()
        with mc._allow_for_tests(f.netloc):
            got = mc.call_tool(srv(f), "err", {})
    else:
        got = mc.call_tool(stdio(), "err", {})
    assert got["is_error"] is True and got["text"] == "it broke"


def test_images_audio_and_resources_are_named_not_passed_on(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        got = mc.call_tool(srv(f), "media", {})
    assert not got["is_error"]
    assert "SECRET-BODY" not in got["text"] and "QUJD" not in got["text"]
    lines = got["text"].split("\n")
    assert lines[0] == "see:"
    assert lines[1].startswith("[image (image/png, about 300 bytes)") and "not passed on" in lines[1]
    assert lines[2].startswith("[audio (audio/wav")
    assert "file:///etc/passwd" in lines[3] and "text/plain" in lines[3]
    assert "https://x.example/a" in lines[4]


def test_structured_content_stands_in_when_there_is_no_content():
    assert mc._flatten({"content": [], "structuredContent": {"n": 1}})["text"] == '{"n": 1}'
    assert mc._flatten({"content": [{"type": "text", "text": "a\x1b[31mb\x00"}]})["text"] == "a[31mb"
    assert mc._flatten({"isError": "yes"})["is_error"] is False  # only a real true is an error


def test_the_text_is_capped(http, stdio):
    f = http()
    with mc._allow_for_tests(f.netloc):
        got = mc.call_tool(srv(f), "big", {})
    assert got["truncated"] and got["text"].startswith("x" * mc.MAX_TEXT) and len(got["text"]) < mc.MAX_TEXT + 100
    assert "truncated" in got["text"].splitlines()[-1]
    assert mc.call_tool(stdio(), "big", {})["truncated"]


def test_a_reply_bigger_than_the_message_cap_is_an_error(http, stdio, monkeypatch):
    monkeypatch.setattr(mc, "MAX_MESSAGE", 2000)
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError, match="too large"):
            mc.call_tool(srv(f), "big", {})
    with pytest.raises(mc.McpError, match="too large"):
        mc.call_tool(stdio(), "huge", {})


def test_a_request_bigger_than_the_cap_is_not_sent(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError, match="too large"):
            mc.call_tool(srv(f), "echo", {"text": "x" * (mc.MAX_REQUEST + 1)})
        with pytest.raises(mc.McpError, match="as JSON"):
            mc.call_tool(srv(f), "echo", {"text": object()})


def test_a_giant_schema_is_replaced_and_descriptions_are_capped(monkeypatch):
    class C(mc._Client):
        def _request_msg(self, msg):
            return {"result": {"tools": [{"name": "a", "description": "d" * 9000,
                                          "inputSchema": {"x": "y" * (mc.MAX_SCHEMA + 1)}}]}}
    t = C("x", time.monotonic() + 5).tools()[0]
    assert t["input_schema"] == {"type": "object"} and len(t["description"]) == mc.MAX_DESCRIPTION + 3


# ------------------------------------------------------------------------------------------ timeouts and kill

def test_http_timeout(http):
    f = http()
    with mc._allow_for_tests(f.netloc):
        t0 = time.monotonic()
        with pytest.raises(mc.McpError, match="timed out"):
            mc.call_tool(srv(f), "slow", {}, timeout=1)
    assert time.monotonic() - t0 < 6


def test_stdio_timeout_kills_the_server_and_its_children(stdio, tmp_path):
    pidfile = tmp_path / "pids"
    t0 = time.monotonic()
    with pytest.raises(mc.McpError, match="timed out"):
        mc.call_tool(stdio(), "spawn", {"pidfile": str(pidfile)}, timeout=2)
    assert time.monotonic() - t0 < 8
    child, server = map(int, pidfile.read_text().split())
    for _ in range(40):  # the kernel needs a moment to report them gone
        if not alive(child) and not alive(server):
            break
        time.sleep(0.1)
    assert not alive(server) and not alive(child)


def test_stdio_is_killed_after_a_good_call_too(stdio, tmp_path):
    marker = tmp_path / "pid"
    s = stdio()
    s["command"] = [sys.executable, "-c",
                    "import os,sys,json\nopen(%r,'w').write(str(os.getpid()))\n" % str(marker) +
                    "for l in sys.stdin:\n m=json.loads(l)\n if 'id' in m:\n  r={'protocolVersion':'2025-06-18'} if m['method']=='initialize' else ({'tools':[]} if m['method']=='tools/list' else {'content':[]})\n"
                    "  print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n"]
    assert mc.list_tools(s) == []
    pid = int(marker.read_text())
    for _ in range(40):
        if not alive(pid):
            break
        time.sleep(0.1)
    assert not alive(pid)


# ----------------------------------------------------------------------------------------------- environment

def run_env(stdio, **extra):
    got = mc.call_tool(stdio(**extra), "env", {})
    return json.loads(got["text"])


def test_stdio_env_is_not_inherited(stdio, monkeypatch):
    for k, v in {"NOVA_ALLOW_INTERNET": "1", "NOVA_TOKEN": "t", "MONGO_URL": "mongodb://x", "ANTHROPIC_API_KEY": "k",
                 "OPENAI_API_KEY": "k", "SOME_SECRET": "s", "OLLAMA_URL": "http://x", "DOCS_MCP_TOKEN": "tok"}.items():
        monkeypatch.setenv(k, v)
    got = run_env(stdio)
    # python itself may add a few of its own (LC_CTYPE); none of ours
    assert {"PATH", "HOME"} <= set(got["env"])
    assert not [k for k in got["env"] if k.startswith(("NOVA", "MONGO", "ANTHROPIC", "OPENAI", "OLLAMA", "SOME", "DOCS"))]
    assert set(got["env"]) - {"PATH", "HOME", "LC_CTYPE"} == set()


def test_stdio_env_names_are_passed_one_by_one(stdio, monkeypatch):
    monkeypatch.setenv("DOCS_MCP_TOKEN", "tok")
    monkeypatch.setenv("OTHER_THING", "o")
    got = run_env(stdio, env=["DOCS_MCP_TOKEN", "NOT_SET_ANYWHERE"])
    assert "DOCS_MCP_TOKEN" in got["env"] and "OTHER_THING" not in got["env"] and "NOT_SET_ANYWHERE" not in got["env"]


@pytest.mark.parametrize("name", ["NOVA_TOKEN", "nova_x", "MONGO_URI", "MONGODB_URL", "LITELLM_KEY", "OLLAMA_URL",
                                  "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY"])
def test_the_hubs_own_variables_cannot_be_named(stdio, monkeypatch, name):
    monkeypatch.setenv(name, "secret")
    with pytest.raises(mc.McpError, match="never passed"):
        mc.list_tools(stdio(env=[name]))


def test_stdio_runs_in_a_fresh_temporary_directory_that_is_removed(stdio):
    got = run_env(stdio)
    assert got["ls"] == [] and got["cwd"] != os.getcwd() and "nova-mcp-" in got["cwd"]
    assert not os.path.exists(got["cwd"])


def test_bad_stdio_commands_and_env_lists_are_refused():
    for cmd in (None, [], "uvx x", [1], [""]):
        with pytest.raises(mc.McpError, match="command"):
            mc.list_tools({"id": "x", "transport": "stdio", "command": cmd})
    with pytest.raises(mc.McpError, match="env"):
        mc.list_tools({"id": "x", "transport": "stdio", "command": ["true"], "env": "PATH"})
    with pytest.raises(mc.McpError, match="transport"):
        mc.list_tools({"id": "x", "transport": "websocket"})


# ---------------------------------------------------------------------------------------------- credentials

def test_no_nova_credential_is_sent_over_http(http, monkeypatch):
    monkeypatch.setenv("NOVA_TOKEN", "nova-secret")
    monkeypatch.setenv("DOCS_MCP_TOKEN", "docs-secret")
    f = http()
    with mc._allow_for_tests(f.netloc):
        mc.call_tool(srv(f), "echo", {})
    for m in f.log:
        assert "Authorization" not in m["headers"] and "Cookie" not in m["headers"]
        assert "secret" not in json.dumps(m["headers"])


def test_auth_env_sends_the_named_variable_and_only_that(http, monkeypatch):
    monkeypatch.setenv("DOCS_MCP_TOKEN", "docs-secret")
    monkeypatch.setenv("NOVA_TOKEN", "nova-secret")
    f = http()
    with mc._allow_for_tests(f.netloc):
        mc.list_tools(srv(f, auth_env="DOCS_MCP_TOKEN"))
        mc.list_tools(srv(f, auth_env="DOCS_MCP_TOKEN", auth_header="X-Api-Key"))
    first, second = f.log[0], [m for m in f.log if "X-Api-Key" in m["headers"]][0]
    assert first["headers"]["Authorization"] == "Bearer docs-secret"
    assert second["headers"]["X-Api-Key"] == "docs-secret" and "Authorization" not in second["headers"]
    assert not any("nova-secret" in json.dumps(m["headers"]) for m in f.log)


def test_auth_env_that_is_unset_or_odd_is_an_error_not_an_anonymous_call(http, monkeypatch):
    monkeypatch.delenv("DOCS_MCP_TOKEN", raising=False)
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError, match="DOCS_MCP_TOKEN"):
            mc.list_tools(srv(f, auth_env="DOCS_MCP_TOKEN"))
        for bad in ("not a name", "A=B", "Bearer x"):
            with pytest.raises(mc.McpError, match="auth_env"):
                mc.list_tools(srv(f, auth_env=bad))
        monkeypatch.setenv("DOCS_MCP_TOKEN", "x")
        with pytest.raises(mc.McpError, match="header name"):
            mc.list_tools(srv(f, auth_env="DOCS_MCP_TOKEN", auth_header="X\r\nEvil: 1"))
    assert f.log == []


def test_a_token_goes_over_https_only(monkeypatch):
    monkeypatch.setenv("DOCS_MCP_TOKEN", "x")
    with pytest.raises(mc.McpError, match="https only"):
        mc.list_tools({"id": "x", "transport": "http", "url": "http://93.184.216.34/mcp", "auth_env": "DOCS_MCP_TOKEN"})


def test_the_token_is_not_sent_to_another_host_after_a_redirect(http, monkeypatch):
    monkeypatch.setenv("DOCS_MCP_TOKEN", "docs-secret")
    other = http()
    f = http(other=other)
    with mc._allow_for_tests(f.netloc, other.netloc):
        mc.list_tools({"id": "x", "transport": "http", "url": f"http://{f.netloc}/redir-other", "auth_env": "DOCS_MCP_TOKEN"})
    assert f.log[0]["headers"]["Authorization"] == "Bearer docs-secret"
    assert other.log and not any("Authorization" in m["headers"] for m in other.log)


def test_the_token_does_not_appear_in_errors(http, monkeypatch):
    monkeypatch.setenv("DOCS_MCP_TOKEN", "docs-secret")
    f = http()
    with mc._allow_for_tests(f.netloc):
        with pytest.raises(mc.McpError) as e:
            mc.call_tool(srv(f, auth_env="DOCS_MCP_TOKEN"), "ghost", {})
    assert "docs-secret" not in str(e.value)


def test_a_server_that_speaks_an_unknown_protocol_is_refused(stdio, tmp_path):
    s = {"id": "x", "transport": "stdio", "command": [sys.executable, "-c",
         "import sys,json\nm=json.loads(sys.stdin.readline())\nprint(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':{'protocolVersion':'1999-01-01'}}),flush=True)\nsys.stdin.read()"]}
    with pytest.raises(mc.McpError, match="1999-01-01"):
        mc.list_tools(s)
