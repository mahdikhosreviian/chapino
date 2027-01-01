import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeDollarSign, CheckCircle2, PackagePlus, PencilRuler, RefreshCw } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { formatDateTime, formatQty, normalizeToLatinDigits, toFaDigits, toman } from "../../api/labels";
import type { OrderDetail, StaffQuoteDetail } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  ConfirmDialog,
  ErrorBlock,
  Field,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  Modal,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import { DetailTitle, ErrorNotice, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

export function StaffQuoteDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();

  const [acceptOpen, setAcceptOpen] = useState(false);
  const [overrideOpen, setOverrideOpen] = useState(false);
  const [convertOpen, setConvertOpen] = useState(false);
  const [newTotal, setNewTotal] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [convertChannel, setConvertChannel] = useState("admin_created");
  const [fulfillment, setFulfillment] = useState("delivery");
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [addressId, setAddressId] = useState("");
  const [addressJson, setAddressJson] = useState("");
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = useQuery<StaffQuoteDetail>({
    queryKey: ["staff-quote", id],
    queryFn: () => apiFetch<StaffQuoteDetail>(`/pricing/admin/quotes/${id}/`),
    enabled: Boolean(id),
  });

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-quote", id] });
    await queryClient.invalidateQueries({ queryKey: ["staff-quotes"] });
  };

  const acceptMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/pricing/admin/quotes/${id}/accept/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey() },
      }),
    onSuccess: async () => {
      toast.success("پیش‌فاکتور از طرف مشتری پذیرفته شد.");
      setAcceptOpen(false);
      await refresh();
    },
    onError: (error) => {
      setFormError(error);
      toast.error(faErrorMessage(error));
      setAcceptOpen(false);
    },
  });

  const overrideMutation = useMutation({
    mutationFn: () => {
      const normalized = normalizeToLatinDigits(newTotal.trim()).replace(/,/g, "");
      const amount = Number(normalized);
      const requestId = newKey();
      return apiFetch(`/pricing/admin/quotes/${id}/override/`, {
        method: "POST",
        idempotency: requestId,
        body: {
          request_id: requestId,
          new_grand_total_toman: Math.trunc(amount),
          reason: overrideReason.trim(),
          expected_snapshot_hash: query.data?.snapshot_hash ?? "",
        },
      });
    },
    onSuccess: async () => {
      toast.success("اصلاح دستی قیمت ثبت شد.");
      setOverrideOpen(false);
      setNewTotal("");
      setOverrideReason("");
      await refresh();
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const convertMutation = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        request_id: newKey(),
        quote: id,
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
      if (addressId.trim()) body.address_id = addressId.trim();
      if (addressJson.trim()) body.address = JSON.parse(addressJson.trim()) as unknown;
      return apiFetch<OrderDetail>("/orders/admin/from-quote/", { method: "POST", idempotency: true, body });
    },
    onSuccess: (created) => {
      toast.success("سفارش ایجاد شد.");
      setConvertOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["staff-orders"] });
      navigate(`/console/orders/${created.id}`);
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const quote = query.data;
  const canAccept = hasPermission("pricing.change_pricequote");
  const canOverride = hasPermission("pricing.manual_override_pricequote");
  const canConvert = hasPermission("orders.convert_pricequote");

  const submitOverride = () => {
    const next: Record<string, string> = {};
    const normalized = normalizeToLatinDigits(newTotal.trim()).replace(/,/g, "");
    if (!/^\d+$/.test(normalized)) next.new_grand_total_toman = "مبلغ باید عدد صحیح غیرمنفی (تومان) باشد.";
    if (!overrideReason.trim()) next.reason = "دلیل اصلاح دستی الزامی است.";
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    overrideMutation.mutate();
  };

  const submitConvert = () => {
    const next: Record<string, string> = {};
    if (addressJson.trim()) {
      try {
        JSON.parse(addressJson.trim());
      } catch {
        next.address = "نشانی باید JSON معتبر باشد.";
      }
    }
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    convertMutation.mutate();
  };

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/quotes"
        title={quote ? `پیش‌فاکتور ${toFaDigits(quote.quote_number)}` : "جزئیات پیش‌فاکتور"}
        subtitle={quote ? `صدور: ${formatDateTime(quote.created_at)} · اعتبار تا ${formatDateTime(quote.valid_until)}` : undefined}
        badges={quote ? <StatusBadge kind="quote" value={quote.status} /> : undefined}
        actions={
          <>
            <button type="button" className="btn btn-sm btn-soft" onClick={() => void refresh()}>
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {quote && quote.status === "issued" && canOverride && (
              <button
                type="button"
                className="btn btn-sm btn-soft"
                onClick={() => { setFormError(null); setErrors({}); setNewTotal(String(quote.grand_total_toman)); setOverrideOpen(true); }}
              >
                <PencilRuler size={14} />
                اصلاح دستی مبلغ
              </button>
            )}
            {quote && quote.status === "issued" && canAccept && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setAcceptOpen(true)}>
                <CheckCircle2 size={14} />
                پذیرش از سوی مشتری
              </button>
            )}
            {quote && quote.status === "accepted" && canConvert && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => { setFormError(null); setErrors({}); setConvertOpen(true); }}>
                <PackagePlus size={14} />
                تبدیل به سفارش
              </button>
            )}
          </>
        }
      />

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError || !quote ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="stack">
          <Section title="اطلاعات پیش‌فاکتور">
            <KeyValue
              columns={3}
              items={[
                { label: "شماره پیش‌فاکتور", value: <span className="mono">{toFaDigits(quote.quote_number)}</span> },
                { label: "وضعیت", value: <StatusBadge kind="quote" value={quote.status} /> },
                { label: "شناسه مشتری", value: <span className="mono small ltr">{quote.customer_id}</span> },
                { label: "جمع جزء", value: <span className="mono">{toman(quote.subtotal_toman)}</span> },
                { label: "تعدیلات", value: <span className="mono">{toman(quote.adjustments_total_toman)}</span> },
                { label: "مبلغ کل", value: <span className="mono strong">{toman(quote.grand_total_toman)}</span> },
                { label: "کف مجاز قیمت", value: <span className="mono">{toman(quote.minimum_floor_toman)}</span> },
                { label: "پذیرفته‌شده در", value: formatDateTime(quote.accepted_at) },
                { label: "پذیرش‌کننده", value: quote.accepted_by_id ? <span className="mono small ltr">{quote.accepted_by_id}</span> : "—" },
                { label: "پیش‌فاکتور جایگزین‌شده", value: quote.supersedes_id ? <Link to={`/console/quotes/${quote.supersedes_id}`} className="small">مشاهده</Link> : "—" },
                { label: "صادرکننده", value: <span className="mono small ltr">{quote.created_by_id}</span> },
                { label: "Snapshot hash", value: <span className="mono small ltr" style={{ wordBreak: "break-all" }}>{quote.snapshot_hash}</span> },
              ]}
            />
          </Section>

          <Section title="اقلام پیش‌فاکتور" subtitle="مبالغ و تجزیه‌وتحلیل قابل مشاهده هر قلم از snapshot سرور.">
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>ردیف</th>
                    <th>نوع</th>
                    <th>شناسه محصول / سرویس</th>
                    <th>تعداد</th>
                    <th>جمع ردیف</th>
                    <th>جزئیات</th>
                  </tr>
                </thead>
                <tbody>
                  {quote.items.map((item, index) => (
                    <tr key={item.id ?? index}>
                      <td className="mono">{toFaDigits(item.line_number ?? index + 1)}</td>
                      <td>{String(item.item_kind ?? item.kind ?? "—")}</td>
                      <td className="mono small ltr">
                        {String(item.product_id ?? item.service_code_id ?? item.target_reference ?? "—")}
                      </td>
                      <td className="mono">{formatQty(item.quantity)}</td>
                      <td className="mono">{toman(item.line_total_toman)}</td>
                      <td><JsonDetails value={item} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          {quote.adjustments.length > 0 && (
            <Section title="تعدیلات">
              <JsonDetails value={quote.adjustments} summary="نمایش JSON تعدیلات" />
            </Section>
          )}

          <Alert tone="warn" icon={<BadgeDollarSign size={18} />} title="اصلاح دستی قیمت">
            اصلاح دستی مبلغ فقط با مجوز ویژه و ثبت دلیل انجام می‌شود و snapshot مالی جدید با hash زنجیره‌ای ثبت می‌گردد؛
            مبالغ قابل قبول باید از کف مجاز کمتر نباشد و توسط سرور بررسی می‌شود.
          </Alert>
        </div>
      )}

      <ConfirmDialog
        open={acceptOpen}
        title="پذیرش پیش‌فاکتور از سوی مشتری"
        message="این عملیات پیش‌فاکتور را با وضعیت «پذیرفته‌شده» ثبت می‌کند. پذیرش توسط مشتری به‌صورت رسمی قابل استناد است؛ در صورت نیاز به تأیید کتبی مشتری، از این گزینه استفاده کنید."
        confirmLabel="ثبت پذیرش"
        loading={acceptMutation.isPending}
        onConfirm={() => acceptMutation.mutate()}
        onClose={() => setAcceptOpen(false)}
      />

      <Modal
        open={overrideOpen}
        title="اصلاح دستی مبلغ پیش‌فاکتور"
        onClose={() => setOverrideOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setOverrideOpen(false)} disabled={overrideMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-accent" onClick={submitOverride} disabled={overrideMutation.isPending}>
              {overrideMutation.isPending && <Spinner />}
              ثبت اصلاح دستی
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Alert tone="warn">
            مبلغ کل فعلی: <span className="mono">{quote ? toman(quote.grand_total_toman) : "—"}</span> — کف مجاز:{" "}
            <span className="mono">{quote ? toman(quote.minimum_floor_toman) : "—"}</span>
            <br />
            snapshot hash: <span className="mono small ltr">{quote?.snapshot_hash}</span>
          </Alert>
          <Field label="مبلغ کل جدید (تومان)" htmlFor="override-total" required error={errors.new_grand_total_toman}>
            <input id="override-total" className="input mono ltr" inputMode="numeric" value={newTotal} onChange={(event) => setNewTotal(event.target.value)} />
          </Field>
          <Field label="دلیل اصلاح دستی" htmlFor="override-reason" required error={errors.reason}>
            <textarea id="override-reason" className="textarea" rows={3} value={overrideReason} onChange={(event) => setOverrideReason(event.target.value)} />
          </Field>
        </div>
      </Modal>

      <Modal
        open={convertOpen}
        title="تبدیل پیش‌فاکتور به سفارش"
        size="lg"
        onClose={() => setConvertOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setConvertOpen(false)} disabled={convertMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={submitConvert} disabled={convertMutation.isPending}>
              {convertMutation.isPending && <Spinner />}
              ایجاد سفارش
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <div className="form-grid">
            <Field label="کانال ثبت" htmlFor="q-convert-channel" required>
              <select id="q-convert-channel" className="select" value={convertChannel} onChange={(event) => setConvertChannel(event.target.value)}>
                <option value="admin_created">ثبت توسط کارشناس</option>
                <option value="in_person">حضوری</option>
              </select>
            </Field>
            <Field label="نحوه تحویل" htmlFor="q-convert-fulfillment" required>
              <select id="q-convert-fulfillment" className="select" value={fulfillment} onChange={(event) => setFulfillment(event.target.value)}>
                <option value="delivery">ارسال</option>
                <option value="pickup">تحویل حضوری</option>
              </select>
            </Field>
            <Field label="نام گیرنده تماس" htmlFor="q-convert-name">
              <input id="q-convert-name" className="input" value={contactName} onChange={(event) => setContactName(event.target.value)} />
            </Field>
            <Field label="تلفن تماس" htmlFor="q-convert-phone">
              <input id="q-convert-phone" className="input ltr" value={contactPhone} onChange={(event) => setContactPhone(event.target.value)} />
            </Field>
            <Field label="ایمیل تماس" htmlFor="q-convert-email">
              <input id="q-convert-email" className="input ltr" type="email" value={contactEmail} onChange={(event) => setContactEmail(event.target.value)} />
            </Field>
            <Field label="شناسه نشانی ذخیره‌شده (UUID)" htmlFor="q-convert-address-id">
              <input id="q-convert-address-id" className="input mono ltr" value={addressId} onChange={(event) => setAddressId(event.target.value)} />
            </Field>
            <Field label="نشانی جدید (JSON)" htmlFor="q-convert-address-json" error={errors.address} className="span-2" hint="شامل receiver_name، receiver_phone، province، city، postal_code و address_line">
              <textarea id="q-convert-address-json" className="textarea ltr" rows={2} dir="ltr" value={addressJson} onChange={(event) => setAddressJson(event.target.value)} />
            </Field>
          </div>
        </div>
      </Modal>
    </div>
  );
}
