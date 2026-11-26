import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

test.setTimeout(180000);
const inventory = (page: any) => page.frameLocator('iframe[title="Inventory and policy comparison"]');

test.beforeEach(async ({ page }) => {
  await page.route(/googletagmanager|fonts\.googleapis|fonts\.gstatic/, route => route.abort());
});

test("production API exposes Inventory and the canonical page keeps a persistent theme", async ({ page, request }) => {
  const health = await request.get("/api/inventory/health", { timeout: 90000 });
  expect(health.ok()).toBe(true);
  expect((await health.json()).features).toEqual(["hql", "meta_hql", "multi_seed", "ci95"]);
  await page.goto("/LogiHub.html#inventory");
  await expect(inventory(page).getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled({ timeout: 60000 });
  await page.getByRole("button", { name: "Switch to dark mode", exact: true }).click();
  await expect(inventory(page).locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.getByRole("button", { name: "Switch to light mode", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Switch to light mode", exact: true }).click();
  await expect(inventory(page).locator("html")).toHaveAttribute("data-theme", "light");
  await page.screenshot({ path: resolve("../../output/ui/production-light.png"), fullPage: true });
});

test("production HQL and Meta-HQL complete through the public page without localhost", async ({ page, request }) => {
  const errors: string[] = [], urls: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", r => urls.push(r.url()));
  await page.goto("/LogiHub.html#inventory");
  const frame = inventory(page);
  await expect(frame.getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled({ timeout: 60000 });
  await frame.getByLabel("Network scenario").selectOption("S1");
  await frame.getByLabel("Warehouse", { exact: true }).selectOption("GG_METRO");
  await frame.getByLabel("SKU", { exact: true }).selectOption("DEMO_ELECTRONICS");
  await frame.getByLabel("Cycles", { exact: true }).fill("4");
  for (const policy of ["hql", "meta_hql"]) {
    await frame.getByLabel("Learning policy").selectOption(policy);
    const created = page.waitForResponse(r => r.url().endsWith("/api/inventory/runs") && r.request().method() === "POST");
    await frame.getByRole("button", { name: "Run simulation", exact: true }).click();
    const response = await created;
    expect(response.status()).toBe(202);
    const id = (await response.json()).data.id;
    await expect(frame.getByRole("img", { name: "Inventory over time", exact: true })).toBeVisible({ timeout: 90000 });
    const run = (await (await request.get(`/api/inventory/runs/${id}`)).json()).data;
    expect(run.status).toBe("completed");
    expect(run.context.config.mode).toBe(policy === "hql" ? "episodic" : "continuous");
    expect(run.result.series).toHaveLength(20);
  }
  expect(urls.some(url => /localhost|127\.0\.0\.1/.test(url))).toBe(false);
  expect(errors).toEqual([]);
});

test("production comparison runs three paired seeds and displays SD and 95% CI separately by mode", async ({ page, request }) => {
  await page.goto("/LogiHub.html#inventory");
  const frame = inventory(page);
  await expect(frame.getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled({ timeout: 60000 });
  await frame.getByRole("tab", { name: "Compare policies", exact: true }).click();
  await frame.getByLabel("Network scenario").selectOption("S1");
  await frame.getByLabel("Warehouse", { exact: true }).selectOption("GG_METRO");
  await frame.getByLabel("SKU", { exact: true }).selectOption("DEMO_ELECTRONICS");
  await frame.getByLabel("Cycles", { exact: true }).fill("4");
  await frame.getByLabel("Training cycles", { exact: true }).fill("3");
  await frame.getByLabel("Evaluation seeds", { exact: true }).fill("71, 72, 73");
  const created = page.waitForResponse(r => r.url().endsWith("/api/inventory/comparisons") && r.request().method() === "POST");
  await frame.getByRole("button", { name: "Run comparison", exact: true }).click();
  const response = await created;
  expect(response.status()).toBe(202);
  const id = (await response.json()).data.id;
  for (const mode of ["Episodic", "Continuous"]) {
    const table = frame.getByRole("table", { name: `${mode} policy metrics`, exact: true });
    await expect(table).toBeVisible({ timeout: 90000 });
    await expect(table.getByRole("row")).toHaveCount(5);
    await expect(frame.getByRole("img", { name: `${mode} cost comparison over time`, exact: true })).toBeVisible();
  }
  const job = (await (await request.get(`/api/inventory/comparisons/${id}`)).json()).data;
  expect(job.status).toBe("completed");
  expect(job.result.runs).toHaveLength(24);
  for (const seed of [71, 72, 73]) expect(new Set(job.result.runs.filter((r: any) => r.seed === seed).map((r: any) => r.demand_fingerprint)).size).toBe(1);
  expect(job.result.summary.every((r: any) => r.seed_count === 3 && Number.isFinite(r.sd_total_cost)
    && Number.isFinite(r.ci95_total_cost_lower) && Number.isFinite(r.ci95_total_cost_upper))).toBe(true);
  await expect(frame.locator("path[data-ci-band]")).toHaveCount(8);
  await page.getByRole("button", { name: "Switch to dark mode", exact: true }).click();
  await expect(frame.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve("../../output/ui/production-comparison-dark.png"), fullPage: true });
});
