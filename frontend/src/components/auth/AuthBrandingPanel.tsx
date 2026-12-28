"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, BarChart3, Package, ShoppingCart, Store, Users, Wallet, type LucideIcon } from "lucide-react";
import { SITE_URL } from "@/lib/links";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { siteConfig } from "@/lib/config";

// What Pesaa does, in the owner's words. Product statements only: never present these as customer quotes.
const HIGHLIGHTS: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: ShoppingCart, title: "Sell faster", body: "Ring up sales at the till, even when the internet drops, and print or share the receipt." },
  { icon: Package, title: "Know your stock", body: "See what’s in every branch, what’s running low and what to reorder, as it sells." },
  { icon: Wallet, title: "Books that keep themselves", body: "Every sale, purchase and expense posts to your accounts automatically." },
  { icon: Users, title: "Your team, your rules", body: "Give each cashier and manager their own login and only the access they need." },
  { icon: Store, title: "Every branch in one place", body: "Run one shop or many from the same account, with prices and stock per branch." },
  { icon: BarChart3, title: "Clear numbers, every day", body: "Sales, profit and debts at a glance, so you decide with facts." },
];
const ROTATE_MS = 6000;

/** Shared left-hand panel for the auth pages (login, register): back to the website, the logo, the promise and a rotating
 *  highlight. Kept as one component so login and register never drift apart. Calm, light surface; follows the theme. */
export function AuthBrandingPanel() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (paused || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const timer = window.setInterval(() => setIndex(i => (i + 1) % HIGHLIGHTS.length), ROTATE_MS);
    return () => window.clearInterval(timer);
  }, [paused]);
  const item = HIGHLIGHTS[index];
  const Icon = item.icon;

  return (
    <div className="relative hidden overflow-hidden border-r border-border bg-surface lg:flex lg:w-[45%]">
      <div aria-hidden="true" className="absolute inset-0 bg-gradient-to-br from-card via-surface to-primary/5" />
      <div aria-hidden="true" className="absolute -right-32 -top-32 h-96 w-96 rounded-full bg-primary/10 blur-3xl" />
      <div aria-hidden="true" className="absolute -bottom-40 -left-24 h-96 w-96 rounded-full bg-primary/5 blur-3xl" />

      <div className="relative z-10 flex w-full flex-col p-8 xl:p-10">
        <a href={SITE_URL} className="inline-flex w-fit items-center gap-2 rounded-full border border-border bg-card px-4 py-2 text-sm font-medium text-muted shadow-sm transition-colors hover:border-primary/40 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          <ArrowLeft size={15} aria-hidden="true" />Back to home
        </a>

        <div className="m-auto flex w-full max-w-md flex-col items-center py-10 text-center">
          <a href={SITE_URL} aria-label={`${siteConfig.name} website`} className="rounded-lg focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent">
            <BrandLogo variant="auto" height={44} priority />
          </a>
          <p className="mt-6 text-xl font-semibold tracking-tight text-foreground xl:text-2xl">Run, grow and simplify your business.</p>
          <p className="mt-2 text-sm text-muted">Sales, stock, money and people, together in one place.</p>

          <section
            aria-roledescription="carousel"
            aria-label="What you can do with Pesaa"
            onMouseEnter={() => setPaused(true)}
            onMouseLeave={() => setPaused(false)}
            onFocus={() => setPaused(true)}
            onBlur={() => setPaused(false)}
            className="mt-12 w-full"
          >
            <div key={index} aria-live={paused ? "polite" : "off"} className="auth-highlight rounded-2xl border border-border bg-card p-6 text-left shadow-sm">
              <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-primary/10 text-accent"><Icon size={20} aria-hidden="true" /></span>
              <h2 className="mt-4 text-lg font-bold text-foreground">{item.title}</h2>
              <p className="mt-1.5 text-sm leading-relaxed text-muted">{item.body}</p>
            </div>
            <div className="mt-5 flex justify-center gap-1.5">
              {HIGHLIGHTS.map((h, i) => (
                <button
                  key={h.title}
                  type="button"
                  aria-label={`Show: ${h.title}`}
                  aria-current={i === index ? "true" : undefined}
                  onClick={() => setIndex(i)}
                  className="flex h-6 items-center justify-center px-0.5"
                >
                  <span className={`block h-1.5 rounded-full transition-all duration-300 ${i === index ? "w-6 bg-accent" : "w-1.5 bg-border hover:bg-muted"}`} />
                </button>
              ))}
            </div>
          </section>
        </div>

        <p className="text-xs text-muted">&copy; {new Date().getFullYear()} {siteConfig.company}. All rights reserved.</p>
      </div>
    </div>
  );
}
