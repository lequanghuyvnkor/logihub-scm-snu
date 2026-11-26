import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

const frameFor = (page: any) => page.frameLocator('iframe[title="Inventory and policy comparison"]');
const isLight = (color: string) => {
  const rgb = color.match(/[\d.]+/g)!.slice(0, 3).map(Number);
  return (rgb[0] * .2126 + rgb[1] * .7152 + rgb[2] * .0722) > 190;
};

test.beforeEach(async ({ page }) => {
  await page.route(/googletagmanager|fonts\.googleapis|fonts\.gstatic/, route => route.abort());
});

test("light keeps only the menu dark; Inventory, map and comparison follow toggles without losing results", async ({ page }) => {
  await page.goto("/LogiHub.html#inventory");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  expect(isLight(await page.locator("body").evaluate(el => getComputedStyle(el).backgroundColor))).toBe(true);
  expect(isLight(await page.locator(".sidebar").evaluate(el => getComputedStyle(el).backgroundColor))).toBe(false);
  expect(isLight(await page.locator(".topbar").evaluate(el => getComputedStyle(el).backgroundColor))).toBe(true);
  const frame = frameFor(page);
  await expect(frame.getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled();
  expect(isLight(await frame.locator("form").evaluate((el: Element) => getComputedStyle(el).backgroundColor))).toBe(true);
  expect(isLight(await frame.getByTestId("network-map").evaluate((el: Element) => getComputedStyle(el).backgroundColor))).toBe(true);
  await frame.getByRole("tab", { name: "Compare policies", exact: true }).click();
  await frame.getByLabel("Cycles", { exact: true }).fill("3");
  await frame.getByLabel("Training cycles", { exact: true }).fill("2");
  await frame.getByLabel("Evaluation seeds", { exact: true }).fill("101, 102, 103");
  await frame.getByRole("button", { name: "Run comparison", exact: true }).click();
  const table = frame.getByRole("table", { name: "Continuous policy metrics", exact: true });
  await expect(table).toBeVisible();
  const values = await table.innerText();
  await expect(frame.locator("path[data-ci-band]")).toHaveCount(8);
  await page.getByRole("button", { name: "Switch to dark mode", exact: true }).click();
  await expect(frame.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(isLight(await page.locator(".topbar").evaluate(el => getComputedStyle(el).backgroundColor))).toBe(false);
  expect(isLight(await frame.locator("body").evaluate((el: Element) => getComputedStyle(el).backgroundColor))).toBe(false);
  expect(isLight(await frame.locator("form").evaluate((el: Element) => getComputedStyle(el).backgroundColor))).toBe(false);
  expect(isLight(await frame.getByTestId("network-map").evaluate((el: Element) => getComputedStyle(el).backgroundColor))).toBe(false);
  expect(await table.innerText()).toBe(values);
  await expect(frame.locator("path[data-ci-band]")).toHaveCount(8);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve("../../output/ui/theme-dark.png"), fullPage: true });
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(frameFor(page).locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Switch to light mode", exact: true }).click();
  await expect(frameFor(page).locator("html")).toHaveAttribute("data-theme", "light");
  await expect(frameFor(page).getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled();
  await page.screenshot({ path: resolve("../../output/ui/theme-light.png"), fullPage: true });
});

test("theme preference persists across the main UI, workbench and browser tabs", async ({ page, context }) => {
  await page.goto("/LogiHub.html#inventory");
  const second = await context.newPage();
  await second.goto("/workbench");
  await second.getByRole("button", { name: "Switch to dark mode", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(frameFor(page).locator("html")).toHaveAttribute("data-theme", "dark");
  await second.reload();
  await expect(second.getByRole("button", { name: "Switch to light mode", exact: true })).toBeVisible();
  await second.getByRole("button", { name: "Switch to light mode", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await second.close();
});

test("mobile can switch themes and retain a light Inventory surface with a dark menu", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/LogiHub.html#inventory");
  await page.getByRole("button", { name: "Switch to dark mode", exact: true }).click();
  await expect(frameFor(page).locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Switch to light mode", exact: true }).click();
  const frame = frameFor(page);
  await expect(frame.getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled();
  expect(isLight(await frame.locator("form").evaluate((el: Element) => getComputedStyle(el).backgroundColor))).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2)).toBe(true);
});

test("API configuration and inventory requests use the same-origin proxy", async ({ page, request }) => {
  const config = await request.get("/api/ui-config");
  expect(await config.text()).toContain('"apiBaseUrl":""');
  const response = await request.get("/api/inventory/catalog");
  expect(response.ok()).toBe(true);
  expect((await response.json()).data.networks).toHaveLength(9);
  const calls: string[] = [];
  page.on("request", r => { if (r.url().includes("/api/inventory")) calls.push(r.url()); });
  await page.goto("/LogiHub.html#inventory");
  await expect(frameFor(page).getByRole("button", { name: "Run simulation", exact: true })).toBeEnabled();
  expect(calls.length).toBeGreaterThan(0);
  expect(calls.every(url => new URL(url).origin === new URL(page.url()).origin)).toBe(true);
});
