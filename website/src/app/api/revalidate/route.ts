// Called by the API when content is published in Super Admin › Website, so the change shows at once.
import { timingSafeEqual } from "node:crypto";
import { revalidatePath, revalidateTag } from "next/cache";

function sameSecret(given: string | null, expected: string) {
  if (!given || !expected) return false;
  const a = Buffer.from(given), b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(request: Request) {
  if (!sameSecret(request.headers.get("x-revalidate-secret"), process.env.WEBSITE_REVALIDATE_SECRET ?? "")) {
    return Response.json({ ok: false }, { status: 401 });
  }
  const body = (await request.json().catch(() => ({}))) as { paths?: unknown };
  revalidateTag("cms", { expire: 0 });
  const paths = Array.isArray(body.paths) ? body.paths.filter((p): p is string => typeof p === "string" && p.startsWith("/")).slice(0, 200) : [];
  for (const path of paths) revalidatePath(path);
  return Response.json({ ok: true, paths: paths.length });
}
