// ESC/POS: the command language of the P58E and most other 58 mm / 80 mm receipt printers. Only the common subset is
// used (reset, alignment, bold, double size, feed, cut, QR, raster image) so cheap clones print it the same way.
// Text is sent as plain ASCII: code pages differ between clones, and accented letters would come out as garbage.

const ESC = 0x1b;
const GS = 0x1d;

/** Characters per line in the printer's standard font (12x24 dots): 384 dots on 58 mm paper, 576 on 80 mm. */
export const COLUMNS = { "58mm": 32, "80mm": 48 } as const;
export const DOTS = { "58mm": 384, "80mm": 576 } as const;
export type ThermalPaper = keyof typeof COLUMNS;

const REPLACEMENTS: Record<string, string> = {
  "−": "-", "–": "-", "—": "-", "×": "x", "·": "-", "•": "*", "…": "...", "‘": "'", "’": "'", "“": '"', "”": '"',
  "€": "EUR", "£": "GBP", "₦": "NGN", "₵": "GHS", "₹": "INR", "ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", " ": " ", " ": " ",
};

/** Text the printer shows correctly on any code page: accents removed, symbols spelled out, anything else as "?". */
export function toPrintable(value: string): string {
  return Array.from(value.replace(/[\r\t]/g, " "))
    .map((ch) => REPLACEMENTS[ch] ?? ch)
    .join("")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^\x20-\x7e\n]/g, "?");
}

/** Breaks text into lines of at most `width` characters, at spaces where possible. */
export function wrap(text: string, width: number): string[] {
  const out: string[] = [];
  for (const paragraph of toPrintable(text).split("\n")) {
    let line = "";
    for (const word of paragraph.split(/ +/)) {
      let w = word;
      while (w.length > width) {  // a word longer than the line is cut
        if (line) { out.push(line); line = ""; }
        out.push(w.slice(0, width));
        w = w.slice(width);
      }
      if (!line) line = w;
      else if (line.length + 1 + w.length <= width) line += ` ${w}`;
      else { out.push(line); line = w; }
    }
    out.push(line);
  }
  return out;
}

/** A label on the left and a value on the right; a label too long for the line wraps above the value. */
export function columns(left: string, right: string, width: number): string[] {
  const l = toPrintable(left);
  const r = toPrintable(right);
  if (l.length + 1 + r.length <= width) return [l + " ".repeat(width - l.length - r.length) + r];
  const lines = wrap(l, width);
  const last = lines[lines.length - 1];
  if (last.length + 1 + r.length <= width) lines[lines.length - 1] = last + " ".repeat(width - last.length - r.length) + r;
  else lines.push(r.length >= width ? r.slice(0, width) : " ".repeat(width - r.length) + r);
  return lines;
}

/** A 1-bit image: `width` is a multiple of 8, each row `width / 8` bytes, most significant bit = leftmost dot. */
export interface RasterImage { width: number; height: number; data: Uint8Array }

export class EscPos {
  private chunks: number[] = [];
  constructor(readonly paper: ThermalPaper = "58mm") {}
  get width() { return COLUMNS[this.paper]; }

  raw(...bytes: number[]) { this.chunks.push(...bytes); return this; }
  init() { return this.raw(ESC, 0x40); }
  align(where: "left" | "center" | "right") { return this.raw(ESC, 0x61, where === "left" ? 0 : where === "center" ? 1 : 2); }
  bold(on: boolean) { return this.raw(ESC, 0x45, on ? 1 : 0); }
  /** Double width and/or height. A double-width line holds half as many characters. */
  size(doubleWidth: boolean, doubleHeight: boolean) { return this.raw(GS, 0x21, (doubleWidth ? 0x10 : 0) | (doubleHeight ? 0x01 : 0)); }
  text(value: string) { for (const ch of toPrintable(value)) this.chunks.push(ch.charCodeAt(0)); return this; }
  line(value = "") { return this.text(value).raw(0x0a); }
  /** Wrapped to the paper (or to half of it when printing double width). */
  para(value: string, doubleWidth = false) { for (const l of wrap(value, doubleWidth ? Math.floor(this.width / 2) : this.width)) this.line(l); return this; }
  pair(left: string, right: string) { for (const l of columns(left, right, this.width)) this.line(l); return this; }
  rule(ch = "-") { return this.line(ch.repeat(this.width)); }
  feed(lines: number) { return this.raw(ESC, 0x64, Math.max(0, Math.min(255, lines))); }
  /** Partial cut. Printers without a cutter (like the P58E, which has a tear bar) ignore it. */
  cut() { return this.raw(GS, 0x56, 0x42, 0x00); }

  /** A QR code (model 2). Printers without QR support skip it or print the command as nothing. */
  qr(data: string, moduleSize = 5) {
    const bytes = Array.from(toPrintable(data)).map((c) => c.charCodeAt(0));
    const len = bytes.length + 3;
    this.raw(GS, 0x28, 0x6b, 4, 0, 0x31, 0x41, 0x32, 0x00);                // model 2
    this.raw(GS, 0x28, 0x6b, 3, 0, 0x31, 0x43, Math.max(1, Math.min(16, moduleSize)));
    this.raw(GS, 0x28, 0x6b, 3, 0, 0x31, 0x45, 0x31);                      // error correction M
    this.raw(GS, 0x28, 0x6b, len & 0xff, len >> 8, 0x31, 0x50, 0x30, ...bytes);
    return this.raw(GS, 0x28, 0x6b, 3, 0, 0x31, 0x51, 0x30);               // print it
  }

  /** A raster image (GS v 0), sent in bands of 24 rows: small printer buffers overflow on one large image. */
  image(img: RasterImage) {
    const rowBytes = img.width / 8;
    for (let y = 0; y < img.height; y += 24) {
      const rows = Math.min(24, img.height - y);
      this.raw(GS, 0x76, 0x30, 0, rowBytes & 0xff, rowBytes >> 8, rows & 0xff, rows >> 8);
      this.raw(...img.data.subarray(y * rowBytes, (y + rows) * rowBytes));
    }
    return this;
  }

  build(): Uint8Array { return Uint8Array.from(this.chunks); }
}

/** Turns RGBA pixels into a 1-bit raster: dark, opaque pixels print; transparent ones stay white. */
export function toRaster(rgba: Uint8ClampedArray, width: number, height: number, threshold = 160): RasterImage {
  const padded = Math.ceil(width / 8) * 8;
  const data = new Uint8Array((padded / 8) * height);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      const alpha = rgba[i + 3] / 255;
      const luminance = (0.299 * rgba[i] + 0.587 * rgba[i + 1] + 0.114 * rgba[i + 2]) * alpha + 255 * (1 - alpha);
      if (luminance < threshold) data[y * (padded / 8) + (x >> 3)] |= 0x80 >> (x & 7);
    }
  }
  return { width: padded, height, data };
}
