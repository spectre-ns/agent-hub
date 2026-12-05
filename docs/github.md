# GitHub: pull requests followed on their stories

The github connector (`connectors/github`) keeps the pull requests of the repositories a project's code lives in, read from
GitHub by polling, so that a story follows GitHub's own review and merge. A pull request is a record of its own, linked
to the stories it is for. A story shows where its pull requests stand and moves with them. A person may also send a
comment to a pull request from Nova, and a repository may opt in to a review of its pull requests by an agent, posted as a
comment. This page says what it holds, how it is set up, how a pull request finds its story, what it does to the story,
how the review works, and what it will never do. GitHub comes from outside Nova, so it is a **connector**, not a module: an overlay attaches it with `connectors = ["github"]`
(or a `[connectors.github]` table, which also holds its settings), and it needs the project-management module in the
overlay's `requires` (`needs = ["project-management>=15"]` in its `connector.toml`). It needs core 1.10, for the clock work it
polls with, the outside client it reads with, the action that moves a story by its own workflow and a page of its own (the
demo's stand-in page). It assumes no kind of practice. Its files are reviewed by digest as a module's are: a change on disk
is not run until a policy owner has reviewed it (`nova overlay review`) and another has put it into force (`nova overlay
upgrade`); `nova overlay status` lists it. The record type is `GitHubPullRequest` (a connector's type ids start with its name;
it was `PullRequest`: `replaces_types = { GitHubPullRequest = "PullRequest" }` in its `connector.toml` makes the upgrade turn each stored pull request into the new type in place, keeping its id, key GHPR and links), its workflows, views and skills start with `github-`. A connector the overlay names after the hub
was set up is attached with the steps in docs/customizing.md, "Change what is already installed".

## What it holds

| What | Is |
|---|---|
| Pull request (`GitHubPullRequest`, key `GHPR`) | One pull request of a configured repository, in the project the repository belongs to. Every field is written by the poll or a workflow, never by hand: it has no New button and no edit. A person who may read the project reads it |
| Issue, one more field | **Pull request state** (`github_state`): where the issue's pull requests stand, over all of them. Written by the connector's workflows alone |
| `github-follow` ("Update its stories now") | Moves the stories a changed pull request is for, and tells the project lead what needs a person |
| `github-link` ("Link this pull request to an issue") | A member links a pull request to an issue by hand, or removes a link they made |
| `github-comment` ("Comment on this pull request") | A member sends a comment to a pull request, in words they confirm first |
| `github-review` | The review agent's review of a pull request, for a repository that opted in: its findings posted as one comment (see "Review by an agent") |
| `github-reviewer`, `github-review` | The role and the skill of the review agent. The role reads pull requests and writes nothing in Nova |
| A Pull requests tab on an issue, a chart and a tree on an epic | The pull requests an issue is for; the epic's issues at every level by where their pull requests stand |

A pull request keeps its repository, number, title, who opened it (the GitHub login, and the member the login maps to),
the first mapped reviewer, branch, state (draft, open, merged, closed), review (none, requested, changes requested,
approved), checks (none, running, passing, failing), the day it was merged, the stories it is for, the comments sent to it
from Nova, and, for the review agent, whether a review is wanted now, why not when one was asked for and is not coming, the
version it last reviewed, how many reviews it has made and where its comment is. Never what the agent found (the demo's stand-in alone keeps its comment, marked not sent). It keeps **no description and no comment of anyone else's**: what a stranger wrote stays on GitHub. Its
title has control characters and hidden marks taken out and is cut at 200 characters, and its link to GitHub is built from
the repository's name and the number, never from an address GitHub sent.

A pull request is seen by the members of its project when the project is private (it falls under the project as an issue
does). The data class `github` is read by **people only**: its title and branch name are written by whoever opened the
pull request, and an agent that read them could be steered by them. The core cannot limit a grant to people, so the class
is given to a role of its own, **`github-reader`** (and to `project-management-lead` and `project-management-admin`), and not to `project-management-member`,
which agents hold. An overlay gives `github-reader` to its people and **never to an agent**; no role the connector defines for an
agent (the review agent's included) reads the class. A limit in the core (a grant an agent cannot hold) would be stronger
than this. Nothing the connector writes into a notice, a story's note or History names a pull request by its title
or branch: it says `owner/name#number`, and the Pull requests tab carries the link. The words from outside it does keep (the
title, the branch, a login) have every control character and every Unicode format character taken out (bidi marks, zero-width
spaces, soft hyphens, tag characters) and are cut short.

## Settings: `[connectors.github]`

The overlay says which repositories to read, and with which tokens, under `[connectors.github]` in its `pack.toml` (they
were `[practice.github]`; the connector's code reads them with `connectors.settings(hub.pack, "github")`). They change by a
reviewed overlay upgrade, as any practice setting does: take `[connectors.github]` out of the overlay and upgrade, and the
connector names no repository and polls nothing.

```toml
[connectors.github]
api = "https://api.github.com"        # https only; the default. A GitHub Enterprise server's own address works too
read_env = "GITHUB_READ_TOKEN"        # the NAME of an environment variable: the token that reads
write_env = "GITHUB_WRITE_TOKEN"      # the NAME of the one that comments; leave it empty and Nova never posts
poll_seconds = 60                     # how often to ask; 30 or more
stand_in = false                      # true in a demo: no network, canned pull requests
# web = "https://github.com"          # where GitHub's own pages are, when it cannot be worked out from api
review_env = "GITHUB_REVIEW_TOKEN"    # the NAME of the review agent's own token (the default); needed once a repository opts in
review_max_lines = 1500               # a pull request with more changed lines (added and removed) is left to a person
review_max_files = 40                 # ... or with more changed files
review_per_hour = 10                  # reviews started in an hour, for each repository

[[connectors.github.repo]]
name = "openteams/web"                # owner/name
project = "WEB"                       # the code of the project its pull requests belong to
review = "comment"                    # optional: the review agent reviews its pull requests (leave it out: no review)

[connectors.github.logins]              # a GitHub login, and the member it is
ethan-b = "ethan"
```

- **A repository belongs to one project.** That is the scope of its pull requests, and only keys of that project's code
  link a story. A repository named twice is refused.
- **A token is never written down.** The settings name an environment variable and the server holds the value. A value
  that looks like a token (`ghp_...`, `github_pat_...`) in the place of a name is refused, in words. Nothing of a token is
  in git, the track or a record. Set the variables for every process that ticks the clock or runs agents (`nova serve`, `nova tick`
  from cron, `nova agents run`), not only the web server: a process without the read token cannot poll, and one without the
  review token cannot post a review. `deploy/env.example` lists them.
- **Three tokens, three jobs.** The read token is sent on every read and nowhere else. The write token is sent on a person's
  comment and nowhere else. The review token is sent on the review agent's comment and nowhere else. None falls back to
  another, and once a repository opts in, `review_env` must name a variable that is neither `read_env` nor `write_env`. A variable that is not set is said in words and nothing
  is sent: Nova never makes an unauthenticated call in its place.
- **Logins** map a GitHub login to a member. A pull request by a login mapped to no one has no author in Nova; a story
  waiting for one is told to the project lead. A mapped login is also one Nova knows (see "Whose pull requests count").
- **A mistake in the table is reported by the first poll**, not by an overlay review or upgrade: a poll that cannot read the
  table fails with words that name the table and the key (`[connectors.github] poll_seconds is at least 30`), and the core
  logs it as `tick.failed`. Taking the table out does not turn the connector off on a hub already running it: set `repo` to
  none, or detach the connector from the overlay.

The tokens are what limits GitHub's side. Give the read token read access to pull requests, checks and the repository's
metadata and nothing more, and the write and review tokens only what comments need. The three `review_` limits are whole
numbers, from 1.

## Polling

The connector brings clock work (`TICKS["github.sync"]`, see docs/overlays.md): the clock offers it at most every 30 seconds, as
often as the server ticks (`--tick-interval`, 60 seconds by default; 0 turns polling off), outside any database
transaction, and it asks GitHub no more often than `poll_seconds`. For each repository it reads first, and writes
after:

1. the pull requests changed since the last poll (the newest first page only on the first poll: the history from before
   Nova was there is not fetched), sending the first page's ETag so that an unchanged poll costs nothing;
2. for each changed one, its reviews, and the checks of its latest commit, and again the checks of open ones, since a check
   finishing does not change a pull request's own time; and, for a merged one the records do not yet hold with who merged
   it, the pull request itself, because GitHub's list has no `merged_by` (only the single pull request's answer does). That
   read counts against the same deadline and caps as the others; when it fails the pull request is kept merged, without who
   merged it, and the poll goes on. The stand-in is read the same way (its list carries no `merged_by`, its own answer does);
3. the records: each pull request created or updated through one path, `apply_pulls`, which the stand-in and the tests use
   as well;
4. `github-follow`, started on each pull request that is new or whose state, review, checks, stories, head, reviewer,
   author, merge date or unlinked issues changed (`FOLLOWED` in lib/sync.py). A poll that finds none of that starts nothing,
   so a pull request's History does not fill with “Update its stories now” every minute; a change nothing follows (its size,
   its wording, a review wanted, when it was last seen) is still written. A pull request is written first and kept in the setting as
   waiting to be followed; one whose follow cannot start (it is said at the end of the poll, as any failure is) stays
   waiting and is started again at the next poll, up to ten times, so a story is not left behind because a start failed once.
   The demo's stand-in follows through the same list.

What is kept between polls (the cursor, the ETag, a back-off when GitHub limits the token, the follows still to start) is in
the setting `github_sync`. The poll runs on the clock's thread and the stand-in page's acts on the server's, so every change of
that setting is one load, change and save under one lock, never held while a follow runs: a follow that is slow does not
write back an old copy over what another thread did meanwhile. A slow or refusing repository does not stop the others. A rate limit sets a back-off and says nothing while
it lasts. Anything else is raised once at the end, so the core logs it as `tick.failed` on the track and, on the third
failure in a row, gives the practice's escalation role one notice that the next success clears. Calls are on the track
as `outside.called` (a poll that finds nothing changed leaves none): the service, the method, the path without its query and the
status, never a header, a token or a body.

## How a pull request finds its story

Matching is narrow on purpose: a wrong match costs a story moved on.

- **Only a pull request from someone Nova knows is matched.** Its author's GitHub login must be one the practice mapped
  (`[connectors.github.logins]`), or GitHub must say the repository's own people know them (`author_association` `OWNER`,
  `MEMBER` or `COLLABORATOR`). A pull request that names issues but was opened by anyone else is still recorded as a pull
  request, its issues are left alone, and the project lead is told once: "Pull request owner/name#12 names WEB-3 but was
  opened by someone Nova does not know (login). To follow it, open it and choose “Link this pull request to an issue”."
  (The page shows the same under "Why its issues are not linked".)
- **At most five issues for one pull request.** One that names more is matched to none, and the lead is told the same way.
- **A link a person makes by hand counts for a pull request by anyone**, and clears that note for the issue.

- A key of the repository's own project in the pull request's **title** or **branch name** links it (`WEB-12`,
  `web-12-guest-checkout`). The code is a word of its own: `WEBSITE-3` and `XWEB-3` are not `WEB-3`.
- In the **description**, a key counts only on a line that starts with `Closes`, `Fixes`, `Resolves`, `For` or `Story`
  (after a bullet, a quote mark or bold marks). "See WEB-9" links nothing. The description is read for this and never kept.
- A key of another project, or one that names something that is not an issue of this repository's project, is ignored.
  Nova resolves a key as everywhere else (`Hub.find_key`), so a key a story had before it moved to another project still
  finds it, and is then refused as another project's.
- A person links one by hand with “Link this pull request to an issue” (`github-link`: an issue of the pull request's own
  project), for a pull request that does not name its issue, or that Nova did not link because of who opened it. A start
  that names an issue of another project is refused, saying so (the link is checked in the step, since an issue is in a project by its owners). A pick that cannot be made (an issue that was never linked by
  hand, one linked by its key in the text) ends the run with a plain “Not linked: …” and why; it is never a failed step. Linking a story the text already
  names by its key says it is already linked by its key and adds nothing; taking off a hand link made beside a key says the
  key still links it. A link made by a key in the text is not taken
  off here: take the key out of the text on GitHub.

### Whose pull requests and reviews count

A pull request or a review written by a stranger must not move a story. So a pull request is matched to stories only when
its author is known (above), and a **review counts toward a story's state only when its reviewer is known the same way**
(a mapped login, or `OWNER`, `MEMBER` or `COLLABORATOR`): an approval or a request for changes by anyone else changes
nothing, whether it comes first or later, and a stranger's "dismissed" does not clear a colleague's request. A review that
does not count is still on GitHub; Nova does not show it. A link made by hand counts for any author, but its reviews still
count only from known reviewers.

## What it does to its stories

A story's **Pull request state** field is worked out over all of its pull requests, not from the one that changed:

- A pull request open or draft for it says the most urgent thing any of them says: changes requested, then review
  requested, then approved, then open, then draft.
- **Merged** is the owner's rule, stated exactly: **a story is finished when no pull request for it is open or draft AND at
  least one is merged.** A pull request that was closed and not merged never blocks it, and alone finishes nothing: a story
  whose only pull request was closed says Closed, and the project lead is told that it is not finished.

What `github-follow` then does to the story, by its own project's workflow, as that workflow's own move (`record.advance`)
with the pull request named in the answer, so the story's History says why it moved, in words (`say`): “Moved to In review:
pull request sandpiper-demo/sandpiper#105 was opened for review on GitHub”, “Moved to In progress: changes were requested
on pull request …”, “Moved to Done: pull request … was merged on GitHub” (when a merge finishes it, the pull requests named are the merged
ones, all of them: “pull requests a#1 and a#2 were merged”; never one that was closed unmerged after). It works from the story's whole state
(`follow.NEXT`), one move at a time, from where the story is, at most four moves in a run, and stops at the first move that is
not made:

| The story's pull requests say | A story in To do | In progress | In review |
|---|---|---|---|
| draft, open | goes to In progress | | |
| review requested, approved | goes to In progress, then to In review | goes to In review | |
| changes requested | goes to In progress | | goes back to In progress |
| finished (the rule above) | goes to In progress, then on to Done (through In review where the project reviews) | goes to Done, or, where its workflow has no such move, to In review and then to Done | goes to Done |

- **A To do story whose pull requests meet the finished rule walks to Done in one run** when it has an assignee: its own,
  otherwise the pull request's author, when that GitHub login is mapped to a member (who is made its assignee). A pull
  request closed without merging gives nobody the story. In a project
  that reviews it goes through In review. If it has no assignee and the author is mapped to no one, it stays To do and the
  project lead is told once ("nobody is assigned, and Nova does not know who <login> is", with the way to put it right).
  Once someone is assigned (or the story has moved on), the next poll follows its pull requests again, whether or not
  GitHub changed anything, so a story whose only pull request merged in the meantime is finished.
- **The move to In progress needs an assignee.** The move to In review in a project that reviews is sent to a person who holds
  `project-management-member` and is not the one who works the story: the pull request's own reviewer first (the first mapped person
  whose review was asked for, or who last reviewed), then the project's lead, then its other members (only those, when the
  project lists any), then anyone who holds the role: but only from among those the story's review step may be given to now
  (its own rules, such as who did the work, and the project's reach), so a pick the workflow would refuse is never made. When there is nobody, the story stays, and the lead is told once that
  nobody who works in the project can be sent it to review.
- **The author who has the work takes it.** When a move to In progress (a story started by a pull request, or sent back after
  changes were asked for) leaves a story whose open work is given to the pull request's author (the member the login is mapped to),
  that person takes the work through the engine's own claim: the track says they took it and the follow's step caused it, and the
  story reads “taken”, not “given, not yet taken”. Work given to anyone else, or already taken, is left as it is.
- **A merge is no agent's writing.** The connector writes no story's `deliverable` (“What the agent wrote”): a merge or a move to In review
  is said in the story's History and the step's note only.
- **A move the story's workflow would refuse is refused here too**, and told to the lead once, with the reason in words and
  “Move it yourself on its page”, never forced. The attempt leaves nothing behind (no “taken by” line in the story's History).
  A project whose workflow has no such move (a simple one has no In review) is passed over quietly: the story goes as far as
  its workflow lets it. A signed move is a person's: the walk stops there.
- **A story whose pull request state could not be written** is told to the lead with the reason, and the other stories go
  on and keep what was written. The run then ends failed, not completed: its last step names the stories' keys, so the
  run shows it needs a person.
- **A pull request that appears for a story that is already done or won't do** tells the project lead and the story's assignee,
  once. Nothing is reopened (see "Not here yet" in docs/project-management.md).
- **A story whose pull requests were all closed without merging** and is still open: the lead is told once that the story is
  not finished.
- **A story with a pull request but no one to work it** (To do, no assignee, the author mapped to no one): the lead is told
  once. If the author is mapped to a member the project will not take (no project role, or not on a private project), the lead
  is told once, with the reason.
- Each piece of news is told once. A poll that changes the pull request again does not repeat it, and the flag is forgotten
  when what it said no longer holds. What a story's note, History line and each notice says names the pull
  request as `owner/name#number` (“Sent for review because pull request owner/name#12 is approved on GitHub”): never its
  title or branch, and never link markup.

The project-management module does not know any of this: `project-management-simple` and `project-management-review` are not changed, and a story's own
workflow decides what it accepts. The agent's review (below) moves nothing: only GitHub's own review and merge do.

## Sending a comment

A person with `project-management-member`, `project-management-lead` or `project-management-admin` who may read pull requests (the data class `github`)
starts **Comment on this pull request** (`github-comment`) on a pull request page, writes the comment, reads it once more and
chooses Send to GitHub. Nothing is sent before they do. The run ends “Sent to GitHub”, or “Not sent: kept on the page” when
it did not reach GitHub. **Only a person starts it**: an agent holds `project-management-member` too, and is refused at the start, in
words (`trigger.start_guard`), as is a person who may not read pull requests.

- It is a comment on the pull request's conversation, to the issue-comments address of that repository and no other
  (`POST /repos/<owner>/<name>/issues/<number>/comments`). It is never a review, an approval or a merge, whatever the token
  could do.
- It is signed "-- sent from Nova by <name>" unless the person unticks that, because GitHub shows only the token's owner.
  The comment, signature included, holds 10000 characters at most: the form takes up to 9897 of the person's own (the
  signature takes up to 104), and a longer one is refused with how many to take off, never cut.
- **It is checked as the review's findings are** (`review.comment_problems`, as the answer is given and again at the send):
  no link outside this repository (an address, a link definition, a protocol-relative or mailto target, another
  repository by name), no `@` mention, no line that starts with a slash or a bot's command word and nothing that looks
  like a secret, each refused in words that say what to change. The text is read as GitHub reads it, normalised
  (NFKC) with zero-width and other format characters taken out. A refused comment is neither sent nor kept.
- **Its words are in the track for those who may read the pull request**: the work reads the class `github`, so a member
  who may not read it sees “content needs access to: github” in place of the comment in the run's History and the track.
- It is sent as the person who started the run, with the write token. Nova writes the comment on the pull request's record
  as well: when, who, the words and whether it reached GitHub, so one that did not go is not lost.

When it does not go, the person is told, in two sentences, and the text is kept on the pull request: “Your comment was not
sent to GitHub. <why>. Your words are kept on the pull request's page, under Comments from Nova.” Each reason leads with what
can be done:

| What happened | What the person is told |
|---|---|
| No write variable named in `[connectors.github]` | Nova has no permission to comment on GitHub yet. Ask whoever runs the server to set it up (`write_env`) |
| The variable is not set | Nova has no permission to comment on GitHub yet. Ask whoever runs the server to set that variable |
| 401 | GitHub did not accept Nova's permission. Ask whoever runs the server to check the token: it may have expired |
| 403 | GitHub refused Nova's permission to comment. Ask whoever runs the server to check the token: it needs permission to write pull requests or issues |
| 404 | GitHub has no such pull request, or Nova's token cannot see it |
| 422 | GitHub would not take it. The pull request may be locked |
| GitHub is limiting the token | Start “Comment on this pull request” again in a few minutes |
| The address is blocked, GitHub is down, or the answer was not usable | said in words, with the repository and number, and to try again later |
| The repository is no longer in the settings | Ask a policy owner to add it back |

## On the page: Development and On GitHub

A story's page has a **Development** panel near the top of its side column, as Jira's development panel is: its pull
requests counted by state (“1 open”, “1 merged”), a line with the review and checks of those still open (“Changes
requested, checks passing.”), and a row for each: its number and title (a link to the pull request's page in Nova), its
state, review and checks as lozenges, the repository, and “Open on GitHub ↗”, which opens it on GitHub in a new tab. Two
buttons copy what Nova links by: **Copy branch name** (`comm-17-print-the-version-in-the-help-text`: the key and the title in
lower case, words joined by dashes, cut at a dash to at most 50 characters) and **Copy commit message** (`COMM-17 Print the
version in the help text`). The panel says how Nova links: “Nova links a pull request to this story when its title, branch
or a “Closes COMM-17” line names the key.” A pull request's page has an **On GitHub** panel: its link on GitHub (new tab),
its state, review and checks, the stories it is for, as links with their state, and, once a review's comment was posted
to GitHub, “The review's comment on GitHub ↗”, a link to that comment. That link is built from the configured host, the
repository, the number and the comment's id as GitHub gave it (an integer), never from an address GitHub's answer or the
record carried. A story's **Pull requests** tab lists them in a table; its “On GitHub” column is a link to the pull request on
GitHub (a formatted-text field in a view's table is shown as its reader sees it, links as links, never as raw marks).

Both are drawn for the person looking (`PANELS` in pack.py): a person who may not read pull requests sees no Development
panel, a pull request or story they may not open is not listed, and nothing is written or read from GitHub (the copy
buttons copy only). A link to GitHub is built from the repository and number on the configured host, never from an
address GitHub sent. Under the stand-in, both say so: “GitHub is not connected here, so nothing on this page is read
from GitHub or changes with it.”, and in a demo “GitHub is not connected in this demo: these pull requests are examples,
and their GitHub pages do not exist.”

## The stand-in for a demo

For a demo, `stand_in = true` in `[connectors.github]` makes the connector a stand-in for GitHub, as a model has a stand-in; a
person reads it as “Not sent: GitHub is not connected here.” (the comment is kept on the pull request's page, in Comments from Nova, as a row that did not reach GitHub). The
poll makes no call at all. The connector's `demo_pulls` makes canned pull requests, in GitHub's own shapes, against the demo's
real story keys, one for each way a pull request can stand (draft, review requested, changes requested, approved, merged,
failing checks, closed, and one for a story already finished), and they go through the same `apply_pulls` and
`github-follow` as a real one, each named for its story and carrying GitHub's word for its author (`author_association`).
(A caller names as many stories as it wants pull requests for, in that order: the openteams demo names seven and leaves out
the late one, so that each pull request agrees with its story: a done story's is merged, one in progress has one open or a
draft, one still to do has none. The one exception it keeps on purpose, to show the lead's notice, is a story still To do
whose pull request was closed without merging; the story's own description says so.)
A caller may also name a story for a ninth, `stranger`: a pull request from a login the practice has not mapped and the
repository does not know, which names that story and moves nothing (the lead is told how to link it). A comment "sent" is
kept on the pull request and marked as not really sent, and the page says so. The review agent's comment is also linked
from the On GitHub panel as it is in production ("The review's comment on GitHub"), its comment id the review's own count. Nothing leaves Nova and no token is needed.
The stand-in's held pull requests are in a setting of their own, `github_stand_in`, apart from the poll's `github_sync`: the
poll only reads them and the page's acts and `demo_pulls` only write them, so a click on the page while a poll is following
is never lost. A demo built when they were kept in `github_sync` is moved to the new setting the first time they are read.
Pointing a practice at real GitHub is a configuration step: take `stand_in` out, and set the tokens in the server's
environment.

**Each pull request has a change of its own.** A canned pull request carries a small change made from what it is called (a
function and a test named for its title), so a reviewer reads a change that fits it. The same words always give the same
change (nothing is random and no model is used). One that has no change of its own, such as one kept by an older demo or
opened on the page below without a diff, is shown a change made the same way from its title and branch. Never another
pull request's.

### The GitHub stand-in page

Where `stand_in = true`, a page called **GitHub stand-in** (`/pages/github/stand-in`, a `PAGES` entry of the connector) plays
GitHub for the demo. At its top it says: “GitHub is not connected here. This page plays GitHub for the demo: what you do
here is what GitHub would tell Nova.” It lists the stand-in's pull requests for each repository, newest first, with their
state, review and checks, who opened them and from which branch, which stories their title and branch name, and whether
Nova has them yet (“Not in Nova yet: it comes with the next sync.”). A person who may change project work and read pull
requests (a project lead) can:

| Act | What it does to the stand-in's pull request |
|---|---|
| Open a pull request | Makes a new open one: repository, title, branch (made from the title when empty), the author's GitHub login and, if wanted, a diff to paste (otherwise the stand-in makes a small one from the title and branch). A login the practice has not mapped is a stranger's pull request, which moves nothing |
| Mark ready, Mark draft | Sets the draft flag |
| Request review, Approve, Request changes | Asks a reviewer (as the author, or the login named in **Asked by**), or adds that reviewer's decision (a reviewer is one of the practice's mapped logins, never the author); an approval or a request for changes ends the request. A reviewer who asks for changes and is asked again is asked afresh: a review asked for shows over the earlier decision, as on GitHub |
| Push a commit | Pushes to an open (or draft) pull request, as the author or the login named in **Pushed by**: its head becomes a new sha, its change becomes the diff pasted (or a small one the stand-in makes from the commit message), its checks start again (running) and nothing else changes: the reviews stay as they were, as on GitHub, until the author asks for a review again |
| Set checks | Passing, failing or pending |
| Merge | Merges an open pull request that is not a draft, as the login named in **Merged by** (a field on the button, filled in with the login the practice mapped to the person pressing it, else whoever approved the pull request last, else a mapped login that is not the author's; refused in words when there is none) |
| Close without merging | Closes it |
| Sync now | Runs the sync as the clock would |

An act changes **only the stand-in's own data**: no record is written and nothing is sent. Nova sees it at the next poll (up
to `poll_seconds`) or when someone presses Sync now, through the same `apply_pulls` and `github-follow` as GitHub's own, so a
story moves to In progress when a pull request is opened for it, to In review when a review is asked for, and to Done when
it is merged, by its project's own workflow. Each act goes on the track as `github.stand_in.<act>` by the person who did it,
with the words “On the demo's stand-in for GitHub: nothing went to GitHub”, never as GitHub. The track names each in plain words ("GitHub stand-in: pull request merged", "... pull requests synced"), from the events the connector declares. **Which login it was done as.** The person who pressed the button is the track's actor (the real actor on the stand-in), and an act done as a GitHub login also records that login: opening, Request review and Push a commit are done as the author (or the login named), Approve and Request changes as the reviewer, Merge as "Merged by". The track row reads, besides the repository and number, "Done: merged as hannah-ot (Hannah Roy)" (the person the login is mapped to in `[connectors.github.logins]`, when it is) and "Login: hannah-ot"; the stand-in's page says it under each pull request ("Opened as ethan-b (Ethan Brown)", "Approved as dana-r (Dana Reid)", "Merged as hannah-ot (Hannah Roy)"); and once the sync has made the record, so does its On GitHub panel, from the fields Reviewer's GitHub account, Merged by (GitHub account) and Merged by (the mapped member). A merge on the stand-in carries `merged_by` as GitHub's own payload does. A whole review loop can be acted out this way: review asked, the review agent comments, changes asked (the story goes back to In progress), a commit pushed (a new head, checks running, then Set checks to passing), review asked again (the agent reviews the new head), approved, merged (the story is Done). The open form says which keys a
title or branch may name: a key of the repository's own project (`WEB-12` for a repository whose project is WEB), of a
story, task or bug; an epic's key links the pull request to the epic itself, so it is for a pull request that is for the
whole epic.

The page is **not found (404)** when `stand_in` is not true, and refused (403), in words, to a person who may not change
project work or may not read pull requests. A link to it is drawn only where it is there and for people who may use it: on the
Pull requests list and in a story's Development panel.

**A stand-in says it is one.** An overlay copied from `openteams` keeps `stand_in = true` until a reviewed overlay upgrade
removes it; while it is set the poll reads nothing. On a hub that is not a demo (`Hub.is_demo`: it was not set up with
`init --demo`) the first poll tells the practice's escalation role, once: “GitHub is not connected here: Nova reads nothing from
GitHub and sends no comment while `stand_in = true` is in [connectors.github]. An overlay upgrade that takes it out connects it.” A demo says nothing.

## Review by an agent

A repository may opt in to an agent's review of its pull requests (`review = "comment"` on the repository). When a review is
asked for on one of its pull requests, an agent reads the change and posts what it found as **one comment** on the pull
request. The comment's first line is Nova's signature, "Review by Nova's review agent, not a person.", with its verdict (Looks
fine, Concerns, or Could not review); the agent's findings follow as a quoted block, every line starting `> `, so no line of
them can start a command for a bot that watches the pull request's comments. It only comments. It never approves, requests changes or merges, and GitHub's own review and merge still
move the story.

**When a review is made.** The poll works out, for each pull request of an opted-in repository, whether a review is wanted
(`review_wanted` on the pull request, which starts the run `github-review`). It is wanted when the pull request is open and
not a draft, a review is asked for on it, this version of it (its head commit) has not been reviewed, the agent has not
already reviewed it three times, it is within the limits (`review_max_lines`, `review_max_files`; its size must be known),
and fewer than `review_per_hour` reviews of the repository were started in the last hour. When a review was asked for and
is not coming, the pull request says why in words (`review_skip`): "this version of the change was reviewed already", "the
review agent has reviewed this pull request 3 times already: a person takes it from here", "the change is 2000 lines and the
review agent reads at most 1500: it is for a person to review", the files, the hour's cap ("Nova tries again later") or the size not known yet. A repository that did not opt in, a draft and one with no review asked for say nothing. A
new head commit starts a new review, up to three for a pull request. A review is started when it **becomes** wanted: a later
write to the pull request (its checks, the follow's note, a person's comment, a newer head) never starts a second run while
one is open, and a head that was reviewed is not posted twice.

**Review again.** A project lead may start `github-review` by hand ("Review again") from the pull request's page, but only
while a review is wanted: the run ends when it no longer is (also when the agent claimed the work and handed it up to
people, since a claim given back is no beginning; a person who has taken it up is left to finish), and there is never more
than one open for a pull request. After a
review that could not be posted was dealt with (below) the pull request no longer wants one for that head: a new head, or a
review asked for again on one, is reviewed as any other.

**Who reviews, and what it is shown.** An agent that holds the role `github-reviewer` and the skill `github-review` (a skill
that says how to review: mistakes, risks, missing tests, specific to the file, what it could not judge, "partial review" when
it saw only part, and never to repeat anything that looks like a credential). It is given, by the provider `github-pr`, the
pull request read now from GitHub with the read token: its title, branch and base, state, checks, the description cut at 6000
characters, and the changed files, each with its patch, all of it at most 24000 characters, framed as words from outside.
It is shown **nothing of Nova's own**: no story, no title of a story, nobody's name, since what it writes may be public. It
may be told it was shown only part of the change, and then must say so. The connector's role reads pull requests and
writes nothing in Nova. **The review agent must be a web agent**: an agent the overlay lists in `[internet] agents` (the openteams
overlay's `pr-reviewer` is one), because among agents only one with internet access does outside work: an agent that is not
is refused the step and the role, and an overlay that gives it the role is not loaded. It needs no internet switch for this
(`NOVA_ALLOW_INTERNET`), as the step names no internet tool.

**What it reads is a stranger's text**, so the review is outside work (docs/customizing.md, "Internet access"; the connector
lists the provider as `OUTSIDE`): the agent writes no record, sends nothing and starts nothing. Its answer is one step's
output, a verdict and its findings. **The read is the connector's, under the workflow**: the provider `github-pr` is reviewed
module code that calls GitHub as the workflow's own automation actor, so the track's `outside.called` names the workflow and
never the agent; the agent has no client, no token and no tool, only the text the provider frames.

**How its findings are posted.** The one thing that happens without a person reading the findings first is the connector's one
`unread` automation, `github.post-review` (listed by the connector in `UNREAD`, and listed to the owners who approve the workflow, on the
module's page and in `nova module review` before they sign, and again at install and upgrade). It takes the findings and the verdict and nothing else, and posts them to the issue-comments
address of that one pull request with the review token (`review_env`, a variable of its own), as one comment.

**The findings are checked twice**, once as the agent hands them in and once by the action that posts them, which also
knows what the pull request is. They must be at most 4000 characters, with no picture, no raw HTML, no `@` after any
character that is not a letter or digit (GitHub calls the person), no line that starts with `/` or a bot's command word (the
quoting is the defence; this is a second net), and links only to that repository's own pages on GitHub: the address is
parsed, its host must be the configured one, its path under the repository, with no `..`, no encoded dot or slash, no bare
host name and no other repository's pull request or commit by name. A reference-style link's definition (`[1]: ...`, which
GitHub honours inside a quote too) is held to the same, so a protocol-relative (`//host`) or `mailto:` target is refused.
The text is read as GitHub reads it: normalised (NFKC, so a fullwidth `＠` is a mention) and with zero-width and other
format characters taken out (so a token split by one is still a token). They must have nothing that looks like a secret (a token prefix such as `ghp_`, a
private key, a long run of hex or base64), and with the value of none of the variables the settings name. When the agent
was shown only part of the change, they must say "partial review". A refusal says why, in words, without repeating what was
found.

**A stale head is not posted.** The head commit the agent was shown is kept for the run (the first one it was shown, by the
module's own code, never from the model). Before it posts, the action reads the pull request again. If it is no longer open,
its head is not that one (even if it was pushed away and put back), that head was reviewed already, or no head was read, nothing
is posted, and the run says so. The pull request is then asked about again at
the next poll, if it still needs a review.

**What is recorded.** After the post, the run notes on the pull request that a review was made: the version it reviewed, the
count of reviews and the address of its comment, and that no review is wanted for that version now. **The findings are written
into no record**: they are in the run's History and on GitHub only.

**When the post fails.** If there is no review token set, GitHub refuses (401, 403, 404, 422), it is limiting the token or it
cannot be reached, the automation fails to a state for a person only: a task for a project lead ("Send the review's findings,
or drop them") that says its History tells why, and shows the findings. The lead chooses "Send to GitHub", which posts them as
the lead's own comment (the person's way, with the write token, signed with their name, the findings quoted), or "Drop
them". Either way the pull request stops wanting a review for that head and the head is marked handled, so nothing starts it
again and the hour's count stays true. No workflow takes that task for them. The same happens if the member who did the review is no longer active: nothing is posted in their name.

**When a person answers instead.** If the review agent passes the review up and a person answers the task themselves, their
review is theirs: it is posted as their own comment the way a person's comment is (the write token, signed "-- sent from Nova
by <name>", not quoted), never under the review agent's signature, and the pull request's comments say it was sent by them.
The agent's signature and its row ("Review agent") are only for what the agent wrote; the same holds when the lead sends on a
review that could not be posted (the person's is sent as the person's, not as "Findings of Nova's review agent"). The same
check of the head applies (the head the agent read, else the pull request's live head).

**In the demo** (no GitHub connected) the agent writes findings from the file names alone ("Demo review, written without a
model", and "partial review" when the change was cut); the post sends nothing, and History and the pull request's page say
"Demo: the review was kept in Nova and not posted." The demo is the one place the review's words are kept in a record: the
comment is kept in the pull request's Comments from Nova **exactly as it would have been posted** (the agent's signature, the
verdict, the quoted findings), in the same place and form as a person's demo comment, with “Not sent: GitHub is not connected
here.”, so a person can read it. A person's review is kept the same way under their name. The code that keeps it does so only
while `stand_in` is true: with real GitHub no text is kept, and the agent's row says "Review agent" and "(not kept: it is on
GitHub)", with the posted comment linked on the page.

## Not here yet

An approval, a request for changes or a merge from Nova (the connector never makes one; a GitHub App with narrower rights is
the better follow-up than a token, since a fine-grained token cannot be limited to comments), a review that is not a comment, a
webhook in place of polling and reopening a story a late pull request was opened for.
