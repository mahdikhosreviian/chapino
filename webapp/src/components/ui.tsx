import {
  useEffect,
  useId,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import {
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  Info,
  RefreshCw,
  X,
  type LucideIcon,
} from "lucide-react";
import { ApiError, faErrorMessage } from "../api/client";
import { formatDateTime, infoFor, toFaDigits, type Tone } from "../api/labels";

/* ---------- Badges ---------- */

const TONE_CLASS: Record<Tone, string> = {
  neutral: "",
  success: "badge-success",
  danger: "badge-danger",
  warn: "badge-warn",
  info: "badge-info",
  blue: "badge-blue",
  accent: "badge-accent",
  outline: "badge-outline",
};

export function Badge({
  tone = "neutral",
  children,
  dot = false,
  className = "",
}: {
  tone?: Tone;
  children: ReactNode;
  dot?: boolean;
  className?: string;
}) {
  return (
    <span className={`badge ${TONE_CLASS[tone]} ${className}`.trim()}>
      {dot && <span className="badge-dot" aria-hidden="true" />}
      {children}
    </span>
  );
}

export function StatusBadge({
  kind,
  value,
  dot = true,
}: {
  kind: string;
  value: string | null | undefined;
  dot?: boolean;
}) {
  const info = infoFor(kind, value);
  return (
    <Badge tone={info.tone} dot={dot}>
      {info.label}
    </Badge>
  );
}

/* ---------- Loading / errors / empty ---------- */

export function Spinner({ large = false }: { large?: boolean }) {
  return <span className={`spinner ${large ? "spinner-lg" : ""}`} role="status" aria-label="در حال بارگذاری" />;
}

export function LoadingBlock({ label = "در حال بارگذاری…" }: { label?: string }) {
  return (
    <div className="center-state">
      <Spinner large />
      <span className="small muted">{label}</span>
    </div>
  );
}

export function ErrorBlock({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const reqId = error instanceof ApiError ? error.requestId : undefined;
  const code = error instanceof ApiError ? error.code : undefined;
  return (
    <div className="alert alert-danger" role="alert">
      <AlertTriangle size={19} />
      <div style={{ flex: 1 }}>
        <div className="alert-title">دریافت اطلاعات ناموفق بود</div>
        <div>{faErrorMessage(error)}</div>
        {(reqId || code) && (
          <div className="small" style={{ marginTop: 6, opacity: 0.8 }}>
            {code && <span className="mono ltr"> {code}</span>}
            {reqId && (
              <span className="mono ltr" style={{ marginInlineStart: 10 }}>
                request: {reqId}
              </span>
            )}
          </div>
        )}
        {onRetry && (
          <button type="button" className="btn btn-sm btn-soft" style={{ marginTop: 10 }} onClick={onRetry}>
            <RefreshCw size={14} />
            تلاش دوباره
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      {Icon && (
        <div className="empty-state-icon">
          <Icon size={24} />
        </div>
      )}
      <strong>{title}</strong>
      {description && <p>{description}</p>}
      {action && <div style={{ marginTop: 8 }}>{action}</div>}
    </div>
  );
}

export function Alert({
  tone = "info",
  title,
  children,
  icon,
}: {
  tone?: "info" | "warn" | "danger" | "success";
  title?: string;
  children: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className={`alert alert-${tone}`} role={tone === "danger" ? "alert" : undefined}>
      {icon ?? (tone === "warn" || tone === "danger" ? <AlertTriangle size={18} /> : <Info size={18} />)}
      <div style={{ flex: 1, minWidth: 0 }}>
        {title && <div className="alert-title">{title}</div>}
        <div>{children}</div>
      </div>
    </div>
  );
}

/* ---------- Form primitives ---------- */

export function Field({
  label,
  htmlFor,
  required = false,
  hint,
  error,
  children,
  className = "",
}: {
  label: string;
  htmlFor?: string;
  required?: boolean;
  hint?: string;
  error?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`field ${className}`.trim()}>
      <label className="field-label" htmlFor={htmlFor}>
        {label}
        {required && (
          <span className="req" aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children}
      {hint && !error && <span className="field-hint">{hint}</span>}
      {error && <span className="field-error">{error}</span>}
    </div>
  );
}

/* ---------- Modal & confirm ---------- */

export function Modal({
  open,
  title,
  onClose,
  children,
  footer,
  size,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  size?: "lg";
}) {
  const titleId = useId();

  useEffect(() => {
    if (!open) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handler);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", handler);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className={`modal ${size === "lg" ? "modal-lg" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="modal-head">
          <div className="modal-title" id={titleId}>
            {title}
          </div>
          <button type="button" className="btn btn-sm btn-ghost btn-icon" onClick={onClose} aria-label="بستن">
            <X size={17} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = "تأیید",
  cancelLabel = "انصراف",
  danger = false,
  loading = false,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Modal
      open={open}
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={`btn ${danger ? "btn-accent" : "btn-primary"}`}
            onClick={onConfirm}
            disabled={loading}
          >
            {loading && <Spinner />}
            {confirmLabel}
          </button>
        </>
      }
    >
      <div style={{ fontSize: 13.5, lineHeight: 2 }}>{message}</div>
    </Modal>
  );
}

/* ---------- Tabs, pagination, page head ---------- */

export interface TabItem {
  id: string;
  label: string;
  icon?: LucideIcon;
  count?: number;
}

export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: TabItem[];
  active: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((tab) => {
        const Icon = tab.icon;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active === tab.id}
            className={`tab ${active === tab.id ? "active" : ""}`}
            onClick={() => onChange(tab.id)}
          >
            {Icon && <Icon size={15} />}
            {tab.label}
            {typeof tab.count === "number" && <span className="tab-count">{toFaDigits(tab.count)}</span>}
          </button>
        );
      })}
    </div>
  );
}

export function Pagination({
  page,
  count,
  hasNext,
  hasPrevious,
  onPage,
}: {
  page: number;
  count?: number;
  hasNext?: boolean;
  hasPrevious?: boolean;
  onPage: (page: number) => void;
}) {
  if (!hasNext && !hasPrevious && page <= 1) return null;
  return (
    <nav className="pagination" aria-label="صفحه‌بندی">
      <button
        type="button"
        className="btn btn-sm btn-soft"
        onClick={() => onPage(page - 1)}
        disabled={!hasPrevious}
      >
        <ChevronRight size={15} />
        قبلی
      </button>
      <span className="small muted">
        صفحه <span className="mono">{toFaDigits(page)}</span>
        {typeof count === "number" && (
          <>
            {" "}
            — مجموع <span className="mono">{toFaDigits(count)}</span> مورد
          </>
        )}
      </span>
      <button type="button" className="btn btn-sm btn-soft" onClick={() => onPage(page + 1)} disabled={!hasNext}>
        بعدی
        <ChevronLeft size={15} />
      </button>
    </nav>
  );
}

export function PageHead({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div>
        <h1 className="page-title">{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="btn-row">{actions}</div>}
    </div>
  );
}

export function KeyValue({
  items,
  columns = 2,
}: {
  items: Array<{ label: string; value: ReactNode; ltr?: boolean }>;
  columns?: 1 | 2 | 3;
}) {
  return (
    <div
      className="kv-grid"
      style={columns === 1 ? { gridTemplateColumns: "1fr" } : columns === 3 ? { gridTemplateColumns: "repeat(3, minmax(0,1fr))" } : undefined}
    >
      {items.map((item, index) => (
        <div className="kv-item" key={`${item.label}-${index}`}>
          <div className="kv-label">{item.label}</div>
          <div className={`kv-value ${item.ltr ? "ltr" : ""}`.trim()}>{item.value ?? "—"}</div>
        </div>
      ))}
    </div>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tint,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: LucideIcon;
  tint?: string;
}) {
  return (
    <div className="stat-card" style={tint ? ({ "--stat-tint": tint } as React.CSSProperties) : undefined}>
      {Icon && (
        <div className="stat-icon">
          <Icon size={17} />
        </div>
      )}
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

/* ---------- Generic JSON / report renderer ---------- */

const KEY_LABELS: Record<string, string> = {
  period: "بازه",
  start_date: "از تاریخ",
  end_date: "تا تاریخ",
  generated_at: "زمان تولید",
  report_code: "کد گزارش",
  title: "عنوان",
  description: "توضیح",
  currency: "ارسال",
  parameters: "پارامترها",
  data: "داده‌ها",
  rows: "ردیف‌ها",
  items: "اقلام",
  totals: "جمع‌ها",
  summary: "خلاصه",
  unavailable: "ناموجود",
  unavailable_reason: "دلیل ناموجودی",
  incomplete_data: "داده ناقص",
  count: "تعداد",
  status: "وضعیت",
  order_number: "شماره سفارش",
  quote_number: "شماره پیش‌فاکتور",
  invoice_number: "شماره فاکتور",
  payment_number: "شماره پرداخت",
  ticket_number: "شماره تیکت",
  conversation_number: "شماره گفت‌وگو",
  job_number: "شماره کار",
  po_number: "شماره سفارش خرید",
  shipment_number: "شماره مرسوله",
  created_at: "زمان ایجاد",
  updated_at: "زمان به‌روزرسانی",
  confirmed_at: "زمان تأیید",
  cancelled_at: "زمان لغو",
  issued_at: "زمان صدور",
  accepted_at: "زمان پذیرش",
  grand_total_toman: "مبلغ کل (تومان)",
  subtotal_toman: "جمع جزء (تومان)",
  adjustments_total_toman: "تعدیلات (تومان)",
  amount_toman: "مبلغ (تومان)",
  line_total_toman: "جمع ردیف (تومان)",
  total_toman: "جمع کل (تومان)",
  sales_toman: "فروش (تومان)",
  collected_toman: "وصول‌شده (تومان)",
  outstanding_toman: "مانده (تومان)",
  cost_toman: "هزینه (تومان)",
  profit_toman: "سود (تومان)",
  quantity: "تعداد",
  name: "نام",
  label: "برچسب",
  code: "کد",
  date: "تاریخ",
  day: "روز",
  month: "ماه",
  order_count: "تعداد سفارش",
  customer_id: "شناسه مشتری",
  product_name: "نام محصول",
  category_name: "دسته‌بندی",
  method: "روش",
  method_display: "روش ارسال",
  delivered_count: "تعداد تحویل‌شده",
  average_hours: "میانگین ساعت",
  filename: "نام فایل",
  original_filename: "نام فایل",
  size_bytes: "حجم",
  detected_format: "قالب",
  version_number: "شماره نسخه",
  display_name: "نام نمایشی",
  body: "متن",
  subject: "موضوع",
  reason: "دلیل",
  notes: "یادداشت",
  metadata: "فراداده",
  is_staff_reply: "پاسخ کارشناس",
  severity: "شدت",
  open_issues: "ایرادهای باز",
  balance: "مانده",
};

function humanizeKey(key: string): string {
  return KEY_LABELS[key] ?? key.replace(/_/g, " ");
}

function isIsoDate(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?/.test(value);
}

function renderCell(value: unknown, key?: string): ReactNode {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "بله" : "خیر";
  if (typeof value === "number") {
    if (key && (key.endsWith("_toman") || key.includes("amount") || key.includes("total"))) {
      return <span className="mono">{toFaDigits(new Intl.NumberFormat("fa-IR").format(value))}</span>;
    }
    return <span className="mono">{toFaDigits(new Intl.NumberFormat("fa-IR").format(value))}</span>;
  }
  if (typeof value === "string") {
    if (isIsoDate(value)) return formatDateTime(value);
    if (key && (key.endsWith("_toman") || key.includes("amount")) && /^-?\d+$/.test(value)) {
      return toFaDigits(new Intl.NumberFormat("fa-IR").format(Number(value)));
    }
    return value;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return "—";
    if (value.every((v) => typeof v !== "object" || v === null)) {
      return value.map((v) => (typeof v === "boolean" ? (v ? "بله" : "خیر") : String(v))).join("، ");
    }
    return `${toFaDigits(value.length)} مورد`;
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return "—";
    return (
      <span className="small muted">
        {entries
          .slice(0, 3)
          .map(([k, v]) => `${humanizeKey(k)}: ${typeof v === "object" ? "…" : String(v)}`)
          .join(" · ")}
        {entries.length > 3 ? " …" : ""}
      </span>
    );
  }
  return String(value);
}

export function SmartDataView({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value === null || value === undefined) {
    return <span className="muted">داده‌ای موجود نیست.</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return <EmptyState title="موردی برای نمایش نیست" description="در این بازه یا فیلتر، رکوردی ثبت نشده است." />;
    }
    const allObjects = value.every((item) => item && typeof item === "object" && !Array.isArray(item));
    if (!allObjects) {
      return (
        <div className="tag-list">
          {value.map((item, index) => (
            <span className="chip" key={index}>
              {renderCell(item)}
            </span>
          ))}
        </div>
      );
    }
    const keys: string[] = [];
    value.forEach((item) => {
      Object.keys(item as Record<string, unknown>).forEach((key) => {
        if (!keys.includes(key)) keys.push(key);
      });
    });
    return (
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              {keys.map((key) => (
                <th key={key}>{humanizeKey(key)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {value.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {keys.map((key) => (
                  <td key={key}>{renderCell((row as Record<string, unknown>)[key], key)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    const simple: Array<[string, unknown]> = [];
    const complex: Array<[string, unknown]> = [];
    entries.forEach(([key, val]) => {
      if (key === "generated_at" || key === "report_code" || key === "currency" || key === "parameters") return;
      if (val !== null && typeof val === "object") complex.push([key, val]);
      else simple.push([key, val]);
    });
    return (
      <div className="stack">
        {simple.length > 0 && (
          <div className="kv-grid">
            {simple.map(([key, val]) => (
              <div className="kv-item" key={key}>
                <div className="kv-label">{humanizeKey(key)}</div>
                <div className="kv-value">{renderCell(val, key)}</div>
              </div>
            ))}
          </div>
        )}
        {complex.map(([key, val]) => (
          <div key={key} className="stack-sm">
            <div className="pd-section-title" style={{ marginBottom: 0 }}>
              {humanizeKey(key)}
            </div>
            {depth > 3 ? (
              <pre className="code-block">{JSON.stringify(val, null, 2)}</pre>
            ) : (
              <SmartDataView value={val} depth={depth + 1} />
            )}
          </div>
        ))}
      </div>
    );
  }
  return <div>{renderCell(value)}</div>;
}

export function JsonDetails({ value, summary = "نمایش داده خام" }: { value: unknown; summary?: string }) {
  return (
    <details>
      <summary className="small muted" style={{ cursor: "pointer" }}>
        {summary}
      </summary>
      <pre className="code-block" style={{ marginTop: 8 }}>
        {JSON.stringify(value, null, 2)}
      </pre>
    </details>
  );
}

export function IconTextButton({
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { children: ReactNode }) {
  return (
    <button type="button" {...props} className={`btn ${props.className ?? ""}`.trim()}>
      {children}
    </button>
  );
}

export function CheckMark() {
  return <Check size={14} />;
}
