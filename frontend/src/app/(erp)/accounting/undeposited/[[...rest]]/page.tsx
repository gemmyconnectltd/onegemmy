import { redirect } from "next/navigation";

/** Undeposited Funds moved out of Accounting into its own module, Cash Management: old links and bookmarks land on the same page there. */
export default async function MovedUndepositedFunds({ params, searchParams }: {
  params: Promise<{ rest?: string[] }>; searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { rest } = await params;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(await searchParams)) for (const v of [value].flat()) if (v !== undefined) query.append(key, v);
  const q = query.toString();
  redirect(`/cash-management${rest?.length ? `/${rest[0] === "retained" ? ["undeposited", ...rest.slice(1)].join("/") : rest.join("/")}` : ""}${q ? `?${q}` : ""}`);
}
