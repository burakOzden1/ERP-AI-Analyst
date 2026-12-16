"""The number gate: no figure reaches the report unless Python calculated it.

Every number in the text is compared with the facts from `pvm.build_facts`. A number passes
when a fact of the same unit has the same value, allowing only the rounding visible in the
text ("$125.3K" for 125,274). Numbers written as words are checked too, and vague
quantities ("half", "doubled") are rejected because they cannot be checked.

What it does not check: that a correct number is attached to the right name or direction,
except that an explicit + or - sign must match. (`narrator.check_regions` covers customer-region links.)
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

UNIT_SUFFIXES = ("usd", "pct", "pts", "days", "weeks", "units")
MAX_ROUNDING_ERROR = 0.02  # "$0.1M" for 125,274 is technically rounding, but misleading

WORDS = {w: i for i, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split(), start=2)}
WORDS |= {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
VAGUE = re.compile(
    r"\b(half|halved|halves|doubled?|doubling|tripled?|twice|thrice|thirds?|quarters?|dozens?|"
    r"hundreds?|thousands?|millions?|\w+fold)\b", re.I)

UNIT_PATTERNS = {
    "pct": r"%|per\s?cent\b|pct\b",
    "pts": r"(?:percentage[\s-])?(?:pts|points?)\b|pp\b",
    "usd": r"USD\b|dollars?\b",
    "days": r"days?\b",
    "weeks": r"weeks?\b",
    "units": r"units?\b",
}
NUMBER = re.compile(
    r"(?P<sign>(?<![\w.])[-+−])?(?P<dollar>\$)?(?P<sign2>[-+−])?"
    r"(?P<num>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s?(?P<scale>K|M|thousand|million)\b)?"
    r"(?:[\s-]?(?:" + "|".join(f"(?P<{u}>{p})" for u, p in UNIT_PATTERNS.items()) + r"))?",
    re.I,
)
SCALES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}


@dataclass(frozen=True)
class FactIndex:
    values: dict[str, list[float]]  # unit -> values
    names: list[str]  # names and labels; digits inside them are not figures

    @classmethod
    def from_facts(cls, facts: dict) -> FactIndex:
        values: dict[str, list[float]] = defaultdict(list)
        names: set[str] = set()

        def walk(node, key: str) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, k)
            elif isinstance(node, list):
                for v in node:
                    walk(v, key)
            elif isinstance(node, str):
                names.add(node)
            elif isinstance(node, (int, float)) and not isinstance(node, bool):
                suffix = key.rsplit("_", 1)[-1]
                values[suffix if suffix in UNIT_SUFFIXES else "count"].append(float(node))

        walk(facts, "")
        # Longest first, so a name inside another name does not leave digits behind.
        return cls(dict(values), sorted(names, key=len, reverse=True))


def _matches(value: float, step: float, sign: str | None, candidates: list[float]) -> bool:
    for fact in candidates:
        if sign and fact and (sign == "+") != (fact > 0):
            continue
        error = abs(value - abs(fact))
        exact = error < 1e-9
        if exact or (error <= step / 2 + 1e-9 and error <= MAX_ROUNDING_ERROR * abs(fact)):
            return True
    return False


def check_numbers(text: str, facts: dict) -> list[str]:
    """Return the problems found in `text`; an empty list means the gate is passed."""
    index = FactIndex.from_facts(facts)
    for name in index.names:
        # Word boundaries: a short name must not erase part of another word or number.
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", " _ ", text)

    # NUMBER handles "$1.2 million", so only look for vague words outside of figures.
    problems = [f"vague quantity '{m.group(0)}'" for m in VAGUE.finditer(NUMBER.sub(" ", text))]

    # "forty-two" is not supported: each part is checked, so it fails rather than slips through.
    text = re.sub(r"\b(" + "|".join(WORDS) + r")\b", lambda m: str(WORDS[m.group(0).lower()]), text, flags=re.I)

    for m in NUMBER.finditer(text):
        shown = m.group(0).strip()
        if m.start() and text[m.start() - 1].isalpha():
            problems.append(f"number inside a word '{text[max(0, m.start() - 5):m.end()].strip()}'")
            continue
        digits = m["num"].rstrip(",").replace(",", "")
        scale = SCALES[m["scale"].lower()] if m["scale"] else 1.0
        step = 10 ** -len(digits.partition(".")[2]) * scale
        sign = (m["sign"] or m["sign2"] or "").replace("−", "-") or None
        unit = "usd" if m["dollar"] else next((u for u in UNIT_PATTERNS if m[u]), None)
        if unit:
            candidates = index.values.get(unit, [])
        else:
            # No unit given ("5 products", "290 in stock"): money and ratios must always show theirs.
            candidates = [v for u, vs in index.values.items() if u not in ("usd", "pct", "pts") for v in vs]
        if not _matches(float(digits) * scale, step, sign, candidates):
            problems.append(f"'{shown}' does not match any calculated {unit or 'count'} figure")
    return problems
