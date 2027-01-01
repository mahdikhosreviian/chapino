import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api, allPages } from './api';

export function Resource({ path, all = false, children }) {
  const [response, setResponse] = useState(null);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const request = all ? allPages(path, signal) : api(path, undefined, { signal });
    request.then(data => {
      if (!signal.aborted) setResponse({ path, data });
    }).catch(error => {
      if (!signal.aborted) setResponse({ path, error });
    });
    return () => controller.abort();
  }, [path, all, attempt]);
  function reload() {
    setResponse(null);
    retry(n => n + 1);
  }
  if (response?.path !== path) return <p role="status">در حال دریافت…</p>;
  if (response.error) return <div role="alert">{response.error.message} <button onClick={reload}><RefreshCw size={16} /> تلاش دوباره</button></div>;
  return children(response.data, reload);
}

export function Info({ label, children }) {
  return <div className="line"><span>{label}</span><b>{children}</b></div>;
}

export const status = {
  submitted: 'در انتظار بررسی', reviewing: 'در حال بررسی', issued: 'قیمت اعلام شد', accepted: 'تأیید شده',
  rejected: 'رد شده', expired: 'منقضی', cancelled: 'لغو شده', awaiting_quote: 'در انتظار قیمت',
  awaiting_customer_approval: 'منتظر تأیید شما', awaiting_payment: 'در انتظار پرداخت', paid: 'پرداخت شده',
  awaiting_file: 'منتظر فایل', prepress_review: 'بررسی فایل', awaiting_file_revision: 'نیاز به اصلاح فایل',
  awaiting_production: 'در صف تولید', in_production: 'در حال تولید', quality_control: 'کنترل کیفیت',
  ready_for_delivery: 'آماده تحویل', shipped: 'ارسال شده', delivered: 'تحویل شده', completed: 'تکمیل شده',
  on_hold: 'متوقف', refund_pending: 'در انتظار بازپرداخت', refunded: 'بازپرداخت شده',
  cancellation_requested: 'درخواست لغو', draft: 'پیش‌نویس', quote_sent: 'قیمت ارسال شد', superseded: 'جایگزین شده',
  pending: 'در انتظار بررسی', approved: 'تأیید شده', withdrawn: 'پس گرفته شد', confirmed: 'تأیید شده',
  failed: 'ناموفق', open: 'باز', in_progress: 'در حال پیگیری', closed: 'بسته شده',
  planned: 'برنامه‌ریزی شده', dispatched: 'ارسال شده', in_transit: 'در مسیر', settled: 'تسویه شده', partial: 'پرداخت بخشی از مبلغ',
};
