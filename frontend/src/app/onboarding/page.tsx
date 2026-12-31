"use client";

import { useRouter } from "next/navigation";
import { ArrowRight, PartyPopper } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { STEPS, hrefOf } from "@/components/onboarding/steps";
import { useOnboarding } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";

/** Step 1, Welcome. Once started, its button continues at the first step not yet done. */
export default function WelcomeStep() {
  const { user } = useAuth();
  const router = useRouter();
  const onboarding = useOnboarding();
  const steps = onboarding.data?.steps;
  const firstName = (user?.name || "").split(" ")[0];

  const started = !!steps?.welcome;
  const next = STEPS.find(s => s.key !== "welcome" && !steps?.[s.key]) ?? STEPS[STEPS.length - 1];

  return <div className="m-auto max-w-xl text-center">
    <span className="mx-auto flex h-20 w-20 items-center justify-center rounded-2xl bg-primary/10 text-accent"><PartyPopper size={38} aria-hidden="true" /></span>
    <h2 className="mt-7 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">Welcome to Pesaa{firstName ? `, ${firstName}` : ""}!</h2>
    <p className="mt-3 text-base leading-relaxed text-muted">Your account is ready. Tell us about your business, choose the plan that fits you, and you’ll be selling in a few minutes.</p>
    <Button size="lg" className="mt-8 px-6" onClick={() => router.push(started ? next.href : hrefOf("business"))}>{started ? `Continue: ${next.title}` : "Let’s get started"}<ArrowRight size={16} aria-hidden="true" /></Button>
  </div>;
}
