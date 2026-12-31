"use client";

import { useEffect, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Check, LogOut } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Logo } from "@/components/ui/Logo";
import { PageLoader } from "@/components/ui/PageLoader";
import { STEPS, stepFor } from "@/components/onboarding/steps";
import { useOnboarding } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";

/** Onboarding shell: the step list on the left and the current step's page on the right. Each step is its own page. */
export default function OnboardingLayout({ children }: { children: ReactNode }) {
  const { user, sessionLoading, logout, hasPermission } = useAuth();
  const router = useRouter();
  useEffect(() => { if (!sessionLoading && !user) router.replace("/login"); }, [sessionLoading, user, router]);

  if (sessionLoading || !user) return <Centered><PageLoader variant="screen" label="Pesaa" sub="Signing you in" /></Centered>;
  if (!user.tenantId || !hasPermission("billing:read")) {
    return <Centered><div className="max-w-md rounded-xl border border-border bg-card p-6 text-center"><h1 className="text-lg font-bold text-foreground">Setup is done by the business owner</h1><p className="mt-2 text-sm text-muted">Ask your business owner to finish setting up Pesaa.</p><Button className="mt-4" onClick={() => router.replace("/dashboard")}>Go to dashboard</Button></div></Centered>;
  }
  return <Shell onLogout={() => { logout(); router.replace("/login"); }}>{children}</Shell>;
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex min-h-screen items-center justify-center bg-surface p-6">{children}</div>;
}

function Shell({ onLogout, children }: { onLogout: () => void; children: ReactNode }) {
  const pathname = usePathname();
  const onboarding = useOnboarding();
  const current = stepFor(pathname);
  const index = STEPS.indexOf(current);
  const done = (key: (typeof STEPS)[number]["key"]) => !!onboarding.data?.steps[key];
  const completed = STEPS.filter(s => done(s.key)).length;

  return (
    <div className="min-h-screen bg-surface p-3 sm:p-5 lg:p-6">
      <div className="mx-auto grid min-h-[calc(100vh-1.5rem)] max-w-6xl gap-4 sm:min-h-[calc(100vh-2.5rem)] lg:min-h-[calc(100vh-3rem)] lg:grid-cols-[340px_1fr] lg:gap-5">
        <aside className="flex flex-col rounded-2xl border border-border bg-card p-6 shadow-sm lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:self-start lg:overflow-y-auto lg:p-8">
          <Logo size="md" href="/onboarding" />
          <h2 className="mt-10 text-xl font-bold tracking-tight text-foreground">Set up your business</h2>
          <p className="mt-1.5 text-sm text-muted">A few quick steps and you’re ready to sell.</p>
          <div className="mt-5 h-1.5 overflow-hidden rounded-full bg-surface" aria-hidden="true"><div className="h-full rounded-full bg-accent transition-all duration-500" style={{ width: `${(completed / STEPS.length) * 100}%` }} /></div>
          <nav aria-label="Setup steps" className="mt-7">
            <ol className="space-y-1">
              {STEPS.map((s, i) => {
                const isDone = done(s.key);
                const active = s.key === current.key;
                const Icon = s.icon;
                return <li key={s.key} className="relative">
                  {i < STEPS.length - 1 && <span aria-hidden="true" className={`absolute left-[27px] top-[52px] h-[calc(100%-36px)] w-px ${isDone ? "bg-accent" : "bg-border"}`} />}
                  <Link href={s.href} aria-current={active ? "step" : undefined} className={`flex w-full items-center gap-3.5 rounded-xl px-2 py-2.5 text-left transition-colors ${active ? "bg-primary/5" : "hover:bg-surface"}`}>
                    <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition-colors ${isDone ? "border-accent bg-accent text-white" : active ? "border-accent bg-card text-accent" : "border-border bg-card text-muted"}`}>
                      {isDone ? <Check size={17} aria-hidden="true" /> : <Icon size={17} aria-hidden="true" />}
                    </span>
                    <span className="min-w-0">
                      <span className="block text-sm font-semibold text-foreground">{s.title}</span>
                      <span className={`block text-xs ${isDone ? "text-accent" : "text-muted"}`}>{isDone ? "Done" : active ? "In progress" : "To do"}</span>
                    </span>
                  </Link>
                </li>;
              })}
            </ol>
          </nav>
          <p className="mt-auto hidden pt-10 text-center text-xs text-muted lg:block">Need a hand? <a href="mailto:support@pesaa.io" className="font-medium text-accent hover:underline">support@pesaa.io</a></p>
        </aside>

        <main className="flex flex-col rounded-2xl border border-border bg-card shadow-sm">
          <header className="sticky top-0 z-20 flex items-start justify-between gap-4 rounded-t-2xl border-b border-border bg-card/95 px-6 py-5 backdrop-blur sm:px-8">
            <div>
              <span className="inline-flex rounded-full border border-primary/20 bg-primary/5 px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-[0.12em] text-accent">Step {index + 1}</span>
              <h1 className="mt-2 text-lg font-bold text-foreground">{current.title}</h1>
              <p className="text-sm text-muted">{completed} of {STEPS.length} complete</p>
            </div>
            <Button variant="secondary" onClick={onLogout}><LogOut size={15} aria-hidden="true" />Log out</Button>
          </header>
          <div className="flex flex-1 flex-col px-6 py-8 sm:px-10 sm:py-10">
            {onboarding.isLoading ? <PageLoader variant="compact" /> : children}
          </div>
        </main>
      </div>
    </div>
  );
}
