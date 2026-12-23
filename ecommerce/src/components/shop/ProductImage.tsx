"use client";

import { Package } from "lucide-react";
import { useState } from "react";
import { imageUrl } from "@/lib/api";

/** A product photo (served by the API), or a quiet placeholder when there is none or it fails to load. */
export function ProductImage({ src, alt, className = "" }: { src: string | null | undefined; alt: string; className?: string }) {
  const [failed, setFailed] = useState(false);
  const url = imageUrl(src);
  return (
    <div className={`relative overflow-hidden bg-surface ${className}`}>
      {url && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element -- product photos are uploaded to the API, any size
        <img src={url} alt={alt} loading="lazy" onError={() => setFailed(true)} className="absolute inset-0 size-full object-cover" />
      ) : (
        <div className="absolute inset-0 flex items-center justify-center text-muted" aria-hidden><Package className="size-8" strokeWidth={1.5} /></div>
      )}
    </div>
  );
}
