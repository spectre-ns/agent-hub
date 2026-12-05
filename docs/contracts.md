# Contracts: contract workflows, SBIR proposals among them

The contracts module (`modules/contracts`) holds the workflows a practice runs to win and carry out contracts. SBIR
proposals are the first of them: the module checks the US government's open SBIR and STTR solicitations once a month, has an
analyst agent measure each new topic against what the company has already done, and walks the topics a person picks
through proposal, review and submission to the agency's answer. It builds on the wiki (`requires = ["wiki>=14"]`) and
assumes no kind of practice: which agencies, programs and words, who leads and which wiki pages are the company's
evidence are the practice's own settings. It needs core 1.18 (owners): the keyless public outside client it reads SBIR.gov with, the `record.comment` action, and the core's `Page`, which the batch and each proposal are kinds of.

## What it holds

| What | Is |
|---|---|
| Contract batch (`ContractBatch`, key `CB` until the practice says its own), a kind of page, owned by a wiki space or wiki page | "Contract topics: December 2026" (the practice's name for its contracts, then the month): one month's new topics (a table, one row a topic), who leads the review, the page itself (the kept review, ending with the table where the topics are assigned) and how the month ended. It sits under the practice's contracts space page. Collecting topics, Waiting for the export, Being reviewed, Being redrafted, Assigning topics, Closed |
| Contract proposal (`ContractProposal`, key `CP` until the practice says its own), a kind of page | The proposal for one topic, a page under its batch: its SME, the application (its own body), its manager, when it was submitted and the agency's answer. Drafting, Being redrafted, SME review, Management review, Submitted, then Selected for award, Not selected or Withdrawn |
| `contracts-monthly` | The clock opens the month's batch on the first (a lead may also start it by hand, from Start work; a second batch in a month is refused, in words) |
| `contracts-batch` | Collecting, the analyst's review, the lead keeping it, the lead assigning the topics on the batch's page and accepting the batch (a proposal for each assigned topic) or rejecting it |
| `contracts-proposal` | The analyst's application draft, the SME keeping it on the proposal's page, SME review, management review (send back with a note that becomes a comment on the proposal, or submit), the agency's answer, withdrawal |
| `contracts-lead`, `contracts-manager`, `contracts-sme` | The people's roles (Contracts lead, Contracts manager, Subject-matter expert). They read and write the class `contracts`; give them to people only |
| `contracts-analyst`, `contracts-review`, `contracts-application` | The agent's role and skills. The role reads the wiki and nothing of a batch or a proposal |

## What the practice calls them: the ID and the words

The module's types are general, so a practice that follows SBIR solicitations (or any other) chooses its own record keys and words in
its overlay, without replacing the types (`[types.<TypeId>]`, [overlays.md](overlays.md#a-practices-words-for-a-modules-type-typestypeid)):

```toml
[types.ContractBatch]
key = "SBIRB"                    # SBIRB-1, SBIRB-2...
label = "SBIR batch"
plural = "SBIR batches"

[types.ContractProposal]
key = "SBIR"                     # SBIR-1, SBIR-2...
label = "SBIR proposal"
plural = "SBIR proposals"

[practice.contracts]
name = "SBIR"                    # "SBIR topics: December 2026"; the space made when none exists is "SBIR opportunities"
```

Without them the keys are `CB-1` and `CP-1`, the labels "Contract batch" and "Contract proposal", the batch is titled "Contract topics:
December 2026" and the space made is "Contract opportunities". A key is set before the first record is made: once records hold a key the type
keeps it (the core says which to write). The overlay `overlays/openteams` says the SBIR words above, so its demo shows SBIR-1 and SBIRB-1. SBIR.gov
is one source the module reads (the keyless public API, or an export a person attaches); the module's roles, workflows and skills say
"contract", "topic" and "solicitation", and the SBIR and STTR programs are the practice's `programs` setting.

## Where the topics come from

Once a minute the module's clock work (`contracts.collect`, outside any database transaction) takes the oldest batch that is
waiting and asks SBIR.gov's public API (`/solicitations?open=1`, no key, no sign-in) for one page for one agency, and
keeps what it read until every agency in `[practice.contracts] agencies` is done. Only the solicitations of the programs the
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
`[[WIKI-11]]`; the table and the proposals, which show no links, read it as "WIKI-11 (the page's title)", and the kept review
keeps the real links.

In a demo (`stand_in = true`) no call is made: the module makes invented solicitations and topics whose numbers start
`DEMO`, through the same code the real collection uses. The stand-in's feed is ten topics: this month's eight, and two from the
month before that the demo's earlier batch already holds, so the demo's current batch shows 8 new topics and 2 left out. That
earlier batch (period one month back, Closed, "Rejected: No topic picked") is made the way a real one is: the lead starts the
monthly workflow, the collection writes its topics, and the module's model-free analyst drafts a review the lead drops before
rejecting the batch. The hosted analyst never runs on it.

## Where the pages sit

The batch and each proposal are kinds of the core's `Page`: they sit in the wiki's tree beside wiki pages, link to them by title
(`[[Capability statement]]`), and are laid out as a page, but keep their own class (`contracts`), key, statuses and workflow. They
are kinds of `Page`, not of `WikiPage`, because a type under another keeps its parent's class, states and workflow, and these keep
their own; the wiki's owners are said on them instead (`owner = ["WikiSpace", "WikiPage"]` on a batch, `owner = "ContractBatch"` on a
proposal). The practice's space is a wiki space named by `[practice.contracts] space` (its name or key; "<name> opportunities" when none
is named; a wiki page of that title or key is used as it is, for a practice that has one). The monthly check finds it or, when it is not
there, makes it as a wiki space with one line saying the month's contract batches sit in it for the contracts roles. Each batch is made in it
(owned by the space, at the top of its tree), titled "SBIR topics: December 2026" (the `name` setting, here "SBIR"), and each proposal is made under the batch it was
picked from (owned by it). Everyone who reads the wiki sees the space; only someone who may read the class `contracts` (the lead,
managers and SMEs) sees the batches and proposals in it, in the tree, in a search, in a title link or by key. The company's own pages
(the capability statement and past performance) are wiki pages in the space too, and the analyst reads those as the wiki's agent.

## Assigning the topics on the batch's page

The batch's own page is where topics are assigned. When the lead keeps the review, it becomes the page's body (marked as made of an agent's words
from outside), and its last part, headed "Assign the topics", has one line of instruction ("Put an @person in Assignee for each topic to
pursue, then accept the batch.") and a table with a row for each topic of the batch:

| Topic | Title | Agency | Closes | Fit | Recommended | Assignee |
|---|---|---|---|---|---|---|
| DEMO-C01-01 | Open-source workflow tools for reproducible scientific computing | Department of Energy | 2027-01-15 | strong | yes | |

Fit and Recommended are the analyst's; Assignee is empty. The analyst's reasons come earlier on the page ("Why, topic by topic"). Dropping
the review writes the "Assign the topics" part alone, with Fit and Recommended empty, so the lead can still assign. The collected topics
the batch also holds as a record are not shown a second time once the page has its table. The lead
types `@ethan` in a row's Assignee cell in the page's editor (`@` offers the members, as anywhere in the wiki); a mention in a
page's body is a real one, so Ethan gets a "You were mentioned" notice when the editor saves. The batch's state is **Assigning
topics**, its work "Assign the topics on this page, then accept the batch", and the edge **Accept the batch**
(`contracts.accept-batch`) reads the batch's own body as it stands then (what is still being typed is saved first), parses the table and, for each
row whose Topic is one of the batch's topics and whose Assignee holds an `@id`, makes one proposal: the topic from the batch's row,
its fit and reason from the review, the member as its SME, the batch as its parent and owner. The proposal's own workflow starts as for any
proposal. The batch then closes, and a closed batch is sealed: its page, and any editing session open on it, ends.

Accepting is refused, in words naming the row, when no topic is assigned, an assignee is not an active member who holds `contracts-sme` (a
mention of nobody included), a row names a topic that is not in the batch (a row with no assignee is ignored), or a topic is assigned
twice (two rows, or two people in a cell). After the proposals open, their keys are written back into the table as a "Proposal" column
(`[[SBIR-1|SBIR-1]]`, shown by its key), so the page links to every proposal and each proposal links to its batch. The batch keeps its lead, title, place and mark
otherwise, and the write is one more version in its History.

## The agent only drafts

A solicitation's words were written by strangers. The analyst reads them only through the module's providers
(`contracts-batch`, `contracts-topic`, `contracts-pages`, listed in the literal `OUTSIDE` of `pack.py`), framed as untrusted, and has no
grant on a batch or a proposal. A proposal's analyst is given the batch's kept review through `contracts-pages`: the provider reads the batch's
own body as the hub and frames it as words from outside; the company's own pages it still reads as the agent (published wiki pages only). Each of its steps is a low-risk plain skill task whose state has one way out, to a state
that is none of the record's statuses, whose work is a person's alone and shows the draft. Only that decision and the
edges out of it write anything:

- **The review.** The lead reads it and keeps it ("Keep it": it is written as the batch's own body, with the topics table, marked as made of
  an agent's words from outside; each topic's fit and reason are filled in on the batch), asks for another draft once (the analyst is shown only what to change, not the first draft), or drops it
  (the table alone is written). Keeping is refused once the body is kept.
- **The application.** The SME reads it and keeps it ("Keep it": it is written as the proposal's own body, marked the same way), asks for another draft once,
  or drops it for an outline to write in. The SME then edits the page live, with others, while it is in SME review.

A hard rule (`GUARDS`) holds each draft: every topic assessed once and no other, only addresses the solicitations gave, only the
company's pages it was shown cited as `[[KEY]]`, no picture or HTML. The company's evidence is the published wiki pages named in
`company_pages`; one that is missing or not published is said so to the analyst and never guessed at.

## From a proposal to the answer

The SME improves the application and sends it to management, naming the manager in the move's dialog. The manager submits it
(saying when, and the agency's confirmation) or sends it back to the SME with a note, which is added as a comment on the proposal
(by the manager, one for each time it is sent back, so a second cycle keeps the first note) and which the SME's next work points to;
the SME records the agency's answer, selected for award or not selected (the statuses keep the ids `accepted` and `rejected`; the
words are the agencies' own, as a portal's "accepted" means a proposal was received). The contracts lead and each manager are sent a notice with the answer.
A proposal may be withdrawn, with a reason, from the SME's decision on a
draft, SME review, management review or while it is submitted, and the contracts lead is told which proposal and why (the lead
`[practice.contracts] lead` names, else each person holding `contracts-lead`; a person only, never an agent). The SME's review is due ten days, and management's three days, before the topic closes.

## Setting it up

```toml
[practice.contracts]
name = "SBIR"                                      # what the practice calls its contracts; "Contract" when none
stand_in = false                                   # true in a demo
api = "https://api.www.sbir.gov/public/api"
agencies = ["DOE", "NSF", "NASA"]
programs = ["SBIR", "STTR"]
keywords = ["open-source", "python", "machine learning"]
max_topics = 30
lead = "priya"                                     # holds contracts-lead
space = "SBIR opportunities"                       # a wiki space (name or key); each month's batch goes in it; made when it is not there
company_pages = ["Capability statement", "Past performance: Open-source data platform"]
```

The overlay `overlays/openteams` runs it: the analyst `contracts-analyst` is on Anthropic's Opus (`NOVA_ALLOW_EXTERNAL_MODELS=1`, with the
key in the server's environment) and is one of its `[internet] agents`, because an agent whose role reads an outside provider's words must be a web agent (`web_access.plain_role_problems`). It is limited with `[internet.only]` to `fetch` (the smallest grant that table allows): it can open a page by its address but has no search, so it cannot search with words from the company's pages; its demo makes the space page, the capability and past-performance pages under it
(invented clients) and two batches under the space: last month's, closed (SBIRB-1), and this month's, collected from the stand-in with eight topics kept and two left out as already seen (SBIRB-2).

Version 2 has no upgrade from version 1 (a batch's review page and a proposal's application page were wiki pages of their own): version 1 has run on demonstration data only, so rebuild a demo under a new database name.

Version 7 renames the types (`SbirBatch` is `ContractBatch`, `SbirProposal` is `ContractProposal`) and makes the keys, labels and roles general.
Version 8 carries the stored records of 6 over: the module says `replaces_types = { ContractBatch = "SbirBatch", ContractProposal = "SbirProposal" }` in its
`[module]`, and an upgrade turns each record of the old types into the new ones in place (same id, key, links, versions and track, sealed records too; see
"A module renames one of its types" in docs/overlays.md). A hub whose records are keyed SBIRB-1 and SBIR-1 keeps those keys when its overlay says them
(`[types.ContractBatch] key = "SBIRB"`, `[types.ContractProposal] key = "SBIR"`). The version's workflows, skills and views are proposed as any module change is;
until a second policy owner approves them, the old workflow versions, which name the old types, run for the work under way.
