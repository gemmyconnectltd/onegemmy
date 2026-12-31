import { useAppConfig } from "@/lib/appConfig";

/** The till's words for refills and products made when sold, in English, Kinyarwanda and Swahili. Fixed here (not machine translated)
 *  so they can be reviewed; {c} is the container word the business typed (e.g. Jerrican), {n} a number, {m} a material, {p} a product. */
const WORDS = {
  question: { en: "Did the customer bring their own {c}?", rw: "Umukiriya yazanye {c} ye?", sw: "Je, mteja ameleta {c} yake?" },
  refill: { en: "Refill", rw: "Kuzuza", sw: "Kujaza" },
  refills: { en: "Refills", rw: "Kuzuza", sw: "Kujaza" },
  ownContainer: { en: "Customer's own {c}", rw: "{c} y'umukiriya", sw: "{c} ya mteja" },
  newContainer: { en: "New {c}", rw: "{c} nshya", sw: "{c} mpya" },
  comesWith: { en: "Comes with the {c}", rw: "Hamwe na {c}", sw: "Pamoja na {c}" },
  available: { en: "{n} available", rw: "{n} birahari", sw: "{n} zinapatikana" },
  inStock: { en: "{n} in stock", rw: "{n} biri mu bubiko", sw: "{n} ziko stoo" },
  outOfStock: { en: "Out of stock", rw: "Byashize", sw: "Zimeisha" },
  expired: { en: "Expired", rw: "Byararengeje igihe", sw: "Zimeisha muda" },
  short: { en: "Not enough {m}: {n} left", rw: "{m} ntihagije: hasigaye {n}", sw: "{m} haitoshi: zimebaki {n}" },
  noneLeft: { en: "Not enough {m}", rw: "{m} ntihagije", sw: "{m} haitoshi" },
  limitedBy: { en: "{m} runs out first", rw: "{m} ni yo izashira mbere", sw: "{m} itaisha kwanza" },
  checking: { en: "Checking stock…", rw: "Turareba ububiko…", sw: "Tunaangalia stoo…" },
  refillMissing: { en: "Refill not available here", rw: "Kuzuza ntibiboneka hano", sw: "Kujaza hakupatikani hapa" },
  cantAddOut: { en: "{p} is out of stock.", rw: "{p} byashize.", sw: "{p} imeisha." },
  cantAddShort: { en: "{p} can't be sold: not enough {m}.", rw: "{p} ntibishobora kugurishwa: {m} ntihagije.", sw: "{p} haiwezi kuuzwa: {m} haitoshi." },
  cantAddWhy: { en: "{p} can't be sold: {r}", rw: "{p} ntibishobora kugurishwa: {r}", sw: "{p} haiwezi kuuzwa: {r}" },
  // Sale options (Refill / Exchange / New): {c} is the container word of the business's industry (Manufacturing Settings > Industry).
  exchange: { en: "Exchange", rw: "Guhinduranya", sw: "Kubadilisha" },
  newOption: { en: "New", rw: "Gishya", sw: "Mpya" },
  emptyExchanged: { en: "Empty {c} exchanged", rw: "{c} irimo ubusa yahinduranyijwe", sw: "{c} tupu imebadilishwa" },
  newIncluded: { en: "New {c} included", rw: "Hamwe na {c} nshya", sw: "Pamoja na {c} mpya" },
  left: { en: "{n} left", rw: "Hasigaye {n}", sw: "Zimebaki {n}" },
  canBeSold: { en: "{n} can be sold", rw: "{n} bishobora kugurishwa", sw: "{n} zinaweza kuuzwa" },
  shortFlagged: { en: "Short: the sale will be flagged", rw: "Ntibihagije: igurisha rizagaragazwa", sw: "Haitoshi: mauzo yatawekwa alama" },
} as const;

export type RefillWord = keyof typeof WORDS;
type Vars = Partial<Record<"c" | "n" | "m" | "p" | "r", string | number>>;

export function refillWord(locale: string, key: RefillWord, vars: Vars = {}): string {
  const row = WORDS[key] as Record<string, string>;
  const text = row[locale] ?? row.en;
  return text.replace(/\{(\w)\}/g, (_, k: string) => String(vars[k as keyof Vars] ?? ""));
}

export function useRefillWords() {
  const { locale } = useAppConfig();
  return (key: RefillWord, vars?: Vars) => refillWord(locale, key, vars);
}

/** Made-when-sold products count as running short at or below this many units (their counts are large: litres ÷ litres per refill). */
export const MADE_AT_SALE_LOW = 100;
