"""ISO 6346 container number check digit."""

from __future__ import annotations

import re

_FORM = re.compile(r"^[A-Z]{3}[UJZ]\d{7}$")


def _letter_values() -> dict[str, int]:
    values: dict[str, int] = {}
    n = 10
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if n % 11 == 0:  # multiples of 11 are skipped
            n += 1
        values[letter] = n
        n += 1
    return values


_LETTERS = _letter_values()


def check_digit(first_ten: str) -> int:
    total = 0
    for position, char in enumerate(first_ten):
        value = _LETTERS[char] if char.isalpha() else int(char)
        total += value * (2**position)
    return total % 11 % 10


def is_valid(container: str) -> bool:
    """True if `container` (canonical, 11 chars) has the right form and check digit."""
    if not _FORM.fullmatch(container):
        return False
    return check_digit(container[:10]) == int(container[10])
