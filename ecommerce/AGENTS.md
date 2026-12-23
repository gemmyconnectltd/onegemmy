<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->

## Shared UI contract

Before editing UI, read `../docs/DESIGN_SYSTEM.md` and the root `../AGENTS.md`. The storefront follows the same design-system rules: Geist only, shared tokens (`src/design-system/` is a generated copy, never edit it), the shared `Button`, and logos only through `BrandLogo`/`LogoMark`. Run `npm run design:check`, lint, typecheck and build.
