"""Manual order: a place in a list kept as a string, so that putting one record between two others writes only that
record.

A rank is a string of digits and letters (``0-9A-Za-z``, compared as plain text, which is how the database orders
it) that does not end in ``0``. ``between(a, b)`` is a rank that sorts after ``a`` and before ``b`` (``a`` empty:
no record above; ``b`` None: none below), the midpoint of the two, so a record dropped between two others needs
nothing else rewritten. The strings grow only where a place is split again and again.

This is fractional indexing, as in the well-known write-ups of it; a field with ``rank = true`` holds one
(``schema.rank_field``) and ``Hub.place_record`` writes it.
"""

from __future__ import annotations

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
MAX_LENGTH = 120  # a rank this long was split too often: the records around it are given places again by hand


def valid(rank) -> bool:
    """A rank Nova writes: digits and letters, not empty, not ending in ``0``, not longer than ``MAX_LENGTH``."""
    return (isinstance(rank, str) and 0 < len(rank) <= MAX_LENGTH and rank[-1] != DIGITS[0]
            and all(c in DIGITS for c in rank))


def between(a: str, b: str | None) -> str:
    """A rank after ``a`` and before ``b``. ``a`` is "" when nothing is above, ``b`` None when nothing is below.
    Raises ValueError when ``a`` is not before ``b`` or either is not a rank."""
    if (a and not valid(a)) or (b is not None and not valid(b)):
        raise ValueError("not a rank")
    if b is not None and a >= b:
        raise ValueError("a place is between a rank and one after it")
    out = _mid(a, b)
    if len(out) > MAX_LENGTH:
        raise ValueError("too long")
    return out


def _mid(a: str, b: str | None) -> str:
    zero = DIGITS[0]
    if b:
        n = 0  # the digits they share stay: the middle is in what follows them
        while (a[n] if n < len(a) else zero) == b[n]:
            n += 1
        if n:
            return b[:n] + _mid(a[n:], b[n:])
    da = DIGITS.index(a[0]) if a else 0
    db = DIGITS.index(b[0]) if b else len(DIGITS)
    if db - da > 1:
        return DIGITS[round((da + db) / 2)]
    if b and len(b) > 1:
        return b[:1]
    return DIGITS[da] + _mid(a[1:], None)
