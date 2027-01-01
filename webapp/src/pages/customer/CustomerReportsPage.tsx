import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BarChart3, FileText, Package, ReceiptText, Truck, Wallet } from "lucide-react";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import {
  FILE_FORMAT_LABELS,
  formatBytes,
  formatDate,
  toFaDigits,
  toman,
} from "../../api/labels";
import {
  EmptyState,
  ErrorBlock,
  LoadingBlock,
  PageHead,
  Pagination,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { DataTable, type Column } from "../../components/kit";

interface ReportTab {
  id: string;
  label: string;
  path: string;
  icon: typeof Package;
  columns: Column<Record<string, unknown>>[];
}

const tabs: ReportTab[] = [
  {
    id: "orders",
    label: "سفارش‌ها",
    path: "/reports/customer/orders/",
    icon: Package,
    columns: [
      {
        key: "order",
        header: "شماره سفارش",
        render: (row) => (
          <Link to={`/app/orders/${String(row.id)}`} className="mono strong">
            {String(row.order_number ?? "—")}
          </Link>
        ),
      },
      { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="order" value={String(row.status ?? "")} /> },
      {
        key: "total",
        header: "مبلغ کل",
        render: (row) => <span className="mono">{toman(Number(row.grand_total_toman ?? 0))}</span>,
      },
      {
        key: "subtotal",
        header: "جمع جزء / تعدیلات",
        render: (row) => (
          <span className="mono small">
            {toman(Number(row.subtotal_toman ?? 0))} / {toman(Number(row.adjustments_total_toman ?? 0))}
          </span>
        ),
      },
      {
        key: "created",
        header: "تاریخ ثبت",
        render: (row) => <span className="small muted">{formatDate(String(row.created_at ?? ""))}</span>,
      },
    ],
  },
  {
    id: "payments",
    label: "پرداخت‌ها",
    path: "/reports/customer/payments/",
    icon: Wallet,
    columns: [
      { key: "number", header: "شماره پرداخت", render: (row) => <span className="mono strong">{String(row.payment_number ?? "—")}</span> },
      { key: "amount", header: "مبلغ", render: (row) => <span className="mono">{toman(Number(row.amount_toman ?? 0))}</span> },
      { key: "method", header: "روش", render: (row) => <StatusBadge kind="payment_method" value={String(row.method ?? "")} dot={false} /> },
      { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="payment" value={String(row.status ?? "")} /> },
      {
        key: "paid",
        header: "زمان پرداخت / تأیید",
        render: (row) => (
          <span className="small muted">
            {formatDate(row.paid_at ? String(row.paid_at) : null)} / {formatDate(row.confirmed_at ? String(row.confirmed_at) : null)}
          </span>
        ),
      },
    ],
  },
  {
    id: "invoices",
    label: "فاکتورها",
    path: "/reports/customer/invoices/",
    icon: ReceiptText,
    columns: [
      { key: "number", header: "شماره فاکتور", render: (row) => <span className="mono strong">{String(row.invoice_number ?? "—")}</span> },
      { key: "order", header: "سفارش", render: (row) => <span className="mono small">{String(row.order ?? "—")}</span> },
      { key: "total", header: "مبلغ کل", render: (row) => <span className="mono">{toman(Number(row.grand_total_toman ?? 0))}</span> },
      { key: "paid", header: "پرداخت‌شده", render: (row) => <span className="mono">{toman(Number(row.paid_amount_toman ?? 0))}</span> },
      { key: "outstanding", header: "مانده", render: (row) => <span className="mono">{toman(Number(row.outstanding_amount_toman ?? 0))}</span> },
      {
        key: "receivable",
        header: "وضعیت مطالبات",
        render: (row) => <StatusBadge kind="receivable" value={String(row.receivable_status ?? "")} />,
      },
      { key: "issued", header: "تاریخ صدور", render: (row) => <span className="small muted">{formatDate(String(row.issued_at ?? ""))}</span> },
    ],
  },
  {
    id: "quotes",
    label: "پیش‌فاکتورها",
    path: "/reports/customer/quotes/",
    icon: ReceiptText,
    columns: [
      {
        key: "number",
        header: "شماره پیش‌فاکتور",
        render: (row) => (
          <Link to={`/app/quotes/${String(row.id)}`} className="mono strong">
            {String(row.quote_number ?? "—")}
          </Link>
        ),
      },
      { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="quote" value={String(row.status ?? "")} /> },
      { key: "total", header: "مبلغ کل", render: (row) => <span className="mono">{toman(Number(row.grand_total_toman ?? 0))}</span> },
      {
        key: "validity",
        header: "اعتبار",
        render: (row) => (
          <span className="small muted">
            {formatDate(String(row.valid_from ?? ""))} تا {formatDate(String(row.valid_until ?? ""))}
          </span>
        ),
      },
      { key: "created", header: "تاریخ صدور", render: (row) => <span className="small muted">{formatDate(String(row.created_at ?? ""))}</span> },
    ],
  },
  {
    id: "files",
    label: "فایل‌ها",
    path: "/reports/customer/files/",
    icon: FileText,
    columns: [
      {
        key: "name",
        header: "نام فایل",
        render: (row) => (
          <Link to={`/app/files/${String(row.id)}`} className="strong">
            {String(row.display_name ?? "—")}
          </Link>
        ),
      },
      { key: "order", header: "سفارش", render: (row) => <span className="mono small">{String(row.order ?? "—")}</span> },
      { key: "version", header: "نسخه فعلی", render: (row) => <span className="mono">{toFaDigits(Number(row.current_version_number ?? 0))}</span> },
      {
        key: "versions",
        header: "نسخه‌ها",
        render: (row) => {
          const versions = Array.isArray(row.versions) ? (row.versions as Array<Record<string, unknown>>) : [];
          return (
            <div className="stack-sm" style={{ gap: 2 }}>
              {versions.map((version, index) => (
                <span className="small muted" key={index}>
                  نسخه {toFaDigits(Number(version.version_number ?? 0))}: {String(version.original_filename ?? "—")} ·{" "}
                  {FILE_FORMAT_LABELS[String(version.detected_format ?? "")] ?? String(version.detected_format ?? "—")} ·{" "}
                  {formatBytes(version.size_bytes === null || version.size_bytes === undefined ? null : Number(version.size_bytes))}
                </span>
              ))}
            </div>
          );
        },
      },
      { key: "updated", header: "آخرین به‌روزرسانی", render: (row) => <span className="small muted">{formatDate(String(row.updated_at ?? ""))}</span> },
    ],
  },
  {
    id: "deliveries",
    label: "تحویل‌ها",
    path: "/reports/customer/deliveries/",
    icon: Truck,
    columns: [
      { key: "number", header: "شماره مرسوله", render: (row) => <span className="mono strong">{String(row.shipment_number ?? "—")}</span> },
      { key: "order", header: "سفارش", render: (row) => <span className="mono small">{String(row.order ?? "—")}</span> },
      { key: "method", header: "روش تحویل", render: (row) => <StatusBadge kind="fulfillment" value={String(row.delivery_method ?? "")} dot={false} /> },
      { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="shipment" value={String(row.status ?? "")} /> },
      { key: "tracking", header: "کد رهگیری", render: (row) => <span className="mono small ltr">{row.tracking_code ? String(row.tracking_code) : "—"}</span> },
      {
        key: "dispatched",
        header: "ارسال / تحویل",
        render: (row) => (
          <span className="small muted">
            {formatDate(row.dispatched_at ? String(row.dispatched_at) : null)} / {formatDate(row.delivered_at ? String(row.delivered_at) : null)}
          </span>
        ),
      },
    ],
  },
];

export function CustomerReportsPage() {
  const [tab, setTab] = useState(tabs[0].id);
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
    setSearch("");
  }, [tab]);

  const activeTab = tabs.find((item) => item.id === tab) ?? tabs[0];

  const query = usePaginated<Record<string, unknown>>(
    ["customer", "reports", activeTab.id],
    activeTab.path,
    { search: debounced.trim() || undefined, ordering: "-created_at", page },
  );

  const rows = query.data?.results ?? [];

  return (
    <div className="stack-lg">
      <PageHead
        title="گزارش‌های من"
        subtitle="نمای گزارش‌های سفارش‌ها، پرداخت‌ها، فاکتورها، پیش‌فاکتورها، فایل‌ها و تحویل‌های شما — فقط داده‌های حساب خودتان"
      />

      <Tabs
        tabs={tabs.map((item) => ({ id: item.id, label: item.label, icon: item.icon }))}
        active={activeTab.id}
        onChange={setTab}
      />

      <div className="filter-bar">
        <div className="field grow">
          <label className="field-label" htmlFor="customer-report-search">
            جست‌وجو در {activeTab.label}
          </label>
          <input
            id="customer-report-search"
            className="input"
            placeholder="شماره یا عنوان…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        <div className="field" style={{ justifyContent: "flex-end" }}>
          <span className="badge badge-outline">
            <BarChart3 size={13} /> مجموع: <span className="mono">{toFaDigits(query.data?.count ?? 0)}</span>
          </span>
        </div>
      </div>

      <section className="panel">
        {query.isLoading ? (
          <LoadingBlock />
        ) : query.isError ? (
          <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={activeTab.icon}
            title="داده‌ای برای این گزارش وجود ندارد"
            description="در این بخش گزارش‌های مرتبط با حساب شما نمایش داده می‌شود؛ پس از ثبت سفارش یا پرداخت، موارد اینجا ظاهر می‌شوند."
          />
        ) : (
          <>
            <DataTable
              rows={rows}
              columns={activeTab.columns}
              rowKey={(row, index) => String(row.id ?? index)}
            />
            <div style={{ padding: "0 16px 14px" }}>
              <Pagination
                page={page}
                count={query.data?.count}
                hasNext={Boolean(query.data?.next)}
                hasPrevious={Boolean(query.data?.previous)}
                onPage={setPage}
              />
            </div>
          </>
        )}
      </section>
    </div>
  );
}
