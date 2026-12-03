"""Natural order: text that holds numbers sorts by their value, so ``PLAT-2`` comes before ``PLAT-10`` and ``Stage 2``
before ``Stage 10``. One helper for every list the core sorts by a key or a title (a tree, a widget's rows, a refusal
that names records). The database sorts the same way (``COLLATION``: numbers inside text compare by value)."""
import re

_DIGITS = re.compile(r"(\d+)")

# What a database sort of text takes to put the numbers inside it in order (not by case, either).
COLLATION = {"locale": "en", "numericOrdering": True}


def natural_key(text) -> tuple:
    """A sort key for ``text``: not by case, each run of digits by its value. Text and numbers alternate in the key,
    so any two keys compare (the digits of ``a1`` and ``ab`` never meet a letter), and ``a01`` and ``a1`` stay in a
    steady order."""
    s = "" if text is None else str(text)
    parts = _DIGITS.split(s.casefold())
    return tuple(int(p) if i % 2 else p for i, p in enumerate(parts)), s


def natural_sorted(items, key=None, reverse: bool = False) -> list:
    """``items`` in natural order of ``key(item)`` (the item itself when no key is given)."""
    return sorted(items, key=(lambda x: natural_key(key(x))) if key else natural_key, reverse=reverse)
