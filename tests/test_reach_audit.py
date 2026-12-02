"""Rule 13 (the audit test of access scoped to a record's members): no path to a member can forget reach.

Two scans of the code in ``nova/``, by syntax, so a new call site fails the build until someone has said why it is
right:

* no module outside ``hub.py`` and ``restrictions.py`` calls ``restrictions.withholds_from`` directly: the one
  question to ask of a ref is ``Hub.kept_from`` (a subject's directive, and the scope the record is in);
* a function that reads a record raw (``records.read``, ``records.search``, ``db.records``) and does not itself go
  through ``redact``, ``kept_from``/``keeps_from``, ``Hub.reach`` or the hub's reading calls (``read_record``,
  ``search_records``) is on the allow-list below, with the reason it is right: it is the engine's own step, it makes
  a decision and shows no content, or the caller has already asked. An entry marked "G2" is a read site the reads
  builder owns (lists, views, pages, export): it is here until that change lands, and it may then go.

An entry that no longer matches code fails too (except a "G2" one), so the list stays the list of what is left."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "nova"

# What makes a function safe to read raw: it hands nothing to a member without one of these.
GUARDS = {"redact", "redact_all", "kept_from", "keeps_from", "reach", "kept_by_reach", "search_records",
          "read_record", "_seen", "_require_reach"}  # _seen: chat's reading for both the person and the agent (redact for each)

# Modules where every raw read is the module's own business, and why.
MODULES = {
    "nova/reach.py": "reach itself: it reads the scope records and the rows it filters by",
    "nova/hub.py": "the hub's choke points (read_record, search_records, redact, kept_from) and its own checks: "
                   "G1 and G2 own the read sites in it (linked, tree, children, parts)",
    "nova/records.py": "the record store itself: what every reader is built on",
    "nova/restrictions.py": "a subject's directives are read here, as the hub itself",
    "nova/catalog.py": "checks of a proposed type against the records it would change, for a policy owner's proposal",
    "nova/engine.py": "the workflow engine acts as the hub's own automation: a step reads and writes records to run "
                      "the workflow, and the track records it. What it hands a member (Engine.context, "
                      "_file_context) goes through redact, and who may take work through kept_from",
    "nova/portal.py": "the portal shows a person their own records: a scoped type may not be a portal kind "
                      "(checked when a type is proposed)",
    "nova/moves.py": "a move is the engine's, checked against the mover (update_record: reach as the writer), and "
                     "its assignments are offered through Engine.assignable (only people in reach)",
    "nova/following.py": "who follows a record: existence and the fields that name followers; a follower out of "
                         "reach is dropped by Mentions.may_see before anyone is told",
    "nova/outbox.py": "a message's address and consent are read for the message's own record; what is shown of a "
                      "message is asked of message_restricted (reach and directive)",
}

# (module, function) -> why that raw read is right. "G2": the reads builder's, to be fixed in its change.
FUNCTIONS = {
    ("nova/mentions.py", "_send"): "the mentioned member was checked for reach by resolve/check before this; the "
                                   "title is of a record they reach",
    ("nova/live.py", "_record"): "its callers check the data class and, through _field and _reached, the "
                                 "member's reach first (join, watch, poll, comment); the text is theirs to edit",
    ("nova/web/server.py", "_nav_path"): "finds the owner of a part to mark the sidebar: the path shown is a "
                                         "member's own, no content",
    ("nova/web/server.py", "page_access"): "the privacy officer's access report: an auditor's page, under the "
                                           "admin prefixes (the plan leaves it unchanged)",
    # G2: lists, views, pages, export, import: the reads builder's
    ("nova/export.py", "ref_words"): "G2",
    ("nova/importer.py", "_existing"): "G2",
    ("nova/views.py", "ref_words"): "G2",
    ("nova/views.py", "_mark_current"): "G2",
    ("nova/views.py", "value"): "G2",
    ("nova/views_history.py", "_versions"): "G2",
    ("nova/views_query.py", "records_numbers"): "G2",
    ("nova/views_query.py", "__init__"): "G2",
    ("nova/web/calendar_pages.py", "booked_confirmation"): "G2",
    ("nova/web/calendar_pages.py", "_run_bookings"): "G2",
    ("nova/web/journey_pages.py", "_journey_html"): "G2",
    ("nova/web/live_pages.py", "api_record_title"): "G2",
    ("nova/web/live_pages.py", "live_parts"): "G2",
    ("nova/web/records_pages.py", "record_link"): "G2",
    ("nova/web/records_pages.py", "_ref_options"): "G2",
    ("nova/web/records_pages.py", "_with_scope"): "G2",
    ("nova/web/records_pages.py", "_input"): "G2",
    ("nova/web/records_pages.py", "record_banner"): "G2",
    ("nova/web/records_pages.py", "_link_choices"): "G2",
    ("nova/web/records_pages.py", "_move_page"): "G2",
    ("nova/web/records_pages.py", "_record_moves"): "G2",
    ("nova/web/records_pages.py", "resolve"): "G2",
    ("nova/web/records_pages.py", "shown"): "G2",
    ("nova/web/records_pages.py", "walk"): "G2",
}


def _raw_reads(fn) -> list[int]:
    """The lines of ``fn`` (not of a function inside it: that one is looked at on its own) that read a record raw."""
    found = []

    def visit(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) \
                    and child.func.attr in ("read", "search") and isinstance(child.func.value, ast.Attribute) \
                    and child.func.value.attr == "records":
                found.append(child.lineno)
            elif isinstance(child, ast.Attribute) and child.attr == "records" \
                    and isinstance(child.value, ast.Attribute) and child.value.attr == "db":
                found.append(child.lineno)
            visit(child)
    visit(fn)
    return found


def _names(fn) -> set[str]:
    out = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute):
            out.add(n.attr)
        elif isinstance(n, ast.Name):
            out.add(n.id)
    return out


def _functions(tree):
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _modules():
    for path in sorted(ROOT.rglob("*.py")):
        yield path.relative_to(ROOT.parent).as_posix(), ast.parse(path.read_text())


def test_nothing_asks_a_directive_alone_whether_a_record_is_kept_from_a_member():
    """Rule 13 (the ref): ``restrictions.withholds_from`` is called only where ``Hub.kept_from`` is made, and in the
    restrictions themselves. Anything else would let a record out of a member's reach through a copy of it."""
    allowed = {"nova/hub.py", "nova/restrictions.py"}
    found = []
    for rel, tree in _modules():
        if rel in allowed:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and n.attr == "withholds_from":
                found.append(f"{rel}:{n.lineno}")
    assert found == [], "ask Hub.kept_from(member, ref, reaching=...) instead:\n" + "\n".join(found)


def test_a_function_that_reads_a_record_raw_goes_through_redact_or_reach_or_says_why_not():
    """Rule 13 (the record): every function outside the allow-listed modules that reads ``records.read``,
    ``records.search`` or ``db.records`` also goes through ``redact`` or reach, or is on the list with its reason."""
    found, seen = [], set()
    for rel, tree in _modules():
        if rel in MODULES:
            continue
        for fn in _functions(tree):
            lines = _raw_reads(fn)
            if not lines or _names(fn) & GUARDS:
                continue
            seen.add((rel, fn.name))
            if (rel, fn.name) not in FUNCTIONS:
                found.append(f"{rel}:{lines[0]} {fn.name}")
    assert found == [], ("a raw record read with no redact or reach: use redact/kept_from, or add it to FUNCTIONS "
                         "with the reason it is right:\n" + "\n".join(found))
    stale = [k for k, why in FUNCTIONS.items() if k not in seen and why != "G2"]
    assert stale == [], f"allow-listed, and no longer a raw read without a guard: {stale}"


def test_every_allow_listed_module_exists_and_says_why():
    for rel, why in MODULES.items():
        assert (ROOT.parent / rel).exists(), rel
        assert len(why) > 20, f"{rel}: say why its raw reads are right"
    for key, why in FUNCTIONS.items():
        assert (ROOT.parent / key[0]).exists(), key
        assert why == "G2" or len(why) > 20, f"{key}: say why it is right"
