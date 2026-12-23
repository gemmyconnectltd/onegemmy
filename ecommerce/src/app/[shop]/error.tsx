"use client";

import { Button } from "@/components/ui/Button";

export default function ShopError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="mx-auto max-w-md py-16 text-center">
      <h1 className="pesaa-section-title">The shop couldn&apos;t load</h1>
      <p className="mt-1 text-sm text-muted">This is usually a connection problem. Try again in a moment.</p>
      <Button className="mt-4" onClick={reset}>Try again</Button>
    </div>
  );
}
