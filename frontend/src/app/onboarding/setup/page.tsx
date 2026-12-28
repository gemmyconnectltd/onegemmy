"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, ExternalLink, FolderTree, ImageUp, Package, ShoppingCart, Store, Users, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { billingMoney } from "@/components/billing/BillingShared";
import { hrefOf } from "@/components/onboarding/steps";
import { BranchForm } from "@/components/branches/BranchForm";
import ImportTemplatesModal from "@/components/inventory/ImportTemplatesModal";
import { ProductFormDrawer } from "@/components/inventory/ProductFormDrawer";
import { useProductBulkImport } from "@/components/inventory/useProductBulkImport";
import { LogoUploader } from "@/components/settings/LogoUploader";
import { Drawer } from "@/components/ui/Drawer";
import { EMPTY_FORM, UserForm, newUserPayload, newUserProblem } from "@/components/users/UserForm";
import { useAppConfig } from "@/lib/appConfig";
import { apiErrorMessage } from "@/lib/api/errors";
import { useBillingOverview, useCreateCompanyUser, useCreateMyBranch, useMyBranches, useOnboarding } from "@/lib/api/hooks";
import { toast } from "@/lib/feedback";

// Icons for the tasks the backend sends (GET /tenants/me/onboarding); an unknown task gets an arrow.
const GROUPS = [["data", "Bring in your data", "Import from Excel or start from ready-made templates for your industry."], ["ready", "Get ready to sell", "Your brand, your people and your first sale."]] as const;
/** Tasks done in a window on this page (the till opens in a new tab). */
const WINDOWS = new Set(["profile", "categories", "products", "team", "branches"]);
const ICONS: Record<string, LucideIcon> = { profile: ImageUp, categories: FolderTree, products: Package, team: Users, branches: Store, first_sale: ShoppingCart };

/** Step 4, Get set up: first things to do, the first invoice if one is due, then the dashboard. */
export default function SetupStep() {
  const router = useRouter();
  const overview = useBillingOverview();
  const onboarding = useOnboarding();
  const tasks = onboarding.data?.tasks ?? [];
  const doneCount = tasks.filter(t => t.done).length;
  const hasPlan = !!overview.data?.subscription;
  const outstanding = overview.data?.outstanding ?? [];
  const onPlan = () => router.push(hrefOf("plan"));
  const onFinish = () => router.replace("/dashboard");
  const { brandColor } = useAppConfig();
  const queryClient = useQueryClient();
  const importProducts = useProductBulkImport();
  const branches = useMyBranches();
  const createBranch = useCreateMyBranch();
  const createUser = useCreateCompanyUser();
  const [open, setOpen] = useState<string | null>(null);
  const [logoError, setLogoError] = useState<string | null>(null);
  const [userForm, setUserForm] = useState(EMPTY_FORM);
  const [userError, setUserError] = useState<string | null>(null);
  // Closing any window re-reads where setup stands, so a finished task ticks off straight away.
  const close = () => { setOpen(null); setLogoError(null); setUserForm(EMPTY_FORM); setUserError(null); void queryClient.invalidateQueries({ queryKey: ["tenants", "me", "onboarding"] }); };
  const addUser = async (e: React.FormEvent) => {
    e.preventDefault();
    const problem = newUserProblem(userForm);
    if (problem) { setUserError(problem); return; }
    try {
      const created = await createUser.mutateAsync(newUserPayload(userForm));
      const name = userForm.full_name.trim();
      toast(userForm.password ? `${name} was added. Give them their email and the password you set.` : created.data?.email_sent !== false ? `${name} was added. Their password was emailed to them.` : `${name} was added, but the email could not be sent. Set their password in Settings › Users.`, created.data?.email_sent === false && !userForm.password ? "warning" : "success");
      close();
    } catch (err) {
      setUserError(apiErrorMessage(err, "Could not add the user"));
    }
  };
  return <div className="mx-auto w-full max-w-2xl">
    <h2 className="text-xl font-bold text-foreground">You’re almost there</h2>
    <p className="mt-1 text-sm text-muted">{tasks.length ? "Start with any of these, right here. Each one ticks off when it’s done." : "You’re ready to go."}</p>
    {tasks.length > 0 && <div className="mt-4 flex items-center gap-3">
      <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface" role="progressbar" aria-label="Setup progress" aria-valuemin={0} aria-valuemax={tasks.length} aria-valuenow={doneCount}><div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${(doneCount / tasks.length) * 100}%` }} /></div>
      <span className="shrink-0 text-xs font-semibold text-muted">{doneCount} of {tasks.length} done</span>
    </div>}
    {!hasPlan && <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/5 p-4"><p className="text-sm text-foreground"><strong>Choose a plan</strong> to activate your business.</p><Button size="sm" onClick={onPlan}>Choose a plan</Button></div>}
    {hasPlan && outstanding.length > 0 && <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/5 p-4"><p className="text-sm text-foreground"><strong>Your first invoice is ready:</strong> {outstanding.map(o => billingMoney(o.amount, o.currency)).join(" + ")}. Pay it with mobile money to activate your plan.</p><Link href="/settings/billing" className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-primary px-3 text-sm font-medium text-primary-foreground hover:bg-[var(--primary-hover)]">Pay invoice<ArrowRight size={14} aria-hidden="true" /></Link></div>}
    {GROUPS.map(([group, heading, hint]) => {
      const items = tasks.filter(t => t.group === group);
      return items.length > 0 && <section key={group} className="mt-7">
        <h3 className="text-sm font-bold text-foreground">{heading}</h3><p className="mt-0.5 text-xs text-muted">{hint}</p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {items.map(({ key, href, title, body, done, count }) => {
            const Icon = ICONS[key] ?? ArrowRight;
            const card = `group flex w-full gap-3.5 rounded-xl border p-4 text-left transition-colors ${done ? "border-primary/30 bg-primary/5" : "border-border hover:border-primary/40 hover:bg-primary/5"}`;
            const inner = <>
              <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ${done ? "bg-accent text-white" : "bg-primary/10 text-accent"}`}>{done ? <Check size={18} aria-hidden="true" /> : <Icon size={18} aria-hidden="true" />}</span>
              <span><span className="flex items-center gap-1 text-sm font-semibold text-foreground">{title}{!done && (key === "first_sale" ? <ExternalLink size={13} aria-hidden="true" className="text-muted" /> : <ArrowRight size={14} aria-hidden="true" className="opacity-0 transition-opacity group-hover:opacity-100" />)}</span><span className="mt-0.5 block text-xs text-muted">{done ? (group === "data" && count > 0 ? `Done · ${count.toLocaleString()} added` : "Done") : key === "first_sale" ? `${body} Opens the till in a new tab.` : body}</span></span>
            </>;
            // Every task opens here as a window, so setup never leaves this page. The till is a full screen of its own: it opens
            // in a new tab and this page stays open.
            return WINDOWS.has(key)
              ? <button key={key} type="button" className={card} onClick={() => setOpen(key)}>{inner}</button>
              : <Link key={key} href={href} className={card} {...(key === "first_sale" ? { target: "_blank", rel: "noopener" } : {})}>{inner}</Link>;
          })}
        </div>
      </section>;
    })}
    <div className="mt-8 flex justify-end"><Button size="lg" disabled={!hasPlan} onClick={onFinish}>Go to my dashboard<ArrowRight size={16} aria-hidden="true" /></Button></div>

    <ImportTemplatesModal open={open === "categories"} onClose={close} color={brandColor} />
    {open === "products" && <ProductFormDrawer open mode="bulk" onClose={close} onSubmit={async () => {}} onBulkSubmit={importProducts} color={brandColor} />}
    <Drawer open={open === "profile"} onClose={close} side="center" size="sm" title="Add your logo" description="It goes on your receipts, invoices and online shop. PNG, JPEG or WEBP, up to 2MB.">
      <div className="space-y-3 p-5">
        <LogoUploader onError={setLogoError} onUploaded={() => { toast("Logo saved"); close(); }} />
        {logoError && <p role="alert" className="text-xs text-(--error)">{logoError}</p>}
      </div>
    </Drawer>
    <Drawer open={open === "team"} onClose={close} side="center" size="md" title="Invite your team" description="Give a cashier or manager their own login.">
      <UserForm form={userForm} setForm={setUserForm} branches={branches.data?.items ?? []} formError={userError} onSubmit={addUser} label="Add user" onCancel={close} />
    </Drawer>
    <Drawer open={open === "branches"} onClose={close} side="center" size="md" title="Add a branch" description="Your main branch is ready. Add another shop, store or office.">
      {open === "branches" && <BranchForm others={(branches.data?.items ?? []).map(b => b.name)} submitLabel="Add branch" focusFirst onCancel={close}
        onSubmit={async v => { await createBranch.mutateAsync({ name: v.name, location: v.location || null, phone: v.phone || null, email: v.email || null }); toast(`${v.name} added`); close(); }} />}
    </Drawer>
  </div>;
}
