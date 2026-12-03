"""The pull request review agent: when one is asked for, what it is shown, what it may say, and the one place it speaks.

A repository opts in with ``review = "comment"``. When a pull request there has a review asked for, is not a draft, is open,
and is within the caps, the sync sets ``review_wanted`` (``wanted``), which starts ``github-review``. An agent reads the
change (``provide_pull``: the title, a cut of the description, the changed files with their patches and the checks, framed
as words from outside, and nothing of Nova's own records) and answers with a verdict and findings. The findings are never
written into a record: they go from the workflow's one unread edge to GitHub as a comment (``act_post_review``, its own
token, to the comments address only), signed as the agent's and not a person's, and stay in the run's History and on GitHub.

Everything here assumes the pull request's words were written by a stranger, and that the agent's may be bent by them: the
text is checked on the way in (``guard``, as the step's answer) and again by the one action that sends it (``clean``)."""

import os
import re

MAX_TEXT = 4000          # characters of findings
DESCRIPTION_CAP = 6000   # characters of the description the agent reads
TOTAL_CAP = 24000        # characters of everything it reads
SOURCE = "a pull request on GitHub"
SIGN = "Review by Nova's review agent, not a person."
VERDICTS = {"looks-fine": "Looks fine", "concerns": "Concerns", "could-not-review": "Could not review"}
UNREAD_WORDS = "posts the review agent's findings as a comment on the pull request the run is about"

IMAGE = re.compile(r"!\[|<img\b", re.I)
HTML = re.compile(r"</?[A-Za-z!?][^>]*>")
MENTION = re.compile(r"(?<![\w`/.])@[A-Za-z0-9_][A-Za-z0-9_/-]*")
LINK = re.compile(r"""(?:https?://|www\.)[^\s<>"'\])`]*""", re.I)
LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)")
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
                       f"({cfg['review_per_hour']}): it is picked up again at a later poll")
    return True, ""


# ---------------------------------------------------------------------------------------------------- what is checked
def facts(cfg: dict, record: dict, *, truncated: bool = False) -> dict:
    """What ``clean`` needs to know of the pull request: where it is, where GitHub's pages are, whether the agent read all of
    it, and the NAMES of the environment variables whose values must never appear."""
    return {"repo": str(record.get("repo") or ""), "web": cfg["web"], "truncated": bool(truncated),
            "head_sha": str(record.get("head_sha") or ""),
            "env": [n for n in (cfg.get("read_env"), cfg.get("write_env"), cfg.get("review_env")) if n]}


def clean(text, pull: dict) -> list[str]:
    """What is wrong with ``text`` as the review agent's findings, in words (empty: it may go). At most 4000 characters; no
    markdown image, raw HTML or ``@`` mention; links only to this repository's own pages on the configured GitHub; nothing
    that looks like a secret (a token prefix such as ghp_ or github_pat_, a private key, a long run of hex or base64); never
    the value of any environment variable the settings name; and, when the agent was not shown all of the change, the words
    "partial review". Nothing in the problems repeats what was found."""
    t = str(text or "")
    problems = []
    if not t.strip():
        problems.append("the findings are empty: say what you found, or that you could not judge it")
    if len(t) > MAX_TEXT:
        problems.append(f"the findings are {len(t)} characters: keep them under {MAX_TEXT}, the few points that matter")
    if IMAGE.search(t):
        problems.append("the findings have a picture: leave pictures out")
    if HTML.search(t):
        problems.append("the findings have raw HTML (a tag between < and >): write plain markdown")
    if MENTION.search(t):
        problems.append("the findings mention someone with @: name a person in words, never with @")
    web, repo = str(pull.get("web") or "").rstrip("/").lower(), str(pull.get("repo") or "").lower()
    own = f"{web}/{repo}"
    for target in dict.fromkeys([*LINK.findall(t), *LINK_TARGET.findall(t)]):
        low = target.lower().rstrip(".,;:!?")
        if not (low == own or low.startswith(own + "/") or low.startswith(own + "?") or low.startswith(own + "#")):
            problems.append("the findings link somewhere other than this repository's own pages on GitHub: take the link "
                            "out and say it in words")
            break
    head = str(pull.get("head_sha") or "").lower()
    secret = bool(TOKEN_PREFIX.search(t) or PRIVATE_KEY.search(t))
    for run in HEX_RUN.findall(t):
        if run.lower() != head:
            secret = True
    for run in B64_RUN.findall(t):
        if re.search(r"[A-Z]", run) and re.search(r"[a-z]", run) and re.search(r"\d", run):
            secret = True
    if secret:
        problems.append("the findings contain something that looks like a secret (a token, a key, or a long random "
                        "string): never repeat one, say only that one is there")
    for name in pull.get("env") or []:
        value = os.environ.get(str(name), "")
        if len(value) >= 6 and value in t:
            problems.append("the findings contain the value of a secret the server holds: never repeat one")
            break
    if pull.get("truncated") and "partial review" not in t.lower():
        problems.append("you were shown only part of the change: say \"partial review\" in the findings and what was not "
                        "seen")
    return problems


def guard(values: dict, ctx: dict, hub=None) -> list[str]:
    """The hard rule on the review step's answer (``GUARDS["github-review"]``): a verdict among the three, and findings that
    pass ``clean`` for the pull request the run is about, knowing whether the agent was shown all of it."""
    problems = []
    verdict = str(values.get("verdict") or "")
    if verdict not in VERDICTS:
        problems.append(f"the verdict is one of {', '.join(VERDICTS)}")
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


def provide_pull(engine, run, step, member) -> dict:
    """``PROVIDERS["github-pr"]``: the run's pull request, read now from GitHub with the read token, as the review agent is
    shown it: ``{"pull_request": <text, framed as untrusted words>, "truncated": bool, "private": bool}``. Nothing of
    Nova's own records goes in it (no story, no title of a story, nobody's name): what the agent writes may be public.
    The read is this reviewed code's, for the step: the call to GitHub is made, and put on the track (``outside.called``), as
    the workflow (``Engine.automation_actor``), never as ``member``, the agent the text is shown to: that agent gets no
    client, no token and no tool, only the text."""
    from nova import web_access
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not rec or not hub.is_a(ref.split("/", 1)[0], "PullRequest"):
        raise ValueError(f"github-pr: the run is about a pull request, not {ref!r}")
    detail = lb.client.read_pull(hub, rec["repo"], int(rec["number"]), actor=engine.automation_actor(run))
    text, cut = material(detail, rec.get("repo_private") if isinstance(rec.get("repo_private"), bool) else None)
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
    lines = [f"Stand-in review (no model was used): the change touches {len(names)} file"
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


def _log(engine, run, ref: str, rec: dict, ok: bool, note: str) -> None:
    """A line on the pull request's ``comments_sent`` that a review comment was made (never its text). A failure to write it
    never undoes the comment."""
    hub = engine.hub
    try:
        now = hub.engine.instant().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        row = {"at": now, "by": None, "text": "", "sent": bool(ok), "note": note[:300]}
        fresh = hub.records.read(*ref.split("/", 1)) or rec
        hub.update_record(engine.automation_actor(run), ref, {**fresh, "comments_sent": [*(fresh.get("comments_sent") or []), row]},
                          run_id=run["id"])
    except Exception:  # noqa: BLE001 - the log is a convenience: the comment stands
        pass


def act_post_review(engine, run, step, params, actor) -> dict:
    """``github.post-review``: the one action that sends the review agent's words unread (``UNREAD``). Params: ``text`` and
    ``verdict`` only, and no address: the pull request is the run's own record. It checks the words again (``clean``, with
    what it knows of the pull request itself), that the member who did the review is still active, and that the pull request
    is still open at the head the sync last saw (else it posts nothing and says ``stale``). It posts one comment, signed as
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
    if not rec or not hub.is_a(ref.split("/", 1)[0], "PullRequest"):
        raise ValueError(f"github.post-review: the run is about a pull request, not {ref!r}")
    cfg = lb.config.settings(hub)
    row = lb.config.repo_of(cfg, rec.get("repo") or "")
    if row is None or row.get("review") != "comment":
        raise ValueError(f"{rec.get('repo')} is not a repository set for review comments in [practice.github]")
    who = str(((run.get("ctx") or {}).get("review") or {}).get("by") or "")
    member = hub.db.members.get(who) if who else None
    if not member or member.get("status") != "active":
        raise ValueError("the member who did the review is not active any more, so nothing is posted in their name")
    where = f"{rec['repo']}#{int(rec['number'])}"
    head = str(rec.get("head_sha") or "")
    if cfg["stand_in"]:
        problems = clean(text, facts(cfg, rec))
        if problems:
            raise ValueError("the findings do not pass the check before they are sent: " + "; ".join(problems))
        _log(engine, run, ref, rec, False, f"review comment ({VERDICTS[verdict]}): kept inside Nova, the demo's stand-in "
                                           f"for GitHub")
        return {"posted": True, "stale": False, "url": "", "id": 0, "head_sha": head, "stand_in": True}
    try:
        detail = lb.client.read_pull(hub, rec["repo"], int(rec["number"]), actor=actor)
    except RuntimeError as exc:
        raise RuntimeError(str(exc)) from None
    _, cut = material(detail)
    live = str(detail.get("head_sha") or "")
    if detail.get("state") not in ("open",) or (head and live != head):
        return {"posted": False, "stale": True, "url": "", "id": 0, "head_sha": head}
    problems = clean(text, facts(cfg, rec, truncated=cut))
    if problems:
        raise ValueError("the findings do not pass the check before they are sent: " + "; ".join(problems))
    body = f"{text.strip()}\n\n---\n{SIGN} Verdict: {VERDICTS[verdict]}."
    o = lb.client._outside()
    try:
        client = lb.client.connect(hub, cfg, actor, token="review")
        _status, answer = lb.client.post_comment(client, rec["repo"], int(rec["number"]), body)
    except (o.Unset, o.Blocked, o.Refused, o.RateLimited, o.Failed) as exc:
        raise RuntimeError(_why(exc, cfg, where)) from None
    cid = answer.get("id") if isinstance(answer.get("id"), int) and not isinstance(answer.get("id"), bool) else 0
    url = f"{cfg['web']}/{rec['repo']}/pull/{int(rec['number'])}" + (f"#issuecomment-{cid}" if cid else "")
    _log(engine, run, ref, rec, True, f"review comment ({VERDICTS[verdict]}) posted by the review agent")
    return {"posted": True, "stale": False, "url": url, "id": cid, "head_sha": head}


def act_recorded(engine, run, step, params, actor) -> dict:
    """``github.review-recorded``: what the review leaves on the pull request, from the post's own output only (``posted``,
    ``stale``, ``url``, ``id``, ``head_sha``): when it was posted, the head it reviewed, the count and the comment's address,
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
    change = {"review_wanted": False}
    if posted and not stale:
        change.update(reviewed_sha=sha if _lb().config.SHA.fullmatch(sha) else rec.get("head_sha"),
                      reviews=int(rec.get("reviews") or 0) + 1)
        url = str(params.get("url") or "")
        if url.startswith(_lb().config.settings(hub)["web"] + "/"):   # an address built here, never one GitHub sent
            change["review_url"] = url
    hub.update_record(actor, ref, {**rec, **change}, run_id=run["id"])
    return {"recorded": bool(posted and not stale), "summary":
            "The review was posted and recorded." if posted and not stale else "The pull request had moved on: nothing "
            "was posted, and the next poll asks again if it still needs a review."}
