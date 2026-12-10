export type ReceiptPaper = "58mm" | "80mm" | "A4";

/** A separate document guarantees that the POS, modal and cart cannot enter the print tree. */
export async function printReceipt(source: HTMLElement, paper: ReceiptPaper): Promise<void> {
  const frame = document.createElement("iframe");
  frame.title = "Printable receipt";
  frame.dataset.receiptPrintFrame = "true";
  Object.assign(frame.style, { position: "fixed", left: "-10000px", top: "0", border: "0", width: paper === "A4" ? "186mm" : `${Number.parseInt(paper) - 4}mm`, height: "1000px" });
  document.body.appendChild(frame);
  const doc = frame.contentDocument;
  const win = frame.contentWindow;
  if (!doc || !win) { frame.remove(); throw new Error("The receipt print window could not be opened."); }
  try {
    doc.open();
    doc.write('<!doctype html><html><head><meta charset="utf-8"><title>Order</title></head><body></body></html>');
    doc.close();
    doc.title = "Order";
    const style = doc.createElement("style");
    style.textContent = `
      *{box-sizing:border-box}html,body{margin:0;padding:0;background:white;color:black}
      body{font:12px/1.4 Arial,sans-serif;width:${paper === "A4" ? "186mm" : `${Number.parseInt(paper) - 4}mm`}}
      .pos-receipt{width:100%;overflow:visible;height:auto;padding:2mm}
      h1{font-size:16px;margin:3px 0}h2,p{margin:3px 0}small{font-size:10px}
      .receipt-heading{text-align:center;border-bottom:1px dashed gray;padding-bottom:8px;margin-bottom:8px}
      .receipt-heading p{color:#333}
      .receipt-logo-frame{width:16mm;height:16mm;margin:0 auto 5px;border:1px solid #ccc;border-radius:3mm;padding:1mm;display:flex;align-items:center;justify-content:center;overflow:hidden}
      .receipt-logo{display:block;max-width:100%;max-height:100%;object-fit:contain}
      .receipt-order{border-bottom:1px dashed gray;padding-bottom:8px;margin-bottom:8px}
      .receipt-title{text-align:center;font-size:9px;letter-spacing:.2em;text-transform:uppercase;margin:0;color:#444}
      .receipt-number{text-align:center;font-size:15px;font-weight:bold;margin:1px 0 6px}
      .receipt-info{display:flex;justify-content:space-between;gap:8px;margin:2px 0}.receipt-info span:first-child{color:#555}
      table{width:100%;border-collapse:collapse;table-layout:fixed}th{font-size:9px;text-align:left;border-bottom:1px solid gray}
      td,th{padding:4px 2px;vertical-align:top}tbody tr{border-bottom:1px dotted #bbb}tbody tr:last-child{border-bottom:0}
      .receipt-num{width:7%;color:#555}.receipt-qty{width:10%;text-align:center}th:nth-child(4),td:nth-child(4){width:21%;text-align:right}
      th:last-child,td:last-child{width:23%;text-align:right}.receipt-care{font-size:10px;margin:2px 0 0;color:#333}
      .receipt-item-name{overflow-wrap:anywhere;white-space:normal}.receipt-meta{font-size:10px;color:#333}
      .receipt-totals{border-top:1px dashed gray;padding-top:6px;margin-top:6px}
      .receipt-row{display:flex;justify-content:space-between;gap:8px;margin:3px 0;overflow-wrap:anywhere}
      .receipt-row strong{text-align:right}.receipt-grand{font-size:15px;font-weight:bold;border-top:1px solid gray;padding-top:5px}
      .receipt-footer{text-align:center;margin-top:12px;padding-top:8px;border-top:1px dashed gray;font-size:10px}
      .receipt-qr{display:flex;flex-direction:column;align-items:center;margin:0 0 6px}.receipt-qr figcaption{font-size:9px;color:#444}
      .receipt-qr-code{width:22mm;height:22mm;background:white}.receipt-qr-code svg{width:100%;height:100%}
      .receipt-thanks{font-size:12px;font-weight:bold;margin:0}.receipt-welcome{font-size:10px;margin:2px 0 0}
      .receipt-powered{text-align:center;font-size:9px;letter-spacing:.03em;margin-top:6px}tr{break-inside:avoid}thead{display:table-header-group}
      ${paper === "A4" ? `
      body{font-size:13px;line-height:1.5}.pos-receipt{padding:0}
      h1{font-size:24px;margin:4px 0 8px}
      .receipt-heading{border-bottom:2px solid #111;padding-bottom:14px;margin-bottom:16px}
      .receipt-logo-frame{width:26mm;height:26mm}
      th{font-size:11px;padding:8px 6px;border-bottom:2px solid #111}
      td{padding:9px 6px;border-bottom:1px solid #ddd}th:last-child,td:last-child{width:24%}
      .receipt-totals{width:60%;border-top:0;margin-top:14px}
      .receipt-grand{font-size:17px}
      .receipt-footer{border-top:1px solid #ddd;padding-top:12px;margin-top:28px;font-size:11px}.receipt-thanks{font-size:15px}
      .receipt-order{display:grid;grid-template-columns:1fr 1fr;column-gap:16mm}.receipt-title,.receipt-number{grid-column:1/-1}` : ""}
      ${paper === "58mm" ? `.receipt-num{display:none}.receipt-qty{width:12%}th:nth-child(4),td:nth-child(4){width:22%}th:last-child,td:last-child{width:26%}` : ""}
      @media print{html,body,.pos-receipt{overflow:visible!important;height:auto!important;max-height:none!important}}
    `;
    doc.head.appendChild(style);
    doc.body.appendChild(source.cloneNode(true));
    await Promise.all(Array.from(doc.images).map(image => image.complete ? Promise.resolve() : Promise.race([
      new Promise<void>(resolve => { image.onload = () => resolve(); image.onerror = () => resolve(); }),
      new Promise<void>(resolve => setTimeout(resolve, 3000)),
    ])));
    await doc.fonts.ready;
    const width = paper === "A4" ? 210 : Number.parseInt(paper);
    const height = paper === "A4" ? 297 : Math.max(45, Math.min(5000, Math.ceil(doc.body.scrollHeight * 25.4 / 96) + 6));
    style.textContent += `\n@page{size:${width}mm ${height}mm;margin:${paper === "A4" ? 12 : 2}mm}`;
    win.addEventListener("afterprint", () => frame.remove(), { once: true });
    // Some browsers do not fire afterprint; leave enough time for an open print dialog.
    setTimeout(() => frame.remove(), 300000);
    win.focus();
    win.print();
  } catch (error) { frame.remove(); throw error; }
}
