"""Natural order (``nova/natural.py``): text with numbers in it sorts by their value, one helper for every list the core
sorts by a key or a title. Needs no database."""

import pytest

from nova.natural import COLLATION, natural_key, natural_sorted


def test_keys_sort_by_their_numbers_not_as_letters():
    keys = ["PLAT-10", "PLAT-2", "PLAT-1", "PLAT-12", "PLAT-3", "PLAT-100"]
    assert natural_sorted(keys) == ["PLAT-1", "PLAT-2", "PLAT-3", "PLAT-10", "PLAT-12", "PLAT-100"]
    assert sorted(keys)[:3] != natural_sorted(keys)[:3]  # as text, PLAT-10 comes before PLAT-2


def test_titles_with_numbers_sort_naturally_and_not_by_case():
    titles = ["Stage 10", "Stage 2", "stage 0", "Stage 1: Graph", "Stage 11", "Stage 1"]
    assert natural_sorted(titles) == ["stage 0", "Stage 1", "Stage 1: Graph", "Stage 2", "Stage 10", "Stage 11"]


def test_prefixes_and_codes_keep_their_own_order_and_texts_with_no_number_sort_as_before():
    assert natural_sorted(["WEB-2", "OPS-10", "OPS-9", "WEB-10"]) == ["OPS-9", "OPS-10", "WEB-2", "WEB-10"]
    assert natural_sorted(["b", "A", "c"]) == ["A", "b", "c"]
    assert natural_sorted(["a1", "ab", "a", "a2b", "a10"]) == ["a", "a1", "a2b", "a10", "ab"]  # never a number vs a letter


def test_a_key_function_and_reverse_and_empty_or_missing_values_are_taken():
    rows = [{"k": "T-10"}, {"k": "T-9"}, {"k": None}, {"k": ""}]
    assert [r["k"] for r in natural_sorted(rows, key=lambda r: r["k"])] == [None, "", "T-9", "T-10"] or \
        [r["k"] for r in natural_sorted(rows, key=lambda r: r["k"])] == ["", None, "T-9", "T-10"]
    assert natural_sorted(["T-9", "T-10", "T-1"], reverse=True) == ["T-10", "T-9", "T-1"]


def test_numbers_with_leading_zeros_stay_in_a_steady_order():
    assert natural_sorted(["a02", "a2", "a01", "a1"]) == natural_sorted(["a1", "a01", "a2", "a02"])
    assert natural_sorted(["a02", "a1", "a10"])[0] == "a1"


def test_the_database_is_told_to_compare_numbers_by_value_too():
    assert COLLATION["numericOrdering"] is True


@pytest.mark.parametrize("text", [None, "", 7, "no digits"])
def test_any_value_makes_a_key(text):
    assert isinstance(natural_key(text), tuple)
