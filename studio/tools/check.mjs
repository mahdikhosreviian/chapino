import { chromium } from "playwright-core";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "msedge" });
try {
  const p = await browser.newPage();
  p.setDefaultTimeout(20000);
  const errors = [];
  p.on("pageerror", (error) => errors.push(error.message));
  await p.goto("http://localhost:5188/");
  await p.waitForSelector(".tile");
  await p.click(".viewer-controls button:first-child");
  assert.match(
    await p.locator(".photograph .visible").getAttribute("src"),
    /paper.webp/,
  );
  await p.evaluate(() =>
    Promise.all([...document.images].map((image) => image.decode())),
  );
  for (const width of [1440, 960, 721, 390, 320]) {
    await p.setViewportSize({ width, height: 840 });
    assert.equal(
      await p.evaluate(() => document.documentElement.scrollWidth),
      width,
    );
  }
  await p.click('.shelf-actions button:first-child');
  await p.waitForSelector('.result img');
  const photos = await p.locator('.result img').evaluateAll(async images => {
    await Promise.all(images.map(img => {
      img.loading = 'eager';
      return img.decode();
    }));
    return images.map(img => img.src);
  });
  assert.equal(new Set(photos).size, await p.locator('.result').count());
  console.log(`${photos.length} unique catalog images decoded`);
  await p.locator('.result').filter({hasText:'ماگ سفید'}).click();
  await p.click('.sample');
  const enlarged = p.locator('.lightbox[open] img');
  await enlarged.evaluate(img => img.decode());
  assert.match(await enlarged.getAttribute('src'), /white-mug\.webp$/);
  await p.keyboard.press('Escape');
  await p.click('.product .close');
  await p.click('.catalog .close');
  await p.click(".corporate");
  await p.fill("[name=org]", "سازمان آزمایشی");
  await p.check("[name=invoice]");
  await p.selectOption("[name=product]", { label: "کارت ویزیت" });
  await p.click("form .primary");
  await p.waitForSelector("#quantity");
  assert.match(
    await p.inputValue("textarea"),
    /سازمان آزمایشی\nدرخواست پیش‌فاکتور رسمی/,
  );
  assert.deepEqual(errors, []);
  console.log(
    "Photo gallery, responsive layout and organization quote form passed",
  );
} finally {
  await browser.close();
}
