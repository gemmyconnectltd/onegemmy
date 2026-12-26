## What changed

## Checklist

Validation & error handling ([docs/ERROR_HANDLING.md](../docs/ERROR_HANDLING.md)). Tick what applies, or say why not:

- [ ] The server validates the input (schema constraints plus business rules, scoped to the tenant and branch). The client mirrors it for speed.
- [ ] An invalid submission is blocked; problems show under their fields and in `FormErrorSummary`.
- [ ] Server errors are read through `lib/api/errors.ts`; field errors reach their fields (`FieldErrors` / `Field name=`).
- [ ] The save shows progress, can't be sent twice, and success shows only after the server confirms it.
- [ ] Typed input survives a failure. Nothing auto-retries a write.
- [ ] Messages say what happened and what to do next. No exception text, SQL or other businesses' data reaches the client.
- [ ] Destructive actions ask first (`askConfirm`).
- [ ] Tests (success, validation failure, business-rule failure) were run: paste the commands.
- [ ] `node scripts/check-error-handling.mjs`, lint, typecheck and existing suites pass.

Design system ([docs/DESIGN_SYSTEM.md](../docs/DESIGN_SYSTEM.md)):

- [ ] `npm run design:check` passes; shared components reused.
