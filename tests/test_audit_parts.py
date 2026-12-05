"""Accounting office 1.25 (an audit): the pure parts of lib/audit.py, each tested by hand-worked figures.

Everything here calls the audit module's functions with synthetic dicts: materiality levels, the samples (monetary
unit and random, from a seed), what a sample projects, the journal-entry criteria, the misstatement totals and their
weighing against materiality, the report's forms and the letters. No record is read or written. Every expected figure
is worked in a comment next to it, in Decimal (money is never a float).

The sampling seeds are drawn as ``sha256(f"{seed}:{i}")``, its first eight bytes as a big-endian integer, taken modulo
``n``. Worked by hand from the digests:

    seed 1:  i=0 -> 11990938716539812860   i=1 -> 15471431920398990283   i=2 -> 7438520176602755083
             i=3 -> 9652040389593855171
    seed 7:  i=0 -> 17725994237439495539   i=1 -> 15537646209016443107   i=2 -> 10200269931119163660
             i=3 -> 1232913860685451959
"""

from datetime import date
from decimal import Decimal

import pytest

from conftest import acct

from test_accounting_office import firm  # noqa: F401 - firm is a fixture: the accounting firm's hub

D = Decimal


@pytest.fixture
def aud(firm):  # noqa: F811
    return acct(firm).lib.audit


# ======================================================================================= 1. materiality levels
def test_levels_default_to_75_and_5_percent_of_materiality(aud):
    # 930 x 75 / 100 = 697.50 performance;  930 x 5 / 100 = 46.50 trivial
    got = aud.levels(930, None, None)
    assert got == {"performance_percent": D(75), "performance_materiality": D("697.50"),
                   "trivial_percent": D(5), "trivial": D("46.50")}
    assert isinstance(got["performance_materiality"], D) and isinstance(got["trivial"], D)
    # the same from a Decimal or a string, and with the default left out
    assert aud.levels(D("930.00")) == got
    assert aud.levels("930") == got


def test_levels_with_chosen_shares(aud):
    # 60%: 930 x 60 / 100 = 558.00;  3%: 930 x 3 / 100 = 27.90
    got = aud.levels(930, 60, 3)
    assert got == {"performance_percent": D(60), "performance_materiality": D("558.00"),
                   "trivial_percent": D(3), "trivial": D("27.90")}
    # only one share chosen: the other is the default (performance 50: 465.00; trivial stays 5: 46.50)
    got = aud.levels(930, 50, None)
    assert (got["performance_materiality"], got["trivial"]) == (D("465.00"), D("46.50"))
    assert (got["performance_percent"], got["trivial_percent"]) == (D(50), D(5))


def test_levels_with_no_materiality_have_no_amounts(aud):
    got = aud.levels(None, 60, 3)
    assert got == {"performance_percent": D(60), "performance_materiality": None,
                   "trivial_percent": D(3), "trivial": None}
    # the shares are the defaults too where none is chosen
    got = aud.levels(None)
    assert got == {"performance_percent": D(75), "performance_materiality": None,
                   "trivial_percent": D(5), "trivial": None}
    assert aud.levels("")["performance_materiality"] is None


def test_levels_round_to_the_cent_half_up(aud):
    # 10.10 x 75 / 100 = 7.575 -> 7.58;   10.10 x 5 / 100 = 0.505 -> 0.51 (half up: half-even would say 0.50)
    got = aud.levels(D("10.10"))
    assert (got["performance_materiality"], got["trivial"]) == (D("7.58"), D("0.51"))
    # 150.01 x 50 / 100 = 75.005 -> 75.01 (half-even would say 75.00);   150.01 x 5 / 100 = 7.5005 -> 7.50
    got = aud.levels(D("150.01"), 50, 5)
    assert (got["performance_materiality"], got["trivial"]) == (D("75.01"), D("7.50"))
    # 100.03 x 75 / 100 = 75.0225 -> 75.02 (below the half stays down)
    assert aud.levels(D("100.03"))["performance_materiality"] == D("75.02")


# ============================================================================================== 2. sampling
# One population, in this order. Each amount in dollars (and cents); the interval is 100.00 = 10,000 cents.
#   B 40.00   A 250.00   C 30.00   D 55.00   E 20.00   F 99.99   G 100.00   H 10.00   I 60.00
# A (250.00) and G (100.00, equal to the interval) are at least the interval: tested in full ("top").
# The rest, in order, with the monetary units each covers (cumulative cents, [from, to)):
#   B 4,000 [0, 4000)   C 3,000 [4000, 7000)   D 5,500 [7000, 12500)   E 2,000 [12500, 14500)
#   F 9,999 [14500, 24499)   H 1,000 [24499, 25499)   I 6,000 [25499, 31499)        (31,499 cents in all)
# Population: 40 + 250 + 30 + 55 + 20 + 99.99 + 100 + 10 + 60 = 664.99, nine items, two of them top.
def _population():
    amounts = [("B", "40.00"), ("A", "250.00"), ("C", "30.00"), ("D", "55.00"), ("E", "20.00"), ("F", "99.99"),
               ("G", "100.00"), ("H", "10.00"), ("I", "60.00")]
    return [{"item": n, "account": "1000 Cash", "amount": D(a)} for n, a in amounts]


def _names(sel):
    return [r["item"] for r in sel["rows"]]


def test_the_draw_is_a_hash_of_the_seed_and_the_position(aud):
    # seed 1, i=0: 11990938716539812860 mod 10000 = 2860;  seed 7, i=0: 17725994237439495539 mod 10000 = 5539
    assert aud._draw(1, 0, 10000) == 2860
    assert aud._draw(7, 0, 10000) == 5539
    # a draw is always below n (and n of 0 or 1 gives 0), and the same on every call
    assert all(0 <= aud._draw(1, i, 7) < 7 for i in range(20))
    assert aud._draw(1, 3, 1) == 0 and aud._draw(1, 3, 0) == 0
    assert aud._draw("1", 0, 10000) == aud._draw(1, 0, 10000)


def test_mus_seed_1_selects_the_items_the_start_lands_in(aud):
    # start = _draw(1, 0, 10000) = 2860 (11990938716539812860 mod 10000).  Positions: 2860, 12860, 22860, 32860.
    #   2860  is in B [0, 4000)           -> B
    #   12860 is in E [12500, 14500)      -> E
    #   22860 is in F [14500, 24499)      -> F
    #   32860 is past 31,499 cents        -> nothing
    # with the tops A and G, in the order given: B, A, E, F, G
    sel = aud.select(_population(), "mus", D("100.00"), 1)
    assert _names(sel) == ["B", "A", "E", "F", "G"]
    assert [r["why"] for r in sel["rows"]] == [
        "Selected at the interval", "Larger than the interval: tested in full", "Selected at the interval",
        "Selected at the interval", "Larger than the interval: tested in full"]
    assert (sel["population"], sel["count"], sel["top"], sel["size"]) == (D("664.99"), 9, 2, 5)
    # a row keeps what the item had
    assert sel["rows"][0] == {"item": "B", "account": "1000 Cash", "amount": D("40.00"),
                              "why": "Selected at the interval"}


def test_mus_seed_7_selects_other_items(aud):
    # start = 5539 (17725994237439495539 mod 10000).  Positions: 5539, 15539, 25539, 35539.
    #   5539  is in C [4000, 7000)        -> C
    #   15539 is in F [14500, 24499)      -> F
    #   25539 is in I [25499, 31499)      -> I      (H [24499, 25499) is just before it)
    #   35539 is past 31,499              -> nothing
    # with the tops, in order: A, C, F, G, I
    sel = aud.select(_population(), "mus", D("100.00"), 7)
    assert _names(sel) == ["A", "C", "F", "G", "I"]
    whys = {r["item"]: r["why"] for r in sel["rows"]}
    assert whys == {"A": "Larger than the interval: tested in full", "G": "Larger than the interval: tested in full",
                    "C": "Selected at the interval", "F": "Selected at the interval", "I": "Selected at the interval"}
    assert (sel["population"], sel["count"], sel["top"], sel["size"]) == (D("664.99"), 9, 2, 5)


def test_mus_is_reproducible_and_a_different_seed_has_a_different_start(aud):
    one = aud.select(_population(), "mus", D("100.00"), 1)
    again = aud.select(_population(), "mus", D("100.00"), 1)
    assert one == again
    # the start 2860 against 5539: so not the same sample
    assert aud._draw(1, 0, 10000) != aud._draw(7, 0, 10000)
    assert _names(one) != _names(aud.select(_population(), "mus", D("100.00"), 7))
    # the seed as text is the same seed
    assert aud.select(_population(), "mus", D("100.00"), "1") == one


def test_mus_item_just_below_the_interval_is_not_top_and_one_at_it_is(aud):
    # 99.99 is 9,999 cents: below 10,000, so F is in the units; 100.00 is 10,000: top
    sel = aud.select(_population(), "mus", D("100.00"), 1)
    why = {r["item"]: r["why"] for r in sel["rows"]}
    assert why["F"] == "Selected at the interval" and why["G"].startswith("Larger than the interval")
    # at an interval of 99.99 both F and G are top: A (250.00), F (99.99), G (100.00)
    sel = aud.select(_population(), "mus", D("99.99"), 1)
    assert sel["top"] == 3
    assert {r["item"] for r in sel["rows"] if r["why"].startswith("Larger")} == {"A", "F", "G"}


def test_mus_with_only_big_items_tests_them_all_and_nothing_else(aud):
    items = [{"item": "X", "amount": D("500.00")}, {"item": "Y", "amount": D("100.00")}]
    sel = aud.select(items, "mus", D("100.00"), 5)
    assert _names(sel) == ["X", "Y"] and (sel["top"], sel["size"], sel["population"]) == (2, 2, D("600.00"))


def test_an_empty_population_or_no_interval_selects_nothing(aud):
    empty = aud.select([], "mus", D("100.00"), 1)
    assert empty == {"rows": [], "population": D("0.00"), "count": 0, "top": 0, "size": 0}
    assert aud.select([], "random", D("100.00"), 1) == empty
    # no interval: the population and count are reported, no row is chosen
    for none in (None, 0, D("0")):
        for method in ("mus", "random"):
            sel = aud.select(_population(), method, none, 1)
            assert sel == {"rows": [], "population": D("664.99"), "count": 9, "top": 0, "size": 0}


# Random selection, the same nine items and the interval 100.00.  The rest (indexes in order):
#   0 B 40.00   1 C 30.00   2 D 55.00   3 E 20.00   4 F 99.99   5 H 10.00   6 I 60.00        sum 314.99
# size = ceil(314.99 / 100.00) = ceil(3.1499) = 4.   The draw is a partial shuffle: for k = 0..3,
#   j = k + _draw(seed, k, 7 - k), and indexes k and j trade places; the first four then are the sample.
def test_random_seed_1_pins_its_rows(aud):
    # seed 1: k=0: 11990938716539812860 mod 7 = 5 -> j=5: [5,1,2,3,4,0,6]
    #         k=1: 15471431920398990283 mod 6 = 1 -> j=2: [5,2,1,3,4,0,6]
    #         k=2: 7438520176602755083  mod 5 = 3 -> j=5: [5,2,0,3,4,1,6]
    #         k=3: 9652040389593855171  mod 4 = 3 -> j=6: [5,2,0,6,4,1,3]     first four 5,2,0,6 -> sorted 0,2,5,6
    # = B, D, H, I; with the tops A and G, in the order given: B, A, D, G, H, I
    sel = aud.select(_population(), "random", D("100.00"), 1)
    assert _names(sel) == ["B", "A", "D", "G", "H", "I"]
    assert [r["why"] for r in sel["rows"]] == ["Drawn at random", "Larger than the interval: tested in full",
                                              "Drawn at random", "Larger than the interval: tested in full",
                                              "Drawn at random", "Drawn at random"]
    assert (sel["population"], sel["count"], sel["top"], sel["size"]) == (D("664.99"), 9, 2, 6)


def test_random_seed_7_pins_other_rows_and_is_reproducible(aud):
    # seed 7: k=0: 17725994237439495539 mod 7 = 0 -> j=0: [0,1,2,3,4,5,6]
    #         k=1: 15537646209016443107 mod 6 = 5 -> j=6: [0,6,2,3,4,5,1]
    #         k=2: 10200269931119163660 mod 5 = 0 -> j=2: [0,6,2,3,4,5,1]
    #         k=3: 1232913860685451959  mod 4 = 3 -> j=6: [0,6,2,1,4,5,3]     first four 0,6,2,1 -> sorted 0,1,2,6
    # = B, C, D, I; with the tops, in order: B, A, C, D, G, I
    sel = aud.select(_population(), "random", D("100.00"), 7)
    assert _names(sel) == ["B", "A", "C", "D", "G", "I"]
    assert sel["size"] == 6 and sel["top"] == 2
    assert aud.select(_population(), "random", D("100.00"), 7) == sel
    assert _names(sel) != _names(aud.select(_population(), "random", D("100.00"), 1))


def test_random_sample_is_distinct_items_and_always_holds_the_big_ones(aud):
    for seed in range(1, 40):
        sel = aud.select(_population(), "random", D("100.00"), seed)
        names = _names(sel)
        assert len(names) == len(set(names))                       # distinct
        assert {"A", "G"} <= set(names)                            # at or over the interval: always in
        assert sum(r["why"] == "Drawn at random" for r in sel["rows"]) == 4   # ceil(3.1499) drawn of the seven
        assert names == [n for n in "BACDEFGHI" if n in names]     # in the order given


def test_random_sample_size_is_capped_at_the_items_there_are(aud):
    # three of 9.99 at the interval 10.00: 29.97 / 10.00 = 2.997 -> 3, the three there are: all drawn
    items = [{"item": f"R{i}", "amount": D("9.99")} for i in range(3)]
    sel = aud.select(items, "random", D("10.00"), 3)
    assert _names(sel) == ["R0", "R1", "R2"] and sel["size"] == 3 and sel["top"] == 0
    # two of 9.99 and one of 0.02: 20.00 / 10.00 = 2 exactly -> two of the three
    items = [{"item": "a", "amount": D("9.99")}, {"item": "b", "amount": D("9.99")}, {"item": "c", "amount": D("0.02")}]
    assert aud.select(items, "random", D("10.00"), 3)["size"] == 2
    # nothing but big items: none to draw
    big = [{"item": "x", "amount": D("500.00")}]
    assert _names(aud.select(big, "random", D("100.00"), 9)) == ["x"]


def test_sample_interval_is_performance_over_the_assurance_factor(aud):
    # 697.50 / 2.3 = 303.2608... -> 303.26 (moderate);  / 3.0 = 232.50 (high);  / 1.6 = 435.9375 -> 435.94 (low)
    assert aud.sample_interval(D("697.50"), aud.assurance_factor("moderate")) == D("303.26")
    assert aud.sample_interval(D("697.50"), aud.assurance_factor("high")) == D("232.50")
    assert aud.sample_interval(D("697.50"), aud.assurance_factor("low")) == D("435.94")
    assert aud.assurance_factor(None) == D("2.3") and aud.assurance_factor("unknown") == D("2.3")
    assert aud.sample_interval(None, D("2.3")) is None and aud.sample_interval(0, D("2.3")) is None
    # never below a cent
    assert aud.sample_interval(D("0.01"), D("3.0")) == D("0.01")


# ============================================================================================== 3. projection
def _tested(amount, difference=None, result=None):
    return {"amount": D(amount), "difference": None if difference is None else D(difference), "result": result}


def test_projection_by_monetary_unit(aud):
    # interval 100.00.  Items below it project their tainting (difference / amount) x interval, less what was found:
    #   40.00 overstated 10.00:  10/40 = 0.25 x 100.00 = 25.00;  25.00 - 10.00 = 15.00 more, over
    #   50.00 understated 5.00:   5/50 = 0.10 x 100.00 = 10.00;  10.00 -  5.00 =  5.00 more, under
    #   250.00 (top) overstated 30.00: projects nothing, but is found:  found over 10 + 30 = 40.00
    #   60.00 agrees; 80.00 says "agrees" with a difference written (not counted)
    rows = [_tested("40.00", "10.00", "differs"), _tested("50.00", "-5.00", "differs"),
            _tested("250.00", "30.00", "differs"), _tested("60.00", None, "agrees"),
            _tested("80.00", "7.00", "agrees")]
    assert aud.project(rows, "mus", D("100.00"), D("5000.00")) == {
        "over": D("15.00"), "under": D("5.00"), "found_over": D("40.00"), "found_under": D("5.00")}


def test_projection_by_monetary_unit_keeps_over_and_under_separate(aud):
    # two overstated items: 20.00 over 1.00 -> 0.05 x 100 = 5.00 - 1.00 = 4.00;  80.00 over 4.00 -> 0.05 x 100 = 5.00
    # - 4.00 = 1.00: over 5.00.  One understated: 25.00 under 5.00 -> 0.20 x 100 = 20.00 - 5.00 = 15.00 under.
    # Never netted: over 5.00 and under 15.00
    rows = [_tested("20.00", "1.00", "differs"), _tested("80.00", "4.00", "differs"),
            _tested("25.00", "-5.00", "differs")]
    got = aud.project(rows, "mus", D("100.00"), D("1000.00"))
    assert (got["over"], got["under"]) == (D("5.00"), D("15.00"))
    assert (got["found_over"], got["found_under"]) == (D("5.00"), D("5.00"))


def test_an_item_at_the_interval_projects_nothing_by_monetary_unit(aud):
    # 100.00 is at the interval: top; its 8.00 is found and not projected.  99.99 is below it: 8.00 / 99.99 x 100.00 =
    # 8.0008... -> 8.00 (to the cent), less 8.00 = 0.00
    assert aud.project([_tested("100.00", "8.00", "differs")], "mus", D("100.00"), D("900.00")) == {
        "over": D("0.00"), "under": D("0.00"), "found_over": D("8.00"), "found_under": D("0.00")}
    got = aud.project([_tested("99.99", "8.00", "differs")], "mus", D("100.00"), D("900.00"))
    assert got["over"] == D("0.00") and got["found_over"] == D("8.00")
    # a bigger difference on 99.99: 50.00 / 99.99 x 100 = 50.005 -> 50.01; less 50.00 = 0.01
    assert aud.project([_tested("99.99", "50.00", "differs")], "mus", D("100.00"), D("900.00"))["over"] == D("0.01")


def test_projection_with_nothing_wrong_or_no_interval_is_zero(aud):
    zero = {"over": D("0.00"), "under": D("0.00"), "found_over": D("0.00"), "found_under": D("0.00")}
    rows = [_tested("40.00", None, "agrees"), _tested("60.00", None, "agrees")]
    assert aud.project(rows, "mus", D("100.00"), D("1000.00")) == zero
    assert aud.project(rows, "random", D("100.00"), D("1000.00")) == zero
    assert aud.project([_tested("40.00", "10.00", "differs")], "mus", None, D("1000.00")) == {
        "over": D(0), "under": D(0), "found_over": D(0), "found_under": D(0)}
    assert aud.project([], "mus", D("100.00"), D("0")) == zero


def test_projection_by_random_selection_applies_the_sample_s_rate_to_what_is_left(aud):
    # interval 100.00, population 1,000.00.  Tested: the top 250.00 (30.00 over: found, projects nothing), and the small
    # items 40.00 (4.00 over), 60.00 (agrees), 50.00 (2.00 under), 50.00 (agrees): their amounts 40+60+50+50 = 200.00.
    # What is left of the population after the top item: 1,000.00 - 250.00 = 750.00.
    #   over:  4.00 / 200.00 = 0.02 x 750.00 = 15.00;  less the 4.00 found = 11.00
    #   under: 2.00 / 200.00 = 0.01 x 750.00 =  7.50;  less the 2.00 found =  5.50
    #   found over: 4.00 + 30.00 = 34.00;  found under 2.00
    rows = [_tested("250.00", "30.00", "differs"), _tested("40.00", "4.00", "differs"),
            _tested("60.00", None, "agrees"), _tested("50.00", "-2.00", "differs"), _tested("50.00", None, "agrees")]
    assert aud.project(rows, "random", D("100.00"), D("1000.00")) == {
        "over": D("11.00"), "under": D("5.50"), "found_over": D("34.00"), "found_under": D("2.00")}


def test_projection_by_random_selection_needs_a_population_left_and_items_tested(aud):
    rows = [_tested("250.00", "30.00", "differs"), _tested("40.00", "4.00", "differs")]
    # the population is just the top item: 250.00 - 250.00 = 0 left, so nothing more is projected
    got = aud.project(rows, "random", D("100.00"), D("250.00"))
    assert (got["over"], got["found_over"]) == (D("0.00"), D("34.00"))
    # a top item alone found wrong: no small item tested, so no rate: nothing projected
    got = aud.project([_tested("250.00", "30.00", "differs")], "random", D("100.00"), D("1000.00"))
    assert (got["over"], got["found_over"]) == (D("0.00"), D("30.00"))


# ====================================================================================== 4. journal entries
YEAR_END = date(2025, 12, 31)
ACCOUNTS = [
    {"id": "cash", "number": "1000", "name": "Cash", "group": "cash"},
    {"id": "rev", "number": "4000", "name": "Sales", "group": "revenue"},
    {"id": "susp", "number": "9990", "name": "Suspense", "group": "suspense"},
    {"id": "loan", "number": "2900", "name": "Loan from shareholder", "group": "shareholder-loan"},
    {"id": "draw", "number": "3100", "name": "Drawings", "group": "drawings"},
    {"id": "once", "number": "6999", "name": "Sundry", "group": "expenses"},
]


def _entry(eid, when, amount, *, debit="cash", credit="rev", source="manual", posted=None, number=None,
           description="Sale"):
    """An entry: one debit and one credit line of ``amount``, dated ``when``, posted the same day unless said."""
    return {"id": eid, "date": when, "number": number, "description": description, "source": source,
            "posted_on": posted or when,
            "lines": [{"account": f"Account/{debit}", "debit": D(amount)},
                      {"account": f"Account/{credit}", "credit": D(amount)}]}


def _ordinary(n):
    """``n`` ordinary entries: Monday to Friday from March 3, 2025 (a Monday), 100.00 + 1.37 x i (never round), on cash and
    sales (each used in all of them), posted the day they are dated, all by 'ann'."""
    out = []
    for i in range(n):
        day = date.fromordinal(date(2025, 3, 3).toordinal() + 7 * (i // 5) + i % 5)
        assert day.weekday() < 5
        out.append(_entry(f"o{i}", day.isoformat(), D("100.00") + D("1.37") * i))
    return out


def _posters(entries, who="ann"):
    return {e["id"]: who for e in entries}


def _flag(entries, posters=None, **kw):
    """The flagged entries of ``entries`` by reference (every entry by 'ann' unless ``posters`` says)."""
    got = _flag.aud.je_flags(entries, ACCOUNTS, _posters(entries) if posters is None else posters, YEAR_END, **kw)
    return {f["entry"]: f for f in got}


@pytest.fixture(autouse=True)
def _bind(aud):
    _flag.aud = aud


def test_an_ordinary_entry_is_flagged_by_no_list(aud):
    base = _ordinary(24)
    assert aud.je_flags(base, ACCOUNTS, _posters(base), YEAR_END) == []
    # with a second poster who made a quarter of them: still none
    posters = {e["id"]: ("bob" if i % 4 == 0 else "ann") for i, e in enumerate(base)}
    assert aud.je_flags(base, ACCOUNTS, posters, YEAR_END) == []


def test_posted_after_the_year_end_for_an_entry_made_by_hand(aud):
    base = _ordinary(24)
    # dated Tuesday December 30, 2025, posted January 15, 2026 by hand: after December 31
    late = _entry("late", "2025-12-30", D("123.45"), posted="2026-01-15")
    got = _flag(base + [late])
    assert list(got) == ["JournalEntry/late"] and got["JournalEntry/late"]["why"] == ["Posted after the year end"]
    # the same posting day, by an import: not picked out
    imported = _entry("imp", "2025-12-30", D("123.45"), posted="2026-01-15", source="import")
    assert _flag(base + [imported]) == {}
    # posted on the year end itself: not after it;  a posting time after the day is read as the day
    assert _flag(base + [_entry("ye", "2025-12-30", D("123.45"), posted="2025-12-31")]) == {}
    assert _flag(base + [_entry("ye", "2025-12-30", D("123.45"), posted="2025-12-31T23:59:59")]) == {}
    one = _flag(base + [_entry("jan", "2025-12-30", D("123.45"), posted="2026-01-01T00:00:01")])
    assert one["JournalEntry/jan"]["why"] == ["Posted after the year end"]
    # an entry with no posting day cannot be flagged for it
    nopost = {**_entry("np", "2025-12-30", D("123.45")), "posted_on": None}
    assert _flag(base + [nopost]) == {}


def test_a_round_amount_is_a_multiple_of_a_thousand_at_the_floor(aud):
    base = _ordinary(24)
    # 1,000.00 (the floor) and 5,000.00 and 2,000.00 are round; 1,000.50 is not a multiple; 500.00 is below the floor
    # (and not a multiple); 1,500.00 is not a multiple of 1,000
    for amount, flagged in (("1000.00", True), ("5000.00", True), ("2000", True), ("1000.50", False),
                            ("500.00", False), ("1500.00", False), ("999.00", False), ("0.00", False)):
        got = _flag(base + [_entry("r", "2025-06-04", D(amount))])
        assert (("JournalEntry/r" in got) is flagged), amount
        if flagged:
            assert got["JournalEntry/r"]["why"] == ["Round amount"]
    # the entry's amount is the total of its debits
    two = {"id": "two", "date": "2025-06-04", "source": "manual", "posted_on": "2025-06-04", "description": "Split",
           "lines": [{"account": "Account/cash", "debit": D("600.00")}, {"account": "Account/rev", "debit": D("400.00")},
                     {"account": "Account/rev", "credit": D("1000.00")}]}
    assert _flag(base + [two])["JournalEntry/two"]["amount"] == D("1000.00")
    assert _flag(base + [two])["JournalEntry/two"]["why"] == ["Round amount"]


def test_the_round_floor_can_be_chosen(aud):
    base = _ordinary(24)
    # floor 3,500.00: 3,000.00 is a multiple of a thousand but under the floor; 4,000.00 is round
    mixed = base + [_entry("lo", "2025-06-04", D("3000.00")), _entry("hi", "2025-06-05", D("4000.00"))]
    got = _flag(mixed, round_floor=D("3500.00"))
    assert list(got) == ["JournalEntry/hi"]
    assert set(_flag(mixed)) == {"JournalEntry/lo", "JournalEntry/hi"}


def test_unusual_accounts_by_group(aud):
    base = _ordinary(24)
    # a line on a suspense, a shareholder loan or a drawings account is picked out, whatever its use; the reason names
    # the account by its number and name.  Each group's account is used by 2 entries so none is seldom used.
    for account, label in (("susp", "9990 Suspense"), ("loan", "2900 Loan from shareholder"),
                           ("draw", "3100 Drawings")):
        two = [_entry("u1", "2025-06-04", D("250.25"), debit=account), _entry("u2", "2025-06-05", D("250.25"),
                                                                                 debit=account)]
        got = _flag(base + two)
        assert set(got) == {"JournalEntry/u1", "JournalEntry/u2"}, account
        assert got["JournalEntry/u1"]["why"] == [f"Unusual account: {label}"]
    # the groups
    assert set(aud.UNUSUAL_GROUPS) >= {"suspense", "clearing", "shareholder-loan", "retained-earnings",
                                       "share-capital", "owner-capital", "drawings"}


def test_unusual_account_used_in_one_entry_only(aud):
    base = _ordinary(24)
    # 6999 Sundry (an expenses account) used in this one entry: seldom used
    got = _flag(base + [_entry("one", "2025-06-04", D("75.25"), debit="once")])
    assert got["JournalEntry/one"]["why"] == ["Unusual account: 6999 Sundry"]
    # used in two entries it is not (two lines of it in one entry count as one use, so it stays unusual)
    got = _flag(base + [_entry("t1", "2025-06-04", D("75.25"), debit="once"),
                        _entry("t2", "2025-06-05", D("75.25"), debit="once")])
    assert got == {}
    both = {**_entry("same", "2025-06-04", D("75.25")), "lines": [
        {"account": "Account/once", "debit": D("40.00")}, {"account": "Account/once", "debit": D("35.25")},
        {"account": "Account/rev", "credit": D("75.25")}]}
    assert _flag(base + [both])["JournalEntry/same"]["why"] == ["Unusual account: 6999 Sundry"]
    # a line on an account the books do not hold is not an unusual account
    ghost = _entry("ghost", "2025-06-04", D("75.25"), debit="missing")
    assert _flag(base + [ghost]) == {}


def test_weekend_by_weekday(aud):
    base = _ordinary(24)
    # December 27, 2025 is a Saturday, December 28 a Sunday; the 26th a Friday and the 29th a Monday
    assert (date(2025, 12, 26).weekday(), date(2025, 12, 27).weekday(), date(2025, 12, 28).weekday(),
            date(2025, 12, 29).weekday()) == (4, 5, 6, 0)
    for day, flagged in (("2025-12-26", False), ("2025-12-27", True), ("2025-12-28", True), ("2025-12-29", False)):
        got = _flag(base + [_entry("w", day, D("88.88"))])
        assert (("JournalEntry/w" in got) is flagged), day
        if flagged:
            assert got["JournalEntry/w"]["why"] == ["Weekend"]
    # a date held as a day, not text
    assert _flag(base + [_entry("w", date(2025, 12, 27), D("88.88"), posted=date(2025, 12, 27))]) != {}


def test_an_unusual_poster_made_fewer_than_five_percent_of_the_entries(aud):
    # 24 ordinary by ann and 1 by bob: 25 entries, 5% of 25 = 1.25; bob made 1 < 1.25: unusual
    base = _ordinary(24)
    extra = _entry("b1", "2025-06-04", D("66.66"))
    posters = {**_posters(base), "b1": "bob"}
    got = _flag(base + [extra], posters)
    assert list(got) == ["JournalEntry/b1"] and got["JournalEntry/b1"]["why"] == ["Unusual poster: bob"]
    # 19 by ann and 1 by bob: 20 entries, 5% = 1.00; 1 < 1.00 is false: not unusual (exactly a twentieth)
    base = _ordinary(19)
    posters = {**_posters(base), "b1": "bob"}
    assert _flag(base + [extra], posters) == {}
    # 20 by ann and 1 by bob: 21 entries, 5% = 1.05: unusual
    base = _ordinary(20)
    posters = {**_posters(base), "b1": "bob"}
    assert list(_flag(base + [extra], posters)) == ["JournalEntry/b1"]
    # one poster alone is never unusual, however few entries
    base = _ordinary(3)
    assert _flag(base, _posters(base)) == {}
    # an entry with no known poster is not flagged for it
    base = _ordinary(24)
    assert _flag(base + [extra], {**_posters(base)}) == {}


def test_an_entry_meeting_several_lists_gives_every_reason_in_order(aud):
    base = _ordinary(24)
    # Saturday December 27, 2025, posted by hand January 5, 2026; 5,000.00 (round); on the suspense account, used once;
    # posted by bob, 1 of 25 entries (1 < 1.25).  Reasons, in the order of the criteria: posted after, round,
    # unusual account, weekend, poster
    odd = _entry("odd", "2025-12-27", D("5000.00"), debit="susp", posted="2026-01-05", number="JE-77",
                 description="Year-end true-up")
    posters = {**_posters(base), "odd": "bob"}
    got = aud.je_flags(base + [odd], ACCOUNTS, posters, YEAR_END)
    assert got == [{"entry": "JournalEntry/odd", "amount": D("5000.00"),
                    "why": ["Posted after the year end", "Round amount", "Unusual account: 9990 Suspense", "Weekend",
                            "Unusual poster: bob"],
                    "account": "9990 Suspense", "item": "JE-77 2025-12-27 Year-end true-up"}]


def test_flagged_entries_keep_the_order_given_and_name_the_largest_line(aud):
    base = _ordinary(24)
    # the account named is that of the line with the largest amount (debit plus credit): the 700.00 line of Sales,
    # not the 300.00 line of Cash
    big = {"id": "big", "date": "2025-12-27", "source": "manual", "posted_on": "2025-12-27", "description": "Split",
           "lines": [{"account": "Account/cash", "debit": D("300.00")}, {"account": "Account/loan", "debit": D("400.00")},
                     {"account": "Account/rev", "credit": D("700.00")}]}
    other = _entry("w2", "2025-12-28", D("12.34"))
    got = aud.je_flags(base + [big, other], ACCOUNTS, _posters(base + [big, other]), YEAR_END)
    assert [g["entry"] for g in got] == ["JournalEntry/big", "JournalEntry/w2"]
    assert got[0]["account"] == "4000 Sales" and got[0]["amount"] == D("700.00")
    assert got[0]["why"] == ["Unusual account: 2900 Loan from shareholder", "Weekend"]
    # no number: "JE"
    assert got[1]["item"] == "JE 2025-12-28 Sale"


# ================================================================================================ 5. misstatements
def _m(amount, status, effect="overstated", kind="factual"):
    return {"amount": D(amount), "status": status, "effect": effect, "kind": kind}


def test_misstatement_totals_are_gross_and_exact(aud):
    ms = [
        _m("100.00", "corrected", "overstated", "factual"),         # corrected
        _m("250.50", "corrected", "understated", "judgemental"),    # corrected                  corrected = 350.50
        _m("400.00", "open", "overstated", "factual"),              # open, over, factual
        _m("80.00", "open", "understated", None),                   # open, under, kind left out: factual
        _m("300.25", "uncorrected", "understated", "judgemental"),  # uncorrected, under, judgemental
        _m("150.00", "uncorrected", "overstated", "projected"),     # uncorrected, over, projected
        _m("-60.00", "uncorrected", "overstated", "weird"),         # sign ignored; an unknown kind is factual
        _m("999.00", "withdrawn"),                                  # withdrawn: ignored
        _m("10.00", "withdrawn"),                                   # withdrawn and small: not counted as trivial either
        _m("20.00", "open"),                                        # below trivial 46.50: trivial
        _m("30.00", "corrected"),                                   # below trivial: trivial, not in corrected
    ]
    got = aud.misstatement_totals(ms, D("46.50"))
    # open 400.00 + 80.00 = 480.00;  uncorrected 300.25 + 150.00 + 60.00 = 510.25;  not corrected 990.25
    # over 400.00 + 150.00 + 60.00 = 610.00;  under 80.00 + 300.25 = 380.25 (610.00 + 380.25 = 990.25: never netted)
    # factual 400.00 + 80.00 + 60.00 = 540.00;  judgemental 300.25;  projected 150.00 (540.00 + 300.25 + 150.00 = 990.25)
    assert got == {"corrected": D("350.50"), "not_corrected": D("990.25"), "uncorrected": D("510.25"),
                   "open": D("480.00"), "over": D("610.00"), "under": D("380.25"), "factual": D("540.00"),
                   "judgemental": D("300.25"), "projected": D("150.00"), "trivial": 2}
    assert got["over"] + got["under"] == got["not_corrected"] == got["open"] + got["uncorrected"]
    assert got["factual"] + got["judgemental"] + got["projected"] == got["not_corrected"]
    assert got["over"] - got["under"] != got["not_corrected"]
    assert isinstance(got["trivial"], int)


def test_misstatement_totals_without_a_trivial_threshold_count_every_amount(aud):
    ms = [_m("20.00", "open"), _m("30.00", "corrected"), _m("0.01", "uncorrected", "understated")]
    got = aud.misstatement_totals(ms)
    # no threshold: 20.00 and 0.01 are not corrected (20.01), 30.00 corrected, none trivial
    assert (got["corrected"], got["not_corrected"], got["over"], got["under"], got["trivial"]) == (
        D("30.00"), D("20.01"), D("20.00"), D("0.01"), 0)
    assert aud.misstatement_totals([]) == {"corrected": D("0.00"), "not_corrected": D("0.00"),
                                           "uncorrected": D("0.00"), "open": D("0.00"), "over": D("0.00"),
                                           "under": D("0.00"), "factual": D("0.00"), "judgemental": D("0.00"),
                                           "projected": D("0.00"), "trivial": 0}


def test_trivial_threshold_is_inclusive_of_the_amount_itself(aud):
    # 46.49 is below 46.50: trivial and in no total;  46.50 is not below it: counted
    got = aud.misstatement_totals([_m("46.49", "open"), _m("46.50", "open")], D("46.50"))
    assert (got["not_corrected"], got["open"], got["trivial"]) == (D("46.50"), D("46.50"), 1)


def test_other_statuses_are_in_no_total(aud):
    got = aud.misstatement_totals([_m("500.00", "identified"), _m("500.00", None)], D("46.50"))
    assert got["not_corrected"] == D("0.00") and got["corrected"] == D("0.00") and got["trivial"] == 0


def test_evaluate_at_the_cent(aud):
    mat, perf = D("930.00"), D("697.50")
    for total, want in (("929.99", "close"), ("930.00", "material"), ("930.01", "material"), ("697.50", "close"),
                        ("697.49", "clear"), ("0.00", "clear"), ("5000.00", "material")):
        assert aud.evaluate(D(total), mat, perf) == want, total
    # no performance materiality: the total is clear until it is material
    assert aud.evaluate(D("929.99"), mat) == "clear" and aud.evaluate(D("930.00"), mat) == "material"
    # no materiality: close when it reaches performance, never material
    assert aud.evaluate(D("697.50"), None, perf) == "close" and aud.evaluate(D("9999.00"), None, perf) == "close"
    assert aud.evaluate(D("697.49"), None, perf) == "clear"
    # nothing set: clear;  amounts as strings or numbers are read
    assert aud.evaluate(D("100.00"), None) == "clear"
    assert aud.evaluate("930.00", "930", "697.50") == "material"
    # a zero materiality is not one
    assert aud.evaluate(D("1.00"), D("0"), D("0")) == "clear"


def test_a_projected_misstatement_can_be_what_pushes_the_total_to_materiality(aud):
    mat, perf = D("930.00"), D("697.50")
    base = [_m("400.00", "open", "overstated", "factual"), _m("200.00", "uncorrected", "understated", "judgemental")]
    # factual 400.00 + judgemental 200.00 = 600.00: below performance materiality 697.50: clear
    t = aud.misstatement_totals(base, D("46.50"))
    assert (t["not_corrected"], aud.evaluate(t["not_corrected"], mat, perf)) == (D("600.00"), "clear")
    # a projected 329.99 brings it to 929.99: close;  a projected 330.00 to 930.00: material
    t = aud.misstatement_totals(base + [_m("329.99", "uncorrected", "overstated", "projected")], D("46.50"))
    assert (t["not_corrected"], t["projected"], aud.evaluate(t["not_corrected"], mat, perf)) == (
        D("929.99"), D("329.99"), "close")
    t = aud.misstatement_totals(base + [_m("330.00", "uncorrected", "overstated", "projected")], D("46.50"))
    assert (t["not_corrected"], t["projected"], aud.evaluate(t["not_corrected"], mat, perf)) == (
        D("930.00"), D("330.00"), "material")
    # the same total with the 330.00 corrected instead is not in the total, and clear
    t = aud.misstatement_totals(base + [_m("330.00", "corrected", "overstated", "projected")], D("46.50"))
    assert (t["not_corrected"], t["corrected"], aud.evaluate(t["not_corrected"], mat, perf)) == (
        D("600.00"), D("330.00"), "clear")


# ================================================================================================= 6. the report
def test_report_standard_for_every_combination(aud):
    std = aud.report_standard
    # unmodified, plain: CAS 700 (the conclusion left out is unmodified; the basis left out is aspe)
    assert std({}) == "CAS 700"
    assert std({"conclusion": "unmodified"}) == "CAS 700"
    assert std({"conclusion": "unmodified", "basis": "aspe", "going_concern": "no-uncertainty"}) == "CAS 700"
    assert std({"conclusion": "unmodified", "emphasis_of_matter": "", "other_matter": None}) == "CAS 700"
    # a modified opinion: CAS 705, with or without an emphasis
    for form in ("qualified", "qualified-scope", "adverse", "disclaimer"):
        assert std({"conclusion": form}) == "CAS 705", form
        assert std({"conclusion": form, "emphasis_of_matter": "A note."}) == "CAS 705", form
        assert std({"conclusion": form, "other_matter": "Prior year.", "going_concern": "uncertainty",
                    "basis": "special-purpose"}) == "CAS 705", form
    # unmodified with a paragraph: CAS 706
    assert std({"conclusion": "unmodified", "emphasis_of_matter": "A lawsuit is pending."}) == "CAS 706"
    assert std({"conclusion": "unmodified", "other_matter": "The prior year was audited by another."}) == "CAS 706"
    assert std({"conclusion": "unmodified", "going_concern": "uncertainty"}) == "CAS 706"
    assert std({"conclusion": "unmodified", "basis": "special-purpose"}) == "CAS 706"
    assert std({"basis": "special-purpose"}) == "CAS 706"


FILE = {"year_end": "2025-12-31", "conclusion": "unmodified", "basis": "aspe"}
NAME = "Lighthouse Print Shop Ltd."
FRAME = "Canadian accounting standards for private enterprises"
FIRM_LINE = "the firm, Chartered Professional Accountants"  # with no practice named: the settings are the practice's


def _report(aud, corp=True, **more):
    return aud.audit_report({**FILE, **more}, NAME, corp)


def _in_order(text, *parts):
    at = -1
    for p in parts:
        nxt = text.find(p, at + 1)
        assert nxt > at, f"{p!r} is not after the one before it"
        at = nxt


def test_an_unmodified_report(aud):
    r = _report(aud)
    assert r.startswith("## Independent Auditor's Report\n\nTo the shareholders of Lighthouse Print Shop Ltd.")
    _in_order(r, "### Report on the Audit of the Financial Statements", "### Opinion", "We have audited the financial "
              "statements of Lighthouse Print Shop Ltd., which comprise the balance sheet as at December 31, 2025",
              "In our opinion, the accompanying financial statements present fairly, in all material respects, the "
              "financial position of Lighthouse Print Shop Ltd. as at December 31, 2025, and its financial "
              f"performance and its cash flows for the year then ended in accordance with {FRAME}.",
              "### Basis for Opinion", "We conducted our audit in accordance with Canadian generally accepted auditing "
              "standards.", "sufficient and appropriate to provide a basis for our opinion.",
              "### Responsibilities of Management and Those Charged with Governance for the Financial Statements",
              f"Management is responsible for the preparation and fair presentation of the financial statements in "
              f"accordance with {FRAME}", "### Auditor's Responsibilities for the Audit of the Financial Statements",
              "Our objectives are to obtain reasonable assurance", "- Identify and assess the risks of material "
              "misstatement", "- Evaluate the overall presentation", FIRM_LINE)
    assert r.endswith(FIRM_LINE)
    for absent in ("Emphasis", "Other Matter", "Material Uncertainty", "do not present fairly", "except for",
                   "Qualified", "Adverse", "Disclaimer", "We do not express an opinion", "qualified opinion"):
        assert absent not in r, absent
    # a corporation's statements: retained earnings, the Company
    assert "the statements of income, retained earnings and cash flows" in r and "independent of the Company" in r
    assert r.count("- ") >= 5


def test_a_sole_proprietor_s_report_is_to_the_owner(aud):
    r = _report(aud, corp=False)
    assert r.startswith("## Independent Auditor's Report\n\nTo the owner of Lighthouse Print Shop Ltd.")
    assert "To the shareholders" not in r
    assert "the statements of income, owner's equity and cash flows" in r and "retained earnings" not in r
    assert "independent of the business in accordance" in r and "the Company" not in r
    assert "Those charged with governance are responsible for overseeing the business's financial reporting" in r


def test_a_qualified_report_names_the_effects_and_gives_the_basis(aud):
    basis = "Inventory of $42,000 is not supported by a count."
    r = _report(aud, conclusion="qualified", modification_basis=f"  {basis}  ")
    _in_order(r, "### Qualified Opinion", "In our opinion, except for the effects of the matter described in the Basis "
              "for Qualified Opinion section of our report, the accompanying financial statements present fairly",
              "### Basis for Qualified Opinion", basis, "We conducted our audit", "for our qualified opinion.",
              "### Responsibilities of Management")
    assert "### Opinion" not in r.replace("### Qualified Opinion", "") and "possible effects" not in r
    assert "### Basis for Opinion" not in r and "We have audited the financial statements" in r


def test_a_qualified_scope_report_says_possible_effects(aud):
    r = _report(aud, conclusion="qualified-scope", modification_basis="We could not observe the count.")
    _in_order(r, "### Qualified Opinion", "except for the possible effects of the matter described in the Basis for "
              "Qualified Opinion", "### Basis for Qualified Opinion", "We could not observe the count.",
              "for our qualified opinion.")
    assert "except for the effects" not in r


def test_an_adverse_report(aud):
    r = _report(aud, conclusion="adverse", modification_basis="Subsidiaries are not consolidated.")
    _in_order(r, "### Adverse Opinion", "In our opinion, because of the significance of the matter discussed in the "
              "Basis for Adverse Opinion section of our report, the accompanying financial statements do not present "
              f"fairly, in all material respects, the financial position of {NAME} as at December 31, 2025",
              "### Basis for Adverse Opinion", "Subsidiaries are not consolidated.", "We conducted our audit",
              "for our adverse opinion.")
    assert "except for" not in r


def test_a_disclaimer_report_does_not_express_an_opinion(aud):
    r = _report(aud, conclusion="disclaimer", modification_basis="The records were destroyed.")
    _in_order(r, "### Disclaimer of Opinion", f"We were engaged to audit the financial statements of {NAME}",
              "We do not express an opinion on the accompanying financial statements.", "### Basis for Disclaimer of "
              "Opinion", "The records were destroyed.", "### Responsibilities of Management",
              "### Auditor's Responsibilities for the Audit of the Financial Statements",
              "we were not able to obtain sufficient appropriate audit evidence")
    for absent in ("We have audited", "We conducted our audit", "In our opinion", "Our objectives are to obtain",
                   "- Identify and assess"):
        assert absent not in r, absent


def test_a_modified_report_with_no_basis_written_shows_a_dash(aud):
    r = _report(aud, conclusion="qualified")
    _in_order(r, "### Basis for Qualified Opinion", "\n\n—\n\n", "We conducted our audit")


def test_a_going_concern_uncertainty_section(aud):
    r = _report(aud, going_concern="uncertainty",
                going_concern_note="Note 4 to the financial statements, which discloses the bank's demand loan.")
    _in_order(r, "### Basis for Opinion", "### Material Uncertainty Related to Going Concern",
              "We draw attention to Note 4 to the financial statements, which discloses the bank's demand loan. As "
              "stated in the note, these events or conditions indicate that a material uncertainty exists that may "
              "cast significant doubt on the Company's ability to continue as a going concern. Our opinion is not "
              "modified in respect of this matter.", "### Responsibilities of Management")
    # the other values: no section
    for value in ("no-uncertainty", "uncertainty-not-disclosed", "not-appropriate", None):
        assert "Material Uncertainty" not in _report(aud, going_concern=value)
    # a sole proprietor: "the business's ability"
    assert "doubt on the business's ability to continue" in _report(aud, corp=False, going_concern="uncertainty",
                                                                    going_concern_note="Note 4.")


def test_emphasis_of_matter_and_other_matter_paragraphs(aud):
    r = _report(aud, emphasis_of_matter="  Note 9 describes a lawsuit against the Company.  ",
                other_matter="The prior year's statements were audited by another firm.")
    _in_order(r, "### Basis for Opinion", "### Emphasis of Matter\n\nNote 9 describes a lawsuit against the Company."
              "\n\nOur opinion is not modified in respect of this matter.",
              "### Other Matter\n\nThe prior year's statements were audited by another firm.",
              "### Responsibilities of Management")
    only_other = _report(aud, other_matter="Another firm audited the prior year.")
    assert "### Other Matter" in only_other and "### Emphasis of Matter" not in only_other
    only_emphasis = _report(aud, emphasis_of_matter="A lawsuit.")
    assert "### Emphasis of Matter" in only_emphasis and "### Other Matter" not in only_emphasis
    # the three sit in the order going concern, emphasis, other
    both = _report(aud, going_concern="uncertainty", going_concern_note="Note 4.", emphasis_of_matter="E.",
                   other_matter="O.")
    _in_order(both, "### Material Uncertainty", "### Emphasis of Matter\n", "### Other Matter")


def test_a_special_purpose_basis_has_its_paragraph(aud):
    r = _report(aud, basis="special-purpose", intended_use="The bank that lends to the business.")
    special = "the basis of accounting described in Note 1 to the financial statements"
    _in_order(r, "### Opinion", f"In our opinion, the accompanying financial statements are prepared, in all material "
              f"respects, in accordance with {special}.", "### Basis for Opinion",
              "### Emphasis of Matter – Basis of Accounting",
              "We draw attention to the note to the financial statements that describes the basis of accounting. The "
              "financial statements are prepared for the bank that lends to the business. As a result, the financial "
              "statements may not be suitable for another purpose. Our opinion is not modified in respect of this "
              "matter.", "### Responsibilities of Management")
    assert "present fairly" not in r and FRAME not in r
    assert f"in accordance with {special}, and for such internal control" in r
    # no intended use written: a special purpose
    assert "are prepared for a special purpose." in _report(aud, basis="special-purpose")
    # a qualified opinion on a special basis: "are not prepared"
    q = _report(aud, basis="special-purpose", conclusion="adverse", modification_basis="x")
    assert f"financial statements are not prepared, in all material respects, in accordance with {special}" in q


# ==================================================================================== 7. letters and requests
def _letter_file(**more):
    return {"year_end": "2025-12-31", "basis": "aspe", "conclusion": "unmodified", "materiality": D("930.00"),
            "going_concern": "no-uncertainty", **more}


def test_planning_letter_lists_only_the_significant_risks(aud):
    risks = [
        {"description": "  Revenue is recorded before it is earned  ", "significant": True, "status": "planned"},
        {"description": "Receivables may not be collectible", "significant": False, "status": "planned"},
        {"description": "A significant risk that was withdrawn", "significant": True, "status": "withdrawn"},
        {"description": "Management overrides the controls", "significant": True},
    ]
    t = aud.governance_letter(_letter_file(), "planning", NAME, risks)
    assert t.startswith("## Communication with those charged with governance\n\nTo those charged with governance of "
                        f"{NAME}\n\nOur audit of the financial statements of {NAME} for the year ended "
                        "December 31, 2025")
    _in_order(t, "### Our responsibilities", f"in accordance with {FRAME}", "### The planned scope and timing",
              "### The significant risks we identified",
              "- Revenue is recorded before it is earned\n- Management overrides the controls", "### Independence",
              "### What we ask of you", FIRM_LINE)
    assert "Receivables may not be collectible" not in t and "withdrawn" not in t
    assert "None beyond those the standards presume" not in t
    assert "### Our report" not in t and "### Misstatements" not in t


def test_planning_letter_with_no_significant_risk_says_the_standards_presume_two(aud):
    for risks in ([], [{"description": "Minor", "significant": False}],
                  [{"description": "Gone", "significant": True, "status": "withdrawn"}]):
        t = aud.governance_letter(_letter_file(), "planning", NAME, risks)
        assert ("### The significant risks we identified\n\n- None beyond those the standards presume (revenue "
                "recognition and management override of controls).\n\n### Independence") in t
        assert "Minor" not in t and "Gone" not in t


def test_completion_letter_gives_the_expected_opinion_and_standard(aud):
    for form, words, standard in (("unmodified", "an unmodified opinion", "CAS 700"),
                                  ("qualified", "a qualified opinion", "CAS 705"),
                                  ("qualified-scope", "a qualified opinion", "CAS 705"),
                                  ("adverse", "an adverse opinion", "CAS 705"),
                                  ("disclaimer", "a disclaimer of opinion", "CAS 705")):
        t = aud.governance_letter(_letter_file(conclusion=form), "completion", NAME, [])
        assert f"### Our report\n\nWe expect to issue {words}, in the form of {standard}." in t, form
    # an unmodified opinion with an emphasis is CAS 706
    t = aud.governance_letter(_letter_file(emphasis_of_matter="A lawsuit."), "completion", NAME, [])
    assert "We expect to issue an unmodified opinion, in the form of CAS 706." in t
    # the conclusion left out is unmodified
    t = aud.governance_letter({**_letter_file(), "conclusion": None}, "completion", NAME, [])
    assert "We expect to issue an unmodified opinion, in the form of CAS 700." in t


def test_completion_letter_says_what_it_found_on_going_concern(aud):
    words = {
        "no-uncertainty": "We concluded that the going concern basis of accounting is appropriate, and that no "
                          "material uncertainty exists.",
        "uncertainty": "We concluded that a material uncertainty exists related to going concern, and that the "
                       "statements disclose it adequately; our report draws attention to it.",
        "uncertainty-not-disclosed": "We concluded that a material uncertainty exists related to going concern, and "
                                     "that the statements do not disclose it adequately: our opinion is modified.",
        "not-appropriate": "We concluded that the going concern basis of accounting is not appropriate: our opinion "
                           "is adverse.",
        None: "Going concern is not concluded.",
        "": "Going concern is not concluded."}
    for value, sentence in words.items():
        t = aud.governance_letter(_letter_file(going_concern=value), "completion", NAME, [])
        assert f"### Going concern\n\n{sentence}\n\n### Misstatements" in t, value
    # the four values say four different things
    assert len({v for k, v in words.items() if k}) == 4


def test_completion_letter_shows_the_totals_and_the_uncorrected_misstatements(aud):
    totals = {"corrected": D("1234.5"), "not_corrected": D("12345.67")}
    unc = [{"description": "  Cut-off: December sales booked in January  ", "amount": D("300.25"),
            "effect": "understated", "kind": "judgemental"},
           {"description": "Supplier invoice entered twice", "amount": D("1000"), "effect": "overstated",
            "kind": "factual"},
           {"description": "Accrual not made", "amount": D("45.5"), "effect": None, "kind": None}]
    t = aud.governance_letter(_letter_file(), "completion", NAME, [], totals, unc)
    assert ("We found misstatements that management corrected, totalling $1,234.50. Those management has not "
            "corrected total $12,345.67 (gross, over- and understatements not netted), against materiality of "
            "$930.00 for the statements as a whole:") in t
    _in_order(t, "### Misstatements", "- Cut-off: December sales booked in January: $300.25, understated "
              "(judgemental)\n- Supplier invoice entered twice: $1,000.00, overstated (factual)\n- Accrual not made: "
              "$45.50, understated (factual)", "### Significant deficiencies in internal control", "### Written "
              "representations", "### Independence", FIRM_LINE)
    assert "- None." not in t


def test_completion_letter_with_nothing_uncorrected(aud):
    t = aud.governance_letter(_letter_file(), "completion", NAME, [], {"corrected": D("0"), "not_corrected": D("0")}, [])
    assert "totalling $0.00. Those management has not corrected total $0.00" in t
    assert "against materiality of $930.00 for the statements as a whole:\n\n- None.\n\n###" in t
    # no totals given: no figure ("—"), never a made-up one
    t = aud.governance_letter(_letter_file(), "completion", NAME, [])
    assert "totalling —. Those management has not corrected total —" in t
    # a thousand-separated figure over a million
    t = aud.governance_letter(_letter_file(materiality=D("1234567.891")), "completion", NAME, [], {})
    assert "against materiality of $1,234,567.89 for" in t


def test_completion_letter_deficiencies_text_or_none_identified(aud):
    none = aud.governance_letter(_letter_file(), "completion", NAME, [])
    assert ("### Significant deficiencies in internal control\n\nWe identified no significant deficiency in internal "
            "control during our audit.\n\n### Written representations") in none
    for blank in (None, "", "   "):
        assert "We identified no significant deficiency" in aud.governance_letter(
            _letter_file(deficiencies=blank), "completion", NAME, [])
    some = aud.governance_letter(_letter_file(deficiencies="  Bank reconciliations are not reviewed.  "),
                                 "completion", NAME, [])
    assert ("### Significant deficiencies in internal control\n\nBank reconciliations are not reviewed.\n\n"
            "### Written representations") in some
    assert "We identified no significant deficiency" not in some


def _confirmation(**more):
    return {"kind": "bank", "party": "Harbour Savings Credit Union", "as_of": "2025-12-31",
            "account": "Chequing 1234", "balance": D("12345.60"), **more}


def test_a_bank_confirmation(aud, firm):
    t = aud.confirmation_text(_letter_file(), _confirmation(), NAME, "Anne MacDonald on December 20, 2025", firm)
    assert t.startswith(f"## Tidewater CPA, Chartered Professional Accountants\n\nHalifax, Nova Scotia\n\nTo Harbour "
                        f"Savings Credit Union\n\nRe: {NAME}: request to confirm a balance as at December 31, 2025")
    _in_order(t, f"We are auditing the financial statements of {NAME} for the year ended December 31, 2025. As part "
              "of our audit, and with the entity's authority, please confirm to us directly the balance of the account "
              "(Chequing 1234) as at December 31, 2025.", "The entity's records show: $12,345.60.",
              "Please reply directly to us, at the firm, and not through the entity.",
              "Released for the firm by Anne MacDonald on December 20, 2025.", "Tidewater CPA, Chartered Professional "
              "Accountants")
    assert "the amount owing on the loan" not in t and "Please tell us what your records show" not in t


def test_a_loan_confirmation(aud):
    t = aud.confirmation_text(_letter_file(), _confirmation(kind="loan", party="Maritime Lending Inc.",
                                                           account="Term loan 77", balance=D("250000")),
                              NAME, "Anne")
    assert "please confirm to us directly the amount owing on the loan (Term loan 77) as at December 31, 2025." in t
    assert "the balance of the account" not in t
    assert "The entity's records show: $250,000.00." in t and "To Maritime Lending Inc." in t
    assert "reply directly to us" in t


def test_a_confirmation_with_no_balance_asks_for_theirs_and_no_account_has_no_brackets(aud):
    t = aud.confirmation_text(_letter_file(), _confirmation(balance=None, account=None), NAME, "Anne")
    assert "Please tell us what your records show." in t and "The entity's records show" not in t
    assert "confirm to us directly the balance of the account as at December 31, 2025." in t and "(" not in t.split(
        "As part of our audit")[1].split("If your records")[0]
    # a nil balance is a balance: shown
    t = aud.confirmation_text(_letter_file(), _confirmation(balance=D("0")), NAME, "Anne")
    assert "The entity's records show: $0.00." in t
    # other kinds, and an unknown one
    for kind, words in (("receivable", "the amount you owe the entity"), ("payable", "the amount the entity owes you"),
                        ("legal", "the matters you are aware of in which you act for the entity"),
                        ("other", "the balance"), ("mystery", "the balance")):
        assert f"confirm to us directly {words} (Chequing 1234) as at" in aud.confirmation_text(
            _letter_file(), _confirmation(kind=kind), NAME, "Anne"), kind


# ================================================================================================= the audit plan
def test_plan_rows_list_each_risk_against_its_procedures(aud, monkeypatch):
    # plan_rows reads the file's risks and the procedures they link: the two readers are replaced by dicts here
    procs = {"AuditProcedure/p1": {"code": "AP-1", "name": "Confirm cash"},
             "AuditProcedure/p2": {"code": "AP-2", "name": "Test revenue cut-off"}}
    risks = [
        {"id": "a", "area": "cash", "significant": False, "inherent": "low", "description": "Cash is overstated",
         "status": "planned", "procedures": ["AuditProcedure/p1"], "response": "Confirm the bank balance"},
        {"id": "b", "area": "revenue", "significant": True, "inherent": "high", "fraud": True,
         "description": "Revenue is recognised early", "status": "planned",
         "procedures": ["AuditProcedure/p1", "AuditProcedure/p2"], "response": "Test the cut-off"},
        {"id": "c", "area": "expenses", "significant": True, "inherent": "moderate", "status": "rebutted",
         "description": "Expenses are understated", "rebuttal": "Expenses are small and agreed to invoices",
         "procedures": []},
        {"id": "d", "area": "cash", "significant": True, "inherent": "moderate", "description": "Unanswered",
         "status": "identified"},
    ]
    monkeypatch.setattr(aud, "risks_of", lambda hub, file_ref: risks)
    monkeypatch.setattr(aud.pack, "_read", lambda hub, ref: procs.get(ref))
    rows = aud.plan_rows(None, "AuditFile/1")
    # significant first, by area (cash, expenses, revenue), then the others
    sig = "Moderate inherent risk, significant"
    assert rows == [
        {"risk": "Unanswered", "area": "Cash", "rating": sig, "procedure": "—", "response": ""},
        {"risk": "Expenses are understated", "area": "Expenses", "rating": sig, "procedure": "Presumption rebutted",
         "response": "Expenses are small and agreed to invoices"},
        {"risk": "Revenue is recognised early", "area": "Revenue", "rating": "High inherent risk, significant, fraud",
         "procedure": "AP-1 Confirm cash", "response": "Test the cut-off"},
        {"risk": "Revenue is recognised early", "area": "Revenue", "rating": "High inherent risk, significant, fraud",
         "procedure": "AP-2 Test revenue cut-off", "response": "Test the cut-off"},
        {"risk": "Cash is overstated", "area": "Cash", "rating": "Low inherent risk",
         "procedure": "AP-1 Confirm cash", "response": "Confirm the bank balance"}]
