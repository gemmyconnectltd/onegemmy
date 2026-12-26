# OneGemmy project instructions

Read AGENTS.md for engineering rules.

## Validation & error handling — Mandatory
Before building or changing any form, endpoint or save: read `docs/ERROR_HANDLING.md`, reuse its shared pieces (backend `AppError` + envelope; frontend `lib/api/errors.ts`, `useSubmit`, `Field name/error`, `FieldErrors`, `FormErrorSummary`, `toast`/`askConfirm`), meet its Definition of done, and run `node scripts/check-error-handling.mjs`.

## Pesaa Frontend Design System — Mandatory

Before creating or modifying UI in website/, frontend/ or super-admin/:
1. Read `docs/DESIGN_SYSTEM.md` from the repository root and inspect existing shared components.
2. Use approved tokens, Geist typography (the public website uses Comfortaa for headings, from the official brand pack), spacing, buttons, tables, forms, navigation and layout patterns. Brand assets come from the official Pesaa brand pack; in every app use its `BrandLogo`/`LogoMark` and the files in its `public/branding/`, never a redrawn or recoloured logo.
3. Reuse existing Button, table boundary/DataTable, Input, Select, domain Badge, Drawer/ConfirmDialog and layout components; do not create competing implementations.
4. Use the configured primary green (#16A34A) default, with existing tenant theme overrides. Preserve semantic colors and company branding.
5. Do not introduce competing action colors, new fonts, arbitrary typography or silent token changes.
   Every page uses the platform font (Geist; Geist Mono only for codes such as order numbers) inherited from the app shell: never set `font-family`, `font-[...]` or an inline `fontFamily` (charts included), and show figures in the shared stat style (`text-lg sm:text-xl font-extrabold tracking-tight`, as `StatCard`). The design check enforces the font rule.
6. Preserve business logic, APIs, routes, module order, tenant isolation, permissions and validation.
7. Run design-system checks/tests, relevant lint/type checks and production builds; verify responsive behavior and accessibility.

All Pesaa frontend changes must comply with the official design system. If a feature conflicts, explain the conflict and follow existing standards unless the user explicitly requests a global design change. For an authorized global change, update the central design system, documentation and tests before applying it across the application. Do not claim unreviewed pages are standardized.

Sidebar standard: white/light neutral background; one full-width solid green route-active row per sidebar, with white text/icons/indicator, square corners and no decorative border, gradient or shadow. Expanded parents yield the solid fill to the active child. Reuse `pesaa-nav-row` / `data-active`, preserve keyboard focus, and retain tenant color overrides.
