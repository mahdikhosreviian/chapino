import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ReceiptText } from "lucide-react";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import { formatDate, optionsFor, toman } from "../../api/labels";
import type { QuoteSummary } from "../../api/types";
import { EmptyState, ErrorBlock, LoadingBlock, PageHead, Pagination, StatusBadge } from "../../components/ui";
import { DataTable, type Column } from "../../components/kit";

export function CustomerQuotesPage() {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [status, debounced]);

  const query = usePaginated<QuoteSummary>(["customer", "quotes"], "/pricing/quotes/", {
    status: status || undefined,
    search: debounced.trim() || undefined,
    ordering: "-created_at",
    page,
  });

  const columns: Column<QuoteSummary>[] = [
    {
      key: "number",
      header: "شماره پیش‌فاکتور",
      render: (row) => (
        <Link to={`/app/quotes/${row.id}`} className="mono strong">
          {row.quote_number}
        </Link>
      ),
    },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="quote" value={row.status} /> },
    { key: "total", header: "مبلغ کل", render: (row) => <span className="mono">{toman(row.grand_total_toman)}</span> },
    {
      key: "validity",
      header: "اعتبار",
      render: (row) => (
        <span className="small muted">
          از {formatDate(row.valid_from)} تا {formatDate(row.valid_until)}
        </span>
      ),
    },
    { key: "created", header: "تاریخ صدور", render: (row) => <span className="small muted">{formatDate(row.created_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="پیش‌فاکتورهای من"
        subtitle="پیش‌فاکتورهای رسمی صادرشده برای شما؛ پیش‌فاکتور صادرشده را بپذیرید و سپس آن را به سفارش تبدیل کنید."
      />

      <div className="filter-bar">
        <div className="field narrow">
          <label className="field-label" htmlFor="quotes-status">
            وضعیت
          </label>
          <select id="quotes-status" className="select" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("quote").map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field grow">
          <label className="field-label" htmlFor="quotes-search">
            جست‌وجو
          </label>
          <input
            id="quotes-search"
            className="input"
            placeholder="شماره پیش‌فاکتور…"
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
            icon={ReceiptText}
            title="پیش‌فاکتوری پیدا نشد"
            description="پس از ثبت درخواست استعلام و بررسی کارشناس، پیش‌فاکتور صادرشده در این فهرست نمایش داده می‌شود."
            action={
              <Link to="/app/quote-requests/new" className="btn btn-sm btn-primary">
                ثبت درخواست استعلام
              </Link>
            }
          />
        ) : (
          <>
            <DataTable rows={query.data?.results ?? []} columns={columns} rowKey={(row) => row.id} />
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
