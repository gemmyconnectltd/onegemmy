import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "@playwright/test";

/** A throwaway local business (backend/tests/e2e/seed_selling_prices.py): Foil, Carton of 6 at 11,000; 11,500 in Kigali. */
function seed() {
  const backend = path.resolve(__dirname, "../../backend");
  const out = execFileSync(`${backend}/.venv/bin/python`, ["-m", "tests.e2e.seed_selling_prices"], { cwd: backend, encoding: "utf8" });
  const line = out.trim().split("\n").reverse().find((l) => l.startsWith('{"email"'));
  if (!line) throw new Error(`The seed printed no login:\n${out}`);
  return JSON.parse(line) as { email: string; password: string; main_id: string; kigali_id: string; product: string };
}

test("a Carton sells at Main's 11,000 and, after switching to Kigali and confirming, at Kigali's 11,500", async ({ page }) => {
  const shop = seed();
  await page.goto("/login");
  await page.getByPlaceholder("you@company.com").fill(shop.email);
  await page.getByPlaceholder("Enter your password").fill(shop.password);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));
  await page.evaluate((id) => localStorage.setItem("onegemmy_active_branch_id", id), shop.main_id);

  await page.goto("/pos");
  await page.getByText(shop.product).first().click();
  const sellBy = page.getByLabel("Sell by").first();
  await sellBy.selectOption((await sellBy.locator("option", { hasText: "Carton" }).getAttribute("value"))!);
  const cart = page.getByRole("complementary").or(page.locator("body"));
  await expect(cart.getByText("11,000").first()).toBeVisible();

  await page.getByLabel("Prices of").selectOption(shop.kigali_id);
  const dialog = page.getByRole("dialog").or(page.getByRole("alertdialog"));
  await expect(dialog.getByText(/11,000 → .*11,500/)).toBeVisible();
  await dialog.getByRole("button", { name: "Reprice the cart" }).click();
  await expect(page.getByText("Branch price").first()).toBeVisible();
  await expect(page.getByText("11,500").first()).toBeVisible();
});
