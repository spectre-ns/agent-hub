# Getting started

This takes a fresh clone to a running demo practice with agents working in it. It needs Python 3.12 or later, Docker for
the database (or a MongoDB 7 replica set of your own), and [Ollama](https://ollama.com) with `qwen3.5:4b` pulled for
the agents to answer with (`ollama pull qwen3.5:4b`; step 3 says how to do without). It sees pictures too: the
accounting office's documents agent reads photos of slips with it, and sorts scanned PDFs of many slips with
`glm-ocr` (`ollama pull glm-ocr`) reading the pages.

## 1. Get the code

```sh
git clone https://github.com/spectre-ns/nova.git
cd nova
python3 -m venv .venv
. .venv/bin/activate
pip install -e .            # Nova is the standard library, pymongo and pypdf
```

That puts the `nova` command on your path. `python -m nova.cli` is the same command.

## 2. Start MongoDB

Nova keeps everything in MongoDB, and writes in transactions, so the server must be a replica set. One node will
do:

```sh
docker run -d --name nova-mongo -p 127.0.0.1:27017:27017 mongo:7.0 --replSet rs0 --bind_ip_all
docker exec nova-mongo mongosh --quiet --eval \
  'rs.initiate({_id: "rs0", members: [{_id: 0, host: "localhost:27017"}]})'
```

If the second command says the connection was refused, the server is still starting: run it again.

Nova looks for `mongodb://127.0.0.1:27017/?replicaSet=rs0&directConnection=true` by default. To use another
server, set `NOVA_DATABASE` to its URI. The database is named `nova` unless the URI names one or
`NOVA_DATABASE_NAME` does.

## 3. Set up the demo practice

```sh
nova init --pack harbourview --demo   # Harbourview Family Medicine, a fictional clinic, with demo patients and open work
nova agents run --once      # the agents take what is theirs in the inbox, then stop
nova verify                 # check the track: its hash chain, seals and signatures
```

`init` prints what it set up (13 members, 9 workflows). Each agent is given Nova's default model, a local model
through Ollama (`ollama/qwen3.5:4b`), written into its profile. If Ollama is not running, the agents pass their
work to people, saying the model could not be reached. To try the demo with no model at all, set
`NOVA_DEFAULT_MODEL=standin` before `init`: the agents then answer with **stand-ins**, fixed, deterministic
answers that ship with the pack. `verify` should end with "chain, seals and signatures intact".

Nova also writes a `state/` directory beside you. It holds the key that signs the track (`state/.secret`) and
the track's anchors. It is gitignored; do not commit it.

## 4. Open it

```sh
nova serve --dev --agents   # http://127.0.0.1:8200/
```

`--dev` lets you sign in as any member without a passphrase, and only listens on this machine. Signing still asks for
the signer's passphrase, as it does in use: someone who has set none (under Your passphrase) leaves it empty (the box says it is optional in dev mode), and
someone who has set one gives it (then it is required, starred). `--agents` runs the
agents in the same process, so they take new work as it appears.

To sign as the demo's people the way a Nova install in use does (for a walkthrough or a recording), give them all one
passphrase first. A member admin or policy owner sets it on the computer Nova runs on; it is read from
`NOVA_PASSPHRASE`, or from stdin, never from the command's arguments:

```sh
read -rs NOVA_PASSPHRASE && export NOVA_PASSPHRASE   # at least 12 characters, a few words
nova member set-passphrase --every-person --as rana          # or name the people: ... set-passphrase jo sam --as rana
```

It is stored as any passphrase is (a salted scrypt hash), and the track says it was set, by whom, for each person,
never what it is. Only a demo install takes it: one `init` set up without `--demo` refuses it, and there each person sets
their own (below). No page or API call sets one.

Sign in as:

- **Dr. Amara Okafor**, to edit and sign the note the scribe agent drafted;
- **Jo** (front desk), to see what someone without clinical access sees;
- **Rana** (practice manager), to change settings and propose a workflow change;
- **Sam**, to submit the claim the billing agent coded.

Things to try:

1. Open your inbox and take a piece of work. The work is done on its record's page, where History shows every step
   so far and who did it, person or agent.
2. Open **Workflows** and pick one. Its page says, in words and as a diagram, how the work moves.
3. As Rana, open **Edit workflow**, change something and save. Saving is a proposal. Sign in as Dr. Amara to see
   the diff and approve it: a change takes two policy owners.
4. Open **Team** and pick an agent. It has a sponsor, roles, skills, a risk limit and a kill switch.
5. Open **Track**. Every event names the event that caused it.

## 5. Try another practice

The same core runs other kinds of practice. Each Nova install has its own database and its own state directory, so give a
second one both:

```sh
# a clinic with document control, quality, a wiki and stock (an overlay, in overlays/: see the customization guide)
NOVA_DATABASE_NAME=harbourview nova --state state-harbourview init --pack harbourview --demo

# an accounting office: personal tax, bookkeeping, corporate year-end, GST/HST, payroll, and compilation, review and
# audit engagements
NOVA_DATABASE_NAME=accounting nova --state state-accounting init --pack accounting-office --demo

# a medical device maker's quality system (ISO 13485, 21 CFR 820); ironbound is the same with the company wiki
NOVA_DATABASE_NAME=devices nova --state state-devices init --pack medical-device --demo

# an organisation whose work is projects: openteams is the project-management pack with the projects, wiki, document
# control and relationships modules, the wiki-to-epic, wiki research and GitHub modules, three projects (one private) with
# their sprints, and its agents
NOVA_DATABASE_NAME=projects nova --state state-projects init --pack openteams --demo
```

At the device maker, an agent reads each complaint as it comes in (what happened, whether anyone was hurt, whether it
may have to be reported) and drafts the adverse event reports a person decided to make, each due as its regulator's
rule says. People make every decision the regulations put on a person, each signed: whether a complaint is reportable,
each design review, the acceptance of residual risk, a lot's release, a recall. Nova sends nothing to a regulator.
[medical-device.md](medical-device.md) maps each clause to what does it.

In the accounting office, a client's T1 is worked out line by line in code (the pack's `t1_calculate`, with the year's
rates as records): from the slips read, their bank statements' lines as the bookkeeping agent placed them, and the
answers to the questions about their year on the portal. A statement is read line by line in code, from the bank's
export (CSV or OFX) or its PDF, words printed or scanned, and kept only when its lines add up to its balances to the
cent; a PDF that does not is asked for again as the bank exports it. A receipt the client sends (a store's or a
supplier's) is read by the documents agent and matched in code to the statement line that paid it (its total to the
cent, within a week, on the same card), so it counts once, on that line; one no statement has is placed by the
bookkeeping agent from what was read of it, never as money in and only on the client's own schedules. Each line on the
return's page says how it was worked out and links the slip it came from; the agent writes the summary for the reviewer,
never a figure. A return the calculation does not cover (another province, a property sold, foreign income) says what it
left out and goes to a person. The CSV and PDF on the return are for keying into certified tax software: Nova files
nothing.

A client the firm keeps books for has them in Nova: a chart of accounts copied from the firm's standard one when
their bookkeeping engagement is signed, and journal entries in their own series, posted final (a wrong one is
reversed, never changed). A statement's lines, once placed, are the month's entries. Each month is closed on the first
of the next: its statements gathered (the client asked on the portal for one still to come), its entries posted, each
bank account and card reconciled in code and signed by the bookkeeper at a difference of nothing, and the month
reviewed against the one before and closed, signed, by a manager who did not prepare it. Nothing dated in a closed
month is written until a signed reopen. In the demo, Harbourview Bakery sent its bank's export each month of last year,
and every month is closed: December after a deck oven its shareholder paid for was entered by hand.

A client whose books are kept in their own software (the bookkeeping engagement says QuickBooks Online, Xero or Sage
50) has no chart copied and no month closed here: their files come in instead, as a books import. Export their chart
of accounts, a trial balance or the Journal report as CSV and attach it. Code reads which program and report it is,
matches each of their accounts to the client's chart, and works out the entries: one for each transaction of a
journal, and for a trial balance one entry, on its day, of the difference between it and the books. The bookkeeping
agent says where each new account goes (its group, and a corporation's GIFI code, kept in its kind's range); a
bookkeeper checks the map and signs, and then all of it is written or none of it. The same file again writes nothing
new. A books export goes the other way: the firm's own entries for a period as a file QuickBooks or Xero imports, by
their names and numbers for the accounts. In the demo, Chen Design's chart and the trial balances of its last two
year-ends are in, and July's journal waits for Colleen to confirm.

From the books, code works out the reports; an agent words what is read beside them, never a figure. A month closed
starts the client's management report when their bookkeeping engagement says they have one (the month against the
one before, the year before and the budget, with the agent's commentary on what moved), and, for a client the firm
does GST/HST for, the return of each filing period it ends: lines 101, 105, 108 and 109 from the entries' sales-tax
codes, signed ready by a manager and filed in certified software, with the CRA's confirmation number kept. The
fiscal year's last month opens the year-end: a trial balance with the year before beside it, and each asset in the
fixed-asset register amortized in an adjusting entry a manager approves (accruals are entered by hand). Made final
and signed, it gives the financial statements under ASPE, or a special-purpose basis (the balance sheet, income
statement, retained earnings and cash flows in code, the notes worded by the agent), signed by a partner and approved
by the client on the portal; and, for a corporation, the T2's figures for keying into certified software: GIFI
Schedules 100 and 125, Schedule 1 and Schedule 8. In the demo, the bakery's first three GST/HST quarters are filed and
its year's trial balance is final, the oven's amortization approved; its statements wait for Anne, and its T2
figures and last quarter's return for Rob.

A compilation (CSRS 4200), a review (CSRE 2400) or an audit (CAS) of a client's year has an engagement file. The
engagement names its partner, its team and, for an audit the firm's policy gives a quality review (`[practice.assurance]
quality_review`, every audit by default), a quality reviewer who is not on the team; each declares their independence
before a partner accepts it (a review or an audit is not accepted while anyone is not independent). Code plans
materiality from the benchmark and share the manager chooses; for an audit, performance materiality and what is
clearly trivial too. Papers are prepared by one person and reviewed by another, a reviewer's question is a review note
that blocks the report until cleared, and the file is final once archived. A review's analytical procedures flag the
accounts and ratios that moved, the assurance agent words a question for each (never a figure), and management signs a
representation letter on the portal. An audit adds, all in code except the people's judgement: the two presumed fraud
risks and the firm's risks by area and assertion, answered by procedures from an approved library (a partner or manager
signs each procedure's approval) that the audit plan lists; samples sized from performance materiality and selected by
monetary unit or at random from a recorded seed, so the same sample is selected again; the journal entries to test (posted
after the year end, round amounts, unusual accounts, weekends, unusual posters); requests to confirm bank and loan
balances, released only by a signed approval of a partner or manager who did not prepare them and then sent by the outbox
to the party's own address; misstatements from every item that differs and from a sample's projection, totalled
against materiality (an opinion cannot be unmodified when what is not corrected reaches it); checklists for subsequent
events and going concern; letters to those charged with governance; and the auditor's report from CAS 700, 705 and 706's
templates. The engagement quality review is signed by the reviewer, never one of the team, before the report is dated.
In the demo, Harbourview Bakery's year is compiled, Chen Design's is under review, and Bluenose Marine Supply's audit is
in fieldwork, with Nicole Gallant (a second partner) its quality reviewer.

Serve one by passing the same two settings to `serve`:

```sh
NOVA_DATABASE_NAME=accounting nova --state state-accounting serve --dev --agents --port 8201
```

`init --force` replaces the Nova install in the database it is pointed at. It **drops that database**. `--state` does not
choose the database; `NOVA_DATABASE` and `NOVA_DATABASE_NAME` do. The anchors of the track it drops are
set aside in the state folder (`track.anchors.replaced-<time>`, kept, never deleted), and the new install's start afresh.
Anchors that name nothing that database held (another database's, or one lost or replaced before) stay in force,
`init` warns, and the new install's Track page says the track does not verify until the file is moved aside.

## 6. Change an agent's model

An agent's profile names its model as `<backend>/<model>`:

| Model | What answers |
|---|---|
| `ollama/<model>` | a local model through Ollama (`OLLAMA_URL`, default `http://localhost:11434`). A new agent is given `NOVA_DEFAULT_MODEL`, else `ollama/qwen3.5:4b`. Every call asks Ollama for a 32k-token window (`OLLAMA_NUM_CTX`), and asks it to refuse a prompt the window does not hold rather than cut it: that work goes to a person. Nova sets no temperature or other sampling, so each model answers with the settings it ships with: greedy decoding (temperature 0) makes a model that thinks repeat itself. A model thinks before it answers only with `OLLAMA_THINK=1`; its thinking is shown as it comes, folded under the agent's work in the record's History and under each answer in the chat, and a call whose thinking goes round in a loop is stopped |
| `standin` | the pack's fixed answers, with no model |
| `litellm/<model>` | a model behind your LiteLLM proxy (`LITELLM_URL`, `LITELLM_API_KEY`) |
| `anthropic/<model>` | Claude through the Anthropic API (`ANTHROPIC_API_KEY`). It sends data off the premises, so it is refused unless the server sets `NOVA_ALLOW_EXTERNAL_MODELS=1` and the practice has approved it for that agent, by its pack or by a second policy owner ([packs.md](packs.md#models-off-the-premises-modelshosted)). It is sent words alone: a file stays on the premises, read here, and Claude is given the values read from it |

On a GPU with 8 GB, Ollama keeps more of a model on the GPU when its context cache is 8-bit: start the Ollama server
with `OLLAMA_KV_CACHE_TYPE=q8_0` (it needs flash attention, which Ollama turns on for the models that support it). With
the Ollama snap: `sudo snap set ollama kv-cache-type=q8_0`, then `sudo snap restart ollama`.

A profile is under change control, like everything else an agent may do. One policy owner proposes the change and
another approves it:

```sh
nova member profile scribe-agent --model ollama/qwen3.5:4b --as rana
nova member approve-profile scribe-agent 2 --as dr-amara    # 2: the version the first command printed
```

The agent's page under **Team** does the same in the browser. There the model is picked from a list of the models
Nova can reach now: what Ollama has installed, what your LiteLLM proxy serves (when `LITELLM_URL` is set), Claude's
models (when models off the premises are allowed), and `standin`. The model for pictures, and the model that reads
pictures, list only those that can see. A server that does not answer is named under the list.

## 7. Run it for real

Outside `--dev`, people sign in with their member id and a passphrase, and Nova should get its signing key from
the environment (`NOVA_SECRET`), not from `state/.secret`.

`deploy/docker-compose.yml` runs Nova with its MongoDB:

```sh
cp deploy/env.example deploy/.env      # then set NOVA_SECRET in it
docker compose -f deploy/docker-compose.yml run --rm hub init --pack general-practice
docker compose -f deploy/docker-compose.yml up hub
```

`deploy/env.example` also names, commented, what internet access and the github module need: `NOVA_ALLOW_INTERNET` and the
token variables `GITHUB_READ_TOKEN`, `GITHUB_WRITE_TOKEN` and `GITHUB_REVIEW_TOKEN`. Set them for every process that ticks the
clock or runs agents (`nova serve`, `nova tick` from cron, `nova agents run`), not only the web server; the compose file's
`hub` and `agents` services both read `deploy/.env`.

To change what is installed once the practice is running (a newer pack or module, a module or agent a pack now names), see
"Change what is already installed" in [Customizing Nova](customizing.md): a pack upgrade adds no member and installs no module.

The first member admin issues their own one-time setup code from the command line, and sets a passphrase with it at
`/setup`. After that, they issue codes for everyone else from the Team page:

```sh
docker compose -f deploy/docker-compose.yml run --rm hub member passphrase-link rana --as rana
```

The README covers the rest of the stack (Keycloak, OpenFGA, LiteLLM, Collabora, Kubernetes), and backup and
restore.

## 8. Run the tests

```sh
pip install -e '.[dev]'
scripts/test-mongo.sh        # a one-node replica set in Docker on 127.0.0.1:27118; every test gets its own database
python -m pytest -q
```

## Where next

- [Customizing Nova](customizing.md): make it your own practice, from the settings pages to a pack of your
  own.
- [Writing workflows](workflows.md): the reference for workflows, blocks, conditions and risk.
- [Packs](packs.md): setting up another kind of practice.
- [The booking portal](portal.md): the public pages for the people a practice serves.
- `AGENTS.md`: ground rules for changing the core, and where each rule lives in the code.
