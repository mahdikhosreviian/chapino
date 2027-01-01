import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FolderOpen, UploadCloud } from "lucide-react";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import { formatDateTime, shortId, toFaDigits } from "../../api/labels";
import type { DesignFile } from "../../api/types";
import { EmptyState, ErrorBlock, LoadingBlock, PageHead, Pagination } from "../../components/ui";
import { DataTable, type Column } from "../../components/kit";

export function CustomerFilesPage() {
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [debounced]);

  const query = usePaginated<DesignFile>(["customer", "files"], "/files/", {
    search: debounced.trim() || undefined,
    ordering: "-updated_at",
    page,
  });

  const columns: Column<DesignFile>[] = [
    {
      key: "name",
      header: "نام فایل",
      render: (row) => (
        <Link to={`/app/files/${row.id}`} className="strong">
          {row.display_name}
        </Link>
      ),
    },
    {
      key: "order",
      header: "سفارش",
      render: (row) => (
        <Link to={`/app/orders/${row.order_id}`} className="mono small">
          {shortId(row.order_id, 10)}
        </Link>
      ),
    },
    {
      key: "version",
      header: "نسخه فعلی",
      render: (row) => (
        <span className="badge badge-outline">
          نسخه <span className="mono">{toFaDigits(row.current_version_number)}</span>
        </span>
      ),
    },
    {
      key: "versions",
      header: "تعداد نسخه‌ها",
      render: (row) => <span className="mono">{toFaDigits((row.versions ?? []).length)}</span>,
    },
    {
      key: "updated",
      header: "آخرین به‌روزرسانی",
      render: (row) => <span className="small muted">{formatDateTime(row.updated_at)}</span>,
    },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="فایل‌های طراحی"
        subtitle="فایل‌های بارگذاری‌شده برای سفارش‌های شما؛ برای مشاهده نسخه‌ها، مقایسه و دریافت فایل وارد صفحه فایل شوید."
        actions={
          <Link to="/app/files/upload" className="btn btn-primary">
            <UploadCloud size={16} />
            بارگذاری فایل جدید
          </Link>
        }
      />

      <div className="filter-bar">
        <div className="field grow">
          <label className="field-label" htmlFor="files-search">
            جست‌وجوی نام فایل
          </label>
          <input
            id="files-search"
            className="input"
            placeholder="بخشی از نام فایل…"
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
            icon={FolderOpen}
            title="فایلی ثبت نشده است"
            description="پس از ایجاد سفارش، می‌توانید فایل طراحی را به‌صورت بخش‌بخش بارگذاری کنید."
            action={
              <Link to="/app/files/upload" className="btn btn-sm btn-primary">
                بارگذاری فایل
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
