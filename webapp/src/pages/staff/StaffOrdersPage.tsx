import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, normalizeToLatinDigits, optionsFor, toFaDigits, toman } from "../../api/labels";
import type { OrderDetail, StaffOrderSummary } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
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

export function StaffOrdersPage() {
  const { hasPermission } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [channel, setChannel] = useState("");
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounced(search);
  const [open, setOpen] = useState(false);

  const [quote, setQuote] = useState("");
  const [convertChannel, setConvertChannel] = useState("admin_created");
  const [fulfillment, setFulfillment] = useState("delivery");
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [addressId, setAddressId] = useState("");
  const [useNewAddress, setUseNewAddress] = useState(false);
  const [addressLine, setAddressLine] = useState("");
  const [province, setProvince] = useState("");
  const [city, setCity] = useState("");
  const [postalCode, setPostalCode] = useState("");
  const [addrReceiverName, setAddrReceiverName] = useState("");
  const [addrReceiverPhone, setAddrReceiverPhone] = useState("");
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = usePaginated<StaffOrderSummary>(
    ["staff-orders"],
    "/orders/admin/",
    { page, status: status || undefined, channel: channel || undefined, search: debouncedSearch.trim() || undefined, ordering: "-created_at" },
  );
  const rows = query.data?.results ?? [];

  const convertMutation = useMutation({
    mutationFn: async () => {
      const body: Record<string, unknown> = {
        request_id: newKey(),
        quote: quote.trim(),
        channel: convertChannel,
        fulfillment_mode: fulfillment,
      };
      if (contactName.trim() || contactPhone.trim() || contactEmail.trim()) {
        body.contact = {
          receiver_name: contactName.trim(),
          phone: contactPhone.trim(),
          email: contactEmail.trim() || undefined,
        };
      }
      if (useNewAddress) {
        body.address = {
          receiver_name: addrReceiverName.trim(),
          receiver_phone: addrReceiverPhone.trim(),
          province: province.trim(),
          city: city.trim(),
          postal_code: normalizeToLatinDigits(postalCode.trim()),
          address_line: addressLine.trim(),
        };
      } else if (addressId.trim()) {
        body.address_id = addressId.trim();
      }
      return apiFetch<OrderDetail>("/orders/admin/from-quote/", { method: "POST", body, idempotency: true });
    },
    onSuccess: (created) => {
      toast.success("سفارش از پیش‌فاکتور ایجاد شد.");
      setOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["staff-orders"] });
      navigate(`/console/orders/${created.id}`);
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const submitConvert = () => {
    const next: Record<string, string> = {};
    if (!quote.trim()) next.quote = "شناسه پیش‌فاکتور الزامی است.";
    if (useNewAddress) {
      if (!addrReceiverName.trim()) next.receiver_name = "نام گیرنده الزامی است.";
      if (!addrReceiverPhone.trim()) next.receiver_phone = "تلفن گیرنده الزامی است.";
      if (!province.trim()) next.province = "استان الزامی است.";
      if (!city.trim()) next.city = "شهر الزامی است.";
      if (!postalCode.trim()) next.postal_code = "کد پستی الزامی است.";
      if (!addressLine.trim()) next.address_line = "نشانی کامل الزامی است.";
    }
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    convertMutation.mutate();
  };

  const columns: Column<StaffOrderSummary>[] = [
    {
      key: "number",
      header: "شماره سفارش",
      render: (row) => (
        <Link to={`/console/orders/${row.id}`} className="strong mono ltr">
          {toFaDigits(row.order_number)}
        </Link>
      ),
    },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="order" value={row.status} /> },
    { key: "channel", header: "کانال", render: (row) => <StatusBadge kind="channel" value={row.channel} dot={false} /> },
    { key: "fulfillment", header: "تحویل", render: (row) => <StatusBadge kind="fulfillment" value={row.fulfillment_mode} dot={false} /> },
    { key: "total", header: "مبلغ کل", render: (row) => <span className="mono">{toman(row.grand_total_toman)}</span> },
    { key: "rev", header: "نسخه", render: (row) => <span className="mono">{toFaDigits(row.current_revision_number)}</span> },
    { key: "customer", header: "شناسه مشتری", render: (row) => <span className="mono small">{String(row.customer_id).slice(0, 8)}…</span> },
    { key: "created", header: "ثبت", render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="سفارش‌ها"
        subtitle="مدیریت سفارش‌های ثبت‌شده، تبدیل پیش‌فاکتور پذیرفته‌شده به سفارش، تغییر وضعیت و درخواست‌های لغو."
        actions={
          hasPermission("orders.add_order") ? (
            <button type="button" className="btn btn-primary" onClick={() => setOpen(true)}>
              <Plus size={16} />
              تبدیل پیش‌فاکتور به سفارش
            </button>
          ) : undefined
        }
      />

      <div className="filter-bar">
        <div className="field grow">
          <label className="field-label" htmlFor="staff-orders-search">جست‌وجو</label>
          <div style={{ position: "relative" }}>
            <Search size={15} style={{ position: "absolute", insetInlineStart: 12, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }} />
            <input
              id="staff-orders-search"
              className="input"
              style={{ paddingInlineStart: 34 }}
              placeholder="شماره سفارش، مشتری، …"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
          </div>
        </div>
        <div className="field">
          <label className="field-label" htmlFor="staff-orders-status">وضعیت</label>
          <select id="staff-orders-status" className="select" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("order").map((option) => (
              <option key={option.value} value={option.value}>{option.label}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label className="field-label" htmlFor="staff-orders-channel">کانال</label>
          <select id="staff-orders-channel" className="select" value={channel} onChange={(event) => { setChannel(event.target.value); setPage(1); }}>
            <option value="">همه کانال‌ها</option>
            {optionsFor("channel").map((option) => (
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
          <DataTable rows={rows} columns={columns} rowKey={(row) => row.id} emptyTitle="سفارشی یافت نشد" />
          <Pagination page={page} count={query.data?.count} hasNext={Boolean(query.data?.next)} hasPrevious={Boolean(query.data?.previous) || page > 1} onPage={setPage} />
        </>
      )}

      <Modal
        open={open}
        title="تبدیل پیش‌فاکتور به سفارش"
        size="lg"
        onClose={() => setOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)} disabled={convertMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={submitConvert} disabled={convertMutation.isPending}>
              {convertMutation.isPending && <Spinner />}
              ایجاد سفارش
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Alert tone="info">
            سفارش فقط از پیش‌فاکتور پذیرفته‌شده قابل ایجاد است. قیمت‌ها از snapshot پیش‌فاکتور روی سرور کپی می‌شوند و در این فرم قابل ویرایش نیستند.
          </Alert>
          <div className="form-grid">
            <Field label="شناسه پیش‌فاکتور (UUID)" htmlFor="convert-quote" required error={errors.quote}>
              <input id="convert-quote" className="input mono ltr" value={quote} onChange={(event) => setQuote(event.target.value)} placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" />
            </Field>
            <Field label="کانال ثبت" htmlFor="convert-channel" required>
              <select id="convert-channel" className="select" value={convertChannel} onChange={(event) => setConvertChannel(event.target.value)}>
                <option value="admin_created">ثبت توسط کارشناس</option>
                <option value="in_person">حضوری</option>
              </select>
            </Field>
            <Field label="نحوه تحویل" htmlFor="convert-fulfillment" required>
              <select id="convert-fulfillment" className="select" value={fulfillment} onChange={(event) => setFulfillment(event.target.value)}>
                <option value="delivery">ارسال</option>
                <option value="pickup">تحویل حضوری</option>
              </select>
            </Field>
            <Field label="نام گیرنده تماس" htmlFor="convert-contact-name" hint="اختیاری — در صورت خالی بودن از اطلاعات مشتری استفاده می‌شود.">
              <input id="convert-contact-name" className="input" value={contactName} onChange={(event) => setContactName(event.target.value)} />
            </Field>
            <Field label="تلفن تماس" htmlFor="convert-contact-phone">
              <input id="convert-contact-phone" className="input ltr" inputMode="tel" value={contactPhone} onChange={(event) => setContactPhone(event.target.value)} />
            </Field>
            <Field label="ایمیل تماس" htmlFor="convert-contact-email">
              <input id="convert-contact-email" className="input ltr" type="email" value={contactEmail} onChange={(event) => setContactEmail(event.target.value)} />
            </Field>
            <Field label="شناسه نشانی ذخیره‌شده مشتری" htmlFor="convert-address-id" error={errors.address_id} hint="اختیاری — یا نشانی جدید را وارد کنید.">
              <input id="convert-address-id" className="input mono ltr" value={addressId} onChange={(event) => setAddressId(event.target.value)} disabled={useNewAddress} />
            </Field>
            <div className="field span-2">
              <label className="checkbox-row">
                <input type="checkbox" checked={useNewAddress} onChange={(event) => setUseNewAddress(event.target.checked)} />
                <span>ثبت نشانی جدید همراه سفارش</span>
              </label>
            </div>
            {useNewAddress && (
              <>
                <Field label="نام گیرنده" htmlFor="convert-addr-name" required error={errors.receiver_name}>
                  <input id="convert-addr-name" className="input" value={addrReceiverName} onChange={(event) => setAddrReceiverName(event.target.value)} />
                </Field>
                <Field label="تلفن گیرنده" htmlFor="convert-addr-phone" required error={errors.receiver_phone}>
                  <input id="convert-addr-phone" className="input ltr" value={addrReceiverPhone} onChange={(event) => setAddrReceiverPhone(event.target.value)} />
                </Field>
                <Field label="استان" htmlFor="convert-addr-province" required error={errors.province}>
                  <input id="convert-addr-province" className="input" value={province} onChange={(event) => setProvince(event.target.value)} />
                </Field>
                <Field label="شهر" htmlFor="convert-addr-city" required error={errors.city}>
                  <input id="convert-addr-city" className="input" value={city} onChange={(event) => setCity(event.target.value)} />
                </Field>
                <Field label="کد پستی" htmlFor="convert-addr-postal" required error={errors.postal_code}>
                  <input id="convert-addr-postal" className="input ltr" value={postalCode} onChange={(event) => setPostalCode(event.target.value)} />
                </Field>
                <Field label="نشانی کامل" htmlFor="convert-addr-line" required error={errors.address_line} className="span-2">
                  <textarea id="convert-addr-line" className="textarea" rows={2} value={addressLine} onChange={(event) => setAddressLine(event.target.value)} />
                </Field>
              </>
            )}
          </div>
          <div className="small muted">
            <Badge tone="outline">Idempotency-Key</Badge> هنگام ثبت ارسال می‌شود تا ایجاد سفارش تکراری ممکن نباشد.{" "}
            {convertMutation.isError ? faErrorMessage(formError) : null}
          </div>
        </div>
      </Modal>
    </div>
  );
}
