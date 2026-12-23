import type { Metadata } from "next";
import Link from "next/link";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { LayoutGrid, List } from "lucide-react";
import { serverGet, type Page, type ProductCard } from "@/lib/api";
import { getShop } from "@/lib/shop";
import { ProductGrid } from "@/components/shop/ProductGrid";
import { buttonVariants } from "@/components/ui/Button";

type Search = { q?: string; category?: string; min?: string; max?: string; stock?: string; featured?: string; sort?: string; view?: string; page?: string };
const SORTS = [["newest", "Newest"], ["price_asc", "Price: low to high"], ["price_desc", "Price: high to low"], ["name", "Name"]] as const;

export async function generateMetadata({ params, searchParams }: { params: Promise<{ shop: string }>; searchParams: Promise<Search> }): Promise<Metadata> {
  const [{ shop: slug }, sp] = await Promise.all([params, searchParams]);
  const shop = await getShop(slug).catch(() => null);
  const category = shop?.categories.find((c) => c.id === sp.category);
  return { title: sp.q ? `Search: ${sp.q}` : category?.name ?? "All products" };
}

const num = (v?: string) => (v && /^\d+(\.\d+)?$/.test(v) ? v : undefined);

export default async function Catalogue({ params, searchParams }: { params: Promise<{ shop: string }>; searchParams: Promise<Search> }) {
  const [{ shop: slug }, sp] = await Promise.all([params, searchParams]);
  const shop = await getShop(slug);
  if (!shop) notFound();
  const base = (await headers()).get("x-shop-base") ?? `/${shop.slug}`;
  const f = {
    q: (sp.q ?? "").trim().slice(0, 100) || undefined, category: shop.categories.find((c) => c.id === sp.category)?.id,
    min: num(sp.min), max: num(sp.max), stock: sp.stock === "1" ? "1" : undefined, featured: sp.featured === "1" ? "1" : undefined,
    sort: SORTS.some(([k]) => k === sp.sort) ? sp.sort : undefined, view: sp.view === "list" ? "list" : undefined,
  };
  const page = Math.max(1, Number.parseInt(sp.page ?? "1", 10) || 1);
  const api = new URLSearchParams({ page: String(page), per_page: "24", sort: f.sort ?? "newest" });
  if (f.q) api.set("q", f.q);
  if (f.category) api.set("category_id", f.category);
  if (f.min) api.set("min_price", f.min);
  if (f.max) api.set("max_price", f.max);
  if (f.stock) api.set("in_stock", "true");
  if (f.featured) api.set("featured", "true");
  const result = await serverGet<Page<ProductCard>>(`${encodeURIComponent(shop.slug)}/products?${api}`);
  const link = (next: Partial<typeof f> & { page?: string }) => {
    const merged: Record<string, string | undefined> = { ...f, page: undefined, ...next };
    const p = new URLSearchParams(Object.entries(merged).filter(([, v]) => v) as [string, string][]);
    return `${base}/products${p.size ? `?${p}` : ""}`;
  };
  const category = shop.categories.find((c) => c.id === f.category);
  const filtered = Boolean(f.q || f.category || f.min || f.max || f.stock || f.featured);
  const title = f.q ? `Results for “${f.q}”` : f.featured ? "Featured" : category?.name ?? "All products";

  return (
    <div className="grid gap-6 lg:grid-cols-[240px_1fr]">
      <aside aria-label="Filters" className="lg:sticky lg:top-32 lg:self-start">
        <form action={`${base}/products`} method="get" className="flex flex-col gap-4 rounded-xl border border-border bg-card p-4">
          {f.q && <input type="hidden" name="q" value={f.q} />}
          {f.sort && <input type="hidden" name="sort" value={f.sort} />}
          {f.view && <input type="hidden" name="view" value={f.view} />}
          {f.featured && <input type="hidden" name="featured" value="1" />}
          <div>
            <label htmlFor="category" className="pesaa-label">Category</label>
            <select id="category" name="category" defaultValue={f.category ?? ""} className="pesaa-control">
              <option value="">All categories</option>
              {shop.categories.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.products})</option>)}
            </select>
          </div>
          <fieldset>
            <legend className="pesaa-label">Price ({shop.currency})</legend>
            <div className="flex items-center gap-2">
              <input name="min" inputMode="decimal" defaultValue={f.min} placeholder="Min" aria-label="Minimum price" className="pesaa-control" />
              <span className="text-muted" aria-hidden>–</span>
              <input name="max" inputMode="decimal" defaultValue={f.max} placeholder="Max" aria-label="Maximum price" className="pesaa-control" />
            </div>
          </fieldset>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="stock" value="1" defaultChecked={Boolean(f.stock)} className="size-4 accent-[var(--primary)]" /> In stock only
          </label>
          <div className="flex gap-2">
            <button type="submit" className={buttonVariants({ size: "sm", className: "flex-1" })}>Apply</button>
            {filtered && <Link href={link({ q: undefined, category: undefined, min: undefined, max: undefined, stock: undefined, featured: undefined })} className={buttonVariants({ variant: "ghost", size: "sm" })}>Clear</Link>}
          </div>
        </form>
      </aside>

      <section aria-labelledby="catalogue-title">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 id="catalogue-title" className="pesaa-page-title">{title}</h1>
            <p className="text-sm text-muted">{result?.total ?? 0} product{result?.total === 1 ? "" : "s"}</p>
          </div>
          <div className="flex items-center gap-2">
            <form action={`${base}/products`} method="get" className="flex items-center gap-2">
              {Object.entries(f).filter(([k, v]) => v && k !== "sort").map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
              <label htmlFor="sort" className="sr-only">Sort by</label>
              <select id="sort" name="sort" defaultValue={f.sort ?? "newest"} className="pesaa-control w-auto">
                {SORTS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
              <button type="submit" className={buttonVariants({ variant: "outline", size: "sm" })}>Sort</button>
            </form>
            <div className="flex rounded-lg border border-border" role="group" aria-label="View">
              <Link href={link({ view: undefined, page: String(page) })} aria-label="Grid view" aria-current={!f.view ? "true" : undefined}
                className={`inline-flex size-9 items-center justify-center rounded-l-lg ${!f.view ? "bg-surface text-foreground" : "text-muted"}`}><LayoutGrid className="size-4" /></Link>
              <Link href={link({ view: "list", page: String(page) })} aria-label="List view" aria-current={f.view ? "true" : undefined}
                className={`inline-flex size-9 items-center justify-center rounded-r-lg ${f.view ? "bg-surface text-foreground" : "text-muted"}`}><List className="size-4" /></Link>
            </div>
          </div>
        </div>

        {!result ? (
          <p role="alert" className="text-sm text-muted">The products couldn&apos;t be loaded. Refresh the page to try again.</p>
        ) : result.items.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border px-6 py-12 text-center">
            <p className="pesaa-card-title">{f.q ? "No products match your search" : filtered ? "No products match these filters" : "No products yet"}</p>
            <p className="mt-1 text-sm text-muted">{filtered ? "Try another word, a wider price range or another category." : `${shop.name} hasn't added products yet.`}</p>
            {filtered && <Link href={link({ q: undefined, category: undefined, min: undefined, max: undefined, stock: undefined, featured: undefined })} className={buttonVariants({ variant: "outline", className: "mt-4" })}>Clear filters</Link>}
          </div>
        ) : (
          <ProductGrid products={result.items} view={f.view === "list" ? "list" : "grid"} />
        )}

        {result && result.total_pages > 1 && (
          <nav aria-label="Pages" className="mt-6 flex items-center justify-center gap-3 text-sm">
            {page > 1 && <Link href={link({ page: String(page - 1) })} className={buttonVariants({ variant: "outline", size: "sm" })}>Previous</Link>}
            <span className="text-muted">Page {page} of {result.total_pages}</span>
            {page < result.total_pages && <Link href={link({ page: String(page + 1) })} className={buttonVariants({ variant: "outline", size: "sm" })}>Next</Link>}
          </nav>
        )}
      </section>
    </div>
  );
}
