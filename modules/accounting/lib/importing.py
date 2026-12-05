"""BOOKS KEPT ELSEWHERE (accounting 1.18): a client's books kept in QuickBooks Online, Xero or Sage 50 come in from
the CSV files those programs export, and the firm's own entries go back out as a file the program can import.

The import can read three reports. Each comes in on a BooksImport record with the file attached:

* their **chart of accounts**: each account's number, name and type;
* a **trial balance** as of a day: each account's balance. One entry, dated that day, brings the hub's books for the
  year to that day into agreement with it. When only trial balances come in, the books hold each period's
  movements;
* their **journal**, the general-ledger detail. QuickBooks' Journal report, Xero's journal and Sage's general journal
  are all read. Each transaction becomes its own entry, with its lines as they are.

Code reads the file:

* which program made it, and which report it is, from its columns;
* each of their accounts;
* the entries it makes.

Each of their accounts is matched to the client's chart: first by a name the hub knows it by, then by its number and
name, then by its name alone. An account with no match is new. The bookkeeping agent says where a new account goes:
its group and, for a corporation, its GIFI code. A guard keeps the code within its kind's range (account-map).

A person confirms the map and signs, and the import writes it. The new accounts are made first. The entries go in
through the hub's record import, each created as the person importing, so the entry's checks still hold, as do the
client's closed months and each transaction's unique key (``their_ref``). Each entry is then posted.

Importing the same file again:

* a transaction that is already in is skipped;
* a trial balance the books already agree with writes nothing.

Going out: the firm's own entries for a period (made by hand, proposed by an agent, or worked out here) are written as
a journal file that QuickBooks Online or Xero imports (BooksExport).

Run as a module of the pack's code (the hub hashes it with pack.py).
"""

import csv
import hashlib
import io
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from nova import importer

ZERO = Decimal(0)
CENT = Decimal("0.01")
MAX_ENTRIES = 250   # one import's entries: each is created and posted in a single transaction
MAX_ACCOUNTS = 400
HEADER_WITHIN = 15  # the header row is within the file's first lines; a report's title and dates sit above it
SOFTWARE_WORDS = {"quickbooks-online": "QuickBooks Online", "xero": "Xero", "sage-50": "Sage 50",
                  "other": "their software"}
REPORT_WORDS = {"chart": "chart of accounts", "trial-balance": "trial balance", "journal": "journal"}

# --------------------------------------------------------------------------------------------------- the columns
HEADERS = {
    "date": ("date", "journal date", "transaction date", "posting date", "txn date", "entry date"),
    "number": ("num", "no", "journal number", "journal no", "journalno", "journal #", "reference", "ref", "ref no",
               "source", "source #", "source no", "je #", "je no", "je number", "entry no", "entry number",
               "transaction no", "transaction number", "transaction #"),
    "type": ("transaction type", "txn type", "trans type"),
    "narration": ("narration", "journal description", "journal memo"),
    "description": ("memo/description", "memo", "description", "comment", "line description", "line memo",
                    "details"),
    "account": ("account", "account name", "full name", "account description", "distribution account",
                "account title", "gl account"),
    "code": ("account code", "account number", "account no", "account #", "acct #", "acct no", "code", "gl code"),
    "debit": ("debit", "debits", "dr", "debit amount"),
    "credit": ("credit", "credits", "cr", "credit amount"),
    "amount": ("amount", "net", "net amount"),
    "balance": ("balance", "total balance", "closing balance", "ending balance"),
    "account_type": ("account type", "class", "classification", "acct type"),
    "detail": ("detail type", "detail"),
    "tax": ("tax code", "tax rate", "tax", "tax name", "sales tax"),
    "split": ("split",),
    # read by what else the file has: a transaction's in a journal, an account's in a chart
    "_type": ("type",),
    "_number": ("number",),
    "_name": ("name",),
}
HEADER_ROLE = {h: role for role, names in HEADERS.items() for h in names}
SQUASHED_ROLE = {h.replace(" ", ""): role for h, role in HEADER_ROLE.items()}  # Xero's *AccountCode, JournalDate


def fold_header(text) -> str:
    """A column's name as it is matched: lower case, without Xero's ``*`` for a column it requires, without a
    currency after it, its spaces one."""
    s = str(text or "").replace("*", "").replace("﻿", "").lower()
    s = re.sub(r"\((?:cad|c\$|ca\$|\$)\)", " ", s)
    return " ".join(s.split()).strip(" .:")


def fold(text) -> str:
    """An account's name as it is matched: lower case, its punctuation spaces (a QuickBooks subaccount's ``:`` and
    ``&`` kept)."""
    return " ".join(re.sub(r"[^\w&:/]+", " ", str(text or "").lower()).split())


def _role(header: str) -> str | None:
    h = fold_header(header)
    if "ytd" in h.split() or "year to date" in h:
        return "ytd_debit" if "debit" in h else "ytd_credit" if "credit" in h else None
    return HEADER_ROLE.get(h) or SQUASHED_ROLE.get(h.replace(" ", ""))


def _text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _table(data: bytes) -> list[list[str]]:
    text = _text(data)
    head = "\n".join(text.splitlines()[:20])
    delim = "\t" if head.count("\t") > head.count(",") else ","
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text, newline=""), delimiter=delim)]


def _find_header(rows) -> int | None:
    """The row the columns are named in: the first of the file's first lines that names two columns read here."""
    for i, cells in enumerate(rows[:HEADER_WITHIN]):
        if sum(1 for c in cells if c and _role(c)) >= 2:
            return i
    return None


def _columns(header: list[str]) -> dict[str, int]:
    """Each column read: its role, at its place in a row (the first column of a role is read). A word that could
    mean either kind of column, such as "Type", "Number" or "Name", is resolved by the file's other columns: in a
    journal it describes the transaction, in a chart it describes the account."""
    cols: dict[str, int] = {}
    for i, h in enumerate(header):
        r = _role(h)
        if r and r not in cols:
            cols[r] = i
    dated = "date" in cols
    for amb, journal, chart in (("_type", "type", "account_type"), ("_number", "number", "code"),
                                ("_name", "name", "account")):
        if amb in cols:
            i = cols.pop(amb)
            to = journal if dated or (amb == "_name" and "account" in cols) else chart
            cols.setdefault(to, i)
    if "account" not in cols and "code" not in cols and ("debit" in cols or "credit" in cols):
        blank = next((i for i, h in enumerate(header) if not h.strip()), None)  # QuickBooks' trial balance
        if blank is not None:
            cols["account"] = blank
    return cols


def report_of(cols: dict) -> str | None:
    accounts = "account" in cols or "code" in cols
    sides = "debit" in cols or "credit" in cols
    if "date" in cols and accounts and (sides or "amount" in cols):
        return "journal"
    if accounts and "date" not in cols and (sides or "ytd_debit" in cols or "ytd_credit" in cols):
        return "trial-balance"
    if accounts and "account_type" in cols:
        return "chart"
    return None


def software_of(header: list[str], cols: dict, preamble: str, types: list[str]) -> str:
    folded = {fold_header(h) for h in header}
    if any(h.strip().startswith("*") for h in header) or "narration" in folded or "ytd_debit" in cols \
            or "ytd_credit" in cols:
        return "xero"
    if folded & {"memo/description", "transaction type", "full name", "detail type", "distribution account"} \
            or "quickbooks" in preamble.lower():
        return "quickbooks-online"
    said = [t.strip() for t in types[:20] if t and t.strip()]
    if any(t in XERO_TYPES for t in said):  # Xero's own codes for its types: CURRLIAB
        return "xero"
    if ({"account number", "account description"} <= folded or folded & {"source #", "je #"}
            or (said and all(t.upper() in SAGE_TYPES for t in said))):
        return "sage-50"
    return "other"


# ------------------------------------------------------------------------------------------ amounts and dates
def amount(cell) -> Decimal | None:
    """A cell's amount, exact. These forms are read: a ``$``, ``CA$`` or ``CAD``, commas between thousands, and a
    minus sign or parentheses for an amount below nothing. A blank or a dash is no amount. A ValueError, in words,
    for a cell that is not an amount, or one with more than two decimal places."""
    s = str(cell or "").replace(" ", "").replace(" ", "").replace("−", "-")
    if s in ("", "-", "—", "–"):
        return None
    s = re.sub(r"(?i)CA\$|C\$|CAD|\$", "", s)
    neg = (s.startswith("(") and s.endswith(")")) or s.startswith("-") or s.endswith("-")
    s = s.strip("()-").replace(",", "")
    if not re.fullmatch(r"\d+(\.\d*)?|\.\d+", s):
        raise ValueError(f"{str(cell)[:30]!r} is not an amount")
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"{str(cell)[:30]!r} is not an amount")
    if v != v.quantize(CENT):
        raise ValueError(f"{str(cell)[:30]!r} has more than two decimal places")
    v = v.quantize(CENT)
    return -v if neg else v


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}
_ISO = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?$")
_NUMERIC = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?:\s.*)?$")
_DAY_MONTH = re.compile(r"^(\d{1,2})[\s\-/.]+([A-Za-z]{3,9})\.?[\s\-/.,]+(\d{4}|\d{2})$")
_MONTH_DAY = re.compile(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4}|\d{2})$")


def _year(y: str) -> int:
    n = int(y)
    return n if len(y) == 4 else 2000 + n if n < 70 else 1900 + n


def _day(y, m, d) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _month(word: str) -> int | None:
    return MONTHS.get(word[:3].lower())


def date_reads(cell) -> date | tuple | None:
    """How a date cell reads. An ISO date, or one with its month in words (``31 Jan 2025``, ``Jan 31, 2025``), gives
    the day. A date all in numbers gives ``(read day first, read month first)``, with None for the reading that is no
    day. A cell that is no date gives None."""
    s = re.sub(r"^[A-Za-z]+,\s+", "", " ".join(str(cell or "").split()))  # "Monday, January 5, 2026"
    if m := _ISO.match(s):
        return _day(int(m[1]), int(m[2]), int(m[3]))
    if m := _NUMERIC.match(s):
        y, a, b = _year(m[3]), int(m[1]), int(m[2])
        return (_day(y, b, a), _day(y, a, b))
    if (m := _DAY_MONTH.match(s)) and _month(m[2]):
        return _day(_year(m[3]), _month(m[2]), int(m[1]))
    if (m := _MONTH_DAY.match(s)) and _month(m[1]):
        return _day(_year(m[3]), _month(m[1]), int(m[2]))
    return None


def date_order(cells, said: str | None, problems: list) -> str | None:
    """Whether the file's dates in numbers are day first or month first: the order the record states (``said``),
    else the only order every such date reads in. When both orders read every date, and some date reads as two
    different days, the order is not known: that is a problem until the record states it."""
    reads = [(c, r) for c in cells for r in [date_reads(c)] if isinstance(r, tuple)]
    orders = [o for i, o in enumerate(("day-first", "month-first")) if all(r[i] for _, r in reads)]
    if said:
        if said not in orders and reads:
            bad = next(c for c, r in reads if not r[("day-first", "month-first").index(said)])
            problems.append(f"{bad!r} is no date read {said.replace('-', ' ')}")
        return said
    if not reads:
        return None
    if not orders:
        problems.append("the file's dates are neither all day first nor all month first")
        return None
    if len(orders) == 2 and any(r[0] != r[1] for _, r in reads):
        problems.append("the file's dates read either way (01/02/2025 is 1 February or January 2): say on the "
                        "import whether they are day first or month first")
        return None
    return orders[0]


def to_day(cell, order: str | None) -> date | None:
    r = date_reads(cell)
    if isinstance(r, tuple):
        return r[0] if order == "day-first" or (order is None and r[0] == r[1]) else r[1] if order else None
    return r


# ------------------------------------------------------------------------------------------- their accounts
_CODED = re.compile(r"^(.*\S)\s*\(([A-Za-z0-9.\-]*\d[A-Za-z0-9.\-]*)\)$")  # Xero's "Sales (200)"
_NUMBERED = re.compile(r"^(\d[\d.\-]{0,11})\s+(?:[-–:·]\s*)?(\S.*)$")  # "1010 Chequing", "1010 - Chequing"


def their_account(cell, code=None) -> tuple[str, str, str]:
    """``(number, name, full name)`` of one of their accounts, as a row has it. The number comes from the code column
    if there is one, else from the cell ("1010 Chequing", "Sales (200)"). A QuickBooks subaccount
    ("Office expenses:Software") is named by its last part; its full name is how QuickBooks knows it."""
    text = " ".join(str(cell or "").split())
    number = " ".join(str(code or "").split())
    if (m := _CODED.match(text)) and (not number or number == m[2]):
        text, number = m[1], m[2]
    elif (m := _NUMBERED.match(text)) and (not number or number == m[1]):
        number, text = m[1], m[2]
    name = text.rsplit(":", 1)[-1].strip() if ":" in text else text
    return number, (name or text or number), (text or number)


def their_key(number, full) -> str:
    return f"{number or ''}|{fold(full)}"


# ---------------------------------------------------------------------------------- what kind of account it is
# Their account's type, as their program words it, gives its kind and the group it is shown under. The rules are
# checked in order and the first that matches wins: a type containing any of the words.
TYPE_RULES = [
    (("accumulated depreciation", "accumulated amortization", "accum depreciation", "accum amortization",
      "accumulated amortisation"), "asset", "capital-assets"),
    (("bank", "cash"), "asset", "cash"),
    (("accounts receivable", "a/r", "receivable"), "asset", "receivables"),
    (("inventory",), "asset", "inventory"),
    (("prepayment", "prepaid"), "asset", "prepaid"),
    (("fixed asset", "non-current asset", "noncurrent asset", "capital asset", "property"), "asset",
     "capital-assets"),
    (("current asset", "other asset", "asset"), "asset", "other-assets"),
    (("accounts payable", "a/p", "payable"), "liability", "payables"),
    (("credit card",), "liability", "credit-cards"),
    (("long term", "long-term", "term liabilit", "non-current liabilit", "noncurrent liabilit", "loan"), "liability",
     "loans"),
    (("current liabilit", "liabilit"), "liability", "other-liabilities"),
    (("retained earnings", "equity"), "equity", None),
    (("cost of goods sold", "cogs", "direct cost", "cost of sales"), "expense", "cost-of-sales"),
    (("depreciation", "amortization", "amortisation"), "expense", "amortization"),
    (("other income",), "revenue", "other-revenue"),
    (("income", "revenue", "sales"), "revenue", "revenue"),
    (("other expense", "expense", "overhead", "payroll expense"), "expense", "operating"),
]
XERO_TYPES = {"BANK": "bank", "CURRENT": "current asset", "CURRLIAB": "current liability",
              "DEPRECIATN": "depreciation", "DIRECTCOSTS": "direct costs", "EQUITY": "equity", "EXPENSE": "expense",
              "FIXED": "fixed asset", "INVENTORY": "inventory", "LIABILITY": "liability",
              "NONCURRENT": "non-current asset", "OTHERINCOME": "other income", "OVERHEADS": "overheads",
              "PREPAYMENT": "prepayment", "REVENUE": "revenue", "SALES": "sales", "TERMLIAB": "term liability"}
# Sage 50's account types: H a heading, A a subgroup account, S a subgroup total, G a group account, T a group total,
# X current earnings (worked out by Sage), R an account in the right-hand column. Only A, G and R are accounts.
SAGE_TYPES = {"H", "A", "S", "G", "T", "X", "R"}
SAGE_POSTED = {"A", "G", "R"}
GROUP_KIND = {
    **{g: "asset" for g in ("cash", "receivables", "inventory", "prepaid", "capital-assets", "clearing",
                             "other-assets")},
    **{g: "liability" for g in ("credit-cards", "payables", "sales-tax", "shareholder-loan", "loans", "suspense",
                                 "other-liabilities")},
    **{g: "equity" for g in ("share-capital", "retained-earnings", "owner-capital", "drawings")},
    **{g: "revenue" for g in ("revenue", "other-revenue")},
    **{g: "expense" for g in ("cost-of-sales", "operating", "home-office", "amortization", "income-tax")},
}
KINDS = ("asset", "liability", "equity", "revenue", "expense")
TYPE_JOIN = " · "
CARD_WORDS = ("visa", "mastercard", "amex", "american express", "credit card")


def _has(text: str, words) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(w)}", text) for w in words)


def _type_rule(part: str) -> tuple[str | None, str | None]:
    words = fold(XERO_TYPES.get(part.strip().upper(), part))
    for keys, kind, group in TYPE_RULES:
        if _has(words, keys):
            return kind, group
    return None, None


def kind_of_type(type_text: str, number: str = "") -> tuple[str | None, str | None]:
    """Their account type's kind and group, by TYPE_RULES (Xero's codes read as their words). A type and its detail
    (QuickBooks': "Expenses · Bank Charges") are read in that order: the type gives the kind, and the detail a group
    only where the type's is general and the kind the same. A Sage 50 account takes its kind from its number: 1 an
    asset, 2 a liability, 3 equity, 4 revenue, 5 on an expense."""
    t = str(type_text or "").strip()
    if t.upper() in SAGE_POSTED and number[:1].isdigit():
        kind = {"1": "asset", "2": "liability", "3": "equity", "4": "revenue"}.get(number[:1], "expense")
        return kind, None
    kind = group = None
    for part in (p for p in t.split(TYPE_JOIN) if p.strip()):
        k, g = _type_rule(part)
        if kind is None:
            kind, group = k, g
        elif k == kind and g and group in (None, "other-assets", "other-liabilities"):
            group = g
    return kind, group


def group_by_name(kind: str, group: str | None, name: str, corporation: bool) -> tuple[str, str | None]:
    """The kind and group a name refines: a "cash" account that is a card is a liability under cards; equity goes by
    its words; a liability that is sales tax, owed to a shareholder or a loan goes under that group; an expense that
    is amortization or income tax goes under that group. A type that says only "current asset" or "liability" (as
    Xero's and Sage's do) is refined by the name: receivables, payables."""
    n = fold(name)
    if kind == "asset":
        if group == "cash" and _has(n, CARD_WORDS):
            return "liability", "credit-cards"
        if _has(n, ("clearing", "undeposited", "transfer")):
            return kind, "clearing"
        if group in (None, "other-assets") and (named := guess_by_name(name, corporation))[0] == "asset":
            return kind, named[1]
        return kind, group or "other-assets"
    if kind == "equity":
        if _has(n, ("retained", "opening balance")):
            return kind, "retained-earnings"
        if _has(n, ("share", "common", "preferred")):
            return kind, "share-capital"
        if _has(n, ("drawing",)):
            return kind, "drawings"
        if _has(n, ("dividend",)) and corporation:
            return kind, "retained-earnings"
        if _has(n, ("owner", "capital", "contribution")):
            return kind, "owner-capital"
        return kind, "retained-earnings" if corporation else "owner-capital"
    if kind == "liability":
        if group == "credit-cards" or _has(n, CARD_WORDS):
            return kind, "credit-cards"
        if _has(n, ("gst", "hst", "pst", "qst", "sales tax")):
            return kind, "sales-tax"
        if _has(n, ("shareholder", "director", "due to owner")):
            return kind, "shareholder-loan"
        if _has(n, ("suspense", "ask my accountant")):
            return kind, "suspense"
        if group in (None, "other-liabilities") and _has(n, ("loan", "mortgage", "line of credit")):
            return kind, "loans"
        if group in (None, "other-liabilities") and _has(n, ("payable", "accrued")):
            return kind, "payables"
        return kind, group or "other-liabilities"
    if kind == "expense":
        if group in (None, "operating") and _has(n, ("amortization", "amortisation", "depreciation")):
            return kind, "amortization"
        if group in (None, "operating") and _has(n, ("income tax",)):
            return kind, "income-tax"
        return kind, group or "operating"
    if kind == "revenue":
        return kind, group or ("other-revenue" if _has(n, ("interest", "other", "gain", "dividend")) else "revenue")
    return kind, group


def guess_by_name(name: str, corporation: bool) -> tuple[str, str]:
    """The kind and group an account's name suggests, when nothing says its type (their journal or trial balance
    alone). This is the stand-in's guess, and a starting point for the bookkeeping agent."""
    n = fold(name)
    if _has(n, CARD_WORDS):
        return "liability", "credit-cards"
    if _has(n, ("accumulated", "accum")):
        return "asset", "capital-assets"
    if _has(n, ("undeposited", "clearing")):
        return "asset", "clearing"
    if _has(n, ("bank", "chequing", "checking", "savings", "cash", "petty")) and not _has(n, ("charge", "fee")):
        return "asset", "cash"
    if _has(n, ("receivable",)):
        return "asset", "receivables"
    if _has(n, ("inventory",)):
        return "asset", "inventory"
    if _has(n, ("prepaid",)):
        return "asset", "prepaid"
    if _has(n, ("gst", "hst", "pst", "sales tax")):
        return "liability", "sales-tax"
    if _has(n, ("payable", "accrued")):
        return "liability", "payables"
    if _has(n, ("shareholder", "director")):
        return "liability", "shareholder-loan"
    if _has(n, ("loan", "mortgage", "line of credit")):
        return "liability", "loans"
    if _has(n, ("retained", "share capital", "common shares", "owner", "drawing", "equity", "opening balance",
                "contributed")):
        return group_by_name("equity", None, name, corporation)
    if _has(n, ("income tax",)):
        return "expense", "income-tax"
    if _has(n, ("amortization", "amortisation", "depreciation")):
        return "expense", "amortization"
    if _has(n, ("cost of goods", "cogs", "cost of sales", "purchases", "materials", "subcontract")):
        return "expense", "cost-of-sales"
    if _has(n, ("equipment", "computer", "vehicle", "furniture", "building", "land")) \
            and not _has(n, ("repair", "rental", "lease", "expense", "fuel", "maintenance", "small")):
        return "asset", "capital-assets"
    if _has(n, ("interest income", "other income", "gain", "dividend income")):
        return "revenue", "other-revenue"
    if _has(n, ("sales", "revenue", "income", "fees earned", "service fees")):
        return "revenue", "revenue"
    return "expense", "operating"


# ---------------------------------------------------------------------------------------------- GIFI proposals
# The GIFI code a corporation's account is proposed: the first entry of its kind whose words are in its name, else
# its group's. Every code is one of lib.gifi.CODES, in its kind's range (tests/test_books_import.py checks).
GIFI_BY_NAME = {
    "asset": [
        (("allowance",), 1061), (("receivable",), 1060), (("inventory",), 1121), (("prepaid",), 1484),
        (("investment",), 1180), (("shareholder", "due from"), 1301), (("gst", "hst"), 1483),
        (("land",), 1600), (("accumulated",), None), (("building",), 1680), (("computer",), 1774),
        (("vehicle", "truck", "car"), 1742), (("equipment", "furniture", "machinery"), 1740),
        (("goodwill",), 2012), (("intangible",), 2010), (("petty", "cash on hand"), 1001),
        (("chequing", "checking", "savings", "bank"), 1002), (("cash",), 1001)],
    "liability": [
        (CARD_WORDS, 2707), (("gst", "hst", "sales tax", "income tax"), 2680),
        (("payroll", "deductions", "source"), 2627),
        (("wages payable", "salaries payable", "vacation"), 2624), (("shareholder", "director"), 2781),
        (("mortgage",), 3141), (("line of credit", "bank loan"), 2701), (("long term", "long-term"), 3140),
        (("loan",), 2700), (("deposit", "unearned", "deferred"), 2961), (("dividends payable",), 2962),
        (("payable", "accrued"), 2620)],
    "equity": [(("preferred",), 3520), (("common", "share"), 3500), (("contributed",), 3541),
               (("dividend",), 3700), (("retained", "opening"), 3600)],
    "revenue": [(("interest",), 8100), (("dividend",), 8095), (("rent",), 8141), (("commission",), 8120),
                (("consulting",), 8241), (("grant", "subsid"), 8242), (("gain",), 8210),
                (("foreign exchange", "exchange"), 8231), (("recover",), 8249),
                (("sales", "fees", "services", "revenue"), 8000)],
    "expense": [
        (("purchases", "materials", "cost of goods", "cogs"), 8320), (("subcontract", "sub-contract"), None),
        (("direct wages", "direct labour", "direct labor"), 8340), (("advertising", "marketing"), 8521),
        (("donation",), 8522), (("meals", "entertainment"), 8523), (("bad debt",), 8590), (("insurance",), 8690),
        (("merchant", "processing", "stripe", "square", "paypal"), 8716),
        (("bank charge", "bank fee", "service charge"), 8715),
        (("interest",), 8710), (("licence", "license", "dues", "membership"), 8760), (("legal",), 8861),
        (("accounting", "bookkeeping"), 8862), (("consulting",), 8863), (("professional",), 8860),
        (("management fee",), 8871), (("training", "course"), 8876), (("equipment rental",), 8914),
        (("rent", "lease"), 8910), (("repair", "maintenance"), 8960), (("commission",), 9061),
        (("salaries", "wages", "payroll"), 9060), (("office", "stationery", "postage"), 8810),
        (("software", "computer", "hosting", "subscription"), 9150), (("internet",), 9152),
        (("phone", "mobile", "telephone", "cell"), 9225), (("heat",), 9223),
        (("utilities", "hydro", "electric", "power"), 9220), (("fuel", "gas"), 9224),
        (("travel", "hotel", "airfare"), 9200), (("vehicle", "auto", "parking", "mileage"), 9281),
        (("freight", "shipping", "delivery", "courier"), 9275), (("small tools", "tools"), 9131),
        (("supplies",), 9130), (("property tax",), 9180), (("amortization", "depreciation"), 8670),
        (("income tax",), 9990)],
}
GIFI_BY_GROUP = {"cash": 1002, "receivables": 1060, "inventory": 1121, "prepaid": 1484, "capital-assets": 1740,
                 "clearing": 1480, "other-assets": 1480, "credit-cards": 2707, "payables": 2620, "sales-tax": 2680,
                 "shareholder-loan": 2781, "loans": 2700, "suspense": 2960, "other-liabilities": 2960,
                 "share-capital": 3500, "retained-earnings": 3600, "owner-capital": 3600, "drawings": 3600,
                 "revenue": 8000, "other-revenue": 8230, "cost-of-sales": 8450, "operating": 9270,
                 "amortization": 8670, "income-tax": 9990}


def propose_gifi(name: str, kind: str, group: str) -> int | None:
    """The GIFI code proposed for a corporation's account, by its name, else by its group."""
    n = fold(name)
    for words, code in GIFI_BY_NAME.get(kind, ()):
        if _has(n, words):
            if code is None:  # accumulated amortization, sub-contracts: by what else the name says
                if kind == "asset":
                    code = 1681 if _has(n, ("building",)) else 1775 if _has(n, ("computer",)) else \
                        1743 if _has(n, ("vehicle", "truck", "car")) else 1741
                else:
                    code = 8360 if group == "cost-of-sales" else 9110
            return code
    code = GIFI_BY_GROUP.get(group)
    return code if code and lib.gifi.in_range(code, kind) else None


def propose(name: str, type_text: str, number: str, corporation: bool) -> dict:
    """What the code proposes for a new account: its kind and group, from their type when the file gives one, else
    from its name; and for a corporation its GIFI code. ``kind_known``: the kind is their type's (a card their
    program has as a bank account is not: its name says otherwise)."""
    typed, group = kind_of_type(type_text, number) if type_text else (None, None)
    kind, group = group_by_name(typed, group, name, corporation) if typed else guess_by_name(name, corporation)
    return {"kind": kind, "group": group, "kind_known": typed is not None and kind == typed,
            "gifi": propose_gifi(name, kind, group) if corporation else None}


# ------------------------------------------------------------------------------------------------ reading a file
def _cell(cells, cols, role) -> str:
    i = cols.get(role)
    return cells[i].strip() if i is not None and i < len(cells) else ""


def _total_row(cells, cols) -> bool:
    """A row of totals, which is not an account's: its account cell, or a cell in a column with no name, starts
    with "Total"."""
    named = set(cols.values()) - {cols.get("account"), cols.get("code")}
    return any(re.match(r"total\b", fold(c)) for i, c in enumerate(cells) if c and i not in named)


NOT_ACCOUNTS = ("net income", "net loss", "net profit", "current earnings", "current year earnings",
                "profit for the year", "net earnings")


def read_books(data: bytes, said: dict) -> dict:
    """The file read, in code: ``{software, report, as_of, accounts, entries, tb, problems, flags}``.

    * ``accounts`` is their accounts in the order the file names them: ``{key: {number, name, full, type, row}}``.
    * ``entries`` is a journal's transactions, each ``{date, number, type, name, description, lines, rows,
      their_ref}``. Each line is ``(their account key, debit, credit, memo)``.
    * ``tb`` is a trial balance's ``[(key, debits less credits, row)]``.

    ``said`` is the record: its ``software``, ``report``, ``date_order`` and ``as_of`` are taken over the file's own.
    Any problem means nothing is written."""
    out = {"software": said.get("software"), "report": None, "as_of": None, "accounts": {}, "entries": [],
           "tb": [], "problems": [], "flags": []}
    problems = out["problems"]
    try:
        rows = _table(data)
    except csv.Error as exc:
        problems.append(f"the file is not CSV: {exc}")
        return out
    at = _find_header(rows)
    if at is None:
        problems.append("the file names none of the columns read here in its first lines: a chart of accounts, a "
                        "trial balance or a journal, exported as CSV")
        return out
    header, preamble = rows[at], "\n".join(" ".join(c for c in r if c) for r in rows[:at])
    cols = _columns(header)
    if "split" in cols:
        problems.append("this is the general ledger report (its lines are each account's, with a Split column): "
                        "export the Journal report instead, which has each transaction's lines")
        return out
    report = report_of(cols)
    named = [h for h in header if h][:12]
    if report is None:
        problems.append(f"the file is not a chart of accounts, a trial balance or a journal (its columns: "
                        f"{', '.join(named)})")
        return out
    if said.get("report") and said["report"] != report:
        problems.append(f"the file is a {REPORT_WORDS[report]}, not a {REPORT_WORDS[said['report']]} (its columns: "
                        f"{', '.join(named)})")
        return out
    out["report"] = report
    body = [(n, cells) for n, cells in enumerate(rows[at + 1:], at + 2)]
    types = [_cell(c, cols, "account_type") for _, c in body]
    out["software"] = said.get("software") or software_of(header, cols, preamble, types)
    m = re.search(r"\bas (?:of|at)\s+(.+)$", preamble, re.I | re.M)
    if m:
        got = to_day(m[1].strip(), said.get("date_order"))
        out["as_of"] = got
    if said.get("as_of"):
        out["as_of"] = date.fromisoformat(str(said["as_of"])[:10])
    if report == "chart":
        _read_chart(body, cols, out)
    elif report == "trial-balance":
        _read_tb(body, cols, out)
    else:
        _read_journal(body, cols, out, said.get("date_order"))
    if len(out["accounts"]) > MAX_ACCOUNTS:
        problems.append(f"the file names {len(out['accounts'])} accounts: at most {MAX_ACCOUNTS} are read")
    if len(problems) > 60:
        out["problems"] = problems[:60] + [f"and {len(problems) - 60} more"]
    return out


def _account(out, cells, cols, n, type_text="") -> str | None:
    acct, code = _cell(cells, cols, "account"), _cell(cells, cols, "code")
    if not acct and not code:
        return None
    number, name, full = their_account(acct, code)
    key = their_key(number, full)
    if key not in out["accounts"]:
        out["accounts"][key] = {"number": number, "name": name[:200], "full": full[:200], "type": type_text[:60],
                                "row": n}
    elif type_text and not out["accounts"][key]["type"]:
        out["accounts"][key]["type"] = type_text[:60]
    return key


def _read_chart(body, cols, out):
    for n, cells in body:
        if not any(cells) or _total_row(cells, cols):
            continue
        t = TYPE_JOIN.join(b for b in (_cell(cells, cols, "account_type"), _cell(cells, cols, "detail")) if b)
        if t.strip().upper() in SAGE_TYPES - SAGE_POSTED:
            continue  # a Sage heading, total or current earnings: not an account
        _account(out, cells, cols, n, t)
    if not out["accounts"]:
        out["problems"].append("the chart has no accounts")


def _amounts(cells, cols, n, problems, roles) -> list[Decimal | None]:
    got = []
    for role in roles:
        try:
            got.append(amount(_cell(cells, cols, role)))
        except ValueError as exc:
            problems.append(f"row {n}: {exc}")
            got.append(None)
    return got


def _read_tb(body, cols, out):
    problems = out["problems"]
    ytd = "ytd_debit" in cols or "ytd_credit" in cols
    roles = ("ytd_debit", "ytd_credit") if ytd else ("debit", "credit")
    sums = {}
    for n, cells in body:
        if not any(cells) or _total_row(cells, cols):
            continue
        acct = _cell(cells, cols, "account") or _cell(cells, cols, "code")
        if not acct or fold(acct) in NOT_ACCOUNTS:
            continue
        d, c = _amounts(cells, cols, n, problems, roles)
        if d is None and c is None:
            continue
        value = (d or ZERO) - (c or ZERO)
        if value == 0:
            continue
        key = _account(out, cells, cols, n, _cell(cells, cols, "account_type"))
        sums[key] = sums.get(key, ZERO) + value
        out["tb"].append((key, value, n))
    total = sum(sums.values(), ZERO)
    if not out["tb"] and not problems:
        problems.append("the trial balance has no account with a balance")
    elif total != 0:
        dr = sum((v for v in sums.values() if v > 0), ZERO)
        problems.append(f"the trial balance does not balance: debits {pack._money(dr)}, credits "
                        f"{pack._money(dr - total)}")
    if out["as_of"] is None:
        problems.append("say the day the trial balance is as of, on the import (the file does not say it)")


def _read_journal(body, cols, out, said_order):
    problems = out["problems"]
    lines, head, cut = [], {}, True
    for n, cells in body:
        if not any(cells) or _total_row(cells, cols):
            cut = True
            continue
        if not _cell(cells, cols, "account") and not _cell(cells, cols, "code"):
            cut = True  # a heading, a transaction's totals, a footer
            continue
        starts = any(_cell(cells, cols, r) for r in ("date", "type", "number"))
        if starts or not head:
            head = {r: _cell(cells, cols, r) for r in ("date", "number", "type", "name", "narration")}
        d, c, a = _amounts(cells, cols, n, problems, ("debit", "credit", "amount"))
        net = (d or ZERO) - (c or ZERO) + (a or ZERO)
        key = _account(out, cells, cols, n)
        if net == 0:
            continue
        lines.append({"n": n, **head, "raw_number": _cell(cells, cols, "number"), "starts": starts, "cut": cut,
                      "key": key, "debit": net if net > 0 else ZERO, "credit": -net if net < 0 else ZERO,
                      "memo": _cell(cells, cols, "description")[:200]})
        cut = False
    if not lines:
        if not problems:
            problems.append("the journal has no lines with an account and an amount")
        return
    order = date_order([ln["date"] for ln in lines if ln["date"]], said_order, problems)
    groups: list[list[dict]] = []
    if all(ln["raw_number"] for ln in lines):
        by: dict = {}
        for ln in lines:
            by.setdefault((ln["raw_number"], ln["date"]), []).append(ln)
        groups = list(by.values())
    elif "narration" in cols and all(ln["narration"] for ln in lines):
        by = {}
        for ln in lines:
            by.setdefault((ln["narration"], ln["date"]), []).append(ln)
        groups = list(by.values())
    else:
        for ln in lines:
            cur = groups[-1] if groups else None
            even = cur is not None and sum((x["debit"] - x["credit"] for x in cur), ZERO) == 0
            if cur is None or ln["cut"] or ln["date"] != cur[0]["date"] or (even and ln["starts"]):
                groups.append([ln])
            else:
                cur.append(ln)
    seen: dict = {}
    for g in groups:
        rows = f"row {g[0]['n']}" if len(g) == 1 else f"rows {g[0]['n']}-{g[-1]['n']}"
        day = to_day(g[0]["date"], order) if g[0]["date"] else None
        dr = sum((x["debit"] for x in g), ZERO)
        cr = sum((x["credit"] for x in g), ZERO)
        if not g[0]["date"]:
            problems.append(f"{rows}: no date")
        elif day is None and order is not None:
            problems.append(f"{rows}: {g[0]['date']!r} is no date")
        if len(g) < 2:
            problems.append(f"{rows}: a transaction of one line: its other side is not in the file")
        elif dr != cr:
            problems.append(f"{rows}: the transaction does not balance (debits {pack._money(dr)}, credits "
                            f"{pack._money(cr)})")
        h = g[0]
        words = h["narration"] or next((x["memo"] for x in g if x["memo"]), "") or h["name"]
        description = " · ".join(b for b in (" ".join(b for b in (h["type"], h["number"]) if b),
                                             h["name"] if h["name"] != words else "", words) if b)[:200]
        sig = "|".join([str(day or h["date"]), h["number"], h["type"],
                        *sorted(f"{x['key']}|{x['debit']}|{x['credit']}" for x in g)])
        ref = "gl-" + hashlib.sha256(sig.encode()).hexdigest()[:12]
        seen[ref] = seen.get(ref, 0) + 1
        out["entries"].append({"date": day, "number": h["number"], "type": h["type"], "name": h["name"],
                               "description": description or None, "rows": rows,
                               "their_ref": ref if seen[ref] == 1 else f"{ref}#{seen[ref]}",
                               "lines": [(x["key"], x["debit"], x["credit"], x["memo"]) for x in g]})
    if len(out["entries"]) > MAX_ENTRIES:
        problems.append(f"the file has {len(out['entries'])} transactions: import at most {MAX_ENTRIES} at a time "
                        f"(a month's or a quarter's journal)")


# --------------------------------------------------------------------------------------------- the client's chart
def corporation(hub, client_ref) -> bool:
    c = pack._read(hub, client_ref) or {}
    return pack._kind(c, hub.is_a) == "Business" and c.get("business_type") in ("ccpc", "corporation")


def match_account(accounts, number, name, full) -> dict | None:
    """The client's account one of theirs is, or None. These are tried in order: a name the hub knows it by
    (``known_as``), its number and name, then its name alone (or the last part of a QuickBooks name), when exactly
    one account has it."""
    f_full, f_name = fold(full), fold(name)
    live = [a for a in accounts if a.get("status") != "closed"]
    for a in live:
        if any(fold(k) in (f_full, f_name) for k in a.get("known_as") or []):
            return a
    if number:
        got = [a for a in live if str(a.get("number")) == number and fold(a.get("name")) in (f_name, f_full)]
        if len(got) == 1:
            return got[0]
        got = [a for a in live if a.get("their_number") and str(a["their_number"]) == number]
        if len(got) == 1:
            return got[0]
    got = [a for a in live if fold(a.get("name")) in (f_full, f_name)]
    return got[0] if len(got) == 1 else None


BASE = {"asset": 1000, "liability": 2000, "equity": 3000, "revenue": 4000, "expense": 5000}


def number_for(kind, theirs, taken: set) -> str:
    """A new account's number: their own when it is free, else the next free one after its kind's base, in tens."""
    if theirs and re.fullmatch(r"[A-Za-z0-9.\-]{1,12}", theirs) and theirs not in taken:
        return theirs
    base = BASE.get(kind, 6000)
    for step, top in ((10, 1000), (1, 1000)):
        for n in range(base + step, base + top, step):
            if str(n) not in taken:
                return str(n)
    n = 10000
    while str(n) in taken:
        n += 1
    return str(n)


def map_rows(hub, client_ref, read: dict, corp: bool) -> list[dict]:
    """The account map a file gives: one row for each of their accounts. A row is either the client's account it
    matched (``how`` known), or a new one with what the code proposes (``how`` new)."""
    accounts = lib.ledger.accounts_of(hub, client_ref)
    taken = {str(a.get("number")) for a in accounts}
    out = []
    for key, t in read["accounts"].items():
        row = {"their": t["full"], "their_number": t["number"] or None, "their_type": t["type"] or None}
        a = match_account(accounts, t["number"], t["name"], t["full"])
        if a:
            row.update(account=f"Account/{a['id']}", number=str(a.get("number")), name=a.get("name"),
                       kind=a.get("kind"), group=a.get("group"), gifi=a.get("gifi"), how="known")
        else:
            p = propose(t["name"], t["type"], t["number"], corp)
            num = number_for(p["kind"], t["number"], taken)
            taken.add(num)
            row.update(account=None, number=num, name=t["name"], kind=p["kind"], group=p["group"], gifi=p["gifi"],
                       how="new")
        out.append({k: v for k, v in row.items() if v is not None})
    return out


def to_map(read: dict, rows: list[dict], corp: bool) -> list[dict]:
    """The new rows as the bookkeeping agent is given them: each row's number, their name, number and type, the
    kind when their type says it, and what the code proposes."""
    keys = list(read["accounts"])
    out = []
    for i, row in enumerate(rows, 1):
        if row.get("how") != "new":
            continue
        t = read["accounts"][keys[i - 1]]
        p = propose(t["name"], t["type"], t["number"], corp)
        out.append({"n": i, "their": row.get("their"), "number": row.get("their_number"),
                    "type": row.get("their_type"), **({"kind": p["kind"]} if p["kind_known"] else {}),
                    "group": row.get("group"), "gifi": row.get("gifi") if corp else None})
    return out


def _key_of(row) -> str:
    return their_key(row.get("their_number") or "", row.get("their") or "")


# ------------------------------------------------------------------------------------------------ what it would do
def fiscal_start(hub, client_ref, day: date) -> date:
    """The first day of the client's fiscal year that ``day`` falls in. A business's year ends on its
    ``fiscal_year_end`` (MM-DD). An individual's year is the calendar year."""
    c = pack._read(hub, client_ref) or {}
    m = re.fullmatch(r"(\d{2})-(\d{2})", str(c.get("fiscal_year_end") or "")) \
        if pack._kind(c, hub.is_a) == "Business" else None
    if not m:
        return date(day.year, 1, 1)
    mm, dd = int(m[1]), int(m[2])

    def end(y):
        return _day(y, mm, dd) or _day(y, mm, 28)

    e = end(day.year)
    if e < day:
        e = end(day.year + 1)
    return end(e.year - 1) + timedelta(days=1)


def _imported_tb_through(entries) -> date | None:
    days = [pack._as_day(e.get("date")) for e in entries
            if str(e.get("their_ref") or "").startswith("tb-") and e.get("status") == "posted"]
    return max((d for d in days if d), default=None)


def hub_problems(hub, client_ref, read: dict) -> list[str]:
    """What the client's books refuse of a file's entries:
    * a transaction dated in a closed month;
    * a transaction dated on or before a trial balance already imported, because the books to that day came in with
      that trial balance;
    * a trial balance dated in a closed month."""
    out = []
    entries = pack._client_records(hub, client_ref, "JournalEntry")
    tb_day = _imported_tb_through(entries)
    for e in read["entries"]:
        if not e["date"]:
            continue
        if lib.ledger._closed(hub, client_ref, e["date"].isoformat()):
            out.append(f"{e['rows']}: dated {e['date']}, in a closed month: reopen it first")
        elif tb_day and e["date"] <= tb_day:
            out.append(f"{e['rows']}: dated {e['date']}, on or before the trial balance of {tb_day} already "
                       f"imported (the books to that day came in with it)")
    if read["report"] == "trial-balance" and read["as_of"] and \
            lib.ledger._closed(hub, client_ref, read["as_of"].isoformat()):
        out.append(f"the trial balance is as of {read['as_of']}, in a closed month: reopen it first")
    return out[:60]


def tb_lines(hub, client_ref, read: dict, by_key: dict, accounts: list[dict]) -> tuple[list[dict], list[str]]:
    """The lines of the one entry that brings the client's books to their trial balance as of its day. Each account's
    line is the trial balance's value less the hub's, in debits less credits:

    * a revenue or expense account is compared on its movement over the fiscal year to that day;
    * every other account is compared on its balance to that day;
    * except that the retained-earnings account (or, for someone not a corporation, the owner's capital) is compared
      on its balance plus the profit or loss of the years before, which the hub keeps in its revenue and expense
      accounts.

    An account the trial balance does not name has a value of nothing there. ``by_key`` maps each of their accounts
    to the client's account it is."""
    as_of = read["as_of"]
    start = fiscal_start(hub, client_ref, as_of)
    entries = pack._client_records(hub, client_ref, "JournalEntry")
    all_time = lib.ledger.movements(entries, None, as_of)
    before = lib.ledger.movements(entries, None, start - timedelta(days=1))
    by_ref = {f"Account/{a['id']}": a for a in accounts}
    tb: dict = {}
    for key, value, _ in read["tb"]:
        ref = by_key[key]
        tb[ref] = tb.get(ref, ZERO) + value
    pl = {r for r, a in by_ref.items() if a.get("kind") in ("revenue", "expense")}
    prior = sum((v for r, v in before.items() if r in pl), ZERO)
    target = _earnings_account(accounts)
    problems = []
    if prior and not target:
        problems.append("the books have years before this one, and no retained earnings or owner's capital account "
                        "to bring them to: add one first")
    out = []
    for ref in sorted(set(tb) | set(all_time), key=lambda r: lib.ledger._num(by_ref.get(r) or {})):
        if ref not in by_ref:
            continue
        mine = all_time.get(ref, ZERO) - (before.get(ref, ZERO) if ref in pl else ZERO)
        if target and ref == f"Account/{target['id']}":
            mine += prior
        delta = tb.get(ref, ZERO) - mine
        if delta:
            a = by_ref[ref]
            out.append({"account": str(a.get("number")), "debit": delta if delta > 0 else None,
                        "credit": -delta if delta < 0 else None, "memo": f"To their trial balance as of {as_of}"})
    return out, problems


def _earnings_account(accounts) -> dict | None:
    for group in ("retained-earnings", "owner-capital"):
        got = sorted((a for a in accounts if a.get("group") == group and a.get("status") != "closed"),
                     key=lib.ledger._num)
        if got:
            return next((a for a in got if "retained" in fold(a.get("name"))), got[0])
    return None


# ------------------------------------------------------------------------------------------------ the actions
def _file(hub, rec) -> bytes | None:
    got = pack._doc_file(hub, rec)
    return got[0] if got else None


def act_import_read(engine, run, step, params, actor):
    """accounting.books-import-read: the file read in code. The action works out which program made it, which report it is,
    their accounts matched to the client's chart (the account map), and what it would write. Its outputs:

    * ``refused`` (with ``problems``): it cannot come in as it is;
    * ``new``: how many of their accounts are not in the chart, for the bookkeeping agent to map;
    * ``to_map``: those rows, as the agent sees them."""
    hub, ref = engine.hub, run["record"]
    rec = pack._read(hub, ref) or {}
    client = pack._ref(rec.get("client"))
    data = _file(hub, rec)
    corp = corporation(hub, client)
    if not data:
        read = {"report": None, "software": rec.get("software"), "as_of": None, "accounts": {}, "entries": [],
                "tb": [], "problems": ["the import has no file"], "flags": []}
    else:
        read = read_books(data, rec)
    kept = lib.ledger.kept_in(hub, client)
    if read["software"] in (None, "other") and kept in SOFTWARE_WORDS and kept != "other":
        read["software"] = kept  # a file whose columns do not say (QuickBooks' trial balance): where their books are
    problems = list(read["problems"])
    if not problems:
        problems += hub_problems(hub, client, read)
    rows = map_rows(hub, client, read, corp) if not problems else []
    mapped = to_map(read, rows, corp) if rows else []
    days = [e["date"] for e in read["entries"] if e["date"]]
    debits = sum((d for e in read["entries"] for _, d, _, _ in e["lines"]), ZERO)
    values = {"software": read["software"] or rec.get("software"), "report": read["report"] or rec.get("report"),
              "as_of": read["as_of"].isoformat() if read["as_of"] and read["report"] == "trial-balance"
              else rec.get("as_of"),
              "period_from": min(days).isoformat() if days else None,
              "period_through": max(days).isoformat() if days else None,
              "map": rows or None, "entries": len(read["entries"]) or None,
              "debits": debits if read["entries"] else None,
              "problems": "\n".join(problems) or None}
    lib.ledger._write(hub, actor, ref, run, rec, values)
    what = REPORT_WORDS.get(read["report"] or "", "file")
    who = SOFTWARE_WORDS.get(read["software"] or "other", "their software")
    known = sum(1 for r in rows if r.get("how") == "known")
    if problems:
        summary = f"Not imported: {problems[0]}" + (f" (and {len(problems) - 1} more)." if len(problems) > 1 else ".")
    else:
        bits = [f"{len(read['entries'])} transaction(s)" if read["report"] == "journal" else "",
                f"{len(read['tb'])} balance(s) as of {read['as_of']}" if read["report"] == "trial-balance" else "",
                f"{known} account(s) in the chart", f"{len(mapped)} new" if mapped else ""]
        summary = f"Read a {what} from {who}: " + ", ".join(b for b in bits if b) + "."
    return {"refused": bool(problems), "problems": problems, "new": len(mapped), "to_map": mapped,
            "corporation": corp, "report": read["report"], "entries": len(read["entries"]), "summary": summary}


MAP_ROW = re.compile(r"^\s*#?(\d+)\s*[:.)\-–]\s*([a-z][a-z-]*)\s*(?:(\d{4})|-|none|n/a)?\s*(.*)$", re.I | re.S)


def parse_map(rows) -> tuple[dict[int, tuple[str, int | None, str]], list[str]]:
    """``3: operating 8810 (office supplies)`` a row: each row's number to its group, its GIFI code (``-`` for
    none) and why; and what is not so."""
    out: dict = {}
    problems = []
    for raw in pack._rows(rows):
        m = MAP_ROW.match(raw)
        if not m:
            problems.append(f"{raw[:80]!r} is not a row's number, its group, its GIFI code and why "
                            f"(3: operating 8810 (office supplies))")
            continue
        n, group, code, why = int(m[1]), m[2].lower(), int(m[3]) if m[3] else None, m[4].strip()
        why = why[1:-1].strip() if why.startswith("(") and why.endswith(")") else why.lstrip("-–: ").strip()
        if n in out:
            problems.append(f"row {n} is mapped twice")
        out[n] = (group, code, why)
    return out, problems


def _groups_of(kind) -> str:
    return ", ".join(g for g, k in GROUP_KIND.items() if k == kind)


def guard_account_map(values, ctxview, hub=None):
    """Every new account (``read.to_map``) is mapped exactly once. Its group is one of the chart's groups, of the
    kind their type says when it says one. A corporation's GIFI code is one of the codes an account is given, in its
    kind's range; a client who is not a corporation is given no code. What an agent writes names no amount, no
    account or card number, and no SIN."""
    ctx = ctxview.get("context") or {}
    read = ctx.get("read") or {}
    rows = {int(r["n"]): r for r in read.get("to_map") or [] if r.get("n") is not None}
    corp = bool(read.get("corporation"))
    placed, problems = parse_map(values.get("accounts"))
    for n, (group, code, _) in sorted(placed.items()):
        row = rows.get(n)
        if row is None:
            problems.append(f"row {n} is not a new account to map (they are rows "
                            f"{', '.join(map(str, sorted(rows))) or 'none'})")
            continue
        kind = GROUP_KIND.get(group)
        if kind is None:
            problems.append(f"row {n}: {group!r} is not a group ({', '.join(GROUP_KIND)})")
            continue
        if row.get("kind") and kind != row["kind"]:
            problems.append(f"row {n}: {row.get('their')} is {'an' if row['kind'][0] in 'aeiou' else 'a'} "
                            f"{row['kind']} in their books: put it under {_groups_of(row['kind'])}")
        if code is not None and not corp:
            problems.append(f"row {n}: give no GIFI code (write -): the client is not a corporation")
        elif code is not None and (p := lib.gifi.problem(code, kind)):
            problems.append(f"row {n}: {p}")
    missing = [str(n) for n in sorted(rows) if n not in placed]
    if missing:
        problems.append(f"row{'s' if len(missing) > 1 else ''} {', '.join(missing[:20])}"
                        f"{' …' if len(missing) > 20 else ''} {'are' if len(missing) > 1 else 'is'} not mapped: "
                        f"map every new account once")
    if (ctxview.get("by") or {}).get("kind") == "agent":
        written = [w for _, _, w in placed.values()]
        if any(pack.MONEY_WRITTEN.search(w) for w in written):
            problems.append("write no amounts")
        if any(pack.LONG_NUMBER.search(w) for w in written):
            problems.append("write no account or card numbers")
    return problems + pack.guard_no_identifiers({"accounts": "\n".join(pack._rows(values.get("accounts")))},
                                                ctxview)


def standin_account_map(ctx):
    """Stands in for the bookkeeping agent. Each new account takes what the code proposed, by its type or its name,
    with the GIFI code for its name or its group."""
    read = ctx["context"].get("read") or {}
    rows = read.get("to_map") or []
    if not rows:
        return {"answer": {}, "escalate": True, "reason": "there are no new accounts to map"}
    corp = bool(read.get("corporation"))
    out = []
    for r in rows:
        group = r.get("group") if r.get("group") in GROUP_KIND else guess_by_name(str(r.get("their") or ""), corp)[1]
        code = r.get("gifi") if corp and r.get("gifi") and not lib.gifi.problem(r["gifi"], GROUP_KIND[group]) else None
        out.append(f"{r['n']}: {group} {code or '-'} (from its {'type' if r.get('type') else 'name'})")
    return {"accounts": out, "summary": f"{len(out)} new account(s) mapped."}


def act_import_mapped(engine, run, step, params, actor):
    """accounting.books-import-mapped: where the bookkeeping agent put each new account (its group, so its kind, and its GIFI
    code) is written on the map, and each new account is numbered for its kind. A person then confirms the map."""
    hub, ref = engine.hub, run["record"]
    rec = pack._read(hub, ref) or {}
    corp = corporation(hub, pack._ref(rec.get("client")))
    placed, _ = parse_map(params.get("accounts"))
    rows = [dict(r) for r in rec.get("map") or []]
    for n, (group, code, _) in placed.items():
        if not (1 <= n <= len(rows)) or rows[n - 1].get("how") != "new" or group not in GROUP_KIND:
            continue
        kind = GROUP_KIND[group]
        rows[n - 1].update(group=group, kind=kind,
                           gifi=code if corp and code and not lib.gifi.problem(code, kind) else None)
    _renumber(hub, pack._ref(rec.get("client")), rows)
    lib.ledger._write(hub, actor, ref, run, rec, {"map": rows, "mapped_by": params.get("drafted_by")})
    return {"summary": f"{len(placed)} new account(s) mapped: for a person to confirm."}


def _renumber(hub, client_ref, rows):
    """Each new row the code numbered (not by their own number), numbered again for the kind it now has."""
    taken = {str(a.get("number")) for a in lib.ledger.accounts_of(hub, client_ref)}
    taken |= {str(r.get("number")) for r in rows if r.get("how") != "new" or
              (r.get("number") and r.get("number") == r.get("their_number"))}
    for r in rows:
        if r.get("how") == "new" and not (r.get("number") and r.get("number") == r.get("their_number")):
            r["number"] = number_for(r.get("kind"), None, taken)
            taken.add(r["number"])


class _NotWritten(Exception):
    def __init__(self, problems):
        self.problems = problems


JOURNAL_MAPPING = {
    "type": "JournalEntry", "format": "ndjson", "group": "entry", "match": ["client", "their_ref"],
    "on_match": "skip",
    "set": {"kind": "imported", "source": "import", "status": "draft"},
    "columns": {"client": "client", "date": "date", "description": "description", "their_ref": "their_ref",
                "lines.*.account": {"column": "account", "by": "number", "scope": "client"},
                "lines.*.debit": "debit", "lines.*.credit": "credit", "lines.*.memo": "memo"},
}


def _check_map(rows, corp) -> list[str]:
    out = []
    numbers: dict = {}
    for i, r in enumerate(rows, 1):
        if r.get("account"):
            continue
        kind, group = r.get("kind"), r.get("group")
        if group not in GROUP_KIND:
            out.append(f"map row {i} ({r.get('their')}): say the group it is shown under")
            continue
        if kind and GROUP_KIND[group] != kind:
            out.append(f"map row {i} ({r.get('their')}): {group} is a group of {GROUP_KIND[group]} accounts, and the "
                       f"row says {kind}")
        if r.get("gifi") is not None and not lib.gifi.in_range(r["gifi"], GROUP_KIND[group]):
            lo, hi = lib.gifi.RANGES[GROUP_KIND[group]]
            out.append(f"map row {i} ({r.get('their')}): GIFI {r['gifi']} is not from {lo} to {hi}")
        if not r.get("number") or not r.get("name"):
            out.append(f"map row {i} ({r.get('their')}): a new account has its number and name")
        elif str(r["number"]) in numbers:
            out.append(f"map rows {numbers[str(r['number'])]} and {i}: both new accounts are numbered {r['number']}")
        numbers.setdefault(str(r.get("number")), i)
    return out


def _apply_map(hub, actor, run, client_ref, rows, corp) -> tuple[dict, list[str], list[str]]:
    """The map written into the client's chart. New accounts are made. A matched account is told the name and number
    their program knows it by (``known_as``, ``their_number``), so the next file matches it the same way and an
    export names it as their program does. Returns ``{their key: account ref}``, the references made, and
    problems."""
    problems = _check_map(rows, corp)
    if problems:
        return {}, [], problems
    accounts = {f"Account/{a['id']}": a for a in lib.ledger.accounts_of(hub, client_ref)}
    taken = {str(a.get("number")): r for r, a in accounts.items()}
    by_key, made = {}, []
    for i, r in enumerate(rows, 1):
        key = _key_of(r)
        ref = pack._ref(r.get("account"))
        if ref:
            a = accounts.get(ref)
            if not a:
                problems.append(f"map row {i} ({r.get('their')}): {ref} is not an account of this client's")
                continue
            names = list(a.get("known_as") or [])
            their = r.get("their")
            changes = {}
            if their and fold(their) not in {fold(k) for k in names} and fold(their) != fold(a.get("name")):
                changes["known_as"] = [*names, their]
            elif their and not names and ":" in their:
                changes["known_as"] = [their]
            if r.get("their_number") and not a.get("their_number"):
                changes["their_number"] = r["their_number"]
            if changes:
                accounts[ref] = pack._set(hub, actor, ref, run, **changes)
            by_key[key] = ref
            continue
        num = str(r["number"])
        if num in taken:
            problems.append(f"map row {i} ({r.get('their')}): the client has an account {num} already: match the row "
                            f"to it, or give the new account another number")
            continue
        data = {"client": client_ref, "number": num, "name": str(r["name"])[:200], "kind": GROUP_KIND[r["group"]],
                "group": r["group"], "status": "active", "known_as": [r["their"]] if r.get("their") else None,
                "their_number": r.get("their_number")}
        if r.get("gifi") is not None and corp:
            data["gifi"] = int(r["gifi"])
        a = hub.create_record(actor, "Account", {k: v for k, v in data.items() if v is not None}, run_id=run["id"])
        ref = f"Account/{a['id']}"
        accounts[ref], taken[num] = a, ref
        by_key[key] = ref
        made.append(ref)
    return by_key, made, problems


def _number_of(accounts, ref) -> str:
    return str((accounts.get(ref) or {}).get("number"))


def act_import_write(engine, run, step, params, actor):
    """accounting.books-import-write: the confirmed map, then the file's entries, written into the client's books. The work is
    done in one block, so either all of it stands or none of it does.

    1. New accounts are made, and matched accounts are told their program's names for them.
    2. The entries are imported as the person who confirmed the map, through the hub's record import. Each is
       created with the entry's checks, the client's closed months and the transaction's unique key
       (``their_ref``) applied, so a transaction already in is skipped.
    3. Each new entry is posted, and the months not closed see it.

    A trial balance gives one entry: the difference between it and the books. ``written`` is False when anything
    was refused; the problems are then on the record."""
    hub, ref = engine.hub, run["record"]
    rec = pack._read(hub, ref) or {}
    client = pack._ref(rec.get("client"))
    corp = corporation(hub, client)
    done: dict = {}

    def body():
        data = _file(hub, rec)
        if not data:
            raise _NotWritten(["the import has no file"])
        read = read_books(data, rec)
        problems = read["problems"] or hub_problems(hub, client, read)
        if problems:
            raise _NotWritten(problems)
        rows = rec.get("map") or []
        if [_key_of(r) for r in rows] != list(read["accounts"]):
            raise _NotWritten(["the map is not the file's accounts (the file was changed): read it again"])
        by_key, made, problems = _apply_map(hub, actor, run, client, rows, corp)
        if problems:
            raise _NotWritten(problems)
        accounts = {f"Account/{a['id']}": a for a in lib.ledger.accounts_of(hub, client)}
        lines_out = []
        if read["report"] == "journal":
            for e in read["entries"]:
                for key, d, c, memo in e["lines"]:
                    lines_out.append({"entry": e["their_ref"], "client": client, "date": e["date"].isoformat(),
                                      "description": e["description"], "their_ref": e["their_ref"],
                                      "account": _number_of(accounts, by_key[key]),
                                      "debit": str(d) if d else None, "credit": str(c) if c else None,
                                      "memo": memo or None})
        elif read["report"] == "trial-balance":
            tb, problems = tb_lines(hub, client, read, by_key, list(accounts.values()))
            if problems:
                raise _NotWritten(problems)
            sig = hashlib.sha256("|".join(f"{by_key[k]}|{v}" for k, v, _ in read["tb"]).encode()).hexdigest()[:8]
            tref = f"tb-{read['as_of'].isoformat()}-{sig}"
            for ln in tb:
                lines_out.append({"entry": tref, "client": client, "date": read["as_of"].isoformat(),
                                  "description": f"Trial balance as of {read['as_of']} (imported)", "their_ref": tref,
                                  **{k: str(v) if v is not None and k in ("debit", "credit") else v
                                     for k, v in ln.items()}})
        created, skipped = [], []
        if lines_out:
            person = hub.member(rec["confirmed_by"])
            ndjson = "\n".join(json.dumps({k: v for k, v in ln.items() if v is not None}) for ln in lines_out)
            report = importer.run(hub, person, JOURNAL_MAPPING, ndjson.encode(),
                                  name=f"{hub.key_of(ref) or 'import'}-entries.ndjson")
            if not report["written"]:
                raise _NotWritten(report["problems"] or ["the entries were not written"])
            created, skipped = report["created"], report["skipped"]
            for eref in created:
                pack._set(hub, actor, eref, run, status="posted", books_import=ref)
            if created:
                first = min(pack._as_day(pack._read(hub, e).get("date")) for e in created)
                lib.ledger.refresh_closes(hub, actor, run, client, first.isoformat())
        done.update(made=made, created=created, skipped=skipped)

    try:
        hub.db.atomic(body)
    except _NotWritten as exc:
        lib.ledger._write(hub, actor, ref, run, rec, {"problems": "\n".join(exc.problems[:60])})
        return {"written": False, "problems": exc.problems[:60],
                "summary": f"Not imported: {exc.problems[0]}" +
                           (f" (and {len(exc.problems) - 1} more)." if len(exc.problems) > 1 else ".")}
    made, created, skipped = done["made"], done["created"], done["skipped"]
    lib.ledger._write(hub, actor, ref, run, pack._read(hub, ref), {
        "accounts_made": len(made), "entries": len(created), "skipped": len(skipped) or None, "problems": None})
    bits = [f"{len(made)} account(s) made" if made else "", f"{len(created)} entr(y/ies) posted" if created else "",
            f"{len(skipped)} already in" if skipped else ""]
    return {"written": True, "accounts": made, "entries": created, "skipped": skipped,
            "summary": "Imported: " + (", ".join(b for b in bits if b) or "the books agree already") + "."}


# ---------------------------------------------------------------------------------------------------- the export
def export_rows(hub, client_ref, software, frm: date | None, through: date) -> tuple[bytes, int, list[str]]:
    """The firm's posted entries for the client from ``frm`` through ``through``, as a journal-import file for
    ``software``. Only entries made by hand, proposed by an agent or worked out here are included; entries that came
    from their software or from a statement are left out. Returns the file, how many entries it has, and the
    accounts their software may not know (accounts made here, with no name of theirs)."""
    accounts = {f"Account/{a['id']}": a for a in lib.ledger.accounts_of(hub, client_ref)}
    entries = sorted((e for e in pack._client_records(hub, client_ref, "JournalEntry")
                      if e.get("status") == "posted" and e.get("source") in ("hand", "agent", "code")
                      and (d := pack._as_day(e.get("date"))) and d <= through and (frm is None or d >= frm)),
                     key=lambda e: (str(e.get("date")), str(e.get("number") or "")))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    unknown: set = set()
    if software == "xero":
        w.writerow(["*Narration", "*Date", "Description", "*AccountCode", "*TaxRate", "*Amount"])
    else:
        w.writerow(["JournalNo", "JournalDate", "AccountName", "Debits", "Credits", "Description", "Name"])
    for e in entries:
        day = pack._as_day(e["date"]).strftime("%d/%m/%Y")
        words = str(e.get("description") or e.get("number") or "")[:200]
        for ln in e.get("lines") or []:
            a = accounts.get(pack._ref(ln.get("account"))) or {}
            if not a.get("known_as") and not a.get("their_number"):
                unknown.add(f"{a.get('number')} {a.get('name')}")
            d, c = pack._dec(ln.get("debit"), ZERO), pack._dec(ln.get("credit"), ZERO)
            memo = str(ln.get("memo") or words)[:200]
            if software == "xero":
                w.writerow([f"{e.get('number') or ''} {words}".strip()[:200], day, memo,
                            a.get("their_number") or a.get("number"), "Tax Exempt", str(d - c)])
            else:
                w.writerow([e.get("number") or "", day, (a.get("known_as") or [a.get("name")])[0],
                            str(d) if d else "", str(c) if c else "", memo, ""])
    return buf.getvalue().encode(), len(entries), sorted(unknown)


def act_export_make(engine, run, step, params, actor):
    """accounting.books-export-make: the client's entries made here over the period, as a file their software imports
    (QuickBooks Online's journal-entry import, or Xero's manual-journal import), attached to the export."""
    hub, ref = engine.hub, run["record"]
    rec = pack._read(hub, ref) or {}
    client = pack._ref(rec.get("client"))
    through = pack._as_day(rec.get("through")) or lib.ledger._today(engine)
    frm = pack._as_day(rec.get("period_from"))
    software = rec.get("software") or "quickbooks-online"
    data, n, unknown = export_rows(hub, client, software, frm, through)
    c = pack._read(hub, client) or {}
    stem = re.sub(r"[^A-Za-z0-9]+", "-", str(c.get("name") or "client")).strip("-")
    f = hub.add_file(actor, "BooksExport", data, f"{stem}-{'xero' if software == 'xero' else 'qbo'}-journal-"
                                                 f"{through.isoformat()}.csv", "text/csv")
    note = ("Not in their software by name, so check these first: " + ", ".join(unknown[:20])) if unknown else None
    lib.ledger._write(hub, actor, ref, run, rec, {"file": f, "entries": n, "unknown": note})
    return {"entries": n, "summary": f"{n} entr{'y' if n == 1 else 'ies'} written for "
                                     f"{SOFTWARE_WORDS.get(software, software)}."
                                     + (f" {len(unknown)} account(s) may be new to them." if unknown else "")}


# ------------------------------------------------------------------------------------------------- summaries
def summary_import(rec):
    bits = [REPORT_WORDS.get(rec.get("report") or "", ""), SOFTWARE_WORDS.get(rec.get("software") or "", ""),
            f"{rec['entries']} entries" if rec.get("entries") else "",
            f"{rec['accounts_made']} accounts made" if rec.get("accounts_made") else ""]
    return " · ".join(b for b in bits if b) or None


def summary_export(rec):
    bits = [SOFTWARE_WORDS.get(rec.get("software") or "", ""),
            f"{rec['entries']} entries" if rec.get("entries") is not None else ""]
    return " · ".join(b for b in bits if b) or None
