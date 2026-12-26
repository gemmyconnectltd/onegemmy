"use client";

import { Children, cloneElement, createContext, isValidElement, useContext, useId } from "react";
import type { ComponentProps, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { confirmDiscard } from "@/lib/feedback";
import { hasUnsavedChanges } from "@/lib/unsavedChanges";
import { Button } from "./Button";

/** Messages per field for the fields inside it, usually the server's (`fieldErrorsOf(error)` or `useSubmit().fieldErrors`).
 *  A `Field` with a matching `name` shows its message; see docs/ERROR_HANDLING.md. */
const FieldErrorsContext = createContext<Record<string, string | undefined>>({});
export function FieldErrors({ errors, children }: { errors: Record<string, string | undefined> | null | undefined; children: ReactNode }) {
  return <FieldErrorsContext.Provider value={errors ?? {}}>{children}</FieldErrorsContext.Provider>;
}

export function Field({
  label,
  required,
  hint,
  error,
  name,
  className,
  children,
}: {
  label?: string;
  required?: boolean;
  hint?: string;
  /** What is wrong with this field, shown under it in the error colour and announced with it. */
  error?: string | null | false;
  /** The request field this control fills (`selling_price`), so a server message for it appears here. */
  name?: string;
  className?: string;
  children: ReactNode;
}) {
  const fromServer = useContext(FieldErrorsContext);
  const message = error || (name ? fromServer[name] : undefined) || null;
  const generatedId = useId();
  const content = Children.toArray(children);
  const controlIndex = content.findIndex((child) => isValidElement(child) && (
    [Input, Select, Textarea].includes(child.type as typeof Input) ||
    (typeof child.type === "string" && ["input", "select", "textarea"].includes(child.type)) || content.length === 1
  ));
  const control = controlIndex >= 0 ? content[controlIndex] as React.ReactElement<{ id?: string; "aria-describedby"?: string; "aria-invalid"?: boolean | "true" | "false"; "data-field"?: string }> : null;
  const controlId = control?.props.id ?? generatedId;
  const hintId = `${controlId}-hint`;
  const errorId = `${controlId}-error`;
  const describedBy = [control?.props["aria-describedby"], message ? errorId : null, hint ? hintId : null].filter(Boolean).join(" ") || undefined;
  return (
    <div className={`min-w-0 ${className ?? ""}`}>
      {label && (
        <label htmlFor={control ? controlId : undefined} className="block text-[13px] font-medium text-foreground mb-1">
          {label}
          {required && <span className="text-red-500"> *</span>}
        </label>
      )}
      {control ? content.map((child, index) => index === controlIndex ? cloneElement(control, {
        id: controlId, "aria-describedby": describedBy,
        ...(message ? { "aria-invalid": true } : {}),
        ...(name ? { "data-field": name } : {}),
      }) : child) : children}
      {message && <p id={errorId} className="mt-1 text-xs text-(--error)">{message}</p>}
      {hint && <p id={hintId} className="text-[11px] text-muted mt-1">{hint}</p>}
    </div>
  );
}

const baseControl =
  "pesaa-control placeholder:text-muted/60 transition-colors";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={`${baseControl} ${className ?? ""}`} {...props} />;
}

export function Select({ className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={`${baseControl} ${className ?? ""}`} {...props}>
      {children}
    </select>
  );
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`${baseControl} resize-none ${className ?? ""}`} {...props} />;
}

export function FormFooter({
  submitLabel = "Save",
  onCancel,
  disabled,
  busy = false,
  busyLabel = "Saving…",
  cancelLabel = "Cancel",
  color,
}: {
  submitLabel?: string;
  onCancel: () => void;
  disabled?: boolean;
  /** The submission is running: the submit button shows the shared spinner and `busyLabel`, and nothing can be resubmitted. */
  busy?: boolean;
  busyLabel?: string;
  cancelLabel?: string;
  color?: string;
}) {
  return (
    <div className="flex items-center gap-2">
      <Button type="button" variant="secondary" disabled={busy} onClick={(e) => { const dialog = e.currentTarget.closest<HTMLElement>('[role="dialog"]'); if (!dialog || (dialog.dataset.workspaceDirty !== "true" && !hasUnsavedChanges(dialog))) { onCancel(); return; } void confirmDiscard().then((ok) => { if (ok) onCancel(); }); }} className="flex-1">
        {cancelLabel}
      </Button>
      <Button type="submit" variant="primary" color={color} disabled={disabled} loading={busy} loadingLabel={busyLabel} className="flex-1">
        {submitLabel}
      </Button>
    </div>
  );
}
