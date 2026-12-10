"""Display formatting for names printed on documents (receipts, invoices). The stored name is never changed."""
import re

# Short words kept lower case inside a name ("Bread of the Day"), and abbreviations kept as written whatever the name's case.
SMALL = frozenset({"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "x"})
ACRONYMS = frozenset({"TV", "LED", "LCD", "USB", "HDMI", "PC", "SIM", "ID", "UHT", "PVC", "GB", "TB", "MB", "SSD", "HD", "UHD", "AC", "DC",
                      "ABS", "ATM", "GPS", "CD", "DVD", "SD", "XL", "XXL", "XS", "VIP", "RRA", "EBM", "UK", "USA", "EU", "DRC", "RW", "NFC"})


def _word(word: str, first: bool, shouting: bool) -> str:
    if not word:
        return word
    core = re.sub(r"^\W+|\W+$", "", word)
    if not core:
        return word
    if any(ch.isdigit() for ch in core) or core.upper() in ACRONYMS:
        return word  # sizes and codes (250g, 1L, A4, 43") and abbreviations stay as written
    if not shouting and (core.isupper() and len(core) <= 4 or not core.isupper() and any(ch.isupper() for ch in core[1:])):
        return word  # deliberate casing in a mixed-case name: an abbreviation (QA, BS) or a brand (iPhone, PlayStation)
    if not first and core.lower() in SMALL:
        return word.lower()
    lead = word[: len(word) - len(word.lstrip("(\"'[-"))]
    rest = word[len(lead):]
    return lead + "-".join(part[:1].upper() + part[1:].lower() for part in rest.split("-"))


def title_case(name: str | None) -> str:
    """'INYANGE TETRA FINO MILK' / 'paper bag size' → 'Inyange Tetra Fino Milk' / 'Paper Bag Size'; '250g HAMMER' → '250g Hammer';
    'Samsung TV 43"' stays. Only for display."""
    if not name:
        return name or ""
    # Shouting = every word without digits is in capitals ("250g HAMMER" counts: sizes and codes don't decide).
    letters = [ch for w in name.split() if not any(c.isdigit() for c in w) for ch in w if ch.isalpha()]
    shouting = bool(letters) and all(ch.isupper() for ch in letters)
    words = re.split(r"(\s+)", name.strip())
    out, first = [], True
    for w in words:
        if w.isspace() or not w:
            out.append(w)
            continue
        out.append(_word(w, first, shouting))
        first = False
    return "".join(out)
