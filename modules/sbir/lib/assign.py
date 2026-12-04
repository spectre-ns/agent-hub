"""Assigning a month's topics on the review page, and accepting the batch.

The lead keeps the analyst's review as a wiki page whose topics table has a row for each topic of the batch and an empty
Assignee. They put an ``@person`` in the Assignee of each topic to pursue, in the wiki editor, then accept the batch
(``sbir.accept-batch``): the page is read as it stands at that moment, each topic with an ``@member`` who holds ``sbir-sme``
becomes one proposal (that member its SME), the proposals' keys are written back into the table as a Proposal column, and the
batch closes. The rules on what is accepted (``problems``) are the product's own: they refuse in words before anything is made,
at the lead's decision (``guards.decision``) and again here."""

import re

from nova import schema

TABLE_HEAD = ("Topic", "Title", "Agency", "Closes", "Fit", "Recommended", "Assignee")
HOW = "Put an @person in Assignee for each topic to pursue, then accept the batch."
TITLE_CELL = 90          # characters of a title in the table: the topic's page and the batch have the whole of it
INVISIBLE = "​ "


def _lb():
    return lib   # noqa: F821


# ------------------------------------------------------------------------------------------------------ the table
def cell(text, cap: int = 0) -> str:
    """Words for one cell of a markdown table: one line, no ``|``, cut at ``cap`` characters when it is given."""
    s = " ".join(str(text if text is not None else "").replace("|", "/").split())
    return s if not cap or len(s) <= cap else s[: cap - 1].rstrip() + "…"


def table_text(rows: list[dict], ids: list[str], by_topic: dict) -> str:
    """The topics table of the review page: a row for each topic of the batch, in its order, the analyst's fit and whether it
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
    return [c.strip().strip(INVISIBLE).strip() for c in s.split("|")]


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
def page_of(hub, batch: dict) -> dict | None:
    ref = schema.ref_of(batch.get("review_page"))
    return hub.records.read(*ref.split("/", 1)) if ref and "/" in ref else None


def current_text(hub, page: dict) -> str:
    """The page's words as they stand now: what a person is typing in the editor (saved only every little while) when someone
    has it open, else what is saved."""
    from nova.live import live_of
    s = live_of(hub).session(f"WikiPage/{page['id']}", "body")
    if s and not s.get("ended") and isinstance(s.get("text"), str):
        return s["text"]
    return str(page.get("body") or "")


def flush(hub, page: dict) -> None:
    """Save what is being typed on the page as a version now (who typed it is named, and an @ newly typed tells its person), so
    the page read next is the page the lead sees."""
    from nova.live import live_of
    live = live_of(hub)
    s = live.session(f"WikiPage/{page['id']}", "body")
    if s and not s.get("ended"):
        live.checkpoint(s, None, "the batch was accepted")


# ----------------------------------------------------------------------------------------------------- the rules
def problems(hub, batch: dict, text: str | None = None) -> tuple[list[tuple[dict, str, str]], list[str]]:
    """``(assignments, problems)`` for accepting ``batch``: the assignments are ``(batch row, member id, the row's id)`` in the batch's order,
    and the problems say, in words, what is wrong (nothing is assigned, an assignee is not an active member holding
    ``sbir-sme``, a row names a topic that is not in the batch, a topic is assigned twice). ``text``: the page's words (as
    they stand now when not given)."""
    from nova.mentions import mentioned_ids
    lb = _lb()
    page = page_of(hub, batch)
    if page is None:
        return [], ["This batch has no review page to assign the topics on, because its review was dropped. Reject the whole batch."]
    rows = batch.get("topics") or []
    ids = lb.source.row_ids(rows)
    index = {i.casefold(): k for k, i in enumerate(ids)}
    found = rows_of(current_text(hub, page) if text is None else text)
    if found is None:
        return [], [f"The review page has no topics table (a table with Topic and Assignee columns). Put one back, with {HOW[0].lower()}{HOW[1:]}"]
    holders = {m["id"] for m in hub.active_holders("sbir-sme")}
    out: dict[int, tuple[str, str]] = {}
    bad: list[str] = []
    for r in found:
        who = mentioned_ids(r["assignee"])
        if not who:
            continue
        topic = r["topic"].strip()
        k = index.get(_name(topic))
        if k is None:
            bad.append(f"The review page has a row for {topic[:60]!r}, which is not one of this batch's topics. Correct its Topic, "
                       f"or take out its Assignee.")
            continue
        if len(who) > 1:
            bad.append(f"{ids[k]} has more than one person in Assignee ({', '.join('@' + w for w in who)}): give each topic one person.")
            continue
        if k in out:
            bad.append(f"{ids[k]} is assigned twice on the review page: keep one row for it.")
            continue
        mid = who[0]
        try:
            m = hub.member(mid)
        except Exception:  # noqa: BLE001 - an id of nobody
            m = None
        if m is None or m.get("status") != "active" or m.get("kind") != "person":
            bad.append(f"@{mid} (for {ids[k]}) is not an active member of the practice: assign a person who is.")
        elif mid not in holders:
            bad.append(f"@{mid} (for {ids[k]}) does not hold the SBIR subject-matter expert role: assign someone who does.")
        out[k] = (mid, ids[k])
    if bad:
        return [], bad
    if not out:
        return [], ["No topic is assigned yet. On the review page, put an @person in Assignee for each topic to pursue, then "
                    "accept the batch (or reject the whole batch)."]
    return [(rows[k], out[k][0], ids[k]) for k in sorted(out)], []


# ----------------------------------------------------------------------------------------------------- accepting
PROPOSAL_FIELDS = ("topic_number", "title", "solicitation_number", "agency", "branch", "program", "phase", "close_date", "link",
                   "fit", "reason")


def write_back(body: str, keys: dict[str, str]) -> str:
    """The page's text with a Proposal column in its topics table: ``[[SBIR-1]]`` in the row of each topic that became a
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
            lines[k] = "| " + " | ".join(cells + [f"[[{key}]]" if key else ""]) + " |"
        elif key:
            cells += [""] * (col + 1 - len(cells))
            cells[col] = f"[[{key}]]"
            lines[k] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) + ("\n" if body.endswith("\n") else "")


def act_accept_batch(engine, run, step, params, actor):
    """``sbir.accept-batch``: the accept edge of the batch. Reads the batch's review page as it stands now (what is being typed
    is saved first), refuses in words what the rules above refuse, makes one proposal for each assigned topic (its topic, fit and
    reason from the batch's row, ``sme`` the assignee, ``batch`` this batch: the proposal's own workflow starts as for any
    proposal), and writes the proposals' keys back into the page's table as a Proposal column, so the page links to each."""
    from nova.hub import Denied, Invalid, NotFound
    hub = engine.hub
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if not batch:
        raise ValueError("sbir.accept-batch: the run is about an SBIR batch")
    page = page_of(hub, batch)
    if page is not None:
        flush(hub, page)
        page = page_of(hub, batch)
    picks, bad = problems(hub, batch, str(page.get("body") or "") if page else None)
    if bad:
        raise ValueError(" ".join(bad))
    origin = {"step": step.id, "edge": getattr(step, "on_edge", None)}
    made, keys = [], {}
    for row, sme, ident in picks:
        data = {k: row[k] for k in PROPOSAL_FIELDS if row.get(k) not in (None, "")}
        data.update({"batch": {"reference": ref}, "sme": sme})
        rec = hub.create_record(actor, "SbirProposal", data, run_id=run["id"], origin=origin)
        pref = f"SbirProposal/{rec['id']}"
        made.append(pref)
        keys[_name(ident)] = hub.key_of(pref) or rec["id"]
    shown = ", ".join(keys.values())
    note = ""
    try:
        text = write_back(str(page.get("body") or ""), keys)
        hub.update_record(actor, f"WikiPage/{page['id']}", {"body": text}, run_id=run["id"],
                          comment=f"Proposals opened for the assigned topics: {shown}")
    except (Invalid, Denied, NotFound) as exc:   # the proposals stand; the page only misses its links
        note = f" The review page could not be given its links ({exc})."
    return {"made": made, "summary": f"Made {len(made)} proposal(s): {shown}.{note}"}
