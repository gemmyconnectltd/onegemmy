// One shape for every failed request, so screens never have to guess what went wrong.
//
// `request()` has always thrown `{ status, detail }` for HTTP errors and callers read those two fields (e.g. a 409 check).
// That shape is kept and gains `kind`; network failures and timeouts, which used to escape as raw browser errors
// ("TypeError: Failed to fetch", "signal is aborted without reason"), now arrive in the same shape with a readable detail.

// The standard (docs/ERROR_HANDLING.md): the server sends { message, code, field_errors, request_id } (see
// backend/app/core/response.py error_response); `detail` mirrors `message` for older code. Older endpoints and FastAPI's
// raw 422 list are still understood here, so every screen reads one shape whatever the endpoint.

export type ApiErrorKind = "http" | "network" | "timeout" | "session";

/** What kind of failure this is, which decides how it is shown (docs/ERROR_HANDLING.md). */
export type ErrorCategory =
  | "FIELD_VALIDATION" | "FORM_VALIDATION" | "BUSINESS_RULE" | "PERMISSION" | "NOT_FOUND" | "CONFLICT"
  | "NETWORK" | "SERVER" | "TRANSACTION_STATE";

export interface ApiError {
  status: number;
  detail: string;
  kind: ApiErrorKind;
  /** Extra data the server sent with the error (e.g. the corrected cart of a 409 "prices changed"). */
  errors?: unknown;
  /** Stable code from the server (VALIDATION_ERROR, DUPLICATE, PERMISSION_DENIED, …). */
  code?: string;
  /** Messages per field, keyed by the request field name (`name`, `lines.0.quantity`). */
  fieldErrors?: Record<string, string[]>;
  /** Support reference for this request. */
  requestId?: string;
  /** A write whose outcome is unknown (timeout or dropped connection after sending): it may have been saved. */
  uncertain?: boolean;
}

/** Ordinary reads and writes. */
export const REQUEST_TIMEOUT_MS = 60_000;
/** Generated files (PDF, Excel, CSV): large reports legitimately take longer than an ordinary request. */
export const FILE_TIMEOUT_MS = 180_000;
/** The assistant may call the model several times (tool rounds) before it answers; the server allows up to ~3 minutes. */
export const AI_TIMEOUT_MS = 200_000;

export const NETWORK_MESSAGE = "Could not reach the server. Check your internet connection and try again.";
export const TIMEOUT_MESSAGE = "The server took too long to respond. Please try again.";
export const FALLBACK_MESSAGE = "We couldn't complete your request. Please try again.";
/** A save that timed out or lost its connection may still have gone through: never invite a blind retry. */
export const UNCERTAIN_WRITE_MESSAGE = "We lost contact with the server before it confirmed this change, so it may or may not have been saved. Your entries are kept: refresh the list to check before trying again.";

export function isApiError(error: unknown): error is ApiError {
  return typeof error === "object" && error !== null && typeof (error as ApiError).status === "number" && typeof (error as ApiError).detail === "string";
}

/** Turns anything a request can throw into an ApiError. `timedOut` marks an abort caused by our own timeout. */
export function toApiError(error: unknown, timedOut = false): ApiError {
  if (timedOut) return { status: 0, detail: TIMEOUT_MESSAGE, kind: "timeout" };
  if (isApiError(error)) return { ...error, kind: error.kind ?? (error.status === 401 ? "session" : "http") };
  const name = (error as { name?: string } | null)?.name;
  if (name === "AbortError" || name === "TimeoutError") return { status: 0, detail: TIMEOUT_MESSAGE, kind: "timeout" };
  // fetch rejects with a TypeError when the network is down, DNS fails, CORS blocks, or the server is unreachable.
  if (error instanceof TypeError || name === "TypeError") return { status: 0, detail: NETWORK_MESSAGE, kind: "network" };
  return { status: 0, detail: FALLBACK_MESSAGE, kind: "network" };
}

const WRITE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/** A network failure or timeout of a write: the server may have received it. */
export function toRequestError(error: unknown, timedOut: boolean, method?: string): ApiError {
  const e = toApiError(error, timedOut);
  if ((e.kind === "network" || e.kind === "timeout") && WRITE_METHODS.has((method ?? "GET").toUpperCase())) {
    // A connection that was never made (offline) cannot have saved anything; a timeout or a reset mid-flight might have.
    if (e.kind === "timeout" || (typeof navigator !== "undefined" && navigator.onLine !== false)) {
      return { ...e, uncertain: true, detail: e.kind === "timeout" ? UNCERTAIN_WRITE_MESSAGE : `${NETWORK_MESSAGE} If you had already pressed save, refresh to check whether it was saved before trying again.` };
    }
  }
  return e;
}

type Legacy422 = { loc?: (string | number)[]; msg?: string };

/** Builds an ApiError from a failed response body, standard or legacy. */
export function errorFromBody(status: number, body: Record<string, unknown> | null, statusText = ""): ApiError {
  const b = body ?? {};
  let fieldErrors = (b.field_errors && typeof b.field_errors === "object") ? b.field_errors as Record<string, string[]> : undefined;
  let detail: string;
  if (Array.isArray(b.detail)) {
    // FastAPI's raw validation list from an older server: name the fields at least.
    const items = b.detail as Legacy422[];
    fieldErrors = fieldErrors ?? {};
    for (const item of items) {
      const loc = (item.loc ?? []).filter((p) => !["body", "query", "path"].includes(String(p)));
      const key = loc.join(".") || "__all__";
      (fieldErrors[key] ??= []).push(String(item.msg ?? "is not valid").replace(/^Value error, /, ""));
    }
    detail = typeof b.message === "string" && b.message ? b.message
      : Object.entries(fieldErrors).map(([k, v]) => `${humanField(k)}: ${v.join(", ")}`).join(". ");
  } else {
    detail = String(b.message || b.detail || statusText || "");
  }
  return {
    status, kind: "http", detail: friendlyDetail(status, detail),
    ...(b.errors != null ? { errors: b.errors } : {}),
    ...(typeof b.code === "string" ? { code: b.code } : {}),
    ...(fieldErrors && Object.keys(fieldErrors).length ? { fieldErrors } : {}),
    ...(typeof b.request_id === "string" ? { requestId: b.request_id } : {}),
  };
}

/** `lines.0.quantity` -> "Line 1 quantity", `supplier_id` -> "Supplier". */
export function humanField(key: string): string {
  const parts = key.split(".").map((p, i, all) => /^\d+$/.test(p) ? `${(all[i - 1] ?? "item").replace(/_/g, " ").replace(/s$/, "")} ${Number(p) + 1}` : p);
  const merged = parts.filter((p, i) => !(parts[i + 1] && /\d+$/.test(parts[i + 1]) && parts[i + 1].startsWith(p.replace(/s$/, "").replace(/_/g, " "))));
  const text = merged.join(" ").replace(/_ids?$/, "").replace(/_id /g, " ").replace(/_/g, " ").trim();
  return text ? text[0].toUpperCase() + text.slice(1) : "This field";
}

// Old servers' and frameworks' words that tell a person nothing: replaced by what to do.
const GENERIC: Record<string, string> = {
  "internal server error": "We couldn't complete your request because of a problem on our side. Please try again.",
  "not permitted to perform this action": "You don't have permission to do this. Ask your administrator if you need access.",
  "forbidden": "You don't have permission to do this. Ask your administrator if you need access.",
  "resource not found": "We couldn't find that record. It may have been removed, or you may not have access to it.",
  "not found": "We couldn't find that record. It may have been removed, or you may not have access to it.",
  "resource already exists": "This record already exists. Change the details that must be unique and try again.",
  "something went wrong": FALLBACK_MESSAGE,
  "validation error": "Please check the highlighted details and try again.",
  "bad gateway": "The server is restarting or unavailable. Please try again in a moment.",
  "service unavailable": "The server is restarting or unavailable. Please try again in a moment.",
  "gateway timeout": "The server took too long to respond. Refresh to check whether your change was saved before trying again.",
};

function friendlyDetail(status: number, detail: string): string {
  const known = GENERIC[detail.trim().toLowerCase()];
  if (known) return known;
  if (detail.trim()) return detail;
  if (status === 403) return GENERIC.forbidden;
  if (status === 404) return GENERIC["not found"];
  if (status === 409) return "This change conflicts with the current data. Refresh and try again.";
  if (status === 413) return "The file or request is too large.";
  if (status >= 500) return GENERIC["internal server error"];
  return `Request failed (${status}).`;
}

/** The category that decides how an error is presented. */
export function errorCategory(error: unknown): ErrorCategory {
  const e = toApiError(error);
  if (e.uncertain) return "TRANSACTION_STATE";
  if (e.kind === "network" || e.kind === "timeout") return "NETWORK";
  if (e.kind === "session" || e.status === 401 || e.status === 403 || e.code === "PERMISSION_DENIED") return "PERMISSION";
  if (e.status === 404 || e.code === "NOT_FOUND") return "NOT_FOUND";
  if (e.code === "APPROVAL_REQUIRED" || e.code === "PRICE_CHANGED") return "TRANSACTION_STATE";
  if (e.status === 409 || e.code === "DUPLICATE" || e.code === "CONFLICT" || e.code === "IN_USE") return "CONFLICT";
  if (e.status === 422 || e.code === "VALIDATION_ERROR" || e.code === "INVALID_REFERENCE") {
    return Object.keys(e.fieldErrors ?? {}).length > 1 ? "FORM_VALIDATION" : "FIELD_VALIDATION";
  }
  if (e.status >= 500 || e.status === 0) return "SERVER";
  return "BUSINESS_RULE";
}

/** The server's messages per field (empty when it sent none). */
export function fieldErrorsOf(error: unknown): Record<string, string> {
  if (!isApiError(error) || !error.fieldErrors) return {};
  return Object.fromEntries(Object.entries(error.fieldErrors).filter(([, v]) => v?.length).map(([k, v]) => [k, v.join(" ")]));
}

/** A message a person can act on, for any error a screen receives. */
export function apiErrorMessage(error: unknown, fallback = FALLBACK_MESSAGE): string {
  if (error === null || error === undefined) return fallback;
  if (typeof error === "string") return error.trim() || fallback;
  if (isApiError(error)) {
    const text = error.detail.trim() || fallback;
    // A server failure carries its support reference so the person can quote it.
    return error.status >= 500 && error.requestId && !text.includes(error.requestId.slice(0, 8)) ? `${text} Reference: ${error.requestId.slice(0, 8)}.` : text;
  }
  // A screen's own check stored as { detail } (no status) is already a message for the person.
  const own = (error as { detail?: unknown }).detail;
  if (typeof own === "string" && own.trim()) return own.trim();
  const normalised = toApiError(error);
  if (normalised.detail !== FALLBACK_MESSAGE) return normalised.detail;
  const message = (error as { message?: unknown }).message;
  return typeof message === "string" && message.trim() ? message : fallback;
}

/** Whether repeating the same READ could succeed: a dropped connection, a timeout, a server error or rate limit.
 *  A 4xx (validation, permission, not found) will fail again, so it is not retried. Writes are never retried. */
export function isRetryableError(error: unknown): boolean {
  const e = toApiError(error);
  if (e.uncertain) return false;
  if (e.kind === "network" || e.kind === "timeout") return true;
  return e.status >= 500 || e.status === 408 || e.status === 429;
}
