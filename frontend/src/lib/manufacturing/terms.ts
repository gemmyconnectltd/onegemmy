"use client";
/** The manufacturing words, visible fields and quality check suggestions for this business's industry (Manufacturing Settings > Industry).
 *  The table lives in one place on the server (backend/app/modules/manufacturing/terminology.json) and comes from /manufacturing/terms.
 *  Screens read words only through this hook: no "if water" checks inside pages. Until the table loads (or if it can't), the general
 *  words below are used, so a label is never empty and never a key. Changing the industry changes words and visible fields only. */
import { useMfgTermsQuery } from "@/lib/api/hooks";
import type { ApiMfgTerms, MfgFieldGroup, MfgTerm } from "@/lib/api/manufacturing";
import { useAppConfig } from "@/lib/appConfig";

type Locale = "en" | "rw" | "sw";

/** The general words, the same as the server's "general" row (a test keeps them equal). */
export const GENERAL_WORDS: ApiMfgTerms["words"] = {
  bom: { en: { one: "Recipe", other: "Recipes" }, rw: { one: "Uburyo bwo gukora", other: "Uburyo bwo gukora" }, sw: { one: "Mapishi", other: "Mapishi" } },
  sku_profile: { en: { one: "Product details", other: "Product details" }, rw: { one: "Ibisobanuro by'igicuruzwa", other: "Ibisobanuro by'ibicuruzwa" }, sw: { one: "Maelezo ya bidhaa", other: "Maelezo ya bidhaa" } },
  components: { en: { one: "Material", other: "Materials" }, rw: { one: "Igikoresho", other: "Ibikoresho" }, sw: { one: "Kifaa", other: "Vifaa" } },
  finished_product: { en: { one: "Product", other: "Products" }, rw: { one: "Igicuruzwa", other: "Ibicuruzwa" }, sw: { one: "Bidhaa", other: "Bidhaa" } },
  good_units: { en: { one: "Good", other: "Good" }, rw: { one: "Bizima", other: "Bizima" }, sw: { one: "Nzuri", other: "Nzuri" } },
  container: { en: { one: "Container", other: "Containers" }, rw: { one: "Icyombo", other: "Ibyombo" }, sw: { one: "Chombo", other: "Vyombo" } },
};
export const GENERAL_FIELDS: ApiMfgTerms["fields"] = { volume: "more", container: "more", expiry: "more", batch_tracking: "show", packaging: "show", water_source: "more" };
export const GENERAL_CHECKS = ["Visual check", "Weight", "Label"];

export function makeTerms(data: ApiMfgTerms | undefined, locale: string) {
  const loc: Locale = locale === "rw" || locale === "sw" ? locale : "en";
  const word = (key: MfgTerm, plural = false) => {
    const forms = data?.words?.[key]?.[loc] ?? data?.words?.[key]?.en ?? GENERAL_WORDS[key][loc] ?? GENERAL_WORDS[key].en;
    return (plural ? forms.other : forms.one) || (plural ? GENERAL_WORDS[key].en.other : GENERAL_WORDS[key].en.one);
  };
  const industry = data?.industry ?? "general";
  return {
    industry,
    /** The word as a label ("Recipe", "Parts list"). */
    word,
    /** The word inside a sentence ("approve the recipe"). */
    lower: (key: MfgTerm, plural = false) => word(key, plural).toLowerCase(),
    /** The word with "a" or "an" in English ("an item", "a recipe"); other languages have no article. */
    a: (key: MfgTerm) => { const w = word(key).toLowerCase(); return loc === "en" ? `${/^[aeiou]/.test(w) ? "an" : "a"} ${w}` : w; },
    /** Whether a group of product detail fields is on the form ("show") or under More options ("more"). */
    field: (group: MfgFieldGroup) => data?.fields?.[group] ?? GENERAL_FIELDS[group],
    /** Suggested quality check names. Suggestions only: the user can type any name. */
    checks: data?.quality_checks?.length ? data.quality_checks : GENERAL_CHECKS,
  };
}

export type MfgTerms = ReturnType<typeof makeTerms>;

export function useMfgTerms(enabled = true): MfgTerms {
  const q = useMfgTermsQuery({ enabled });
  const { locale } = useAppConfig();
  return makeTerms(q.data, locale);
}

/** Navigation items that carry an industry word get it as their label; everything else is unchanged. */
export function withTerms<T extends { term?: MfgTerm; termPlural?: boolean }>(item: T, terms: MfgTerms, key: "name" | "label"): T {
  if (!item.term) return item;
  return { ...item, [key]: terms.word(item.term, key === "name" ? true : !!item.termPlural) };
}
