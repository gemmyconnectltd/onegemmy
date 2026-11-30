/** An amount written in English words for printed documents ("Six hundred fourteen thousand Tanzanian shillings only").
 *  Mirrors backend app/core/amount_words.py: keep the two the same so the screen and the PDF read alike. */
const ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
  "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"];
const TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
const SCALES: [number, string][] = [[1e12, "trillion"], [1e9, "billion"], [1e6, "million"], [1000, "thousand"]];
const CURRENCY_WORDS: Record<string, string> = {
  TZS: "Tanzanian shillings", RWF: "Rwandan francs", KES: "Kenyan shillings", UGX: "Ugandan shillings",
  BIF: "Burundian francs", CDF: "Congolese francs", ETB: "Ethiopian birr", ZMW: "Zambian kwacha", MWK: "Malawian kwacha",
  NGN: "Nigerian naira", GHS: "Ghanaian cedis", ZAR: "South African rand", XOF: "CFA francs", XAF: "CFA francs",
  USD: "US dollars", EUR: "euros", GBP: "pounds sterling", CNY: "Chinese yuan", INR: "Indian rupees", AED: "UAE dirhams",
};
const ZERO_DECIMAL = new Set(["TZS", "RWF", "UGX", "BIF", "CDF", "XOF", "XAF", "KES"]);

function belowThousand(n: number): string {
  const words: string[] = [];
  if (n >= 100) { words.push(`${ONES[Math.floor(n / 100)]} hundred`); n %= 100; }
  if (n >= 20) words.push(TENS[Math.floor(n / 10)] + (n % 10 ? `-${ONES[n % 10]}` : ""));
  else if (n) words.push(ONES[n]);
  return words.join(" ");
}

export function integerWords(n: number): string {
  if (n === 0) return "zero";
  const parts: string[] = [];
  for (const [value, name] of SCALES) {
    if (n >= value) { parts.push(`${belowThousand(Math.floor(n / value))} ${name}`); n %= value; }
  }
  if (n) parts.push(belowThousand(n));
  return parts.join(" ");
}

export function amountInWords(amount: number | string, currency: string): string {
  const code = (currency || "").toUpperCase();
  const value = Math.round(Math.abs(Number(amount) || 0) * 100);
  const whole = Math.floor(value / 100), cents = value % 100;
  let text = `${integerWords(whole)} ${CURRENCY_WORDS[code] ?? code}`;
  if (cents && !ZERO_DECIMAL.has(code)) text += ` and ${String(cents).padStart(2, "0")}/100`;
  text += " only";
  return text[0].toUpperCase() + text.slice(1);
}
