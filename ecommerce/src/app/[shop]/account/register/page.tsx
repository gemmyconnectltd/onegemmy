import type { Metadata } from "next";
import { Suspense } from "react";
import { AccountAuth } from "@/components/shop/AccountAuth";

export const metadata: Metadata = { title: "Create an account", robots: { index: false } };

export default function Page() {
  return <Suspense><AccountAuth mode="register" /></Suspense>;
}
