import { code128Widths } from "@/lib/code128";

/** A scannable Code 128 barcode of `value` (SVG, prints sharply at any size), with the text under it. */
export function Barcode({ value, height = 40, module = 1.4, className }: { value: string; height?: number; module?: number; className?: string }) {
  let widths: number[];
  try { widths = code128Widths(value); } catch { return null; }
  const quiet = 10; // modules of white space each side, so scanners find the edges
  const total = widths.reduce((a, b) => a + b, 0) + quiet * 2;
  // Where each bar starts: the quiet zone plus every bar and space before it (bars are the even entries).
  const starts = widths.map((_, i) => quiet + widths.slice(0, i).reduce((a, b) => a + b, 0));
  const bars = widths.map((w, i) => (i % 2 === 0 ? <rect key={i} x={starts[i]} y={0} width={w} height={height} /> : null));
  return (
    <figure className={className} aria-label={`Barcode ${value}`}>
      <svg viewBox={`0 0 ${total} ${height}`} width={total * module} height={height} className="block fill-current" shapeRendering="crispEdges" role="img" aria-hidden>
        <rect x={0} y={0} width={total} height={height} fill="white" />
        {bars}
      </svg>
      <figcaption className="mt-0.5 text-center font-mono text-[10px] tracking-[0.2em]">{value}</figcaption>
    </figure>
  );
}
