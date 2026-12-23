"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Menu, Search, ShoppingCart, User, X } from "lucide-react";
import { Suspense, useState } from "react";
import { imageUrl } from "@/lib/api";
import { useShop } from "./ShopContext";

function SearchBox({ onDone }: { onDone?: () => void }) {
  const { href } = useShop();
  const router = useRouter();
  const params = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  return (
    <form role="search" className="relative w-full" onSubmit={(e) => {
      e.preventDefault();
      const query = new URLSearchParams();
      if (q.trim()) query.set("q", q.trim());
      router.push(`${href("/products")}${query.size ? `?${query}` : ""}`);
      onDone?.();
    }}>
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name, SKU or barcode" aria-label="Search products"
        className="pesaa-control pl-9" maxLength={100} />
    </form>
  );
}

export function ShopHeader() {
  const { shop, href, count, ready, account } = useShop();
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  const logo = imageUrl(shop.logo_url);
  const nav = [{ label: "All products", path: "/products" }, ...shop.categories.slice(0, 5).map((c) => ({ label: c.name, path: `/products?category=${c.id}` }))];
  const accountLabel = ready && account ? account.full_name.split(" ")[0] : "Sign in";
  return (
    <header className="sticky top-0 z-30 border-b border-border bg-background/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:px-6">
        <button type="button" className="inline-flex size-10 items-center justify-center rounded-lg hover:bg-surface lg:hidden"
          aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} aria-controls="shop-menu" onClick={() => setOpen(!open)}>
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
        <Link href={href("/")} className="flex min-w-0 shrink-0 items-center gap-2.5">
          {logo ? (
            // eslint-disable-next-line @next/next/no-img-element -- the business's own uploaded logo, served by the API
            <img src={logo} alt="" className="size-9 shrink-0 rounded-lg border border-border object-cover" />
          ) : (
            <span aria-hidden className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary text-sm font-semibold text-primary-foreground">
              {shop.name.slice(0, 1).toUpperCase()}
            </span>
          )}
          <span className="max-w-[40vw] truncate text-base font-semibold sm:max-w-xs">{shop.name}</span>
        </Link>
        <div className="mx-auto hidden w-full max-w-xl md:block">
          <Suspense><SearchBox /></Suspense>
        </div>
        <div className="ml-auto flex items-center gap-1 md:ml-0">
          <Link href={href("/account")} className="inline-flex h-10 items-center gap-2 rounded-lg px-2.5 text-sm hover:bg-surface"
            aria-label={account ? `My account (${account.full_name})` : "Sign in or create an account"}>
            <User className="size-5" aria-hidden /><span className="hidden sm:inline">{accountLabel}</span>
          </Link>
          <Link href={href("/cart")} className="relative inline-flex size-10 shrink-0 items-center justify-center rounded-lg hover:bg-surface"
            aria-label={`Cart, ${ready ? Math.round(count * 1000) / 1000 : 0} item${count === 1 ? "" : "s"}`} aria-current={pathname.endsWith("/cart") ? "page" : undefined}>
            <ShoppingCart className="size-5" />
            {ready && count > 0 && (
              <span className="absolute -right-0.5 -top-0.5 min-w-5 rounded-full bg-primary px-1 text-center text-[11px] font-semibold leading-5 text-primary-foreground">
                {count > 99 ? "99+" : Math.round(count * 1000) / 1000}
              </span>
            )}
          </Link>
        </div>
      </div>
      <div className="mx-auto hidden max-w-6xl px-4 sm:px-6 lg:block">
        <nav aria-label="Categories" className="-mb-px flex gap-1 overflow-x-auto pb-2">
          {nav.map((item) => (
            <Link key={item.path} href={href(item.path)} className="whitespace-nowrap rounded-lg px-3 py-1.5 text-sm text-muted hover:bg-surface hover:text-foreground">{item.label}</Link>
          ))}
        </nav>
      </div>
      <div className="px-4 pb-3 md:hidden"><Suspense><SearchBox /></Suspense></div>
      {open && (
        <div id="shop-menu" className="border-t border-border px-4 pb-4 pt-2 lg:hidden">
          <nav aria-label="Shop" className="flex flex-col">
            {nav.map((item) => (
              <Link key={item.path} href={href(item.path)} onClick={() => setOpen(false)} className="rounded-lg px-3 py-2.5 text-sm hover:bg-surface">{item.label}</Link>
            ))}
            <Link href={href("/account")} onClick={() => setOpen(false)} className="rounded-lg px-3 py-2.5 text-sm hover:bg-surface">{account ? "My account and orders" : "Sign in"}</Link>
            <Link href={href("/policies")} onClick={() => setOpen(false)} className="rounded-lg px-3 py-2.5 text-sm hover:bg-surface">Delivery and policies</Link>
          </nav>
        </div>
      )}
    </header>
  );
}
