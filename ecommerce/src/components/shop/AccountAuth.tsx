"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { clientFetch, type Session } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { useShop } from "./ShopContext";

type CodeSent = { sent_to: string; channel: string | null; exists: boolean; dev_code?: string };

function Field({ id, label, optional, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { id: string; label: string; optional?: boolean }) {
  return (
    <div>
      <label htmlFor={id} className="pesaa-label">{label}{optional && <span className="font-normal text-muted"> (optional)</span>}</label>
      <input id={id} name={id} className="pesaa-control" required={!optional} {...props} />
    </div>
  );
}

/** Sign in (password, or a one-time code sent by WhatsApp) or create an account, for this shop only. */
export function AccountAuth({ mode }: { mode: "login" | "register" }) {
  const { shop, href, account, ready, signIn } = useShop();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next");
  const target = href(next && next.startsWith("/") && !next.startsWith("//") ? next : "/account");
  const [tab, setTab] = useState<"password" | "code">("password");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<CodeSent | null>(null);
  const [form, setForm] = useState({ identifier: "", password: "", full_name: "", phone: "", email: "", code: "" });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const api = (path: string, body: unknown) => clientFetch<Session & CodeSent>(`${encodeURIComponent(shop.slug)}/account/${path}`, { method: "POST", body });

  useEffect(() => { if (ready && account) router.replace(target); }, [ready, account, router, target]);

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong. Try again."); } finally { setBusy(false); }
  }

  const done = (session: Session) => { signIn(session); router.replace(target); };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    void run(async () => {
      if (mode === "register") {
        done(await api("register", { full_name: form.full_name, phone: form.phone, email: form.email.trim() || null, password: form.password }));
      } else if (tab === "password") {
        done(await api("login", { identifier: form.identifier, password: form.password }));
      } else if (!sent) {
        setSent(await api("code", { phone: form.phone }));
      } else {
        done(await api("code/verify", { phone: form.phone, code: form.code.trim(), full_name: sent.exists ? null : form.full_name || null }));
      }
    });
  };

  const tabButton = (t: "password" | "code", label: string) => (
    <button type="button" role="tab" aria-selected={tab === t} onClick={() => { setTab(t); setError(null); setSent(null); }}
      className={`flex-1 border-b-2 px-3 py-2 text-sm font-medium ${tab === t ? "border-primary text-foreground" : "border-transparent text-muted hover:text-foreground"}`}>
      {label}
    </button>
  );

  return (
    <div className="mx-auto w-full max-w-md py-6">
      <h1 className="pesaa-page-title">{mode === "register" ? "Create your account" : `Sign in to ${shop.name}`}</h1>
      <p className="mt-1 text-sm text-muted">
        {mode === "register" ? "Save your addresses and follow your orders." : "Follow your orders and check out faster."}
      </p>

      <form onSubmit={submit} className="mt-5 flex flex-col gap-4 rounded-xl border border-border bg-card p-4 sm:p-5">
        {mode === "login" && <div role="tablist" aria-label="How to sign in" className="flex border-b border-border">{tabButton("password", "Password")}{tabButton("code", "Code by WhatsApp")}</div>}

        {mode === "register" && <>
          <Field id="full_name" label="Full name" autoComplete="name" value={form.full_name} onChange={set("full_name")} minLength={2} maxLength={120} />
          <Field id="phone" label="Phone number" type="tel" inputMode="tel" autoComplete="tel" value={form.phone} onChange={set("phone")} maxLength={30} />
          <Field id="email" label="Email" type="email" autoComplete="email" optional value={form.email} onChange={set("email")} maxLength={255} />
          <Field id="password" label="Password" type="password" autoComplete="new-password" value={form.password} onChange={set("password")} minLength={8} maxLength={128} />
          <p className="-mt-2 text-xs text-muted">At least 8 characters, with letters and numbers.</p>
        </>}

        {mode === "login" && tab === "password" && <>
          <Field id="identifier" label="Phone number or email" autoComplete="username" value={form.identifier} onChange={set("identifier")} maxLength={255} />
          <Field id="password" label="Password" type="password" autoComplete="current-password" value={form.password} onChange={set("password")} maxLength={128} />
        </>}

        {mode === "login" && tab === "code" && <>
          <Field id="phone" label="Phone number" type="tel" inputMode="tel" autoComplete="tel" value={form.phone} disabled={!!sent}
            onChange={set("phone")} maxLength={30} />
          {sent && <>
            <p className="rounded-lg bg-surface px-3 py-2 text-sm" role="status">
              {sent.channel ? `We sent a 6-digit code to ${sent.sent_to} on WhatsApp.` : `Your code for ${sent.sent_to} is ready.`}
              {sent.dev_code && <span className="mt-1 block text-xs text-muted">Test environment, no WhatsApp line: the code is <span className="font-mono">{sent.dev_code}</span>.</span>}
            </p>
            <Field id="code" label="Code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} value={form.code} onChange={set("code")} />
            {!sent.exists && <Field id="full_name" label="Your name (new account)" autoComplete="name" value={form.full_name} onChange={set("full_name")} minLength={2} maxLength={120} />}
            <button type="button" className="self-start text-sm text-primary hover:underline" onClick={() => { setSent(null); setForm((f) => ({ ...f, code: "" })); }}>
              Use another number or send a new code
            </button>
          </>}
        </>}

        {error && <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">{error}</p>}

        <Button type="submit" size="lg" disabled={busy}>
          {busy ? "Please wait…" : mode === "register" ? "Create account" : tab === "code" && !sent ? "Send code" : "Sign in"}
        </Button>
      </form>

      <p className="mt-4 text-center text-sm text-muted">
        {mode === "register"
          ? <>Already have an account? <Link href={href(`/account/login${next ? `?next=${encodeURIComponent(next)}` : ""}`)} className="font-medium text-primary hover:underline">Sign in</Link></>
          : <>New here? <Link href={href(`/account/register${next ? `?next=${encodeURIComponent(next)}` : ""}`)} className="font-medium text-primary hover:underline">Create an account</Link></>}
      </p>
    </div>
  );
}
