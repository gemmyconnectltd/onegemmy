"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight, Lock, PanelTop, PanelLeft, PanelRight } from "lucide-react";
import { linkState } from "@/lib/featureParts";
import { useAppConfig } from "@/lib/appConfig";

import { useAuth } from "@/lib/auth";
import { useMyEntitlements } from "@/lib/api/hooks";
import { sidebarModuleLinks, sidebarPrimaryNavigation } from "@/lib/sidebarNavigation";
import { AREA_MODULES, MODULE_TITLES, isModuleLinkActive, type ModuleKey } from "@/lib/navigation";
import { useMfgTerms } from "@/lib/manufacturing/terms";
export type { NavConfigItem } from "@/lib/navigation";
type Orientation = "top" | "left" | "big";

export interface SectionItem {
  key: string;
  label: string;
  icon: React.ElementType;
  count?: number;
  color?: string;
}


interface SecondSidebarProps {
  /** Required when `sections` is not provided (link-mode). Ignored in section-mode. */
  module?: ModuleKey;
  /** Controlled "section tab" mode: renders buttons instead of links, e.g. a tenant detail page. */
  sections?: SectionItem[];
  /** Active section key (section-mode). */
  activeKey?: string;
  /** Called when a section is selected (section-mode). */
  onSelect?: (key: string) => void;
  /** Optional header label rendered in the left/big rails (e.g. tenant name). */
  label?: string;
  /** Starting orientation if uncontrolled (default "left"). Ignored on re-render once the user has toggled, unless `orientation` is also passed to force control. */
  defaultOrientation?: Orientation;
  /** Pass this to fully control orientation from the parent (e.g. persist it, sync with other layout). */
  orientation?: Orientation;
  /** Called whenever the user toggles, whether controlled or not — use this to update layout (sidebar width, margins, etc). */
  onOrientationChange?: (orientation: Orientation) => void;
  /** Hide the toggle button and just render at the given/default orientation. */
  showToggle?: boolean;
}

const ORIENTATION_CYCLE: Orientation[] = ["top", "left", "big"];

export function SecondSidebar({
  module,
  sections,
  activeKey,
  onSelect,
  label,
  defaultOrientation = "left",
  orientation: controlledOrientation,
  onOrientationChange,
  showToggle = true,
}: SecondSidebarProps) {
  const pathname = usePathname();
  const { user, hasPermission, hasModuleAccess, isSuperAdmin } = useAuth();
  const { data: entitlements } = useMyEntitlements({ enabled: !!user?.tenantId });
  const terms = useMfgTerms(module === "manufacturing");
  const moduleAllowed = sidebarPrimaryNavigation(entitlements?.features, hasModuleAccess, hasPermission, isSuperAdmin()).some((group) => group.items.some((item) => item.module === module));
  const search = useSearchParams();
  // Moving between report sections keeps the chosen period, comparison and branch.
  const carried = module === "reports" ? ["period", "from", "to", "compare", "cfrom", "cto", "branch"].flatMap((k) => (search.get(k) ? [`${k}=${encodeURIComponent(search.get(k) ?? "")}`] : [])).join("&") : "";
  const { t } = useAppConfig();
  const meta = module ? MODULE_TITLES[module] : undefined;
  const isSectionMode = !!sections;

  const [internalOrientation, setInternalOrientation] = useState<Orientation>(defaultOrientation);
  const orientation = controlledOrientation ?? internalOrientation;

  const toggle = () => {
    const idx = ORIENTATION_CYCLE.indexOf(orientation);
    const next = ORIENTATION_CYCLE[(idx + 1) % ORIENTATION_CYCLE.length];
    if (controlledOrientation === undefined) setInternalOrientation(next);
    onOrientationChange?.(next);
  };

  const nextOrientation = ORIENTATION_CYCLE[(ORIENTATION_CYCLE.indexOf(orientation) + 1) % ORIENTATION_CYCLE.length];
  const toggleLabel = `Switch to ${nextOrientation} navigation`;
  const ToggleIcon = orientation === "top" ? PanelLeft : orientation === "left" ? PanelTop : PanelRight;

  // Tab bar on small screens: keep the current tab in view and show arrows when more tabs are hidden to either side.
  const scroller = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ left: false, right: false });
  const measure = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    setEdges({ left: el.scrollLeft > 4, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4 });
  }, []);
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    el.querySelector<HTMLElement>('[aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "center" });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    el.addEventListener("scroll", measure, { passive: true });
    return () => { observer.disconnect(); el.removeEventListener("scroll", measure); };
  }, [pathname, activeKey, measure]);
  const nudge = (direction: -1 | 1) => scroller.current?.scrollBy({ left: direction * Math.max(160, (scroller.current?.clientWidth ?? 0) * 0.6), behavior: "smooth" });

  const showRail = orientation === "left";
  const isBig = orientation === "big";
  // Top and "big" orientations read as an underline tab bar — the pattern
  // retail/ERP dashboards (Shopify admin, QuickBooks, Square) use for a
  // module's secondary nav. The rail (left) orientation stays a filled list,
  // matching the primary Sidebar's own active-item treatment.
  const isTabBar = !showRail;

  const navClassName = showRail
    ? `flex items-center lg:flex-col lg:items-stretch w-full lg:w-52 flex-shrink-0 border-b lg:border-b-0 lg:border-r border-border bg-card overflow-x-auto lg:overflow-x-visible lg:overflow-y-auto lg:sticky lg:top-14 lg:self-start lg:max-h-[calc(100vh-56px)]`
    : isBig
      ? `flex items-center border-b border-border bg-card overflow-x-auto flex-shrink-0 sticky top-12 sm:top-14 z-10 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden h-10 gap-0.5 px-1.5 sm:h-12 sm:gap-1 sm:px-3`
      : `relative flex items-stretch border-b border-border bg-card flex-shrink-0 sticky top-12 sm:top-14 z-10`;

  const railHeader = showRail && (showToggle || label || meta) && (
    <div className="hidden lg:flex items-center gap-2.5 min-h-[60px] px-4 py-3 flex-shrink-0 border-b border-border">
      {meta && <span className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg bg-accent/10 text-accent"><meta.icon size={16} aria-hidden /></span>}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[13.5px] font-bold text-foreground">{label ?? meta?.title ?? (module ? t(module) : "")}</span>
        {meta && !label && <span className="block truncate text-[11px] text-muted">{meta.blurb}</span>}
      </span>
      {showToggle && (
        <button
          type="button"
          onClick={toggle}
          title={toggleLabel}
          aria-label={toggleLabel}
          className="flex items-center justify-center w-7 h-7 text-foreground/40 hover:text-foreground hover:bg-surface transition-colors flex-shrink-0"
        >
          <ToggleIcon size={14} strokeWidth={1.8} />
        </button>
      )}
    </div>
  );

  const linkClassName = (isActive: boolean) => {
    if (isTabBar) {
      // Module tabs: plain words, green text and a 2px green underline on the active tab (no icons, no fill).
      return `relative flex items-center gap-1.5 -mb-px ${isBig ? "px-3 py-2 sm:px-3.5 sm:py-2.5" : "min-h-11 px-2.5 py-2.5 sm:px-3.5 sm:py-3"} text-[13px] sm:text-[14px] whitespace-nowrap flex-shrink-0 border-b-2 transition-colors focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-accent ${
        isActive
          ? "font-semibold text-accent border-accent"
          : "font-medium text-muted border-transparent hover:text-foreground hover:border-border"
      }`;
    }
    return `pesaa-nav-row flex items-center lg:w-full lg:px-4 gap-2.5 px-3 py-2.5 text-[13px] font-semibold whitespace-nowrap lg:whitespace-normal transition-colors flex-shrink-0 lg:flex-shrink ${
      isActive ? "text-white" : "text-muted"
    }`;
  };

  const items = isSectionMode
    ? (sections ?? []).map((item) => {
        const isActive = activeKey === item.key;
        return (
          <button
            key={item.key}
            type="button"
            onClick={() => onSelect?.(item.key)}
            aria-current={isActive ? "page" : undefined}
            data-active={!isTabBar && isActive}
            className={linkClassName(isActive)}
          >
            {!isTabBar && <item.icon size={18} strokeWidth={isActive ? 2.2 : 1.8} className={"flex-shrink-0" + (isActive ? " text-white" : " text-muted")} />}
            <span>{item.label}</span>
            {typeof item.count === "number" && (
              <span className={`ml-auto text-[11px] px-1.5 py-0.5 ${isActive && !isTabBar ? "bg-white/20 text-white" : "bg-surface text-muted"}`}>
                {item.count}
              </span>
            )}
          </button>
        );
      })
    : (module ? sidebarModuleLinks(module, hasPermission, moduleAllowed, entitlements?.features) : []).filter((item) => linkState(item.href, entitlements?.parts, entitlements?.controls) !== "hidden")
      .filter((item, _i, all) => {  // a module run as separate areas lists only the pages of the area you are in
        if (!module || !AREA_MODULES.has(module)) return true;
        const area = all.find((link) => isModuleLinkActive(pathname, link))?.group;
        return !area || item.group === area;
      })
      .map((item, index, list) => {
        const isActive = isModuleLinkActive(pathname, item);
        const heading = showRail && item.group && item.group !== list[index - 1]?.group
          ? <span key={`group-${item.group}`} className="hidden lg:block px-4 pb-1 pt-3 text-[10.5px] font-semibold uppercase tracking-wider text-muted">{item.groupTerm ? terms.word(item.groupTerm, true) : item.group}</span>
          : null;
        return (
          <Fragment key={item.nameKey}>
            {heading}
            <Link
              href={carried ? `${item.href}?${carried}` : item.href}
              aria-current={isActive ? "page" : undefined}
              data-active={!isTabBar && isActive}
              className={linkClassName(isActive)}
            >
              {!isTabBar && <item.icon size={18} strokeWidth={isActive ? 2.2 : 1.8} className={"flex-shrink-0" + (isActive ? " text-white" : " text-muted")} />}
              <span>{item.term ? terms.word(item.term, !!item.termPlural) : item.label ?? t(item.nameKey)}</span>
              {linkState(item.href, entitlements?.parts, entitlements?.controls) === "locked" && <Lock size={12} aria-label="Read-only" className={"ml-auto flex-shrink-0" + (isActive && !isTabBar ? " text-white" : " text-muted")} />}
            </Link>
          </Fragment>
        );
      });

  // One toggle button, rendered the same way everywhere it appears — always
  // trailing (right side), same icon, same size. Orientation alone decides
  // which icon it shows (via `ToggleIcon`); position never moves.
  const toggleButton = showToggle && (
    <button
      type="button"
      onClick={toggle}
      title={toggleLabel}
      aria-label={toggleLabel}
      className="flex items-center justify-center w-8 h-8 sm:w-9 sm:h-9 flex-shrink-0 text-foreground/40 hover:text-foreground hover:bg-surface transition-colors"
    >
      <ToggleIcon size={15} strokeWidth={1.8} />
    </button>
  );

  return (
    <nav aria-label={label ?? (meta?.title ? `${meta.title} sections` : "Sections")} className={navClassName}>
      {isBig ? (
        <>
          {(label || module) && (
            <>
              <span className="hidden sm:block text-[13px] font-bold text-foreground px-2 flex-shrink-0 whitespace-nowrap">
                {label ?? t(module ?? "")}
              </span>
              <div className="hidden sm:block w-px h-5 bg-border mx-1.5 flex-shrink-0" />
            </>
          )}
          <div className="flex items-center gap-0.5 sm:gap-1.5 overflow-x-auto flex-shrink-0 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {items}
          </div>
          <div className="ml-auto flex items-center flex-shrink-0">{toggleButton}</div>
        </>
      ) : showRail ? (
        <>
          {railHeader}
          {items}
          {/* Mobile only — railHeader (with its own toggle) is desktop-only. */}
          <div className="lg:hidden ml-auto flex items-center flex-shrink-0">{toggleButton}</div>
        </>
      ) : (
        <>
          {edges.left && <button type="button" onClick={() => nudge(-1)} aria-label="Show earlier tabs" className="absolute inset-y-0 left-0 z-10 flex w-9 items-center justify-center border-r border-border bg-card text-muted shadow-sm hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-accent"><ChevronLeft size={16} aria-hidden /></button>}
          <div ref={scroller} className="flex min-w-0 flex-1 items-stretch overflow-x-auto scroll-smooth px-1.5 sm:px-3 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {items}
          </div>
          {edges.right && <button type="button" onClick={() => nudge(1)} aria-label="Show more tabs" className="absolute inset-y-0 right-0 z-10 flex w-9 items-center justify-center border-l border-border bg-card text-muted shadow-sm hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-accent"><ChevronRight size={16} aria-hidden /></button>}
          {toggleButton && <div className="flex items-center flex-shrink-0">{toggleButton}</div>}
        </>
      )}
    </nav>
  );
}
