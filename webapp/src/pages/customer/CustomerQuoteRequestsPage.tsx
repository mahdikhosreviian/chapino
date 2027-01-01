import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FileQuestion, Plus } from "lucide-react";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import { formatDate, optionsFor, shortId } from "../../api/labels";
import type { QuoteRequest } from "../../api/types";
import { EmptyState, ErrorBlock, LoadingBlock, PageHead, Pagination, StatusBadge } from "../../components/ui";
import { DataTable, type Column } from "../../components/kit";

export function CustomerQuoteRequestsPage() {
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [status, debounced]);

  const query = usePaginated<QuoteRequest>(["customer", "quote-requests"], "/pricing/quote-requests/", {
    status: status || undefined,
    search: debounced.trim() || undefined,
    ordering: "-created_at",
    page,
  });

  const columns: Column<QuoteRequest>[] = [
    {
      key: "id",
      header: "شناسه درخواست",
      render: (row) => (
        <Link to={`/app/quote-requests/${row.id}`} className="mono strong">
          {shortId(row.id, 10)}
        </Link>
      ),
    },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="quote_request" value={row.status} /> },
    {
      key: "subject",
      header: "موضوع",
      render: (row) => (
        <div>
          <div className="cell-main">
            {row.product_id ? "محصول کاتالوگ" : row.service_code_id ? "کد خدمت" : "—"}
          </div>
          <div className="cell-sub mono">{row.product_id ?? row.service_code_id ?? "—"}</div>
        </div>
      ),
    },
    {
      key: "quote",
      header: "پیش‌فاکتور حاصل",
      render: (row) =>
        row.resulting_quote_id ? (
          <Link to={`/app/quotes/${row.resulting_quote_id}`} className="btn btn-sm btn-soft">
            مشاهده پیش‌فاکتور
          </Link>
        ) : (
          <span className="muted">—</span>
        ),
    },
    { key: "created", header: "تاریخ ثبت", render: (row) => <span className="small muted">{formatDate(row.created_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="درخواست‌های استعلام قیمت"
        subtitle="درخواست‌های استعلام شما و وضعیت بررسی آن‌ها توسط کارشناس قیمت‌گذاری"
        actions={
          <Link to="/app/quote-requests/new" className="btn btn-primary">
            <Plus size={16} />
            درخواست استعلام جدید
          </Link>
        }
      />

      <div className="filter-bar">
        <div className="field narrow">
          <label className="field-label" htmlFor="qr-status">
            وضعیت
          </label>
          <select id="qr-status" className="select" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("quote_request").map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field grow">
          <label className="field-label" htmlFor="qr-search">
            جست‌وجو
          </label>
          <input
            id="qr-search"
            className="input"
            placeholder="جست‌وجو در درخواست‌ها…"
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
            icon={FileQuestion}
            title="درخواست استعلامی پیدا نشد"
            description="محصول مورد نظر را از کاتالوگ انتخاب کنید و درخواست استعلام قیمت ثبت کنید."
            action={
              <Link to="/app/quote-requests/new" className="btn btn-sm btn-primary">
                ثبت درخواست جدید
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
