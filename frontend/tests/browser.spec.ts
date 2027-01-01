import { test, expect } from "@playwright/test";
test("catalog restores filters on reload and back, and clears them", async ({ page }) => {
  await page.goto("/catalog");
  const search = page.getByRole("searchbox");
  await search.fill("چاپ");
  await search.press("Enter");
  await expect(page).toHaveURL(/search=/);
  const order = page.getByLabel("مرتب‌سازی");
  await order.selectOption("sku");
  await expect(page).toHaveURL(/ordering=sku/);
  await page.reload();
  await expect(search).toHaveValue("چاپ");
  await expect(order).toHaveValue("sku");
  await page.getByRole("button", { name: "پاک کردن فیلترها" }).click();
  await expect(search).toHaveValue("");
  await expect(order).toHaveValue("name");
  await page.goBack();
  await expect(search).toHaveValue("چاپ");
  await expect(order).toHaveValue("sku");
});
test("homepage photos load and link to live categories", async ({ page }) => {
  await page.goto("/");
  const group = page.locator(".photoGroup").first();
  await group.waitFor();
  const { results } = await (await page.request.get("/api/catalog/categories")).json();
  const photos = page.locator(".photoGroup img");
  await expect(photos).toHaveCount(results.length);
  for (const { id, name } of results) {
    await expect(page.locator(`.photoGroup[href="/catalog?category=${id}"]`)).toHaveAccessibleName(name);
  }
  const sources = await photos.evaluateAll(images => images.map(img => img.getAttribute("src")));
  expect(new Set(sources).size).toBe(results.length);
  for (const image of await page.locator(".coverPhoto img, .photoGroup img").all()) {
    await image.scrollIntoViewIfNeeded();
    await image.evaluate((el: HTMLImageElement) => el.decode());
  }
  const href = await group.getAttribute("href");
  await group.click();
  await expect(page.getByLabel("دسته‌بندی", { exact: true })).toHaveValue(
    new URL(href!, page.url()).searchParams.get("category")!,
  );
});
test("high DPI studio fits mobile and supports printer focus and fullscreen", async ({
  browser,
}) => {
  const page = await browser.newPage({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 3,
    reducedMotion: "reduce",
  });
  try {
    await page.goto("/");
    await page.locator(".controls").waitFor();
    const canvas = page.locator(".viewport canvas");
    const rect = await canvas.boundingBox();
    expect(rect).toEqual(await page.locator(".viewport").boundingBox());
    expect(rect!.x).toBeGreaterThanOrEqual(0);
    expect(rect!.x + rect!.width).toBeLessThanOrEqual(390);
    await canvas.click();
    await expect(page.locator(".controls span")).toHaveText("دستگاه چاپ");
    await page.locator(".viewport").press("ArrowRight");
    await page.getByRole("button", { name: "بازنشانی زاویه" }).click();
    await page.getByRole("button", { name: "تمام صفحه", exact: true }).click();
    await expect(page.locator(".studio:fullscreen")).toBeVisible();
    await page.getByRole("button", { name: "خروج از تمام صفحه" }).click();
    await page.locator(".viewport").press("Escape");
    await expect(page.locator(".controls span")).toHaveText("استودیوی چاپ");
  } finally {
    await page.close();
  }
});
test("production bundle integrates with public Django catalog", async ({
  request,
}) => {
  const r = await request.get("/api/catalog/categories");
  expect(r.status()).toBe(200);
  expect((await r.json()).results).toBeInstanceOf(Array);
  expect((await request.get("/api/users/me")).status()).toBe(401);
});
test("anonymous orders and staff tools stay closed", async ({ page }) => {
  for (const path of ["/account", "/admin"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole("heading", { name: /ورود/ })).toBeVisible();
    await expect(page.locator("aside")).toHaveCount(0);
  }
});
for (const width of [375, 768, 1440])
  test(`RTL navigation and catalog ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.locator(".photoGroup").last()).toBeVisible();
    expect(
      await page.evaluate(() => document.body.scrollWidth <= innerWidth),
    ).toBeTruthy();
    if (width < 980) {
      await page.getByRole("button", { name: "فهرست" }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.keyboard.press("Escape");
    }
    await page.getByText("مشاهده محصولات").click();
    await page.getByRole("searchbox").fill("no-match-journey");
    await page.getByRole("button", { name: "جستجو", exact: true }).click();
    await expect(page.getByText(/محصولی برای نمایش/)).toBeVisible();
    expect(
      await page.evaluate(() => document.body.scrollWidth <= innerWidth),
    ).toBeTruthy();
  });
test("WebGL product switching, interaction and pause", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("canvas")).toBeVisible();
  await page.getByRole("button", { name: "مدل بعدی" }).click();
  await expect(page.locator(".controls")).toContainText("ماگ");
  await page.locator(".viewport").press("ArrowLeft");
  await page.getByRole("button", { name: "توقف حرکت" }).click();
  await expect(page.getByRole("button", { name: "پخش" })).toBeVisible();
});
test("login validates input locally", async ({ page }) => {
  const submissions: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/auth/customer/otp/request")) submissions.push(request.url());
  });
  await page.goto("/login");
  await page.getByLabel("شماره موبایل").fill("1");
  await page.getByRole("button", { name: /درخواست کد/ }).click();
  await expect(page.locator('p[role="alert"]')).toContainText("بررسی");
  expect(submissions).toEqual([]);
});
test("six separate mesh picks and keyboard control in the wide scene", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.locator(".controls").waitFor();
  const canvas = page.locator("canvas");
  await canvas.scrollIntoViewIfNeeded();
  const rect = await canvas.boundingBox();
  if (!rect) throw Error("WebGL canvas absent");
  for (const [x, y, name] of [
    [0.49, 0.2, "ماگ"],
    [0.68, 0.2, "تیشرت"],
    [0.2, 0.64, "دفتر"],
    [0.4, 0.82, "کارت"],
    [0.8, 0.66, "بسته"],
    [0.19, 0.28, "پوستر"],
  ] as const) {
    await page.mouse.click(rect.x + rect.width * x, rect.y + rect.height * y);
    await expect(page.locator(".controls span")).toContainText(name);
    await page.locator(".viewport").press("ArrowRight");
    await page.locator(".sceneLabel button").click();
  }
});
test("unsupported WebGL keeps catalog available", async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      value: function (type: string, ...rest: unknown[]) {
        return type.includes("webgl")
          ? null
          : Reflect.apply(original, this, [type, ...rest]);
      },
    });
  });
  await page.goto("/");
  await expect(page.locator(".studioPreview")).toBeVisible();
  await page.getByText("مشاهده محصولات").click();
  await expect(page).toHaveURL(/catalog/);
});
