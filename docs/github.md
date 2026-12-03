# GitHub: pull requests followed on their stories

The github module (`modules/github`) keeps the pull requests of the repositories a project's code lives in, read from
GitHub by polling, so that a story follows GitHub's own review and merge. A pull request is a record of its own, linked
to the stories it is for. A story shows where its pull requests stand and moves with them. A person may also send a
comment to a pull request from Nova. This page says what it holds, how it is set up, how a pull request finds its story,
what it does to the story, and what it will never do. It needs the projects module (`requires = ["projects>=10"]`) and
core 1.6, for the clock work it polls with, the outside client it reads with and the action that moves a story by its
own workflow. It assumes no kind of practice.

The sections "What it holds" to "The stand-in for a demo" describe the module's first version. "Review by an agent"
describes what is pinned for the version that adds an agent's review of a pull request; read it as that, until the
module says so.

## What it holds

| What | Is |
|---|---|
| Pull request (`PullRequest`, key `GHPR`) | One pull request of a configured repository, in the project the repository belongs to. Every field is written by the poll or a workflow, never by hand: it has no New button and no edit. A person who may read the project reads it |
| Issue, one more field | **Pull requests** (`github_state`): where the issue's pull requests stand, over all of them. Written by the module's workflows alone |
| `github-follow` | Moves the stories a changed pull request is for, and tells the project lead what needs a person |
| `github-link` | A member links a pull request to a story by hand, or takes a link they made off |
| `github-comment` | A member sends a comment to a pull request, in words they confirm first |
| A Pull requests tab on an issue, a chart and a tree on an epic | The pull requests an issue is for; the epic's issues at every level by where their pull requests stand |

A pull request keeps its repository, number, title, who opened it (the GitHub login, and the member the login maps to),
the first mapped reviewer, branch, state (draft, open, merged, closed), review (none, requested, changes requested,
approved), checks (none, running, passing, failing), the day it was merged, the stories it is for, and the comments sent
to it from Nova. It keeps **no description and no comment of anyone else's**: what a stranger wrote stays on GitHub. Its
title has control characters and hidden marks taken out and is cut at 200 characters, and its link to GitHub is built from
the repository's name and the number, never from an address GitHub sent.

A pull request is seen by the members of its project when the project is private (it falls under the project as an issue
does). The data class `github` is read by `project-member`, `project-lead` and `project-admin`, and by no assistant agent.

## Settings: `[practice.github]`

The practice says which repositories to read, and with which tokens, under `[practice.github]` in its pack or overlay. A
module's settings change by a reviewed pack upgrade, as any practice setting does.

```toml
[practice.github]
api = "https://api.github.com"        # https only; the default. A GitHub Enterprise server's own address works too
read_env = "GITHUB_READ_TOKEN"        # the NAME of an environment variable: the token that reads
write_env = "GITHUB_WRITE_TOKEN"      # the NAME of the one that comments; leave it empty and Nova never posts
poll_seconds = 60                     # how often to ask; 30 or more
stand_in = false                      # true in a demo: no network, canned pull requests
# web = "https://github.com"          # where GitHub's own pages are, when it cannot be worked out from api

[[practice.github.repo]]
name = "openteams/web"                # owner/name
project = "WEB"                       # the code of the project its pull requests belong to

[practice.github.logins]              # a GitHub login, and the member it is
ethan-b = "ethan"
```

- **A repository belongs to one project.** That is the scope of its pull requests, and only keys of that project's code
  link a story. A repository named twice is refused.
- **A token is never written down.** The settings name an environment variable and the server holds the value. A value
  that looks like a token (`ghp_...`, `github_pat_...`) in the place of a name is refused, in words. Nothing of a token is
  in git, the track or a record.
- **Two tokens, two jobs.** The read token is sent on every read and nowhere else. The write token is sent on a comment and
  nowhere else, and a comment never falls back to the read token. A variable that is not set is said in words and nothing
  is sent: Nova never makes an unauthenticated call in its place.
- **Logins** map a GitHub login to a member. A pull request by a login mapped to no one has no author in Nova; a story
  waiting for one is told to the project lead.

The tokens are what limits GitHub's side. Give the read token read access to pull requests, checks and the repository's
metadata and nothing more, and the write token only what comments need.

## Polling

The module brings clock work (`TICKS["github.sync"]`, see docs/packs.md): the clock calls it every 30 seconds, outside any
database transaction, and it asks GitHub no more often than `poll_seconds`. For each repository it reads first, and writes
after:

1. the pull requests changed since the last poll (the newest first page only on the first poll: the history from before
   Nova was there is not fetched), sending the first page's ETag so that an unchanged poll costs nothing;
2. for each changed one, its reviews, and the checks of its latest commit, and again the checks of open ones, since a check
   finishing does not change a pull request's own time;
3. the records: each pull request created or updated through one path, `apply_pulls`, which the stand-in and the tests use
   as well;
4. `github-follow`, started on each pull request that changed.

What is kept between polls (the cursor, the ETag, a back-off when GitHub limits the token) is in the setting
`github_sync`. A slow or refusing repository does not stop the others. A rate limit sets a back-off and says nothing while
it lasts. Anything else is raised once at the end, so the core logs it as `tick.failed` on the track and, on the third
failure in a row, gives the practice's escalation role one notice that the next success clears. Calls are on the track
as `outside.called` (a poll that finds nothing changed leaves none): the service, the method, the path without its query and the
status, never a header, a token or a body.

## How a pull request finds its story

Matching is narrow on purpose: a wrong match costs a story moved on.

- A key of the repository's own project in the pull request's **title** or **branch name** links it (`WEB-12`,
  `web-12-guest-checkout`). The code is a word of its own: `WEBSITE-3` and `XWEB-3` are not `WEB-3`.
- In the **description**, a key counts only on a line that starts with `Closes`, `Fixes`, `Resolves`, `For` or `Story`
  (after a bullet, a quote mark or bold marks). "See WEB-9" links nothing. The description is read for this and never kept.
- A key of another project, or one that names something that is not an issue of this repository's project, is ignored.
  Nova resolves a key as everywhere else (`Hub.find_key`), so a key a story had before it moved to another project still
  finds it, and is then refused as another project's.
- A person links one by hand with `github-link` (a story of the pull request's own project), for a pull request that does
  not name its story. A link made by a key in the text is not taken off here: take the key out of the text on GitHub.

## What it does to its stories

A story's **Pull requests** field is worked out over all of its pull requests, not from the one that changed:

- A pull request open or draft for it says the most urgent thing any of them says: changes requested, then review
  requested, then approved, then open, then draft.
- **Merged** is the owner's rule, stated exactly: **a story is finished when no pull request for it is open or draft AND at
  least one is merged.** A pull request that was closed and not merged never blocks it, and alone finishes nothing: a story
  whose only pull request was closed says Closed, and the project lead is told that it is not finished.

What `github-follow` then does to the story, by its own project's workflow, as that workflow's own move (`record.advance`)
with the pull request named in the answer, so the story's History says why it moved:

| The story's pull requests say | A story in To do | In progress | In review |
|---|---|---|---|
| draft, open | goes to In progress | | |
| review requested, approved | goes to In progress, then In review (a project with a review) | goes to In review | |
| changes requested | goes to In progress | | goes back to In progress |
| finished (the rule above) | see below | goes to Done (to In review where its workflow has no direct move, for a person to finish) | goes to Done |

- **A To do story whose pull requests meet the finished rule walks through its project's workflow to Done in one go when
  it has an assignee** (its own, otherwise the pull request's mapped author, who is made its assignee). If it has none, it
  stays where it is and the project lead is told.
- **A story with nobody to work it** (a pull request is open for a To do story, it has no assignee and the author's login
  is mapped to no one) stays, and the lead is told once.
- **A move the story's workflow would refuse is refused here too**, and told to the lead once, never forced. A project whose
  workflow has no such move (a simple one has no In review) is passed over quietly: the story goes as far as its workflow lets
  it. A signed move is a person's: the walk stops there.
- **A pull request that appears for a story that is already done** tells the project lead and the story's assignee. Nothing
  is reopened (see "Not here yet" in docs/projects.md).
- Each piece of news is told once. A poll that changes the pull request again does not repeat it, and the note is
  forgotten when what it said no longer holds.

The projects module does not know any of this: `projects-simple` and `projects-review` are not changed, and a story's own
workflow decides what it accepts.

## Sending a comment

A member with `project-member`, `project-lead` or `project-admin` starts **Comment on a pull request** (`github-comment`)
on a pull request page, writes the comment, reads it once more and chooses Send to GitHub. Nothing is sent before they do.

- It is a comment on the pull request's conversation, to the issue-comments address of that repository and no other
  (`POST /repos/<owner>/<name>/issues/<number>/comments`). It is never a review, an approval or a merge, whatever the token
  could do.
- It is signed "-- sent from Nova by <name>" unless the person unticks that, because GitHub shows only the token's owner.
  It holds 10000 characters at most.
- It is sent as the person who started the run, with the write token. Nova writes the comment on the pull request's record
  as well: when, who, the words and whether it reached GitHub, so one that did not go is not lost.

When it does not go, the person is told, in words, and the text is kept on the pull request:

| What happened | What the person is told |
|---|---|
| No write variable named in `[practice.github]` | Nova is not set to comment on GitHub: `write_env` names no environment variable |
| The variable is not set | the server needs that environment variable (a token that may comment) first |
| 401 | GitHub did not accept the token: it may have expired or been revoked |
| 403 | the token may not comment on that pull request: it needs permission to write pull requests or issues |
| 404 | GitHub has no such pull request, or the token cannot see it |
| 422 | GitHub would not take it: the pull request may be locked |
| GitHub is limiting the token | try again in a few minutes |
| The address is blocked, GitHub is down, or the answer was not usable | said in words, with the repository and number |
| The repository is no longer in the settings | the comment was not sent |

## The stand-in for a demo

For a demo, `stand_in = true` in `[practice.github]` makes the module a stand-in for GitHub, as a model has a stand-in. The
poll makes no call at all. The module's `demo_pulls` makes canned pull requests, in GitHub's own shapes, against the demo's
real story keys, one for each way a pull request can stand (draft, review requested, changes requested, approved, merged,
failing checks, closed, and one for a story already finished), and they go through the same `apply_pulls` and
`github-follow` as a real one. A comment "sent" is kept on the pull request and marked as not really sent, and the page says
so. Nothing leaves Nova and no token is needed. Pointing a practice at real GitHub is a configuration step: take
`stand_in` out, and set the tokens in the server's environment.

## Review by an agent

*What follows is what the second version pins. It is written from that description and is to be checked against the
module's code when it lands.*

A repository opts in to an agent's review of its pull requests, and a review is posted to GitHub as a comment.

```toml
[[practice.github.repo]]
name = "openteams/web"
project = "WEB"
review = "comment"                    # opt in; without it no review is made or posted
review_env = "GITHUB_REVIEW_TOKEN"    # the NAME of a separate token; this is the default
```

- **Who reviews.** An agent holding the role `github-reviewer` and the skill `github-review` reads the pull request. It
  reads it through the module, with the read token (`read_pull`): the agent has **no internet tools**, so it can fetch
  nothing and put nothing into an address.
- **What the agent reads is a stranger's text.** A pull request's title, description and patch are words outside the
  practice, so the agent is an agent that reads outside words (docs/customizing.md, "Internet access"): it writes no record,
  sends nothing and starts nothing. Its findings are the output of one step, and the module lists the provider that reads
  the pull request as `OUTSIDE`.
- **How its findings are posted.** The workflow has one automation that says `unread = true`, on the module's comment
  action, which the module lists in `UNREAD`. It posts the agent's words as they are as **one comment on that pull request**
  (the comment address only, never a review, an approval or a merge), with the review token. Nobody reads the findings
  before they are posted: that is the exception, and it is listed to the owners who approve the workflow and at install
  and upgrade.
- **The text is cleaned twice**, once when the agent hands it in and once before it is posted: cut to a length, with no
  images, no `@` mentions, no links to anything off the repository, and nothing that looks like a secret.
- **One review for each request.** A request for review is answered once. A review made for a head commit that is no longer
  the pull request's head is not posted.
- **Nothing is written into a record.** The findings are not written to the pull request's record or to any other: Nova
  keeps that a review was posted, and where.
- **When it fails.** The automation's `on_fail` names a state for a person only, and its work lists the agent's findings in
  its context. If the comment cannot be posted (no review token set, a refusal by GitHub, a limit), a project lead is given
  that work, is shown the findings and can send them by hand with `github-comment`. No workflow takes that work for them.

## Not here yet

An approval, a request for changes or a merge from Nova (the module never makes one; a GitHub App with narrower rights is
the better follow-up than a token, since a fine-grained token cannot be limited to comments), a webhook in place of polling and
reopening a story a late pull request was opened for.
