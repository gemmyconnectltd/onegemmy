import { ClaimsPage } from "@/components/insurance/ClaimsPage";

export default async function InsuranceClaimsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const query = await searchParams;
  const text = (key: string) => (typeof query[key] === "string" ? query[key] : "");
  const [view, provider] = [text("view") || "open", text("provider")];
  // Another link from the overview starts the list again with its own filters.
  return <ClaimsPage key={`${view}|${provider}`} initialView={view} initialProvider={provider} />;
}
