import assert from 'node:assert/strict';
import test from 'node:test';
import { createServer } from 'vite';
import { digits, phone, numeric, show, number, money, date, dateTime } from '../format.js';

const server = await createServer({ server: { middlewareMode: true, hmr: false, watch: null }, optimizeDeps:{ noDiscovery: true } });
const { readFields } = await server.ssrLoadModule('/ProductFields.jsx');
await server.close();

function check(type, value, rules = {}, required = true) {
  const data = new FormData();
  for (const item of [].concat(value)) data.append('test', item);
  const field = { code: 'test', data_type: type, validation_rules: rules, is_required: required, label:'ویژگی' };
  return readFields([field], data, {test:value});
}
test('Persian, Arabic and grouped digits preserve their values', () => {
  assert.equal(digits('۰١۲٣۴٥۶٧۸٩'), '0123456789');
  assert.equal(phone('+۹۸ (۹۱۲) ۱۲۳-۴۵۶۷'), '+989121234567');
  assert.equal(numeric(' ۱٬۰۰۰٫۲۵ '), '1000.25');
  assert.equal(check('integer','۱,۲۳').field, 'test');
  assert.equal(check('integer','۰').result.test, 0);
  assert.equal(check('decimal', '۰٫۵', { min_value: 1 }).field, 'test');
  assert.equal(check('decimal', '۱٫۰۰۰۰۰۰۱').field, 'test');
});
test('Structured measurements preserve units and optional height', () => {
  const dim = {width:'۳٫۴', length:'۱', unit:'m'};
  const result = check('dimension', dim).result.test;
  assert.deepEqual(result, {width:'3.4',length:'1',unit:'m'});
  assert.match(show(result), /۱ × ۳٫۴/);
  assert.equal(check('dimension',{...dim,height:'-1'}).field,'test.height');
  assert.equal(check('dimension',{...dim,width:'0'}).field,'test.width');
  assert.deepEqual(check('dimension',{}, {}, false).result,{});
});
test('Optional fields, text, choices, colors and false are handled explicitly', () => {
  assert.equal(check('boolean','no').result.test,false);
  assert.equal(show(false),'خیر');
  assert.equal(check('text','   ').field,'test');
  assert.equal(check('text',' ab  ',{min_length:3}).field,'test');
  assert.equal(check('multi_choice',[],{min_items:1}).field,'test');
  assert.equal(check('multi_choice',['a','b'],{max_items:1}).field,'test');
  assert.deepEqual(check('multi_choice',[],{min_items:1}, false).result,{});
  assert.equal(check('color','red').field,'test');
  assert.equal(check('color','#f06').result.test,'#f06');
});
test('Formatting helpers tolerate missing, invalid and non-string input', () => {
  assert.equal(number(0), (0).toLocaleString('fa-IR'));
  assert.equal(number('1250'), (1250).toLocaleString('fa-IR'));
  for (const bad of [undefined, null, '', 'abc', Infinity, NaN, true]) {
    assert.equal(number(bad), '—');
    assert.equal(money(bad), '—');
    assert.equal(date(bad), '—');
    assert.equal(dateTime(bad), '—');
  }
  assert.equal(money(1000), `${number(1000)} تومان`);
  assert.equal(date('not-a-date'), '—');
  assert.equal(dateTime('2026-01-01T00:00:00Z').includes('Invalid'), false);
  assert.notEqual(date('2026-01-01T00:00:00Z'), '—');
  assert.equal(digits(null), '');
  assert.equal(phone(null), '');
  assert.equal(phone(' ۰۹۱۲ — (۳۴۵) ۶۷۸۹ '), '09123456789');
  assert.equal(phone(123), '123');
  assert.equal(numeric(undefined), '');
  assert.equal(numeric(null), '');
  assert.equal(numeric(' ۱٬۰۰۰٬۰۰۰ '), '1000000');
  assert.equal(numeric('۱۲٫۵'), '12.5');
  assert.equal(show(NaN), '—');
});
