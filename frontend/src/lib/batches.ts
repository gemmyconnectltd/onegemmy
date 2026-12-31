"use client";

import { useMyEntitlements } from "@/lib/api/hooks";

/** Batch numbers and expiry dates are for pharmacies only (retail and wholesale): the server decides and refuses the same way. */
export function useBatchExpiryOn(): boolean {
  return useMyEntitlements().data?.features?.batch_expiry === true;
}

/** One batch as sent to the server: the quantity is in the unit being received. */
export interface BatchInput { batch_number: string; expiry_date: string; quantity: string }

/** One batch as typed. With a single batch the quantity isn't asked: it is everything received. */
export interface BatchDraft { key: string; number: string; expiry: string; quantity: string }

export const newBatch = (): BatchDraft => ({ key: crypto.randomUUID(), number: "", expiry: "", quantity: "" });

/** Medicine with fewer days than this left is accepted with a warning. */
export const SHORT_EXPIRY_DAYS = 90;

const today = () => new Date().toLocaleDateString("en-CA");  // YYYY-MM-DD, this device's day

export function daysLeft(expiry: string): number | null {
  const day = Date.parse(`${expiry}T00:00:00Z`);
  return Number.isNaN(day) ? null : Math.round((day - Date.parse(`${today()}T00:00:00Z`)) / 86_400_000);
}

/** Batch quantities added up without decimal noise (three decimals, as the server keeps them). */
export const batchTotal = (rows: BatchDraft[]) => Math.round(rows.reduce((sum, r) => sum + (Number(r.quantity) || 0), 0) * 1000) / 1000;

export const toBatchInput = (rows: BatchDraft[], received: string | number): BatchInput[] =>
  rows.map((r) => ({ batch_number: r.number.trim(), expiry_date: r.expiry, quantity: rows.length === 1 ? String(received) : r.quantity }));

/** What is missing or wrong before saving, keyed like the server's own field errors (`lines.0.batches.1.expiry_date`). */
export function batchProblems(rows: BatchDraft[], received: string | number, prefix = "batches"): Record<string, string> {
  const problems: Record<string, string> = {};
  const seen = new Set<string>();
  rows.forEach((r, i) => {
    const number = r.number.trim().toLowerCase();
    if (!number) problems[`${prefix}.${i}.batch_number`] = "Enter the batch number.";
    else if (seen.has(number)) problems[`${prefix}.${i}.batch_number`] = "This batch is entered twice. Put its quantity on one line.";
    seen.add(number);
    const days = daysLeft(r.expiry);
    if (days === null) problems[`${prefix}.${i}.expiry_date`] = "Enter the expiry date.";
    else if (days < 0) problems[`${prefix}.${i}.expiry_date`] = "Already expired. Don't receive it; send it back to the supplier.";
    if (rows.length > 1 && !(Number(r.quantity) > 0)) problems[`${prefix}.${i}.quantity`] = "Enter how many are in this batch.";
  });
  if (rows.length > 1 && !Object.keys(problems).length && batchTotal(rows) !== Math.round(Number(received) * 1000) / 1000)
    problems[prefix] = `The batches add up to ${batchTotal(rows)}, but ${Number(received)} is being received.`;
  return problems;
}
