import type { Metadata } from "next";
import { Suspense } from "react";
import { AccountAuth } from "@/components/shop/AccountAuth";

export const metadata: Metadata = { title: "Sign in", robots: { index: false } };

export default function Page() {
  return <Suspense><AccountAuth mode="login" /></Suspense>;
}
