import { expect, test, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import { basename, resolve } from "node:path";

const screenshots = resolve(process.cwd(), "../../output/ui");
const inventoryFrame = (page: Page) => page.frameLocator('iframe[title="Inventory and policy comparison"]');
test.beforeAll(() => mkdirSync(screenshots, { recursive: true }));
test.beforeEach(async ({ page }) => {
  // Core UI, map and learning modules must work without third-party runtime requests.
  await page.route(/googletagmanager|fonts\.googleapis|fonts\.gstatic|unpkg|cartocdn|tile\.openstreetmap/, route => route.abort());
});

async function openInventory(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Inventory", exact: true }).click();
  const frame = inventoryFrame(page);
  await expect(frame.getByLabel("Network scenario").locator('option[value^="S"]')).toHaveCount(9);
  return frame;
}

test("pinned deployed pages, styles and vendored runtimes retain their verified source", async () => {
  const manifest = JSON.parse(readFileSync("deployed-ui-manifest.json", "utf8"));
  const integrated = new Set(["LogiHub.html", "api-bridge.js", "app-v2.jsx", "shell-v2.jsx", "pages-engine.jsx", "pages-v2-decision.jsx", "vercel.json"]);
  for (const file of manifest.files) {
    if (integrated.has(basename(file.path))) continue;
    const bytes = Buffer.from(readFileSync(resolve("../..", file.path), "utf8").replace(/\r\n/g, "\n"));
    const sha = createHash("sha1").update(`blob ${bytes.length}\0`).update(bytes).digest("hex");
    expect(sha, file.path).toBe(file.git_blob_sha);
  }
  const runtimes = JSON.parse(readFileSync("public/vendor/runtime-manifest.json", "utf8"));
  for (const runtime of runtimes) {
    const integrity = "sha384-" + createHash("sha384").update(readFileSync(`public/vendor/${runtime.name}`)).digest("base64");
    expect(integrity).toBe(runtime.integrity);
  }
});

test("canonical entry retains the original ten-step flow and saves existing company setup", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/");
  await expect(page).toHaveURL(/\/LogiHub\.html$/);
  await expect(page.getByRole("link", { name: "Advanced workbench ↗", exact: true })).toHaveAttribute("href", "/workbench");
  await expect(page.getByRole("button", { name: "Data Upload", exact: true })).toHaveAttribute("aria-disabled", "true");
  expect(await page.evaluate(() => (window as any).STEP_ORDER)).toEqual([
    "overview", "profile", "upload", "owned", "optimize", "map", "roles", "forecast", "seasonal", "case", "export",
  ]);
  await page.getByRole("button", { name: "Company Profile", exact: true }).click();
  await page.getByRole("button", { name: "Save profile", exact: true }).click();
  await expect(page.getByRole("button", { name: "Data Upload", exact: true })).toHaveAttribute("aria-disabled", "false");
  await page.getByRole("button", { name: "Data Upload", exact: true }).click();
  await expect(page.getByRole("button", { name: "Choose file…", exact: true })).toHaveCount(4);
  await page.getByRole("button", { name: "Choose file…", exact: true }).first().click();
  await page.getByRole("button", { name: "Confirm upload — proceed to engine", exact: true }).click();
  await page.getByRole("button", { name: "Existing Warehouses", exact: true }).click();
  await expect(page.getByRole("button", { name: /Confirm warehouses.*proceed to optimization/ })).toBeVisible();
  await page.getByRole("button", { name: "Demand Forecast", exact: true }).click();
  await expect(page.locator(".page-title").first()).toBeVisible();
  await page.getByRole("button", { name: "Seasonal & Playbook", exact: true }).click();
  await expect(page.locator(".page-title").first()).toBeVisible();
  await page.reload();
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem("logihub.v3.flow")!).profileSaved)).toBe(true);
  expect(errors).toEqual([]);
});

test("canonical Inventory runs both stock modes with charts, CSV and persisted history", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const frame = await openInventory(page);
  await frame.getByLabel("Network scenario").selectOption("S2");
  await expect(frame.getByText(/Synthetic SKU demand.*S2.*catalog network/)).toBeVisible();
  await frame.getByLabel("Warehouse", { exact: true }).selectOption("GG_METRO");
  await frame.getByLabel("SKU", { exact: true }).selectOption("DEMO_FMCG");
  await frame.getByLabel("Cycles", { exact: true }).fill("5");
  for (const policy of ["hql", "meta_hql"]) {
    await frame.getByLabel("Learning policy").selectOption(policy);
    const response = page.waitForResponse(r => r.url().endsWith("/api/inventory/runs") && r.request().method() === "POST");
    await frame.getByRole("button", { name: "Run simulation", exact: true }).click();
    const id = (await (await response).json()).data.id;
    await expect(frame.getByRole("img", { name: "Inventory over time", exact: true })).toBeVisible();
    await expect(frame.getByRole("img", { name: "Replenishment orders over time", exact: true })).toBeVisible();
    await expect(frame.getByRole("img", { name: "Inventory cost over time", exact: true })).toBeVisible();
    const run = (await (await request.get(`http://127.0.0.1:8000/api/inventory/runs/${id}`)).json()).data;
    expect(run.context.config.mode).toBe(policy === "hql" ? "episodic" : "continuous");
    expect(run.result.series).toHaveLength(25);
    if (policy === "meta_hql") expect(run.result.series.every((point: any) => point.discarded_qty === 0)).toBe(true);
  }
  const download = page.waitForEvent("download");
  await frame.getByRole("button", { name: "Export CSV", exact: true }).click();
  expect((await download).suggestedFilename()).toMatch(/^inventory-.*\.csv$/);
  await page.reload();
  await expect(inventoryFrame(page).getByRole("button", { name: /S2 ·.*hubs · GG_METRO/ }).first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("canonical comparison shows paired multi-seed means, sample SD and 95% CI in separate modes", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const frame = await openInventory(page);
  await frame.getByRole("tab", { name: "Compare policies", exact: true }).click();
  const map = frame.getByTestId("network-map");
  await map.getByRole("button", { name: "Reset map view", exact: true }).click();
  expect(await map.locator('g[aria-label^="Select warehouse"] circle:last-of-type').evaluateAll(markers => {
    const bounds = markers[0].closest('[data-testid="network-map"]')!.getBoundingClientRect();
    return markers.every(marker => {
      const rect = marker.getBoundingClientRect();
      return rect.top >= bounds.top && rect.bottom <= bounds.bottom && rect.left >= bounds.left && rect.right <= bounds.right;
    });
  })).toBe(true);
  await frame.getByLabel("Cycles", { exact: true }).fill("5");
  await frame.getByLabel("Evaluation seeds", { exact: true }).fill("71, 72, 73");
  await frame.getByLabel("Training cycles", { exact: true }).fill("3");
  const created = page.waitForResponse(r => r.url().endsWith("/api/inventory/comparisons") && r.request().method() === "POST");
  await frame.getByRole("button", { name: "Run comparison", exact: true }).click();
  const id = (await (await created).json()).data.id;
  for (const [mode, learner] of [["Episodic", "HQL"], ["Continuous", "Meta-HQL"]]) {
    const table = frame.getByRole("table", { name: `${mode} policy metrics`, exact: true });
    await expect(table).toBeVisible();
    await expect(table.getByRole("row")).toHaveCount(5);
    await expect(table.getByText(learner, { exact: true })).toBeVisible();
    await expect(frame.getByRole("img", { name: `${mode} cost comparison over time`, exact: true })).toBeVisible();
  }
  const run = (await (await request.get(`http://127.0.0.1:8000/api/inventory/comparisons/${id}`)).json()).data;
  expect(run.result.runs).toHaveLength(24);
  for (const seed of [71, 72, 73]) expect(new Set(run.result.runs.filter((row: any) => row.seed === seed).map((row: any) => row.demand_fingerprint)).size).toBe(1);
  const money = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
  for (const summary of run.result.summary) {
    const mode = summary.mode === "episodic" ? "Episodic" : "Continuous";
    const table = frame.getByRole("table", { name: `${mode} policy metrics`, exact: true });
    await expect(table).toContainText(money(summary.mean_total_cost));
    await expect(table).toContainText(money(summary.sd_total_cost));
    await expect(table).toContainText(`[${money(summary.ci95_total_cost_lower)}, ${money(summary.ci95_total_cost_upper)}]`);
  }
  await expect(frame.locator("path[data-ci-band]")).toHaveCount(8);
  await frame.getByLabel("Show 95% CI", { exact: true }).uncheck();
  await expect(frame.locator("path[data-ci-band]")).toHaveCount(0);
  await frame.getByLabel("Show 95% CI", { exact: true }).check();
  await frame.getByRole("button", { name: "Average / day", exact: true }).click();
  const download = page.waitForEvent("download");
  await frame.getByRole("button", { name: "Export comparison CSV", exact: true }).click();
  expect((await download).suggestedFilename()).toBe(`inventory-comparison-${id}.csv`);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve(screenshots, "deployed-inventory-comparison.png"), fullPage: true, animations: "disabled" });
  await page.reload();
  const restored = inventoryFrame(page);
  await restored.getByRole("tab", { name: "Compare policies", exact: true }).click();
  await restored.getByRole("button", { name: new RegExp(run.context.network.id + " ·.*" + run.request.hub_id) }).first().click();
  await expect(restored.getByLabel("Evaluation seeds", { exact: true })).toHaveValue("71, 72, 73");
  await expect(restored.getByRole("table", { name: "Continuous policy metrics", exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test("live optimizer selection reaches the replacement map and Inventory without losing allocation", async ({ page, request }) => {
  test.setTimeout(90000);
  expect((await request.post("http://127.0.0.1:8000/api/load-defaults")).ok()).toBe(true);
  const errors: string[] = [], urls: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", r => urls.push(r.url()));
  // Existing persisted setups must continue to open without repeating onboarding.
  await page.addInitScript(() => { if (!localStorage.getItem("logihub.v3.flow")) localStorage.setItem("logihub.v3.flow", JSON.stringify({
    profileSaved: true, uploadValidated: true, ownedWHDeclared: "skip", optimizationStatus: "idle",
    selectedScenario: null, visitedSteps: ["overview", "profile", "upload", "owned"], resumeStep: "optimize",
  })); });
  await page.goto("/LogiHub.html#optimize");
  await expect.poll(() => page.evaluate(() => (window as any).API_STATE.online)).toBe(true);
  const response = page.waitForResponse(r => r.url().endsWith("/api/optimize/all-scenarios"));
  await page.getByRole("button", { name: "Run 9 scenarios (S0–S8)", exact: true }).click();
  const result = (await (await response).json()).data;
  expect(result.completed).toBe(9);
  await expect(page.getByRole("button", { name: "Warehouse Map", exact: true })).toHaveAttribute("aria-disabled", "false");
  await page.getByRole("button", { name: "Warehouse Map", exact: true }).click();
  await page.getByRole("button", { name: /^S3 ·/ }).click();
  const map = page.frameLocator('iframe[title="Interactive network map"]').getByTestId("network-map");
  await expect(map).toBeVisible();
  await expect(map.getByRole("button", { name: /Select warehouse/ })).toHaveCount(result.scenarios.S3.opened_hubs.length);
  await map.getByRole("button", { name: "Zoom in", exact: true }).click();
  await map.getByRole("button", { name: "Reset map view", exact: true }).click();
  await page.getByRole("button", { name: /^S2 ·/ }).click();
  await page.reload();
  await expect(page.getByRole("button", { name: /^S2 ·/ })).toHaveClass(/next/);
  await expect(page.frameLocator('iframe[title="Interactive network map"]').getByRole("button", { name: /Select warehouse/ })).toHaveCount(result.scenarios.S2.opened_hubs.length);
  await page.getByRole("button", { name: /^S3 ·/ }).click();
  for (const name of ["Warehouse Roles", "Demand Forecast", "Seasonal & Playbook", "Business Case", "Roadmap & Export"]) {
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.locator(".page-title").first()).toBeVisible();
  }
  await page.getByRole("button", { name: "Inventory", exact: true }).click();
  const frame = inventoryFrame(page), networkId = "custom:S3 · Live optimized network";
  await expect(frame.getByLabel("Network scenario")).toHaveValue(networkId);
  await expect(frame.getByLabel("Warehouse", { exact: true }).locator("option")).toHaveCount(result.scenarios.S3.opened_hubs.length);
  await frame.getByLabel("Warehouse", { exact: true }).selectOption("GG_METRO");
  await frame.getByLabel("SKU", { exact: true }).selectOption("DEMO_FMCG");
  await frame.getByLabel("Cycles", { exact: true }).fill("3");
  const created = page.waitForResponse(r => r.url().endsWith("/api/inventory/runs") && r.request().method() === "POST");
  await frame.getByRole("button", { name: "Run simulation", exact: true }).click();
  const id = (await (await created).json()).data.id;
  await expect(frame.getByRole("img", { name: "Inventory over time", exact: true })).toBeVisible();
  const run = (await (await request.get(`http://127.0.0.1:8000/api/inventory/runs/${id}`)).json()).data;
  expect(run.context.network.source).toBe("optimizer");
  expect(run.context.network.assignments).toHaveLength(result.scenarios.S3.assignments.length);
  // The freight solver also opens SKU-ineligible hubs; SKU catchments are rerouted accordingly.
  expect(run.context.allocation_sources).toEqual(["nearest_eligible_hub", "optimizer_allocation"]);
  expect(run.context.hub.eligible_product_families).toContain("FMCG_Packaged");
  expect(run.context.network.assignments).toEqual(result.scenarios.S3.assignments.map((row: any) => ({
    region_id: row.region_id, hub_id: row.hub_id, region_lat: row.region_lat, region_lon: row.region_lon, quantity: row.demand_tons,
  })));
  expect(urls.some(url => /cartocdn|tile\.openstreetmap|marker-icon|marker-shadow/.test(url))).toBe(false);
  expect(errors).toEqual([]);
  expect((await request.get("http://127.0.0.1:8000/api/load-mock-data")).ok()).toBe(true);
  const changedStatus = await (await request.get("http://127.0.0.1:8000/api/status")).json();
  expect(changedStatus.data_revision).not.toBe(result.data_revision);
  await page.reload();
  await expect.poll(() => page.evaluate(() => (window as any).API_STATE.online)).toBe(true);
  expect(await page.evaluate(() => (window as any).API_STATE.liveScenarios)).toBeNull();
  await expect(inventoryFrame(page).getByLabel("Network scenario")).toHaveValue("S3");
});

test("canonical Inventory and multi-seed charts fit mobile without page overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Toggle navigation", exact: true }).click();
  await page.getByRole("button", { name: "Inventory", exact: true }).click();
  const frame = inventoryFrame(page);
  await expect(frame.getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled();
  await frame.getByRole("tab", { name: "Compare policies", exact: true }).click();
  await frame.getByLabel("Cycles", { exact: true }).fill("3");
  await frame.getByLabel("Training cycles", { exact: true }).fill("2");
  await frame.getByRole("button", { name: "Run comparison", exact: true }).click();
  await expect(frame.getByRole("table", { name: "Continuous policy metrics", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 2)).toBe(true);
  expect(await frame.locator("html").evaluate(el => el.scrollWidth <= el.clientWidth + 2)).toBe(true);
  expect(await frame.getByRole("table", { name: "Episodic policy metrics" }).evaluate(table => getComputedStyle(table.parentElement!).overflowX)).toBe("auto");
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve(screenshots, "deployed-inventory-mobile.png"), fullPage: true, animations: "disabled" });
});
