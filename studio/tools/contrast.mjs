import { createRequire } from 'node:module';
const axePath = createRequire(import.meta.url).resolve('axe-core/axe.min.js');

export async function contrast(page, scope = 'body') {
  if (!await page.evaluate(() => !!window.axe)) await page.addScriptTag({path: axePath});
  return page.evaluate(async selector => {
    await document.fonts.ready;
    const result = await window.axe.run(document.querySelector(selector), {
      runOnly: ['color-contrast'], resultTypes: ['violations'],
    });
    return [...new Set(result.violations.flatMap(rule => rule.nodes.map(n => {
      const {fgColor, bgColor, contrastRatio} = n.any[0].data;
      return `${fgColor}/${bgColor} ${contrastRatio} ${n.target.join(' ')}`;
    })))];
  }, scope);
}
