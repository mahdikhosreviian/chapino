import React from 'react';
import { numeric, number, units } from './format';

const axes = { length: 'طول', width: 'عرض', height: 'ارتفاع' };
const hexColor = /^#([a-f\d]{3}|[a-f\d]{6})$/i;
const decimal = /^\d+(?:\.\d{1,6})?$/;
const isDecimal = s => decimal.test(s) && s.replace('.', '').length <= 18;
const needsHeight = a => a.label.includes('ارتفاع');

export function DimensionFields({ attribute: a, value, onChange }) {
  const current = value && typeof value === 'object' ? value : { unit: 'cm' };
  const required = a.is_required || Object.keys(axes).some(key => current[key]);
  return (
    <fieldset className="measure">
      <legend>{a.label}{a.is_required && <sup> *</sup>}</legend>
      <div>
        {Object.entries(axes).map(([key, label]) => {
          const optional = key === 'height' && !needsHeight(a);
          if (optional && !current.height && !['ابعاد جسم', 'ابعاد قطعه'].includes(a.label)) return null;
          return (
            <label key={key}>{label}{optional && ' (اختیاری)'}
              <input name={`${a.code}.${key}`} dir="ltr" inputMode="decimal" required={required && !optional}
                maxLength={24} value={current[key] ?? ''} placeholder="۰"
                onChange={e => onChange({ ...current, [key]: e.target.value })} />
            </label>
          );
        })}
        <label>واحد
          <select name={`${a.code}.unit`} value={current.unit} onChange={e => onChange({ ...current, unit: e.target.value })}>
            {Object.entries(units).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
    </fieldset>
  );
}

export function ColorField({ attribute: a, value = '', onChange }) {
  const hex = value.length === 4 ? '#' + [...value.slice(1)].map(x => x + x).join('') : value;
  return (
    <div className="color-field">
      <input type="color" aria-label={`انتخاب ${a.label}`} value={hexColor.test(hex) ? hex : '#164be5'}
        onChange={e => onChange(e.target.value)} />
      <input id={a.code} name={a.code} dir="ltr" required={a.is_required} maxLength={7} placeholder="#164BE5"
        value={value} onChange={e => onChange(e.target.value.trim())} />
      {value && !a.is_required && <button type="button" onClick={() => onChange('')}>پاک کردن</button>}
    </div>
  );
}

// Use the same JSON types for the live form, edits, and repeated requests.
export function readFields(attributes, form, values) {
  const result = {};
  for (const a of attributes) {
    const { code, label, data_type: type, validation_rules: rules } = a;
    const fail = (message, field = code) => ({ message, field });
    let value = form.get(code);
    if (type === 'dimension') {
      const current = values[code] ?? a.preset_value ?? {};
      if (!a.is_required && !current.length && !current.width && !current.height) continue;
      value = { unit: current.unit || 'cm' };
      for (const [key, axis] of Object.entries(axes)) {
        const text = numeric(String(current[key] ?? ''));
        if (!text && key === 'height' && !needsHeight(a)) continue;
        if (!isDecimal(text) || Number(text) <= 0) return fail(`${axis} را با عدد مثبت و حداکثر ۶ رقم اعشار وارد کنید.`, `${code}.${key}`);
        value[key] = text;
      }
    } else if (type === 'multi_choice') {
      value = form.getAll(code);
      if (!value.length && !a.is_required) continue;
      const min = Math.max(rules.min_items || 0, +a.is_required);
      if (value.length < min) return fail(`برای «${label}» حداقل ${number(min)} گزینه انتخاب کنید.`);
      if (value.length > rules.max_items) return fail(`برای «${label}» حداکثر ${number(rules.max_items)} گزینه انتخاب کنید.`);
    } else if (value == null || !value.trim()) {
      if (a.is_required) return fail(`«${label}» را وارد کنید.`);
      continue;
    } else if (type === 'integer' || type === 'decimal') {
      value = numeric(value);
      const { min_value: min, max_value: max } = rules;
      const valid = type === 'integer' ? /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) : isDecimal(value);
      if (!valid || Number(value) < Number(min ?? -Infinity) || Number(value) > Number(max ?? Infinity)) {
        return fail(`«${label}» را با عدد${type === 'integer' ? ' صحیح' : ' با حداکثر ۶ رقم اعشار'}${min != null ? ' از ' + number(min) : ''}${max != null ? ' تا ' + number(max) : ''} وارد کنید.`);
      }
      if (type === 'integer') value = Number(value);
    } else if (type === 'boolean') value = value === 'yes';
    else if (type === 'color' && !hexColor.test(value)) return fail('رنگ را انتخاب کنید یا کدی مانند #164BE5 وارد کنید.');
    else if (type === 'text') {
      value = value.trim();
      if (value.length < rules.min_length) return fail(`«${label}» حداقل ${number(rules.min_length)} نویسه نیاز دارد.`);
    }
    result[code] = value;
  }
  return { result };
}
