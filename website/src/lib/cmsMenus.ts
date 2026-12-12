// Applies the published CMS menus (Super Admin › Website › Navigation) to the built-in navigation. navigation.ts stays the
// source of the design and imagery; the CMS decides labels, descriptions, order, visibility and links. An item is matched to
// its built-in entry by link, so it keeps that entry's photo; a new item gets the icon chosen in the CMS and the redacted fallback preview.
import { marketingMenus, type MarketingMenu, type MarketingNavItem, type MarketingNavSection } from "@/lib/navigation";
import type { CmsMenuItem, CmsMenus } from "@/lib/cms";
import { cmsIcon } from "@/lib/cmsIcons";

const KEYS: Record<MarketingMenu, string> = { product: "header_product", solutions: "header_solutions", resources: "header_resources" };

function apply(items: CmsMenuItem[], builtIn: MarketingNavItem[], all: MarketingNavItem[]): MarketingNavItem[] {
  return items.filter(i => i.visible !== false).map((i, n) => {
    const known = builtIn.find(b => b.href === i.href) ?? all.find(b => b.href === i.href);
    return known
      ? { ...known, title: i.label, description: i.description ?? known.description, ...(i.icon ? { icon: cmsIcon(i.icon) } : {}) }
      : { id: `cms-${n}-${i.href}`, title: i.label, description: i.description ?? "", href: i.href, icon: cmsIcon(i.icon) };
  });
}

export function applyCmsMenus(menus: CmsMenus | null | undefined): typeof marketingMenus {
  if (!menus) return marketingMenus;
  const all = marketingMenus.flatMap(m => m.sections.flatMap(s => s.items));
  return marketingMenus.map(menu => {
    const items = menus[KEYS[menu.key]];
    if (!items?.length) return menu;
    const grouped = items.some(i => i.children?.length);
    const sections: MarketingNavSection[] = grouped
      ? items.filter(i => i.visible !== false && i.children?.length).map(group => ({
          title: group.label,
          items: apply(group.children!, menu.sections.find(s => s.title === group.label)?.items ?? [], all),
        }))
      : [{ title: menu.sections[0].title, items: apply(items, menu.sections[0].items, all) }];
    return { ...menu, sections: sections.filter(s => s.items.length) };
  }).filter(menu => menu.sections.length);
}
