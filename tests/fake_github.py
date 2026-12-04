"""A stand-in for GitHub's REST API as the hub's outside client sees it (``get`` and ``post``), for tests of the github
module: pull requests in GitHub's own shapes (each carries its ``reviews``, ``check_runs`` and ``combined_status``, which the
fake serves from their own paths), an ETag for the list, pages, and a way to make any call fail. It records every call, so a
test can say what Nova asked and that it asked for no more."""

import hashlib


def sha_of(repo: str, number: int) -> str:
    return hashlib.sha1(f"{repo}#{number}".encode()).hexdigest()


def pull(repo: str, number: int, title: str = "A change", *, state="open", draft=False, merged=False, login="ethan-b",
         body="", branch="topic", updated="2026-12-01T10:00:00Z", reviews=None, checks="success", asked=(), size=(10, 2, 3),
         files=None, association="MEMBER", merged_by=None) -> dict:
    """One pull request as GitHub's list gives it, with its reviews and check runs attached. ``association``: what GitHub
    says of its author (``author_association``): MEMBER by default (the repository's own people), NONE for a stranger.
    ``merged_by``: the login of who merged it; GitHub's list never carries it, only the pull request's own answer."""
    runs = [] if checks is None else [{"name": "tests", "status": "completed" if checks != "pending" else "in_progress",
                                       "conclusion": None if checks == "pending" else checks}]
    return {"number": number, "title": title, "state": "closed" if merged else state, "draft": draft,
            "merged_at": updated if merged else None, "updated_at": updated, "created_at": updated,
            "user": {"login": login}, "author_association": association, "head": {"ref": branch, "sha": sha_of(repo, number)},
            "body": body, "requested_reviewers": [{"login": a} for a in asked], "requested_teams": [],
            "reviews": list(reviews or []), "check_runs": runs, "combined_status": {"state": "success", "statuses": []},
            "additions": size[0], "deletions": size[1], "changed_files": size[2],
            "base": {"ref": "main", "repo": {"private": False}}, **({"files": files} if files else {}),
            **({"merged_by": {"login": merged_by}} if merged and merged_by else {})}


def review(login: str, state: str, at="2026-12-01T11:00:00Z", association="MEMBER") -> dict:
    """A review as GitHub lists it. Its id comes from a hash that is the same in every process (``hash()`` is salted)."""
    digest = int(hashlib.sha1(f"{login}|{state}|{at}".encode()).hexdigest()[:8], 16) % 10**6
    return {"id": digest, "user": {"login": login}, "author_association": association, "state": state,
            "submitted_at": at, "body": "ok"}


class FakeGitHub:
    def __init__(self):
        self.pulls: dict[str, dict[int, dict]] = {}   # repo -> number -> pull
        self.calls: list[tuple] = []                  # ("GET"|"POST", path)
        self.version = 1
        self.fail: dict[str, Exception] = {}          # path prefix -> what is raised there
        self.posted: list[tuple[str, dict]] = []
        self.only: list = []                          # the pattern each post was limited to (None: none was given)

    # ---- setting the scene
    def put(self, repo: str, p: dict) -> dict:
        self.pulls.setdefault(repo, {})[p["number"]] = p
        self.version += 1
        return p

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p in self.calls if method in (None, m)]

    # ---- the outside client's two calls
    def _raise(self, path: str) -> None:
        for prefix, exc in self.fail.items():
            if path.startswith(prefix):
                raise exc

    def get(self, path, params=None, etag=None):
        self.calls.append(("GET", path))
        self._raise(path)
        parts = path.strip("/").split("/")          # repos owner name pulls [n [reviews|files]] | commits sha ...
        repo = "/".join(parts[1:3])
        held = self.pulls.get(repo, {})
        if parts[3] == "pulls" and len(parts) == 4:
            tag = f'W/"{self.version}"'
            if etag == tag:
                return 304, {"ETag": tag}, None
            rows = sorted(held.values(), key=lambda p: p["updated_at"], reverse=True)
            per, page = int((params or {}).get("per_page", 30)), int((params or {}).get("page", 1))
            return 200, {"ETag": tag}, [self._listed(p, False) for p in rows[(page - 1) * per: page * per]]
        if parts[3] == "pulls":
            p = held.get(int(parts[4]))
            if p is None:
                return 404, {}, {"message": "Not Found"}
            if len(parts) == 4 + 1:
                return 200, {}, self._listed(p, True)
            if parts[5] == "reviews":
                return 200, {}, p["reviews"]
            if parts[5] == "files":
                return 200, {}, p.get("files") or [{"filename": "a.py", "status": "modified", "additions": 1, "deletions": 0,
                                                    "patch": "@@ -1 +1 @@\n+x"}]
        if parts[3] == "commits":
            p = next((q for q in held.values() if q["head"]["sha"] == parts[4]), None)
            if p is None:
                return 404, {}, {"message": "Not Found"}
            if parts[5] == "check-runs":
                return 200, {}, {"total_count": len(p["check_runs"]), "check_runs": p["check_runs"]}
            if parts[5] == "status":
                return 200, {}, p["combined_status"]
        return 404, {}, {"message": "Not Found"}

    @staticmethod
    def _listed(p: dict, single: bool) -> dict:
        """What the list and the pull request endpoint give: the pull request without what GitHub serves elsewhere (its
        reviews, checks, files), and, as GitHub does, its size only from the pull request's own endpoint."""
        gone = ("reviews", "check_runs", "combined_status", "files") + (
            () if single else ("additions", "deletions", "changed_files", "merged_by"))
        return {k: v for k, v in p.items() if k not in gone}

    def post(self, path, body, only=None):
        """As the outside client's: ``only`` is a pattern the path must match in full, else nothing is sent."""
        import re
        self.calls.append(("POST", path))
        self.only.append(only)
        if only is not None and not re.fullmatch(only, "/" + str(path).lstrip("/")):
            from nova import outside
            raise outside.Blocked("this address is not one this post is allowed to go to, so nothing was sent")
        self._raise(path)
        self.posted.append((path, body))
        return 201, {}, {"id": len(self.posted), "body": body.get("body")}


# ------------------------------------------------------------------------------------------------ over real HTTP
import json as _json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit


class HttpGitHub(FakeGitHub):
    """The same fake, answering over HTTP on 127.0.0.1 (an ephemeral port), so the module's own calls go through the
    real ``hub.outside`` (``nova/outside.py``: its address rules, its tokens, its limits). Reached only through the test
    hook (``mcp_client._allow_for_tests(netloc)``). ``hits`` keeps every request's method, path and ``Authorization`` and
    ``If-None-Match`` headers; ``answer[prefix] = (status, headers, body)`` makes every request whose path starts with
    ``prefix`` get that answer (a 403, a rate limit), before the data is consulted."""

    def __init__(self):
        super().__init__()
        self.hits: list[dict] = []
        self.answer: dict[str, tuple] = {}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, status, headers, body):
                raw = b"" if body is None else _json.dumps(body).encode()
                self.send_response(status)
                if raw:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if raw and status != 304:
                    self.wfile.write(raw)

            def handle_any(self, method):
                parts = urlsplit(self.path)
                size = int(self.headers.get("Content-Length") or 0)
                data = self.rfile.read(size) if size else b""
                fake.hits.append({"method": method, "path": parts.path, "query": dict(parse_qsl(parts.query)),
                                  "authorization": self.headers.get("Authorization", ""),
                                  "if_none_match": self.headers.get("If-None-Match", ""), "body": data})
                for prefix, (status, headers, body) in fake.answer.items():
                    if parts.path.startswith(prefix):
                        return self.reply(status, headers, body)
                if method == "GET":
                    status, headers, body = FakeGitHub.get(fake, parts.path, dict(parse_qsl(parts.query)),
                                                           self.headers.get("If-None-Match"))
                else:
                    status, headers, body = FakeGitHub.post(fake, parts.path, _json.loads(data or b"{}"))
                self.reply(status, headers, body)

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.netloc = f"127.0.0.1:{self.srv.server_address[1]}"
        self.url = f"http://{self.netloc}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
