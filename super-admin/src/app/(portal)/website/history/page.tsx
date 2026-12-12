"use client";

import { useState } from "react";
import { History } from "lucide-react";
import { useWebsiteHistory } from "@/lib/website/hooks";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageLoader } from "@/components/ui/PageLoader";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { Pagination } from "@/components/ui/DataTable";
import { RevisionRow } from "@/components/website/History";

export default function WebsiteHistoryPage() {
  const [page, setPage] = useState(1);
  const { data, isLoading, isError, refetch } = useWebsiteHistory(page);
  return (
    <div className="space-y-4">
      <PageHeader title="Publishing history" subtitle="Every version published to the website, newest first. Open a page, Navigation or Global content to restore an earlier version." />
      <div className="rounded-xl border border-border bg-card px-5 py-2">
        {isLoading ? <PageLoader variant="compact" /> : isError || !data ? <ErrorState message="Could not load the history." onRetry={() => void refetch()} />
          : !data.items.length ? <EmptyState icon={History} title="Nothing published yet" />
          : <ul className="divide-y divide-border">{data.items.map((r) => <RevisionRow key={r.id} r={r} />)}</ul>}
      </div>
      {data && <Pagination page={page} pageSize={data.page_size} total={data.total} onPage={setPage} noun="version" />}
    </div>
  );
}
