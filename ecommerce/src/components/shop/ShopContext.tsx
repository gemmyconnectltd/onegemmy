"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { Account, Session, Shop } from "@/lib/api";

export type CartLine = {
  key: string; product_id: string; variant_id: string | null; packaging_id: string | null;
  name: string; option: string | null; price: number; image_url: string | null;
  quantity: number; max: number | null; whole: boolean;
};

type Ctx = {
  shop: Shop; base: string; href: (path?: string) => string;
  lines: CartLine[]; ready: boolean; count: number; subtotal: number;
  add: (line: Omit<CartLine, "key" | "quantity">, quantity: number) => void;
  setQuantity: (key: string, quantity: number) => void;
  remove: (key: string) => void;
  replace: (lines: CartLine[]) => void;
  clear: () => void;
  /** The signed-in shop customer (this shop only), kept in this browser. */
  account: Account | null; token: string | null;
  signIn: (session: Session) => void;
  setAccount: (account: Account) => void;
  signOut: () => void;
};

const ShopCtx = createContext<Ctx | null>(null);

export const lineKey = (product: string, variant: string | null, pack: string | null) => `${product}:${variant ?? ""}:${pack ?? ""}`;

/** A quantity the cart accepts: positive, whole where the product is sold in whole units, never above what is in stock. */
export function clampQuantity(value: number, max: number | null, whole: boolean): number {
  let q = Number.isFinite(value) ? value : 1;
  q = whole ? Math.floor(q) : Math.round(q * 1000) / 1000;
  if (max != null) q = Math.min(q, whole ? Math.floor(max) : max);
  return Math.max(whole ? 1 : 0.001, q);
}

/** The shop (business, base path for links) and its cart. The cart is kept in this browser, one per shop. */
export function ShopProvider({ shop, base, children }: { shop: Shop; base: string; children: React.ReactNode }) {
  const storageKey = `pesaa-shop-cart:${shop.slug}`;
  const authKey = `pesaa-shop-auth:${shop.slug}`;
  const [lines, setLines] = useState<CartLine[]>([]);
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
      // eslint-disable-next-line react-hooks/set-state-in-effect -- reading the saved cart once, after hydration
      if (Array.isArray(saved)) setLines(saved.filter((l) => l && typeof l.key === "string" && l.quantity > 0));
    } catch { /* an unreadable cart starts empty */ }
    try {
      const saved = JSON.parse(localStorage.getItem(authKey) || "null");
      if (saved?.token && saved?.account) setSession(saved);
    } catch { /* signed out */ }
    setReady(true);
    const sync = (e: StorageEvent) => { if (e.key === storageKey) { try { setLines(JSON.parse(e.newValue || "[]")); } catch { setLines([]); } } };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [storageKey, authKey]);

  const keepSession = useCallback((next: Session | null) => {
    setSession(next);
    try { if (next) localStorage.setItem(authKey, JSON.stringify(next)); else localStorage.removeItem(authKey); } catch { /* this visit only */ }
  }, [authKey]);

  const save = useCallback((next: CartLine[]) => {
    setLines(next);
    try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* private mode: the cart lasts for this visit */ }
  }, [storageKey]);

  const value = useMemo<Ctx>(() => {
    const href = (path = "") => `${base}${path}` || "/";
    return {
      shop, base, href, lines, ready,
      count: lines.reduce((n, l) => n + l.quantity, 0),
      subtotal: lines.reduce((n, l) => n + l.price * l.quantity, 0),
      add: (line, quantity) => {
        const key = lineKey(line.product_id, line.variant_id, line.packaging_id);
        const found = lines.find((l) => l.key === key);
        const merged = { ...line, key, quantity: clampQuantity((found?.quantity ?? 0) + quantity, line.max, line.whole) };
        save(found ? lines.map((l) => (l.key === key ? merged : l)) : [...lines, merged]);
      },
      setQuantity: (key, quantity) => save(lines.map((l) => (l.key === key ? { ...l, quantity: clampQuantity(quantity, l.max, l.whole) } : l))),
      remove: (key) => save(lines.filter((l) => l.key !== key)),
      replace: save,
      clear: () => save([]),
      account: session?.account ?? null, token: session?.token ?? null,
      signIn: keepSession,
      setAccount: (account) => session && keepSession({ ...session, account }),
      signOut: () => keepSession(null),
    };
  }, [shop, base, lines, ready, save, session, keepSession]);

  return <ShopCtx.Provider value={value}>{children}</ShopCtx.Provider>;
}

export function useShop(): Ctx {
  const ctx = useContext(ShopCtx);
  if (!ctx) throw new Error("useShop is used outside a shop");
  return ctx;
}
