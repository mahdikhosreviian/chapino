export type Tone = "neutral" | "success" | "danger" | "warn" | "info" | "blue" | "accent" | "outline";

export interface StatusInfo {
  label: string;
  tone: Tone;
}

function map(entries: Record<string, [string, Tone]>): Record<string, StatusInfo> {
  const out: Record<string, StatusInfo> = {};
  Object.entries(entries).forEach(([key, [label, tone]]) => {
    out[key] = { label, tone };
  });
  return out;
}

export const STATUS_MAPS: Record<string, Record<string, StatusInfo>> = {
  order: map({
    draft: ["پیش‌نویس", "neutral"],
    awaiting_quote: ["در انتظار استعلام", "warn"],
    quote_sent: ["پیش‌فاکتور ارسال شد", "info"],
    awaiting_customer_approval: ["در انتظار تأیید مشتری", "warn"],
    awaiting_payment: ["در انتظار پرداخت", "warn"],
    paid: ["پرداخت‌شده", "success"],
    awaiting_file: ["در انتظار فایل", "warn"],
    prepress_review: ["بررسی پیش از چاپ", "info"],
    awaiting_file_revision: ["در انتظار اصلاح فایل", "warn"],
    awaiting_production: ["در انتظار تولید", "info"],
    in_production: ["در حال تولید", "info"],
    quality_control: ["کنترل کیفیت", "info"],
    ready_for_delivery: ["آماده تحویل", "success"],
    shipped: ["ارسال‌شده", "info"],
    delivered: ["تحویل‌شده", "success"],
    completed: ["تکمیل‌شده", "success"],
    cancellation_requested: ["درخواست لغو ثبت شد", "danger"],
    cancelled: ["لغوشده", "danger"],
    refund_pending: ["در انتظار بازپرداخت", "warn"],
    refunded: ["بازپرداخت‌شده", "success"],
    on_hold: ["متوقف‌شده", "warn"],
    rejected: ["ردشده", "danger"],
  }),
  quote: map({
    issued: ["صادرشده", "info"],
    accepted: ["پذیرفته‌شده", "success"],
    cancelled: ["لغوشده", "danger"],
    superseded: ["جایگزین‌شده", "neutral"],
  }),
  quote_request: map({
    submitted: ["ثبت‌شده", "info"],
    reviewing: ["در حال بررسی", "warn"],
    issued: ["پیش‌فاکتور صادر شد", "success"],
    rejected: ["ردشده", "danger"],
    cancelled: ["لغوشده", "neutral"],
  }),
  ticket: map({
    open: ["باز", "info"],
    in_progress: ["در حال بررسی", "warn"],
    closed: ["بسته‌شده", "neutral"],
  }),
  priority: map({
    low: ["کم", "neutral"],
    normal: ["عادی", "info"],
    high: ["زیاد", "warn"],
    urgent: ["فوری", "danger"],
  }),
  ticket_category: map({
    general: ["عمومی", "neutral"],
    order: ["سفارش", "info"],
    payment: ["پرداخت", "warn"],
    file: ["فایل طراحی", "blue"],
    delivery: ["ارسال", "info"],
    product: ["محصول", "neutral"],
    technical: ["فنی", "blue"],
    other: ["سایر", "neutral"],
  }),
  availability: map({
    available: ["موجود", "success"],
    out_of_stock: ["ناموجود", "danger"],
    quote_required: ["استعلامی", "warn"],
    supplier_sourced: ["تأمین از تأمین‌کننده", "info"],
    temporarily_unavailable: ["موقتاً ناموجود", "warn"],
    discontinued: ["توقف تولید", "neutral"],
  }),
  fulfillment: map({
    delivery: ["ارسال", "info"],
    pickup: ["تحویل حضوری", "neutral"],
  }),
  channel: map({
    online: ["آنلاین", "info"],
    in_person: ["حضوری", "neutral"],
    admin_created: ["ثبت توسط کارشناس", "blue"],
  }),
  note_visibility: map({
    internal: ["داخلی (کارکنان)", "warn"],
    customer_visible: ["قابل مشاهده مشتری", "info"],
  }),
  job: map({
    planned: ["برنامه‌ریزی‌شده", "info"],
    in_progress: ["در حال انجام", "warn"],
    paused: ["متوقف", "danger"],
    completed: ["تکمیل‌شده", "success"],
  }),
  stage: map({
    pending: ["در انتظار", "neutral"],
    in_progress: ["در حال انجام", "warn"],
    paused: ["متوقف", "danger"],
    completed: ["تکمیل‌شده", "success"],
  }),
  payment: map({
    pending: ["در انتظار تأیید", "warn"],
    confirmed: ["تأییدشده", "success"],
    failed: ["ناموفق", "danger"],
    cancelled: ["لغوشده", "neutral"],
  }),
  payment_method: map({
    cash: ["نقدی", "neutral"],
    card_reader: ["کارت‌خوان", "info"],
    bank_transfer: ["انتقال بانکی", "info"],
    online_gateway: ["درگاه آنلاین", "neutral"],
  }),
  shipment: map({
    planned: ["برنامه‌ریزی‌شده", "info"],
    dispatched: ["ارسال‌شده", "blue"],
    in_transit: ["در مسیر", "warn"],
    delivered: ["تحویل‌شده", "success"],
    failed: ["ناموفق", "danger"],
    cancelled: ["لغوشده", "neutral"],
  }),
  export: map({
    pending: ["در صف پردازش", "warn"],
    processing: ["در حال پردازش", "info"],
    completed: ["آماده دانلود", "success"],
    failed: ["ناموفق", "danger"],
  }),
  inspection: map({
    passed: ["تأییدشده", "success"],
    issues_found: ["دارای ایراد", "danger"],
    pending: ["در انتظار", "warn"],
    revision_requested: ["اصلاح درخواست شد", "warn"],
  }),
  issue: map({
    open: ["باز", "danger"],
    resolved: ["رفع‌شده", "success"],
    waived: ["بخشیده‌شده", "neutral"],
  }),
  severity: map({
    low: ["کم", "neutral"],
    minor: ["جزئی", "neutral"],
    info: ["اطلاعاتی", "info"],
    medium: ["متوسط", "warn"],
    major: ["عمده", "warn"],
    high: ["زیاد", "danger"],
    critical: ["بحرانی", "danger"],
    warning: ["هشدار", "warn"],
    blocking: ["بازدارنده", "danger"],
  }),
  approval: map({
    approved: ["تأییدشده", "success"],
    active: ["فعال", "success"],
    revoked: ["لغوشده", "danger"],
    superseded: ["جایگزین‌شده", "neutral"],
  }),
  upload: map({
    created: ["ایجادشده", "info"],
    uploading: ["در حال بارگذاری", "warn"],
    in_progress: ["در حال بارگذاری", "warn"],
    completed: ["تکمیل‌شده", "success"],
    expired: ["منقضی‌شده", "neutral"],
    failed: ["ناموفق", "danger"],
    aborted: ["لغوشده", "neutral"],
  }),
  discount_type: map({
    percentage: ["درصدی", "info"],
    fixed_amount: ["مبلغ ثابت", "info"],
  }),
  customer_type: map({
    individual: ["حقیقی", "neutral"],
    legal: ["حقوقی", "blue"],
  }),
  moderation_action: map({
    reported: ["گزارش‌شده", "warn"],
    hidden: ["پنهان‌شده", "danger"],
    removed: ["حذف‌شده", "danger"],
    dismissed: ["رد گزارش", "neutral"],
    restored: ["بازگردانی‌شده", "success"],
  }),
  moderation_target: map({
    ticket_message: ["پیام تیکت", "neutral"],
    conversation_message: ["پیام گفت‌وگو", "neutral"],
  }),
  notification_channel: map({
    in_app: ["درون‌برنامه‌ای", "info"],
    email: ["ایمیل", "neutral"],
    sms: ["پیامک", "neutral"],
  }),
  delivery_status: map({
    pending: ["در انتظار", "warn"],
    processing: ["در حال پردازش", "info"],
    sent: ["ارسال‌شده", "success"],
    failed: ["ناموفق", "danger"],
    skipped: ["ردشده (غیرفعال)", "neutral"],
  }),
  inquiry: map({
    open: ["باز", "info"],
    responded: ["پاسخ داده شد", "success"],
    closed: ["بسته‌شده", "neutral"],
  }),
  purchase_order: map({
    ordered: ["ثبت سفارش", "info"],
    partially_received: ["دریافت جزئی", "warn"],
    received: ["دریافت‌شده", "success"],
    cancelled: ["لغوشده", "danger"],
  }),
  rule_version: map({
    draft: ["پیش‌نویس", "neutral"],
    published: ["منتشرشده", "success"],
    retired: ["بازنشسته", "neutral"],
  }),
  cancellation: map({
    pending: ["در انتظار بررسی", "warn"],
    approved: ["تأییدشده", "success"],
    rejected: ["ردشده", "danger"],
    withdrawn: ["پس‌گرفته‌شده", "neutral"],
  }),
  refund: map({
    recorded: ["ثبت‌شده", "success"],
    pending: ["در انتظار", "warn"],
    confirmed: ["تأییدشده", "success"],
    failed: ["ناموفق", "danger"],
    cancelled: ["لغوشده", "neutral"],
  }),
  receivable: map({
    open: ["باز", "warn"],
    partial: ["پرداخت جزئی", "info"],
    settled: ["تسویه‌شده", "success"],
  }),
  payable: map({
    open: ["باز", "warn"],
    partial: ["پرداخت جزئی", "info"],
    paid: ["پرداخت‌شده", "success"],
  }),
  moderation_status: map({
    visible: ["قابل مشاهده", "success"],
    hidden: ["پنهان‌شده", "warn"],
    removed: ["حذف‌شده", "danger"],
  }),
  reservation: map({
    active: ["فعال", "success"],
    partially_consumed: ["مصرف جزئی", "info"],
    consumed: ["مصرف‌شده", "neutral"],
    released: ["آزادشده", "neutral"],
    expired: ["منقضی‌شده", "neutral"],
  }),
  stock_count: map({
    draft: ["پیش‌نویس", "info"],
    counted: ["شمارش‌شده", "warn"],
    confirmed: ["تأییدشده", "success"],
    cancelled: ["لغوشده", "neutral"],
  }),
  machine_status: map({
    ready: ["آماده", "success"],
    broken: ["خراب", "danger"],
    repair: ["در تعمیر", "warn"],
    active: ["فعال", "success"],
    idle: ["آماده به کار", "info"],
    maintenance: ["در تعمیر", "warn"],
    out_of_service: ["خارج از سرویس", "danger"],
    retired: ["بازنشسته", "neutral"],
  }),
  maintenance_status: map({
    scheduled: ["برنامه‌ریزی‌شده", "info"],
    in_progress: ["در حال انجام", "warn"],
    completed: ["تکمیل‌شده", "success"],
    cancelled: ["لغوشده", "neutral"],
  }),
  maintenance_type: map({
    preventive: ["پیشگیرانه", "info"],
    corrective: ["اصلاحی", "warn"],
  }),
  downtime_type: map({
    breakdown: ["خرابی", "danger"],
    maintenance: ["تعمیرات", "warn"],
    other: ["سایر", "neutral"],
  }),
  movement_type: map({
    receipt: ["ورود کالا", "success"],
    issue: ["خروج کالا", "warn"],
    transfer_in: ["انتقال ورودی", "info"],
    transfer_out: ["انتقال خروجی", "info"],
    adjustment_in: ["تعدیل افزایشی", "success"],
    adjustment_out: ["تعدیل کاهشی", "warn"],
    reversal: ["برگشت", "neutral"],
  }),
  cash_account_type: map({
    cash: ["صندوق نقدی", "success"],
    card_reader: ["کارت‌خوان", "info"],
    bank: ["حساب بانکی", "blue"],
    online_gateway: ["درگاه آنلاین (غیرفعال)", "neutral"],
  }),
  transaction_direction: map({
    in: ["ورودی", "success"],
    out: ["خروجی", "warn"],
  }),
  transaction_category: map({
    customer_payment: ["پرداخت مشتری", "success"],
    refund: ["بازپرداخت", "warn"],
    expense: ["هزینه", "danger"],
    supplier_payment: ["پرداخت به تأمین‌کننده", "info"],
  }),
  supplier_payment_method: map({
    cash: ["نقدی", "neutral"],
    card_reader: ["کارت‌خوان", "info"],
    bank_transfer: ["انتقال بانکی", "info"],
    other: ["سایر", "neutral"],
  }),
  delivery_method: map({
    pickup: ["تحویل حضوری", "neutral"],
    courier: ["پیک", "info"],
    freight: ["باربری", "blue"],
  }),
  provider_type: map({
    courier: ["پیک", "info"],
    freight: ["باربری", "blue"],
    postal: ["پستی", "neutral"],
    other: ["سایر", "neutral"],
  }),
  credit_direction: map({
    credit: ["اعتبار (بستانکار)", "success"],
    debit: ["بدهی (بدهکار)", "danger"],
  }),
  quality_check: map({
    pending: ["در انتظار", "warn"],
    passed: ["تأییدشده", "success"],
    failed: ["ردشده", "danger"],
  }),
  outsourcing: map({
    planned: ["برنامه‌ریزی‌شده", "info"],
    in_progress: ["در حال انجام", "warn"],
    completed: ["تکمیل‌شده", "success"],
    cancelled: ["لغوشده", "neutral"],
  }),
  provider_kind: map({
    in_app_internal: ["درون‌برنامه‌ای داخلی", "info"],
    django_email: ["ایمیل Django (غیرفعال)", "neutral"],
    configured_sms: ["پیامک پیکربندی‌شده (غیرفعال)", "neutral"],
    disabled: ["غیرفعال", "neutral"],
  }),
};

export const NOTIFICATION_EVENT_LABELS: Record<string, string> = {
  order_registered: "ثبت سفارش",
  quote_sent: "ارسال پیش‌فاکتور",
  payment_succeeded: "پرداخت موفق",
  payment_failed: "پرداخت ناموفق",
  file_revision_requested: "درخواست اصلاح فایل",
  file_approved: "تأیید فایل",
  production_started: "شروع تولید",
  ready_for_delivery: "آماده تحویل",
  shipment_dispatched: "ارسال مرسوله",
  delivery_confirmed: "تأیید تحویل",
  support_request: "درخواست پشتیبانی",
  payment_reminder: "یادآوری پرداخت",
  approval_reminder: "یادآوری تأیید",
};

export const REPORT_TITLES_FA: Record<string, string> = {
  sales_daily: "فروش و وصول روزانه",
  sales_monthly: "فروش و وصول ماهانه",
  orders_overview: "نمای کلی سفارش‌ها",
  order_profitability: "سودآوری سفارش‌ها",
  production_costs: "هزینه‌های تولید",
  sales_breakdown: "تفکیک فروش",
  frequent_customers: "مشتریان پرتکرار",
  operator_performance: "عملکرد اپراتورها",
  machine_productivity: "بهره‌وری ماشین‌ها",
  material_waste: "ضایعات مواد",
  low_stock_alerts: "هشدار کمبود موجودی",
  customer_debts: "بدهی مشتریان و تأمین‌کنندگان",
  supplier_performance: "عملکرد تأمین‌کنندگان",
  delivery_time: "میانگین زمان تحویل",
};

export const FILE_FORMAT_LABELS: Record<string, string> = {
  pdf: "PDF",
  png: "PNG",
  jpeg: "JPEG",
  tiff: "TIFF",
  csv: "CSV",
  xlsx: "Excel (XLSX)",
  pdf_report: "PDF",
};

export const NOTIFICATION_EVENT_OPTIONS = Object.keys(NOTIFICATION_EVENT_LABELS);

export function infoFor(kind: string, value: string | null | undefined): StatusInfo {
  if (!value) return { label: "—", tone: "neutral" };
  return STATUS_MAPS[kind]?.[value] ?? { label: value, tone: "neutral" };
}

export function optionsFor(kind: string): Array<{ value: string; label: string }> {
  const entries = STATUS_MAPS[kind] ?? {};
  return Object.entries(entries).map(([value, info]) => ({ value, label: info.label }));
}

export function orderStatusOptions(): Array<{ value: string; label: string }> {
  return optionsFor("order");
}

/* -------------------------------------------------------------------------- */
/* Formatting                                                                 */
/* -------------------------------------------------------------------------- */

const FA_DIGITS = ["۰", "۱", "۲", "۳", "۴", "۵", "۶", "۷", "۸", "۹"];

export function toFaDigits(input: string | number): string {
  return String(input).replace(/[0-9]/g, (d) => FA_DIGITS[Number(d)]);
}

export function faNumber(value: number, options?: Intl.NumberFormatOptions): string {
  try {
    return new Intl.NumberFormat("fa-IR", options).format(value);
  } catch {
    return toFaDigits(value);
  }
}

export function faCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return faNumber(value);
}

export function toman(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${faNumber(value)} تومان`;
}

export function formatQty(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) return String(value);
  return faNumber(num, { maximumFractionDigits: 4 });
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${faNumber(bytes)} بایت`;
  if (bytes < 1024 * 1024) return `${faNumber(bytes / 1024, { maximumFractionDigits: 1 })} کیلوبایت`;
  return `${faNumber(bytes / (1024 * 1024), { maximumFractionDigits: 2 })} مگابایت`;
}

export function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(value: string | null | undefined): string {
  const date = parseDate(value);
  if (!date) return "—";
  try {
    return new Intl.DateTimeFormat("fa-IR", { year: "numeric", month: "long", day: "numeric" }).format(date);
  } catch {
    return value ?? "—";
  }
}

export function formatDateTime(value: string | null | undefined): string {
  const date = parseDate(value);
  if (!date) return "—";
  try {
    return new Intl.DateTimeFormat("fa-IR", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(date);
  } catch {
    return value ?? "—";
  }
}

export function formatIsoDate(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function fullName(user?: { first_name?: string; last_name?: string; username?: string } | null): string {
  if (!user) return "—";
  const name = [user.first_name, user.last_name].filter(Boolean).join(" ").trim();
  return name || user.username || "—";
}

export function shortId(id: string | null | undefined, length = 8): string {
  if (!id) return "—";
  if (id.length <= length + 1) return id;
  return `${id.slice(0, length)}…`;
}

export function truncate(text: string, max = 90): string {
  if (text.length <= max) return text;
  return `${text.slice(0, max - 1)}…`;
}

export function normalizeToLatinDigits(value: string): string {
  return value
    .replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));
}

export function isEmailLike(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}

export function safeStringify(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}
