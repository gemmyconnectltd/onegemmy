import Link from "next/link";
import { ThemeSwitcher } from "@/components/ui/ThemeToggle";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { type CmsMenuItem, cmsHref, getCmsMenus, getCmsSettings, isExternal } from "@/lib/cms";
import { siteConfig } from "@/lib/site";

// Built-in columns, used until menus are published in Super Admin › Website › Navigation.
const BUILT_IN: { key: string; title: string; items: CmsMenuItem[] }[] = [
  { key: "footer_product", title: "Product", items: [{ label: "Point of Sale", href: "/products/pos" }, { label: "Inventory", href: "/products/inventory" }, { label: "Accounting", href: "/products/accounting" }, { label: "Sales & CRM", href: "/products/customers" }, { label: "Pricing", href: "/pricing" }] },
  { key: "footer_company", title: "Company", items: [{ label: "About us", href: "/company#about" }, { label: "Our mission", href: "/company#mission" }, { label: "Our values", href: "/company#values" }, { label: "Careers", href: "/careers" }, { label: "Contact", href: "/contact" }] },
  { key: "footer_resources", title: "Resources", items: [{ label: "Blog", href: "/resources" }, { label: "Impact", href: "/impact" }, { label: "Sign In", href: "app:/login" }, { label: "Get Started", href: "app:/register" }] },
  { key: "footer_legal", title: "Legal", items: [{ label: "Privacy Policy", href: "/privacy" }, { label: "Terms of Service", href: "/terms" }, { label: "Security", href: "/security" }] },
];

export async function Footer({ appearance = "light", compact = false }: { appearance?: "dark" | "light"; compact?: boolean }) {
  const light = appearance === "light";
  const [menus, settings] = await Promise.all([getCmsMenus(), getCmsSettings()]);
  const company = settings?.company_name || siteConfig.company;
  const columns = BUILT_IN.map(c => ({ ...c, items: (menus?.[c.key]?.length ? menus[c.key] : c.items).filter(i => i.visible !== false) })).filter(c => c.items.length);
  const linkClass = `inline-block py-0.5 ${light ? "hover:text-accent" : "hover:text-white"} transition-colors`;
  return (
    <footer className={`${light ? "bg-card text-foreground border-t border-border" : "bg-[var(--brand-navy)] text-white"} ${compact ? "py-7 md:py-8" : light ? "py-10 md:py-12" : "py-12 md:py-16"} ${light ? "" : "px-4 sm:px-6 lg:px-8"}`}>
      <div className={light ? "landing-container" : "max-w-7xl mx-auto"}>
        <div className="grid grid-cols-2 gap-x-6 gap-y-10 md:grid-cols-4 lg:grid-cols-[1.5fr_repeat(4,minmax(0,1fr))] lg:gap-10 mb-8">
          <div className="col-span-2 md:col-span-4 lg:col-span-1">
            <Link href="/" aria-label={`${siteConfig.name} home`} className="flex items-center mb-4 w-fit focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/40 rounded-lg">
              <BrandLogo variant={light ? "auto" : "white"} height={30} />
            </Link>
            <p className={`${light ? "text-muted text-xs" : "text-white/50 text-sm"} leading-relaxed max-w-sm`}>
              {settings?.tagline || `All-in-one business management platform by ${siteConfig.company}.`}
            </p>
            {(settings?.email || settings?.phone || settings?.address) && <ul className={`mt-3 space-y-1 ${light ? "text-muted text-xs" : "text-white/50 text-sm"}`}>
              {settings.email && <li><a href={`mailto:${settings.email}`} className={linkClass}>{settings.email}</a></li>}
              {settings.phone && <li><a href={`tel:${settings.phone.replace(/\s+/g, "")}`} className={linkClass}>{settings.phone}</a></li>}
              {settings.address && <li>{settings.address}</li>}
            </ul>}
            {!!settings?.socials?.length && <ul className="mt-3 flex flex-wrap gap-3">{settings.socials.map(s => <li key={s.network}><a href={s.url} target="_blank" rel="noopener noreferrer" className={`${linkClass} text-xs font-medium capitalize ${light ? "text-muted" : "text-white/60"}`}>{s.network === "x" ? "X" : s.network}</a></li>)}</ul>}
          </div>
          {columns.map(column => <div key={column.key}>
            <h4 className={`font-bold mb-4 ${light ? "text-xs tracking-wide" : "text-sm uppercase tracking-wider"}`}>{column.title}</h4>
            <ul className={`space-y-2 ${light ? "text-muted text-xs" : "text-white/50 text-sm"}`}>
              {column.items.map(item => <li key={item.label + item.href}>{isExternal(item.href) || item.href.includes("#")
                ? <a href={cmsHref(item.href)} className={linkClass}>{item.label}</a>
                : <Link href={item.href} className={linkClass}>{item.label}</Link>}</li>)}
            </ul>
          </div>)}
        </div>
        <div className={`border-t ${light ? "border-border" : "border-white/10"} pt-6 flex flex-col md:flex-row justify-between items-center gap-4`}>
          <p className={`${light ? "text-muted text-[11px]" : "text-white/40 text-sm"}`}>
            &copy; {new Date().getFullYear()} {settings?.copyright || `${company}. All rights reserved.`}
          </p>
          <div className="flex flex-col items-center gap-3 sm:flex-row sm:gap-5"><p className={`${light ? "text-muted text-[11px]" : "text-white/40 text-sm"}`}>Built with care in Rwanda</p><ThemeSwitcher tone={light ? "default" : "inverse"} /></div>
        </div>
      </div>
    </footer>
  );
}
