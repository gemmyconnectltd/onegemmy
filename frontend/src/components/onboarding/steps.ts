import { Building2, CreditCard, PartyPopper, Rocket, type LucideIcon } from "lucide-react";

/** Onboarding: one page per step, in this order. Whether a step is done comes from the backend (useOnboarding). */
export type StepKey = "welcome" | "business" | "plan" | "setup";
export const STEPS: { key: StepKey; title: string; href: string; icon: LucideIcon }[] = [
  { key: "welcome", title: "Welcome", href: "/onboarding", icon: PartyPopper },
  { key: "business", title: "Business details", href: "/onboarding/business", icon: Building2 },
  { key: "plan", title: "Choose your plan", href: "/onboarding/plan", icon: CreditCard },
  { key: "setup", title: "Get set up", href: "/onboarding/setup", icon: Rocket },
];
export const stepFor = (pathname: string) => STEPS.find(s => s.href === pathname) ?? STEPS[0];
export const hrefOf = (key: StepKey) => STEPS.find(s => s.key === key)!.href;

/** The branch count answered in Business details, kept for this session so the plan step can flag plans that allow fewer. */
const BRANCH_COUNT_KEY = "pesaa_onboarding_branches";
export function storedBranchCount(): number | null {
  if (typeof window === "undefined") return null;
  const n = Number(window.sessionStorage.getItem(BRANCH_COUNT_KEY));
  return Number.isInteger(n) && n >= 1 ? n : null;
}
export function rememberBranchCount(n: number) {
  if (typeof window !== "undefined") window.sessionStorage.setItem(BRANCH_COUNT_KEY, String(n));
}
