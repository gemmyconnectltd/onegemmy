"use client";

import { useState } from "react";
import { ProductImage } from "./ProductImage";

export function ProductGallery({ images, name }: { images: string[]; name: string }) {
  const [current, setCurrent] = useState(0);
  return (
    <div className="flex flex-col gap-3">
      <ProductImage src={images[current]} alt={name} className="aspect-square rounded-xl border border-border" />
      {images.length > 1 && (
        <ul className="flex gap-2 overflow-x-auto">
          {images.map((src, i) => (
            <li key={src}>
              <button type="button" onClick={() => setCurrent(i)} aria-label={`Photo ${i + 1} of ${images.length}`} aria-pressed={i === current}
                className={`block size-16 overflow-hidden rounded-lg border-2 ${i === current ? "border-primary" : "border-transparent"}`}>
                <ProductImage src={src} alt="" className="size-full" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
