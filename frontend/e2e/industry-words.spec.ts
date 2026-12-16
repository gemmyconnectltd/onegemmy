import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

/** The same three manufacturing screens for water, bakery and furniture (backend/tests/e2e/seed_industry_screens.py): the words follow
 *  Manufacturing Settings > Industry, and no water word appears for another industry unless the user typed it. Screenshots go to
 *  E2E_SHOTS (default test-results/industry-words). */
const SHOTS = process.env.E2E_SHOTS ?? path.resolve(__dirname, "../test-results/industry-words");
const WATER_WORDS = /\b(bottles?|jerricans?|litres?|refills?)\b/i;

function seed(industry: string) {
  const backend = path.resolve(__dirname, "../../backend");
  const out = execFileSync(`${backend}/.venv/bin/python`, ["-m", "tests.e2e.seed_industry_screens", industry], { cwd: backend, encoding: "utf8" });
  const line = out.trim().split("\n").reverse().find((l) => l.startsWith('{"email"'));
  if (!line) throw new Error(`The seed printed no login:\n${out}`);
  return JSON.parse(line) as { email: string; password: string; main_id: string };
}

async function signIn(page: Page, shop: { email: string; password: string; main_id: string }) {
  await page.goto("/login");
  await page.getByPlaceholder("you@company.com").fill(shop.email);
  await page.getByPlaceholder("Enter your password").fill(shop.password);
  await page.getByRole("button", { name: /sign in|log in/i }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));
  await page.evaluate((id) => { localStorage.setItem("onegemmy_active_branch_id", id); localStorage.setItem("onegemmy_tour_seen", "1"); }, shop.main_id);
}

const EXPECT: Record<string, { recipes: string; details: string; components: string }> = {
  water: { recipes: "Recipes", details: "Bottle details", components: "What goes in" },
  bakery: { recipes: "Recipes", details: "Product details", components: "Ingredients" },
  furniture: { recipes: "Parts lists", details: "Product details", components: "Parts" },
};

for (const industry of Object.keys(EXPECT)) {
  test(`${industry}: recipes, product details and a new production order use the industry's words`, async ({ page }) => {
    const words = EXPECT[industry];
    await page.setViewportSize({ width: 1280, height: 860 });
    await signIn(page, seed(industry));
    const typed = industry === "water" ? null : WATER_WORDS;  // seeded names are the user's own words; none are water words here

    const settle = async () => { await page.waitForLoadState("networkidle"); await page.waitForTimeout(700); };  // data loaded, windows done fading in
    await page.goto("/manufacturing/bom");
    await expect(page.getByRole("heading", { level: 1, name: words.recipes })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: words.components })).toBeVisible();
    await settle();
    await page.screenshot({ path: `${SHOTS}/${industry}-1-recipes.png`, fullPage: true });
    if (typed) expect(await page.locator("main").innerText()).not.toMatch(typed);

    await page.goto("/manufacturing/sku-profiles");
    await expect(page.getByRole("heading", { level: 1, name: words.details })).toBeVisible();
    await page.getByRole("button", { name: new RegExp(`^New ${words.details}$`, "i") }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await settle();
    await page.screenshot({ path: `${SHOTS}/${industry}-2-product-details.png` });
    if (typed) expect(await page.getByRole("dialog").innerText()).not.toMatch(typed);
    await page.keyboard.press("Escape");

    await page.goto("/manufacturing/work-orders");
    await settle();
    await page.getByRole("button", { name: "New production order" }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await settle();
    await page.screenshot({ path: `${SHOTS}/${industry}-3-new-production-order.png` });
    if (typed) expect(await page.locator("body").innerText()).not.toMatch(typed);
  });
}
