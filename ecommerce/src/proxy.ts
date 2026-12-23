import { NextRequest, NextResponse } from "next/server";

/** Hostname → shop. `fly.shop.pesaa.io` (or `fly.localhost:3004` in development) serves the shop "fly" at the site root:
 *  the request is rewritten to /fly/… and `x-shop-base` tells the pages their links have no /fly prefix.
 *  Any other host serves shops by path (localhost:3004/fly). SHOP_DOMAINS lists the shop root domains (comma-separated).
 *  Custom domains can later be mapped to a shop here without changing the pages. */
const ROOTS = (process.env.SHOP_DOMAINS || "shop.pesaa.io,localhost").split(",").map((d) => d.trim().toLowerCase()).filter(Boolean);

function shopFromHost(host: string): string | null {
  const h = host.toLowerCase().split(":")[0];
  for (const root of ROOTS) {
    if (h.endsWith(`.${root}`)) {
      const sub = h.slice(0, -(root.length + 1));
      if (sub && !sub.includes(".") && sub !== "www") return sub;
    }
  }
  return null;
}

export function proxy(request: NextRequest) {
  const slug = shopFromHost(request.headers.get("host") ?? "");
  if (!slug) return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = `/${slug}${url.pathname === "/" ? "" : url.pathname}`;
  const headers = new Headers(request.headers);
  headers.set("x-shop-base", "");
  return NextResponse.rewrite(url, { request: { headers } });
}

export const config = {
  matcher: ["/((?!shop-api|_next/static|_next/image|branding|favicon.ico|.*\\.[a-z0-9]+$).*)"],
};
