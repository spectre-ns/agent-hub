"""Which stories a pull request is for. Narrow on purpose: a wrong match costs a story moved to Done.

* In the title and the branch name, any key of the repository's own project counts (WEB-12, web-12-guest-checkout).
* In the description only a key on a line that starts with Closes, Fixes, Resolves, For or Story counts, so "see WEB-9"
  never drags a story along. (The description is read here and never kept.)
* A key of another project is ignored, and so is a key that names something that is not an issue of that project (a key
  a story had before it moved to another project still finds it, and is then refused as another project's).

``hub.find_key`` resolves a key, following a rekey."""

import re

from nova import schema

# a word like Closes at the start of a line (after a bullet, a quote mark or bold marks), then the rest of the line
BODY_LINE = re.compile(r"^[\s>*_\-]*(?:closes|fixes|resolves|for|story)\b", re.I)


def _keys(code: str):
    """The pattern for the numbers of keys of ``code``: the code is not part of a longer word or number (not WEBSITE-3,
    not XWEB-3), and the number ends where its digits do (WEB-12_guest, WEB-12: ...)."""
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(code)}-(\d{{1,9}})(?!\d)", re.I)


def numbers_in(text, code: str) -> list[int]:
    """The numbers of the keys of project ``code`` anywhere in ``text``, in order, each once."""
    out: list[int] = []
    for m in _keys(code).finditer(str(text or "")):
        n = int(m.group(1))
        if n not in out:
            out.append(n)
    return out


def numbers_in_body(body, code: str) -> list[int]:
    """The same, only on the lines of a description that start with Closes, Fixes, Resolves, For or Story."""
    out: list[int] = []
    for line in str(body or "").splitlines():
        if BODY_LINE.match(line):
            out += [n for n in numbers_in(line, code) if n not in out]
    return out


def project_ref(hub, code: str) -> str | None:
    """The reference of the project coded ``code`` (a project's code is unique), or None."""
    for r in hub.records.search("Project", limit=None):
        if str(r.get("code") or "").upper() == code.upper():
            return f"Project/{r['id']}"
    return None


def issue_ref(hub, code: str, number: int, project: str) -> str | None:
    """The issue ``CODE-number`` names, when it is an issue of ``project``; else None."""
    found = hub.find_key(None, f"{code}-{number}")
    ref = (found or {}).get("ref") or ""
    if "/" not in ref or not hub.is_a(ref.split("/", 1)[0], "Issue"):
        return None
    rec = hub.records.read(*ref.split("/", 1))
    chain = hub.owner_chain(rec) if rec is not None else []
    return ref if chain and chain[-1] == project else None


def keyed(hub, code: str, project: str, *, title="", branch="", body="") -> list[str]:
    """The issues of ``project`` (coded ``code``) a pull request's title, branch and description name, in the order they
    are named, each once."""
    wanted = numbers_in(title, code) + [n for n in numbers_in(branch, code) if n not in numbers_in(title, code)]
    wanted += [n for n in numbers_in_body(body, code) if n not in wanted]
    out: list[str] = []
    for n in wanted:
        ref = issue_ref(hub, code, n, project)
        if ref and ref not in out:
            out.append(ref)
    return out
