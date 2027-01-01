import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

// Use the live catalog. Intercept writes so the check never sends SMS or creates orders.
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 820 } });
  page.setDefaultTimeout(12000);
  const errors = [], submissions = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/api/v1/**', async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (req.method() === 'GET' && path.includes('/catalog/')) {
      return route.continue({ headers: { ...req.headers(), authorization: undefined } });
    }
    if (path.endsWith('/otp/request/')) return route.fulfill({ json: { challenge_id: 'test' } });
    if (path.endsWith('/otp/verify/')) return route.fulfill({ json: { access: 'test' } });
    if (path.endsWith('/quote-requests/') && req.method() === 'POST') {
      submissions.push(req);
      if (submissions.length === 1) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({ status: 201, json: { id: 'test' } });
    }
    errors.push(`${req.method()} ${path}`);
    await route.abort();
  });
  const view = async () => {
    await page.click('.summary .primary');
    await page.waitForSelector('.review');
  };
  const checkWidth = async () => {
    assert.equal(await page.locator('dialog[open]').evaluate(d => d.scrollWidth <= d.clientWidth), true);
  };
  const svg = { name: 'wrong.svg', mimeType: 'image/svg+xml', buffer: Buffer.from('<svg/>') };
  const png = { name: 'art.png', mimeType: 'image/png', buffer: Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') };
  const picker = page.locator('[name=design_file]');
  await page.goto('http://localhost:5188/');
  await page.click('.shelf-actions button:first-child');
  await page.locator('.result').filter({ hasText: 'ماگ سفید' }).click();
  await page.selectOption('#mug_size', { index: 1 });
  await page.selectOption('#print_area', { index: 1 });
  await page.fill('#quantity', '۱۲');
  await page.check('[value=upload]');
  await picker.setInputFiles(svg);
  await page.waitForSelector('.design [role=alert]');
  assert.equal(await picker.evaluate(i => i.validity.valueMissing), true);
  await picker.setInputFiles(png);
  await page.locator('.design-file img').evaluate(img => img.decode());
  await page.click('[aria-label="حذف فایل طرح"]');
  assert.equal(await picker.evaluate(i => i.validity.valueMissing), true);
  await picker.setInputFiles(png);
  await checkWidth();
  await view();
  await page.click('.review .tools button:first-child');
  assert.match(await page.innerText('.design-selected'), /art\.png/);
  await view();
  await page.click('.review .primary');
  await page.fill('[name=entry]', '09120000000');
  await page.click('.login form .primary');
  await page.fill('[autocomplete=one-time-code]', '123456');
  await page.click('.login form .primary');
  assert.match(await page.innerText('.review .design-details'), /art\.png/);
  await page.click('.review .primary');
  await page.waitForSelector('.review [role=alert]');
  await page.click('.review .primary');
  await page.waitForSelector('.done');
  assert.equal(submissions.length, 2);
  const [first, retry] = submissions;
  const key = first.headers()['idempotency-key'];
  assert.ok(key);
  assert.equal(key, retry.headers()['idempotency-key']);
  const form = await new Response(retry.postDataBuffer(), { headers: retry.headers() }).formData();
  assert.equal(form.get('design_mode'), 'upload');
  assert.equal(form.has('design_brief'), false);
  assert.equal(JSON.parse(form.get('requested_attributes')).quantity, 12);
  assert.deepEqual(Buffer.from(await form.get('design_file').arrayBuffer()), png.buffer);
  await page.click('.done .close');
  await page.setViewportSize({ width: 1280, height: 820 });
  await page.click('.corporate');
  await page.fill('[name=org]', 'شرکت نمونه');
  await page.selectOption('[name=product]', { label: 'کارت ویزیت' });
  await page.click('.business .primary');
  await page.check('[value=upload]');
  await picker.setInputFiles(png);
  await page.check('[value=studio]');
  assert.equal(await picker.count(), 0);
  await page.fill('[name=design_brief]', 'رنگ سرمه‌ای');
  await page.selectOption('#paper_type', { index: 1 });
  await page.selectOption('#size', { index: 1 });
  await page.fill('#quantity', '500');
  await checkWidth();
  await view();
  assert.match(await page.innerText('.review .design-details'), /رنگ سرمه‌ای/);
  await page.click('.review .primary');
  await page.waitForSelector('.done');
  const studio = submissions[2].postDataJSON();
  assert.equal(studio.design_mode, 'studio');
  assert.equal(studio.design_brief, 'رنگ سرمه‌ای');
  assert.equal(studio.notes, 'سازمان: شرکت نمونه');
  assert.equal('design_file' in studio, false);
  assert.deepEqual(errors, []);
  console.log('Artwork selection, validation, preview, review, login, retry and corporate design brief passed.');
} finally {
  await browser.close();
}
