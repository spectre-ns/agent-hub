"""A stand-in for GitHub's REST API as the hub's outside client sees it (``get`` and ``post``), for tests of the github
module: pull requests in GitHub's own shapes (each carries its ``reviews``, ``check_runs`` and ``combined_status``, which the
fake serves from their own paths), an ETag for the list, pages, and a way to make any call fail. It records every call, so a
test can say what Nova asked and that it asked for no more."""

import hashlib


def sha_of(repo: str, number: int) -> str:
    return hashlib.sha1(f"{repo}#{number}".encode()).hexdigest()


def pull(repo: str, number: int, title: str = "A change", *, state="open", draft=False, merged=False, login="ethan-b",
         body="", branch="topic", updated="2026-12-01T10:00:00Z", reviews=None, checks="success", asked=()) -> dict:
    """One pull request as GitHub's list gives it, with its reviews and check runs attached."""
    runs = [] if checks is None else [{"name": "tests", "status": "completed" if checks != "pending" else "in_progress",
                                       "conclusion": None if checks == "pending" else checks}]
    return {"number": number, "title": title, "state": "closed" if merged else state, "draft": draft,
            "merged_at": updated if merged else None, "updated_at": updated, "created_at": updated,
            "user": {"login": login}, "head": {"ref": branch, "sha": sha_of(repo, number)}, "base": {"ref": "main"},
            "body": body, "requested_reviewers": [{"login": a} for a in asked], "requested_teams": [],
            "reviews": list(reviews or []), "check_runs": runs, "combined_status": {"state": "success", "statuses": []}}


def review(login: str, state: str, at="2026-12-01T11:00:00Z") -> dict:
    return {"id": abs(hash((login, state, at))) % 10**6, "user": {"login": login}, "state": state, "submitted_at": at,
            "body": "ok"}


class FakeGitHub:
    def __init__(self):
        self.pulls: dict[str, dict[int, dict]] = {}   # repo -> number -> pull
        self.calls: list[tuple] = []                  # ("GET"|"POST", path)
        self.version = 1
        self.fail: dict[str, Exception] = {}          # path prefix -> what is raised there
        self.posted: list[tuple[str, dict]] = []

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
            return 200, {"ETag": tag}, [self._listed(p) for p in rows[(page - 1) * per: page * per]]
        if parts[3] == "pulls":
            p = held.get(int(parts[4]))
            if p is None:
                return 404, {}, {"message": "Not Found"}
            if len(parts) == 4 + 1:
                return 200, {}, self._listed(p)
            if parts[5] == "reviews":
                return 200, {}, p["reviews"]
            if parts[5] == "files":
                return 200, {}, [{"filename": "a.py", "status": "modified", "additions": 1, "deletions": 0, "patch": "@@ -1 +1 @@\n+x"}]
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
    def _listed(p: dict) -> dict:
        """What the list and the pull endpoint give: the pull request, without what GitHub serves elsewhere."""
        return {k: v for k, v in p.items() if k not in ("reviews", "check_runs", "combined_status")}

    def post(self, path, body):
        self.calls.append(("POST", path))
        self._raise(path)
        self.posted.append((path, body))
        return 201, {}, {"id": len(self.posted), "body": body.get("body")}
