import { PageHero } from "@/components/marketing/PageHero";
import type { Metadata } from "next";
import Link from "next/link";
import Image from "next/image";
import { Clock } from "lucide-react";
import { Navbar } from "@/components/ui/Navbar";
import { Footer } from "@/components/layout/Footer";
import { siteConfig } from "@/lib/site";
import { getPostCards } from "@/lib/cmsPosts";
import { getCmsPage } from "@/lib/cms";
import { CmsSections } from "@/components/cms/CmsSections";
import { cmsMetadata, hasSections } from "@/components/cms/CmsPage";

const builtInMetadata: Metadata = {
  title: `Resources - ${siteConfig.name}`,
};

export async function generateMetadata(): Promise<Metadata> {
  return cmsMetadata(await getCmsPage("/resources"), builtInMetadata);
}

export default async function ResourcesPage() {
  const [posts, page] = await Promise.all([getPostCards(), getCmsPage("/resources")]);
  return (
    <div className="pesaa-landing marketing-page min-h-screen bg-white text-slate-900">
      <Navbar />
      <main>

      {hasSections(page) ? <CmsSections page={page} /> : <PageHero eyebrow="Resources for your business" title={<>Insights on Sales, Inventory, and Financial Operations</>} description={<>Practical guidance for business owners, drawn directly from building this platform.</>} image="/marketing/cafe-owner.webp" imageAlt="Illustrative café owner at work" />}

      {/* Article cards */}
      <section className="landing-section px-5 sm:px-8">
        <div className="max-w-[1176px] mx-auto">
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {posts.map((post) => (
              <Link
                key={post.slug}
                href={`/resources/${post.slug}`}
                className="group bg-card border border-border rounded-2xl overflow-hidden flex flex-col hover:border-[var(--primary)]/40 hover:shadow-md transition-all"
              >
                <div className="relative aspect-[16/10] bg-surface">
                  {post.image && <Image
                    src={post.image}
                    alt={post.imageAlt}
                    unoptimized={post.image.startsWith("http")}
                    fill
                    sizes="(min-width: 640px) 50vw, 100vw"
                    className="object-cover"
                  />}
                </div>
                <div className="p-6 flex flex-col flex-1">
                  <div className="flex items-center gap-2 mb-3">
                    <span className="text-xs font-semibold text-[var(--primary)] uppercase tracking-wide">{post.category}</span>
                    <span className="text-xs text-muted flex items-center gap-1 ml-auto">
                      <Clock size={12} />
                      {post.readTime}
                    </span>
                  </div>
                  <h2 className="text-lg font-bold text-foreground mb-2 leading-snug group-hover:text-[var(--primary)] transition-colors">
                    {post.title}
                  </h2>
                  <p className="text-sm text-muted leading-relaxed">{post.excerpt}</p>
                </div>
              </Link>
            ))}
          </div>
        </div>
      </section>

      </main>
      <Footer />
    </div>
  );
}
