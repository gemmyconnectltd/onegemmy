<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->

## Shared UI contract

Before editing UI, read `../docs/DESIGN_SYSTEM.md` and the root `../AGENTS.md`. This app follows the same mandatory design-system rules, preserves existing shared components and uses the centralized tokens. Run `npm run design:check` and relevant validation.

## Marketing Hub and Traffic (Super Admin)

- **Marketing** is one sidebar entry with eight pages (`MARKETING_NAV`): Overview, Audience, Campaigns, Newsletters, Automations, Templates, Analytics, Settings. **Traffic** is one entry with Website and ERP sections (`TRAFFIC_NAV`, route group `(traffic)`). Add pages to those lists, never as new top-level items.
- Backend lives in `backend/app/modules/marketing/` (and `traffic/`). It is platform marketing only — keep it separate from the tenant ERP `crm` module.
- **One send engine.** Campaigns, newsletter issues and automations all queue `marketing_sends` and are delivered by `engine.py` through `app.core.email.send_email_message`. Never add a second sending path, and never send from a route.
- **Eligibility is enforced in one place** (`contacts.eligibility`) and re-checked at send time: suppressed (unsubscribed, bounced, complained, invalid), test domains (`@prodcopy.test`, `.test`, `example.*`) and — per the consent mode in Settings — contacts without recorded consent are never emailed. Newsletters need an explicit subscription. Consent is recorded, never assumed.
- Outside production, live sends only reach `MARKETING_TEST_RECIPIENTS` (safe mode). Keep it that way; local data must never email real businesses.
- A message is "sent" only when the mail server accepted it. Don't report "delivered", and label opens as approximate. Never fabricate marketing or traffic data; seed scripts (`scripts/seed_*.py`) are local-only and refuse to run elsewhere.
- Reuse `Section`, `StatCard`, `usePeriod`/`PeriodSelect`, `EmailBuilder` and the shared UI components; keep PESAA tokens. Email HTML comes only from `render.py` (escapes content, allow-listed blocks and links).
- Every marketing mutation is audited (`record_audit`) and every route sits behind the superadmin guard. Test changed workflows (`backend/tests/test_marketing_hub.py`).

## Website (public site CMS)

- **Website** has its own sidebar group with one entry, "Website content" (`WEBSITE_NAV` is its second sidebar): Overview, Pages (with the page editor), Navigation, Media library, Global content, Publishing history. Add pages to that list, never as new top-level items.
- Backend: `backend/app/modules/website/` (`/admin/website/*`, platform admins only, every change audited as `website.*`). The public site reads only published versions (`/public/website/*`); drafts are seen only through the signed one-hour preview link.
- Section forms are built from the API's JSON schemas (`/admin/website/section-types`, `SchemaForm`). Add a section type in the backend schema and the website renderer (`website/src/components/cms/CmsSections.tsx`); the editor picks it up. No HTML: rich text is blocks with `**bold**`, `*italic*` and `[label](link)`.
- Publishing keeps every version; restoring publishes an old version again as a new one. Built-in (system) pages keep their address and can't be unpublished or archived; until published here, the website shows their built-in version.
- Forms and pickers open as large centred windows (`Drawer side="center"`). Previews (a new tab, or the live preview beside the editor) load `NEXT_PUBLIC_WEBSITE_URL/preview?token=…`, so the website must allow being framed by Super Admin.

## Validation & error handling

Follow `../docs/ERROR_HANDLING.md` for every form, save and error message (shared adapter, field errors, error summary, toasts, one submission at a time). Run `node ../scripts/check-error-handling.mjs`.
