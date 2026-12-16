"""Words, visible fields and quality check suggestions that follow Manufacturing Settings > Industry (terminology.json, one table).

An industry that has no word for a term uses the general word, so a label is never empty. Changing the industry changes words and visible
fields only: it never changes data, workflows, permissions or accounting. Server messages and exports go through `rewrite`, so they use the
same words as the screens.
"""
from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

LOCALES = ("en", "rw", "sw")
FALLBACK = "general"


@cache
def table() -> dict:
    return json.loads((Path(__file__).resolve().parent.parent / "terminology.json").read_text())


def terms() -> list[str]:
    return list(table()["terms"])


def industries() -> list[str]:
    return [k for k in table()["words"] if not k.startswith("_")]


def word(industry: str | None, term: str, locale: str = "en", plural: bool = False) -> str:
    """The word for a term in this industry and language, falling back to the general word, then to English."""
    words = table()["words"]
    for source in (words.get(industry or FALLBACK, {}), words[FALLBACK]):
        forms = source.get(term, {}).get(locale) or source.get(term, {}).get("en")
        if forms:
            return forms[1 if plural else 0]
    raise KeyError(term)


def resolved(industry: str | None) -> dict:
    """Everything a screen needs for this industry: every term in every language, the field map and the check suggestions."""
    ind = industry if industry in industries() else FALLBACK
    data = table()
    return {
        "industry": ind,
        "words": {t: {loc: {"one": word(ind, t, loc), "other": word(ind, t, loc, plural=True)} for loc in LOCALES} for t in terms()},
        "fields": {**data["fields"][FALLBACK], **data["fields"].get(ind, {})},
        "quality_checks": data["quality_checks"].get(ind) or data["quality_checks"][FALLBACK],
    }


# The general words the server's own messages are written with, and the term each stands for.
_PATTERNS: list[tuple[str, str, bool]] = [  # (regex, term, plural)
    (r"bills? of materials", "bom", False),
    (r"BOMs", "bom", True), (r"BOM", "bom", False),
    (r"recipes", "bom", True), (r"recipe", "bom", False),
    (r"SKU profiles", "sku_profile", True), (r"SKU profile", "sku_profile", False),
    (r"components", "components", True), (r"component", "components", False),
    (r"finished goods", "finished_product", True), (r"finished products", "finished_product", True), (r"finished product", "finished_product", False),
    (r"good units", "good_units", True),
]
_RE = re.compile(r"\b(?:(a|an|A|An) )?(" + "|".join(p for p, _, _ in _PATTERNS) + r")\b", re.IGNORECASE)
_LOOKUP = [(re.compile(rf"^{p}$", re.IGNORECASE), t, pl) for p, t, pl in _PATTERNS]


def rewrite(text: str, industry: str | None) -> str:
    """Put this industry's words into an English message written with the general words ("BOM", "component", "finished product")."""
    if not text:
        return text

    def swap(m: re.Match) -> str:
        article, found = m.group(1), m.group(2)
        term, plural = next((t, pl) for rx, t, pl in _LOOKUP if rx.match(found))
        new = word(industry, term, "en", plural)
        start = m.start() == 0 or text[max(0, m.start() - 2):m.start()] in (". ", ": ", "\n") or (article or "")[:1].isupper()
        new = new[:1].upper() + new[1:] if start and not article else new[:1].lower() + new[1:]
        if article:
            a = "an" if new[:1].lower() in "aeiou" else "a"
            article = a.capitalize() if article[:1].isupper() else a
            return f"{article} {new}"
        return new

    return _RE.sub(swap, text)
