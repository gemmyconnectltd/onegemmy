"use client";
import { useCallback, useSyncExternalStore } from "react";
import type { SaleResult } from "@/components/pos/types";
import { paymentLabel } from "@/components/pos/ReceiptDocument";
import type { Tenant } from "@/lib/api";
import { resolveUploadUrl } from "@/lib/api/client";
import { VAT_LABELS } from "@/lib/api/sales";
import { useCurrentTenant } from "@/lib/api/hooks";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/date";
import { receiptFor } from "@/lib/documentWords";
import { DOTS, toRaster, type RasterImage, type ThermalPaper } from "./escpos";
import { linkStatus, send, subscribeLinks } from "./manager";
import { buildReceipt } from "./receiptEscpos";
import { listPrinters, printersFor, subscribe, type SavedPrinter } from "./store";

const logos = new Map<string, Promise<RasterImage | null>>();

/** The business logo as a 1-bit image, at most half the paper wide. Null when it can't be read (no logo, offline, or
 *  the image server doesn't allow it to be read back): the receipt then prints without it. */
export function logoRaster(url: string | null | undefined, paper: ThermalPaper): Promise<RasterImage | null> {
  const src = url ? resolveUploadUrl(url) : null;
  if (!src || typeof document === "undefined") return Promise.resolve(null);
  const k = `${src}|${paper}`;
  if (!logos.has(k)) logos.set(k, new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    const done = setTimeout(() => resolve(null), 4000);
    img.onerror = () => { clearTimeout(done); resolve(null); };
    img.onload = () => {
      clearTimeout(done);
      try {
        const maxW = Math.floor(DOTS[paper] / 2);
        const scale = Math.min(1, maxW / img.naturalWidth, 120 / img.naturalHeight);
        const w = Math.max(8, Math.round(img.naturalWidth * scale));
        const h = Math.max(1, Math.round(img.naturalHeight * scale));
        const canvas = document.createElement("canvas");
        canvas.width = w; canvas.height = h;
        const ctx = canvas.getContext("2d");
        if (!ctx) return resolve(null);
        ctx.drawImage(img, 0, 0, w, h);
        resolve(toRaster(ctx.getImageData(0, 0, w, h).data, w, h));
      } catch { resolve(null); }  // a cross-origin image without permission can't be read
    };
    img.src = src;
  }));
  return logos.get(k)!;
}

export interface MoneyFormat { currencySymbol: string; fmt: (value: number) => string; vatEnabled: boolean }

export async function receiptBytes(sale: SaleResult, tenant: Tenant | undefined, printer: SavedPrinter, m: MoneyFormat): Promise<Uint8Array> {
  const logo = printer.showLogo ? await logoRaster(tenant?.logo_url, printer.paper) : null;
  return buildReceipt(sale, tenant, {
    paper: printer.paper, money: (v) => `${m.currencySymbol} ${m.fmt(v)}`, dateTime: (d) => fmtDateTime(d), paymentLabel,
    receiptTitle: receiptFor(sale.orderId), vatEnabled: m.vatEnabled, vatLabel: (t) => VAT_LABELS[t as keyof typeof VAT_LABELS] ?? t,
    header: printer.header, footer: printer.footer, showCustomer: printer.showCustomer, showTax: printer.showTax,
    qrData: printer.showQr ? sale.orderId : null, logo, branchName: sale.branchName ?? printer.branchName,
  });
}

const NONE: SavedPrinter[] = [];

/** Every printer set up on this device for the current business (management page). */
export function useDevicePrinters(): { tenantId: string | null; printers: SavedPrinter[] } {
  const { data: tenant } = useCurrentTenant();
  const tenantId = tenant?.id ?? null;
  const printers = useSyncExternalStore(subscribe, () => tenantId ? listPrinters(tenantId) : NONE, () => NONE);
  return { tenantId, printers };
}

/** Live connection state of one printer. */
export function useLinkStatus(printerId: string | undefined) {
  return useSyncExternalStore(subscribeLinks, () => linkStatus(printerId ?? ""), () => linkStatus(""));
}

/** The printers this till can print receipts on (its branch's, default first) and a function to print a saved sale. */
export function useReceiptPrinters() {
  const { data: tenant } = useCurrentTenant();
  const { activeBranchId } = useAuth();
  const { tenantId, printers: all } = useDevicePrinters();
  const printers = printersFor(all, activeBranchId).filter((p) => p.connection !== "system");
  const print = useCallback(async (printer: SavedPrinter, sale: SaleResult, m: MoneyFormat, opts: { interactive?: boolean; copies?: number } = {}) => {
    if (!tenantId) throw new Error("The business hasn't loaded yet.");
    const data = await receiptBytes(sale, tenant, printer, m);
    return send(tenantId, printer, data, { reference: sale.orderId, copies: opts.copies ?? printer.copies, interactive: opts.interactive ?? true });
  }, [tenant, tenantId]);
  return { printers, defaultPrinter: printers[0] ?? null, print, tenant };
}
