import type { LucideIcon } from "lucide-react";
import { Blocks, BookOpenText, ChartColumn, CircleHelp, Contact, CreditCard, Footprints, LayoutGrid, Megaphone, PanelTop, Quote, Shapes, SquareSplitHorizontal } from "lucide-react";
import type { WebSection } from "@/lib/api";

/** How each section type is named, explained and pictured in the editor. */
export const SECTION_TYPES: Record<string, { label: string; help: string; icon: LucideIcon }> = {
  hero: { label: "Hero", help: "The large heading at the top of a page, with buttons and an image.", icon: PanelTop },
  feature_grid: { label: "Feature grid", help: "Cards with an icon or image, title and text.", icon: LayoutGrid },
  media_split: { label: "Image and text", help: "Text beside an image, a laptop frame or two phones.", icon: SquareSplitHorizontal },
  stats: { label: "Figures", help: "Key numbers with labels.", icon: ChartColumn },
  testimonials: { label: "Testimonials", help: "Quotes from customers (only real, approved quotes).", icon: Quote },
  faq: { label: "Questions and answers", help: "Expandable questions.", icon: CircleHelp },
  cta: { label: "Call to action", help: "A banner with buttons.", icon: Megaphone },
  logo_strip: { label: "Logos", help: "A row of partner or certification logos.", icon: Shapes },
  rich_text: { label: "Text", help: "Headings, paragraphs, lists and quotes.", icon: BookOpenText },
  steps: { label: "Product / industry body", help: "Headline, introduction, steps, related pages and a note.", icon: Footprints },
  contact: { label: "Contact", help: "Contact details beside the contact form.", icon: Contact },
  pricing_intro: { label: "Pricing", help: "The live plans and prices, with an introduction.", icon: CreditCard },
  component: { label: "Built-in block", help: "A part of the site built in code (live data or interactive), placed here.", icon: Blocks },
};

const COMPONENT_LABEL: Record<string, string> = {
  product_directory: "All products (cards)", industry_directory: "All industries (cards)", industry_showcase: "Industry showcase", global_reach: "Global reach", global_reach_strip: "Global reach strip", trust_band: "Trust band (RRA, security, call to action)",
  trust_badges: "Trust badges", plan_comparison: "Plan comparison", pricing_plans: "Pricing plans", feature_showcase: "Feature tabs", product_demo: "Product demo", contact_form_component: "Contact form",
};

export const sectionLabel = (type: string) => SECTION_TYPES[type]?.label ?? type;

/** One line that tells sections apart at a glance: the heading, the first words of the text, or the block's name. */
export function sectionSummary(s: WebSection): string {
  const c = s.content as Record<string, unknown>;
  if (s.type === "component") return COMPONENT_LABEL[String(c.name)] ?? String(c.name ?? "");
  const first = [c.heading, c.headline, c.description, c.intro].find((v) => typeof v === "string" && v.trim()) as string | undefined;
  if (first) return first.replace(/\s+/g, " ");
  const body = Array.isArray(c.body) ? (c.body as { text?: string }[]).find((b) => b.text)?.text : undefined;
  if (body) return body.replace(/\s+/g, " ");
  const items = Array.isArray(c.items) ? c.items.length : 0;
  return items ? `${items} item${items === 1 ? "" : "s"}` : "Empty: click to add content";
}
