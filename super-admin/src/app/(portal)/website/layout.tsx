"use client";

import { usePathname } from "next/navigation";
import { Globe } from "lucide-react";
import type { ReactNode } from "react";
import { SecondaryNav, SectionLayout } from "@/components/ui/SecondaryNav";
import { WEBSITE_NAV, isWebsiteActive } from "@/components/shell/nav";

// Website shell: the second sidebar with the Website pages. Route protection comes from the (portal) layout; the API re-checks every call.
export default function WebsiteLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const items = WEBSITE_NAV.map((i) => ({ key: i.href, label: i.name, icon: i.icon, href: i.href, active: isWebsiteActive(pathname, i.href) }));
  return <SectionLayout nav={<SecondaryNav label="Website" title="Website" subtitle="pesaa.io content" icon={Globe} items={items} />}>{children}</SectionLayout>;
}
