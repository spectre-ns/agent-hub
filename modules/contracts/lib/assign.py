"""Assigning a month's topics in the batch's own page, and accepting the batch.

The lead keeps the analyst's review as the batch's body, whose last part, "Assign the topics", is a table with a row for each
topic of the batch and an empty Assignee. They put an ``@person`` in the Assignee of each topic to pursue, in the page's editor,
then accept the batch (``contracts.accept-batch``): the body is read as it stands at that moment (what is being typed included), each
topic with an ``@member`` who holds ``contracts-sme`` becomes one proposal (that member its SME), the proposals' keys are written back
into the table as a Proposal column, and the batch closes. The rules on what is accepted (``problems``) are the product's own: they refuse in words before anything is made,
at the lead's decision (``guards.decision``) and again here."""

import re


TABLE_HEAD = ("Topic", "Title", "Agency", "Closes", "Fit", "Recommended", "Assignee")
HEADING = "Assign the topics"
HOW = "Put an @person in Assignee for each topic to pursue, then accept the batch."
TITLE_CELL = 90          # characters of a title in the table: the topic's page and the batch have the whole of it
INVISIBLE = "​ "
CELL_BREAK = re.compile(r"\|(?![^\[\]\n]*\]\])")   # a "|" that is not the alias bar of a [[link|words]]: the page's own cut of a row


def _lb():
    return lib   # noqa: F821


# ------------------------------------------------------------------------------------------------------ the table
def cell(text, cap: int = 0) -> str:
    """Words for one cell of a markdown table: one line, no ``|``, cut at ``cap`` characters when it is given."""
    s = " ".join(str(text if text is not None else "").replace("|", "/").split())
    return s if not cap or len(s) <= cap else s[: cap - 1].rstrip() + "…"


def table_text(rows: list[dict], ids: list[str], by_topic: dict) -> str:
    """The topics table of the batch's page: a row for each topic of the batch, in its order, the analyst's fit and whether it
    recommends the topic, and an empty Assignee for the lead to fill."""
    out = ["| " + " | ".join(TABLE_HEAD) + " |", "|" + "---|" * len(TABLE_HEAD)]
    for r, ident in zip(rows, ids):
        n = by_topic.get(ident.casefold())
        out.append("| " + " | ".join([cell(ident), cell(r.get("title"), TITLE_CELL), cell(r.get("agency")), cell(r.get("close_date")),
                                      cell(n["fit"] if n else "-"), cell(("yes" if n["pursue"] else "no") if n else "-"), ""]) + " |")
    return "\n".join(out)


def _cells(line: str) -> list[str]:
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") else s
    return [c.strip().strip(INVISIBLE).strip() for c in CELL_BREAK.split(s)]


def _name(text: str) -> str:
    return " ".join(re.sub(r"[*_`]", "", text).split()).casefold()


def find_table(body: str):
    """``(lines, head, first, last)``: the page's lines, the header's cells (lower case), the line index of the header and the
    index after the table's last row, for the first table that has a Topic and an Assignee column; None when there is none."""
    lines = str(body or "").splitlines()
    for i, line in enumerate(lines):
        if not line.strip().startswith("|") or i + 1 >= len(lines):
            continue
        head = [_name(c) for c in _cells(line)]
        if "topic" in head and "assignee" in head and re.fullmatch(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?", lines[i + 1].strip()):
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                j += 1
            return lines, head, i, j
    return None


def rows_of(body: str) -> list[dict] | None:
    """The rows of the page's topics table as ``{topic, assignee, line}``; None when the page has no such table."""
    found = find_table(body)
    if found is None:
        return None
    lines, head, first, last = found
    t, a = head.index("topic"), head.index("assignee")
    out = []
    for k in range(first + 2, last):
        cells = _cells(lines[k])
        out.append({"topic": cells[t] if t < len(cells) else "", "assignee": cells[a] if a < len(cells) else "", "line": k})
    return out


# ----------------------------------------------------------------------------------------------------- the page
def section(rows: list[dict], ids: list[str], by_topic: dict) -> str:
    """The body's last part: the "Assign the topics" heading, its one line and the table."""
    return f"## {HEADING}\n\n{HOW}\n\n" + table_text(rows, ids, by_topic)


def current_text(hub, batch: dict) -> str:
    """The batch's body as it stands now: what a person is typing in the editor (saved only every little while) when someone
    has it open, else what is saved."""
    from nova.live import live_of
    s = live_of(hub).session(f"ContractBatch/{batch['id']}", "body")
    if s and not s.get("ended") and isinstance(s.get("text"), str):
        return s["text"]
    return str(batch.get("body") or "")


def flush(hub, batch: dict) -> None:
    """Save what is being typed in the body as a version now (who typed it is named, and an @ newly typed tells its person), so
    the body read next is the page the lead sees."""
    from nova.live import live_of
    live = live_of(hub)
    s = live.session(f"ContractBatch/{batch['id']}", "body")
    if s and not s.get("ended"):
        live.checkpoint(s, None, "the batch was accepted")


# ----------------------------------------------------------------------------------------------------- the rules
def problems(hub, batch: dict, text: str | None = None) -> tuple[list[tuple[dict, str, str]], list[str]]:
    """``(assignments, problems)`` for accepting ``batch``: the assignments are ``(batch row, member id, the row's id)`` in the batch's order,
    and the problems say, in words, what is wrong (nothing is assigned, an assignee is not an active member holding
    ``contracts-sme``, a row names a topic that is not in the batch, a topic is assigned twice). ``text``: the page's words (as
    they stand now when not given)."""
    from nova.mentions import mentioned_ids
    lb = _lb()
    rows = batch.get("topics") or []
    ids = lb.source.row_ids(rows)
    index = {i.casefold(): k for k, i in enumerate(ids)}
    found = rows_of(current_text(hub, batch) if text is None else text)
    if found is None:
        return [], [f"This page has no topics table (a table with Topic and Assignee columns). Put one back, with {HOW[0].lower()}{HOW[1:]}"]
    holders = {m["id"] for m in hub.active_holders("contracts-sme")}
    out: dict[int, tuple[str, str]] = {}
    bad: list[str] = []
    for r in found:
        who = mentioned_ids(r["assignee"])
        if not who:
            continue
        topic = r["topic"].strip()
        k = index.get(_name(topic))
        if k is None:
            bad.append(f"This page has a row for {topic[:60]!r}, which is not one of this batch's topics. Correct its Topic, "
                       f"or take out its Assignee.")
            continue
        if len(who) > 1:
            bad.append(f"{ids[k]} has more than one person in Assignee ({', '.join('@' + w for w in who)}): give each topic one person.")
            continue
        if k in out:
            bad.append(f"{ids[k]} is assigned twice on this page: keep one row for it.")
            continue
        mid = who[0]
        try:
            m = hub.member(mid)
        except Exception:  # noqa: BLE001 - an id of nobody
            m = None
        if m is None or m.get("status") != "active" or m.get("kind") != "person":
            bad.append(f"@{mid} (for {ids[k]}) is not an active member of the practice: assign a person who is.")
        elif mid not in holders:
            bad.append(f"@{mid} (for {ids[k]}) does not hold the subject-matter expert role: assign someone who does.")
        out[k] = (mid, ids[k])
    if bad:
        return [], bad
    if not out:
        return [], ["No topic is assigned yet. On this page, put an @person in Assignee for each topic to pursue, then "
                    "accept the batch (or reject the whole batch)."]
    return [(rows[k], out[k][0], ids[k]) for k in sorted(out)], []


# ----------------------------------------------------------------------------------------------------- accepting
PROPOSAL_FIELDS = ("topic_number", "title", "solicitation_number", "agency", "branch", "program", "phase", "close_date", "link",
                   "fit", "reason")


def link(key: str) -> str:
    """The Proposal cell's link: ``[[SBIR-1|SBIR-1]]``, the proposal shown by its key (its title is the page's own and is long: the cell
    would widen the table and wrap), the key as the words of the link."""
    return f"[[{key}|{key}]]" if key else ""


def write_back(body: str, keys: dict[str, str]) -> str:
    """The page's text with a Proposal column in its topics table: ``[[SBIR-1|SBIR-1]]`` in the row of each topic that became a
    proposal (``keys``: the topic as the row names it, casefolded, to the proposal's key). Nothing else on the page changes."""
    found = find_table(body)
    if found is None:
        return body
    lines, head, first, last = found
    t = head.index("topic")
    col = head.index("proposal") if "proposal" in head else None
    if col is None:
        lines[first] = "| " + " | ".join(_cells(lines[first]) + ["Proposal"]) + " |"
        lines[first + 1] = "|" + "---|" * (len(head) + 1)
    for k in range(first + 2, last):
        cells = _cells(lines[k])
        cells += [""] * (len(head) - len(cells))
        key = keys.get(_name(cells[t]))
        if col is None:
            lines[k] = "| " + " | ".join(cells + [link(key)]) + " |"
        elif key:
            cells += [""] * (col + 1 - len(cells))
            cells[col] = link(key)
            lines[k] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) + ("\n" if body.endswith("\n") else "")


def act_accept_batch(engine, run, step, params, actor):
    """``contracts.accept-batch``: the accept edge of the batch. Reads the batch's own body as it stands now (what is being typed
    is saved first), refuses in words what the rules above refuse, makes one proposal for each assigned topic (its topic, fit and
    reason from the batch's row, ``sme`` the assignee, ``batch`` this batch: the proposal's own workflow starts as for any
    proposal, and each sits under the batch), and writes the proposals' keys back into the body's table as a Proposal column,
    so the page links to each."""
    from nova.hub import Denied, Invalid, NotFound
    hub = engine.hub
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("ContractBatch/") else None
    if not batch:
        raise ValueError("contracts.accept-batch: the run is about a contract batch")
    flush(hub, batch)
    batch = hub.records.read(*ref.split("/", 1))
    picks, bad = problems(hub, batch, str(batch.get("body") or ""))
    if bad:
        raise ValueError(" ".join(bad))
    origin = {"step": step.id, "edge": getattr(step, "on_edge", None)}
    made, keys = [], {}
    for row, sme, ident in picks:
        data = {k: row[k] for k in PROPOSAL_FIELDS if row.get(k) not in (None, "")}
        data.update({"batch": {"reference": ref}, "sme": sme})
        rec = hub.create_record(actor, "ContractProposal", data, run_id=run["id"], origin=origin)
        pref = f"ContractProposal/{rec['id']}"
        made.append(pref)
        keys[_name(ident)] = hub.key_of(pref) or rec["id"]
    shown = ", ".join(keys.values())
    note = ""
    try:
        text = write_back(str(batch.get("body") or ""), keys)
        hub.update_record(actor, ref, {"body": text}, run_id=run["id"],
                          comment=f"Proposals opened for the assigned topics: {shown}")
    except (Invalid, Denied, NotFound) as exc:   # the proposals stand; the page only misses its links
        note = f" The page could not be given its links ({exc})."
    return {"made": made, "summary": f"Made {len(made)} proposal(s): {shown}.{note}"}
