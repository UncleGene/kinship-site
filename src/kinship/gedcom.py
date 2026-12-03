"""GEDCOM reading and dates for `kinship import gedcom` (R-22, ADR-066).

The tags read are documented in `import-config-v1.schema.json`.
"""

from __future__ import annotations

import calendar
import re
from pathlib import Path
from typing import Any

Node = dict[str, Any]  # {"tag": str, "val": str, "kids": [Node]}

MONTHS = {
    m: i
    for i, m in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1
    )
}
QUALIFIERS = {
    "ABT": "about",
    "CAL": "about",
    "INT": "about",
    "EST": "estimated",
    "BEF": "before",
    "TO": "before",
    "AFT": "after",
    "FROM": "after",
}
_RECORD = re.compile(r"^0 @([^@]+)@ (\w+)")
_LINE = re.compile(r"^(\d+) (?:@[^@]+@ )?(\w+) ?(.*)$")
_CONC = re.compile(r"^\s*(\d+) CONC ?(.*)$")
_CONT = re.compile(r"^\s*(\d+) CONT ?(.*)$")


def load(path: Path | str) -> dict[str, Node]:
    """Level-0 records by ID, each a tree of tagged nodes; CONC and CONT are joined."""
    raw = Path(path).read_bytes().decode("utf-8", "surrogateescape").lstrip("﻿")
    lines: list[str] = []
    for line in raw.replace("\r", "").split("\n"):
        m = _CONC.match(line)
        if m and lines:
            lines[-1] += m.group(2)
            continue
        m = _CONT.match(line)
        if m and lines:
            lines[-1] += "\n" + m.group(2)
            continue
        lines.append(line)
    records: dict[str, dict[str, Any]] = {}
    current = None
    for line in lines:
        m = _RECORD.match(line)
        if m:
            current = m.group(1)
            records[current] = {"type": m.group(2), "lines": []}
            continue
        if line.startswith("0 "):
            current = None
            continue
        if current and line.strip():
            records[current]["lines"].append(line.strip())
    out = {}
    for rid, record in records.items():
        root: Node = {"tag": record["type"], "val": "", "kids": []}
        stack = [(0, root)]
        for line in record["lines"]:
            m = _LINE.match(line)
            if not m:
                continue
            level, tag, value = int(m.group(1)), m.group(2), m.group(3)
            while stack and stack[-1][0] >= level:
                stack.pop()
            text = value.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
            node: Node = {"tag": tag, "val": text, "kids": []}
            stack[-1][1]["kids"].append(node)
            stack.append((level, node))
        out[rid] = root
    return out


def kids(node: Node, tag: str) -> list[Node]:
    return [k for k in node["kids"] if k["tag"] == tag]


def value(node: Node, tag: str) -> str:
    found = kids(node, tag)
    return found[0]["val"].strip() if found else ""


# --- dates -------------------------------------------------------------------------


def _jdn_julian(y: int, m: int, d: int) -> int:
    a = (14 - m) // 12
    y2, m2 = y + 4800 - a, m + 12 * a - 3
    return d + (153 * m2 + 2) // 5 + 365 * y2 + y2 // 4 - 32083


def _gregorian_from_jdn(j: int) -> tuple[int, int, int]:
    a = j + 32044
    b = (4 * a + 3) // 146097
    c = a - 146097 * b // 4
    d = (4 * c + 3) // 1461
    e = c - 1461 * d // 4
    m = (5 * e + 2) // 153
    return 100 * b + d - 4800 + m // 10, m + 3 - 12 * (m // 10), e - (153 * m + 2) // 5 + 1


Parts = tuple[int, int | None, int | None]


def _one(text: str) -> Parts | None:
    """'12 DEC 1916' -> (year, month, day), None for missing parts; None if not a date."""
    m = re.match(r"^(?:(\d{1,2}) )?(?:([A-Z]{3}) )?(\d{3,4})(?:/\d+)?$", text.strip())
    if not m:
        return None
    day, month, year = m.groups()
    if month and month not in MONTHS:
        return None
    return int(year), (MONTHS[month] if month else None), (int(day) if day and month else None)


def _fmt(parts: Parts) -> str:
    y, m, d = parts
    return f"{y:04d}" + (f"-{m:02d}" if m else "") + (f"-{d:02d}" if m and d else "")


def _to_gregorian(parts: Parts) -> Parts:
    y, m, d = parts
    return _gregorian_from_jdn(_jdn_julian(y, m, d)) if m and d else parts


def convert_date(text: str | None) -> dict[str, Any] | None:
    """A GEDCOM date string -> a bundle date object; None when empty. Unparsed text keeps
    only its `text`."""
    if not text or not text.strip():
        return None
    raw = text.strip()
    upper = raw.upper()
    out: dict[str, Any] = {"text": raw}
    julian = "@#DJULIAN@" in upper
    upper = re.sub(r"@#D[A-Z ]+@\s*", "", upper).strip()
    upper = re.sub(r"\s*\(.*\)$", "", upper)
    span = re.match(r"^(?:BET|FROM) (.+?) (?:AND|TO) (.+)$", upper)
    if span:
        a, b, quality = _one(span.group(1)), _one(span.group(2)), "between"
    else:
        quality = "exact"
        m = re.match(r"^(ABT|EST|CAL|BEF|AFT|FROM|TO|INT)\s+(.*)$", upper)
        if m:
            quality, upper = QUALIFIERS[m.group(1)], m.group(2)
        a, b = _one(upper), None
    if not a:
        return out
    if julian:
        out["calendar"] = "julian"
        jul = {"to" if quality == "before" else "from": _fmt(a)}
        if b:
            jul["to"] = _fmt(b)
        out["julian"] = jul
        a = _to_gregorian(a)
        b = _to_gregorian(b) if b else None
    if quality == "before":
        out["quality"] = quality
        out["to"] = _fmt(a)
    elif quality == "between":
        if not b:
            return {"text": raw}
        out["quality"] = quality
        out["from"] = _fmt(a)
        out["to"] = _fmt(b)
    else:
        out["quality"] = quality
        out["from"] = _fmt(a)
    return out


def _last_day(bound: str) -> str:
    """A partial date's last day, to compare bounds of mixed precision."""
    if len(bound) > 7:
        return bound
    y, m = int(bound[:4]), (int(bound[5:7]) if len(bound) > 4 else 12)
    return f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


def claim_date(given: str | list[str] | None) -> dict[str, Any] | None:
    """A claim's date (contract 1.5.0): one GEDCOM string -> its date; several -> one span
    from the earliest lower to the latest upper bound (an open side stays after/before). A
    span's text gives Julian dates by their Gregorian bounds. None when no bound."""
    texts = [given] if isinstance(given, str) else list(dict.fromkeys(given or []))
    dates = [d for d in (convert_date(t) for t in texts) if d and d.get("quality")]
    if not dates:
        return None
    if len(dates) == 1:
        return dates[0]
    lows = [d["from"] for d in dates if d.get("from")]
    highs = [d.get("to") or d["from"] for d in dates if d.get("quality") != "after"]

    def shown(d: dict[str, Any]) -> str:
        if d.get("calendar") != "julian":
            return d["text"]
        return "–".join(x for x in (d.get("from"), d.get("to")) if x)

    out: dict[str, Any] = {"text": "; ".join(shown(d) for d in dates)}
    first = min(lows) if lows else None
    last = max(highs, key=_last_day) if highs else None
    if first and last and first != last:
        out.update({"quality": "between", "from": first, "to": last})
    elif first and last:
        out.update({"quality": "exact", "from": first})
    elif first:
        out.update({"quality": "after", "from": first})
    else:
        out.update({"quality": "before", "to": last})
    return out


def latest_year(date: dict[str, Any] | None) -> int | None:
    """A date's latest possible year; None with no upper bound ('after')."""
    if not date or date.get("quality") == "after":
        return None
    for key in ("to", "from"):
        if date.get(key):
            return int(date[key][:4])
    if date.get("quality"):
        return None
    years = re.findall(r"\d{4}", date.get("text", ""))
    return int(max(years)) if years else None
