# Pesaa Shop (ecommerce)

The public online shop of a Pesaa business: customers browse its products, add them to a cart and place an order. The order arrives in
the business's Sales as a **Pending sales order** (no payment, no stock moved), and the business completes it there as usual.

- Next.js 16 app on port **3004** (`npm run dev`). It uses the shared Pesaa design system (`src/design-system/` is a generated copy).
- Backend: `backend/app/modules/shop` (public endpoints under `/api/v1/public/shop/{slug}`).
- A shop is open only when Pesaa switches it on: Super Admin › business › **Online shop**. The business must be active.

## Finding the shop

| Address | Shop |
| --- | --- |
| `fly.shop.pesaa.io` | `fly`, at the site root (production) |
| `fly.localhost:3004` | `fly`, at the site root (development) |
| `localhost:3004/fly` | `fly`, by path (development, or any other host) |

`fly` is the business's URL name (its slug; old slugs still work). `src/proxy.ts` maps the host to the shop. To add custom domains
later, map them to a slug there.

## What the shop does

- **Home**: banner, categories, featured products, best sellers (last 90 days), new arrivals, contact and policies in the footer.
- **Catalogue** (`/products`): grid or list, category, search by name, SKU or barcode, price range, in stock only, sorting,
  pagination. Active, saleable products (finished goods, services) shown online and not hidden in the main branch, priced by the
  same price rule as every sale, with the main branch's stock less what open shop orders already hold.
- **Product pages**: images, SKU, barcode, variants, packages, stock, quantity, related products.
- **Cart** kept in the browser, checked against the live catalogue, with recommendations.
- **Checkout** in steps: details, delivery or pickup, address (saved addresses when signed in), review priced by the server
  (subtotal, VAT, delivery fee, total). The server re-prices every line, checks stock and ownership and refuses changed prices
  (409). The same checkout sent twice returns the same order. No payment is taken.
- **Accounts** (optional; guests can check out): register, sign in with a password or a one-time code sent on Pesaa's WhatsApp
  line (shown on screen in a local environment), profile, password, saved addresses, order history. An account belongs to one shop.
- **Order tracking**: `/orders/<id>?t=<token>`, opened only with its signed token. Status, payment, delivery or pickup, and a
  timeline built only from what really happened in Pesaa (placed, confirmed, dispatched, delivered or collected).

## Set up by the business

ERP › Business Settings › **Online shop** (shown once Pesaa switches the shop on): open or close the shop, description, banner,
contact, delivery (fee collected on delivery, not part of the sale) and pickup branch, policies, and which products show online
or are featured. Set `NEXT_PUBLIC_SHOP_URL` in the ERP (e.g. `https://{slug}.shop.pesaa.io`) for the shop link shown there.

## Not yet

Online payments, a delivery-fee line inside the sale (needs an approved sales/accounting change), the business's brand colour,
sale options (Refill / Exchange), custom domains.
