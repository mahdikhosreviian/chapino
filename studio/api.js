let tokens, renewing;
const retries = new Map();
export const signedIn = () => !!tokens;
export function signIn(data) {
  tokens = data;
  retries.clear();
}
const messages = {
  quote_expired: 'مهلت این پیشنهاد تمام شده است. استعلام تازه‌ای ثبت کنید.',
  quote_already_converted: 'این پیشنهاد قبلاً به سفارش تبدیل شده است. بخش سفارش‌ها را ببینید.',
  quote_not_acceptable: 'این پیشنهاد دیگر قابل تأیید نیست. فهرست را تازه کنید.',
  pricing_input_mismatch: 'مشخصات محصول تغییر کرده است. گزینه‌ها را دوباره بررسی کنید.',
  cancellation_not_allowed: 'در وضعیت فعلی نمی‌توان درخواست لغو ثبت کرد.',
  cancellation_request_exists: 'درخواست لغو این سفارش قبلاً ثبت شده است.',
  file_type_not_allowed: 'محتوای فایل با فرمت‌های مجاز مطابقت ندارد. فایل طرح را تغییر دهید.',
  file_too_large: 'حجم فایل بیشتر از حد مجاز است. فایل کوچک‌تری انتخاب کنید.',
  file_integrity_error: 'فایل طرح در دسترس نیست یا کامل دریافت نشده است. لطفاً با پشتیبانی تماس بگیرید.',
  upload_session_expired: 'مهلت ارسال تمام شد. فایل را دوباره انتخاب کنید.',
  processing_not_ready: 'بررسی فایل هنوز تمام نشده است.',
  approval_blocked_by_inspection: 'قبل از تأیید، موارد اعلام‌شده برای فایل را رفع کنید.',
  idempotency_conflict: 'درخواست قبلی با این اطلاعات متفاوت است. فهرست را تازه کنید.',
};
function failure(path, response, data) {
  const {status} = response;
  const {code, message} = data?.error || {};
  if (status === 429) {
    const delay = Number(response.headers.get('Retry-After') || data?.error?.retry_after);
    return delay > 0 ? `لطفاً ${delay.toLocaleString('fa-IR')} ثانیهٔ دیگر تلاش کنید.` : 'تعداد درخواست‌ها زیاد است. کمی بعد تلاش کنید.';
  }
  if (status >= 500) return 'سرویس در دسترس نیست. دوباره تلاش کنید.';
  if (status === 413) return messages.file_too_large;
  if (status === 415) return messages.file_type_not_allowed;
  if (status === 401) return 'لطفاً دوباره وارد شوید.';
  if (status === 403) return 'این عملیات در دسترس حساب شما نیست.';
  if (status === 404) return 'مورد درخواستی پیدا نشد. فهرست را تازه کنید.';
  if (path.endsWith('otp/verify/')) return 'کد تأیید نادرست است یا مهلت آن تمام شده است.';
  if (path.endsWith('otp/request/')) return 'شماره موبایل را بررسی کنید.';
  if (messages[code]) return messages[code];
  if (/[\u0600-\u06ff]/.test(message)) return message;
  if (status === 409) return 'وضعیت این مورد تغییر کرده است. اطلاعات را به‌روز کنید.';
  return 'اطلاعات واردشده را بررسی کنید.';
}

export async function api(path, body, options = {}) {
  const { method = body == null ? 'GET' : 'POST', requestKey, signal, again = true } = options;
  const binary = body instanceof Blob;
  const multipart = body instanceof FormData;
  const current = /^(auth|catalog)\//.test(path) ? null : tokens;
  const headers = {};
  const payload = multipart || binary ? body : JSON.stringify(body);
  const key = requestKey || method + path + payload;
  if (current) headers.Authorization = `Bearer ${current.access}`;
  if (body != null) {
    if (!multipart) headers["Content-Type"] = binary ? 'application/octet-stream' : 'application/json';
    if (method === 'POST' && !path.startsWith("auth/")) {
      if (!requestKey && !retries.has(key)) retries.set(key, crypto.randomUUID());
      headers["Idempotency-Key"] = requestKey || retries.get(key);
    }
  }
  let res;
  try {
    const timeout = AbortSignal.timeout(multipart || binary || options.download ? 180000 : 25000);
    res = await fetch("/api/v1/" + path, {
      method,
      headers,
      body: payload,
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
  } catch {
    throw Error("ارتباط با چاپینو برقرار نشد. دوباره تلاش کنید.");
  }
  if (res.status === 401 && again && current) {
    if (current === tokens) {
      renewing ??= api(
        "auth/token/refresh/",
        { refresh: current.refresh },
        { again: false },
      )
        .then((data) => {
          if (tokens === current) tokens = { ...current, ...data };
        })
        .finally(() => (renewing = null));
      await renewing;
    }
    if (!tokens || tokens.user?.id !== current.user?.id) throw Error('لطفاً دوباره وارد شوید.');
    return api(path, body, { ...options, again: false });
  }
  if (options.download && res.ok) return res.blob();
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && (current === tokens || path === 'auth/token/refresh/')) {
      signIn(null);
      window.dispatchEvent(new Event('chapino:expired'));
    }
    if (res.status < 500 && res.status !== 429) retries.delete(key);
    throw Object.assign(Error(failure(path, res, data)), { status: res.status, code: data?.error?.code });
  }
  if (res.status !== 204 && data == null) throw Error('پاسخ سرور کامل نبود. دوباره تلاش کنید.');
  retries.delete(key);
  return data;
}
export function submitQuote({ artwork, requestKey, ...data }) {
  const path = 'pricing/quote-requests/';
  if (artwork.mode === 'studio') {
    return api(path, { ...data, design_mode: 'studio', design_brief: artwork.brief }, { requestKey });
  }
  const form = new FormData();
  form.set('product', data.product);
  form.set('notes', data.notes);
  form.set('requested_attributes', JSON.stringify(data.requested_attributes));
  form.set('design_mode', 'upload');
  form.set('design_file', artwork.file);
  return api(path, form, { requestKey });
}
export async function logout() {
  const refresh = tokens?.refresh;
  signIn(null);
  if (refresh) await api("auth/logout/", { refresh }, {again: false});
}
export async function allPages(path, signal) {
  const rows = [];
  const join = path.includes('?') ? '&' : '?';
  let page = 1;
  while (true) {
    const data = await api(`${path}${join}page_size=60&page=${page++}`, undefined, { signal });
    rows.push(...data.results);
    if (!data.next) return rows;
  }
}
export const catalog = () => allPages('catalog/products/');
