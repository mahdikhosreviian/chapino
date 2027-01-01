import { useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, FileClock, MessageSquarePlus, RefreshCw, Send } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import {
  formatDateTime,
  formatQty,
  infoFor,
  orderStatusOptions,
  toFaDigits,
  toman,
} from "../../api/labels";
import type { CancellationRequest, OrderDetail, OrderNote } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  EmptyState,
  ErrorBlock,
  Field,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  Modal,
  Spinner,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { DataTable, DetailTitle, ErrorNotice, ReasonDialog, Section, type Column } from "../../components/kit";
import { useToast } from "../../components/toast";

type TabId = "overview" | "items" | "history" | "notes" | "cancellations" | "revisions";

export function StaffOrderDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();

  const query = useQuery<OrderDetail>({
    queryKey: ["staff-order", id],
    queryFn: () => apiFetch<OrderDetail>(`/orders/admin/${id}/`),
    enabled: Boolean(id),
  });

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-order", id] });
    await queryClient.invalidateQueries({ queryKey: ["staff-orders"] });
  };

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/orders"
        title={query.data ? `سفارش ${toFaDigits(query.data.order_number)}` : "جزئیات سفارش"}
        subtitle={query.data ? `${infoFor("order", query.data.status).label} · نسخه ${toFaDigits(query.data.current_revision_number)}` : undefined}
        badges={query.data ? <StatusBadge kind="order" value={query.data.status} /> : undefined}
        actions={
          <button type="button" className="btn btn-sm btn-soft" onClick={() => void refresh()}>
            <RefreshCw size={14} />
            تازه‌سازی
          </button>
        }
      />

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError || !query.data ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <OrderBody order={query.data} onChanged={refresh} can={hasPermission} toast={toast} />
      )}
    </div>
  );
}

function OrderBody({
  order,
  onChanged,
  can,
  toast,
}: {
  order: OrderDetail;
  onChanged: () => Promise<void>;
  can: (permission: string) => boolean;
  toast: ReturnType<typeof useToast>;
}) {
  const [tab, setTab] = useState<TabId>("overview");
  const [transitionOpen, setTransitionOpen] = useState(false);
  const [revisionOpen, setRevisionOpen] = useState(false);
  const [targetStatus, setTargetStatus] = useState("");
  const [reason, setReason] = useState("");
  const [revReason, setRevReason] = useState("");
  const [newQuote, setNewQuote] = useState("");
  const [revFulfillment, setRevFulfillment] = useState("");
  const [newAddressId, setNewAddressId] = useState("");
  const [contactJson, setContactJson] = useState("");
  const [addressJson, setAddressJson] = useState("");
  const [noteVisibility, setNoteVisibility] = useState("internal");
  const [noteBody, setNoteBody] = useState("");
  const [cancelCreateOpen, setCancelCreateOpen] = useState(false);
  const [decision, setDecision] = useState<{ request: CancellationRequest; kind: "approve" | "reject" | "withdraw" } | null>(null);
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const submitTransition = () => {
    const next: Record<string, string> = {};
    if (!targetStatus) next.target_status = "وضعیت مقصد الزامی است.";
    if (!reason.trim()) next.reason = "دلیل تغییر وضعیت الزامی است.";
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    transitionMutation.mutate();
  };

  const transitionMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/orders/admin/${order.id}/transition/`, {
        method: "POST",
        idempotency: true,
        body: {
          request_id: newKey(),
          target_status: targetStatus,
          expected_status: order.status,
          expected_revision: order.current_revision_number,
          reason: reason.trim(),
        },
      }),
    onSuccess: async () => {
      toast.success("وضعیت سفارش به‌روزرسانی شد.");
      setTransitionOpen(false);
      setTargetStatus("");
      setReason("");
      await onChanged();
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const submitRevision = () => {
    const next: Record<string, string> = {};
    if (!revReason.trim()) next.change_reason = "دلیل تغییر الزامی است.";
    for (const [key, value] of [
      ["contact", contactJson],
      ["address", addressJson],
    ] as const) {
      if (!value.trim()) continue;
      try {
        JSON.parse(value.trim());
      } catch {
        next[key] = key === "contact" ? "اطلاعات تماس باید JSON معتبر باشد." : "نشانی باید JSON معتبر باشد.";
      }
    }
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    setFormError(null);
    revisionMutation.mutate();
  };

  const revisionMutation = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        request_id: newKey(),
        expected_revision: order.current_revision_number,
        change_reason: revReason.trim(),
      };
      if (newQuote.trim()) body.new_quote = newQuote.trim();
      if (revFulfillment) body.fulfillment_mode = revFulfillment;
      if (newAddressId.trim()) body.address_id = newAddressId.trim();
      if (contactJson.trim()) body.contact = JSON.parse(contactJson.trim()) as unknown;
      if (addressJson.trim()) body.address = JSON.parse(addressJson.trim()) as unknown;
      return apiFetch(`/orders/admin/${order.id}/revisions/`, { method: "POST", body, idempotency: true });
    },
    onSuccess: async () => {
      toast.success("نسخه جدید سفارش ثبت شد.");
      setRevisionOpen(false);
      setRevReason("");
      setNewQuote("");
      setNewAddressId("");
      setContactJson("");
      setAddressJson("");
      setRevFulfillment("");
      await onChanged();
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const noteMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/orders/admin/${order.id}/notes/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey(), visibility: noteVisibility, body: noteBody.trim() },
      }),
    onSuccess: async () => {
      toast.success("یادداشت ثبت شد.");
      setNoteBody("");
      await onChanged();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const cancelCreateMutation = useMutation({
    mutationFn: (text: string) =>
      apiFetch(`/orders/admin/${order.id}/cancellation-requests/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey(), reason: text },
      }),
    onSuccess: async () => {
      toast.success("درخواست لغو ثبت شد.");
      setCancelCreateOpen(false);
      await onChanged();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const cancelDecisionMutation = useMutation({
    mutationFn: ({ request, kind, text }: { request: CancellationRequest; kind: "approve" | "reject" | "withdraw"; text: string }) => {
      const body: Record<string, unknown> = { request_id: newKey() };
      if (kind === "withdraw") {
        if (text) body.reason = text;
      } else {
        body.decision_reason = text;
      }
      return apiFetch(`/orders/admin/${order.id}/cancellation-requests/${request.id}/${kind}/`, {
        method: "POST",
        idempotency: true,
        body,
      });
    },
    onSuccess: async () => {
      toast.success("درخواست لغو بررسی شد.");
      setDecision(null);
      await onChanged();
    },
    onError: (error) => {
      toast.error(faErrorMessage(error));
      setDecision(null);
    },
  });

  const canTransition = can("orders.change_orderstatus");
  const canRevise = can("orders.revise_order");
  const canNote = can("orders.add_ordernote");
  const canCancelRequest = can("orders.request_order_cancellation");
  const canReviewCancel = can("orders.review_order_cancellation");

  const noteColumns: Column<OrderNote>[] = [
    { key: "visibility", header: "نمایان", render: (row) => <StatusBadge kind="note_visibility" value={row.visibility} dot={false} /> },
    { key: "body", header: "متن", render: (row) => <div style={{ whiteSpace: "pre-wrap" }}>{row.body}</div> },
    { key: "author", header: "نویسنده", render: (row) => <span className="mono small">{row.author_id ? `${row.author_id.slice(0, 8)}…` : "—"}</span> },
    { key: "created", header: "زمان", render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span> },
  ];

  const tabs = [
    { id: "overview", label: "نمای کلی" },
    { id: "items", label: "اقلام", count: order.items.length },
    { id: "history", label: "تاریخچه وضعیت", count: order.status_history.length },
    { id: "notes", label: "یادداشت‌ها", count: order.notes.length },
    { id: "cancellations", label: "لغو", count: order.cancellation_requests.length },
    { id: "revisions", label: "نسخه‌ها", count: order.revisions?.length ?? 0 },
  ];

  return (
    <div className="stack">
      <div className="btn-row" style={{ flexWrap: "wrap" }}>
        {canTransition && (
          <button type="button" className="btn btn-primary btn-sm" onClick={() => { setFormError(null); setErrors({}); setTransitionOpen(true); }}>
            <Send size={15} />
            تغییر وضعیت
          </button>
        )}
        {canRevise && (
          <button type="button" className="btn btn-soft btn-sm" onClick={() => { setFormError(null); setErrors({}); setRevisionOpen(true); }}>
            <FileClock size={15} />
            ثبت نسخه جدید
          </button>
        )}
        {canCancelRequest && (
          <button type="button" className="btn btn-soft btn-sm" onClick={() => setCancelCreateOpen(true)}>
            <Ban size={15} />
            ثبت درخواست لغو
          </button>
        )}
      </div>

      <Tabs tabs={tabs} active={tab} onChange={(next) => setTab(next as TabId)} />

      {tab === "overview" && (
        <div className="stack">
          <Section title="اطلاعات سفارش">
            <KeyValue
              columns={3}
              items={[
                { label: "شماره سفارش", value: <span className="mono">{toFaDigits(order.order_number)}</span> },
                { label: "وضعیت", value: <StatusBadge kind="order" value={order.status} /> },
                { label: "کانال", value: <StatusBadge kind="channel" value={order.channel} dot={false} /> },
                { label: "نحوه تحویل", value: <StatusBadge kind="fulfillment" value={order.fulfillment_mode} dot={false} /> },
                { label: "جمع جزء", value: <span className="mono">{toman(order.subtotal_toman)}</span> },
                { label: "تعدیلات", value: <span className="mono">{toman(order.adjustments_total_toman)}</span> },
                { label: "مبلغ کل", value: <span className="mono strong">{toman(order.grand_total_toman)}</span> },
                { label: "نسخه فعلی", value: <span className="mono">{toFaDigits(order.current_revision_number)}</span> },
                { label: "شناسه مشتری", value: <span className="mono small ltr">{order.customer_id ?? "—"}</span> },
                { label: "ثبت‌شده در", value: formatDateTime(order.created_at) },
                { label: "تأیید شده در", value: formatDateTime(order.confirmed_at) },
                { label: "لغو شده در", value: formatDateTime(order.cancelled_at) },
              ]}
            />
          </Section>

          {(order.on_hold_reason || order.cancellation_reason) && (
            <Alert tone="warn">
              {order.on_hold_reason && <div>دلیل توقف: {order.on_hold_reason}</div>}
              {order.cancellation_reason && <div>دلیل لغو: {order.cancellation_reason}</div>}
            </Alert>
          )}

          <div className="grid-2">
            <Section title="اطلاعات تماس">
              {order.contact ? (
                <KeyValue
                  columns={1}
                  items={[
                    { label: "نام گیرنده", value: order.contact.receiver_name },
                    { label: "تلفن", value: <span className="ltr">{order.contact.phone}</span> },
                    { label: "ایمیل", value: <span className="ltr">{order.contact.email || "—"}</span> },
                  ]}
                />
              ) : (
                <p className="small muted">اطلاعات تماس ثبت نشده است.</p>
              )}
            </Section>
            <Section title="نشانی تحویل">
              {order.address ? (
                <div className="stack-sm small" style={{ lineHeight: 2 }}>
                  <div>
                    {order.address.receiver_name} — <span className="ltr">{order.address.receiver_phone}</span>
                  </div>
                  <div>
                    {order.address.province}، {order.address.city} — کد پستی <span className="ltr">{order.address.postal_code}</span>
                  </div>
                  <div>{order.address.address_line}</div>
                </div>
              ) : (
                <p className="small muted">نشانی ثبت نشده است.</p>
              )}
            </Section>
          </div>
        </div>
      )}

      {tab === "items" && (
        <Section title="اقلام سفارش" subtitle="Snapshot مالی اقلام؛ مبالغ از سرور خوانده می‌شود.">
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>ردیف</th>
                  <th>نوع</th>
                  <th>شرح</th>
                  <th>تعداد</th>
                  <th>جمع ردیف</th>
                  <th>جزئیات</th>
                </tr>
              </thead>
              <tbody>
                {order.items.map((item) => (
                  <tr key={`${item.line_number}-${item.target_reference ?? ""}`}>
                    <td className="mono">{toFaDigits(item.line_number)}</td>
                    <td>{item.kind}</td>
                    <td>
                      <div>{item.target_name ?? "—"}</div>
                      <div className="small muted mono">{item.target_reference ?? ""}</div>
                    </td>
                    <td className="mono">{formatQty(item.quantity)}</td>
                    <td className="mono">{toman(item.line_total_toman)}</td>
                    <td>
                      <JsonDetails value={item} />
                    </td>
                  </tr>
                ))}
                {order.items.length === 0 && (
                  <tr>
                    <td colSpan={6}><EmptyState title="قلمی ثبت نشده است" /></td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {tab === "history" && (
        <Section title="تاریخچه وضعیت">
          <DataTable
            rows={order.status_history}
            rowKey={(_, index) => String(index)}
            columns={[
              { key: "seq", header: "گام", render: (row) => <span className="mono">{toFaDigits(String(row.sequence ?? "—"))}</span> },
              { key: "from", header: "از", render: (row) => <StatusBadge kind="order" value={row.from_status as string} dot={false} /> },
              { key: "to", header: "به", render: (row) => <StatusBadge kind="order" value={row.to_status as string} dot={false} /> },
              { key: "reason", header: "دلیل", render: (row) => String(row.reason ?? "—") },
              { key: "actor", header: "انجام‌دهنده", render: (row) => <span className="mono small">{String(row.actor_id ?? row.system_actor ?? "—")}</span> },
              { key: "at", header: "زمان", render: (row) => <span className="small muted">{formatDateTime(row.created_at as string)}</span> },
            ]}
          />
        </Section>
      )}

      {tab === "notes" && (
        <Section title="یادداشت‌های سفارش">
          {canNote && (
            <div className="stack" style={{ marginBottom: 16 }}>
              <div className="form-grid">
                <Field label="نمایان برای" htmlFor="order-note-vis">
                  <select id="order-note-vis" className="select" value={noteVisibility} onChange={(event) => setNoteVisibility(event.target.value)}>
                    <option value="internal">داخلی (فقط کارکنان)</option>
                    <option value="customer_visible">قابل مشاهده مشتری</option>
                  </select>
                </Field>
                <Field label="متن یادداشت" htmlFor="order-note-body" required className="span-2">
                  <textarea id="order-note-body" className="textarea" rows={2} value={noteBody} onChange={(event) => setNoteBody(event.target.value)} />
                </Field>
              </div>
              <div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={!noteBody.trim() || noteMutation.isPending}
                  onClick={() => noteMutation.mutate()}
                >
                  {noteMutation.isPending ? <Spinner /> : <MessageSquarePlus size={15} />}
                  افزودن یادداشت
                </button>
              </div>
            </div>
          )}
          <DataTable rows={order.notes} columns={noteColumns} rowKey={(row) => row.id} emptyTitle="یادداشتی ثبت نشده است" />
        </Section>
      )}

      {tab === "cancellations" && (
        <Section
          title="درخواست‌های لغو"
          subtitle="بررسی و تصمیم‌گیری درباره درخواست‌های لغو ثبت‌شده برای این سفارش."
        >
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>وضعیت</th>
                  <th>دلیل</th>
                  <th>تصمیم</th>
                  <th>ثبت</th>
                  <th>عملیات</th>
                </tr>
              </thead>
              <tbody>
                {order.cancellation_requests.map((request) => (
                  <tr key={request.id}>
                    <td><StatusBadge kind="cancellation" value={request.status} /></td>
                    <td>{request.reason}</td>
                    <td>{request.decision_reason || "—"}</td>
                    <td className="small muted">{formatDateTime(request.created_at)}</td>
                    <td>
                      <div className="btn-row">
                        {request.status === "pending" && canReviewCancel && (
                          <>
                            <button type="button" className="btn btn-sm btn-soft" onClick={() => setDecision({ request, kind: "approve" })}>
                              تأیید لغو
                            </button>
                            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setDecision({ request, kind: "reject" })}>
                              رد درخواست
                            </button>
                          </>
                        )}
                        {request.status === "pending" && canCancelRequest && (
                          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setDecision({ request, kind: "withdraw" })}>
                            پس‌گرفتن
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {order.cancellation_requests.length === 0 && (
                  <tr>
                    <td colSpan={5}><EmptyState title="درخواست لغوی وجود ندارد" /></td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {tab === "revisions" && (
        <Section title="نسخه‌های سفارش">
          <DataTable
            rows={order.revisions ?? []}
            rowKey={(row, index) => String(row.revision_number ?? index)}
            emptyTitle="نسخه‌ای ثبت نشده است"
            columns={[
              { key: "rev", header: "نسخه", render: (row) => <span className="mono">{toFaDigits(String(row.revision_number ?? "—"))}</span> },
              { key: "type", header: "نوع", render: (row) => String(row.revision_type ?? "—") },
              { key: "reason", header: "دلیل تغییر", render: (row) => String(row.change_reason ?? "—") },
              { key: "fulfillment", header: "تحویل", render: (row) => String(row.fulfillment_mode ?? "—") },
              { key: "at", header: "زمان", render: (row) => <span className="small muted">{formatDateTime(row.created_at as string)}</span> },
              { key: "diff", header: "تفاوت", render: (row) => <JsonDetails value={row.diff} /> },
            ]}
          />
        </Section>
      )}

      <Modal
        open={transitionOpen}
        title="تغییر وضعیت سفارش"
        onClose={() => setTransitionOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setTransitionOpen(false)} disabled={transitionMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={submitTransition} disabled={transitionMutation.isPending}>
              {transitionMutation.isPending && <Spinner />}
              اعمال وضعیت
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Alert tone="info">
            وضعیت فعلی: <StatusBadge kind="order" value={order.status} /> — نسخه <span className="mono">{toFaDigits(order.current_revision_number)}</span>.
            گذارهای مجاز توسط سرور اعتبارسنجی می‌شوند (fail-closed).
          </Alert>
          <Field label="وضعیت مقصد" htmlFor="transition-target" required error={errors.target_status}>
            <select id="transition-target" className="select" value={targetStatus} onChange={(event) => { setTargetStatus(event.target.value); if (errors.target_status) setErrors((prev) => ({ ...prev, target_status: "" })); }}>
              <option value="">انتخاب کنید…</option>
              {orderStatusOptions().map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </Field>
          <Field label="دلیل تغییر وضعیت" htmlFor="transition-reason" required error={errors.reason}>
            <textarea id="transition-reason" className="textarea" rows={3} maxLength={2000} value={reason} onChange={(event) => { setReason(event.target.value); if (errors.reason) setErrors((prev) => ({ ...prev, reason: "" })); }} />
          </Field>
        </div>
      </Modal>

      <Modal
        open={revisionOpen}
        title="ثبت نسخه جدید سفارش"
        size="lg"
        onClose={() => setRevisionOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setRevisionOpen(false)} disabled={revisionMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={submitRevision} disabled={revisionMutation.isPending}>
              {revisionMutation.isPending && <Spinner />}
              ثبت نسخه
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <div className="form-grid">
            <Field label="دلیل تغییر" htmlFor="revision-reason" required error={errors.change_reason} className="span-2">
              <textarea id="revision-reason" className="textarea" rows={2} maxLength={2000} value={revReason} onChange={(event) => { setRevReason(event.target.value); if (errors.change_reason) setErrors((prev) => ({ ...prev, change_reason: "" })); }} />
            </Field>
            <Field label="پیش‌فاکتور جدید (UUID)" htmlFor="revision-quote" hint="اختیاری">
              <input id="revision-quote" className="input mono ltr" value={newQuote} onChange={(event) => setNewQuote(event.target.value)} />
            </Field>
            <Field label="نحوه تحویل" htmlFor="revision-fulfillment">
              <select id="revision-fulfillment" className="select" value={revFulfillment} onChange={(event) => setRevFulfillment(event.target.value)}>
                <option value="">بدون تغییر</option>
                <option value="delivery">ارسال</option>
                <option value="pickup">تحویل حضوری</option>
              </select>
            </Field>
            <Field label="شناسه نشانی" htmlFor="revision-address-id" hint="اختیاری">
              <input id="revision-address-id" className="input mono ltr" value={newAddressId} onChange={(event) => setNewAddressId(event.target.value)} />
            </Field>
            <Field label="اطلاعات تماس (JSON)" htmlFor="revision-contact" error={errors.contact} hint='مثال: {"receiver_name":"...","phone":"...","email":"..."}'>
              <textarea id="revision-contact" className="textarea ltr" rows={2} value={contactJson} onChange={(event) => setContactJson(event.target.value)} dir="ltr" />
            </Field>
            <Field label="نشانی جدید (JSON)" htmlFor="revision-address" error={errors.address} className="span-2" hint="شامل receiver_name، receiver_phone، province، city، postal_code و address_line">
              <textarea id="revision-address" className="textarea ltr" rows={2} value={addressJson} onChange={(event) => setAddressJson(event.target.value)} dir="ltr" />
            </Field>
          </div>
        </div>
      </Modal>

      <ReasonDialog
        open={cancelCreateOpen}
        title="ثبت درخواست لغو سفارش"
        description="درخواست لغو با وضعیت «در انتظار بررسی» ثبت می‌شود و پس از تصمیم کارشناس مجاز اعمال خواهد شد."
        label="دلیل درخواست لغو"
        confirmLabel="ثبت درخواست"
        danger
        loading={cancelCreateMutation.isPending}
        onClose={() => setCancelCreateOpen(false)}
        onSubmit={(text) => cancelCreateMutation.mutate(text)}
      />

      {decision && (
        <ReasonDialog
          open
          title={decision.kind === "approve" ? "تأیید درخواست لغو" : decision.kind === "reject" ? "رد درخواست لغو" : "پس‌گرفتن درخواست لغو"}
          description={`دلیل ثبت‌شده: ${decision.request.reason}`}
          label={decision.kind === "withdraw" ? "دلیل پس‌گرفتن (اختیاری)" : "دلیل تصمیم"}
          required={decision.kind !== "withdraw"}
          confirmLabel={decision.kind === "approve" ? "تأیید لغو" : decision.kind === "reject" ? "رد درخواست" : "پس‌گرفتن"}
          danger={decision.kind === "approve"}
          loading={cancelDecisionMutation.isPending}
          onClose={() => setDecision(null)}
          onSubmit={(text) => cancelDecisionMutation.mutate({ request: decision.request, kind: decision.kind, text })}
        />
      )}
    </div>
  );
}
