"""Sending a comment to a pull request on GitHub: the only thing Nova writes there. A comment is only a comment on the
pull request's conversation (``POST /repos/{owner}/{name}/issues/{number}/comments``): never a review, an approval or a
merge, whatever the token could do. It is a person's: it is sent only from the ``github-comment`` workflow, whose work the
person who started it does, in the words they confirm.

Either way it ends up on the pull request record's ``comments_sent`` (when, who, the words, whether it reached GitHub, what
happened), so a comment that did not go is not lost, and the person is told when it did not. Under the demo's stand-in it
is kept there as not sent to GitHub (``real`` is false) and nothing leaves Nova. Every ``why`` is a sentence that ends with
a full stop and leads with what the person can do, in words a person reads (no setting name in a sentence that is for
them, but the variable's name for whoever runs the server)."""

from nova import schema

SIGNATURE = "\n\n-- sent from Nova by {who}"
NAME_CAP = 80   # characters of the sender's name in the signature
NOT_SENT_DEMO = "Not sent: GitHub is not connected here."   # what a comment kept under the stand-in says of itself


def _lb():
    return lib   # noqa: F821 - the module loader's ``lib``


def room(signed: bool = True) -> int:
    """The characters a person's own words may take: the comment, its signature included, holds ``COMMENT_CAP`` at most
    (the form's ``max_length`` is this for a signed comment, and a test holds the two together)."""
    return _lb().client.COMMENT_CAP - (len(SIGNATURE.format(who="x" * NAME_CAP)) if signed else 0)


def _who(hub, actor: dict) -> str:
    return str((hub.db.members.get(actor.get("id")) or actor).get("name") or actor.get("id") or "a member")[:80]


def _keep(hub, actor, pr_ref: str, text: str, sent: bool, note: str, run=None) -> None:
    """Add the comment to the pull request's table, whether it went or not."""
    pr = hub.records.read(*pr_ref.split("/", 1)) or {}
    row = {"at": hub.engine.instant().replace(microsecond=0).isoformat().replace("+00:00", "Z"),
           "by": actor.get("id") if actor.get("kind") == "person" else None, "text": text,
           "sent": bool(sent), "note": note[:300]}
    writer = hub.engine.automation_actor(run) if run else _lb().sync.ACTOR   # the table is the workflow's to write
    hub.update_record(writer, pr_ref, {**pr, "comments_sent": [*(pr.get("comments_sent") or []), row]},
                      run_id=run["id"] if run else None)


def send_comment(hub, pull_ref: str, text: str, *, signed: bool = True, actor: dict, run: dict | None = None) -> dict:
    """Send ``text`` as a comment on the pull request record ``pull_ref`` (``"GitHubPullRequest/<id>"``), as ``actor``.
    ``signed``: add a line saying it was sent from Nova by the actor's name (GitHub shows only Nova's token holder).
    Returns ``{"sent": bool, "why": str, "real": bool}``: ``why`` is empty when it went, and in words when it did not (no
    write token named or set, a refusal, a limit, the address blocked, GitHub down); ``real`` is false under the stand-in; ``id``: the comment's id as GitHub gave it (an integer; 0 when it gave none).
    Never raises for what GitHub does. It does raise for what is the caller's to put right: a pull request that is not
    there, or a comment with no words."""
    lb = _lb()
    cfg = lb.config.settings(hub)
    pr = hub.records.read(*str(pull_ref).split("/", 1)) if pull_ref and "/" in str(pull_ref) else None
    if pr is None or not hub.is_a(str(pull_ref).split("/", 1)[0], "GitHubPullRequest"):
        raise ValueError(f"{pull_ref or 'that'} is not a pull request Nova follows")
    body = lb.config.block(text, None).strip()   # the words as they are, never cut here: a comment too long is refused
    if not body:
        raise ValueError("there are no words to send: write the comment first")
    if signed:
        body += SIGNATURE.format(who=lb.config.plain(_who(hub, actor), NAME_CAP))
    if len(body) > lb.client.COMMENT_CAP:
        raise ValueError(f"the comment is {len(body)} characters with the line that says who sent it, and a comment holds at "
                         f"most {lb.client.COMMENT_CAP}: shorten it by {len(body) - lb.client.COMMENT_CAP}")
    where = f"{pr.get('repo')}#{int(pr.get('number') or 0)}"
    if cfg["stand_in"]:
        why = NOT_SENT_DEMO
        _keep(hub, actor, pull_ref, body, False, why, run)
        return {"sent": False, "why": why, "real": False}
    row = lb.config.repo_of(cfg, pr.get("repo") or "")
    if row is None:
        why = (f"Nova no longer follows {pr.get('repo')}. Ask a policy owner to add it back to the GitHub settings "
               f"(repositories).")
        _keep(hub, actor, pull_ref, body, False, why, run)
        return {"sent": False, "why": why, "real": True}
    if not cfg["write_env"]:
        why = ("Nova has no permission to comment on GitHub yet. Ask whoever runs the server to set it up (write_env "
               "in [connectors.github] names the variable that holds the token).")
        _keep(hub, actor, pull_ref, body, False, why, run)
        return {"sent": False, "why": why, "real": True}
    o = lb.client._outside()
    try:
        client = lb.client.connect(hub, cfg, actor)
        _status, answer = lb.client.post_comment(client, row["name"], int(pr["number"]), body)
    except o.Unset:
        why = (f"Nova has no permission to comment on GitHub yet. Ask whoever runs the server to set {cfg['write_env']} "
               f"(the token that may comment).")
    except o.RateLimited:
        why = f"GitHub is limiting how often Nova may write ({where}). Start “Comment on this pull request” again in a few minutes."
    except o.Refused as exc:
        status = getattr(exc, "status", None)
        why = {401: f"GitHub did not accept Nova's permission (401). Ask whoever runs the server to check {cfg['write_env']}: "
                    f"the token may have expired or been revoked.",
               403: f"GitHub refused Nova's permission to comment on {where} (403). Ask whoever runs the server to check "
                    f"{cfg['write_env']}: it needs the permission to write pull requests or issues.",
               404: f"GitHub has no {where}, or Nova's token cannot see it (404). Ask whoever runs the server to check "
                    f"{cfg['write_env']}.",
               422: f"GitHub would not take this comment on {where} (422). The pull request may be locked."}.get(
            status, f"GitHub refused the comment on {where} ({status}). Try again later.")
    except (o.Blocked, o.Failed) as exc:
        why = lb.client.explain(exc, cfg, where).rstrip(". ") + ". Try again later."
    else:
        _keep(hub, actor, pull_ref, body, True, "sent to GitHub", run)
        cid = answer.get("id") if isinstance(answer.get("id"), int) and not isinstance(answer.get("id"), bool) else 0
        return {"sent": True, "why": "", "real": True, "id": cid}
    _keep(hub, actor, pull_ref, body, False, why, run)
    return {"sent": False, "why": why, "real": True}


def lb_review_problems(hub, rec: dict, text: str, signed: bool) -> list[str]:
    """What is wrong with a person's comment (``review.comment_problems``) for the pull request ``rec``."""
    lb = _lb()
    return lb.review.comment_problems(text, lb.review.facts(lb.config.settings(hub), rec), room=room(signed))


def act_comment(engine, run, step, params, actor):
    """``github.comment``: send what the person wrote (``text``) to the run's pull request, as the person who started the
    run (the run's own starter: the comment is theirs, not the workflow's). A failure is told to them, in words, with the
    text kept on the pull request; it is returned, not raised, so the run ends and the person decides."""
    hub = engine.hub
    who = hub.db.members.get(run.get("started_by")) or {}
    if who.get("kind") != "person":
        raise ValueError("a comment is sent only for a person: start github-comment as one")
    person = {**who, "id": run["started_by"]}
    ref = str(params.get("ref") or run["record"])
    signed = params.get("signed") not in (False, "false", "no", "0", 0)
    rec = hub.records.read(*ref.split("/", 1)) or {}
    problems = lb_review_problems(hub, rec, str(params.get("text") or ""), signed)
    if problems:   # the form checks this too: refused here as well, in words, and nothing is kept or sent
        raise ValueError(" ".join(p.rstrip(".") + "." for p in problems))
    res = send_comment(hub, ref, str(params.get("text") or ""), signed=signed, actor=person, run=run)
    if not res["sent"] and res["real"]:
        engine.alert(run, step, f"Your comment was not sent to GitHub. {res['why']} Your words are kept on the pull "
                     f"request's page, under Comments from Nova.", assignee=person["id"],
                     about=str(params.get("ref") or run["record"]))
    return {**res, "summary": "Sent to GitHub." if res["sent"] else
            (res["why"] if not res["real"] else f"Not sent. {res['why']}")}
