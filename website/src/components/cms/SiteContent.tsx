"use client";
// The published menus and site settings, handed from the server layout to the client header.
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { CmsMenus, CmsSettings } from "@/lib/cms";
import { applyCmsMenus } from "@/lib/cmsMenus";

const SiteContent = createContext<{ menus: CmsMenus | null; settings: CmsSettings | null }>({ menus: null, settings: null });

export function SiteContentProvider({ menus, settings, children }: { menus: CmsMenus | null; settings: CmsSettings | null; children: ReactNode }) {
  const value = useMemo(() => ({ menus, settings }), [menus, settings]);
  return <SiteContent.Provider value={value}>{children}</SiteContent.Provider>;
}

/** The header menus: the built-in navigation with the published CMS changes applied. */
export function useMarketingMenus() {
  const { menus } = useContext(SiteContent);
  return useMemo(() => applyCmsMenus(menus), [menus]);
}
