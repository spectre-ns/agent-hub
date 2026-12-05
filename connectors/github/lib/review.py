"""The pull request review agent: when one is asked for, what it is shown, what it may say, and the one place it speaks.

A repository opts in with ``review = "comment"``. When a pull request there has a review asked for, is not a draft, is open,
and is within the caps, the sync sets ``review_wanted`` (``wanted``), which starts ``github-review``. An agent reads the
change (``provide_pull``: the title, a cut of the description, the changed files with their patches and the checks, framed
as words from outside, and nothing of Nova's own records) and answers with a verdict and findings. The findings are never
written into a record: they go from the workflow's one unread edge to GitHub as a comment (``act_post_review``, its own
token, to the comments address only), signed as the agent's and not a person's, and stay in the run's History and on GitHub.
The one exception is the demo's stand-in, where nothing reaches GitHub: there the comment is kept on the pull request as it
would have been posted, marked not sent (``_log``: only while ``stand_in`` is true). A review a person wrote after the agent
passed it up is theirs: posted as their own comment, under their name, never under the agent's signature.

Everything here assumes the pull request's words were written by a stranger, and that the agent's may be bent by them: the
text is checked on the way in (``guard``, as the step's answer) and again by the one action that sends it (``clean``)."""

import os
import posixpath
import re
import unicodedata
from urllib.parse import unquote, urlsplit

MAX_TEXT = 4000          # characters of findings
DESCRIPTION_CAP = 6000   # characters of the description the agent reads
TOTAL_CAP = 24000        # characters of everything it reads
SOURCE = "a pull request on GitHub"
SIGN = "Review by Nova's review agent, not a person."
VERDICTS = {"looks-fine": "Looks fine", "concerns": "Concerns", "could-not-review": "Could not review"}
UNREAD_WORDS = "posts the review agent's findings as a comment on the pull request the run is about"

IMAGE = re.compile(r"!\[|<img\b", re.I)
HTML = re.compile(r"</?[A-Za-z!?][^>]*>")
MENTION = re.compile(r"(?<!\w)@[A-Za-z0-9_]")     # after any non-word character, or at the start: GitHub calls the person
LINK = re.compile(r"""(?:https?://|www\.)[^\s<>"'\])`]*""", re.I)
LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)")
# a reference-style link's definition (``[1]: //evil.example``), which GitHub honours at the start of a line and inside a
# block quote too; a footnote (``[^1]: ...``) is no link
LINK_DEF = re.compile(r"^[ \t>]*\[(?!\^)[^\]\n]{1,200}\]:\s*<?([^\s>]*)", re.M)
BARE_HOST = re.compile(r"(?<![\w/.@:-])(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}/[^\s<>\"'\])`]*")   # github.com/other/repo, no scheme
OTHER_REPO = re.compile(r"(?<![\w/.@:-])([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:#\d+|@[0-9a-fA-F]{7,40})")   # owner/repo#12
# A line that starts a command for a bot that watches comments. The defence against these is the quoting of every line of
# the findings (``quoted``), not this list: it is a second, short net for the commonest.
BOT_LINE = re.compile(r"^[\s>]*(?:/\S|bors\b|lgtm\b|retest\b)", re.I | re.M)
TOKEN_PREFIX = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|xox[abprs]-[A-Za-z0-9-]{10,}"
                          r"|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,})")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")
HEX_RUN = re.compile(r"\b[0-9a-fA-F]{32,}\b")
B64_RUN = re.compile(r"[A-Za-z0-9+/_=-]{40,}")


def _lb():
    return lib   # noqa: F821 - the module loader's ``lib``


# ----------------------------------------------------------------------------------------------------- when to review
def wanted(cfg: dict, repo_cfg: dict, pull: dict, record: dict | None, *, recent: int = 0) -> tuple[bool, str]:
    """Whether the review agent is to review this pull request now, and why not in words. ``pull``: the pull request as
    GitHub gave it (its ``draft`` flag and size); ``record``: what Nova holds of it (its ``state``, ``review``,
    ``head_sha``, ``reviewed_sha``, ``reviews``, and the size when ``pull`` has none); ``recent``: reviews this repository
    started in the last hour. A repository that did not opt in, or a pull request with no review asked for, is not
    wanted and says nothing (``why`` empty): there is nothing to explain. One already wanted for its head stays wanted."""
    rec = record or {}
    if repo_cfg.get("review") != "comment":
        return False, ""
    head = str(rec.get("head_sha") or ((pull.get("head") or {}).get("sha")) or "")
    draft = bool(pull.get("draft")) or rec.get("state") == "draft"
    if rec.get("state") in ("merged", "closed") or (pull.get("state") == "closed"):
        return False, ""
    if draft:
        return False, ""
    if rec.get("review") != "requested":
        return False, ""
    if rec.get("review_wanted") and head and head != rec.get("reviewed_sha"):
        return True, ""   # already asked for this head: it stays so until the review is recorded
    if head and head == rec.get("reviewed_sha"):
        return False, "this version of the change was reviewed already"
    if int(rec.get("reviews") or 0) >= _lb().config.REVIEWS_PER_PULL:
        return False, (f"the review agent has reviewed this pull request {_lb().config.REVIEWS_PER_PULL} times already: "
                       f"a person takes it from here")
    lines = pull.get("additions"), pull.get("deletions")
    if not all(isinstance(x, int) for x in lines):
        lines = rec.get("additions"), rec.get("deletions")
    files = pull.get("changed_files") if isinstance(pull.get("changed_files"), int) else rec.get("changed_files")
    if not all(isinstance(x, int) for x in lines) or not isinstance(files, int):
        return False, "its size is not known yet, so it is not reviewed"
    if sum(lines) > cfg["review_max_lines"]:
        return False, (f"the change is {sum(lines)} lines and the review agent reads at most {cfg['review_max_lines']}: "
                       f"it is for a person to review")
    if files > cfg["review_max_files"]:
        return False, (f"the change is {files} files and the review agent reads at most {cfg['review_max_files']}: it is "
                       f"for a person to review")
    if recent >= cfg["review_per_hour"]:
        return False, (f"{recent} reviews of {repo_cfg['name']} have been started in the last hour, the most allowed "
                       f"({cfg['review_per_hour']}): Nova tries again later")
    return True, ""


# ---------------------------------------------------------------------------------------------------- what is checked
def quoted(text: str) -> str:
    """The findings as a quoted block, every line prefixed ``> ``: no line of the agent's starts a command for a bot that
    watches the pull request's comments (a comment is read for commands where its lines begin)."""
    return "\n".join(("> " + line).rstrip() for line in str(text).strip().splitlines())


def _own_link(target: str, web: str, repo: str) -> bool:
    """Whether ``target`` is an address on the configured GitHub, under this repository, after the address is parsed (not
    compared as text): the host is the repository's web host, no encoded dot, slash or backslash, no ``..``, and the path
    is under ``/<repo>``."""
    target = target.strip().rstrip(".,;:!?")
    if re.search(r"%(?:2e|2f|5c)", target, re.I) or "\\" in target:
        return False
    try:
        got, home = urlsplit(target), urlsplit(web)
        port, user = got.port, got.username
    except ValueError:
        return False
    if got.scheme.lower() != home.scheme.lower() or not home.hostname or (got.hostname or "") != home.hostname.lower():
        return False
    if port is not None or user is not None or got.password is not None:
        return False
    if any(seg in ("..", ".") for seg in unquote(got.path).split("/")):
        return False
    path = posixpath.normpath("/" + unquote(got.path).strip("/")).lower()
    mine = "/" + repo.strip("/").lower()
    return path == mine or path.startswith(mine + "/")


def facts(cfg: dict, record: dict, *, truncated: bool = False) -> dict:
    """What ``clean`` needs to know of the pull request: where it is, where GitHub's pages are, whether the agent read all of
    it, and the NAMES of the environment variables whose values must never appear."""
    return {"repo": str(record.get("repo") or ""), "web": cfg["web"], "truncated": bool(truncated),
            "head_sha": str(record.get("head_sha") or ""),
            "env": [n for n in (cfg.get("read_env"), cfg.get("write_env"), cfg.get("review_env")) if n]}


def plain_form(text) -> str:
    """The text as a reader (and GitHub) takes it, for the checks: Unicode compatibility-normalised (a fullwidth ``＠`` is
    ``@``) with every control and format character taken out but a new line and a tab (a zero-width space inside a token
    or a mention hides it from a pattern and not from GitHub)."""
    t = unicodedata.normalize("NFKC", str(text or "")).replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in t if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf"))


def _unsafe(t: str, pull: dict, who: tuple[str, str]) -> list[str]:
    """The checks the findings and a person's comment share, on text already put through ``plain_form``: a mention, a link
    that leaves this repository (an address, a link definition, a protocol-relative or mailto target, a
    bare host, another repository by name), a line that is a bot's command, and a secret. ``who``: how the words are
    called ("the findings" or "your comment") and the verb that goes with it. Nothing in them repeats what was found."""
    name, has = who
    problems = []
    if MENTION.search(t):
        problems.append(f"{name} mention{'s' if has == 'has' else ''} someone with @, which notifies them: a person is "
                        f"named in words")
    web, repo = str(pull.get("web") or "").rstrip("/"), str(pull.get("repo") or "")
    targets = [*LINK.findall(t), *LINK_TARGET.findall(t), *LINK_DEF.findall(t)]
    elsewhere = [x for x in dict.fromkeys(targets) if x and not _own_link(x, web, repo)]
    elsewhere += BARE_HOST.findall(t)
    elsewhere += [m.group(0) for m in OTHER_REPO.finditer(t) if m.group(1).lower() != repo.lower()]
    if elsewhere:
        problems.append(f"{name} link{'s' if has == 'has' else ''} or refer{'s' if has == 'has' else ''} to somewhere other "
                        f"than this repository's own pages on GitHub (an address or link definition that "
                        f"does not stay inside it, a mailto: target, a bare host name, or another repository's pull request or commit): "
                        f"it must be said in words")
    if BOT_LINE.search(t):
        problems.append(f"a line of {name} starts with a slash or a bot's command word: a bot that watches comments would "
                        f"read it as a command, so it must be said in words")
    head = str(pull.get("head_sha") or "").lower()
    secret = bool(TOKEN_PREFIX.search(t) or PRIVATE_KEY.search(t))
    for run in HEX_RUN.findall(t):
        if run.lower() != head:
            secret = True
    for run in B64_RUN.findall(t):
        if re.search(r"[A-Z]", run) and re.search(r"[a-z]", run) and re.search(r"\d", run):
            secret = True
    if secret:
        problems.append(f"{name} contain{'s' if has == 'has' else ''} something that looks like a secret (a token, a key, or "
                        f"a long random string): none may be repeated, only said to be there")
    for env in pull.get("env") or []:
        value = os.environ.get(str(env), "")
        if len(value) >= 6 and value in t:
            problems.append(f"{name} contain{'s' if has == 'has' else ''} the value of a secret the server holds, which is "
                            f"never repeated")
            break
    return problems


def clean(text, pull: dict) -> list[str]:
    """What is wrong with ``text`` as the review agent's findings, in words (empty: it may go). At most 4000 characters; no
    markdown image, raw HTML or ``@`` mention (after any non-word character, or at the start); no line that starts with ``/`` or
    a bot's command word (a short second net: the defence is ``quoted``); links parsed, not compared as text, and only to this
    repository's own pages on the configured GitHub (no bare host, no link definition, protocol-relative or mailto target,
    nor other repository by name); nothing
    that looks like a secret (a token prefix such as ghp_ or github_pat_, a private key, a long run of hex or base64); never
    the value of any environment variable the settings name; and, when the agent was not shown all of the change, the words
    "partial review". The text is checked as GitHub reads it: normalised (NFKC) and with zero-width and other format
    characters taken out, so a fullwidth ``＠`` or a token split by a zero-width space is not missed. Nothing in the
    problems repeats what was found."""
    raw = str(text or "")
    t = plain_form(raw)
    problems = []
    if not t.strip():
        problems.append("the findings are empty: they must say what was found, or that the change could not be judged")
    if len(raw) > MAX_TEXT:
        problems.append(f"the findings are {len(raw)} characters, and may be at most {MAX_TEXT}: only the few points that matter")
    if IMAGE.search(t):
        problems.append("the findings have a picture, and pictures are not sent")
    if HTML.search(t):
        problems.append("the findings have raw HTML (a tag between < and >), and only plain markdown is sent")
    problems += _unsafe(t, pull, ("the findings", "have"))
    if pull.get("truncated") and "partial review" not in t.lower():
        problems.append("the review agent was shown only part of the change, so its findings must say \"partial review\" and "
                        "what was not seen")
    return problems


def comment_problems(text, pull: dict, *, room: int) -> list[str]:
    """What is wrong with a person's comment, in words that say what to change (empty: it may go): it has words, fits in
    ``room`` characters (never cut for them: refused), and passes the findings' own checks for a mention, a link that
    leaves this repository, a line that is a bot's command and a secret."""
    raw = str(text or "")
    problems = []
    if not plain_form(raw).strip():
        problems.append("your comment has no words: write it first")
    if len(raw) > room:
        problems.append(f"your comment is {len(raw)} characters, and may be at most {room} (the line that says you sent it "
                        f"is counted too): shorten it by {len(raw) - room}")
    return problems + _unsafe(plain_form(raw), pull, ("your comment", "has"))


def comment_guard(values: dict, ctx: dict, hub=None) -> list[str]:
    """The hard rule on the compose step's answer (``GUARDS["github-comment"]``): the person's comment passes
    ``comment_problems`` for the pull request the run is about."""
    record, cfg = {}, None
    if hub is not None:
        ref = str(((ctx.get("run") or {}).get("record")) or "") if isinstance(ctx, dict) else ""
        record = (hub.records.read(*ref.split("/", 1)) if "/" in ref else None) or {}
        try:
            cfg = _lb().config.settings(hub)
        except ValueError as exc:
            return [str(exc)]
    pull = facts(cfg, record) if cfg else {"repo": str(record.get("repo") or ""), "web": "https://github.com", "env": []}
    return comment_problems(values.get("body"), pull, room=_lb().send.room(values.get("signed") not in (False, "false", "no", "0", 0)))


def comment_start(values: dict, ctx: dict, hub=None) -> list[str]:
    """The start guard of ``github-comment`` (``trigger.start_guard``): only a person starts it, and only one who may read
    pull requests (the comment is theirs to confirm and send, and its words are for those who read the pull request). A
    draft given at the start is checked as the compose step's answer is."""
    by = (ctx.get("by") or {}) if isinstance(ctx, dict) else {}
    if by.get("kind") != "person":
        return ["a comment is sent only for a person: start \"Comment on this pull request\" as one"]
    member = hub.db.members.get(by.get("id")) if hub is not None else None
    if member is not None and not hub.can(member, "reader", "data_class:github"):
        return ["you may not read pull requests here, so you may not comment on one: ask for access to them"]
    if values.get("body"):
        return comment_guard({"body": values.get("body"), "signed": True}, ctx, hub=hub)
    return []


def guard(values: dict, ctx: dict, hub=None) -> list[str]:
    """The hard rule on the review step's answer (``GUARDS["github-review"]``): a verdict among the three, and findings that
    pass ``clean`` for the pull request the run is about, knowing whether the agent was shown all of it."""
    problems = []
    verdict = str(values.get("verdict") or "")
    if verdict not in VERDICTS:
        problems.append(f"the verdict must be one of {', '.join(VERDICTS)}")
    shown = ((ctx.get("context") or {}).get("provider:github-pr") or {}) if isinstance(ctx, dict) else {}
    record, cfg = {}, None
    if hub is not None:
        ref = str(((ctx.get("run") or {}).get("record")) or "")
        record = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
        record = record or {}
        try:
            cfg = _lb().config.settings(hub)
        except ValueError as exc:
            problems.append(str(exc))
    base = facts(cfg, record, truncated=bool(shown.get("truncated"))) if cfg else {
        "repo": str(record.get("repo") or ""), "web": "https://github.com", "truncated": bool(shown.get("truncated")),
        "head_sha": str(record.get("head_sha") or ""), "env": []}
    return problems + clean(values.get("findings"), base)


# ---------------------------------------------------------------------------------------------------- what it is shown
def material(detail: dict, private: bool | None = None) -> tuple[str, bool]:
    """The text the agent reads of a pull request (``read_pull``'s answer): title, state and checks, a description cut at
    6000 characters, the changed files each with its patch, all of it at most 24000 characters. Returns (text, whether
    anything was cut)."""
    lb = _lb()
    cut = bool(detail.get("truncated"))
    head = [f"Pull request {detail.get('repo')}#{detail.get('number')}"
            + ("" if private is None else f" ({'private' if private else 'public'} repository)"),
            f"Title: {detail.get('title')}", f"Branch: {detail.get('branch')} into {detail.get('base')}",
            f"State: {detail.get('state')}; checks: {detail.get('checks')}; "
            f"review: {detail.get('review')}"]
    for r in (detail.get("check_runs") or [])[:20]:
        head.append(f"Check {r.get('name')}: {r.get('conclusion') or r.get('status')}")
    desc = str(detail.get("description") or "")
    if len(desc) > DESCRIPTION_CAP:
        desc, cut = desc[:DESCRIPTION_CAP], True
    out = "\n".join(head) + f"\n\nDescription:\n{desc or '(none)'}\n\nChanged files ({len(detail.get('files') or [])}):"
    for f in detail.get("files") or []:
        piece = (f"\n\nFILE: {f.get('name')} ({f.get('status')}, +{f.get('additions')} -{f.get('deletions')})\n"
                 f"{f.get('patch') or '(no patch: too large or binary)'}")
        if f.get("patch_truncated"):
            cut = True
        room = TOTAL_CAP - len(out)
        if room <= 0:
            cut = True
            break
        if len(piece) > room:
            out, cut = out + piece[:room], True
            break
        out += piece
    return out[:TOTAL_CAP], cut


def _read_key(run: dict) -> str:
    return f"github_review_read:{run['id']}"


def read_head(hub, run: dict) -> str:
    """The head the review agent was shown for this run, as ``provide_pull`` kept it; empty when it was shown none."""
    head = str((hub.db.get_setting(_read_key(run), {}) or {}).get("head") or "")
    return head if _lb().config.SHA.fullmatch(head) else ""


def provide_pull(engine, run, step, member) -> dict:
    """``PROVIDERS["github-pr"]``: the run's pull request, read now from GitHub with the read token, as the review agent is
    shown it: ``{"pull_request": <text, framed as untrusted words>, "truncated": bool, "private": bool}``. Nothing of
    Nova's own records goes in it (no story, no title of a story, nobody's name): what the agent writes may be public.
    The read is this reviewed code's, for the step: the call to GitHub is made, and put on the track (``outside.called``), as
    the workflow (``Engine.automation_actor``), never as ``member``, the agent the text is shown to: that agent gets no
    client, no token and no tool, only the text. The head it showed is kept for the run (``read_head``), for the post."""
    from nova import web_access
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not rec or not hub.is_a(ref.split("/", 1)[0], "GitHubPullRequest"):
        raise ValueError(f"github-pr: the run is about a pull request, not {ref!r}")
    detail = lb.client.read_pull(hub, rec["repo"], int(rec["number"]), actor=engine.automation_actor(run))
    text, cut = material(detail, rec.get("repo_private") if isinstance(rec.get("repo_private"), bool) else None)
    head = str(detail.get("head_sha") or "")
    if member.get("kind") == "agent" and lb.config.SHA.fullmatch(head):
        # the head the agent was first shown, kept for the run by this code's own hand (never from the model): the post checks
        # GitHub's live head against it, so findings are never posted against a version the agent did not read. A person
        # looking at the same page does not move it.
        if not read_head(hub, run):   # the first reading is the one the model answers from: a later one never replaces it
            hub.db.set_setting(_read_key(run), {"head": head, "by": member["id"]})
    return {"pull_request": web_access.framed(SOURCE, text), "truncated": cut,
            "private": bool(rec.get("repo_private"))}


# --------------------------------------------------------------------------------------------------- a model-free agent
def standin(ctx) -> dict:
    """``STANDINS["github-review"]``: findings made from the file names alone (tests and the demo run with no model): it
    notes the files, whether a test file is among them, and that it is a stand-in. Says "partial review" when it was
    shown a cut."""
    shown = ((ctx.get("context") or {}).get("provider:github-pr") or {})
    text = str(shown.get("pull_request") or "")
    names = [n.strip() for n in re.findall(r"^FILE: (.+?) \(", text, re.M)][:12]
    names = [re.sub(r"[^A-Za-z0-9_. /-]", "", n) for n in names]
    tests = [n for n in names if re.search(r"(^|/)(test_|tests?/|.*_test\.|.*\.test\.|.*\.spec\.)", n)]
    lines = [f"Demo review, written without a model: the change touches {len(names)} file"
             f"{'' if len(names) == 1 else 's'}: {', '.join(names) or 'none seen'}."]
    lines.append("A test file is among them." if tests else "No test file is among them: check that the change is tested.")
    if shown.get("truncated"):
        lines.append("This was a partial review: part of the change was cut before it was read.")
    verdict = "looks-fine" if tests else "concerns"
    if not names:
        verdict = "could-not-review"
        lines.append("Nothing of the change could be read.")
    return {"answer": {"verdict": verdict, "findings": "\n\n".join(lines)}, "reason": "written from the file names"}


# --------------------------------------------------------------------------------------------------------- the sink
def _why(exc, cfg: dict, where: str) -> str:
    """Why the review's comment was not posted, in words (the review token's own name, never its value)."""
    o = _lb().client._outside()
    env = cfg["review_env"]
    if isinstance(exc, o.Unset):
        return f"{env} is not set: the server needs that environment variable (the review agent's own token) first"
    if isinstance(exc, o.RateLimited):
        return f"GitHub is limiting how often Nova may write ({where}): send the findings by hand, or review again later"
    if isinstance(exc, o.Refused):
        status = getattr(exc, "status", None)
        return {401: f"GitHub did not accept the token {env} holds (401): it may have expired or been revoked",
                403: f"the token {env} holds may not comment on {where} (403): it needs the permission to write pull "
                     f"requests or issues",
                404: f"GitHub has no {where}, or the token {env} holds cannot see it (404)",
                422: f"GitHub would not take this comment on {where} (422): the pull request may be locked"}.get(
            status, f"GitHub refused the comment on {where} ({status})")
    if isinstance(exc, o.Blocked):
        return f"Nova may not reach GitHub at {cfg['api']}: {str(exc)[:200]}"
    return f"GitHub could not be reached for {where}: {str(exc)[:200]}"


def _log(engine, run, ref: str, rec: dict, ok: bool, note: str, *, by: str | None = None, kept: str | None = None) -> None:
    """A line on the pull request's ``comments_sent`` that a review comment was made. ``by``: the review agent that wrote it.
    ``kept``: the comment exactly as it would have been posted, kept ONLY under the stand-in (a demo, where nothing reaches
    GitHub, so there is nowhere else a person could read it); with real GitHub no text is kept, whatever is passed (the words
    are on GitHub, and in no record of Nova's). A failure to write the line never undoes the comment."""
    hub = engine.hub
    try:
        stand_in = bool(_lb().config.settings(hub)["stand_in"])
        now = hub.engine.instant().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        text = kept[:_lb().client.COMMENT_CAP] if (stand_in and isinstance(kept, str) and kept) else (
            "(not kept: it is on GitHub)" if ok else "(not kept)")
        row = {"at": now, "by": by or None, "text": text, "sent": bool(ok), "note": f"Review agent: {note}"[:300]}
        fresh = hub.records.read(*ref.split("/", 1)) or rec
        hub.update_record(engine.automation_actor(run), ref, {**fresh, "comments_sent": [*(fresh.get("comments_sent") or []), row]},
                          run_id=run["id"])
    except Exception:  # noqa: BLE001 - the log is a convenience: the comment stands
        pass


def _comment_url(cfg: dict, rec: dict, cid: int) -> str:
    """The address of a posted comment, built from the configured host, the repository and the number, and the id GitHub gave
    (an integer): never an address GitHub's answer carried."""
    return f"{cfg['web']}/{rec['repo']}/pull/{int(rec['number'])}" + (f"#issuecomment-{cid}" if cid else "")


def _by_a_person(hub, run: dict) -> dict | None:
    """The person who answered the review step when it was passed up to one (``ctx.review``), as an active member; None when
    the review agent answered it. A person's words are never posted as the agent's, nor the agent's as a person's."""
    who = str(((run.get("ctx") or {}).get("review") or {}).get("by") or "")
    member = hub.db.members.get(who) if who else None
    if member and member.get("kind") == "person" and member.get("status") == "active":
        return {**member, "id": who}
    return None


def _post_by_a_person(engine, run, rec: dict, ref: str, person: dict, text: str, verdict: str, cfg: dict, actor) -> dict:
    """The review a person wrote after it was passed up to them, posted as THEIR comment, the way a person's comment is
    (``send.send_comment``: the write token, signed with their name, kept on the pull request's page), never under the review
    agent's signature. Checked against the head the agent read, as the agent's is. Under the stand-in it is kept as not sent.
    A refusal RAISES, so the edge's ``on_fail`` sends it to a person."""
    hub, lb = engine.hub, _lb()
    if cfg["stand_in"]:
        head = str(rec.get("head_sha") or "")
    else:
        read = read_head(hub, run)   # the head the agent was shown, when it looked before passing the review up
        detail = lb.client.read_pull(hub, rec["repo"], int(rec["number"]), actor=actor)
        live = str(detail.get("head_sha") or "")
        head = read or live
        stale = {"posted": False, "stale": True, "url": "", "id": 0, "head_sha": head, "stand_in": False}
        if detail.get("state") != "open" or (read and live != read) or not lb.config.SHA.fullmatch(head) \
                or head == str(rec.get("reviewed_sha") or ""):
            return stale
    res = lb.send.send_comment(hub, ref, f"Review ({VERDICTS[verdict]}):\n\n{text}", signed=True, actor=person, run=run)
    if res["real"] and not res["sent"]:
        raise RuntimeError(res["why"])
    cid = res.get("id") or 0
    url = "" if not res["real"] else _comment_url(cfg, rec, cid)
    return {"posted": True, "stale": False, "url": url, "id": cid, "head_sha": head, "stand_in": not res["real"]}


def act_post_review(engine, run, step, params, actor) -> dict:
    """``github.post-review``: the one action that sends the review agent's words unread (``UNREAD``). Params: ``text`` and
    ``verdict`` only, and no address: the pull request is the run's own record. It checks the words again (``clean``, with
    what it knows of the pull request itself), that the member who did the review is still active, and that the pull request
    is still open at the head the agent READ (``provide_pull`` keeps it with the run) and not already reviewed (else it posts
    nothing and says ``stale``; with no head known it posts nothing). It posts one comment, signed as
    the agent's, with the review token and to the issue-comments address only. Returns ``{posted, stale, url, id, head_sha}``
    and never the words. A missing token, a refusal, a limit or an unreachable GitHub RAISES, so the edge's ``on_fail``
    sends the run to a person with the findings. Under the stand-in nothing is sent."""
    hub, lb = engine.hub, _lb()
    extra = sorted(set(params) - {"text", "verdict"})
    if extra:
        raise ValueError(f"github.post-review takes text and verdict only, not {', '.join(extra)}")
    text, verdict = params.get("text"), str(params.get("verdict") or "")
    if not isinstance(text, str) or verdict not in VERDICTS:
        raise ValueError("github.post-review: text is the findings, and verdict is one of " + ", ".join(VERDICTS))
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not rec or not hub.is_a(ref.split("/", 1)[0], "GitHubPullRequest"):
        raise ValueError(f"github.post-review: the run is about a pull request, not {ref!r}")
    cfg = lb.config.settings(hub)
    row = lb.config.repo_of(cfg, rec.get("repo") or "")
    if row is None or row.get("review") != "comment":
        raise ValueError(f"{rec.get('repo')} is not a repository set for review comments in [connectors.github]")
    who = str(((run.get("ctx") or {}).get("review") or {}).get("by") or "")
    member = hub.db.members.get(who) if who else None
    if not member or member.get("status") != "active":
        raise ValueError("the member who did the review is not active any more, so nothing is posted in their name")
    person = _by_a_person(hub, run)
    if person is not None:   # passed up and answered by a person: their words, their name, never the agent's signature
        return _post_by_a_person(engine, run, rec, ref, person, text, verdict, cfg, actor)
    where = f"{rec['repo']}#{int(rec['number'])}"
    if cfg["stand_in"]:
        head = str(rec.get("head_sha") or "")
        problems = clean(text, facts(cfg, rec))
        if problems:
            raise ValueError("the findings do not pass the check before they are sent: " + "; ".join(problems))
        # nothing leaves Nova, so the comment is kept on the page exactly as it would have been posted (``_log`` keeps it only
        # while ``stand_in`` is true)
        _log(engine, run, ref, rec, False, lb.send.NOT_SENT_DEMO, by=who,
             kept=f"{SIGN} Verdict: {VERDICTS[verdict]}.\n\n{quoted(text)}")
        return {"posted": True, "stale": False, "url": "", "id": 0, "head_sha": head, "stand_in": True}
    head = read_head(hub, run)
    if not head or head == str(rec.get("reviewed_sha") or ""):
        return {"posted": False, "stale": True, "url": "", "id": 0, "head_sha": head, "stand_in": False}
    try:
        detail = lb.client.read_pull(hub, rec["repo"], int(rec["number"]), actor=actor)
    except RuntimeError as exc:
        raise RuntimeError(str(exc)) from None
    _, cut = material(detail)
    live = str(detail.get("head_sha") or "")
    if detail.get("state") not in ("open",) or live != head:
        return {"posted": False, "stale": True, "url": "", "id": 0, "head_sha": head, "stand_in": False}
    problems = clean(text, facts(cfg, {**rec, "head_sha": head}, truncated=cut))
    if problems:
        raise ValueError("the findings do not pass the check before they are sent: " + "; ".join(problems))
    body = f"{SIGN} Verdict: {VERDICTS[verdict]}.\n\n{quoted(text)}"    # the signature first, then the findings, every line quoted
    o = lb.client._outside()
    try:
        client = lb.client.connect(hub, cfg, actor, token="review")
        _status, answer = lb.client.post_comment(client, rec["repo"], int(rec["number"]), body)
    except (o.Unset, o.Blocked, o.Refused, o.RateLimited, o.Failed) as exc:
        raise RuntimeError(_why(exc, cfg, where)) from None
    cid = answer.get("id") if isinstance(answer.get("id"), int) and not isinstance(answer.get("id"), bool) else 0
    url = _comment_url(cfg, rec, cid)
    _log(engine, run, ref, rec, True, f"the review ({VERDICTS[verdict]}) was posted on GitHub", by=who)
    return {"posted": True, "stale": False, "url": url, "id": cid, "head_sha": head, "stand_in": False}


def act_recorded(engine, run, step, params, actor) -> dict:
    """``github.review-recorded``: what the review leaves on the pull request, from the post's own output only (``posted``,
    ``stale``, ``id``, ``head_sha``, ``stand_in``): when it was posted, the head it reviewed, the count and the comment's address
    (built here from the id; the ``url`` the post returned is not used),
    and the review no longer wanted for that head. A stale one only clears ``review_wanted``: the next poll asks again if
    the change still needs a review. Never the findings."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if rec is None:
        raise ValueError(f"github.review-recorded: there is no {ref}")
    posted = params.get("posted") not in (False, "false", "False", "no", "0", 0, None, "")
    stale = params.get("stale") not in (False, "false", "False", "no", "0", 0, None, "")
    sha = str(params.get("head_sha") or "")
    demo = params.get("stand_in") not in (False, "false", "False", "no", "0", 0, None, "")
    change = {"review_wanted": False}
    if posted and not stale:
        change.update(reviewed_sha=sha if _lb().config.SHA.fullmatch(sha) else rec.get("head_sha"),
                      reviews=int(rec.get("reviews") or 0) + 1)
        # The address is built here, from the configured host, the repository and the comment's id: never an address GitHub
        # sent. Under the stand-in the comment is kept in Nova, so it is given the review's own count as its id: the link
        # then reads as it does in production (a demo's repository has no page on GitHub anyway).
        if demo:
            cid = change["reviews"]
        else:
            raw = params.get("id")
            cid = raw if isinstance(raw, int) and not isinstance(raw, bool) else int(raw) if str(raw or "").isdigit() else 0
        change["review_url"] = _comment_url(_lb().config.settings(hub), rec, cid)
    hub.update_record(actor, ref, {**rec, **change}, run_id=run["id"])
    hub.db.del_setting(_read_key(run))
    if posted and not stale:
        said = ("Demo: the review was kept in Nova and not posted." if demo else "The review was posted and recorded.")
    else:
        said = ("The pull request had moved on since the agent read it: nothing was posted, and the next poll asks again if "
                "it still needs a review.")
    return {"recorded": bool(posted and not stale), "summary": said}


def _decider(run: dict, step_id: str) -> dict | None:
    """The person who did the step ``step_id`` of this run (as the run's answers say), or None."""
    got = (run.get("ctx") or {}).get(step_id) or {}
    return {"id": got["by"], "kind": "person"} if got.get("by") and got.get("by_kind") == "person" else None


def act_send_findings(engine, run, step, params, actor) -> dict:
    """``github.send-findings``: a person, shown the review agent's findings after its own comment could not be posted,
    sends them on, as their own comment through the person's way of commenting (``send.send_comment``: the write token, signed
    with their name). Params: ``text`` (the findings) and ``verdict``. The findings are quoted line by line and checked as
    they were when the agent handed them in. If GitHub does not take them the person is told, in words, and the words stay
    on the pull request's page."""
    hub, lb = engine.hub, _lb()
    person = _decider(run, "by-hand")
    if person is None:
        raise ValueError("the findings are sent on only for the person who decided to send them")
    person = {**(hub.db.members.get(person["id"]) or {}), **person}
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not rec or not hub.is_a(ref.split("/", 1)[0], "GitHubPullRequest"):
        raise ValueError(f"github.send-findings: the run is about a pull request, not {ref!r}")
    text, verdict = params.get("text"), str(params.get("verdict") or "")
    if not isinstance(text, str) or verdict not in VERDICTS:
        raise ValueError("github.send-findings: text is the findings, and verdict is one of " + ", ".join(VERDICTS))
    if _by_a_person(hub, run) is not None:   # a person's own review, that could not be posted: theirs, never "the agent's"
        words = f"Review ({VERDICTS[verdict]}):\n\n{text}"
    else:
        problems = clean(text, facts(lb.config.settings(hub), rec))   # as it was checked when handed in; the person has read it
        if problems:
            raise ValueError("the findings do not pass the check before they are sent: " + "; ".join(problems))
        words = f"Findings of Nova's review agent ({VERDICTS[verdict]}), sent on by a person:\n\n{quoted(text)}"
    res = lb.send.send_comment(hub, ref, words, signed=True, actor=person, run=run)
    if not res["sent"] and res["real"]:
        engine.alert(run, step, f"The findings were not sent to GitHub: {res['why']} The words are kept on the pull "
                     f"request's page.", assignee=person["id"], about=ref)
    return {"sent": res["sent"], "summary": "Sent to GitHub." if res["sent"] else
            ("Demo: the findings were kept in Nova and not sent." if not res["real"] else f"Not sent: {res['why']}")}


def act_handled(engine, run, step, params, actor) -> dict:
    """``github.review-handled``: a person dealt with a review whose comment could not be posted (sent the findings on, or
    dropped them). The pull request no longer wants a review, and this head is marked as handled, so nothing starts the
    review again for it and the hourly count stays honest; the review counts as one of those made. A new head, or a
    review asked for again on a new head, is reviewed as any other."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if rec is None:
        raise ValueError(f"github.review-handled: there is no {ref}")
    head = read_head(hub, run) or str(rec.get("head_sha") or "")
    hub.db.del_setting(_read_key(run))
    change = {"review_wanted": False, "reviews": int(rec.get("reviews") or 0) + 1}
    if _lb().config.SHA.fullmatch(head):
        change["reviewed_sha"] = head
    hub.update_record(actor, ref, {**rec, **change}, run_id=run["id"])
    return {"handled": True, "summary": "Handled by a person: the review is not asked for again for this version."}
