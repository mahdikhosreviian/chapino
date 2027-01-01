import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Bell,
  FileQuestion,
  FolderOpen,
  Package,
  ReceiptText,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";
import { apiFetch } from "../../api/client";
import { faCount, formatDate, toman } from "../../api/labels";
import type { OrderSummary, Paginated, QuoteSummary } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Alert, Badge, EmptyState, ErrorBlock, LoadingBlock, PageHead, StatCard, StatusBadge } from "../../components/ui";

export function CustomerDashboard() {
  const { user } = useAuth();

  const ordersQuery = useQuery<Paginated<OrderSummary>>({
    queryKey: ["customer", "orders", "dashboard"],
    queryFn: () => apiFetch("/orders/", { query: { page: 1, ordering: "-created_at" } }),
  });
  const quotesQuery = useQuery<Paginated<QuoteSummary>>({
    queryKey: ["customer", "quotes", "dashboard"],
    queryFn: () => apiFetch("/pricing/quotes/", { query: { page: 1, ordering: "-created_at" } }),
  });
  const requestsQuery = useQuery<Paginated<{ id: string; status: string }>>({
    queryKey: ["customer", "quote-requests", "dashboard"],
    queryFn: () => apiFetch("/pricing/quote-requests/", { query: { page: 1, ordering: "-created_at" } }),
  });
  const unreadQuery = useQuery<{ unread_count: number }>({
    queryKey: ["notifications", "unread-count"],
    queryFn: () => apiFetch("/notifications/unread-count/"),
  });

  const orders = ordersQuery.data?.results ?? [];
  const quotes = quotesQuery.data?.results ?? [];
  const displayName = [user?.first_name, user?.last_name].filter(Boolean).join(" ").trim() || user?.username || "مشتری";

  const quickLinks = [
    { to: "/app/quote-requests/new", label: "ثبت درخواست استعلام قیمت", desc: "محصول را انتخاب کنید و جزئیات سفارش را بفرستید.", icon: FileQuestion, tone: "var(--teal)" },
    { to: "/app/quotes", label: "بررسی پیش‌فاکتورها", desc: "پیش‌فاکتور صادرشده را بپذیرید و به سفارش تبدیل کنید.", icon: ReceiptText, tone: "var(--vermilion)" },
    { to: "/app/orders", label: "پیگیری سفارش‌ها", desc: "وضعیت سفارش، فایل‌ها و درخواست‌های لغو را ببینید.", icon: Package, tone: "var(--ochre)" },
    { to: "/app/files/upload", label: "بارگذاری فایل طراحی", desc: "فایل را به‌صورت بخش‌بخش و امن برای سفارش بفرستید.", icon: UploadCloud, tone: "var(--blue)" },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title={`سلام، ${displayName}`}
        subtitle="خلاصه فضای کاری شما: سفارش‌ها، پیش‌فاکتورها، درخواست‌های استعلام و اعلان‌ها."
        actions={
          <Link to="/app/quote-requests/new" className="btn btn-primary">
            <FileQuestion size={16} />
            درخواست استعلام جدید
          </Link>
        }
      />

      <Alert tone="info" icon={<ShieldCheck size={18} />} title="قیمت‌گذاری فقط از مسیر پیش‌فاکتور رسمی">
        سفارش مهمان در چاپینو غیرفعال است. برای ثبت سفارش، ابتدا درخواست استعلام قیمت ثبت کنید؛ پس از صدور
        پیش‌فاکتور توسط کارشناس، با پذیرش آن و تبدیل به سفارش، مسیر فایل و تولید آغاز می‌شود. مبالغ نمایش‌داده‌شده
        فقط از پیش‌فاکتورها و سفارش‌های رسمی سرور می‌آیند.
      </Alert>

      <div className="stat-grid">
        <StatCard
          label="سفارش‌های من"
          value={ordersQuery.isLoading ? "…" : faCount(ordersQuery.data?.count ?? 0)}
          hint="مجموع سفارش‌های ثبت‌شده"
          icon={Package}
          tint="var(--teal-soft)"
        />
        <StatCard
          label="پیش‌فاکتورها"
          value={quotesQuery.isLoading ? "…" : faCount(quotesQuery.data?.count ?? 0)}
          hint="پیش‌فاکتورهای صادرشده برای شما"
          icon={ReceiptText}
          tint="var(--vermilion-soft)"
        />
        <StatCard
          label="درخواست‌های استعلام"
          value={requestsQuery.isLoading ? "…" : faCount(requestsQuery.data?.count ?? 0)}
          hint="در انتظار بررسی یا پاسخ‌داده‌شده"
          icon={FileQuestion}
          tint="var(--ochre-soft)"
        />
        <StatCard
          label="اعلان‌های خوانده‌نشده"
          value={unreadQuery.isLoading ? "…" : faCount(unreadQuery.data?.unread_count ?? 0)}
          hint="اعلان‌های درون‌برنامه‌ای"
          icon={Bell}
          tint="var(--blue-soft)"
        />
      </div>

      <div className="quick-grid">
        {quickLinks.map((item) => {
          const Icon = item.icon;
          return (
            <Link key={item.to} to={item.to} className="quick-link">
              <span className="quick-link-icon" style={{ background: item.tone }}>
                <Icon size={17} />
              </span>
              <span style={{ flex: 1 }}>
                <strong>{item.label}</strong>
                <span className="small muted" style={{ display: "block", marginTop: 4 }}>
                  {item.desc}
                </span>
              </span>
              <ArrowLeft size={16} />
            </Link>
          );
        })}
      </div>

      <div className="grid-2">
        <section className="panel panel-pad">
          <div className="panel-head">
            <div>
              <h2 className="panel-title">آخرین سفارش‌ها</h2>
              <p className="panel-sub">۵ سفارش اخیر شما</p>
            </div>
            <Link to="/app/orders" className="btn btn-sm btn-soft">
              همه سفارش‌ها
            </Link>
          </div>
          {ordersQuery.isLoading ? (
            <LoadingBlock />
          ) : ordersQuery.isError ? (
            <ErrorBlock error={ordersQuery.error} onRetry={() => void ordersQuery.refetch()} />
          ) : orders.length === 0 ? (
            <EmptyState
              icon={Package}
              title="هنوز سفارشی ندارید"
              description="پس از پذیرش پیش‌فاکتور می‌توانید آن را به سفارش تبدیل کنید."
            />
          ) : (
            <div className="stack-sm">
              {orders.slice(0, 5).map((order) => (
                <Link
                  key={order.id}
                  to={`/app/orders/${order.id}`}
                  className="row-between"
                  style={{ padding: "10px 0", borderBottom: "1px dashed var(--line)" }}
                >
                  <span className="stack-sm" style={{ gap: 2 }}>
                    <strong className="mono">{order.order_number}</strong>
                    <span className="small muted">{formatDate(order.created_at)}</span>
                  </span>
                  <span className="stack-sm" style={{ gap: 4, alignItems: "flex-end" }}>
                    <StatusBadge kind="order" value={order.status} />
                    <span className="small mono">{toman(order.grand_total_toman)}</span>
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="panel panel-pad">
          <div className="panel-head">
            <div>
              <h2 className="panel-title">آخرین پیش‌فاکتورها</h2>
              <p className="panel-sub">پیش‌فاکتورهای اخیر شما</p>
            </div>
            <Link to="/app/quotes" className="btn btn-sm btn-soft">
              همه پیش‌فاکتورها
            </Link>
          </div>
          {quotesQuery.isLoading ? (
            <LoadingBlock />
          ) : quotesQuery.isError ? (
            <ErrorBlock error={quotesQuery.error} onRetry={() => void quotesQuery.refetch()} />
          ) : quotes.length === 0 ? (
            <EmptyState
              icon={ReceiptText}
              title="هنوز پیش‌فاکتوری ندارید"
              description="با ثبت درخواست استعلام، کارشناس قیمت‌گذاری پیش‌فاکتور رسمی صادر می‌کند."
              action={
                <Link to="/app/quote-requests/new" className="btn btn-sm btn-primary">
                  ثبت درخواست استعلام
                </Link>
              }
            />
          ) : (
            <div className="stack-sm">
              {quotes.slice(0, 5).map((quote) => (
                <Link
                  key={quote.id}
                  to={`/app/quotes/${quote.id}`}
                  className="row-between"
                  style={{ padding: "10px 0", borderBottom: "1px dashed var(--line)" }}
                >
                  <span className="stack-sm" style={{ gap: 2 }}>
                    <strong className="mono">{quote.quote_number}</strong>
                    <span className="small muted">اعتبار تا {formatDate(quote.valid_until)}</span>
                  </span>
                  <span className="stack-sm" style={{ gap: 4, alignItems: "flex-end" }}>
                    <StatusBadge kind="quote" value={quote.status} />
                    <span className="small mono">{toman(quote.grand_total_toman)}</span>
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid-2">
        <Link to="/app/files" className="panel panel-pad row-between" style={{ transition: "box-shadow .15s" }}>
          <span className="row" style={{ gap: 10 }}>
            <FolderOpen size={20} />
            <span>
              <strong>فایل‌های طراحی</strong>
              <span className="small muted" style={{ display: "block" }}>
                مشاهده نسخه‌ها، مقایسه و دریافت فایل‌های تأییدشده
              </span>
            </span>
          </span>
          <Badge tone="outline">پرونده‌های من</Badge>
        </Link>
        <Link to="/app/reports" className="panel panel-pad row-between">
          <span className="row" style={{ gap: 10 }}>
            <ReceiptText size={20} />
            <span>
              <strong>گزارش‌های من</strong>
              <span className="small muted" style={{ display: "block" }}>
                سفارش‌ها، پرداخت‌ها، فاکتورها، پیش‌فاکتورها، فایل‌ها و تحویل‌ها
              </span>
            </span>
          </span>
          <Badge tone="outline">۶ گزارش</Badge>
        </Link>
      </div>
    </div>
  );
}
