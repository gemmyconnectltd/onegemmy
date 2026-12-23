"use client";

import { Check, ShoppingCart } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { lineKey, useShop } from "./ShopContext";

export type Addable = {
  product_id: string; variant_id: string | null; packaging_id: string | null; name: string; option: string | null;
  price: number; image_url: string | null; max: number | null; whole: boolean;
};

/** Adds to the cart (never more than is in stock), and says so. */
export function AddToCart({ item, quantity = 1, disabled, size = "default", className }: {
  item: Addable | null; quantity?: number; disabled?: boolean; size?: "default" | "sm" | "lg"; className?: string;
}) {
  const { add, lines } = useShop();
  const [added, setAdded] = useState(false);
  const inCart = item ? lines.find((l) => l.key === lineKey(item.product_id, item.variant_id, item.packaging_id))?.quantity ?? 0 : 0;
  const full = item?.max != null && inCart >= item.max;
  return (
    <Button size={size} className={className} disabled={disabled || !item || full} onClick={() => {
      if (!item) return;
      add(item, quantity);
      setAdded(true);
      setTimeout(() => setAdded(false), 1500);
    }}>
      {added ? <Check aria-hidden /> : <ShoppingCart aria-hidden />}
      {full ? "All in your cart" : added ? "Added" : "Add to cart"}
    </Button>
  );
}
