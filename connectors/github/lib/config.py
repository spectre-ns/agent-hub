"""What the overlay says about GitHub (``[connectors.github]``), checked, and the small clean-ups every other part uses.

The practice's table, as an overlay sets it::

    [connectors.github]
    api = "https://api.github.com"
    read_env = "GITHUB_READ_TOKEN"       # the NAME of an environment variable; its value is never in git or on the track
    write_env = "GITHUB_WRITE_TOKEN"     # empty: Nova never posts
    poll_seconds = 60                    # at least 30
    stand_in = false                     # true in a demo: no network, canned pull requests
    review_env = "GITHUB_REVIEW_TOKEN"   # a SEPARATE token, used only for the review agent's comments
    review_max_lines = 1500              # the most changed lines (additions + deletions) a pull request may have to be reviewed
    review_max_files = 40
    review_per_hour = 10                 # reviews started in an hour, for each repository
    [[connectors.github.repo]]
    name = "openteams/web"               # owner/name
    project = "WEB"                      # the code of the project its pull requests belong to
    review = "comment"                   # optional: the review agent comments on pull requests with a review asked for
    [connectors.github.logins]             # GitHub login -> member id
    ethan-b = "ethan"

A repository belongs to exactly one project: that is the scope of its pull requests, and only keys of that project's code
link a story. Nothing here reads the network or the database beyond the overlay's settings for this connector (``connectors.settings(hub.pack, "github")``)."""

import re
import unicodedata
from urllib.parse import urlsplit

from nova import connectors

REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,38}(?:\[bot\])?")
SHA = re.compile(r"[0-9a-f]{40}")
ENV = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,100}")
TOKENISH = re.compile(r"(?:gh[pousr]_|github_pat_)", re.I)   # a token pasted where a variable's NAME belongs
CODE = re.compile(r"[A-Z][A-Z0-9]{0,7}")
MIN_POLL = 30
DEFAULT_API = "https://api.github.com"
TITLE_CAP = 200
REVIEWS_PER_PULL = 3         # reviews the review agent makes of one pull request
REVIEW_LINES, REVIEW_FILES, REVIEW_HOURLY = 1500, 40, 10
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")   # GitHub's own word (``author_association``) for someone the repository knows
MAX_KEYS = 5                                    # story keys one pull request may name and still be matched to them
# what is dropped from words that come from outside: every control character and every format character (Unicode
# category Cf: bidi marks and overrides, zero-width spaces, soft hyphens, tag characters, ...), which reorder, hide or
# smuggle what is read. A new line and a tab are kept by ``block``; ``plain`` makes all white space single spaces.
_DROP = ("Cc", "Cf")


def plain(text, cap: int) -> str:
    """Words from outside, made safe to keep and show: no control characters or format characters (category Cc or Cf),
    white space as single spaces, cut at ``cap`` characters."""
    out = "".join(" " if c in "\t\r\n\u2028\u2029" else c for c in str(text or "")
                  if c in "\t\r\n\u2028\u2029" or unicodedata.category(c) not in _DROP)
    return " ".join(out.split())[:cap]


def block(text, cap: int) -> str:
    """The same for a longer text that keeps its lines (a description, a patch): no control or format characters but a
    new line and a tab, cut at ``cap`` characters."""
    return "".join(c for c in str(text or "").replace("\r\n", "\n").replace("\r", "\n")
                   if c in "\n\t" or unicodedata.category(c) not in _DROP)[:cap]


def login_of(text) -> str:
    """A GitHub login as given, or '' when it is not one (a login is letters, digits and dashes, 39 at most)."""
    s = str(text or "").strip()
    return s if LOGIN.fullmatch(s) else ""


def trusted(cfg: dict, login, association=None) -> bool:
    """Whether Nova knows who this GitHub account is: its login is one the practice mapped (``[connectors.github.logins]``),
    or GitHub itself says the repository's own people know it (``author_association`` OWNER, MEMBER or COLLABORATOR). Only
    what such a person wrote is matched to stories, and only such a reviewer's review counts toward a story's state."""
    return str(login or "").lower() in cfg["logins"] or str(association or "").upper() in TRUSTED


def web_base(api: str, given: str | None = None) -> str:
    """Where GitHub's own pages are (the address a pull request's link starts with), from the practice's settings:
    ``web`` when it says, else github.com for the public API, else the API's host without ``/api/v3``."""
    if given:
        return given.rstrip("/")
    parts = urlsplit(api)
    if parts.hostname == "api.github.com":
        return "https://github.com"
    return f"{parts.scheme}://{parts.netloc}"


def pull_link(cfg: dict, repo: str, number: int) -> str:
    """A pull request's page as a formatted-text link, built only from what the practice and Nova hold (the repository's
    name and the number), never from an address GitHub sent."""
    return f"[{repo}#{int(number)}]({cfg['web']}/{repo}/pull/{int(number)})"


def _name(raw, key: str, default: str) -> str:
    """An environment variable's NAME. A value that looks like a token itself is refused: a secret never goes here."""
    name = str(default if raw is None else raw).strip()
    if name and (not ENV.fullmatch(name) or TOKENISH.match(name)):
        raise ValueError(f"[connectors.github] {key} names an environment variable (such as GITHUB_READ_TOKEN), never "
                         f"holds a token: set the token in the server's environment and name it here")
    return name


def settings(hub) -> dict:
    """The practice's GitHub settings, checked and filled in; ``repos`` is empty when it names none (nothing is read).
    Raises ValueError, in words, for one that cannot work."""
    raw = connectors.settings(hub.pack, "github")
    if not isinstance(raw, dict):
        raise ValueError("[connectors.github] is a table")
    api = str(raw.get("api") or DEFAULT_API).strip().rstrip("/")
    parts = urlsplit(api)   # whether it may be reached (https, and only public addresses) is nova.outside's rule, not ours
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password or parts.query \
            or TOKENISH.search(api):
        raise ValueError(f"[connectors.github] api is the address of GitHub's API, such as {DEFAULT_API}, with no "
                         f"credentials or query in it, not {api[:60]!r}")
    web = raw.get("web")
    if web and (urlsplit(str(web)).scheme not in ("https", "http") or TOKENISH.search(str(web))):
        raise ValueError("[connectors.github] web is the address of GitHub's own pages, such as https://github.com")
    try:
        poll = int(60 if raw.get("poll_seconds") is None else raw.get("poll_seconds"))
    except (TypeError, ValueError):
        raise ValueError("[connectors.github] poll_seconds is a whole number of seconds, at least 30") from None
    if poll < MIN_POLL:
        raise ValueError(f"[connectors.github] poll_seconds is at least {MIN_POLL}: GitHub limits how often a token may ask")
    review_env = _name(raw.get("review_env"), "review_env", "GITHUB_REVIEW_TOKEN")
    limits = {}
    for key, default in (("review_max_lines", REVIEW_LINES), ("review_max_files", REVIEW_FILES),
                         ("review_per_hour", REVIEW_HOURLY)):
        try:
            limits[key] = int(default if raw.get(key) is None else raw.get(key))
        except (TypeError, ValueError):
            limits[key] = 0
        if limits[key] < 1:
            raise ValueError(f"[connectors.github] {key} is a whole number, from 1")
    repos, seen = [], set()
    rows = raw.get("repo") or []
    for row in rows if isinstance(rows, list) else [rows]:
        name = str((row or {}).get("name") or "").strip() if isinstance(row, dict) else ""
        code = str((row or {}).get("project") or "").strip().upper() if isinstance(row, dict) else ""
        review = str((row or {}).get("review") or "").strip().lower() if isinstance(row, dict) else ""
        if not REPO.fullmatch(name):
            raise ValueError(f"[[connectors.github.repo]] name is owner/name (openteams/web), not {name!r}")
        if not CODE.fullmatch(code):
            raise ValueError(f"[[connectors.github.repo]] {name}: project is the code of the project its pull requests "
                             f"belong to (WEB), not {code!r}")
        if review not in ("", "comment"):
            raise ValueError(f"[[connectors.github.repo]] {name}: review is \"comment\" (the review agent comments on a "
                             f"pull request) or left out, not {review!r}")
        if name.lower() in seen:
            raise ValueError(f"[[connectors.github.repo]] {name} is named twice: a repository belongs to one project")
        seen.add(name.lower())
        repos.append({"name": name, "project": code, "review": review})
    if any(r["review"] for r in repos):   # a review token of its own: it never falls back to another one
        if not review_env:
            raise ValueError("[connectors.github] review_env names the environment variable of the token the review "
                             "agent's comments use (GITHUB_REVIEW_TOKEN): a repository asks for reviews")
        if review_env in (_name(raw.get("read_env"), "read_env", "GITHUB_READ_TOKEN"),
                          _name(raw.get("write_env"), "write_env", "GITHUB_WRITE_TOKEN")):
            raise ValueError("[connectors.github] review_env must name a different variable from read_env and write_env: "
                             "the review agent's token is its own")
    logins = {}
    for login, member in ((raw.get("logins") or {}) if isinstance(raw.get("logins"), dict) else {}).items():
        if login_of(login) and str(member or "").strip():
            logins[login.lower()] = str(member).strip()
    return {"api": api, "web": web_base(api, str(web) if web else None),
            "read_env": _name(raw.get("read_env"), "read_env", "GITHUB_READ_TOKEN"),
            "write_env": _name(raw.get("write_env"), "write_env", "GITHUB_WRITE_TOKEN"),
            "review_env": review_env, **limits,
            "poll_seconds": poll, "stand_in": raw.get("stand_in") is True, "repos": repos, "logins": logins}


def repo_of(cfg: dict, name: str) -> dict | None:
    """The configured repository called ``name`` (case does not matter), or None."""
    return next((r for r in cfg["repos"] if r["name"].lower() == str(name or "").lower()), None)
