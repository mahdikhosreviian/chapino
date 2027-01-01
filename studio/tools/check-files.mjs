import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const origin = 'http://localhost:5188';
const browser = await chromium.launch({ channel: 'msedge' });
try {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  context.setDefaultTimeout(10000);
  const errors = [], created = [], puts = [], completes = [];
  let sessions = 0, filesFetches = 0, profileGets = 0;
  let profile = { phone_number: '09120000000', first_name: 'علی', last_name: 'رضایی', email: '', customer_type: 'individual', company_name: '' };
  let releaseChunk;
  const chunkGate = new Promise(resolve => { releaseChunk = resolve; });
  const now = new Date().toISOString();
  const order = {
    id: 'o1', order_number: 'ORD-TEST', status: 'awaiting_file', created_at: now,
    items: [{ line_number: 1, target_name: 'ماگ سفید', quantity: '1', line_total_toman: 1000, components: [], adjustments: [] }],
    adjustments_total_toman: 0, grand_total_toman: 1000, notes: [],
    status_history: [{ sequence: 1, to_status: 'awaiting_file', created_at: now }],
    cancellation_requests: [], artwork: null, address: null, fulfillment_mode: 'pickup',
  };
  await context.route('**/api/v1/**', route => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.replace(/^\/api\/v1\//, '');
    const send = (json, status = 200) => route.fulfill({ status, json });
    if (path === 'auth/customer/otp/request/') return send({ challenge_id: 'c1', resend_after: 60, expires_in: 180 });
    if (path === 'auth/customer/otp/verify/') return send({ access: 'a', refresh: 'r', user: { id: 'u1' } });
    if (path === 'customers/me/' && req.method() === 'GET') { profileGets++; return send(profile); }
    if (path === 'customers/me/' && req.method() === 'PATCH') {
      const body = req.postDataJSON();
      profile = { ...profile, ...body, first_name: String(body.first_name || '').trim() };
      return send(profile);
    }
    if (path === 'orders/' && req.method() === 'GET') return send({ count: 1, next: null, previous: null, results: [{ id: 'o1', order_number: 'ORD-TEST', status: 'awaiting_file', created_at: now, grand_total_toman: 1000 }] });
    if (path === 'orders/o1/' && req.method() === 'GET') return send(order);
    if (path === 'files/' && req.method() === 'GET') { filesFetches++; return send({ count: 0, next: null, previous: null, results: [] }); }
    if (path === 'files/upload-sessions/' && req.method() === 'POST') {
      sessions++;
      const id = `s${sessions}`;
      created.push(id);
      return send({
        id, order_id: 'o1', design_file_id: null, original_filename: 'art.png',
        total_size_bytes: 8, chunk_size_bytes: 4, total_chunks: 2,
        uploaded_chunks: id === 's3' ? [0] : [], expires_at: new Date(Date.now() + 600000).toISOString(),
        status: 'in_progress',
      }, 201);
    }
    const chunk = path.match(/^files\/upload-sessions\/(s\d+)\/chunks\/(\d+)\/$/);
    if (chunk && req.method() === 'PUT') {
      const [, id, index] = chunk;
      puts.push(`${id}:${index}`);
      if (id === 's1' && index === '1' && puts.filter(p => p === 's1:1').length === 1) return send({ error: { code: 'unavailable' } }, 503);
      if (id === 's2' && index === '0') return send({ error: { code: 'file_type_not_allowed' } }, 415);
      if (id === 's3' && index === '1') return chunkGate.then(() => send({}));
      return send({});
    }
    const done = path.match(/^files\/upload-sessions\/(s\d+)\/complete\/$/);
    if (done && req.method() === 'POST') { completes.push(done[1]); return send({ status: 'completed' }); }
    if (req.method() === 'GET') return send({ count: 0, next: null, previous: null, results: [] });
    return send({});
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin);
  await page.waitForSelector('.bar .login');
  await page.click('.bar .login');
  await page.fill('[name=entry]', '09120000000');
  await page.click('.login form .primary');
  await page.waitForSelector('[autocomplete=one-time-code]');
  await page.fill('[name=entry]', '1234');
  await page.click('.login form .primary');
  await page.waitForSelector('.account-nav');
  await page.locator('.account-nav button', { hasText: 'سفارش‌ها' }).click();
  await page.waitForSelector('.account-row');
  await page.click('.account-row');
  await page.getByRole('button', { name: /فایل‌ها و تأیید طرح چاپ/ }).click();
  await page.waitForSelector('.file-actions');
  await page.click('.file-actions summary');

  const png = { name: 'art.png', mimeType: 'image/png', buffer: Buffer.alloc(8, 1) };
  const input = page.locator('.file-actions input[type=file]');
  const submit = page.locator('.file-actions form button.primary');
  const progress = page.locator('.file-actions progress');

  // First attempt creates a session, uploads chunk 0, then fails with a retriable 5xx on chunk 1.
  await input.setInputFiles(png);
  await submit.click();
  await page.waitForSelector('.account-main [role=alert]');
  assert.equal(sessions, 1);
  assert.deepEqual(puts, ['s1:0', 's1:1']);
  assert.equal(await progress.evaluate(el => el.value), 50);
  assert.equal(await input.evaluate(el => el.files.length), 1);
  assert.equal(await submit.innerText(), 'ادامه و ثبت فایل');

  // Retrying resumes the same session without recreating it or re-uploading chunk 0.
  await submit.click();
  await page.waitForSelector('.account-main [role=status]');
  assert.equal(sessions, 1);
  assert.deepEqual(puts, ['s1:0', 's1:1', 's1:1']);
  assert.deepEqual(completes, ['s1']);
  assert.equal(await page.locator('.file-actions').evaluate(el => el.querySelector('input[type=file]').value), '');
  assert.equal(await progress.count(), 0);
  assert.equal(await page.locator('.file-actions form button.primary').textContent(), 'ارسال فایل');
  assert.ok(filesFetches >= 2);

  // A non-retriable 4xx backend error clears the dead session and selected file.
  await page.click('.file-actions summary');
  await page.locator('.file-actions input[type=file]').setInputFiles(png);
  await page.locator('.file-actions form button.primary').click();
  await page.waitForSelector('.account-main [role=alert]');
  assert.equal(sessions, 2);
  assert.deepEqual(puts.slice(-1), ['s2:0']);
  assert.equal(await page.locator('.file-actions input[type=file]').evaluate(el => el.files.length), 0);
  assert.equal(await page.locator('.file-actions input[type=file]').evaluate(el => el.value), '');
  assert.equal(await page.locator('.file-actions progress').count(), 0);

  // A new session resumes from chunks the server already has (chunk 0) and shows that progress immediately.
  await page.locator('.file-actions input[type=file]').setInputFiles(png);
  await page.locator('.file-actions form button.primary').click();
  await page.waitForSelector('.file-actions progress');
  assert.equal(sessions, 3);
  assert.equal(await page.locator('.file-actions progress').evaluate(el => el.value), 50);
  assert.deepEqual(puts, ['s1:0', 's1:1', 's1:1', 's2:0', 's3:1']);
  releaseChunk();
  await page.waitForFunction(() => document.querySelector('.file-actions input[type=file]')?.value === '');
  await page.waitForFunction(() => !document.querySelector('.file-actions progress'));
  assert.deepEqual(completes, ['s1', 's3']);

  // Successful profile updates reload the saved profile from the server.
  await page.locator('.account-nav button', { hasText: 'مشخصات من' }).click();
  await page.waitForSelector('input[name=first_name]');
  assert.equal(await page.inputValue('input[name=first_name]'), 'علی');
  assert.equal(profileGets, 1);
  await page.fill('input[name=first_name]', ' سارا ');
  await page.click('.account-main form button.primary');
  await page.getByText('اطلاعات حساب ذخیره شد.').waitFor();
  await page.waitForFunction(() => document.querySelector('input[name=first_name]')?.value === 'سارا');
  assert.equal(profileGets, 2);
  assert.deepEqual(errors, []);
  console.log('Studio file upload retry, resume, progress, 4xx reset and profile reload passed.');
} finally {
  await browser.close();
}
