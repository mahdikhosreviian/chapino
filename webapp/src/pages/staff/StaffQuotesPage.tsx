import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, Trash2 } from "lucide-react";
import { apiFetch, fieldErrors, newKey } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, optionsFor, toFaDigits, toman } from "../../api/labels";
import type { StaffQuoteDetail, StaffQuoteSummary } from "../../api/types";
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

interface ItemDraft {
  key: string;
  targetKind: "product" | "service_code";
  targetId: string;
  quantity: string;
  methodId: string;
  attributes: string;
}

function newItem(): ItemDraft {
  return { key: newKey(), targetKind: "product", targetId: "", quantity: "1", methodId: "", attributes: "" };
}

export function StaffQuotesPage() {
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
  const [items, setItems] = useState<ItemDraft[]>([newItem()]);
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = usePaginated<StaffQuoteSummary>(
    ["staff-quotes"],
    "/pricing/admin/quotes/",
    { page, status: status || undefined, search: debouncedSearch.trim() || undefined, ordering: "-created_at" },
  );
  const rows = query.data?.results ?? [];

  const createMutation = useMutation({
    mutationFn: () => {
      const payloadItems = items.map((item) => {
        const output: Record<string, unknown> = { quantity: item.quantity.trim() || "1" };
        output[item.targetKind] = item.targetId.trim();
        if (item.methodId.trim()) output.selected_production_method = item.methodId.trim();
        if (item.attributes.trim()) output.attributes = JSON.parse(item.attributes.trim()) as unknown;
        return output;
      });
      return apiFetch<StaffQuoteDetail>("/pricing/admin/quotes/", {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey(), customer: customer.trim(), items: payloadItems },
      });
    },
    onSuccess: (created) => {
      toast.success("پیش‌فاکتور صادر شد.");
      setOpen(false);
      setCustomer("");
      setItems([newItem()]);
      void queryClient.invalidateQueries({ queryKey: ["staff-quotes"] });
      if (created?.id) navigate(`/console/quotes/${created.id}`);
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const submit = () => {
    const next: Record<string, string> = {};
    if (!customer.trim()) next.customer = "شناسه مشتری الزامی است.";
    let validItems = items.length > 0;
    items.forEach((item, index) => {
      if (!item.targetId.trim()) {
        next[`item_${index}`] = "شناسه محصول یا کد سرویس الزامی است.";
        validItems = false;
      }
      if (item.attributes.trim()) {
        try {
          JSON.parse(item.attributes.trim());
        } catch {
          next[`item_${index}_attrs`] = "ویژگی‌ها باید JSON معتبر باشد.";
        }
      }
    });
    if (!validItems) next.items = "حداقل یک قلم کامل لازم است.";
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    createMutation.mutate();
  };

  const canCreate = hasPermission("pricing.add_pricequote");
  const columns: Column<StaffQuoteSummary>[] = [
    {
      key: "number",
      header: "شماره پیش‌فاکتور",
      render: (row) => (
        <Link to={`/console/quotes/${row.id}`} className="strong mono ltr">
          {toFaDigits(row.quote_number)}
        </Link>
      ),
    },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="quote" value={row.status} /> },
    { key: "customer", header: "مشتری", render: (row) => <span className="mono small">{row.customer_id.slice(0, 8)}…</span> },
    { key: "total", header: "مبلغ کل", render: (row) => <span className="mono">{toman(row.grand_total_toman)}</span> },
    { key: "valid", header: "اعتبار تا", render: (row) => <span className="small muted">{formatDateTime(row.valid_until)}</span> },
    { key: "created", header: "صدور", render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="پیش‌فاکتورها"
        subtitle="پیش‌فاکتورهای صادرشده، پذیرش، تبدیل به سفارش و اصلاح دستی با ثبت دلیل (manual override)."
        actions={
          canCreate ? (
            <button type="button" className="btn btn-primary" onClick={() => { setFormError(null); setErrors({}); setOpen(true); }}>
              <Plus size={16} />
              صدور پیش‌فاکتور جدید
            </button>
          ) : undefined
        }
      />

      <div className="filter-bar">
        <div className="field grow">
          <label className="field-label" htmlFor="quotes-search">جست‌وجو</label>
          <div style={{ position: "relative" }}>
            <Search size={15} style={{ position: "absolute", insetInlineStart: 12, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }} />
            <input id="quotes-search" className="input" style={{ paddingInlineStart: 34 }} value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} />
          </div>
        </div>
        <div className="field">
          <label className="field-label" htmlFor="quotes-status">وضعیت</label>
          <select id="quotes-status" className="select" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("quote").map((option) => (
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
          <DataTable rows={rows} columns={columns} rowKey={(row) => row.id} emptyTitle="پیش‌فاکتوری یافت نشد" />
          <Pagination page={page} count={query.data?.count} hasNext={Boolean(query.data?.next)} hasPrevious={Boolean(query.data?.previous) || page > 1} onPage={setPage} />
        </>
      )}

      <Modal
        open={open}
        title="صدور پیش‌فاکتور رسمی"
        size="lg"
        onClose={() => setOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)} disabled={createMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={submit} disabled={createMutation.isPending}>
              {createMutation.isPending && <Spinner />}
              صدور پیش‌فاکتور
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Alert tone="info">
            مبالغ توسط موتور قیمت‌گذاری سرور محاسبه و snapshot می‌شوند؛ این فرم هیچ قیمتی تولید یا حدس نمی‌زند.
          </Alert>
          <Field label="شناسه مشتری (UUID)" htmlFor="quote-customer" required error={errors.customer}>
            <input id="quote-customer" className="input mono ltr" value={customer} onChange={(event) => setCustomer(event.target.value)} />
          </Field>
          <div className="stack">
            {items.map((item, index) => (
              <div key={item.key} className="panel panel-pad stack" style={{ padding: 14 }}>
                <div className="row-between">
                  <strong>قلم {toFaDigits(index + 1)}</strong>
                  {items.length > 1 && (
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => setItems((prev) => prev.filter((row) => row.key !== item.key))}>
                      <Trash2 size={14} />
                      حذف
                    </button>
                  )}
                </div>
                <div className="form-grid">
                  <Field label="نوع مبنا" htmlFor={`item-kind-${item.key}`}>
                    <select
                      id={`item-kind-${item.key}`}
                      className="select"
                      value={item.targetKind}
                      onChange={(event) => setItems((prev) => prev.map((row) => row.key === item.key ? { ...row, targetKind: event.target.value as "product" | "service_code", targetId: "" } : row))}
                    >
                      <option value="product">محصول</option>
                      <option value="service_code">کد سرویس</option>
                    </select>
                  </Field>
                  <Field label={item.targetKind === "product" ? "شناسه محصول (UUID)" : "شناسه کد سرویس (UUID)"} htmlFor={`item-target-${item.key}`} required error={errors[`item_${index}`]}>
                    <input
                      id={`item-target-${item.key}`}
                      className="input mono ltr"
                      value={item.targetId}
                      onChange={(event) => setItems((prev) => prev.map((row) => row.key === item.key ? { ...row, targetId: event.target.value } : row))}
                    />
                  </Field>
                  <Field label="تعداد" htmlFor={`item-qty-${item.key}`} required>
                    <input
                      id={`item-qty-${item.key}`}
                      className="input mono ltr"
                      value={item.quantity}
                      onChange={(event) => setItems((prev) => prev.map((row) => row.key === item.key ? { ...row, quantity: event.target.value } : row))}
                    />
                  </Field>
                  <Field label="شناسه روش تولید (UUID)" htmlFor={`item-method-${item.key}`}>
                    <input
                      id={`item-method-${item.key}`}
                      className="input mono ltr"
                      value={item.methodId}
                      onChange={(event) => setItems((prev) => prev.map((row) => row.key === item.key ? { ...row, methodId: event.target.value } : row))}
                    />
                  </Field>
                  <Field label="ویژگی‌ها (JSON)" htmlFor={`item-attrs-${item.key}`} error={errors[`item_${index}_attrs`]} className="span-2">
                    <textarea
                      id={`item-attrs-${item.key}`}
                      className="textarea ltr"
                      rows={2}
                      dir="ltr"
                      value={item.attributes}
                      onChange={(event) => setItems((prev) => prev.map((row) => row.key === item.key ? { ...row, attributes: event.target.value } : row))}
                    />
                  </Field>
                </div>
              </div>
            ))}
            {errors.items ? <span className="field-error">{errors.items}</span> : null}
            <div>
              <button type="button" className="btn btn-sm btn-soft" onClick={() => setItems((prev) => [...prev, newItem()])}>
                <Plus size={14} />
                افزودن قلم
              </button>
            </div>
          </div>
        </div>
      </Modal>
    </div>
  );
}
