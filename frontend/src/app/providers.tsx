"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "@/lib/api/queryClient";
import type { ReactNode } from "react";
import { FeedbackHost } from "@/components/ui/FeedbackHost";

export function Providers({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={queryClient}>{children}<FeedbackHost /></QueryClientProvider>;
}
