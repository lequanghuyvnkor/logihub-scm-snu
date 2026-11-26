import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const screenshots = resolve(process.cwd(), "../../output/ui");
test.beforeAll(() => { mkdirSync(screenshots, { recursive: true }); });

async function openComparison(page: Page) {
  await page.goto("/workbench");
  await page.getByRole("button", { name: "Inventory", exact: true }).click();
  await page.getByRole("tab", { name: "Compare policies", exact: true }).click();
  await expect(page.getByLabel("Network scenario").locator('option[value^="S"]')).toHaveCount(9);
}

test("paired comparison separates modes, matches API metrics, exports CSV, and restores settings", async ({ page, request }) => {
  test.setTimeout(60000);
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await openComparison(page);
  await page.getByLabel("Network scenario").selectOption("S1");
  await page.getByLabel("Warehouse", { exact: true }).selectOption("GG_METRO");
  await page.getByLabel("SKU", { exact: true }).selectOption("DEMO_FMCG");
  await page.getByLabel("Cycles", { exact: true }).fill("30");
  await page.getByLabel("Evaluation seeds", { exact: true }).fill("17, 18, 19");
  await page.getByLabel("Training cycles", { exact: true }).fill("4");
  await page.getByLabel("Training seed", { exact: true }).fill("1234");
  const createdResponse = page.waitForResponse(response => response.url().endsWith("/api/inventory/comparisons") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Run comparison", exact: true }).click();
  const response = await createdResponse;
  expect(response.status()).toBe(202);
  const id = (await response.json()).data.id;
  for (const [mode, learner] of [["Episodic", "HQL"], ["Continuous", "Meta-HQL"]]) {
    const table = page.getByRole("table", { name: `${mode} policy metrics`, exact: true });
    await expect(table).toBeVisible({ timeout: 30000 });
    await expect(table.getByRole("row")).toHaveCount(5);
    await expect(table.getByText(learner, { exact: true })).toBeVisible();
    await expect(table.getByText(learner === "HQL" ? "Meta-HQL" : "HQL", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("img", { name: `${mode} cost comparison over time`, exact: true })).toBeVisible();
  }
  const job = (await (await request.get(`http://127.0.0.1:8000/api/inventory/comparisons/${id}`)).json()).data;
  expect(job.status).toBe("completed");
  expect(job.result.runs).toHaveLength(24);
  for (const seed of [17, 18, 19]) {
    const paired = job.result.runs.filter((row: any) => row.seed === seed);
    expect(paired).toHaveLength(8);
    expect(new Set(paired.map((row: any) => row.demand_fingerprint)).size).toBe(1);
  }
  expect(job.result.runs.every((row: any) => [17, 18, 19].includes(row.seed) && row.periods === 150)).toBe(true);
  for (const mode of ["episodic", "continuous"]) {
    const learner = mode === "episodic" ? "HQL" : "Meta-HQL";
    const summary = job.result.summary.find((row: any) => row.mode === mode && row.policy.startsWith(mode === "episodic" ? "hql_" : "meta_hql_"));
    const money = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
    const table = page.getByRole("table", { name: `${mode === "episodic" ? "Episodic" : "Continuous"} policy metrics` });
    const row = table.getByRole("row").filter({ hasText: learner });
    await expect(row).toContainText(money(summary.mean_total_cost));
    await expect(row).toContainText(money(summary.sd_total_cost));
    await expect(row).toContainText(`[${money(summary.ci95_total_cost_lower)}, ${money(summary.ci95_total_cost_upper)}]`);
  }
  await expect(page.locator("path[data-ci-band]")).toHaveCount(8);
  await page.getByLabel("Show 95% CI", { exact: true }).uncheck();
  await expect(page.locator("path[data-ci-band]")).toHaveCount(0);
  await page.getByLabel("Show 95% CI", { exact: true }).check();
  await expect(page.locator("path[data-ci-band]")).toHaveCount(8);
  await page.getByText("Evaluation seeds: 17, 18, 19", { exact: true }).click();
  await expect(page.getByText(`Seed 17 · Demand ID: ${job.result.test_data[0].demand_fingerprint.slice(0, 16)}`, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Average / day", exact: true }).click();
  await expect(page.getByText("Mean cumulative cost divided by elapsed days", { exact: true })).toHaveCount(2);
  await page.getByRole("button", { name: "Cumulative", exact: true }).click();
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export comparison CSV", exact: true }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe(`inventory-comparison-${id}.csv`);
  const csv = readFileSync((await download.path())!, "utf-8").trim().split(/\r?\n/);
  expect(csv).toHaveLength(9);
  expect(csv[0]).toContain("ci95_total_cost_lower");
  expect(csv[0]).toContain("ci95_total_cost_upper");
  const seedColumn = csv[0].split(",").indexOf("evaluation_seeds");
  expect(seedColumn).toBeGreaterThanOrEqual(0);
  expect(csv.slice(1).every(line => line.split(",")[seedColumn] === "17|18|19")).toBe(true);
  expect(csv.filter(line => line.startsWith("episodic,"))).toHaveLength(4);
  expect(csv.filter(line => line.startsWith("continuous,"))).toHaveLength(4);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve(screenshots, "inventory-comparison.png"), fullPage: true, animations: "disabled" });
  await page.reload();
  await page.getByRole("button", { name: "Inventory", exact: true }).click();
  await page.getByRole("tab", { name: "Compare policies", exact: true }).click();
  await page.getByRole("button", { name: /S1 · 3 hubs · GG_METRO/ }).first().click();
  await expect(page.getByRole("table", { name: "Continuous policy metrics", exact: true })).toBeVisible();
  await expect(page.getByLabel("Evaluation seeds", { exact: true })).toHaveValue("17, 18, 19");
  await expect(page.getByLabel("Training seed", { exact: true })).toHaveValue("1234");
  await expect(page.getByLabel("Training cycles", { exact: true })).toHaveValue("4");
  expect(errors).toEqual([]);
});

test("comparison results fit mobile and metric tables scroll within their panels", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openComparison(page);
  await page.getByLabel("Cycles", { exact: true }).fill("5");
  await page.getByLabel("Training cycles", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Run comparison", exact: true }).click();
  await expect(page.getByRole("img", { name: "Continuous cost comparison over time", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 2)).toBe(true);
  expect(await page.getByRole("table", { name: "Episodic policy metrics" }).evaluate(table => {
    const panel = table.parentElement!;
    return panel.scrollWidth > panel.clientWidth && getComputedStyle(panel).overflowX === "auto";
  })).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve(screenshots, "inventory-comparison-mobile.png"), fullPage: true, animations: "disabled" });
});

test("training and evaluation cannot reuse the same seed", async ({ page }) => {
  await openComparison(page);
  await page.getByLabel("Evaluation seeds", { exact: true }).fill("17, 18, 19");
  await page.getByLabel("Training seed", { exact: true }).fill("18");
  await expect(page.getByRole("button", { name: "Run comparison", exact: true })).toBeDisabled();
  await expect(page.getByText("Training seed must differ from every evaluation seed.")).toBeVisible();
  await page.getByLabel("Training seed", { exact: true }).fill("20");
  await expect(page.getByRole("button", { name: "Run comparison", exact: true })).toBeEnabled();
});

test("invalid seed lists and excessive combined cycles are rejected before submission", async ({ page }) => {
  await openComparison(page);
  for (const value of ["", "17, 17", "-1, 2", "1.5, 2", "2147483648", Array.from({ length: 21 }, (_, i) => i).join(",")]) {
    await page.getByLabel("Evaluation seeds", { exact: true }).fill(value);
    await expect(page.getByLabel("Evaluation seeds", { exact: true })).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByRole("button", { name: "Run comparison", exact: true })).toBeDisabled();
  }
  await page.getByLabel("Evaluation seeds", { exact: true }).fill("0, 1, 2, 3, 4, 5");
  await page.getByLabel("Cycles", { exact: true }).fill("1000");
  await expect(page.getByRole("button", { name: "Run comparison", exact: true })).toBeDisabled();
  await page.getByLabel("Cycles", { exact: true }).fill("50");
  await expect(page.getByRole("button", { name: "Run comparison", exact: true })).toBeEnabled();
});

test("legacy single-seed history restores without invented uncertainty", async ({ page, request }) => {
  const response = await request.post("http://127.0.0.1:8000/api/inventory/comparisons", { data: {
    network_id: "S1", hub_id: "GG_METRO", sku_id: "DEMO_FMCG", seed: 23,
    cycles: 3, action_count: 5, training_cycles: 2, training_seed: 1000003,
  } });
  expect(response.status()).toBe(202);
  const id = (await response.json()).data.id;
  let legacy: any;
  await expect.poll(async () => {
    legacy = (await (await request.get(`http://127.0.0.1:8000/api/inventory/comparisons/${id}`)).json()).data;
    return legacy.status;
  }).toBe("completed");
  delete legacy.request.seeds;
  delete legacy.result.statistics;
  for (const row of legacy.result.summary) {
    row.sd_total_cost = 0; // Version 1.0 recorded zero SD for a single observation.
    for (const key of Object.keys(row)) if (key.startsWith("ci95_")) delete row[key];
  }
  for (const row of legacy.result.curves) for (const key of Object.keys(row)) if (key.startsWith("ci95_")) delete row[key];
  await page.route(`**/api/inventory/comparisons/${id}`, route => route.fulfill({ json: { status: "success", data: legacy } }));
  await openComparison(page);
  await page.getByRole("button", { name: /S1 · 3 hubs · GG_METRO/ }).first().click();
  await expect(page.getByRole("table", { name: "Continuous policy metrics", exact: true })).toBeVisible();
  await expect(page.getByLabel("Evaluation seeds", { exact: true })).toHaveValue("23");
  await expect(page.getByLabel("Show 95% CI", { exact: true })).toBeDisabled();
  await expect(page.getByText("Need 2+ seeds", { exact: true })).toHaveCount(8);
  await expect(page.getByText("—", { exact: true })).toHaveCount(8);
  await expect(page.locator("path[data-ci-band]")).toHaveCount(0);
  await expect(page.locator("svg path[d*='NaN'], svg path[d*='Infinity']")).toHaveCount(0);
});
