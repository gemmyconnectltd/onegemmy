import { NextRequest } from "next/server";
import { API_URL } from "@/lib/api";

/** The browser's calls to the shop API go through here (same origin, no CORS). Only /public/shop/… is reachable; the customer's own
 *  IP is passed on so the backend's per-IP limits apply to each customer, and their shop sign-in token (if any) is passed through. */
async function forward(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const target = `${API_URL}/public/shop/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  const ip = request.headers.get("x-forwarded-for")?.split(",")[0].trim() || request.headers.get("x-real-ip") || "";
  const auth = request.headers.get("authorization");
  try {
    const response = await fetch(target, {
      method: request.method,
      headers: { "content-type": "application/json", ...(ip ? { "x-forwarded-for": ip } : {}), ...(auth ? { authorization: auth } : {}) },
      body: ["POST", "PUT", "PATCH"].includes(request.method) ? await request.text() : undefined,
      cache: "no-store",
    });
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ success: false, message: "The shop can't be reached right now. Try again in a moment." }, { status: 502 });
  }
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const PATCH = forward;
export const DELETE = forward;
