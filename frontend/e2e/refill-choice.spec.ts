import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "@playwright/test";

/** Refill or new container at the till (backend/tests/e2e/seed_refill.py): a water business whose 20 L jerrican is linked to a
 *  20 L refill. Tapping the jerrican asks which; each choice adds its own product at its own price. Screenshots go to E2E_SHOTS. */
const SHOTS = process.env.E2E_SHOTS ?? path.resolve(__dirname, "../test-results/refill-choice");

function seed() {
  const backend = path.resolve(__dirname, "../../backend");
  const out = execFileSync(`${backend}/.venv/bin/python`, ["-m", "tests.e2e.seed_refill"], { cwd: backend, encoding: "utf8" });
  const line = out.trim().split("\n").reverse().find((l) => l.startsWith('{"email"'));
  if (!line) throw new Error(`The seed printed no login:\n${out}`);
  return JSON.parse(line) as { email: string; password: string; main_id: string };
}

test("the till asks refill or new jerrican, and each adds its own product and price", async ({ page }) => {
  const shop = seed();
  await page.setViewportSize({ width: 1280, height: 860 });
  await page.goto("/login");
  await page.getByPlaceholder("you@company.com").fill(shop.email);
  await page.getByPlaceholder("Enter your password").fill(shop.password);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));
  await page.evaluate((id) => { localStorage.setItem("onegemmy_active_branch_id", id); localStorage.setItem("onegemmy_tour_seen", "1"); }, shop.main_id);
  const settle = async () => { await page.waitForLoadState("networkidle"); await page.waitForTimeout(700); };

  // Product details: the jerrican shows its refill.
  await page.goto("/manufacturing/sku-profiles");
  await settle();
  await page.getByRole("row", { name: /Water 20 L jerrican/ }).getByRole("button", { name: "Edit" }).click();
  const details = page.getByRole("dialog");
  await expect(details.getByText("Also sold as a refill")).toBeVisible();
  const chosen = await details.locator("select").evaluateAll((all) => all.map((s) => (s as HTMLSelectElement).selectedOptions[0]?.text));
  expect(chosen).toContain("Water 20 L refill");
  await settle();
  await page.screenshot({ path: `${SHOTS}/1-product-details.png` });
  await page.keyboard.press("Escape");

  // The till: one tile for the jerrican, the refill tile hidden while the jerrican is in stock.
  await page.goto("/pos");
  await settle();
  await expect(page.getByRole("button", { name: /Water 20 L jerrican/ }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /Water 20 L refill/ })).toHaveCount(0);
  await page.screenshot({ path: `${SHOTS}/2-pos-grid.png` });

  await page.getByRole("button", { name: /Water 20 L jerrican/ }).first().click();
  const choice = page.getByRole("dialog");
  await expect(choice.getByText("Did the customer bring their own container?")).toBeVisible();
  const refill = choice.getByRole("button", { name: /Refill/ });
  await expect(refill).toContainText("800");
  await expect(choice.getByRole("button", { name: /New jerrican/ })).toContainText("3,000");
  await settle();
  await page.screenshot({ path: `${SHOTS}/3-choice.png` });

  await refill.click();
  await expect(choice).toBeHidden();
  await page.getByRole("button", { name: /Water 20 L jerrican/ }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: /New jerrican/ }).click();
  await settle();
  const sale = page.locator("body");
  await expect(sale.getByText("Water 20 L refill").first()).toBeVisible();
  await expect(sale.getByText("3,800").first()).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/4-cart.png` });
});
