"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, clientFetch, money, when, type Account, type Address, type OrderSummary } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { useShop } from "./ShopContext";

const BADGE: Record<string, string> = {
  "Waiting for confirmation": "warning", Confirmed: "success", Preparing: "warning", "Out for delivery": "warning",
  Delivered: "success", Collected: "success", "Delivery problem": "error", Cancelled: "error",
};
const BLANK = { label: "", address: "", city: "", instructions: "", is_default: false };

function Notice({ error, ok }: { error: string | null; ok: string | null }) {
  if (error) return <p role="alert" className="text-sm text-destructive">{error}</p>;
  if (ok) return <p role="status" className="text-sm text-primary">{ok}</p>;
  return null;
}

export function AccountView() {
  const { shop, href, account, token, ready, setAccount, signOut } = useShop();
  const router = useRouter();
  const slug = encodeURIComponent(shop.slug);
  const [orders, setOrders] = useState<OrderSummary[] | null>(null);
  const [addresses, setAddresses] = useState<Address[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const leave = useCallback(() => { signOut(); router.replace(href("/account/login")); }, [signOut, router, href]);
  const call = useCallback(async <T,>(path: string, init: { method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"; body?: unknown } = {}) => {
    try { return await clientFetch<T>(`${slug}/${path}`, { ...init, token }); }
    catch (e) { if (e instanceof ApiError && e.status === 401) leave(); throw e; }
  }, [slug, token, leave]);

  useEffect(() => {
    if (!ready) return;
    if (!token) { router.replace(href("/account/login")); return; }
    Promise.all([call<OrderSummary[]>("account/orders"), call<Address[]>("account/addresses"), call<Account>("account")])
      .then(([o, a, me]) => { setOrders(o); setAddresses(a); setAccount(me); })
      .catch((e) => setLoadError(e instanceof Error ? e.message : "Your account couldn't be loaded."));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per session
  }, [ready, token]);

  if (!ready || !account) return <div className="h-60 animate-pulse rounded-xl bg-surface" aria-busy="true" aria-label="Loading your account" />;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="pesaa-page-title">Hello, {account.full_name.split(" ")[0]}</h1>
          <p className="text-sm text-muted">Your account at {shop.name}.</p>
        </div>
        <Button variant="outline" onClick={leave}>Sign out</Button>
      </div>
      {loadError && <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">{loadError}</p>}

      <section aria-labelledby="orders-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
        <h2 id="orders-title" className="pesaa-section-title mb-3">Your orders</h2>
        {orders === null ? <div className="h-16 animate-pulse rounded-lg bg-surface" /> : orders.length === 0 ? (
          <div className="py-4 text-sm text-muted">No orders yet. <Link href={href("/products")} className="font-medium text-primary hover:underline">Start shopping</Link></div>
        ) : (
          <ul className="divide-y divide-border">
            {orders.map((o) => (
              <li key={o.id}>
                <Link href={href(`/orders/${o.id}?t=${o.token}`)} className="flex flex-wrap items-center justify-between gap-2 py-3 hover:bg-surface sm:px-2">
                  <span>
                    <span className="block font-mono text-sm font-medium">{o.reference}</span>
                    <span className="block text-xs text-muted">{when(o.placed_at)}</span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2">
                    <span className={`pesaa-badge pesaa-badge-${BADGE[o.status] ?? "neutral"}`}>{o.status}</span>
                    <span className={`pesaa-badge pesaa-badge-${o.payment_status === "Paid" ? "success" : "neutral"}`}>{o.payment_status}</span>
                    <span className="min-w-24 text-right text-sm font-semibold">{money(o.total, o.currency)}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
        <Addresses addresses={addresses} setAddresses={setAddresses} call={call} />
        <Profile account={account} call={call} onSaved={setAccount} />
      </div>
    </div>
  );
}

type Call = <T>(path: string, init?: { method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"; body?: unknown }) => Promise<T>;

function Addresses({ addresses, setAddresses, call }: { addresses: Address[] | null; setAddresses: (a: Address[]) => void; call: Call }) {
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [form, setForm] = useState(BLANK);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const reload = async () => setAddresses(await call<Address[]>("account/addresses"));
  const open = (a?: Address) => {
    setError(null);
    setEditing(a ? a.id : "new");
    setForm(a ? { label: a.label ?? "", address: a.address, city: a.city, instructions: a.instructions ?? "", is_default: a.is_default } : { ...BLANK, is_default: !addresses?.length });
  };
  async function act(fn: () => Promise<unknown>) {
    setBusy(true); setError(null);
    try { await fn(); await reload(); setEditing(null); } catch (e) { setError(e instanceof Error ? e.message : "That didn't work. Try again."); } finally { setBusy(false); }
  }
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    const body = { label: form.label.trim() || null, address: form.address, city: form.city, instructions: form.instructions.trim() || null, is_default: form.is_default };
    void act(() => editing === "new" ? call("account/addresses", { method: "POST", body }) : call(`account/addresses/${editing}`, { method: "PUT", body }));
  };
  const input = (k: "label" | "address" | "city" | "instructions", label: string, optional = false, max = 300) => (
    <div>
      <label htmlFor={`addr-${k}`} className="pesaa-label">{label}{optional && <span className="font-normal text-muted"> (optional)</span>}</label>
      <input id={`addr-${k}`} className="pesaa-control" value={form[k]} required={!optional} maxLength={max} onChange={(e) => setForm((f) => ({ ...f, [k]: e.target.value }))} />
    </div>
  );

  return (
    <section aria-labelledby="addr-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 id="addr-title" className="pesaa-section-title">Saved addresses</h2>
        {editing === null && (addresses?.length ?? 0) < 10 && <Button size="sm" variant="outline" onClick={() => open()}>Add address</Button>}
      </div>
      {editing !== null ? (
        <form onSubmit={save} className="flex flex-col gap-3">
          {input("label", "Name for this address, e.g. Home", true, 60)}
          {input("address", "Address")}
          {input("city", "City or district", false, 100)}
          {input("instructions", "Delivery instructions", true, 500)}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.is_default} onChange={(e) => setForm((f) => ({ ...f, is_default: e.target.checked }))} className="size-4 accent-[var(--primary)]" />
            Use as my default address
          </label>
          <Notice error={error} ok={null} />
          <div className="flex gap-2">
            <Button type="submit" disabled={busy}>{busy ? "Saving…" : "Save address"}</Button>
            <Button type="button" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
          </div>
        </form>
      ) : addresses === null ? <div className="h-16 animate-pulse rounded-lg bg-surface" /> : addresses.length === 0 ? (
        <p className="text-sm text-muted">No saved addresses. Add one to fill in checkout faster.</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {addresses.map((a) => (
            <li key={a.id} className="rounded-lg border border-border p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{a.label || "Address"}</span>
                {a.is_default && <span className="pesaa-badge pesaa-badge-success">Default</span>}
              </div>
              <p className="mt-1">{a.address}, {a.city}</p>
              {a.instructions && <p className="text-xs text-muted">{a.instructions}</p>}
              <div className="mt-2 flex flex-wrap gap-1">
                <Button size="sm" variant="ghost" onClick={() => open(a)}>Edit</Button>
                {!a.is_default && <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act(() => call(`account/addresses/${a.id}`, { method: "PUT", body: { ...a, is_default: true } }))}>Make default</Button>}
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => { if (window.confirm(`Remove ${a.label || "this address"}?`)) void act(() => call(`account/addresses/${a.id}`, { method: "DELETE" })); }}>Remove</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {editing === null && <div className="mt-2"><Notice error={error} ok={null} /></div>}
    </section>
  );
}

function Profile({ account, call, onSaved }: { account: Account; call: Call; onSaved: (a: Account) => void }) {
  const [form, setForm] = useState({ full_name: account.full_name, email: account.email ?? "", current_password: "", new_password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null); setOk(null);
    try {
      const me = await call<Account>("account", { method: "PATCH", body: {
        full_name: form.full_name.trim(), email: form.email.trim(),
        ...(form.new_password ? { new_password: form.new_password, current_password: form.current_password || null } : {}),
      } });
      onSaved(me);
      setForm((f) => ({ ...f, current_password: "", new_password: "" }));
      setOk("Saved");
    } catch (err) { setError(err instanceof Error ? err.message : "Your details couldn't be saved."); }
    finally { setBusy(false); }
  }
  return (
    <section aria-labelledby="profile-title" className="rounded-xl border border-border bg-card p-4 sm:p-5">
      <h2 id="profile-title" className="pesaa-section-title mb-3">Your details</h2>
      <form onSubmit={save} className="flex flex-col gap-3">
        <div><label htmlFor="p-name" className="pesaa-label">Full name</label><input id="p-name" className="pesaa-control" required minLength={2} maxLength={120} autoComplete="name" value={form.full_name} onChange={set("full_name")} /></div>
        <div><span className="pesaa-label">Phone number</span><p className="text-sm">{account.phone}</p></div>
        <div><label htmlFor="p-email" className="pesaa-label">Email <span className="font-normal text-muted">(optional)</span></label><input id="p-email" type="email" className="pesaa-control" maxLength={255} autoComplete="email" value={form.email} onChange={set("email")} /></div>
        <fieldset className="flex flex-col gap-3 border-t border-border pt-3">
          <legend className="pesaa-card-title pt-3">{account.has_password ? "Change password" : "Set a password"}</legend>
          {account.has_password && <div><label htmlFor="p-cur" className="pesaa-label">Current password</label><input id="p-cur" type="password" className="pesaa-control" autoComplete="current-password" value={form.current_password} onChange={set("current_password")} required={!!form.new_password} /></div>}
          <div><label htmlFor="p-new" className="pesaa-label">New password</label><input id="p-new" type="password" className="pesaa-control" autoComplete="new-password" minLength={8} maxLength={128} value={form.new_password} onChange={set("new_password")} /></div>
        </fieldset>
        <Notice error={error} ok={ok} />
        <Button type="submit" disabled={busy} className="self-start">{busy ? "Saving…" : "Save details"}</Button>
      </form>
    </section>
  );
}
