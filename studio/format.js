const missing = '—';
function finiteNumber(value) {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}
export const number = value => {
  const parsed = finiteNumber(value);
  return parsed === null ? missing : parsed.toLocaleString('fa-IR', { maximumFractionDigits: 6 });
};
export const money = value => {
  const text = number(value);
  return text === missing ? missing : `${text} تومان`;
};
function validDate(value) {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}
export const date = value => validDate(value)?.toLocaleDateString('fa-IR') ?? missing;
export const dateTime = value => validDate(value)?.toLocaleString('fa-IR', { dateStyle: 'medium', timeStyle: 'short' }) ?? missing;
export const digits = text => String(text ?? '').replace(/[۰-۹٠-٩]/g, c => String(c.charCodeAt(0) & 15));
export const phone = text => digits(text).replace(/[\s()\-–—]/g, '');
export const units = { mm: 'میلی‌متر', cm: 'سانتی‌متر', m: 'متر' };

export function numeric(text) {
  const value = digits(String(text ?? '').trim()).replace(/٫/g, '.');
  return /^\d{1,3}([,٬]\d{3})+(\.\d+)?$/.test(value) ? value.replace(/[,٬]/g, '') : value;
}

export function show(value) {
  if (Array.isArray(value)) return value.join('، ');
  if (typeof value === 'boolean') return value ? 'بله' : 'خیر';
  if (typeof value === 'number') return number(value);
  if (value && typeof value === 'object') {
    const parts = [value.length, value.width, value.height].filter(x => x !== undefined);
    if (!parts.length) return '—';
    const dimensions = parts.map(x => !x ? '…' : /^\d+(\.\d+)?$/.test(x) ? number(x) : x);
    return `\u2066${dimensions.join(' × ')}\u2069 ${units[value.unit] || ''}`;
  }
  return value ?? '—';
}
