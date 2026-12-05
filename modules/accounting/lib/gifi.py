"""GIFI CODES (accounting 1.18): the CRA's General Index of Financial Information codes an account of a corporation's
books may be given, for its T2 (Schedule 100, the balance sheet; Schedule 125, the income statement).

The common codes a small business's accounts are put on, by name, from the CRA's guide (RC4088, *General Index of
Financial Information*). The codes that are totals (1599 total current assets, 2599 total assets, 3499 total
liabilities, 8299 total revenue, 9367 total operating expenses, 9999 net income and others) are never an account's:
the T2's software adds them up. An agent suggesting an account's code (account-map) picks one of these, in its
kind's range; a person may give any code in the range by hand, on the account's page.

Run as a module of the pack's code (the hub hashes it with pack.py).
"""

RANGES = {"asset": (1000, 2599), "liability": (2600, 3499), "equity": (3500, 3849), "revenue": (8000, 8299),
          "expense": (8300, 9999)}

CODES = {
    # assets: current
    1001: "Cash", 1002: "Deposits in Canadian banks and institutions, Canadian currency",
    1060: "Accounts receivable", 1061: "Allowance for doubtful accounts", 1062: "Trade accounts receivable",
    1066: "Taxes receivable",
    1120: "Inventories", 1121: "Inventory of goods for sale", 1122: "Inventory parts and supplies",
    1125: "Work in progress", 1126: "Raw materials", 1127: "Inventory of securities",
    1180: "Short-term investments", 1240: "Loans and notes receivable",
    1300: "Due from shareholder(s)/director(s)", 1301: "Due from individual shareholder(s)",
    1302: "Due from corporate shareholder(s)",
    1480: "Other current assets", 1483: "Taxes recoverable/refundable", 1484: "Prepaid expenses",
    # assets: capital
    1600: "Land", 1680: "Buildings", 1681: "Accumulated amortization of buildings",
    1740: "Machinery, equipment, furniture and fixtures",
    1741: "Accumulated amortization of machinery, equipment, furniture and fixtures",
    1742: "Motor vehicles", 1743: "Accumulated amortization of motor vehicles",
    1744: "Tools and dies", 1745: "Accumulated amortization of tools and dies",
    1774: "Computer equipment/software", 1775: "Accumulated amortization of computer equipment/software",
    1920: "Other tangible capital assets", 1921: "Accumulated amortization of other tangible capital assets",
    2010: "Intangible assets", 2011: "Accumulated amortization of intangible assets", 2012: "Goodwill",
    # liabilities
    2600: "Bank overdraft", 2620: "Amounts payable and accrued liabilities", 2621: "Trade payables",
    2624: "Wages payable", 2627: "Employee deductions payable", 2628: "Withholding taxes payable",
    2629: "Interest payable", 2630: "Amounts payable to members of NPOs",
    2680: "Taxes payable", 2700: "Short-term debt", 2701: "Loans from Canadian banks", 2707: "Credit card loans",
    2780: "Due to shareholder(s)/director(s)", 2781: "Due to individual shareholder(s)",
    2782: "Due to corporate shareholder(s)", 2783: "Due to director(s)",
    2920: "Current portion of long-term liability", 2960: "Other current liabilities", 2961: "Deposits received",
    2962: "Dividends payable",
    3140: "Long-term debt", 3141: "Mortgages", 3143: "Chartered bank loan", 3144: "Credit union/caisse populaire loan",
    # equity
    3500: "Common shares", 3520: "Preferred shares", 3541: "Contributed surplus", 3600: "Retained earnings/deficit",
    3700: "Dividends declared", 3701: "Cash dividends",
    # revenue
    8000: "Trade sales of goods and services", 8020: "Sales to related parties", 8090: "Investment revenue",
    8095: "Dividend income", 8100: "Interest income (financial institutions)", 8120: "Commission revenue",
    8140: "Rental revenue", 8141: "Real estate rental revenue",
    8210: "Realized gains/losses on disposal of assets", 8211: "Realized gains/losses on sale of investments",
    8230: "Other revenue", 8231: "Foreign exchange gains/losses", 8239: "Management and administration fees",
    8241: "Consulting fees", 8242: "Subsidies and grants", 8248: "Insurance recoveries", 8249: "Expense recoveries",
    8250: "Bad debt recoveries",
    # cost of sales
    8300: "Opening inventory", 8320: "Purchases/cost of materials", 8340: "Direct wages",
    8360: "Trades and sub-contracts", 8450: "Other direct costs", 8500: "Closing inventory",
    # operating expenses
    8520: "Advertising and promotion", 8521: "Advertising", 8522: "Donations", 8523: "Meals and entertainment",
    8524: "Promotion", 8570: "Amortization of intangible assets", 8590: "Bad debt expense",
    8620: "Employee benefits", 8622: "Employer's portion of employee benefits", 8670: "Amortization of tangible assets",
    8690: "Insurance", 8710: "Interest and bank charges", 8711: "Interest on short-term debt",
    8712: "Interest on bonds and debentures", 8713: "Interest on mortgages", 8714: "Interest on long-term debt",
    8715: "Bank charges", 8716: "Credit card charges", 8717: "Collection and credit costs",
    8760: "Business taxes, licences and memberships", 8761: "Memberships", 8762: "Business taxes",
    8763: "Franchise fees", 8764: "Government fees",
    8810: "Office expenses", 8811: "Office stationery and supplies", 8812: "Office utilities", 8813: "Data processing",
    8860: "Professional fees", 8861: "Legal fees", 8862: "Accounting fees", 8863: "Consulting fees",
    8871: "Management and administration fees", 8876: "Training expense",
    8910: "Rental", 8911: "Real estate rental", 8912: "Occupancy costs", 8913: "Condominium fees",
    8914: "Equipment rental", 8915: "Motor vehicle rentals", 8917: "Storage",
    8960: "Repairs and maintenance", 8961: "Repairs and maintenance, buildings",
    8962: "Repairs and maintenance, vehicles", 8964: "Repairs and maintenance, machinery and equipment",
    9060: "Salaries and wages", 9061: "Commissions", 9063: "Bonuses", 9064: "Directors fees",
    9065: "Management salaries", 9066: "Employee salaries",
    9110: "Sub-contracts", 9130: "Supplies", 9131: "Small tools", 9132: "Shop expense",
    9150: "Computer-related expenses", 9152: "Internet", 9180: "Property taxes",
    9200: "Travel expenses", 9201: "Meetings and conventions",
    9220: "Utilities", 9221: "Electricity", 9222: "Water", 9223: "Heat", 9224: "Fuel costs",
    9225: "Telephone and telecommunications",
    9270: "Other expenses", 9273: "Selling expenses", 9274: "Shipping and warehouse expense",
    9275: "Delivery, freight and express", 9281: "Vehicle expenses", 9282: "Research and development",
    9284: "General and administrative expenses",
    9990: "Current income taxes", 9995: "Deferred income tax provision",
}


def in_range(code, kind) -> bool:
    """Whether ``code`` is in the range of the accounts of ``kind`` (an asset's from 1000 to 2599, and so on)."""
    lo, hi = RANGES.get(kind, (0, -1))
    return isinstance(code, int) and lo <= code <= hi


def problem(code, kind) -> str | None:
    """What is wrong with suggesting ``code`` for an account of ``kind``, or None: one of the codes here, in the
    kind's range."""
    if code not in CODES:
        return f"{code} is not a GIFI code an account is given here"
    if not in_range(code, kind):
        lo, hi = RANGES[kind]
        return f"{code} ({CODES[code]}) is not a code for {'an' if kind[0] in 'aeiou' else 'a'} {kind}: " \
               f"those are from {lo} to {hi}"
    return None


def of_kind(kind) -> list[int]:
    return [c for c in CODES if in_range(c, kind)]
