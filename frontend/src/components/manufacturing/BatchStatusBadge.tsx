/** A batch's quality status, the same everywhere (batch list, quality page): only "Released" stock may be sold. */
export const BATCH_STATUS_LABEL: Record<string, string> = {
  pending_inspection: "Pending inspection", quarantined: "On hold", rework: "Rework", released: "Released", rejected: "Rejected", void: "Void",
};
const TONE: Record<string, string> = {
  pending_inspection: "pesaa-badge-warning", quarantined: "pesaa-badge-error", rework: "pesaa-badge-warning", released: "pesaa-badge-success",
  rejected: "pesaa-badge-neutral", void: "pesaa-badge-neutral",
};

export function BatchStatusBadge({ status }: { status: string }) {
  return <span className={`pesaa-badge ${TONE[status] ?? "pesaa-badge-neutral"}`}>{BATCH_STATUS_LABEL[status] ?? status.replace(/_/g, " ")}</span>;
}

/** Marks an approval the owner gave on their own work (allowed only by Business Settings › Approvals, and audited). */
export function SelfApprovedBadge({ show }: { show?: boolean | null }) {
  if (!show) return null;
  return <span className="pesaa-badge pesaa-badge-warning" title="The owner approved their own work (Business Settings › Approvals). Recorded in the audit log.">Self-approved</span>;
}
