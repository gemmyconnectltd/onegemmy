// The business details a business gives in its own onboarding (backend/app/modules/tenants/onboarding.py), so a business
// onboarded here by Pesaa staff is described exactly like one that set itself up. The stored values must stay the same
// as onboarding's: scripts/registration-options.test.mjs compares them.
import worldCountries from "world-countries";

export const BUSINESS_TYPES = [
  { value: "sole", label: "Sole Proprietorship", desc: "Individual-owned business" },
  { value: "partnership", label: "Partnership", desc: "Two or more owners" },
  { value: "llc", label: "Limited Liability (LLC)", desc: "Registered limited company" },
  { value: "franchise", label: "Franchise", desc: "Runs under another brand's licence" },
  { value: "unregistered", label: "Not Registered", desc: "Informal / unregistered" },
];

/** Industry: `value` is stored on the business; `label` (with examples in brackets) is only shown in dropdowns. */
export const INDUSTRIES = [
  { value: "Retail", label: "Retail (Shop, Supermarket, Boutique)" },
  { value: "Wholesale", label: "Wholesale (Bulk Supplier, Distributor)" },
  { value: "Retail & Wholesale", label: "Retail & Wholesale (Sells Both Ways)" },
  { value: "Manufacturing", label: "Manufacturing (Factory, Workshop, Food Processing)" },
  { value: "Services", label: "Services (Salon, Cleaning, Repairs)" },
  { value: "Hospitality", label: "Hospitality (Bar, Restaurant, Hotel)" },
  { value: "Technology", label: "Technology (Software, Electronics, IT)" },
  { value: "Agriculture", label: "Agriculture (Farm, Livestock, Agro-inputs)" },
  { value: "Construction", label: "Construction (Contractor, Building Materials)" },
  { value: "Healthcare", label: "Healthcare (Clinic, Hospital, Lab)" },
  { value: "Pharmacy", label: "Pharmacy (Drugstore, Medical Supplies)" },
  { value: "Education", label: "Education (School, Training Centre)" },
  { value: "Other", label: "Other" },
];
export const BUSINESS_CATEGORIES = ["Product-based", "Service-based", "Mixed (Products & Services)"];
export const EMPLOYEE_COUNTS = ["Just me", "2-5", "6-10", "11-50", "51-200", "200+"];
export const HEARD_ABOUT = ["Social media", "Friend or colleague", "Search engine", "Advertisement", "Other"];
export const CONTACT_OPTIONS = [["whatsapp", "WhatsApp"], ["phone", "Phone call"], ["email", "Email"], ["all", "All"]] as const;
export type PreferredContact = (typeof CONTACT_OPTIONS)[number][0];

function dialCode(idd?: { root?: string; suffixes?: string[] }): string {
  if (!idd?.root) return "";
  if (!idd.suffixes || idd.suffixes.length !== 1) return idd.root;
  return `${idd.root}${idd.suffixes[0]}`;
}

/** Every country with its calling code and currency, as on the signup form. */
export const SIGNUP_COUNTRIES = worldCountries
  .map((c) => ({ name: c.name.common, dial: dialCode(c.idd), currency: Object.keys(c.currencies ?? {})[0] }))
  .filter((c) => c.dial)
  .sort((a, b) => a.name.localeCompare(b.name));

/** Same rules as the signup form. */
export const isName = (v: string) => v.trim().length >= 2 && /^[\p{L}\s'\-]+$/u.test(v.trim());
export const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim());
export const phoneDigits = (v: string) => v.replace(/\D/g, "").length;
export const isReferral = (v: string) => v === "" || /^[A-Za-z0-9\-_]{3,20}$/.test(v);

/** What the onboarding form sends to POST /admin/tenants. */
export interface OnboardPayload {
  owner_full_name: string; owner_email: string; phone: string; preferred_contact: PreferredContact;
  name: string; slug: string; country: string; currency?: string;
  business_type: string; industry: string; business_category: string; employee_count: string; business_location: string;
  main_branch_name?: string; heard_about?: string; referral_code?: string;
}
