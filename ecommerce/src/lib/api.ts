/** Pesaa Shop API (backend app/modules/shop). Server components call the backend directly; the browser goes through /shop-api. */
export const API_URL = (process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/+$/, "");
const ORIGIN = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/api\/v\d+\/?$/, "");

export type Category = { id: string; name: string; products: number };
export type Shop = {
  name: string; slug: string; logo_url: string | null; brand_color: string | null; description: string | null;
  banner: { title: string; text: string | null } | null; phone: string | null; email: string | null; address: string | null;
  city: string | null; country: string | null; industry: string | null; currency: string; policies: string | null; vat_added: boolean;
  delivery: { enabled: boolean; fee: number; note: string | null };
  pickup: { enabled: boolean; branch: string | null; location: string | null; note: string | null };
  categories: Category[];
};
export type ProductCard = {
  id: string; name: string; sku: string | null; price: number | null; available: number | null; purchasable: boolean; image_url: string | null;
  category: { id: string; name: string } | null; has_variants: boolean; variant_count: number; unit: string | null; packages: string[];
  featured: boolean; whole_units: boolean;
};
export type Variant = { id: string; name: string; sku: string | null; price: number | null; available: number | null; image_url: string | null };
export type Package = { id: string; name: string; units_per_package: number; price: number | null };
export type ProductDetail = ProductCard & {
  description: string | null; barcode: string | null; images: string[]; variants: Variant[]; packages_detail: Package[]; related: ProductCard[];
};
export type Home = { featured: ProductCard[]; best_sellers: ProductCard[]; latest: ProductCard[] };
export type Page<T> = { items: T[]; total: number; page: number; page_size: number; total_pages: number };
export type Method = "delivery" | "pickup";
export type Quote = {
  lines: { product_id: string; variant_id: string | null; packaging_id: string | null; name: string; quantity: number; unit_price: number; line_total: number }[];
  subtotal: number; delivery_fee: number; tax: number; total: number; total_payable: number; vat_added: boolean;
};
export type TimelineStep = { key: string; label: string; at: string | null; done: boolean };
export type Order = {
  id: string; token: string; reference: string; status: string; order_status: string; payment_status: string; placed_at: string | null;
  currency: string; business: { name: string; phone: string | null; slug: string };
  items: { name: string; product_id: string | null; option: string | null; quantity: number; unit_price: number; line_total: number }[];
  subtotal: number; delivery_fee: number; discount: number; tax: number; total: number; paid: number; total_payable: number;
  fulfilment: {
    method: Method; name: string | null; phone: string | null; email: string | null; address: string | null; city: string | null;
    instructions: string | null; pickup: { branch: string; location: string | null } | null;
  };
  timeline: TimelineStep[];
};
export type OrderSummary = { id: string; token: string; reference: string; placed_at: string; status: string; payment_status: string; total: number; currency: string };
export type Account = { id: string; full_name: string; phone: string; email: string | null; has_password: boolean };
export type Session = { token: string; account: Account };
export type Address = { id: string; label: string | null; address: string; city: string; instructions: string | null; is_default: boolean };

export class ApiError extends Error {
  constructor(message: string, public status: number, public errors?: unknown) { super(message); }
}

type FieldError = { loc?: (string | number)[]; msg?: string };

async function read<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => null);
  if (!response.ok || !body?.success) {
    const detail = Array.isArray(body?.detail) ? (body.detail as FieldError[]) : null;
    const first = detail?.[0];
    const field = first?.loc?.[first.loc.length - 1];
    const message = body?.message || (first ? `Check ${String(field ?? "the details").replace(/_/g, " ")}: ${first.msg?.replace(/^Value error, /, "")}` : null);
    throw new ApiError(message || "Something went wrong. Try again.", response.status, body?.errors ?? detail);
  }
  return body.data as T;
}

/** Server side: a missing or closed shop (or product, or order) is null. */
export async function serverGet<T>(path: string): Promise<T | null> {
  const response = await fetch(`${API_URL}/public/shop/${path}`, { cache: "no-store" });
  if (response.status === 404) return null;
  return read<T>(response);
}

/** Browser side, with the shop customer's token when signed in. */
export async function clientFetch<T>(path: string, init?: { method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"; body?: unknown; token?: string | null }): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/shop-api/${path}`, {
      method: init?.method ?? "GET",
      headers: {
        ...(init?.body ? { "content-type": "application/json" } : {}),
        ...(init?.token ? { authorization: `Bearer ${init.token}` } : {}),
      },
      body: init?.body ? JSON.stringify(init.body) : undefined,
    });
  } catch {
    throw new ApiError("You seem to be offline. Check your connection and try again.", 0);
  }
  return read<T>(response);
}

/** Uploaded images are served by the API (/uploads/…). */
export function imageUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  return /^https?:\/\//.test(url) ? url : `${ORIGIN}${url.startsWith("/") ? "" : "/"}${url}`;
}

export function money(amount: number | null | undefined, currency: string): string {
  if (amount == null) return "";
  try {
    return new Intl.NumberFormat("en", { style: "currency", currency, maximumFractionDigits: Number.isInteger(amount) ? 0 : 2 }).format(amount);
  } catch {
    return `${currency} ${amount.toLocaleString("en")}`;
  }
}

export function when(iso: string | null): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
}
