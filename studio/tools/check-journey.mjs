// Driven exclusively by pytest's temporary Django server and synthetic data.
import { chromium } from 'playwright-core';
import { resolve } from 'node:path';
import assert from 'node:assert/strict';
import { contrast } from './contrast.mjs';
const origin = process.env.STUDIO_TEST_ORIGIN;
assert.match(origin || '', /^http:\/\/(localhost|127\.0\.0\.1):\d+$/);
const browser = await chromium.launch({ channel: 'msedge' });
const page = await browser.newPage({viewport: {width: 390, height: 820}, reducedMotion: 'reduce'});
const errors = [];
async function checkText() {
  errors.push(...await contrast(page, 'dialog[open]'));
}
page.setDefaultTimeout(20000);
page.on('pageerror', error => errors.push(error.message));
page.on('response', res => {
  if (res.status() >= 400 && res.url().includes('/api/')) errors.push(`${res.status()} ${new URL(res.url()).pathname}`);
});
const png = { name: 'sample.png', mimeType: 'image/png', buffer: Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') };
async function login() {
  await page.click('.bar .login');
  await page.fill('[name=entry]', '۰۹۱۲۰۰۰۰۰۰۰');
  await page.click('.login form .primary');
  await page.fill('[autocomplete=one-time-code]', '۱۲۳۴۵۶');
  await checkText();
  await page.click('.login form .primary');
  await page.waitForSelector('.workspace');
}
async function fits() {
  assert.equal(await page.locator('dialog[open]').evaluate(el => el.scrollWidth <= el.clientWidth + 1), true);
}
const button = name => page.getByRole('button', {name, exact:true}).click();
const tab = title => page.locator('.account-nav').getByRole('button', {name:title, exact:true}).click();
async function catalog() {
  await page.click('.account .close');
  const products = await page.evaluate(async () => (await (await fetch('/api/v1/catalog/products/?page_size=60')).json()).results);
  assert.equal(products.length, 46);
  for (const [i, product] of products.entries()) {
    await page.setViewportSize({ width: [320, 390, 768, 1280][i % 4], height: 820 });
    await page.click('.shelf-actions button:first-child');
    await page.fill('.finder input', product.sku);
    await page.locator('.result').first().click();
    await page.waitForSelector('.config');
    const upload = product.slug === 'cardboard-box';
    if (upload) {
      await page.check('[value=upload]');
      await page.setInputFiles('[name=design_file]', png);
    } else {
      await page.check('[value=studio]');
      await page.fill('[name=design_brief]', 'طرح آزمایشی');
    }
    await page.locator('.fields').evaluate(form => {
      for(const select of form.querySelectorAll('select:not(.measure select)')) {
        select.selectedIndex = 1;
        select.dispatchEvent(new Event('change', {bubbles:true}));
      }
      for(const chips of form.querySelectorAll('.chips')) chips.querySelector('input').click();
    });
    for(const input of await page.locator('.fields input[type=text],.fields textarea:not([name=design_brief]),.measure input,.color-field input:not([type=color])').all()) {
      const name = await input.getAttribute('name');
      const value = name.endsWith('.length') ? '۱۲٫۵' : name.endsWith('.width') ? '۱۰' : name.endsWith('.height') ? '۵'
        : name.endsWith('color') ? '#ABC' : (await input.getAttribute('inputmode'))?.includes('numeric')
        ? (await input.getAttribute('placeholder')).replace(/[^۰-۹0-9]/g,'') || '۱'
        : name === 'thickness_mm' ? '۲٫۵' : 'توضیحات آزمایشی چاپ';
      await input.fill(value);
    }
    await fits();
    await page.click('.summary .primary');
    await page.waitForSelector('.review');
    if (upload) {
      await checkText();
      await button('ویرایش');
      assert.equal(await page.inputValue('[name="dimensions.height"]'), '5');
      await page.click('.summary .primary');
    }
    await fits();
    await page.click('.review .primary');
    await page.click('.done .close');
  }
  console.log('46 products submitted to Django');
}
async function checkout() {
  await tab('پیشنهاد قیمت');
  await page.locator('.account-row').first().click();
  await page.getByText('جعبه مقوایی', {exact:false}).first().waitFor();
  await button('تأیید قیمت');
  await button('افزودن نشانی');
  await page.waitForSelector('[name=receiver_name]');
  await checkText();
  for (const [name, value] of Object.entries({receiver_name:'گیرنده آزمایشی', receiver_phone:'۰۹۱۲۱۲۳۴۵۶۷', province:'تهران', city:'تهران', address_line:'خیابان آزمایشی، پلاک ۱', postal_code:'۱۲۳۴۵-۶۷۸۹۰'})) await page.fill(`[name=${name}]`, value);
  await button('ذخیره نشانی');
  await button('ثبت نهایی سفارش');
  await page.waitForSelector('.timeline');
  await fits();
  await button('فایل‌ها و تأیید طرح چاپ');
  await page.waitForSelector('.account-card .reuse');
  const download = page.waitForEvent('download');
  await button('دریافت فایل');
  assert.equal((await download).suggestedFilename(), png.name);
  await page.locator('.account-card input[type=checkbox]').check();
  await button('تأیید طرح برای چاپ');
  await page.waitForSelector('.approved');
  await checkText();
  const revision = page.locator('.account-card .file-actions');
  await revision.locator('summary').click();
  await revision.locator('input[type=file]').setInputFiles({...png, name:'revision.png'});
  await revision.locator('button').click();
  await page.getByText('revision.png', {exact:true}).waitFor();
  assert.equal(await page.locator('.approved').count(), 0);
  await page.getByText('درخواست لغو سفارش', {exact:true}).click();
  await page.fill('[name=reason]', 'آزمایش لغو');
  await button('ارسال درخواست لغو');
  await button('پس گرفتن درخواست لغو');
  await page.getByText('درخواست لغو سفارش', {exact:true}).waitFor();
  await button('پشتیبانی این سفارش');
  await page.fill('[name=subject]', 'پیگیری چاپ');
  await checkText();
  await page.fill('textarea[name=description]', 'توضیح آزمایشی');
  await button('ارسال به پشتیبانی');
  await page.fill('[name=body]', 'پیام بعدی');
  await button('ارسال پیام');
  await page.locator('.account-card').getByText('پیام بعدی', {exact:true}).waitFor();
  await tab('پیشنهاد قیمت');
  await page.click('.account-row');
  await button('مشاهده سفارش ثبت‌شده');
  await page.waitForSelector('.timeline');
  await tab('مشخصات من');
  await page.fill('[name=first_name]', 'چاپینو');
  await button('ذخیره اطلاعات');
  await page.getByText('اطلاعات حساب ذخیره شد.').waitFor();
  await checkText();
  await tab('نشانی‌ها');
  await button('ویرایش');
  await page.fill('[name=label]', 'خانه');
  await button('ذخیره نشانی');
  await page.getByText('خانه', {exact:false}).first().waitFor();
  await button('حذف');
  await button('تأیید حذف');
  await page.getByText('نشانی حذف شد.').waitFor();
  await page.setViewportSize({width: 1280, height: 860});
  for (const name of ['مرسوله‌ها', 'صورتحساب‌ها', 'پرداخت‌ها', 'اعلان‌ها', 'استعلام‌ها']) {
    await tab(name);
    await page.locator('.account-main .empty-state, .account-main .account-card, .account-row').first().waitFor();
    await fits();
  }
  await page.locator('.account-row').first().click();
  await button('استعلام مجدد با همین مشخصات');
  await page.waitForSelector('.config');
  await page.click('.product .close');
  await tab('خروج');
  await page.getByText('ورود | ثبت‌نام').waitFor();
  console.log('Customer checkout, files, tracking, support, address book, repeat and logout passed.');
}
try {
  await page.route(`${origin}/**`, route => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith('/api/')) return route.continue();
    if (path === '/' || /^\/(assets|photos)\/[a-z0-9._-]+$/i.test(path)) {
      return route.fulfill({path:resolve('dist', path === '/' ? 'index.html' : path.slice(1))});
    }
    return route.abort();
  });
  await page.goto(origin);
  await login();
  if (process.argv[2] === 'catalog') await catalog(); else await checkout();
  assert.deepEqual(errors, []);
} catch (error) {
  console.error(errors, (await page.locator('dialog[open]').first().innerText({timeout:1000}).catch(() => '')).slice(-800));
  throw error;
} finally {
  await browser.close();
}
