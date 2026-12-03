"""Full-name variants, folded for comparison (R-04, ADR-010).

One definition serves both the shares_name_with validation and the leak scanner, so the
two cannot disagree about which names are the same.
"""

from __future__ import annotations

from typing import Any


def fold(text: str) -> str:
    """Case-insensitive, ё read as е, whitespace collapsed."""
    return " ".join(text.casefold().replace("ё", "е").split())


def full_names(person: dict[str, Any]) -> set[str]:
    """Folded "given surname" of every name variant that has both parts, and also
    "given patronymic surname", the form pages render, when it has a patronymic."""
    forms = set()
    for n in person["names"]:
        if "given" in n and "surname" in n:
            forms.add(fold(f"{n['given']} {n['surname']}"))
            if "patronymic" in n:
                forms.add(fold(f"{n['given']} {n['patronymic']} {n['surname']}"))
    return forms
