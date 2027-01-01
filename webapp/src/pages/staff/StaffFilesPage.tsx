import { useState } from "react";
import { Link } from "react-router-dom";
import { Search, UploadCloud } from "lucide-react";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, toFaDigits } from "../../api/labels";
import type { DesignFile } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorBlock, Field, LoadingBlock, Modal, PageHead, Pagination } from "../../components/ui";
import { DataTable, useDebounced, type Column } from "../../components/kit";
import { StaffUploadModal } from "./StaffUploadModal";

interface StaffDesignFileRow extends DesignFile {
  order_number?: string;
  owner_id?: string;
  created_by_id?: string;
}

export function StaffFilesPage() {
  const { hasPermission } = useAuth();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [orderFilter, setOrderFilter] = useState("");
  const [orderInput, setOrderInput] = useState("");
  const debouncedSearch = useDebounced(search);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadOrder, setUploadOrder] = useState("");
  const [uploadTarget, setUploadTarget] = useState("");

  const query = usePaginated<StaffDesignFileRow>(
    ["staff-files"],
    "/files/admin/files/",
    {
      page,
      search: debouncedSearch.trim() || undefined,
      order: orderFilter.trim() || undefined,
      ordering: "-created_at",
    },
  );
  const rows = query.data?.results ?? [];

  const columns: Column<StaffDesignFileRow>[] = [
    {
      key: "name",
      header: "فایل طراحی",
      render: (row) => (
        <Link to={`/console/files/${row.id}`} className="strong">
          {row.display_name}
        </Link>
      ),
    },
    {
      key: "order",
      header: "سفارش",
      render: (row) => (
        <Link to={`/console/orders/${row.order_id}`} className="mono small">
          {row.order_number ?? `${row.order_id.slice(0, 8)}…`}
        </Link>
      ),
    },
    { key: "item", header: "قلم سفارش", render: (row) => (row.order_item_id ? <span className="mono small">{row.order_item_id.slice(0, 8)}…</span> : "—") },
    { key: "version", header: "نسخه فعلی", render: (row) => <span className="mono">{toFaDigits(row.current_version_number)}</span> },
    { key: "versions", header: "تعداد نسخه", render: (row) => <span className="mono">{toFaDigits(row.versions?.length ?? 0)}</span> },
    { key: "owner", header: "مالک", render: (row) => <span className="mono small">{row.owner_id ? `${row.owner_id.slice(0, 8)}…` : "—"}</span> },
    { key: "created", header: "ایجاد", render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span> },
    { key: "updated", header: "آخرین تغییر", render: (row) => <span className="small muted">{formatDateTime(row.updated_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="فایل‌های طراحی"
        subtitle="فهرست فایل‌های طراحی سفارش‌ها، نسخه‌ها، دانلود امن با مجوز یک‌بارمصرف و بارگذاری نسخه جدید توسط کارکنان."
        actions={
          hasPermission("files.upload_designfile") ? (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setUploadOrder("");
                setUploadTarget("");
                setUploadOpen(true);
              }}
            >
              <UploadCloud size={16} />
              بارگذاری فایل
            </button>
          ) : undefined
        }
      />

      <div className="filter-bar">
        <div className="field grow">
          <label className="field-label" htmlFor="staff-files-search">جست‌وجو</label>
          <div style={{ position: "relative" }}>
            <Search size={15} style={{ position: "absolute", insetInlineStart: 12, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }} />
            <input
              id="staff-files-search"
              className="input"
              style={{ paddingInlineStart: 34 }}
              placeholder="نام فایل، سفارش، …"
              value={search}
              onChange={(event) => { setSearch(event.target.value); setPage(1); }}
            />
          </div>
        </div>
        <div className="field grow">
          <label className="field-label" htmlFor="staff-files-order">شناسه سفارش (UUID)</label>
          <input
            id="staff-files-order"
            className="input mono ltr"
            value={orderInput}
            onChange={(event) => setOrderInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                setOrderFilter(orderInput.trim());
                setPage(1);
              }
            }}
            placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
          />
        </div>
        <div className="field" style={{ justifyContent: "flex-end" }}>
          <button
            type="button"
            className="btn btn-soft"
            onClick={() => { setOrderFilter(orderInput.trim()); setPage(1); }}
          >
            اعمال فیلتر سفارش
          </button>
        </div>
      </div>

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <DataTable rows={rows} columns={columns} rowKey={(row) => row.id} emptyTitle="فایل طراحی یافت نشد" />
          <Pagination
            page={page}
            count={query.data?.count}
            hasNext={Boolean(query.data?.next)}
            hasPrevious={Boolean(query.data?.previous) || page > 1}
            onPage={setPage}
          />
        </>
      )}

      <Modal
        open={uploadOpen && !uploadTarget}
        title="انتخاب سفارش مقصد بارگذاری"
        onClose={() => setUploadOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setUploadOpen(false)}>انصراف</button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!uploadOrder.trim()}
              onClick={() => { if (uploadOrder.trim()) setUploadTarget(uploadOrder.trim()); }}
            >
              ادامه به بارگذاری
            </button>
          </>
        }
      >
        <Field label="شناسه سفارش (UUID)" htmlFor="staff-upload-order" required hint="فایل جدید برای این سفارش ایجاد می‌شود؛ برای نسخه جدید روی فایل موجود، از صفحه جزئیات فایل اقدام کنید.">
          <input
            id="staff-upload-order"
            className="input mono ltr"
            value={uploadOrder}
            onChange={(event) => setUploadOrder(event.target.value)}
          />
        </Field>
      </Modal>

      {uploadOpen && uploadTarget && (
        <StaffUploadModal
          open
          orderId={uploadTarget}
          onClose={() => {
            setUploadTarget("");
            setUploadOpen(false);
          }}
          onDone={() => {
            setUploadTarget("");
            setUploadOpen(false);
            setUploadOrder("");
            void query.refetch();
          }}
        />
      )}
    </div>
  );
}
