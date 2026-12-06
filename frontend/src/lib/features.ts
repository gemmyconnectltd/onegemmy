/** Build-time feature switches (NEXT_PUBLIC_* values are inlined by Next.js; `process` is guarded for plain Node tests). */

/** Till Management (till sessions, cash in/out, handovers, cash counts against the books). Off by default: the app shows
 *  Undeposited Funds on its own, till pages redirect and the till APIs answer 404 (backend FEATURE_TILL_MANAGEMENT). */
export const tillManagementEnabled: boolean =
  typeof process !== "undefined" && process.env.NEXT_PUBLIC_FEATURE_TILL_MANAGEMENT === "true";

export const features = { tillManagement: tillManagementEnabled } as const;
