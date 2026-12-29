# PESAA standard: validation, error handling and submission feedback

**Mandatory for every form, endpoint and submission in PESAA: existing ones when they are touched, and all new ones.**
A feature is not done until it meets the [Definition of done](#definition-of-done).
The principle: **never leave a person guessing what went wrong, where, or what to do next.**

Read this before you build or change a form, an API endpoint or anything that saves. Reuse the pieces below. If a
feature truly needs a different pattern, extend the shared pieces and document why here. Never add a parallel system.

---

## 1. The pieces (single source of truth)

| Layer | Where | What it does |
|---|---|---|
| Error envelope | `backend/app/core/response.py` `error_response` | One shape for every failure (§2). |
| Exceptions | `backend/app/core/exceptions.py` | `AppError` and its subclasses: `ValidationError` 422, `NotFoundError` 404, `ConflictError` 409, `ForbiddenError` 403, `ApprovalRequiredError`, `PriceChangedError`, `QuotaExceededError`. Each can carry `code` and `field_errors`. |
| Global handlers | `exceptions.py`, registered in `app/main.py` | Request validation becomes readable per-field messages. Database constraint failures (duplicate, missing link, in use) become 409/422 with the field. Unknown routes use the envelope. Unexpected errors become a safe 500 with a support reference. |
| Message wording | `backend/app/core/error_messages.py` | Pydantic error → sentence; Postgres constraint → sentence. Never echoes other records' values, SQL or table names. |
| Client adapter | `frontend/src/lib/api/errors.ts` | `ApiError` {status, detail, kind, code, fieldErrors, requestId, uncertain}. `errorFromBody` reads both the standard and the legacy shapes. `apiErrorMessage(e, fallback)`, `fieldErrorsOf(e)`, `errorCategory(e)`, `isRetryableError(e)`. |
| Submission | `frontend/src/lib/useSubmit.ts` | The lifecycle (§4): one submission at a time, success only after confirmation, errors kept for the form. |
| Field errors | `Field error=… / name=…` and `<FieldErrors errors={fieldErrorsOf(e)}>` (`components/ui/Form.tsx`) | A message under the field, `aria-invalid`, `aria-describedby`, the error colour. |
| Error summary | `FormErrorSummary errors=… error={e}` (`components/ui/FormKit.tsx`) | Top of the form. It counts the problems, each one moves to its field when clicked, and it takes focus. |
| Toasts, confirm | `toast(message, tone)`, `askConfirm`, `<FeedbackHost/>` (`lib/feedback.ts`) | Top-right toasts: success, error, warning, info, loading. Errors stay 9 s and can be dismissed. Duplicate messages are merged. Use the confirm dialog for destructive or irreversible actions, never a toast. |
| Refusal pop-up | `showBlocked`, `wasPresented` (`lib/feedback.ts`), raised by `request()` in `lib/api/client.ts`, shown by `<FeedbackHost/>` | When the server refuses a save or action for a reason the person must act on (a rule such as "settle the bill first", a missing permission, a clash, a record that is gone) and no field is to blame, one centred pop-up explains it, the same everywhere in the ERP. `FormErrorSummary`, `FinancialError` and `useSubmit`'s toast skip an error the pop-up already showed. Reads, look-ups (`/search`, `/preview`, `/calculate`), sign-in, the assistant, `APPROVAL_REQUIRED` and `PRICE_CHANGED` are left to their screens. |
| Page errors | `LoadState` / `TableState` / `app/error.tsx` | A failed load explains itself and offers Retry. |
| Guard | `scripts/check-error-handling.mjs` (CI) | Blocks new patterns that lose or leak errors (§7). |

The same envelope is read by super-admin, mobile and the shop, because `detail` mirrors `message`.

## 2. The error contract (backend → every client)

```json
{
  "success": false,
  "message": "Please correct 2 fields. Name is required. Selling price must be greater than zero.",
  "detail": "…same as message (older clients read this)…",
  "code": "VALIDATION_ERROR",
  "field_errors": { "name": ["Name is required."], "selling_price": ["Selling price must be greater than zero."] },
  "errors": null,
  "request_id": "9f1c2ab4…"
}
```

- `message` is always safe to show a person. `errors` carries extra structured data (the corrected cart of `PRICE_CHANGED`, or a flat list of validation items).
- Field keys are the request field names; nested ones are dotted (`lines.0.quantity`). `__all__` holds a form-level message.
- Codes are stable. Clients branch on `code`, never on the wording:

| Code | Status | Category (client) | Meaning |
|---|---|---|---|
| `VALIDATION_ERROR` | 422 | FIELD / FORM_VALIDATION | Input invalid; see `field_errors` |
| `INVALID_REFERENCE` | 422 | FIELD_VALIDATION | A selected record doesn't exist (anymore) |
| `BUSINESS_RULE` | 400 | BUSINESS_RULE | Valid input, but the operation breaks a rule |
| `UNAUTHENTICATED` | 401 | PERMISSION | Session gone (client refreshes or signs out) |
| `PERMISSION_DENIED` | 403 | PERMISSION | Not allowed |
| `NOT_FOUND` | 404 | NOT_FOUND | Gone, or not visible to this person |
| `CONFLICT` / `DUPLICATE` / `IN_USE` | 409 | CONFLICT | Clashes with existing data |
| `APPROVAL_REQUIRED` / `PRICE_CHANGED` | 409 | TRANSACTION_STATE | Needs approval / re-confirmation |
| `RATE_LIMITED` | 429 | BUSINESS_RULE | Too many attempts |
| `SERVER_ERROR` | 5xx | SERVER | Unexpected; message carries a reference |

Client-only categories: `NETWORK` (never reached the server) and `TRANSACTION_STATE` with `uncertain: true` (a save that
timed out or lost its connection may have been saved).

## 3. Writing messages

Every message answers **what happened, why (when known), which field or operation, and what to do next.**

| Instead of | Write |
|---|---|
| Invalid input / Validation failed | Quantity must be greater than zero. |
| Duplicate record | Another record in your business already uses this SKU. Enter a different SKU. |
| Not found | We couldn't find that record. It may have been removed, or you may not have access to it. |
| Forbidden | You don't have permission to do this. Ask your administrator if you need access. |
| Invalid status | This purchase is already received, so it can't be edited. Create a return instead. |
| Something went wrong | We couldn't complete your request because of a problem on our side. Please try again. (Reference: 9f1c2ab4) |

Rules:
- Ground every message in the real cause. Never invent a cause or a fix.
- Never expose exception text, SQL, stack traces, file paths, tokens, or another business's data. Name another record only if this person may see it.
- Use the business's own words (the manufacturing terminology, industry words). Don't use internal names (`tenant_id`, `PO status Closed`).
- A sentence ends with a full stop. Say "Select a supplier." for a choice and "Enter …" for typed input.

## 4. The submission lifecycle

**Idle → Validating → Submitting → (Processing) → Success | Failure**

```tsx
const save = useSubmit((data: CustomerInput) => api.create(data), {
  success: "Customer added.",                 // shown only after the server confirmed
  onSuccess: () => close(),
});
<form onSubmit={(e) => { e.preventDefault(); if (!checkLocally()) return; void save.submit(values); }}>
  <FormErrorSummary errors={localProblems} error={save.error} />
  <FieldErrors errors={save.fieldErrors}>
    <Field label="Name" required name="name" error={touched.name && !values.name && "Name is required."}><Input … /></Field>
  </FieldErrors>
  <FormActions busy={save.busy} … />
</form>
```

Existing forms that use React Query mutations get the same result: keep the thrown error (`useState<unknown>`), pass it to
`FormErrorSummary error=` and wrap the fields in `FieldErrors errors={fieldErrorsOf(error)}`, with `name=` on each `Field`
(see `components/inventory/ProductFormDrawer.tsx` and the customer form in `app/(erp)/customers/page.tsx`).

Never:
- submit an invalid form, or let a second press send it again (`busy` disables the action; `useSubmit` also ignores re-entry);
- show success before the server confirmed it;
- clear or close the form on failure;
- leave a spinner without an end (`finally` resets it; requests time out);
- retry a write automatically. Reads may retry (`isRetryableError`). A write with `uncertain: true` tells the person to check before trying again;
- fail silently: every `catch` shows something or rethrows.

## 5. Validation layers

1. **Input** (client, for speed): required, type, length, range, decimals (`MoneyField`), email and phone, dates, file type and size (`FileDropzone`). Mirror the server's limits; never be stricter than the server.
2. **Form** (client): dependent and conditional fields, date ranges, at least one line. Show field messages after the field is left or after the first submit, not while typing on a fresh form. Re-check a field when what it depends on changes.
3. **Business rules** (server): ownership by this business and branch, record state (an approved record isn't edited by an ordinary update), stock, permissions and features. Raise an `AppError` subclass with a clear message, plus `field_errors` when it is about one field.
4. **Backend validation is authoritative.** Pydantic schemas carry the constraints (`Field(gt=0, max_length=…)`). Services re-check relationships inside the tenant and branch. Never trust a client-sent tenant or branch id.
5. **Outcome**: the client maps the result by category (§2): field messages to fields, everything else to the summary or a toast, and `TRANSACTION_STATE` as a warning.

Where to show it:
- **Field problem**: under the field, and in the summary when there are several.
- **Action refused by a rule, a permission, a clash or a missing record**: the app-wide refusal pop-up, automatically (§1). Don't add another box for it; pass the error to `FormErrorSummary` / `FinancialError` as usual and they stay quiet.
- **Operation result with no form** (a row action): a toast (`useSubmit(..., { errorToast: true })`).
- **Page load failed**: `LoadState` with Retry.
- **Destructive action**: `askConfirm` / `ConfirmDialog` first.
- Don't show the same message in two places.

## 6. Backend rules for every endpoint

- Validate the body with a Pydantic schema that has real constraints. The global handler turns violations into field messages, so don't hand-format them.
- Enforce authorization, tenant and branch isolation in the dependency or service, as the rest of the module does.
- Check the expected conflicts before writing (duplicate code, state transitions) and raise `ConflictError` / `ValidationError(field_errors=…)` with words. The `IntegrityError` handler is the safety net, not the plan.
- Raise `AppError` subclasses, never `HTTPException`. Never put `str(exc)` of an unexpected exception in a response. Log it (`log.exception`); the 500 handler answers safely.
- Keep idempotency (`client_order_id`, checkout ids), transactions and audit records intact. A refused request changes nothing.

## 7. Enforcement

- **CI**: `node scripts/check-error-handling.mjs` runs with the UI checks and fails when a file adds any of these:
  `instanceof Error ? e.message` (drops the server's message), ad-hoc `(e as { detail?: string }).detail`, "Something went wrong",
  browser `alert/confirm/prompt`, `raise HTTPException`, `str(exc)` sent to the client.
  Existing occurrences are listed in `scripts/error-handling-baseline.json`. They may only go down. After migrating code, run `--update`.
- **Tests**: `backend/tests/test_error_contract.py` (envelope, codes, constraints, no leaks), `frontend/src/lib/api/errors.test.ts` (adapter, categories, uncertain writes, toasts), `scripts/error-handling.test.mjs` (the guard).
- **Reviews**: the pull-request checklist (`.github/pull_request_template.md`) repeats the definition of done.

## Definition of done

A form, endpoint or submission workflow is complete only when:

- [ ] required, format, range and date checks run on the client, and the server enforces the same rules (with a schema and business rules);
- [ ] an invalid submission is blocked, and each problem shows under its field (`Field error`/`name`) and in `FormErrorSummary` when there are several;
- [ ] server errors appear with their field, and permission, not-found, conflict, network and server failures each read correctly;
- [ ] the action shows progress, cannot be sent twice, and success appears only after the server confirmed it;
- [ ] everything typed survives a failure; a timed-out save tells the person to check before retrying;
- [ ] destructive actions ask first (`askConfirm`);
- [ ] tests cover the success path, a validation failure and a business-rule failure, and they have actually been run;
- [ ] `node scripts/check-error-handling.mjs`, lint, typecheck and the existing suites pass, and existing workflows are unchanged.

## Coverage (December 2026)

| Area | State |
|---|---|
| Backend envelope, codes, request ids, validation and constraint handlers | Done, everywhere (global) |
| ERP client adapter (standard and legacy), uncertain writes, generic words replaced | Done, everywhere (global) |
| Readable 422 messages in super-admin, mobile and shop | Done by the server (`detail` is now readable text) |
| Top-right toasts (warning, loading, dismiss, dedupe) | ERP |
| Field-level server errors | Product form, customer form, purchase order form. Other forms show the server's per-field sentence in their summary; wire `FieldErrors` when touching them |
| Handlers that dropped the server's message (`instanceof Error`) | 62 ERP files moved to `apiErrorMessage` |
| Screens' own `{ detail }` checks shown as a generic fallback (purchases, receiving, accounting) | Fixed in `apiErrorMessage` |
| Legacy patterns still listed | `scripts/error-handling-baseline.json` (72 occurrences, mostly super-admin and ERP helpers) |
