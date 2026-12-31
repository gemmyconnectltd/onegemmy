"use client";

import { useQueryClient } from "@tanstack/react-query";
import type { ProductBulkRow } from "@/components/inventory/ProductFormDrawer";
import type { ImportOutcome, ImportRowMeta } from "@/components/ui/CsvImportDrawer";
import { apiErrorMessage } from "@/lib/api/errors";
import { useBulkCreateProducts } from "@/lib/api/hooks";
import { importsApi } from "@/lib/api/imports";
import { inventoryApi } from "@/lib/api/inventory";

/** Imports products from a sheet and attaches their pictures: the Products page's Import and the Get set up step's
 *  "Import your products" window both use this, so an import behaves the same wherever it starts. */
export function useProductBulkImport() {
  const queryClient = useQueryClient();
  const bulkCreateProducts = useBulkCreateProducts();
  return async (items: ProductBulkRow[], file?: File, progress?: (status: string) => void, rows?: ImportRowMeta[]): Promise<ImportOutcome> => {
    const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
    progress?.(`Importing ${plural(items.length, "product")}…`);
    const created = (await bulkCreateProducts.mutateAsync(items.map((v) => ({
      name: v.name, sku: v.sku || null,
      barcode: v.barcode || null, subcategory: v.subcategory || null,
      category_id: v.category_id && !v.category_id.startsWith("__fb") ? v.category_id : null,
      brand_id: v.brand_id && !v.brand_id.startsWith("__fb") ? v.brand_id : null,
      unit_id: v.unit_id && !v.unit_id.startsWith("__fb") ? v.unit_id : null,
      price: v.price, cost: v.cost, stock: v.stock, min_stock: v.minStock,
      wholesale_price: v.wholesalePrice ?? null, wholesale_min_qty: v.wholesalePrice != null ? v.wholesaleMinQty ?? null : null,
      batch_number: v.batchNumber || null,
      expiry_date: v.expiryDate || null,
      manufactured_date: v.manufacturedDate || null,
      image_url: v.imageUrl || null,
    })))).data;
    const problems: { label: string; reason: string }[] = (created.errors ?? []).map((reason) => ({ label: "Product", reason }));
    let summary = `${plural(created.created, "product")} imported${created.failed ? `, ${created.failed} not imported` : ""}`;
    const ids = created.ids ?? [];
    // Pictures follow their own row to the product just created from it, so corrections made during review never mismatch them.
    // A problem with pictures never undoes the products that were created.
    const sheetRows: Record<number, string> = {};
    const chosen: { id: string; file: File; row: number }[] = [];
    rows?.forEach((meta, i) => {
      const id = ids[i];
      if (!id) return;
      if (meta.picture instanceof File) chosen.push({ id, file: meta.picture, row: meta.sheetRow });
      else if (meta.picture === undefined && meta.sheetRow) sheetRows[meta.sheetRow] = id;
    });
    let attached = 0, extras = 0;
    if (file && /\.xlsx$/i.test(file.name) && Object.keys(sheetRows).length && (await countWorkbookPictures(file)) !== 0) {
      progress?.("Products imported. Attaching the pictures from your sheet…");
      try {
        const pictures = (await importsApi.attachSheetPictures(file, sheetRows)).data;
        attached += pictures.total_pictures; extras += pictures.extra_pictures;
        problems.push(...pictures.problems.map((p) => ({ label: p.file, reason: p.reason })));
      } catch (e) {
        problems.push({ label: "Pictures", reason: apiErrorMessage(e, "The pictures in the sheet could not be attached") });
      }
    }
    for (const [n, pick] of chosen.entries()) {
      progress?.(`Attaching pictures ${n + 1}/${chosen.length}…`);
      try {
        const res = await inventoryApi.uploadProductImage(pick.id, pick.file);
        if (!(res as { data?: unknown }).data) throw res;
        attached += 1;
      } catch (e) {
        problems.push({ label: `Row ${pick.row}`, reason: apiErrorMessage(e, "The picture could not be uploaded") });
      }
    }
    if (attached || chosen.length) await queryClient.invalidateQueries({ queryKey: ["inventory"] });
    if (attached) summary += `, ${plural(attached, "picture")} attached${extras ? ` (${extras} extra)` : ""}`;
    return { summary: `${summary}.`, problems, imported: created.created, failed: created.failed };
  };
}

/** How many pictures are pasted into an .xlsx (it is a ZIP; pictures live in xl/media). null when it can't be told. */
async function countWorkbookPictures(file: File): Promise<number | null> {
  try {
    const XLSX = await import("xlsx");
    const zip = XLSX.CFB.read(new Uint8Array(await file.arrayBuffer()), { type: "array" }) as { FullPaths: string[] };
    return zip.FullPaths.filter((p) => /(^|\/)xl\/media\/[^/]+$/i.test(p)).length;
  } catch { return null; }
}
