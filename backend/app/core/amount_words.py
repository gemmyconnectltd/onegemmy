"""An amount written in English words for printed documents ("Six hundred fourteen thousand Tanzanian shillings only").
Mirrored by frontend/src/lib/amountWords.ts: keep the two the same so the screen and the PDF read alike."""
from decimal import ROUND_HALF_UP, Decimal

ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
        "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
SCALES = [(10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand")]
# The currency's name in words, plural. Unknown codes fall back to the code itself ("1,000 XYZ").
CURRENCY_WORDS = {
    "TZS": "Tanzanian shillings", "RWF": "Rwandan francs", "KES": "Kenyan shillings", "UGX": "Ugandan shillings",
    "BIF": "Burundian francs", "CDF": "Congolese francs", "ETB": "Ethiopian birr", "ZMW": "Zambian kwacha", "MWK": "Malawian kwacha",
    "NGN": "Nigerian naira", "GHS": "Ghanaian cedis", "ZAR": "South African rand", "XOF": "CFA francs", "XAF": "CFA francs",
    "USD": "US dollars", "EUR": "euros", "GBP": "pounds sterling", "CNY": "Chinese yuan", "INR": "Indian rupees", "AED": "UAE dirhams",
}
ZERO_DECIMAL = {"TZS", "RWF", "UGX", "BIF", "CDF", "XOF", "XAF", "KES"}  # printed whole: these documents show no cents


def _below_thousand(n: int) -> str:
    words = []
    if n >= 100:
        words.append(f"{ONES[n // 100]} hundred")
        n %= 100
    if n >= 20:
        words.append(TENS[n // 10] + (f"-{ONES[n % 10]}" if n % 10 else ""))
    elif n:
        words.append(ONES[n])
    return " ".join(words)


def integer_words(n: int) -> str:
    if n == 0:
        return "zero"
    parts = []
    for value, name in SCALES:
        if n >= value:
            parts.append(f"{_below_thousand(n // value)} {name}")
            n %= value
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def amount_in_words(amount, currency: str) -> str:
    code = (currency or "").upper()
    value = Decimal(str(amount or 0)).copy_abs().quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole = int(value)
    cents = int((value - whole) * 100)
    name = CURRENCY_WORDS.get(code, code)
    text = f"{integer_words(whole)} {name}"
    if cents and code not in ZERO_DECIMAL:
        text += f" and {cents:02d}/100"
    text += " only"
    return text[0].upper() + text[1:]
