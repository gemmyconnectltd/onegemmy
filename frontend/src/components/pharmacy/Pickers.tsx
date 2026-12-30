"use client";

import { useState } from "react";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { usePharmacyInsurancePlans, usePharmacyInsuranceProviders, useProducts } from "@/lib/api/hooks";
import { useDebouncedValue } from "@/lib/useDebouncedValue";
import { percentLabel, planLabel, providerLabel } from "./InsuranceShared";

interface PickerProps {
  value: string;
  /** Name of the chosen record, so it shows without loading it again. */
  selectedLabel: string;
  onPick: (id: string, label: string) => void;
  required?: boolean;
  className?: string;
}

/** Search every active insurer (not just the first page). */
export function ProviderPicker({ value, selectedLabel, onPick, required, className, label = "Insurance provider", placeholder = "Search a provider" }: PickerProps & { label?: string; placeholder?: string }) {
  const [text, setText] = useState("");
  const found = usePharmacyInsuranceProviders(1, useDebouncedValue(text, 250) || undefined, true);
  const items = found.data?.items ?? [];
  return <SearchSelect label={label} className={className} required={required} value={value} selectedLabel={selectedLabel} query={text} onQueryChange={setText}
    items={items.map((p) => ({ id: p.id, label: p.name, hint: p.code }))} loading={found.isFetching} error={found.isError ? found.error : undefined} onRetry={() => void found.refetch()}
    onSelect={(id) => { const p = items.find((x) => x.id === id); if (p) onPick(id, providerLabel(p)); }} placeholder={placeholder} emptyText="No active provider matches" />;
}

export function PlanPicker({ value, selectedLabel, onPick, required, className }: PickerProps) {
  const [text, setText] = useState("");
  const found = usePharmacyInsurancePlans(1, useDebouncedValue(text, 250) || undefined, true);
  const items = found.data?.items ?? [];
  return <SearchSelect label="Insurance plan" className={className} required={required} value={value} selectedLabel={selectedLabel} query={text} onQueryChange={setText}
    items={items.map((p) => ({ id: p.id, label: planLabel(p), hint: `Covers ${percentLabel(p.default_insurer_percent)} by default` }))} loading={found.isFetching}
    error={found.isError ? found.error : undefined} onRetry={() => void found.refetch()}
    onSelect={(id) => { const p = items.find((x) => x.id === id); if (p) onPick(id, planLabel(p)); }} placeholder="Search a plan or provider" emptyText="No active plan matches" />;
}

export function ProductPicker({ value, selectedLabel, onPick, required, className }: PickerProps) {
  const [text, setText] = useState("");
  const found = useProducts(1, 20, useDebouncedValue(text, 250) || undefined, true);
  const items = found.data?.items ?? [];
  return <SearchSelect label="Product" className={className} required={required} value={value} selectedLabel={selectedLabel} query={text} onQueryChange={setText}
    items={items.map((p) => ({ id: p.id, label: p.name, hint: p.sku ?? undefined }))} loading={found.isFetching} error={found.isError ? found.error : undefined} onRetry={() => void found.refetch()}
    onSelect={(id) => { const p = items.find((x) => x.id === id); if (p) onPick(id, p.name); }} placeholder="Search by name or SKU" emptyText="No products match" />;
}
