"""The T1 calculation (the accounting-office pack's t1_calculate) against returns worked out by hand, line by line,
for 2025 Nova Scotia residents: an employee, a senior (a pension, and the OAS clawback), a family (childcare and
medical expenses), an investor (dividends and a T5008), a self-employed consultant (a T2125 with CCA, the home and the
car), a landlord (a T776 at their share, its CCA kept from making a loss), EI and OAS to repay, a single parent's
eligible dependant, the Canada workers benefit, the alternative minimum tax, a professional, and two cars over class
10.1's limit. Each expected amount is worked here from the CRA's and Nova Scotia's published 2025 figures, not from the
pack's code; the rates the calculation is given are the pack's seed (SEED_RATES), as a new firm enters them.

What the calculation does not work out it says (``not_worked_out``): that return goes to a person. And a firm on 1.14
gets the year's other amounts on its rates, and the 2025 federal lowest rate of 14.5%, by the 1.15 upgrade; one on
1.15 gets 1.16's."""

from decimal import Decimal

import pytest

from conftest import snapshot_hub
from practicehub import pack as packmod

mod = packmod.load("accounting-office").module
D = Decimal
ANSWERED = {"year": 2025, "questions_answered_on": "2026-02-02", "province_dec31": "NS", "moved_province": False,
            "resident_all_year": True}
PACK = "accounting-office"
IMPORTER = {"id": "import:test", "kind": "automation", "name": "Import", "status": "active"}


def _rates(year):
    """The year's rates as tax_rates gives them, from the pack's seed."""
    rows = [dict(r) for r in mod.SEED_RATES]
    return {**{n: next((r for r in rows if (r["kind"], r["jurisdiction"]) == kw and r.get("year") == year), None)
               for n, kw in mod.T1_RATES.items()},
            "sales_tax": sorted((r for r in rows if r["kind"] == "sales-tax"), key=lambda r: r["effective_from"])}


def _slip(i, kind, amount, tax=0, boxes="", issuer="Issuer"):
    return {"resourceType": "TaxSlip", "id": f"slip{i}", "year": 2025, "status": "extracted", "slip_type": kind,
            "issuer": issuer, "amount": str(amount), "tax_deducted": str(tax), "boxes": boxes}


def _statement(*lines, i=1):
    return {"resourceType": "Statement", "id": f"st{i}", "year": 2025, "status": "categorised",
            "lines": [{"n": n, "date": day, "description": what, "amount": D(str(amt)), "category": cat}
                      for n, (day, what, amt, cat) in enumerate(lines, 1)]}


def _calc(ret, slips, statements=(), client=None, last=None):
    out = mod.t1_calculate({**ANSWERED, **ret}, slips, statements, client or {"birth_date": "1980-02-03"},
                           _rates(2025), last)
    at = {(r["schedule"], r["line"]): r["amount"] for r in out["lines"]}
    return out, at


def _expect(at, want):
    got = {k: at.get(k, D(0)) for k in want}
    assert got == {k: D(v) for k, v in want.items()}


def test_an_employee():
    """T4: $64,500 (CPP 61,000 x 5.95% = 3,629.50; EI 64,500 x 1.64% = 1,057.80), $12,400 deducted. Single.

    Enhanced CPP (line 22215): 61,000 x 1% = 610. Net income 63,890. Federal tax: 57,375 x 14.5% + 6,515 x 20.5% =
    9,654.95; credits (16,129 + 3,019.50 base CPP + 1,057.80 + 1,471) x 14.5% = 21,677.30 x 14.5% = 3,143.21; net
    6,511.74. NS: 30,507 x 8.79% + 30,508 x 14.95% + 2,875 x 16.67% = 7,721.77; credits (11,744 + 3,019.50 + 1,057.80)
    x 8.79% = 1,390.69; NS tax 6,331.08. Payable 12,842.82: 442.82 owing."""
    out, at = _calc({"marital_status": "single"},
                    [_slip(1, "T4", 64500, 12400, "16: 3629.50\n18: 1057.80", "Harbour Logistics Ltd.")])
    _expect(at, {("T1", "10100"): "64500", ("T1", "22215"): "610.00", ("T1", "23600"): "63890.00",
                 ("T1", "26000"): "63890.00", ("Schedule 1", "30000"): "16129", ("Schedule 1", "30800"): "3019.50",
                 ("Schedule 1", "31200"): "1057.80", ("Schedule 1", "31260"): "1471",
                 ("Schedule 1", "33800"): "3143.21", ("Schedule 1", "34990"): "0", ("Schedule 1", "40400"): "9654.95",
                 ("T1", "42000"): "6511.74", ("NS428", "tax"): "7721.77", ("NS428", "58840"): "1390.69",
                 ("NS428", "litr"): "0", ("T1", "42800"): "6331.08", ("T1", "43500"): "12842.82",
                 ("T1", "44800"): "0", ("T1", "45000"): "0", ("T1", "48500"): "442.82"})
    assert out["figures"]["net_refund"] == D("-442.82") and out["figures"]["total_payable"] == D("12842.82")
    assert out["not_worked_out"] == [] and out["reasons"] == []
    row = next(r for r in out["lines"] if r["line"] == "10100")
    assert row["source"] == "TaxSlip/slip1" and row["rule"] == "T4 box 14"


def test_a_senior_with_a_pension_has_the_oas_clawed_back():
    """Widowed, 70. T4A box 16: $82,000 ($18,000 deducted); OAS $8,720 ($870); CPP $9,800 ($980). Total 100,520.

    OAS clawback: (100,520 - 93,454) x 15% = 1,059.90; net income 99,460.10. Federal tax: 8,319.375 + 42,085.10 x
    20.5% = 16,946.82. Age amount 9,028 - 15% x (99,460.10 - 45,522) = 937.29; pension amount 2,000; credits
    (16,129 + 937.29 + 2,000) x 14.5% = 2,764.61; net 14,182.21. NS: 2,681.5653 + 4,560.946 + 34,868 x 16.67% + 3,577.10
    x 17.5% = 13,681.00; the age amount is nil (5,734 - 15% x 68,632.10); pension 1,173; credits 12,917 x 8.79% =
    1,135.40; NS tax 12,545.60. Payable 14,182.21 + 1,059.90 + 12,545.60 = 27,787.71; deducted 19,850: 7,937.71
    owing."""
    out, at = _calc({"marital_status": "widowed"},
                    [_slip(1, "T4A", 82000, 18000, issuer="Public Service Pension Plan"),
                     _slip(2, "T4A-OAS", 8720, 870, issuer="Service Canada"),
                     _slip(3, "T4A-P", 9800, 980, issuer="Service Canada")],
                    client={"birth_date": "1955-03-01"})
    _expect(at, {("T1", "11300"): "8720", ("T1", "11400"): "9800", ("T1", "11500"): "82000",
                 ("T1", "15000"): "100520", ("T1", "23400"): "100520", ("T1", "23500"): "1059.90",
                 ("T1", "23600"): "99460.10", ("Schedule 1", "30100"): "937.29", ("Schedule 1", "31400"): "2000",
                 ("Schedule 1", "31260"): "0", ("Schedule 1", "33800"): "2764.61",
                 ("Schedule 1", "40400"): "16946.82", ("T1", "42000"): "14182.21", ("NS428", "tax"): "13681.00",
                 ("NS428", "58080"): "0", ("NS428", "58360"): "1173", ("NS428", "58840"): "1135.40",
                 ("NS428", "age-credit"): "0", ("T1", "42200"): "1059.90", ("T1", "42800"): "12545.60",
                 ("T1", "43500"): "27787.71", ("T1", "43700"): "19850", ("T1", "48500"): "7937.71"})
    assert out["not_worked_out"] == []


def test_a_family_claims_childcare_and_medical_expenses():
    """Married (the spouse's net income $89,426, the higher), a child under 7 all year and one 7 to 16. T4: $69,000
    (CPP 65,500 x 5.95% = 3,897.25; EI 65,700 x 1.64% = 1,077.48), $13,400 deducted. Childcare $7,400; medical $3,200.

    Childcare (line 21400): the least of 7,400, 8,000 + 5,000 and two thirds of 69,000: 7,400 (the lower-income spouse
    claims it). Enhanced CPP 655; net income 60,945. Federal tax: 8,319.375 + 3,570 x 20.5% = 9,051.23. Medical:
    3,200 - 3% x 60,945 = 1,371.65. Credits (16,129 + 3,242.25 + 1,077.48 + 1,471 + 1,371.65) x 14.5% = 23,291.38 x
    14.5% = 3,377.25 (no spouse amount: the spouse's income is over the basic amount); net 5,673.98. NS: 2,681.5653 +
    30,438 x 14.95% = 7,232.05. NS medical 3,200 - 1,637 = 1,563; young children 12 months x $100; credits (11,744 +
    1,200 + 3,242.25 + 1,077.48 + 1,563) x 8.79% = 1,654.87; NS tax 5,577.18. Payable 11,251.16: a 2,148.84 refund."""
    out, at = _calc({"marital_status": "married", "spouse_net_income": "89426", "children_under_7": 1,
                     "children_7_to_16": 1, "young_child_months": 12},
                    [_slip(1, "T4", 69000, 13400, "16: 3897.25\n18: 1077.48"),
                     _slip(2, "childcare", 7400, issuer="Little Lighthouse Daycare"),
                     _slip(3, "medical", 3200, issuer="Lawtons Drugs")])
    _expect(at, {("T1", "21400"): "7400", ("T1", "22215"): "655.00", ("T1", "23300"): "8055.00",
                 ("T1", "23600"): "60945.00", ("Schedule 1", "30300"): "0", ("Schedule 1", "33099"): "1371.65",
                 ("Schedule 1", "33500"): "23291.38", ("Schedule 1", "33800"): "3377.25",
                 ("Schedule 1", "40400"): "9051.23", ("T1", "42000"): "5673.98", ("NS428", "tax"): "7232.05",
                 ("NS428", "58120"): "0", ("NS428", "58230"): "1200", ("NS428", "58689"): "1563.00",
                 ("NS428", "58840"): "1654.87", ("NS428", "litr"): "0", ("T1", "42800"): "5577.18",
                 ("T1", "43500"): "11251.16", ("T1", "48400"): "2148.84"})
    assert out["not_worked_out"] == []
    # the spouse with the higher income does not claim it: it is their spouse's
    out, at = _calc({"marital_status": "married", "spouse_net_income": "40000", "children_under_7": 1},
                    [_slip(1, "T4", 69000, 13400), _slip(2, "childcare", 7400)])
    assert at.get(("T1", "21400"), D(0)) == 0
    assert any("is the spouse's to claim" in n for n in out["notes"])


def test_an_investor_s_dividends_are_grossed_up_and_a_t5008_s_gain_is_half_taxed():
    """Single. T4: $58,000 (CPP 54,500 x 5.95% = 3,242.75; EI 951.20), $9,100 deducted. T5: interest $640, eligible
    dividends $2,000 (box 24 only). T5008: proceeds $24,000, cost $18,500.

    Taxable dividends 2,000 x 1.38 = 2,760; the gain 5,500, half taxable: 2,750. Total income 64,150; enhanced CPP 545;
    net income 63,605. Federal tax: 8,319.375 + 6,230 x 20.5% = 9,596.53; credits (16,129 + 2,697.75 + 951.20 +
    1,471) x 14.5% = 3,081.10; the dividend tax credit 2,760 x 15.0198% = 414.55; net 6,100.88. NS: 2,681.5653 +
    4,560.946 + 2,590 x 16.67% = 7,674.26; credits (11,744 + 2,697.75 + 951.20) x 8.79% = 1,353.04; its dividend tax
    credit 2,760 x 8.85% = 244.26; NS tax 6,076.96. Payable 12,177.84: 3,077.84 owing."""
    out, at = _calc({"marital_status": "single"},
                    [_slip(1, "T4", 58000, 9100, "16: 3242.75\n18: 951.20"),
                     _slip(2, "T5", 640, 0, "24: 2000", "Scotiabank"),
                     _slip(3, "T5008", 24000, 0, "20: 18500", "Wealthsimple")])
    _expect(at, {("T1", "12000"): "2760.00", ("T1", "12010"): "0", ("T1", "12100"): "640",
                 ("Schedule 3", "13200"): "5500", ("Schedule 3", "19900"): "5500", ("T1", "12700"): "2750.00",
                 ("T1", "15000"): "64150.00", ("T1", "23600"): "63605.00", ("Schedule 1", "33800"): "3081.10",
                 ("Schedule 1", "40400"): "9596.53", ("Schedule 1", "40425"): "414.55", ("T1", "42000"): "6100.88",
                 ("NS428", "tax"): "7674.26", ("NS428", "58840"): "1353.04", ("NS428", "61520"): "244.26",
                 ("T1", "42800"): "6076.96", ("T1", "43500"): "12177.84", ("T1", "48500"): "3077.84"})
    assert out["not_worked_out"] == []
    assert any("T5008's cost (box 20) is taken as the adjusted cost base" in n for n in out["notes"])


SELF_EMPLOYED = _statement(
    ("2025-02-14", "INVOICE 101 HARBOUR CO", 50000, "sales"), ("2025-09-30", "INVOICE 117 BLUENOSE", 35000, "sales"),
    ("2025-01-20", "STAPLES", -1200, "office"), ("2025-04-01", "MNP LLP", -2400, "professional"),
    ("2025-06-11", "THE BICYCLE THIEF", -1000, "meals"), ("2025-12-31", "IRVING / NS POWER / AVIVA", -6000, "vehicle"),
    ("2025-12-31", "HEATING OIL", -2000, "home-heat"), ("2025-12-31", "NS POWER", -1600, "home-utilities"),
    ("2025-12-31", "MORTGAGE INTEREST", -6400, "home-mortgage-interest"),
    ("2025-03-10", "DELL CANADA", -3000, "capital-8"), ("2025-05-01", "STEELE FORD", -30000, "capital-10"))


def test_a_self_employed_consultant_s_t2125_with_cca_the_home_and_the_car():
    """Single, no slips; $12,000 paid by instalments. Sales $85,000. Office $1,200, professional fees $2,400, meals
    $1,000 (half: 500). The car: $6,000 of costs and class 10 bought for $30,000 (its first year 1.5 x 30% = 45%:
    13,500), 6,000 of 20,000 km for the business: (6,000 + 13,500) x 30% = 5,850. Class 8: $5,000 at the start (20%:
    1,000) and $3,000 bought (30%: 900): 1,900. Expenses 11,850; before the home 73,150; the home's $10,000 of costs
    by the office's 150 of 1,500 sq ft: 1,000. Net business income 72,150.

    CPP (Schedule 8) on 71,300 - 3,500 = 67,800 at 11.9%: 8,068.20, and CPP2 on 72,150 - 71,300 = 850 at 8%: 68;
    deducted: the employer's half (67,800 x 5.95% + 850 x 4% = 4,068.10) and the enhanced part of the rest (67,800 x
    1% + 34 = 712); the base part a credit (67,800 x 4.95% = 3,356.10). Net income 67,369.90. Federal tax: 8,319.375 +
    9,994.90 x 20.5% = 10,368.33; credits (16,129 + 3,356.10) x 14.5% = 2,825.34; net 7,542.99. NS: 2,681.5653 +
    4,560.946 + 6,354.90 x 16.67% = 8,301.87; credits (11,744 + 3,356.10) x 8.79% = 1,327.30; NS tax 6,974.57.
    Payable 7,542.99 + 8,136.20 + 6,974.57 = 22,653.76; less the instalments: 10,653.76 owing."""
    ret = {"marital_status": "single", "self_employed": True, "office_area": "150", "home_area": "1500",
           "vehicle_business_km": 6000, "vehicle_total_km": 20000, "instalments_paid": "12000",
           "opening_ucc": [{"schedule": "business", "class": "8", "ucc": D("5000")}]}
    out, at = _calc(ret, [], [SELF_EMPLOYED])
    _expect(at, {("T2125", "8000"): "85000", ("T2125", "8299"): "85000", ("T2125", "8810"): "1200",
                 ("T2125", "8860"): "2400", ("T2125", "8523"): "500.00", ("T2125", "9281"): "5850.00",
                 ("T2125", "9936"): "1900.00", ("T2125", "9368"): "11850.00", ("T2125", "9369"): "73150.00",
                 ("T2125", "9945"): "1000.00", ("T2125", "9946"): "72150.00", ("T1", "13499"): "85000",
                 ("T1", "13500"): "72150.00", ("T1", "15000"): "72150.00", ("Schedule 8", "se-cpp"): "8068.20",
                 ("Schedule 8", "se-cpp2"): "68.00", ("T1", "22200"): "4068.10", ("T1", "22215"): "712.00",
                 ("T1", "23600"): "67369.90", ("Schedule 1", "31000"): "3356.10", ("Schedule 1", "31260"): "0",
                 ("Schedule 1", "33800"): "2825.34", ("Schedule 1", "40400"): "10368.33",
                 ("T1", "42000"): "7542.99", ("NS428", "tax"): "8301.87", ("NS428", "58280"): "3356.10",
                 ("NS428", "58840"): "1327.30", ("T1", "42800"): "6974.57", ("T1", "42100"): "8136.20",
                 ("T1", "47600"): "12000", ("T1", "43500"): "22653.76", ("T1", "48500"): "10653.76"})
    cca = {r["class"]: (r["opening_ucc"], r["additions"], r["claim"], r["closing_ucc"]) for r in out["cca"]}
    assert cca == {"8": (D("5000"), D("3000"), D("1900"), D("6100")),
                   "10": (D("0"), D("30000"), D("13500"), D("16500"))}
    assert out["not_worked_out"] == []
    assert any(r.startswith("Capital property bought this year") for r in out["reasons"])
    assert any(r.startswith("Self-employed: the T2125") for r in out["reasons"])
    assert any(n.startswith("GST/HST") for n in out["notes"])
    # next year starts from this year's UCC at the end
    nxt = mod.t1_calculate({**ANSWERED, "self_employed": True, "marital_status": "single"}, [],
                           [_statement(("2025-03-01", "INVOICE", 1000, "sales"))], {}, _rates(2025),
                           last={"cca": out["cca"]})
    assert {r["class"]: r["opening_ucc"] for r in nxt["cca"]} == {"8": D("6100"), "10": D("16500")}


def test_without_the_kilometres_the_car_is_not_claimed_and_its_ucc_carries_on():
    ret = {"marital_status": "single", "self_employed": True, "office_area": "150", "home_area": "1500"}
    out, at = _calc(ret, [], [SELF_EMPLOYED])
    assert at.get(("T2125", "9281"), D(0)) == 0
    car = next(r for r in out["cca"] if r["class"] == "10")
    assert (car["claim"], car["closing_ucc"]) == (D(0), D("30000"))
    assert any(r.startswith("Vehicle costs of $19,500.00 not claimed") for r in out["reasons"])


def test_a_landlord_s_t776_at_their_share_and_its_cca_kept_from_making_a_loss():
    """Married (the spouse's net income $50,000). T4: $52,000 (CPP 48,500 x 5.95% = 2,885.75; EI 852.80), $8,000
    deducted. Half of a rental: rents $24,000; interest $9,000, property tax $3,200, insurance $1,400, repairs
    $2,600, utilities $1,800; class 1 at $150,000 (their share) at the start.

    At half: rents 12,000, expenses 9,000; before CCA 3,000. Class 1 at 4% would be 6,000: only 3,000 is claimed (CCA
    cannot make a rental loss), and the UCC is 147,000 at the end. Net rental income nil. Enhanced CPP 485; net income
    51,515. Federal tax 51,515 x 14.5% = 7,469.68; credits (16,129 + 2,400.75 + 852.80 + 1,471) x 14.5% = 3,023.76;
    net 4,445.92. NS: 2,681.5653 + 21,008 x 14.95% = 5,822.26; credits (11,744 + 2,400.75 + 852.80) x 8.79% =
    1,318.28; NS tax 4,503.98. Payable 8,949.90: 949.90 owing."""
    ret = {"marital_status": "married", "spouse_net_income": "50000", "rental": True, "rental_share": "50",
           "opening_ucc": [{"schedule": "rental", "class": "1", "ucc": D("150000")}]}
    rental = _statement(("2025-12-31", "RENT 12 MONTHS", 24000, "rent-received"),
                        ("2025-12-31", "MORTGAGE INTEREST", -9000, "rental-interest"),
                        ("2025-07-01", "HRM PROPERTY TAX", -3200, "rental-property-tax"),
                        ("2025-03-01", "ECONOMICAL INSURANCE", -1400, "rental-insurance"),
                        ("2025-08-15", "ROOF REPAIR", -2600, "rental-repairs"),
                        ("2025-12-31", "NS POWER", -1800, "rental-utilities"))
    out, at = _calc(ret, [_slip(1, "T4", 52000, 8000, "16: 2885.75\n18: 852.80")], [rental])
    _expect(at, {("T776", "8141"): "12000", ("T776", "8299"): "12000", ("T776", "8710"): "4500",
                 ("T776", "9180"): "1600", ("T776", "8690"): "700", ("T776", "8960"): "1300",
                 ("T776", "9220"): "900", ("T776", "9368"): "9000", ("T776", "9369"): "3000",
                 ("T776", "9936"): "3000", ("T776", "9946"): "0", ("T1", "12599"): "12000", ("T1", "12600"): "0",
                 ("T1", "15000"): "52000", ("T1", "23600"): "51515.00", ("Schedule 1", "30300"): "0",
                 ("Schedule 1", "33800"): "3023.76", ("Schedule 1", "40400"): "7469.68", ("T1", "42000"): "4445.92",
                 ("NS428", "tax"): "5822.26", ("NS428", "58840"): "1318.28", ("T1", "42800"): "4503.98",
                 ("T1", "43500"): "8949.90", ("T1", "48500"): "949.90"})
    (row,) = out["cca"]
    assert (row["class"], row["claim"], row["closing_ucc"]) == ("1", D("3000"), D("147000"))
    assert "it cannot make a loss" in row["rule"]
    assert any("at 50%" in n for n in out["notes"]) and out["not_worked_out"] == []


def test_ei_benefits_are_repaid_before_the_oas_clawback():
    """Single. T4 $75,000 (CPP 67,800 x 5.95% = 4,034.10; CPP2 3,700 x 4% = 148; EI 1,077.48), $15,000 deducted; T4E
    $14,000 of regular benefits, repayment rate 30%, $1,400 deducted. Total 89,000; enhanced CPP and CPP2 826; net
    income before repayment 88,174.

    EI to repay: 30% of the less of 14,000 and 88,174 - 82,125 = 6,049: 1,814.70. Net income 86,359.30. Federal tax:
    8,319.375 + 28,984.30 x 20.5% = 14,261.16; credits (16,129 + 3,356.10 + 1,077.48 + 1,471) x 14.5% = 3,194.87; net
    11,066.29. NS: 2,681.5653 + 4,560.946 + 25,344.30 x 16.67% = 11,467.41; credits (11,744 + 3,356.10 + 1,077.48) x
    8.79% = 1,422.01; NS tax 10,045.40. Payable 22,926.39; deducted 16,400: 6,526.39 owing."""
    out, at = _calc({"marital_status": "single"},
                    [_slip(1, "T4", 75000, 15000, "16: 4034.10\n16A: 148.00\n18: 1077.48"),
                     _slip(2, "T4E", 14000, 1400, "7: 30%\n15: 14000", "Service Canada")])
    _expect(at, {("T1", "11900"): "14000", ("T1", "23400"): "88174.00", ("T1", "23500"): "1814.70",
                 ("T1", "23600"): "86359.30", ("T1", "26000"): "86359.30", ("Schedule 1", "33800"): "3194.87",
                 ("Schedule 1", "40400"): "14261.16", ("T1", "42000"): "11066.29", ("NS428", "tax"): "11467.41",
                 ("T1", "42200"): "1814.70", ("T1", "42800"): "10045.40", ("T1", "45300"): "0",
                 ("T1", "43500"): "22926.39", ("T1", "48500"): "6526.39"})
    assert out["not_worked_out"] == []


def test_the_oas_clawback_takes_off_the_ei_repaid_and_what_was_already_recovered():
    """68. A pension of $70,000, OAS $8,720, CPP $9,800, EI regular benefits $10,000: 98,520. EI to repay 30% of
    10,000 = 3,000; OAS (98,520 - 3,000 - 93,454) x 15% = 309.90; together 3,309.90. With $8,600 of the OAS already
    recovered (box 20), only 120 is left to repay: 3,120."""
    slips = [_slip(1, "T4A", 70000, issuer="Pension Plan"), _slip(2, "T4A-P", 9800, issuer="Service Canada"),
             _slip(3, "T4E", 10000, 0, "7: 30\n15: 10000", "Service Canada")]
    oas = _slip(4, "T4A-OAS", 8720, issuer="Service Canada")
    client = {"birth_date": "1957-05-01"}
    _, at = _calc({"marital_status": "single"}, [*slips, oas], client=client)
    _expect(at, {("T1", "23400"): "98520", ("T1", "23500"): "3309.90", ("T1", "23600"): "95210.10",
                 ("T1", "42200"): "3309.90"})
    _, at = _calc({"marital_status": "single"}, [*slips, {**oas, "boxes": "20: 8600"}], client=client)
    _expect(at, {("T1", "23500"): "3120.00"})
    # a 0% rate repays nothing
    _, at = _calc({"marital_status": "single"},
                  [*slips[:2], oas, _slip(3, "T4E", 10000, 0, "7: 0%\n15: 10000", "Service Canada")], client=client)
    _expect(at, {("T1", "23400"): "98520", ("T1", "23500"): "759.90"})


def test_a_single_parent_s_eligible_dependant_and_the_workers_benefit():
    """Single, three children 7 to 16, the eligible dependant with no income. T4 $32,000 (CPP 28,500 x 5.95% =
    1,695.75; EI 524.80), $2,000 deducted. Enhanced CPP 285; net income 31,715.

    Federal tax 31,715 x 14.5% = 4,598.68; credits 16,129 twice (lines 30000 and 30400), 1,410.75, 524.80 and 1,471 at
    14.5% are over it: nil. NS: 2,681.5653 + 1,208 x 14.95% = 2,862.16; credits (11,744 + 11,744 + 1,410.75 + 524.80)
    x 8.79% = 2,234.73; after 627.43; low-income reduction 300 + 300 + 165 x 2 (the dependant is not counted again) -
    5% x 16,715 = 94.25; NS tax 533.18. Workers benefit (family): the less of 27% x 29,000 and 2,813, less 15% x
    (31,715 - 30,639) = 161.40: 2,651.60. Refund 2,000 + 2,651.60 - 533.18 = 4,118.42."""
    ret = {"marital_status": "single", "children_7_to_16": 3, "eligible_dependant": True, "dependant_net_income": "0"}
    out, at = _calc(ret, [_slip(1, "T4", 32000, 2000, "16: 1695.75\n18: 524.80")])
    _expect(at, {("T1", "23600"): "31715.00", ("Schedule 1", "30000"): "16129", ("Schedule 1", "30400"): "16129",
                 ("T1", "42000"): "0", ("NS428", "58160"): "11744", ("NS428", "58840"): "2234.73",
                 ("NS428", "litr"): "94.25", ("T1", "42800"): "533.18", ("Schedule 6", "benefit"): "2651.60",
                 ("T1", "45300"): "2651.60", ("T1", "48400"): "4118.42"})
    assert out["not_worked_out"] == []
    out, at = _calc({**ret, "dependant_net_income": "20000"}, [_slip(1, "T4", 32000, 2000)])
    assert at.get(("Schedule 1", "30400"), D(0)) == 0 and at.get(("NS428", "58160"), D(0)) == 0
    out, at = _calc({**ret, "marital_status": "married", "spouse_net_income": "0"}, [_slip(1, "T4", 32000, 2000)])
    assert ("Schedule 1", "30400") not in at and any("needs no spouse" in n for n in out["notes"])
    out, at = _calc({**ret, "dependant_net_income": None}, [_slip(1, "T4", 32000, 2000)])
    assert ("Schedule 1", "30400") not in at
    assert any("line 30400 is not claimed" in r for r in out["reasons"])


def test_the_workers_benefit_for_a_single_person_and_a_couple():
    """Single, T4 $26,000: net 25,775, under the 26,855 at which it starts to shrink: the maximum 1,633. Married, T4
    $40,000 (net 39,635), the spouse working for $10,000: they work for less, so all 10,000 is not counted; adjusted
    family net income 39,635; 2,813 - 15% x 8,996 = 1,463.60."""
    _, at = _calc({"marital_status": "single"}, [_slip(1, "T4", 26000, 0, "16: 1338.75\n18: 426.40")])
    _expect(at, {("T1", "45300"): "1633"})
    couple = {"marital_status": "married", "spouse_net_income": "10000", "spouse_working_income": "10000"}
    pay = [_slip(1, "T4", 40000, 0, "16: 2171.75\n18: 656.00")]
    out, at = _calc(couple, pay)
    _expect(at, {("Schedule 6", "working-income"): "50000", ("Schedule 6", "secondary"): "10000",
                 ("Schedule 6", "family-net"): "39635.00", ("T1", "45300"): "1463.60"})
    assert any("only one of the couple" in n for n in out["notes"])
    out, at = _calc({**couple, "spouse_working_income": None}, [_slip(1, "T4", 20000)])
    assert ("T1", "45300") not in at and any("Canada workers benefit: the spouse's" in r for r in out["reasons"])
    # not for an 18-year-old alone, a full-time student without a child, or someone not resident all year
    young = {"birth_date": "2007-06-01"}
    _, at = _calc({"marital_status": "single"}, [_slip(1, "T4", 20000)], client=young)
    assert ("T1", "45300") not in at
    studying = _slip(2, "T2202", 6000, 0, "26: 8")
    _, at = _calc({"marital_status": "single"}, [_slip(1, "T4", 20000), studying])
    assert ("T1", "45300") not in at
    _, at = _calc({"marital_status": "single", "full_time_student": False}, [_slip(1, "T4", 20000), studying])
    assert at[("T1", "45300")] == D("1633")
    _, at = _calc({"marital_status": "single", "resident_all_year": False}, [_slip(1, "T4", 20000)])
    assert ("T1", "45300") not in at


def test_a_large_gain_brings_in_the_alternative_minimum_tax():
    """Single. T4 $50,000 (CPP 2,766.75; EI 820). A T5008: $600,000 for shares that cost $100,000: a gain of 500,000,
    half taxable. Total 300,000; enhanced CPP 465; net and taxable income 299,535.

    Regular: federal tax 73,619.78; credits (14,538 + 2,301.75 + 820 + 1,471) x 14.5% = 2,773.96; basic 70,845.82.
    T691: adjusted taxable income 299,535 + 250,000 (the untaxed half) + 465 / 2 = 549,767.50; over 177,882 at 20.5%:
    76,236.53; less half of 2,773.96: minimum 74,849.55, which is more: line 41700, and 4,003.73 of additional tax,
    57.5% of it (2,302.14) on Nova Scotia's. NS tax 53,765.08 - (11,744 + 2,301.75 + 820) x 8.79% = 1,306.70, plus
    2,302.14: 54,760.52. Payable 129,610.07."""
    slips = [_slip(1, "T4", 50000, 9000, "16: 2766.75\n18: 820.00"),
             _slip(2, "T5008", 600000, 0, "20: 100000", "Wealthsimple")]
    out, at = _calc({"marital_status": "single"}, slips)
    _expect(at, {("T1", "26000"): "299535.00", ("Schedule 1", "40400"): "73619.78",
                 ("Schedule 1", "33800"): "2773.96", ("T691", "adjusted"): "549767.50",
                 ("T691", "minimum"): "74849.55", ("T691", "basic-tax"): "70845.82", ("T691", "carryover"): "4003.73",
                 ("T1", "41700"): "74849.55", ("T1", "42000"): "74849.55", ("NS428", "minimum-tax"): "2302.14",
                 ("T1", "42800"): "54760.52", ("T1", "43500"): "129610.07"})
    assert any(r.startswith("The alternative minimum tax applies") for r in out["reasons"])
    assert out["not_worked_out"] == []
    # last year's minimum tax is carried over by the reviewer
    out, _ = _calc({"marital_status": "single"}, slips[:1],
                   last={"lines": [{"schedule": "T691", "line": "carryover", "amount": D("100")}]})
    assert any("line 40427" in r for r in out["reasons"])


def test_a_professional_and_a_salesperson_are_on_their_own_lines():
    ret = {"marital_status": "single", "self_employed": True, "office_area": "150", "home_area": "1500",
           "vehicle_business_km": 6000, "vehicle_total_km": 20000,
           "opening_ucc": [{"schedule": "business", "class": "8", "ucc": D("5000")}]}
    out, at = _calc({**ret, "business_income_type": "professional"}, [], [SELF_EMPLOYED])
    _expect(at, {("T1", "13699"): "85000", ("T1", "13700"): "72150.00", ("T1", "13500"): "0",
                 ("T1", "15000"): "72150.00", ("Schedule 8", "se-cpp"): "8068.20", ("T1", "23600"): "67369.90"})
    assert any(r.startswith("A professional:") for r in out["reasons"])
    out, at = _calc({**ret, "business_income_type": "commission"}, [], [SELF_EMPLOYED])
    _expect(at, {("T1", "13899"): "85000", ("T1", "13900"): "72150.00", ("T1", "23600"): "67369.90"})
    out, _ = _calc(ret, [], [SELF_EMPLOYED])
    assert any("worked out as a business, on line 13500" in n for n in out["notes"])


def test_each_car_over_the_limit_is_a_class_10_1_of_its_own():
    """Two class 10.1 cars at the start (30,000 and 20,000: 30% each, 9,000 and 6,000) and a third bought for $60,000
    on May 1, 2025 in two payments: counted to 38,000 and 14% HST, 43,320, at 45%: 19,494."""
    ret = {"marital_status": "single", "self_employed": True,
           "opening_ucc": [{"schedule": "business", "class": "10.1", "ucc": D("30000")},
                           {"schedule": "business", "class": "10.1", "ucc": D("20000")}]}
    bought = _statement(("2025-03-01", "INVOICE", 100000, "sales"), ("2025-05-01", "DEPOSIT", -10000, "capital-10.1"),
                        ("2025-05-01", "STEELE BMW", -50000, "capital-10.1"))
    out, at = _calc({**ret, "vehicle_business_km": 10000, "vehicle_total_km": 10000}, [], [bought])
    assert [(r["class"], r["opening_ucc"], r["additions"], r["claim"]) for r in out["cca"]] == [
        ("10.1", D("30000"), D("0"), D("9000")), ("10.1", D("20000"), D("0"), D("6000")),
        ("10.1", D("0"), D("43320"), D("19494"))]
    assert at[("T2125", "9281")] == D("34494")
    assert any("2 payments on class 10.1" in r for r in out["reasons"])
    assert any("over class 10.1's limit" in r for r in out["reasons"])
    nxt, _ = _calc(ret, [], [_statement(("2025-03-01", "INVOICE", 1000, "sales"))], last={"cca": out["cca"]})
    assert [r["opening_ucc"] for r in nxt["cca"]] == [D("30000"), D("20000")]  # the client's openings come first
    nxt, _ = _calc({**ret, "opening_ucc": []}, [], [_statement(("2025-03-01", "INVOICE", 1000, "sales"))],
                   last={"cca": out["cca"]})
    assert [r["opening_ucc"] for r in nxt["cca"]] == [D("21000"), D("14000"), D("23826")]


def test_a_t4e_s_repayment_rate_is_read_and_a_po_box_is_not():
    got = mod.read_slip("T4E Statement of Employment Insurance and Other Benefits 2025\nIssuer: Service Canada\n"
                        "P.O. Box 7, Halifax NS\nBox 14: 14,000.00\nBox 15: 14,000.00\nBox 22: 1,400.00")
    assert "7" not in mod.parse_boxes(got["boxes"])
    got = mod.read_slip("T4E 2025\nIssuer: Service Canada\nBox 7: 30%\nBox 14: 14000\nBox 15: 14000")
    assert mod.parse_boxes(got["boxes"])["7"] == D("30")


@pytest.mark.parametrize("ret, slips, said", [
    ({"province_dec31": "other"}, [], "Lived outside Nova Scotia"),
    ({"moved_province": True}, [], "Moved between provinces"),
    ({"resident_all_year": False}, [], "Not resident in Canada all year"),
    ({"foreign_income": True}, [], "Foreign income"),
    ({"sold_property": True}, [], "Property sold in the year"),
    ({"pension_split": True}, [], "Pension income split"),
    ({"marital_status": "single", "children_under_7": 1}, [], "A single parent"),
    ({"marital_status": "single", "eligible_dependant": True, "dependant_special": True}, [],
     "support paid, custody shared or an impairment"),
    ({}, [_slip(2, "T4E", 20000, 0, "15: 20000")], "repayment rate (box 7) is not read as 30% or 0%"),
    ({}, [_slip(2, "T4E", 20000, 0, "7: 30%")], "regular benefits (box 15) are not read"),
    ({}, [_slip(2, "T4A-OAS", 9000, 0, "21: 5000"), _slip(3, "T4A", 40000)], "line 25000 allows only part"),
    ({"marital_status": "single"}, [_slip(2, "T5008", 600000, 0, "20: 100000"),
                                    {**_slip(3, "NOA", 0, 0, "capital_losses: 20000"), "year": 2024}],
     "Net capital losses of other years claimed where the minimum tax"),
    ({"self_employed": True}, [], "Self-employed, with no business statements"),
    ({"rental": True}, [], "Rents out property, with no rental statements"),
    ({}, [_slip(2, "T5008", 24000)], "has no cost (box 20)"),
    ({}, [_slip(2, "childcare", 7400)], "Childcare of $7,400.00 with no children's ages"),
    ({}, [_slip(2, "T5", 300, 0, "15: 120")], "has foreign income or tax (box 15)"),
    ({}, [_slip(2, "T4A", 30000, 0, "20: 30000")], "Self-employment income on slips"),
])
def test_what_the_calculation_does_not_work_out_it_says(ret, slips, said):
    out, _ = _calc({"marital_status": "married", "spouse_net_income": "0", **ret},
                   [_slip(1, "T4", 64500, 12400), *slips])
    assert any(said in n for n in out["not_worked_out"]), out["not_worked_out"]


def test_a_statement_not_categorised_yet_holds_the_schedules_back():
    waiting = {**_statement(("2025-03-01", "INVOICE", 1000, "sales")), "status": "received"}
    out, _ = _calc({"self_employed": True}, [], [waiting])
    assert any("not categorised yet" in n for n in out["not_worked_out"])


def test_the_rrsp_is_deducted_up_to_the_limit_and_without_one_it_is_a_reason():
    slips = [_slip(1, "T4", 64500, 12400), _slip(2, "RRSP", 6000, issuer="RBC")]
    out, at = _calc({"rrsp_limit": "4000"}, slips)
    assert at[("T1", "20800")] == D("4000")
    assert any("over the deduction limit" in n for n in out["notes"])
    out, at = _calc({}, slips)
    assert ("T1", "20800") not in at or at[("T1", "20800")] == 0
    assert any(r.startswith("RRSP contributions of $6,000.00 not deducted") for r in out["reasons"])
    # last year's notice of assessment gives the limit
    noa = {**_slip(3, "NOA", 0, 0, "rrsp_limit: 7000"), "year": 2024}
    _, at = _calc({}, [*slips, noa])
    assert at[("T1", "20800")] == D("6000")


def test_an_estimate_is_never_made_with_another_year_s_rates_or_without_an_amount():
    slip = [_slip(1, "T4", 64500, 12400)]
    assert mod.estimate(slip, 2025, _rates(2025))["net_refund"] == D("-442.82")
    with pytest.raises(ValueError, match="no 2025 rates"):
        mod.estimate(slip, 2025, _rates(2024))
    rates = _rates(2025)
    rates["federal"] = {**rates["federal"], "amounts": [a for a in rates["federal"]["amounts"]
                                                        if a["name"] != "age_amount"]}
    with pytest.raises(ValueError, match=r"income-tax federal \(amounts: age_amount\)"):
        mod.estimate(slip, 2025, rates)


def test_the_1_15_upgrade_adds_the_years_amounts_and_corrects_the_2025_federal_rate(monkeypatch):
    """A firm on 1.14 has its rates without the year's other amounts, and 2025's federal lowest rate at 15%: the
    upgrade adds each amount a rate lacks (keeping one the firm entered), corrects that rate and its first bracket,
    and changes nothing the second time."""
    monkeypatch.setenv("PRACTICEHUB_SECRET", "test-secret")

    def as_1_14(hub):
        hub.install(PACK)
        for row in hub.pack.module.SEED_RATES:
            row = {k: v for k, v in row.items() if k != "amounts"}
            if (row["kind"], row["jurisdiction"], row.get("year")) == ("income-tax", "federal", 2025):
                row["rate"] = D("0.15")
                row["brackets"] = [{**b, "rate": D("0.15")} if b["over"] == 0 else b for b in row["brackets"]]
                row["amounts"] = [{"name": "age_amount", "value": D("9100")}]  # the firm's own figure
            hub.create_record(IMPORTER, "TaxRate", row)
    hub = snapshot_hub("accounting_office_rates_1_14", PACK, as_1_14)
    hub.db.set_setting("pack_upgrades_done", [u for u in hub.pack.upgrades if u != "1.15-rates-amounts"])
    (got,) = hub.run_pack_upgrades()
    seeded = sum(len(r.get("amounts") or []) for r in mod.SEED_RATES)
    assert got == {"upgrade": "1.15-rates-amounts", "amounts_added": seeded - 1, "rates_corrected": 1,
                   "rates_made": 0}
    fed = next(r for r in hub.records.search("TaxRate", limit=None)
               if (r["kind"], r["jurisdiction"], r.get("year")) == ("income-tax", "federal", 2025))
    assert D(fed["rate"]) == D("0.145") and D(fed["brackets"][0]["rate"]) == D("0.145")
    assert D(fed["brackets"][1]["rate"]) == D("0.205")
    assert mod._amt(fed, "age_amount") == D("9100")  # kept as the firm had it
    assert mod.missing_rates(mod.tax_rates(hub, 2025)) == [] and mod.missing_rates(mod.tax_rates(hub, 2024)) == []
    assert hub.run_pack_upgrades() == []


def _new_in_116(name):
    minimum_tax = name.startswith("amt_") and name != "amt_exemption"  # 1.15 had the exemption
    return name == "ei_repayment_rate" or name.startswith("cwb_") or minimum_tax


def test_the_1_16_upgrade_adds_the_amounts_of_the_benefit_the_minimum_tax_and_the_ei_repayment(monkeypatch):
    """A firm on 1.15 has its rates without what 1.16 works with: the upgrade adds each such amount, and no other
    rate is changed; the second time nothing is."""
    monkeypatch.setenv("PRACTICEHUB_SECRET", "test-secret")

    def as_1_15(hub):
        hub.install(PACK)
        for row in hub.pack.module.SEED_RATES:
            row = dict(row)
            if row.get("amounts"):
                row["amounts"] = [a for a in row["amounts"] if not _new_in_116(a["name"])]
            hub.create_record(IMPORTER, "TaxRate", row)
    hub = snapshot_hub("accounting_office_rates_1_15", PACK, as_1_15)
    hub.db.set_setting("pack_upgrades_done", [u for u in hub.pack.upgrades if u != "1.16-rates-amounts"])
    assert mod.missing_rates(mod.tax_rates(hub, 2025))
    (got,) = hub.run_pack_upgrades()
    new = sum(_new_in_116(a["name"]) for r in mod.SEED_RATES for a in r.get("amounts") or [])
    assert new and got == {"upgrade": "1.16-rates-amounts", "amounts_added": new, "rates_corrected": 0,
                           "rates_made": 0}
    assert mod.missing_rates(mod.tax_rates(hub, 2025)) == [] and mod.missing_rates(mod.tax_rates(hub, 2024)) == []
    assert hub.run_pack_upgrades() == []
