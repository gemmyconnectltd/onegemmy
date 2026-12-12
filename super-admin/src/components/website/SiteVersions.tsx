"use client";

import { useState } from "react";
import { websiteApi, type WebRevision } from "@/lib/api";
import { errorText, useSiteRevisions, useWebsiteMutation } from "@/lib/website/hooks";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { PageLoader } from "@/components/ui/PageLoader";
import { EmptyState } from "@/components/ui/EmptyState";
import { RevisionRow } from "./History";
import { Flash } from "./shared";

/** Published versions of Navigation or Global content, each restorable (restoring publishes it again as a new version). */
export function SiteVersions({ kind }: { kind: "menus" | "settings" }) {
  const { data, isLoading } = useSiteRevisions(kind);
  const [pick, setPick] = useState<WebRevision | null>(null);
  const [error, setError] = useState("");
  const restore = useWebsiteMutation((v: number) => websiteApi.restoreSite(kind, v));
  return (
    <section className="rounded-xl border border-border bg-card px-5 py-3">
      <h2 className="text-sm font-bold">Published versions</h2>
      {error && <div className="mt-2"><Flash tone="error">{error}</Flash></div>}
      {isLoading ? <PageLoader variant="compact" /> : !data?.length ? <EmptyState title="Not published yet" /> : <ul className="divide-y divide-border">{data.map((r) => <RevisionRow key={r.id} r={r} onRestore={setPick} busy={restore.isPending} />)}</ul>}
      <ConfirmDialog open={!!pick} title={`Restore version ${pick?.version}?`} message="That version is published again as a new version, and your current draft is replaced by it." confirmLabel="Restore and publish"
        onCancel={() => setPick(null)} onConfirm={async () => { const v = pick!.version; setPick(null); setError(""); try { await restore.mutateAsync(v); } catch (e) { setError(errorText(e)); } }} />
    </section>
  );
}
