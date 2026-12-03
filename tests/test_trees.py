"""Life years on tree cards (R-15). The ADR-015 charts are gone: every person page is an
hourglass (ADR-032, ADR-048), tested in test_relatives and the privacy suite."""

from __future__ import annotations


def years_of(*events):
    from kinship.views import _years

    return _years(
        {
            "events": [
                {"type": t, "date": {"text": y, "quality": "exact", "from": y}} for t, y in events
            ]
        }
    )


def test_chart_years_prefer_birth_and_death_over_baptism_and_burial():
    assert (
        years_of(("baptism", "1851"), ("birth", "1850"), ("burial", "1922"), ("death", "1921"))
        == "1850–1921"
    )
    assert years_of(("baptism", "1851")) == "1851"
    assert years_of(("death", "1921")) == "?–1921"
    assert years_of() == ""
