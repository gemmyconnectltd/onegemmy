"use client";

import Link from "next/link";
import { LogoMark } from "@/components/ui/LogoMark";
import { useShop } from "./ShopContext";

export function ShopFooter() {
  const { shop, href } = useShop();
  return (
    <footer className="mt-8 border-t border-border bg-surface">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 text-sm sm:grid-cols-3 sm:px-6">
        <div>
          <p className="font-semibold">{shop.name}</p>
          {shop.description && <p className="mt-1 line-clamp-3 text-muted">{shop.description}</p>}
        </div>
        <nav aria-label="Footer">
          <p className="font-semibold">Shop</p>
          <ul className="mt-1 flex flex-col gap-1 text-muted">
            <li><Link href={href("/products")} className="hover:text-foreground">All products</Link></li>
            <li><Link href={href("/account")} className="hover:text-foreground">My account and orders</Link></li>
            <li><Link href={href("/cart")} className="hover:text-foreground">Cart</Link></li>
            <li><Link href={href("/policies")} className="hover:text-foreground">Delivery and store policies</Link></li>
          </ul>
        </nav>
        <div>
          <p className="font-semibold">Contact</p>
          <ul className="mt-1 flex flex-col gap-1 text-muted">
            {shop.phone && <li><a href={`tel:${shop.phone.replace(/\s/g, "")}`} className="hover:text-foreground">{shop.phone}</a></li>}
            {shop.email && <li><a href={`mailto:${shop.email}`} className="hover:text-foreground">{shop.email}</a></li>}
            {shop.address && <li>{shop.address}</li>}
            {!shop.phone && !shop.email && !shop.address && <li>Contact details will appear here.</li>}
          </ul>
        </div>
      </div>
      <div className="border-t border-border">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3 text-xs text-muted sm:px-6">
          <span>© {new Date().getFullYear()} {shop.name}</span>
          <a href="https://pesaa.io" className="inline-flex items-center gap-1.5 hover:text-foreground"><LogoMark size={14} /> Powered by Pesaa</a>
        </div>
      </div>
    </footer>
  );
}
