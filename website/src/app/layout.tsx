import type { Metadata, Viewport } from "next";
import { Comfortaa, Geist, Geist_Mono } from "next/font/google";
import Script from "next/script";
import "./globals.css";
import { THEME_INIT_SCRIPT } from "@/lib/theme-script";
import { siteConfig } from "@/lib/site";
import { VisitTracker } from "@/components/marketing/VisitTracker";
import { SiteContentProvider } from "@/components/cms/SiteContent";
import { CmsAnchor } from "@/components/cms/CmsSections";
import { getCmsMenus, getCmsSettings } from "@/lib/cms";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });
// Official brand font (brand pack: Light, Regular, Bold), used for headings.
const comfortaa = Comfortaa({ variable: "--font-comfortaa", subsets: ["latin"], weight: ["300", "400", "700"], display: "swap" });

// Pinch-zoom stays enabled on the public site (accessibility).
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#16A34A" }, { media: "(prefers-color-scheme: dark)", color: "#0F172A" }],
};

export const metadata: Metadata = {
  metadataBase: new URL(siteConfig.url),
  title: { default: `${siteConfig.name} - ERP & Business Management Platform`, template: `%s | ${siteConfig.name}` },
  description: `${siteConfig.name} is an all-in-one ERP platform for point of sale, inventory, accounting, HR, and CRM — unified in a single system.`,
  keywords: ["ERP", "business management", "point of sale", "POS system", "CRM", "inventory management", "accounting", "HR management", siteConfig.name],
  authors: [{ name: siteConfig.company }],
  icons: {
    icon: [{ url: "/icons/icon.svg", type: "image/svg+xml" }, { url: "/icons/icon-192x192.png", sizes: "192x192", type: "image/png" }],
    apple: "/icons/apple-icon.png",
  },
  formatDetection: { telephone: false },
  openGraph: {
    title: `${siteConfig.name} - Business Management Tool`,
    description: "All-in-one business management platform for sales, inventory, accounting, HR, and more.",
    url: siteConfig.url,
    siteName: siteConfig.name,
    locale: "en_US",
    type: "website",
    images: [{ url: "/branding/pesaa-social-card.jpg", width: 1200, height: 630, alt: "Pesaa — Manage smarter. Operate efficiently. Grow confidently." }],
  },
  twitter: {
    card: "summary_large_image",
    title: `${siteConfig.name} - Business Management Tool`,
    description: "All-in-one business management platform for sales, inventory, accounting, HR, and more.",
    images: ["/branding/pesaa-social-card.jpg"],
  },
  robots: { index: true, follow: true },
};

const TONES = { info: "bg-[var(--brand-navy)] text-white", success: "bg-primary text-white", warning: "bg-amber-100 text-amber-900" } as const;

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  // Menus and the announcement bar from Super Admin › Website (null until published: the built-in navigation then shows).
  const [menus, settings] = await Promise.all([getCmsMenus(), getCmsSettings()]);
  const announcement = settings?.announcement?.enabled && settings.announcement.text ? settings.announcement : null;
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} ${comfortaa.variable} h-full antialiased`} suppressHydrationWarning>
      <head>
        {/* Light or dark before first paint: the visitor's saved choice, else their device setting. */}
        <Script id="theme-init" strategy="beforeInteractive">{THEME_INIT_SCRIPT}</Script>
      </head>
      <body className="min-h-full flex flex-col">
        {announcement && <p role="note" className={`px-4 py-2 text-center text-xs font-semibold ${TONES[announcement.tone ?? "info"]}`}>{announcement.text}{announcement.link && <> <CmsAnchor href={announcement.link.href} className="underline underline-offset-2">{announcement.link.label}</CmsAnchor></>}</p>}
        <SiteContentProvider menus={menus} settings={settings}>{children}</SiteContentProvider><VisitTracker />
      </body>
    </html>
  );
}
