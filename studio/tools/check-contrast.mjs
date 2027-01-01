import { chromium } from 'playwright-core';
import { contrast } from './contrast.mjs';

const browser = await chromium.launch({channel:'msedge'});
const failures = new Set();
try {
  for (const width of [360, 1366]) {
    const page = await browser.newPage({viewport:{width,height:850}, reducedMotion:'reduce'});
    async function check(name, scope) {
      for (const issue of await contrast(page,scope)) failures.add(`${name}: ${issue}`);
    }
    await page.goto('http://localhost:5188');
    await page.waitForSelector('.tile');
    await check('home');
    await page.click('.shelf-actions button:first-child');
    await page.fill('.finder input','chpk01');
    await check('search','dialog[open]');
    await page.click('.result');
    await page.check('[value=studio]');
    await page.click('.summary .primary');
    await check('form','dialog[open]');
    await page.check('[value=upload]');
    await check('upload','dialog[open]');
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await page.click('.bar .login');
    await page.fill('[name=entry]','۱۲۳');
    await page.click('.login form .primary');
    await check('login','dialog[open]');
    for (const path of ['/staff','/']) {
      await page.goto(`http://localhost:5188${path}`,{waitUntil:'networkidle'});
      await page.waitForSelector('#root > *');
      for (const theme of ['light','dark']) {
        await page.evaluate(t => {
          document.documentElement.dataset.theme=t;
          document.documentElement.style.colorScheme=t;
        },theme);
        await page.evaluate(() => document.getAnimations().filter(a=>a instanceof CSSTransition).forEach(a=>a.finish()));
        await check(`${path} ${theme}`);
      }
    }
    await page.close();
  }
} finally { await browser.close(); }
console.log(`${failures.size} contrast violations`, [...failures].slice(0,35));
if (failures.size) process.exitCode = 1;
