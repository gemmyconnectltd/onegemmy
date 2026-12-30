import { InsuranceClaimsPage } from "@/components/pharmacy/InsuranceClaimsPage";

export default async function PharmacyInsuranceClaimsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const query = await searchParams;
  const text = (key: string) => typeof query[key] === "string" ? query[key] : "";
  const [status, provider, name] = [text("status"), text("provider"), text("name")];
  // Another link from the overview starts the list again with its own filters.
  return <InsuranceClaimsPage key={`${status}|${provider}`} initialStatus={status} initialProvider={provider ? { id: provider, label: name } : null} />;
}
