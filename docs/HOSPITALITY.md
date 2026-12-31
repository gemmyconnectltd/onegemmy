# Hospitality (restaurants, cafés, bars) — audit and plan

Status: Milestones 1–6 built (see Progress); a few items remain. Updated 2026-12-28.

## 1. What already exists (verified in the code)

| Capability | Existing implementation | Action |
|---|---|---|
| Industry and kinds | `tenants/onboarding.py` Hospitality kinds: `hospitality-restaurant` (Restaurant & café), `hospitality-bar`, `hospitality-hotel`; all use the `restaurant-cafe` category template (`inventory/data/category_templates.py`) | Extend: add Café and Bar & Restaurant, keep stored values |
| Default modules per industry and kind | `tenants/industry_modules.py` + `industry_rules.py` (Super Admin › Modules by industry, audited, preview/apply with business selection) | Reuse: add `hospitality` as a specialist module |
| Products, categories, variants | `inventory/models/product.py`, `category.py`, `variant.py` (attributes, own price) | Reuse as the menu: no second catalogue |
| Units, bottles and servings | `inventory/service/packaging.py`: stock in a base unit, packages convert to it with exact package prices (e.g. base ml, Bottle = 750, Tot = 50) | Reuse for bottle and serving sales |
| Recipes and consumption at sale | `manufacturing/service/at_sale.py`: a "made when sold" product consumes its approved recipe (BOM) from the sale's branch warehouse in the sale's own transaction, cost to COGS, reversed on void/return | Reuse; recipe screens need access without the full Manufacturing module |
| POS and sales | `sales/service/order.py`: Pending (open, SO-number) or Completed sale; completion deducts stock, snapshots cost, posts COGS and payments; split payments; credit sales; approval holds; insurance | Reuse: a settled table bill becomes an ordinary sale |
| Held sales | POS holds carts in the browser only (`pos/page.tsx holdSale`) | Not enough for shared tables/tabs: server-side open orders needed |
| Modifiers / add-ons | None | Implement |
| Tables, floor, dining areas | None | Implement |
| Kitchen / bar display, stations | None (only `refetchInterval` polling patterns, no websockets) | Implement with polling |
| Reservations | Only service appointments (`services/models/appointment.py`, staff + service based) | Implement table reservations |
| Stock locations, transfers | `inventory/models/warehouse.py` (per branch), `transfer.py` | Reuse for Main Store / Kitchen / Bar |
| Wastage | `inventory/models/packaging.py StockAdjustment` reasons: damaged, expired, lost, internal_use… | Extend reasons (spill, preparation waste) |
| Shifts and cash | `accounting/service/cash_tills.py` till sessions: float, expected cash, count, variance, handover | Reuse |
| Purchases, suppliers, receiving | `procurement` module | Reuse |
| Accounting | Sales posting, COGS, payment methods, 1210 raw materials for at-sale recipes | Reuse, no new postings planned |
| Reports | `reporting` module + exports | Extend with hospitality reports |

## 2. Event rules (proposed)

| Event | When |
|---|---|
| Table occupied | An open order (ticket) exists on it. Derived, never a stored flag |
| Table available | No open ticket and not marked cleaning/unavailable |
| Items go to kitchen/bar | "Send" on the ticket; each item routes to its product's station |
| Ingredients / drinks consumed | When the bill is settled and becomes a Completed sale (existing at-sale recipe and stock rules). Sending to the kitchen moves no stock |
| Bill payable | Ticket is billed (no more items unless reopened by a manager) |
| Payment successful | A Completed sales payment row exists (existing payments) |
| Accounting posted | By the existing sale completion, nothing new |
| Cancellation | Before settlement: no stock or money moved; an item already prepared may be recorded as wastage (stock adjustment). After settlement: existing void / return |

Split bills: each part settles as its own Completed sale, so payments, receipts, tax and stock stay in the existing services. Settlement is idempotent (a key per part) and the ticket row is locked while settling.

## 3. Milestones

1. Foundation: kinds Restaurant / Café / Bar / Bar & Restaurant, `hospitality` module and permissions, defaults per kind, stations, menu settings (station, food/drink, availability), modifiers.
2. Restaurant operations: areas and tables (floor view), open orders/tickets with item status, kitchen display, settle to sale (with splits).
3. Bar: tabs, serving sizes via packages, bar display.
4. Recipes in Hospitality (reusing BOM), costing and margin, wastage reasons.
5. Reservations, shifts tie-in, purchasing defaults.
6. Dashboard, reports, Super Admin defaults.

## 4. Progress

**Milestones 1–6 done (2026-12-28).**

Built:
- Backend module `app/modules/hospitality` (models, service, extras, routes), migration `b4d6f8a1c3e5` (ten `hospitality_*` tables incl. reservations, feature flag `hospitality`, `hospitality:*` permissions for Admin, Owner and Operations Manager).
- Floor (`/hospitality`): areas, table tiles with derived status, cleaning/unavailable hold, bar tabs, takeaway and counter orders.
- Order screen: menu with sizes, variants and choices (required/optional, priced, linked to stock), notes, send now or hold, serve ready items, move and merge tables, manager-approved cancel with reason.
- Kitchen & bar display: tickets per station, tap to advance, all ready, late flag, filters by kind and station.
- Payment: whole or split bill (by item and quantity), cash/mobile/card/bank. Each payment becomes one normal Completed sale through `create_order`, so stock, at-sale recipes, COGS, payments and accounting move once, at payment. Retries are idempotent (`request_key`).
- Setup: tables (bulk add), areas, stations with categories, choice groups, per-item station and availability.
- Industry: Hospitality kinds restaurant, café, bar, bar-restaurant, hotel, with category templates; the module is in the Hospitality industry defaults.
- Tests: `backend/tests/test_hospitality.py` (11). Browser-checked: setup → seat → send → kitchen → serve → split pay → table freed.

Milestones 3–6:
- Bar: tabs, serving sizes (packages) and the bar display (done with Milestone 2).
- Recipes & waste (`/hospitality/recipes`): each dish's recipe (reuses Manufacturing BOMs: saving makes and approves a new BOM, the old one is archived; made when sold), cost, margin and a "margin under 60%" filter. Waste goes through the stock adjustment service (same approval rule and journal); a made-to-order dish wastes its ingredients. New reasons: spilled or broken, preparation waste, sent back by a guest. Cancelling a sent item can record it as waste.
- Reservations (`/hospitality/reservations`): bookings by day (business time zone), waiting list, clash check per table, seat (opens the table's order), no-show, cancel; the floor shows a table's next booking within 3 hours.
- Purchasing: the dashboard lists recipe ingredients at or under their minimum with a link to Purchases.
- Shifts: the dashboard shows open tills (Cash & tills).
- Dashboard & reports (`/hospitality/reports`, managers only): live summary, bookings, low ingredients, tills; sales, average bill, covers, time at the table, turns, cancellations, waste, best sellers, by waiter, type and hour, kitchen pace.
- Defaults: "Start with a Kitchen and a Bar" on Setup creates stations by kind of business (bar, café, restaurant) and links categories.
- Core change: `core/sod.is_manufacturer` ignores made-when-sold recipes for Hospitality businesses, so saving a recipe does not switch a restaurant into manufacturer rules. Other industries unchanged.
- Tests: `backend/tests/test_hospitality_extras.py` (7).

Remaining:
- Discounts and service charge on table bills (the paid sale keeps the ordered prices and skips the discount engine).
- Printing kitchen tickets and the bill from the order screen (the receipt is on the sale page).
- Super Admin configuration of starter stations (defaults are in code per kind) and configuration versions.
- Booking reminders by SMS.

Known limits:
- Table status is live polling (5 s), not push.
- If the sale needs approval (e.g. a credit limit), the bill still closes; the sale shows as awaiting approval in Sales.
