import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, PackagePlus, ReceiptText } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { formatDateTime, toFaDigits, toman } from "../../api/labels";
import type {
  CustomerAddress,
  OrderDetail,
  Paginated,
  QuoteDetail,
  QuoteLine,
} from "../../api/types";
import {
  Alert,
  EmptyState,
  Field,
  JsonDetails,
  KeyValue,
  Modal,
  SmartDataView,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import { DetailTitle, ErrorNotice, QueryState, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

export function CustomerQuoteDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [convertOpen, setConvertOpen] = useState(false);
  const [addressId, setAddressId] = useState("");
  const [receiverName, setReceiverName] = useState("");
  const [receiverPhone, setReceiverPhone] = useState("");
  const [receiverEmail, setReceiverEmail] = useState("");
  const [contactError, setContactError] = useState<unknown>(null);
  const [contactLocalErrors, setContactLocalErrors] = useState<Record<string, string>>({});

  const quoteQuery = useQuery<QuoteDetail>({
    queryKey: ["customer", "quote", id],
    queryFn: () => apiFetch(`/pricing/quotes/${id}/`),
    enabled: Boolean(id),
  });

  const addressesQuery = useQuery<Paginated<CustomerAddress>>({
    queryKey: ["customer", "addresses", "convert"],
    queryFn: () => apiFetch("/customers/me/addresses/", { query: { page: 1 } }),
    enabled: convertOpen,
  });

  const invalidate = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["customer", "quote", id] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "quotes"] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "orders"] }),
    ]);

  const acceptMutation = useMutation({
    mutationFn: () =>
      apiFetch<QuoteDetail>(`/pricing/quotes/${id}/accept/`, {
        method: "POST",
        body: { request_id: newKey() },
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("پیش‌فاکتور پذیرفته شد. اکنون می‌توانید آن را به سفارش تبدیل کنید.");
      await invalidate();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const convertMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<OrderDetail>("/orders/from-quote/", {
        method: "POST",
        body,
        idempotency: true,
      }),
    onSuccess: async (order) => {
      toast.success("سفارش با موفقیت ایجاد شد.");
      setConvertOpen(false);
      await invalidate();
      navigate(`/app/orders/${order.id}`);
    },
    onError: (error) => {
      setContactError(error);
      setContactLocalErrors(fieldErrors(error));
    },
  });

  const submitConvert = () => {
    const errors: Record<string, string> = {};
    const name = receiverName.trim();
    const phone = receiverPhone.trim();
    const email = receiverEmail.trim();
    if (name || phone || email) {
      if (!name) errors.receiver_name = "نام گیرنده را وارد کنید.";
      if (!phone) errors.phone = "شماره تماس گیرنده را وارد کنید.";
    }
    if (Object.keys(errors).length > 0) {
      setContactLocalErrors(errors);
      return;
    }
    setContactError(null);
    setContactLocalErrors({});
    const body: Record<string, unknown> = { quote: id, request_id: newKey() };
    if (addressId) body.address_id = addressId;
    if (name || phone || email) {
      body.contact = { receiver_name: name, phone, email };
    }
    convertMutation.mutate(body);
  };

  return (
    <QueryState query={quoteQuery} loadingLabel="در حال دریافت پیش‌فاکتور…">
      {(quote) => {
        const canAccept = quote.status === "issued";
        const canConvert = quote.status === "accepted";
        const addresses = addressesQuery.data?.results ?? [];

        return (
          <div className="stack-lg">
            <DetailTitle
              backTo="/app/quotes"
              backLabel="بازگشت به پیش‌فاکتورها"
              title={<span className="mono">{quote.quote_number}</span>}
              badges={<StatusBadge kind="quote" value={quote.status} />}
              subtitle={`اعتبار از ${formatDateTime(quote.valid_from)} تا ${formatDateTime(quote.valid_until)}`}
              actions={
                <>
                  {canAccept && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => acceptMutation.mutate()}
                      disabled={acceptMutation.isPending}
                    >
                      {acceptMutation.isPending ? <Spinner /> : <CheckCircle2 size={16} />}
                      پذیرش پیش‌فاکتور
                    </button>
                  )}
                  {canConvert && (
                    <button type="button" className="btn btn-primary" onClick={() => setConvertOpen(true)}>
                      <PackagePlus size={16} />
                      تبدیل به سفارش
                    </button>
                  )}
                  {quote.status === "accepted" && (
                    <Link to="/app/orders" className="btn btn-soft">
                      مشاهده سفارش‌ها
                    </Link>
                  )}
                </>
              }
            />

            {quote.status === "superseded" && (
              <Alert tone="warn" title="این پیش‌فاکتور جایگزین شده است">
                پیش‌فاکتور جدیدتری صادر شده است؛ لطفاً نسخه جدید را از فهرست پیش‌فاکتورها بررسی کنید.
              </Alert>
            )}
            {quote.status === "cancelled" && (
              <Alert tone="danger" title="این پیش‌فاکتور لغو شده است">
                امکان پذیرش یا تبدیل به سفارش برای این پیش‌فاکتور وجود ندارد.
              </Alert>
            )}
            {canAccept && (
              <Alert tone="info" title="پذیرش پیش‌فاکتور به معنای تأیید مبلغ و شرایط است">
                پس از پذیرش، می‌توانید این پیش‌فاکتور را به سفارش تبدیل کنید. مبالغ این پیش‌فاکتور به‌عنوان
                تصویر مالی تغییرناپذیر در سفارش ثبت می‌شود.
              </Alert>
            )}

            <Section title="خلاصه مالی">
              <KeyValue
                columns={3}
                items={[
                  { label: "جمع جزء", value: <span className="mono">{toman(quote.subtotal_toman)}</span> },
                  { label: "تعدیلات", value: <span className="mono">{toman(quote.adjustments_total_toman)}</span> },
                  { label: "مبلغ کل", value: <strong className="mono">{toman(quote.grand_total_toman)}</strong> },
                  { label: "واحد پول", value: quote.currency },
                  { label: "تاریخ صدور", value: formatDateTime(quote.created_at) },
                  { label: "زمان پذیرش", value: formatDateTime(quote.accepted_at) },
                ]}
              />
            </Section>

            <Section title="اقلام پیش‌فاکتور" subtitle="ریز اقلام و تعدیلات همان‌گونه که در تصویر مالی پیش‌فاکتور ثبت شده است.">
              {(quote.items ?? []).length === 0 ? (
                <EmptyState icon={ReceiptText} title="قلمی در این پیش‌فاکتور ثبت نشده است" />
              ) : (
                <div className="stack">
                  {(quote.items ?? []).map((line: QuoteLine, index: number) => (
                    <div className="panel panel-pad" key={line.id ?? `${line.line_number ?? index}-${index}`}>
                      <div className="row-between" style={{ flexWrap: "wrap", gap: 10 }}>
                        <div>
                          <strong>
                            ردیف {toFaDigits(line.line_number ?? index + 1)}
                            {line.item_kind || line.kind ? ` — ${String(line.item_kind ?? line.kind)}` : ""}
                          </strong>
                          <div className="small muted">
                            مقدار: <span className="mono">{String(line.quantity)}</span>
                          </div>
                        </div>
                        <strong className="mono">{toman(line.line_total_toman)}</strong>
                      </div>
                      {Array.isArray(line.components) && line.components.length > 0 && (
                        <div style={{ marginTop: 10 }}>
                          <div className="small muted" style={{ marginBottom: 4 }}>
                            اجزای محاسبه
                          </div>
                          <SmartDataView value={line.components} />
                        </div>
                      )}
                      {Array.isArray(line.adjustments) && line.adjustments.length > 0 && (
                        <div style={{ marginTop: 10 }}>
                          <div className="small muted" style={{ marginBottom: 4 }}>
                            تعدیلات
                          </div>
                          <SmartDataView value={line.adjustments} />
                        </div>
                      )}
                      {Boolean(line.visible_breakdown) && (
                        <div style={{ marginTop: 8 }}>
                          <JsonDetails value={line.visible_breakdown} summary="ریز نمایشی محاسبه" />
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Section>

            <Modal
              open={convertOpen}
              title="تبدیل پیش‌فاکتور به سفارش"
              onClose={() => setConvertOpen(false)}
              footer={
                <>
                  <button type="button" className="btn btn-ghost" onClick={() => setConvertOpen(false)} disabled={convertMutation.isPending}>
                    انصراف
                  </button>
                  <button type="button" className="btn btn-primary" onClick={submitConvert} disabled={convertMutation.isPending}>
                    {convertMutation.isPending && <Spinner />}
                    ایجاد سفارش
                  </button>
                </>
              }
            >
              <div className="stack">
                {contactError ? <ErrorNotice error={contactError} /> : null}
                <p className="small muted" style={{ margin: 0 }}>
                  می‌توانید یکی از نشانی‌های ذخیره‌شده خود را انتخاب کنید یا اطلاعات گیرنده را دستی وارد کنید.
                  اطلاعات تماس و نشانی در سفارش به‌صورت تصویر مالی ثبت می‌شود.
                </p>
                <Field
                  label="نشانی ذخیره‌شده"
                  htmlFor="convert-address"
                  hint={addressesQuery.isLoading ? "در حال بارگذاری نشانی‌ها…" : undefined}
                  error={contactLocalErrors.address_id}
                >
                  <select
                    id="convert-address"
                    className="select"
                    value={addressId}
                    onChange={(event) => setAddressId(event.target.value)}
                  >
                    <option value="">بدون انتخاب نشانی ذخیره‌شده</option>
                    {addresses.map((address) => (
                      <option key={address.id} value={address.id}>
                        {address.label || "نشانی"} — {address.province}، {address.city}، {address.address_line}
                      </option>
                    ))}
                  </select>
                </Field>
                <div className="form-grid">
                  <Field label="نام گیرنده" htmlFor="convert-name" error={contactLocalErrors.receiver_name}>
                    <input
                      id="convert-name"
                      className="input"
                      value={receiverName}
                      onChange={(event) => setReceiverName(event.target.value)}
                    />
                  </Field>
                  <Field label="شماره تماس گیرنده" htmlFor="convert-phone" error={contactLocalErrors.phone}>
                    <input
                      id="convert-phone"
                      className="input ltr"
                      dir="ltr"
                      value={receiverPhone}
                      onChange={(event) => setReceiverPhone(event.target.value)}
                    />
                  </Field>
                  <Field label="ایمیل گیرنده" htmlFor="convert-email" error={contactLocalErrors.email} className="span-2">
                    <input
                      id="convert-email"
                      className="input ltr"
                      dir="ltr"
                      type="email"
                      value={receiverEmail}
                      onChange={(event) => setReceiverEmail(event.target.value)}
                    />
                  </Field>
                </div>
              </div>
            </Modal>
          </div>
        );
      }}
    </QueryState>
  );
}
