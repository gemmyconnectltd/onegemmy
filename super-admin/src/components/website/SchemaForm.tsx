"use client";

// Builds an editing form from a section type's JSON schema (sent by the API), so each section type gets exactly its own fields,
// limits and choices. The API validates again when saving and publishing.
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import type { JsonSchema, WebMedia } from "@/lib/api";
import { Field, Input, Select, Textarea } from "@/components/ui/Form";
import { Button } from "@/components/ui/Button";
import { MediaField } from "./MediaPicker";

/* eslint-disable @typescript-eslint/no-explicit-any */
type Value = any;

const LABELS: Record<string, string> = {
  href: "Link", primary_cta: "Main button", secondary_cta: "Second button", cta: "Button", heading: "Heading", subtitle: "Highlighted words",
  eyebrow: "Small label above the heading", description: "Text", note: "Small note", items: "Items", links: "Links", body: "Text blocks",
  image_side: "Image side", variant: "Layout", icon: "Icon (Lucide name, e.g. ShoppingCart)", visible: "Show on the website", source: "Source",
  question: "Question", answer: "Answer", quote: "Quote", name: "Name", role: "Role", company: "Company", caption: "Caption",
  steps: "Steps", related: "Related pages (paths, one per line)", intro: "Introduction", headline: "Headline", notes: "Notes (one per line)",
  details: "Contact details", anchor: "Anchor (optional)", images: "Images", bullets: "Highlights", screen: "Screen shown in the device", background: "Background", text: "Text",
};
const HINTS: Record<string, string> = {
  href: "/page, /page#part, app:/register (the app), https://…, mailto: or tel:",
  text: "Use **bold**, *italic* and [link text](/page). No HTML.",
  heading: "Start a new line with Enter where the design breaks the heading.",
  source: "manual, or live:businesses, live:modules, live:currencies, live:countries for a figure the website fills in",
  anchor: "Lets a link jump here: /page#anchor. Lowercase letters, numbers and dashes.",
};
const ENUM_LABELS: Record<string, string> = {
  paragraph: "Paragraph", heading: "Heading", list: "Bulleted list", quote: "Quote", page: "Standard", home: "Home page", cards: "Cards",
  plain: "Image", device: "Laptop frame", phones: "Two phones", left: "Left", right: "Right", brand: "Green", light: "Light", dark: "Dark",
  info: "Information", success: "Success", warning: "Warning",
};

const human = (key: string) => LABELS[key] ?? key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** Follows $ref and unwraps "X or null". */
function resolve(s: JsonSchema, root: JsonSchema): { schema: JsonSchema; nullable: boolean } {
  let nullable = false;
  let cur = s;
  if (cur.anyOf) {
    nullable = cur.anyOf.some((a) => a.type === "null");
    cur = cur.anyOf.find((a) => a.type !== "null") ?? cur;
  }
  if (cur.$ref) cur = root.$defs?.[cur.$ref.split("/").pop()!] ?? cur;
  return { schema: cur, nullable };
}

/** A new, valid-looking value for a schema (used when adding an item). */
export function emptyValue(s: JsonSchema, root: JsonSchema): Value {
  const { schema, nullable } = resolve(s, root);
  if (s.default !== undefined) return structuredClone(s.default);
  if (nullable) return null;
  if (schema.enum) return schema.enum[0];
  if (schema.type === "array") return [];
  if (schema.type === "boolean") return false;
  if (schema.type === "integer" || schema.type === "number") return 0;
  if (schema.type === "object") return Object.fromEntries(Object.entries(schema.properties ?? {}).filter(([k]) => (schema.required ?? []).includes(k) || schema.properties![k].default !== undefined).map(([k, p]) => [k, emptyValue(p, root)]));
  return "";
}

export function SchemaForm({ schema, root, value, onChange }: { schema: JsonSchema; root?: JsonSchema; value: Value; onChange: (v: Value) => void }) {
  const r = root ?? schema;
  const props = Object.entries(schema.properties ?? {});
  return (
    <div className="space-y-3">
      {props.map(([k, p]) => <SchemaField key={k} name={k} schema={p} root={r} required={(schema.required ?? []).includes(k)} value={value?.[k]} onChange={(v) => onChange({ ...value, [k]: v })} />)}
    </div>
  );
}

function SchemaField({ name, schema: raw, root, value, onChange, required }: { name: string; schema: JsonSchema; root: JsonSchema; value: Value; onChange: (v: Value) => void; required?: boolean }) {
  const { schema, nullable } = resolve(raw, root);
  const label = human(name);
  if (schema.title === "Media") return <MediaField label={label} value={value as WebMedia | null} onChange={onChange} />;

  if (schema.type === "object") {
    if (nullable && (value === null || value === undefined)) {
      return <div><Button size="sm" variant="outline" onClick={() => onChange(emptyValue({ ...schema, default: undefined }, root))}><Plus size={13} /> Add {label.toLowerCase()}</Button></div>;
    }
    return (
      <fieldset className="space-y-3 rounded-lg border border-border p-3">
        <legend className="px-1 text-[13px] font-medium">{label}</legend>
        <SchemaForm schema={schema} root={root} value={value ?? {}} onChange={onChange} />
        {nullable && <Button size="sm" variant="ghost" onClick={() => onChange(null)}><Trash2 size={13} /> Remove {label.toLowerCase()}</Button>}
      </fieldset>
    );
  }

  if (schema.type === "array") {
    const items = resolve(schema.items ?? {}, root).schema;
    const list: Value[] = Array.isArray(value) ? value : [];
    if (items.type === "string" && !items.enum) {
      return <Field label={label} hint={HINTS[name] ?? "One per line."}><Textarea rows={Math.min(8, Math.max(3, list.length + 1))} value={list.join("\n")} onChange={(e) => onChange(e.target.value.split("\n"))} onBlur={() => onChange(list.map((s) => s.trim()).filter(Boolean))} /></Field>;
    }
    const max = schema.maxItems ?? Infinity;
    const move = (i: number, d: number) => { const next = [...list]; [next[i], next[i + d]] = [next[i + d], next[i]]; onChange(next); };
    return (
      <fieldset className="space-y-2 rounded-lg border border-border p-3">
        <legend className="px-1 text-[13px] font-medium">{label} <span className="text-[11px] font-normal text-muted">({list.length}{Number.isFinite(max) ? ` of ${max}` : ""})</span></legend>
        {list.map((item, i) => (
          <div key={i} className="space-y-2 rounded-md border border-border bg-surface/40 p-3">
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-[12px] font-semibold text-muted">{itemTitle(item, i)}</p>
              <div className="flex gap-1">
                <Button size="icon-sm" variant="ghost" aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp size={13} /></Button>
                <Button size="icon-sm" variant="ghost" aria-label="Move down" disabled={i === list.length - 1} onClick={() => move(i, 1)}><ArrowDown size={13} /></Button>
                <Button size="icon-sm" variant="ghost" aria-label="Remove" onClick={() => onChange(list.filter((_, j) => j !== i))}><Trash2 size={13} /></Button>
              </div>
            </div>
            {items.type === "object"
              ? items.title === "Media" ? <MediaField label="Image" value={item} onChange={(v) => onChange(list.map((x, j) => (j === i ? v : x)).filter(Boolean))} />
                : <SchemaForm schema={items} root={root} value={item} onChange={(v) => onChange(list.map((x, j) => (j === i ? v : x)))} />
              : <SchemaField name={name} schema={items} root={root} value={item} onChange={(v) => onChange(list.map((x, j) => (j === i ? v : x)))} />}
          </div>
        ))}
        {list.length < max && <Button size="sm" variant="outline" onClick={() => onChange([...list, emptyValue(items, root)])}><Plus size={13} /> Add</Button>}
      </fieldset>
    );
  }

  if (schema.enum) {
    return <Field label={label} required={required}><Select value={value ?? ""} onChange={(e) => onChange(e.target.value)}>{nullable && <option value="">—</option>}{schema.enum.map((o) => <option key={o} value={o}>{ENUM_LABELS[o] ?? human(o)}</option>)}</Select></Field>;
  }
  if (schema.type === "boolean") {
    return <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" className="h-4 w-4 accent-[var(--primary)]" checked={!!value} onChange={(e) => onChange(e.target.checked)} />{label}</label>;
  }
  if (schema.type === "integer" || schema.type === "number") {
    return <Field label={label} required={required}><Input type="number" value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} /></Field>;
  }
  const long = (schema.maxLength ?? 0) > 200 || name === "text" || name === "answer" || name === "quote";
  const text = value ?? "";
  const set = (v: string) => onChange(nullable && v === "" ? null : v);
  return (
    <Field label={label} required={required} hint={HINTS[name]}>
      {long || name === "heading"
        ? <Textarea rows={name === "heading" ? 2 : (schema.maxLength ?? 0) > 1000 ? 6 : 3} maxLength={schema.maxLength} value={text} onChange={(e) => set(e.target.value)} />
        : <Input maxLength={schema.maxLength} value={text} onChange={(e) => set(e.target.value)} />}
    </Field>
  );
}

function itemTitle(item: Value, i: number): string {
  if (item && typeof item === "object") {
    const t = item.title ?? item.label ?? item.question ?? item.name ?? item.heading ?? item.text ?? item.value;
    if (typeof t === "string" && t.trim()) return `${i + 1}. ${t.slice(0, 80)}`;
  }
  return `Item ${i + 1}`;
}
