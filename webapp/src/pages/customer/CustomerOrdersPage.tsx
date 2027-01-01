import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Package } from "lucide-react";
import { optionsFor, toman, formatDate } from "../../api/labels";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import type { OrderSummary } from "../../api/types";
import { EmptyState, ErrorBlock, LoadingBlock, PageHead, Pagination, StatusBadge } from "../../components/ui";
import { DataTable, type Column } from "../../components/kit";

export function CustomerOrdersPage() {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [status, debounced]);

  const query = usePaginated<OrderSummary>(
    ["customer", "orders"],
    "/orders/",
    {
      status: status || undefined,
      search: debounced.trim() || undefined,
      ordering: "-created_at",
      page,
    },
  );

  const columns: Column<OrderSummary>[] = [
    {
      key: "order",
      header: "شماره سفارش",
      render: (row) => (
        <Link to={`/app/orders/${row.id}`} className="mono strong">
          {row.order_number}
        </Link>
      ),
    },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="order" value={row.status} /> },
    { key: "mode", header: "نحوه تحویل", render: (row) => <StatusBadge kind="fulfillment" value={row.fulfillment_mode} dot={false} /> },
    { key: "total", header: "مبلغ کل", render: (row) => <span className="mono">{toman(row.grand_total_toman)}</span> },
    { key: "rev", header: "ویرایش", render: (row) => <span className="mono">{row.current_revision_number}</span> },
    { key: "created", header: "تاریخ ثبت", render: (row) => <span className="small muted">{formatDate(row.created_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="سفارش‌های من"
        subtitle="همه سفارش‌های ثبت‌شده با پیش‌فاکتور رسمی؛ برای مشاهده جزئیات، اقلام، فایل‌ها و درخواست لغو روی شماره سفارش بزنید."
        actions={
          <Link to="/app/quotes" className="btn btn-soft">
            تبدیل پیش‌فاکتور پذیرفته‌شده به سفارش
          </Link>
        }
      />

      <div className="filter-bar">
        <div className="field narrow">
          <label className="field-label" htmlFor="orders-status">
            وضعیت
          </label>
          <select
            id="orders-status"
            className="select"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("order").map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field grow">
          <label className="field-label" htmlFor="orders-search">
            جست‌وجو
          </label>
          <input
            id="orders-search"
            className="input"
            placeholder="شماره سفارش…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>

      <section className="panel">
        {query.isLoading ? (
          <LoadingBlock />
        ) : query.isError ? (
          <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
        ) : (query.data?.results ?? []).length === 0 ? (
          <EmptyState
            icon={Package}
            title="سفارشی با این فیلتر پیدا نشد"
            description="برای ثبت سفارش جدید، ابتدا پیش‌فاکتور صادرشده را بپذیرید و به سفارش تبدیل کنید."
          />
        ) : (
          <>
            <DataTable
              rows={query.data?.results ?? []}
              columns={columns}
              rowKey={(row) => row.id}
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
