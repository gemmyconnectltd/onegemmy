import { request } from "./client";
import type { SingleResponse } from "./types";

// Tax rule templates (backend: /admin/tax/*). Templates only seed new copies in a business: its own codes and approved versions are never changed from here.

export type TaxType = "vat" | "withholding" | "paye" | "rssb_employee" | "rssb_employer" | "excise" | "corporate_income" | "other";
export const TAX_TYPES: { value: TaxType; label: string }[] = [
  { value: "vat", label: "VAT" }, { value: "withholding", label: "Withholding tax" }, { value: "paye", label: "PAYE" },
  { value: "rssb_employee", label: "RSSB (employee)" }, { value: "rssb_employer", label: "RSSB (employer)" }, { value: "excise", label: "Excise duty" },
  { value: "corporate_income", label: "Corporate income tax" }, { value: "other", label: "Other" },
];
export interface Jurisdiction { id: string; code: string; name: string; currency: string; authority: string | null; is_active: boolean; notes: string | null; templates: number;
  /** Templates still waiting for professional review. */ pending?: number;
  /** Live: active businesses whose tax country this is (it follows their base currency and country). */ businesses?: number }
export interface Bracket { upto: string | null; rate: string }
export interface TaxTemplate {
  id: string; jurisdiction_id: string; tax_type: TaxType; tax_type_label: string; code: string; name: string; treatment: string | null; method: "percentage" | "brackets" | "fixed";
  rate: string | null; brackets: Bracket[] | null; recoverable: boolean | null; effective_from: string; effective_to: string | null;
  status: "pending_review" | "approved" | "retired"; review_reference: string | null; source: string | null; notes: string | null; updated_at: string | null;
}
export type JurisdictionInput = Omit<Jurisdiction, "id" | "templates" | "pending" | "businesses">;
export type TemplateInput = Omit<TaxTemplate, "id" | "tax_type_label" | "updated_at">;

const B = "/admin/tax";
const send = <T,>(method: string, path: string, body: unknown) => request<SingleResponse<T>>(`${B}${path}`, { method, body: JSON.stringify(body) });
export const taxTemplatesApi = {
  jurisdictions: () => request<SingleResponse<Jurisdiction[]>>(`${B}/jurisdictions`),
  templates: (jurisdictionId?: string) => request<SingleResponse<TaxTemplate[]>>(`${B}/templates${jurisdictionId ? `?jurisdiction_id=${jurisdictionId}` : ""}`),
  saveJurisdiction: ({ id, ...body }: JurisdictionInput & { id?: string }) => send<{ id: string }>(id ? "PATCH" : "POST", id ? `/jurisdictions/${id}` : "/jurisdictions", body),
  saveTemplate: ({ id, ...body }: TemplateInput & { id?: string }) => send<TaxTemplate>(id ? "PATCH" : "POST", id ? `/templates/${id}` : "/templates", body),
};
