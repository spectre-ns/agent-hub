# SBIR opportunities: a monthly review of new topics, and the proposals picked from it

The sbir module (`modules/sbir`) checks the US government's open SBIR and STTR solicitations once a month, has an
analyst agent measure each new topic against what the company has already done, and walks the topics a person picks
through proposal, review and submission to the agency's answer. It builds on the wiki (`requires = ["wiki"]`) and
assumes no kind of practice: which agencies, programs and words, who leads and which wiki pages are the company's
evidence are the practice's own settings. It needs core 1.15, for the keyless public outside client it reads SBIR.gov with and the `record.comment` action.

## What it holds

| What | Is |
|---|---|
| SBIR batch (`SbirBatch`, key `SBIRB`) | One month's new topics (a table, one row a topic), who leads the review, the review's wiki page and how the month ended. Collecting topics (Pending), Waiting for the export (To load), Being reviewed (Drafting), Being redrafted, Assigning topics (Under review), Closed |
| SBIR proposal (`SbirProposal`, key `SBIR`) | The proposal for one topic: its SME, its application page, its manager, when it was submitted and the agency's answer. Open, Being redrafted, SME review, Management review, Submitted, then Selected for award, Not selected or Withdrawn |
| `sbir-monthly` | The clock opens the month's batch on the first (a lead may also start it by hand, from Start work; a second batch in a month is refused, in words) |
| `sbir-batch` | Collecting, the analyst's review, the lead keeping it, the lead assigning the topics on the review page and accepting the batch (a proposal for each assigned topic) or rejecting it |
| `sbir-proposal` | The analyst's application draft, the SME keeping it, SME review, management review (send back with a note that becomes a comment on the proposal, or submit), the agency's answer, withdrawal |
| `sbir-lead`, `sbir-manager`, `sbir-sme` | The people's roles. They read and write the class `sbir`; give them to people only |
| `sbir-analyst`, `sbir-review`, `sbir-application` | The agent's role and skills. The role reads the wiki and nothing of a batch or a proposal |

## Where the topics come from

Once a minute the module's clock work (`sbir.collect`, outside any database transaction) takes the oldest batch that is
waiting and asks SBIR.gov's public API (`/solicitations?open=1`, no key, no sign-in) for one page for one agency, and
keeps what it read until every agency in `[practice.sbir] agencies` is done. Only the solicitations of the programs the
practice follows are kept, and of those only the topics that name one of its `keywords` (when it lists any); a topic an
earlier batch already holds (same solicitation number and topic number) is left out, and a batch holds at most
`max_topics`. A page that is too large is asked for again half the size.

When SBIR.gov does not answer (it has refused automated reads), a failed read (or a reply of an unexpected shape) is counted on the
batch, waited out (5 minutes, then 30) and tried again, and never raised; a rate limit's own time is waited for and is no failure. After three in a row, or when three days pass with nothing read (the batch is then given a true error, so a page that comes in late writes nothing on it), the batch says why in words and the lead
is asked to attach the month's export (JSON in the API's shape, or a CSV with a header row naming `topic_number` and, for
each topic, `topic_title`, `topic_description`, `sbir_topic_link`, `solicitation_number`, `solicitation_title`, `agency`,
`branch`, `program`, `phase` and `close_date`) to the batch and choose Load the export. An export is kept to the same
agencies, programs and words. Anything else is refused in words, and nothing is written.

Each batch says what it was narrowed by, in a read-only line written when its topics are read (by the clock, the stand-in or the
export loader): "Agencies: DOE, NSF, NASA · Programs: SBIR, STTR · Keywords: open-source, python, …" (a list left empty reads "all",
or "any" for words). Beside it are the topics found and those "left out (already in an earlier batch, or over the limit)". The topics
table (the record of what was collected: nothing is ticked or picked in it) reads topic, title, fit and why first, then the agency's details. The analyst's reasons cite a company page as
`[[WIKI-11]]`; the table and the proposals, which show no links, read it as "WIKI-11 (the page's title)", and the kept review page
keeps the real links.

In a demo (`stand_in = true`) no call is made: the module makes invented solicitations and topics whose numbers start
`DEMO`, through the same code the real collection uses. The stand-in's feed is ten topics: this month's eight, and two from the
month before that the demo's earlier batch already holds, so the demo's current batch shows 8 new topics and 2 left out. That
earlier batch (period one month back, Closed, "Rejected: No topic picked") is made the way a real one is: the lead starts the
monthly workflow, the collection writes its topics, and the module's model-free analyst drafts a review the lead drops before
rejecting the batch. The hosted analyst never runs on it.

## Assigning the topics on the review page

The month's review page is where topics are assigned, not the batch's record. When the lead keeps the review, the page it
becomes has a section "Assign the topics" with one line of instruction ("Put an @person in Assignee for each topic to pursue,
then accept the batch.") and a table with a row for each topic of the batch:

| Topic | Title | Agency | Closes | Fit | Recommended | Assignee |
|---|---|---|---|---|---|---|
| DEMO-C01-01 | Open-source workflow tools for reproducible scientific computing | Department of Energy | 2027-01-15 | strong | yes | |

Fit and Recommended are the analyst's; Assignee is empty. The analyst's reasons follow the table ("Why, topic by topic"). The
lead types `@ethan` in a row's Assignee cell in the wiki editor (`@` offers the members, as anywhere in the wiki); a mention in a
page's body is a real one, so Ethan gets a "You were mentioned" notice when the editor saves. The batch's state is **Assigning
topics**, its work "Assign the topics on the review page, then accept the batch", and the edge **Accept the batch**
(`sbir.accept-batch`) reads the page as it stands then (what is still being typed is saved first), parses the table and, for each
row whose Topic is one of the batch's topics and whose Assignee holds an `@id`, makes one proposal: the topic from the batch's row,
its fit and reason from the review, the member as its SME, the batch as its parent. The proposal's own workflow starts as for any
proposal, and its application is filed under the review page. The batch then closes.

Accepting is refused, in words, when no topic is assigned, an assignee is not an active member who holds `sbir-sme`, a row names
a topic that is not in the batch (a row with no assignee is ignored), or a topic is assigned twice (two rows, or two people in a
cell). A batch whose review was dropped has no page to assign on: it is rejected. After the proposals open, their keys are
written back into the table as a "Proposal" column (`[[SBIR-1]]`), so the page links to every proposal and each proposal links
to its batch. The page stays as it was otherwise (its owner, its status, its mark as made of an agent's words), and the write is
one more version in its History.

## The agent only drafts

A solicitation's words were written by strangers. The analyst reads them only through the module's providers
(`sbir-batch`, `sbir-topic`, `sbir-pages`, listed in the literal `OUTSIDE` of `pack.py`), framed as untrusted, and has no
grant on a batch or a proposal. Each of its steps is a low-risk plain skill task whose state has one way out, to a state
that is none of the record's statuses, whose work is a person's alone and shows the draft. Only that decision and the
edges out of it write anything:

- **The review.** The lead reads it and keeps it (a draft wiki page "SBIR review: December 2026" they own, marked as made of
  an agent's words from outside; each topic's fit and reason are filled in on the batch), asks for another draft once (the analyst is shown only what to change, not the first draft), or drops it.
- **The application.** The SME reads it and keeps it (a draft page they own, under the review page), asks for another draft once,
  or drops it for an outline to write in.

A hard rule (`GUARDS`) holds each draft: every topic assessed once and no other, only addresses the solicitations gave, only the
company's pages it was shown cited as `[[KEY]]`, no picture or HTML. The company's evidence is the published wiki pages named in
`company_pages`; one that is missing or not published is said so to the analyst and never guessed at.

## From a proposal to the answer

The SME improves the application and sends it to management, naming the manager in the move's dialog. The manager submits it
(saying when, and the agency's confirmation) or sends it back to the SME with a note, which is added as a comment on the proposal
(by the manager, one for each time it is sent back, so a second cycle keeps the first note) and which the SME's next work points to;
the SME records the agency's answer, selected for award or not selected (the statuses keep the ids `accepted` and `rejected`; the
words are the agencies' own, as a portal's "accepted" means a proposal was received). The SBIR lead and each manager are told the answer on the board.
A proposal may be withdrawn, with a reason, from the SME's decision on a
draft, SME review, management review or while it is submitted, and the SBIR lead is told which proposal and why (the lead
`[practice.sbir] lead` names, else each person holding `sbir-lead`; a person only, never an agent). The SME's review is due ten days, and management's three days, before the topic closes.

## Setting it up

```toml
[practice.sbir]
stand_in = false                                   # true in a demo
api = "https://api.www.sbir.gov/public/api"
agencies = ["DOE", "NSF", "NASA"]
programs = ["SBIR", "STTR"]
keywords = ["open-source", "python", "machine learning"]
max_topics = 30
lead = "priya"                                     # holds sbir-lead
parent_page = "SBIR opportunities"                 # a wiki page (title or key); review pages go under it
company_pages = ["Capability statement", "Past performance: Open-source data platform"]
```

The overlay `overlays/openteams` runs it: the analyst `sbir-analyst` is on Anthropic's Opus (`NOVA_ALLOW_EXTERNAL_MODELS=1`, with the
key in the server's environment) and is one of its `[internet] agents`, because an agent whose role reads an outside provider's words must be a web agent (`web_access.plain_role_problems`). It is limited with `[internet.only]` to `fetch` (the smallest grant that table allows): it can open a page by its address but has no search, so it cannot search with words from the company's pages; its demo makes the capability and past-performance pages
(sample text, invented clients) and a batch collected from the stand-in.
