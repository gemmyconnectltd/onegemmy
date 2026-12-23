import { BrandLogo } from "@/components/ui/BrandLogo";

export default function Home() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-4 px-6 py-16 text-center">
      <BrandLogo height={36} priority />
      <h1 className="text-2xl font-semibold tracking-tight">Pesaa Shop</h1>
      <p className="max-w-md text-sm text-muted">Online shops for Pesaa businesses. Coming soon.</p>
    </main>
  );
}
