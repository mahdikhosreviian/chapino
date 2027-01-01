import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { apiFetch, fieldErrors, newKey } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, optionsFor, toFaDigits } from "../../api/labels";
import type { StaffQuoteRequest } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  ErrorBlock,
  Field,
  LoadingBlock,
  Modal,
  PageHead,
  Pagination,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import { DataTable, ErrorNotice, useDebounced, type Column } from "../../components/kit";
import { useToast } from "../../components/toast";

export function StaffQuoteRequestsPage() {
  const { hasPermission } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounced(search);
  const [open, setOpen] = useState(false);
  const [customer, setCustomer] = useState("");
  const [product, setProduct] = useState("");
  const [serviceCode, setServiceCode] = useState("");
  const [attributes, setAttributes] = useState("");
  const [notes, setNotes] = useState("");
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = usePaginated<StaffQuoteRequest>(
    ["staff-quote-requests"],
    "/pricing/admin/quote-requests/",
    { page, status: status || undefined, search: debouncedSearch.trim() || undefined, ordering: "-created_at" },
  );
  const rows = query.data?.results ?? [];

  const createMutation = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        request_id: newKey(),
        customer: customer.trim(),
        notes: notes.trim(),
      };
      if (product.trim()) body.product = product.trim();
      if (serviceCode.trim()) body.service_code = serviceCode.trim();
      if (attributes.trim()) body.requested_attributes = JSON.parse(attributes.trim()) as unknown;
      return apiFetch<StaffQuoteRequest>("/pricing/admin/quote-requests/", { method: "POST", body, idempotency: true });
    },
    onSuccess: (created) => {
      toast.success("درخواست استعلام برای مشتری ثبت شد.");
      setOpen(false);
      setCustomer("");
      setProduct("");
      setServiceCode("");
      setAttributes("");
      setNotes("");
      void queryClient.invalidateQueries({ queryKey: ["staff-quote-requests"] });
      if (created?.id) navigate(`/console/quote-requests/${created.id}`);
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const submit = () => {
    const next: Record<string, string> = {};
    const hasProduct = Boolean(product.trim());
    const hasService = Boolean(serviceCode.trim());
    if (!customer.trim()) next.customer = "شناسه مشتری الزامی است.";
    if (!hasProduct && !hasService) next.product = "یکی از محصول یا کد سرویس الزامی است.";
    if (hasProduct && hasService) next.product = "فقط یکی از محصول یا کد سرویس را مشخص کنید؛ درخواست باید دقیقاً یک مبنا داشته باشد.";
    if (attributes.trim()) {
      try {
        JSON.parse(attributes.trim());
      } catch {
        next.attributes = "ویژگی‌های درخواستی باید JSON معتبر باشد.";
      }
    }
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    createMutation.mutate();
  };

  const canCreate = hasPermission("pricing.change_pricequote");
  const columns: Column<StaffQuoteRequest>[] = [
    {
      key: "id",
      header: "شناسه",
      render: (row) => (
        <Link to={`/console/quote-requests/${row.id}`} className="mono small">
          {toFaDigits(row.id.slice(0, 8))}…
        </Link>
      ),
    },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="quote_request" value={row.status} /> },
    { key: "customer", header: "مشتری", render: (row) => <span className="mono small">{row.customer_id.slice(0, 8)}…</span> },
    { key: "target", header: "محصول / سرویس", render: (row) => <span className="mono small">{row.product_id ? `محصول ${row.product_id.slice(0, 8)}…` : row.service_code_id ? `سرویس ${row.service_code_id.slice(0, 8)}…` : "—"}</span> },
    { key: "notes", header: "یادداشت", render: (row) => <span className="small">{row.notes ? (row.notes.length > 50 ? `${row.notes.slice(0, 50)}…` : row.notes) : "—"}</span> },
    { key: "created", header: "ثبت", render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span> },
    { key: "quote", header: "پیش‌فاکتور", render: (row) => row.resulting_quote_id ? <Link to={`/console/quotes/${row.resulting_quote_id}`} className="small">مشاهده</Link> : "—" },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="درخواست‌های استعلام قیمت"
        subtitle="بررسی درخواست‌های مشتریان، صدور پیش‌فاکتور رسمی یا رد درخواست با ثبت دلیل."
        actions={
          canCreate ? (
            <button type="button" className="btn btn-primary" onClick={() => { setFormError(null); setErrors({}); setOpen(true); }}>
              <Plus size={16} />
              ثبت درخواست برای مشتری
            </button>
          ) : undefined
        }
      />

      <div className="filter-bar">
        <div className="field grow">
          <label className="field-label" htmlFor="qr-search">جست‌وجو</label>
          <div style={{ position: "relative" }}>
            <Search size={15} style={{ position: "absolute", insetInlineStart: 12, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }} />
            <input id="qr-search" className="input" style={{ paddingInlineStart: 34 }} value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} />
          </div>
        </div>
        <div className="field">
          <label className="field-label" htmlFor="qr-status">وضعیت</label>
          <select id="qr-status" className="select" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("quote_request").map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </div>
      </div>

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <DataTable rows={rows} columns={columns} rowKey={(row) => row.id} emptyTitle="درخواست استعلامی یافت نشد" />
          <Pagination page={page} count={query.data?.count} hasNext={Boolean(query.data?.next)} hasPrevious={Boolean(query.data?.previous) || page > 1} onPage={setPage} />
        </>
      )}

      <Modal
        open={open}
        title="ثبت درخواست استعلام برای مشتری"
        size="lg"
        onClose={() => setOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)} disabled={createMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={submit} disabled={createMutation.isPending}>
              {createMutation.isPending && <Spinner />}
              ثبت درخواست
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Alert tone="info">درخواست استعلام باید دقیقاً یک مبنا داشته باشد: یا شناسه محصول، یا شناسه کد سرویس (نه هر دو). سرور نیز همین قاعده را اعتبارسنجی می‌کند.</Alert>
          <div className="form-grid">
            <Field label="شناسه مشتری (UUID)" htmlFor="qr-customer" required error={errors.customer}>
              <input id="qr-customer" className="input mono ltr" value={customer} onChange={(event) => setCustomer(event.target.value)} />
            </Field>
            <Field label="شناسه محصول (UUID)" htmlFor="qr-product" error={errors.product}>
              <input id="qr-product" className="input mono ltr" value={product} onChange={(event) => setProduct(event.target.value)} />
            </Field>
            <Field label="شناسه کد سرویس (UUID)" htmlFor="qr-service" error={errors.service_code}>
              <input id="qr-service" className="input mono ltr" value={serviceCode} onChange={(event) => setServiceCode(event.target.value)} />
            </Field>
            <Field label="یادداشت" htmlFor="qr-notes" error={errors.notes}>
              <input id="qr-notes" className="input" value={notes} onChange={(event) => setNotes(event.target.value)} />
            </Field>
            <Field label="ویژگی‌های درخواستی (JSON)" htmlFor="qr-attrs" error={errors.attributes ?? errors.requested_attributes} className="span-2">
              <textarea id="qr-attrs" className="textarea ltr" rows={3} dir="ltr" value={attributes} onChange={(event) => setAttributes(event.target.value)} placeholder='{"size":"A4"}' />
            </Field>
          </div>
        </div>
      </Modal>
    </div>
  );
}
