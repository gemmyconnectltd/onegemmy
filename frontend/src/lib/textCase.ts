/** Display formatting for product names on receipts and invoices; the stored name is never changed. Same rules as the server's
 *  app/core/text.py, so the printed PDF and the screen agree:
 *  "INYANGE TETRA FINO MILK" → "Inyange Tetra Fino Milk", "paper bag size" → "Paper Bag Size", "250g HAMMER" → "250g Hammer",
 *  while sizes and codes (250g, 1L, BS-2603), abbreviations (TV, LED) and brand spellings (iPhone) stay as written. */
const SMALL = new Set(["a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "x"]);
const ACRONYMS = new Set(["TV", "LED", "LCD", "USB", "HDMI", "PC", "SIM", "ID", "UHT", "PVC", "GB", "TB", "MB", "SSD", "HD", "UHD", "AC", "DC",
  "ABS", "ATM", "GPS", "CD", "DVD", "SD", "XL", "XXL", "XS", "VIP", "RRA", "EBM", "UK", "USA", "EU", "DRC", "RW", "NFC"]);

const isUpper = (s: string) => s === s.toUpperCase() && s !== s.toLowerCase();

function word(w: string, first: boolean, shouting: boolean): string {
  const core = w.replace(/^\W+|\W+$/g, "");
  if (!core) return w;
  if (/\d/.test(core) || ACRONYMS.has(core.toUpperCase())) return w;
  if (!shouting && ((isUpper(core) && core.length <= 4) || (!isUpper(core) && /[A-Z]/.test(core.slice(1))))) return w;
  if (!first && SMALL.has(core.toLowerCase())) return w.toLowerCase();
  const lead = w.match(/^[("'[-]*/)?.[0] ?? "";
  return lead + w.slice(lead.length).split("-").map((p) => p.slice(0, 1).toUpperCase() + p.slice(1).toLowerCase()).join("-");
}

export function titleCase(name: string | null | undefined): string {
  if (!name) return name ?? "";
  const letters = name.split(/\s+/).filter((w) => !/\d/.test(w)).join("").replace(/[^A-Za-z]/g, "");
  const shouting = letters.length > 0 && letters === letters.toUpperCase();
  let first = true;
  return name.trim().split(/(\s+)/).map((w) => {
    if (!w || /^\s+$/.test(w)) return w;
    const out = word(w, first, shouting);
    first = false;
    return out;
  }).join("");
}
