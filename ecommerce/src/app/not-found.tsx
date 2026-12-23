import { BrandLogo } from "@/components/ui/BrandLogo";

export default function NotFound() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      <BrandLogo height={32} />
      <h1 className="pesaa-section-title mt-4">This shop or page doesn&apos;t exist</h1>
      <p className="max-w-sm text-sm text-muted">Check the address, or ask the business for the link to its online shop.</p>
    </main>
  );
}
