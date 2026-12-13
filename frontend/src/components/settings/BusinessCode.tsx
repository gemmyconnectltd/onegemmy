"use client";
import { useState } from "react";
import { Check, Copy } from "lucide-react";

/** The PESAA Business Identification Code (PSA-YYYYMMDD-XXXX), read-only, with a copy button. Issued by the server, never edited. */
export function BusinessCode({ code, className = "" }: { code?: string | null; className?: string }) {
  const [copied, setCopied] = useState(false);
  if (!code) return <span className={`text-muted ${className}`}>—</span>;
  const copy = () => void navigator.clipboard?.writeText(code).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500); }).catch(() => setCopied(false));
  return (
    <span className={`inline-flex items-center gap-1.5 ${className}`}>
      <span className="font-mono text-[13px] font-semibold text-foreground">{code}</span>
      <button type="button" onClick={copy} aria-label={copied ? "Business code copied" : `Copy business code ${code}`} title="Copy"
        className="flex h-6 w-6 items-center justify-center rounded-md text-muted hover:bg-surface hover:text-foreground focus-visible:outline-2 focus-visible:outline-accent">
        {copied ? <Check size={13} className="text-accent" /> : <Copy size={13} />}
      </button>
      <span role="status" className="sr-only">{copied ? "Copied" : ""}</span>
    </span>
  );
}
