// A draft page as it will look, opened from Super Admin › Website through a signed link that expires after an hour.
import type { Metadata } from "next";
import { CmsPageView } from "@/components/cms/CmsPage";
import { SiteContentProvider } from "@/components/cms/SiteContent";
import { getCmsPreview } from "@/lib/cms";

export const metadata: Metadata = { title: "Preview", robots: { index: false, follow: false } };

export default async function PreviewPage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token } = await searchParams;
  const preview = token ? await getCmsPreview(token) : null;
  if (!preview) {
    return <main className="landing-container flex min-h-[60vh] flex-col items-center justify-center text-center"><h1 className="text-2xl font-bold">This preview link has expired</h1><p className="mt-2 text-sm text-muted">Open the preview again from Super Admin › Website.</p></main>;
  }
  return <>
    <p role="status" className="sticky top-0 z-50 bg-[var(--brand-navy)] px-4 py-2 text-center text-xs font-semibold text-white">Preview — draft content, not yet published</p>
    <SiteContentProvider menus={preview.menus} settings={preview.settings}><CmsPageView page={preview.page} home={preview.page.path === "/"} /></SiteContentProvider>
  </>;
}
