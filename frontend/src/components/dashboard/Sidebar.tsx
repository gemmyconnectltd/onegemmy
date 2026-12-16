/* eslint-disable @next/next/no-img-element -- Tenant-uploaded logos retain their existing image handling. */
"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useAppConfig } from "@/lib/appConfig";
import { useMyEntitlements } from "@/lib/api/hooks";
import { useModuleBadges } from "@/lib/api/notifications";
import { sidebarPrimaryNavigation } from "@/lib/sidebarNavigation";
import { useMfgTerms, withTerms } from "@/lib/manufacturing/terms";
import { siteConfig } from "@/lib/config";
import { LogoMark } from "@/components/ui/LogoMark";
import { Drawer } from "@/components/ui/Drawer";
import { LogOut, Menu, PanelLeft, ChevronDown } from "lucide-react";
import { ADMIN_NAV_ITEMS, isPrimaryActive, type PrimaryNavGroup as NavGroup } from "@/lib/navigation";

interface SidebarProps { expanded: boolean; onExpandChange: (value: boolean) => void; collapsed: boolean; onCollapsedChange: (value: boolean) => void; variant?: "app" | "admin"; }
export const SIDEBAR_W_COLLAPSED = 64;
export const SIDEBAR_W_EXPANDED = 232;
export function sidebarWidth(collapsed: boolean) { return collapsed ? SIDEBAR_W_COLLAPSED : SIDEBAR_W_EXPANDED; }
function subscribeMobile(callback: () => void) { const media = window.matchMedia("(max-width: 1023px)"); media.addEventListener("change", callback); return () => media.removeEventListener("change", callback); }
const mobileSnapshot = () => window.matchMedia("(max-width: 1023px)").matches;
const serverSnapshot = () => false;

export function Sidebar({ expanded, onExpandChange, collapsed, onCollapsedChange, variant = "app" }: SidebarProps) {
  const path = usePathname();
  const router = useRouter();
  const { user, logout, hasModuleAccess, hasPermission, isSuperAdmin, accessPending } = useAuth();
  const { logoUrl } = useAppConfig();
  const admin = variant === "admin";
  const entitlements = useMyEntitlements({ enabled: !admin });
  // While the person's current access is being read, list no links rather than ones from the sign-in token's snapshot,
  // which may include access that has since been removed. The shell renders immediately; the links follow.
  const baseGroups = admin ? [{items: ADMIN_NAV_ITEMS}] : accessPending ? [] : sidebarPrimaryNavigation(entitlements.data?.features, hasModuleAccess, hasPermission, isSuperAdmin());
  const usesTerms = !admin && baseGroups.some(group => group.items.some(item => "term" in item && item.term));  // only manufacturing businesses ask for the words
  const terms = useMfgTerms(usesTerms);
  const groups = usesTerms ? baseGroups.map(group => ({ ...group, items: group.items.map(item => withTerms(item, terms, "name")) })) : baseGroups;
  const mobileGroups = groups;
  const allItems = mobileGroups.flatMap(group => group.items);
  // Phones: Home, Sales, Point of Sale (in the middle, highlighted), Inventory, then More. POS shows only for people who may use it.
  const primaryHrefs = ["/dashboard", "/sales", "/pos", "/inventory"];
  const mobileItems = admin ? allItems.slice(0, 4) : primaryHrefs.flatMap(href => allItems.filter(item => item.href === href));
  const isMobile = useSyncExternalStore(subscribeMobile, mobileSnapshot, serverSnapshot);
  const [moreOpen, setMoreOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const account = useRef<HTMLDivElement>(null);
  const open = isMobile && (expanded || moreOpen);
  const width = sidebarWidth(collapsed);
  const brand = admin ? siteConfig.name : user?.tenantName || siteConfig.name;
  const initials = user?.name?.split(/\s+/).slice(0,2).map(word => word[0]).join("").toUpperCase() || "U";
  function close() { setMoreOpen(false); onExpandChange(false); }
  function signOut() { close(); logout(); router.push("/login"); }
  useEffect(() => {
    if (!accountOpen) return;
    const outside = (event: PointerEvent) => { if (!account.current?.contains(event.target as Node)) setAccountOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") {setAccountOpen(false); account.current?.querySelector("button")?.focus();} };
    document.addEventListener("pointerdown", outside); document.addEventListener("keydown", escape);
    return () => {document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape);};
  }, [accountOpen]);
  return <>
    <button type="button" onClick={() => onCollapsedChange(!collapsed)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} className="fixed top-5 z-50 hidden h-5 w-5 items-center justify-center rounded-md border border-border bg-card text-muted shadow-sm transition-[left,color] duration-150 hover:text-accent lg:flex" style={{left: width - 10}}><PanelLeft size={12} /></button>
    <aside aria-label="Application sidebar" className="fixed inset-y-0 left-0 z-40 hidden h-dvh flex-col overflow-hidden border-r border-border bg-card transition-[width] duration-150 lg:flex" style={{width}}>
      <Link href={admin ? "/admin" : groups[0]?.items[0]?.href || "/support"} title={brand} className={`flex h-[60px] shrink-0 items-center gap-2.5 border-b border-border ${collapsed ? "justify-center" : "px-4"}`}><span className="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-accent text-white">{!admin && logoUrl ? <img src={logoUrl} alt={`${brand} logo`} className="h-full w-full object-cover" /> : <LogoMark size={17} />}</span>{!collapsed && <span className="truncate text-sm font-bold">{brand}</span>}</Link>
      <nav aria-label="Main navigation" className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden py-2"><NavigationGroups groups={groups} path={path} collapsed={collapsed} admin={admin} /></nav>
      <div ref={account} className="shrink-0 border-t border-border p-2" data-tour={admin ? undefined : "user-menu"}>
        <button aria-label="Open account menu" aria-expanded={accountOpen} aria-controls="sidebar-account-menu" onClick={() => setAccountOpen(value => !value)} className={`flex min-h-11 w-full items-center gap-2.5 rounded-lg p-2 text-left hover:bg-surface focus-visible:outline-2 focus-visible:outline-accent ${collapsed ? "justify-center" : ""}`}><span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent/10 text-[10px] font-bold text-accent">{initials}</span>{!collapsed && <><span className="min-w-0 flex-1"><span className="block truncate text-xs font-semibold">{user?.name}</span><span className="block truncate text-[10px] capitalize text-muted">{user?.role}</span></span><ChevronDown size={12} className="text-muted" /></>}</button>
        {accountOpen && <div id="sidebar-account-menu" className="fixed bottom-3 z-[60] w-44 rounded-xl border border-border bg-card p-2 shadow-xl" style={{left: width + 8}}>{!admin && <Link href="/profile" onClick={() => setAccountOpen(false)} className="block rounded-lg px-3 py-2 text-xs hover:bg-surface">My profile</Link>}<button onClick={signOut} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs hover:bg-surface"><LogOut size={14} />Sign out</button></div>}
      </div>
    </aside>
    <MobileNavigation open={open} onClose={close} title={brand} groups={mobileGroups} path={path} admin={admin} initials={initials} name={user?.name} role={user?.role} signOut={signOut} />
    <nav aria-label="Quick navigation" className="pesaa-bottom-nav fixed inset-x-0 bottom-0 z-40 flex items-stretch border-t border-border bg-card lg:hidden">{mobileItems.map(item => item.href === "/pos"
      ? <Link key={item.href} href={item.href} onClick={close} aria-label="Open point of sale" aria-current={isPrimaryActive(path,item) ? "page" : undefined} className="flex min-w-0 flex-1 flex-col items-center justify-center gap-1 text-accent"><span className="flex h-9 w-12 items-center justify-center rounded-xl bg-accent text-white shadow-sm"><item.icon size={19} /></span><span className="max-w-full truncate text-[10px] font-semibold">POS</span></Link>
      : <Link key={item.href} href={item.href} onClick={close} aria-current={isPrimaryActive(path,item) ? "page" : undefined} className={`flex min-w-0 flex-1 flex-col items-center justify-center gap-1 ${isPrimaryActive(path,item) ? "text-accent" : "text-muted"}`}><item.icon size={19} /><span className="max-w-full truncate text-[10px] font-medium">{item.href === "/dashboard" ? "Home" : item.name}</span></Link>)}<button aria-label="Open navigation" aria-expanded={open} aria-controls="mobile-sidebar-nav" onClick={() => setMoreOpen(true)} className="flex flex-1 flex-col items-center justify-center gap-1 text-muted"><Menu size={20} /><span className="text-[10px]">More</span></button></nav>
  </>;
}

// Which groups the user folded away. Kept in localStorage (read after hydration, so server and first client render match).
const COLLAPSED_KEY = "pesaa_nav_collapsed_groups";
const collapsedListeners = new Set<() => void>();
const readCollapsed = () => { try { return localStorage.getItem(COLLAPSED_KEY) ?? "[]"; } catch { return "[]"; } };
const subscribeCollapsed = (cb: () => void) => { collapsedListeners.add(cb); window.addEventListener("storage", cb); return () => { collapsedListeners.delete(cb); window.removeEventListener("storage", cb); }; };
function toggleGroup(id: string) {
  const next = new Set<string>(JSON.parse(readCollapsed()));
  if (!next.delete(id)) next.add(id);
  try { localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...next])); } catch { /* folding groups is a convenience only */ }
  collapsedListeners.forEach(listener => listener());
}

/** A module's pending count: amber, red when something has waited over 2 days; "99+" above 99. Collapsed: a dot on the icon. */
function NavBadge({ count, urgent, collapsed, label }: { count: number; urgent: boolean; collapsed: boolean; label: string }) {
  const text = count > 99 ? "99+" : String(count);
  const tone = urgent ? "bg-(--error) text-white" : "bg-(--warning) text-white";
  const title = `${count} waiting for you in ${label}${urgent ? ", some for over 2 days" : ""}`;
  return collapsed
    ? <span title={title} aria-label={title} className={`absolute right-2 top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[9px] font-bold leading-none ${tone}`}>{text}</span>
    : <span title={title} aria-label={title} className={`shrink-0 rounded-full px-1.5 py-px text-[11px] font-bold leading-4 ${tone}`}>{text}</span>;
}

function NavigationGroups({groups, path, collapsed = false, onNavigate, admin}: {groups: NavGroup[]; path: string; collapsed?: boolean; expandSidebar?: () => void; onNavigate?: () => void; admin: boolean}) {
  const folded = new Set<string>(JSON.parse(useSyncExternalStore(subscribeCollapsed, readCollapsed, () => "[]")));
  // Pending items this person can act on, per module (from saved records; refreshed every 45 s and after each decision).
  const badges = useModuleBadges(!admin).data ?? {};
  const mobile = !!onNavigate;  // the phone drawer: a 44px touch target with a little more air than the desktop rail
  const rowClass = `pesaa-nav-row relative flex ${mobile ? "h-11 px-5 text-[14px]" : "h-10 px-4 text-[13px]"} w-full items-center gap-3 text-left font-medium transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${collapsed ? "justify-center px-0" : ""}`;
  return <>{groups.map((group, index) => {
    const id = group.id ?? "root", foldable = !!group.id && !!group.label && group.items.length > 1 && !collapsed;
    const hasActive = group.items.some(item => isPrimaryActive(path, item));
    const isFolded = foldable && folded.has(id);
    const listId = `${onNavigate ? "mobile" : "desktop"}-group-${id}`;
    const items = isFolded ? group.items.filter(item => isPrimaryActive(path, item)) : group.items;
    return <section key={id} aria-label={group.label || (admin ? "Administration" : "Dashboard")} className={index ? (collapsed ? "mt-2 border-t border-border/60 pt-2" : "mt-1") : ""}>
      {group.label && !collapsed && (foldable
        ? <h2><button type="button" aria-expanded={!isFolded} aria-controls={listId} onClick={() => toggleGroup(id)} className={`flex w-full items-center justify-between ${mobile ? "px-5 pb-1 pt-4" : "px-4 pb-1 pt-3"} text-[10.5px] font-semibold uppercase tracking-wider text-muted hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent`}>{group.label}<ChevronDown size={12} aria-hidden className={`transition-transform duration-150 ${isFolded ? "-rotate-90" : ""}`} />{isFolded && hasActive && <span className="sr-only"> (collapsed, contains the current page)</span>}</button></h2>
        : <h2 className={`${mobile ? "px-5 pb-1 pt-4" : "px-4 pb-1 pt-3"} text-[10.5px] font-semibold uppercase tracking-wider text-muted`}>{group.label}</h2>)}
      <div id={listId}>{items.map(item => {
        const selected = isPrimaryActive(path, item);
        const tour = admin ? undefined : `nav-${item.tour ?? item.name.toLowerCase()}`;
        return <Link key={item.href} href={item.href} aria-current={selected ? "page" : undefined} onClick={onNavigate} title={collapsed ? (badges[item.href]?.count ? `${item.name}: ${badges[item.href].count} waiting for you` : item.name) : undefined} data-active={selected} data-tour={tour} className={rowClass}>
          <item.icon size={18} strokeWidth={selected ? 2 : 1.7} className="shrink-0" aria-hidden />{!collapsed && <span className="min-w-0 flex-1 truncate">{item.name}</span>}{badges[item.href]?.count ? <NavBadge count={badges[item.href].count} urgent={badges[item.href].urgent} collapsed={collapsed} label={item.name} /> : null}
        </Link>;
      })}</div>
    </section>;
  })}</>;
}

function MobileNavigation({open, onClose, title, groups, path, admin, initials, name, role, signOut}: {open: boolean; onClose: () => void; title: string; groups: NavGroup[]; path: string; admin: boolean; initials: string; name?: string; role?: string; signOut: () => void}) {
  return <Drawer open={open} onClose={onClose} side="left" size="sm" title={title} description="Navigation" footer={<div className="flex items-center gap-3"><span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent/10 text-xs font-bold text-accent">{initials}</span><span className="min-w-0 flex-1"><span className="block truncate text-xs font-semibold">{name}</span><span className="text-[10px] capitalize text-muted">{role}</span></span><button onClick={signOut} aria-label="Sign out" className="rounded-md p-2 text-muted hover:bg-surface"><LogOut size={16} /></button></div>}><nav id="mobile-sidebar-nav" aria-label="Mobile navigation" className="py-3"><NavigationGroups groups={groups} path={path} onNavigate={onClose} admin={admin} /></nav></Drawer>;
}
