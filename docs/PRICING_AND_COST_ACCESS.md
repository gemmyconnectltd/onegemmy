# Branch selling prices and cost price access

Deployment note for two separate controls: selling prices per branch, and who can see or enter purchase (cost) prices.

## Deploying

Run `./deploy.sh backend` first. It applies two database migrations:

- `e7a3c5b9d2f1` adds `cost_prices:read`.
- `f1b6d8e4a2c7` adds `cost_prices:update`. It also grants both permissions to the built-in Admin, Owner/CEO and Operations Manager roles, and removes "See cost prices" from General Manager.

Then run `./deploy.sh app` and `./deploy.sh admin`. No product, price or sale data is changed.

Rollback: `alembic downgrade d4f8b2a6c1e3` removes both permissions. Costs are then visible only to owners and administrators until the code is rolled back too.

## Branch selling prices

Selling prices per branch are switched on for each business in one of two ways:

- Super Admin: Business → Sales & pricing.
- The owner, in Business Settings → Sales & pricing, when Pesaa allows it.

| Requirement | Where it is |
| --- | --- |
| One price per product and branch | `inventory_product_branch_settings`: one row per tenant, product and branch (unique constraint). A product with no row sells at its default price. |
| Changing one branch leaves the others alone | Each row is updated on its own. Changing the default price moves only the branches with no price of their own. |
| The till uses the active branch's price | Product search, scan and sale pricing read the price of the branch the request acts on. A user tied to a branch can't switch branch by sending a header. |
| Only authorised users set prices, in their own branches | Needs `branch_prices:manage` ("Manage branch prices"). Someone limited to some branches can change only those. |
| One view across all branches | Inventory → Branch prices: products down the side, branches across the top. |
| Audit of every change | Each change records the product, branch, old price, new price, the user and the time. It is listed in the product's History and in Activity. |
| Past sales keep their price | A sale line stores the price charged at the time; later price changes don't touch it. |

Not built: scheduled prices (`effective_from` / `effective_to`). A branch price applies from the moment it is saved.

## Cost prices

| Permission | Label in Roles & Permissions (under Inventory) | Allows |
| --- | --- | --- |
| `cost_prices:read` | See cost prices | Seeing product, variant and batch costs, stock value at cost, margins, the stock valuation file and cost columns in history files. |
| `cost_prices:update` | Change cost prices | Entering or changing a purchase price: product, variant, import, batch, and a service's internal cost. |

**Who has them by default**

- The business owner and administrators always have both permissions.
- The built-in Admin, Owner/CEO and Operations Manager roles have both permissions.
- Every other role (Branch Manager, Cashier, sales staff, General Manager, and all new or custom roles) has neither until an owner grants it.

**How the server enforces it**

- The decision is made once per request, from the signed-in user.
- For anyone without "See cost prices", cost fields are sent as null in every response from the inventory, sales, reports and services APIs. This covers lists, details, search and dashboards.
- The stock valuation file is refused for them, and each refusal is recorded in Activity as `cost_prices.view_refused`.
- From anyone without "Change cost prices", a cost of zero or empty is ignored: an edit keeps the existing cost, and a new item starts at zero. Any real figure refuses the whole request, and the attempt is recorded as `cost_prices.change_refused`.
- Every cost change that is accepted is recorded with the old value, the new value, the user and the time (`product.price` in the product's History).
- The screens hide cost columns, fields and margins to match. They are a convenience only; the server is what protects the data.

**Not covered**

- Purchasing and accounting still show what purchases cost. A purchase order or goods receipt holds its own price, and these screens are protected by their own permissions (purchase orders, goods receipt, accounts payable). Don't give those permissions to roles that must not see what purchases cost.
- Repairs are unchanged: a repair's estimated and final cost are what the customer pays.

## Granting the permissions

- **Owner:** Business Settings → Roles & Permissions → choose the role → Inventory → tick "See cost prices" and/or "Change cost prices".
- **Pesaa Super Admin:** Super Admin → Businesses → open the business → Users → Roles → edit the role and tick the same permissions.

  To check what a person has, open Users → Team access.
