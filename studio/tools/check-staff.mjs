import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';

const origin = 'http://localhost:5188';
const browser = await chromium.launch({channel:'msedge'});
try {
  for (const width of [360,1366]) {
    const context = await browser.newContext({viewport:{width,height:820},colorScheme:width===360?'dark':'light'});
    context.setDefaultTimeout(8000);
    const external = new Set();
    const actions = [];
    await context.route('**/*', route=>{
      const req = route.request();
      const url = new URL(req.url());
      if(url.origin!==origin){external.add(url.origin);return route.abort()}
      if(!url.pathname.startsWith('/api/')) return route.continue();
      const send = json=>route.fulfill({json});
      const path = url.pathname.slice('/api/v1/'.length);
      if(path==='auth/staff/login/') return send({challenge_id:'example'});
      if(path==='auth/staff/otp/verify/') return send({user:{is_staff:true,username:'demo'},access:'test',refresh:'test'});
      if(path==='auth/logout/') return send({});
      if(path==='catalog/products/') return route.continue();
      if(req.method()==='POST'){actions.push(path);return send({})}
      const item = {id:'sample',product_id:'p',customer:'cust-1',status:'submitted',created_at:new Date().toISOString()};
      if(path==='pricing/admin/quotes/sample/') return send({...item,quote_number:'Q-1',items:[{line_number:1,product_id:'p',quantity:'10',line_total_toman:5000}]});
      return send(path.endsWith('/sample/')?item:{count:1,results:[item]});
    });
    const home = await context.newPage();
    await home.goto(origin);
    await home.waitForSelector('.tile');
    const link = home.locator('.staff-link');
    assert.equal(await link.getAttribute('href'),'/staff');
    const [page] = await Promise.all([home.waitForEvent('popup'),link.click()]);
    await page.waitForURL(origin+'/staff');
    await page.route(/\/api\/v1\/catalog\/products\/\?/,route=>route.fulfill({json:{count:1,next:null,previous:null,results:[{id:'p',name:'ماگ آزمایشی',slug:'test-mug',category:{name:'ماگ'}}]}}));
    page.on('dialog',dialog=>dialog.accept());
    await page.fill('[name=username]','demo');
    await page.fill('[name=password]','test-only');
    await page.click('form .primary');
    await page.fill('[name=code]','۱۲۳۴۵۶');
    await page.click('form .primary');
    for(const i of [0,1,2,3]) {
      await page.locator('aside button').nth(i).click();
      if(i===3){
        await page.fill('input[type=search]','cust-1');
        assert.equal(await page.locator('.staff-row').count(),1);
      }
      await page.locator('.staff-row').click();
      await page.waitForSelector('article h2');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      if(i===1){
        await page.waitForFunction(()=>document.querySelector('article')?.innerText.includes('ماگ آزمایشی'));
      }
      if(i===3){
        assert.match(await page.locator('article').innerText(), /شناسه مشتری[^\n]*cust-1/);
      }
      if(i!==1){
        await page.fill('textarea','پیام آزمایشی');
        await page.click('form .primary');
        await page.waitForSelector('[role=status]');
      }
    }
    assert.deepEqual(actions,['pricing/admin/quote-requests/sample/issue/','orders/admin/sample/notes/','support/admin/tickets/sample/messages/']);
    await page.getByText('خروج',{exact:true}).click();
    await page.waitForSelector('[name=username]');
    assert.deepEqual([...external],[]);
    console.log(`Studio staff UI passed at ${width}px with simulated API`);
    await context.close();
  }
} finally { await browser.close(); }
