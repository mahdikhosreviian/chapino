import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileCheck2, FileText, UploadCloud, XCircle } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { extractItems, usePaginated } from "../../api/hooks";
import { formatDateTime, infoFor, toFaDigits, toman } from "../../api/labels";
import type {
  CancellationRequest,
  DesignFile,
  OrderDetail,
  Paginated,
} from "../../api/types";
import {
  Alert,
  Badge,
  EmptyState,
  ErrorBlock,
  Field,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  Modal,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import {
  DetailTitle,
  ErrorNotice,
  QueryState,
  ReasonDialog,
  Section,
} from "../../components/kit";
import { useToast } from "../../components/toast";

interface InspectionIssue {
  id: string;
  code: string;
  severity: string;
  title: string;
  description?: string;
  status: string;
  resolution_note?: string;
}

interface Inspection {
  id: string;
  order_id: string;
  file_version_id: string;
  design_file_id: string;
  source: string;
  status: string;
  summary: string;
  checks?: unknown;
  issues?: InspectionIssue[];
  created_at: string;
}

interface ApprovalEvent {
  id: string;
  event_type: string;
  reason?: string;
  occurred_at?: string;
  created_at?: string;
}

interface FileApproval {
  id: string;
  order_id: string;
  design_file_id: string;
  file_version_id: string;
  file_version_number: number;
  file_checksum_sha256: string;
  approval_text: string;
  approved_at: string;
  status: string;
  revoked_at?: string | null;
  revocation_reason?: string;
  events?: ApprovalEvent[];
  created_at: string;
}

function visibleAmounts(list: unknown): Array<{ label: string; amount_toman: number }> {
  if (!Array.isArray(list)) return [];
  return list
    .filter((row): row is Record<string, unknown> => Boolean(row) && typeof row === "object")
    .map((row) => ({
      label: String(row.label ?? row.name ?? "—"),
      amount_toman: Number(row.amount_toman ?? 0),
    }));
}

export function CustomerOrderDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [cancelOpen, setCancelOpen] = useState(false);
  const [withdrawTarget, setWithdrawTarget] = useState<CancellationRequest | null>(null);
  const [approvalOpen, setApprovalOpen] = useState(false);
  const [fileVersion, setFileVersion] = useState("");
  const [approvalText, setApprovalText] = useState("");
  const [approvalError, setApprovalError] = useState<unknown>(null);
  const [approvalFieldErrors, setApprovalFieldErrors] = useState<Record<string, string>>({});

  const orderQuery = useQuery<OrderDetail>({
    queryKey: ["customer", "order", id],
    queryFn: () => apiFetch(`/orders/${id}/`),
    enabled: Boolean(id),
  });

  const filesQuery = usePaginated<DesignFile>(
    ["customer", "files", { order: id }],
    "/files/",
    { order: id, page: 1 },
    { enabled: Boolean(id) },
  );
  const inspectionsQuery = usePaginated<Inspection>(
    ["customer", "inspections", { order: id }],
    `/prepress/orders/${id}/inspections/`,
    { page: 1 },
    { enabled: Boolean(id) },
  );
  const approvalsQuery = useQuery<FileApproval[] | Paginated<FileApproval>>({
    queryKey: ["customer", "file-approvals", id],
    queryFn: () => apiFetch(`/prepress/orders/${id}/file-approvals/`),
    enabled: Boolean(id),
  });

  const allVersions = useMemo(() => {
    const files = extractItems<DesignFile>(filesQuery.data);
    return files.flatMap((file) =>
      (file.versions ?? []).map((version) => ({
        id: version.id,
        label: `${file.display_name} — نسخه ${toFaDigits(version.version_number)} (${version.original_filename})`,
      })),
    );
  }, [filesQuery.data]);

  const invalidateOrder = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["customer", "order", id] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "orders"] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "file-approvals", id] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "inspections", { order: id }] }),
    ]);

  const cancelMutation = useMutation({
    mutationFn: (reason: string) =>
      apiFetch(`/orders/${id}/cancellation-requests/`, {
        method: "POST",
        body: { reason, request_id: newKey() },
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("درخواست لغو ثبت شد و در انتظار بررسی کارشناس است.");
      setCancelOpen(false);
      await invalidateOrder();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const withdrawMutation = useMutation({
    mutationFn: ({ requestId, reason }: { requestId: string; reason: string }) =>
      apiFetch(`/orders/${id}/cancellation-requests/${requestId}/withdraw/`, {
        method: "POST",
        body: { reason: reason || undefined, request_id: newKey() },
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("درخواست لغو پس گرفته شد.");
      setWithdrawTarget(null);
      await invalidateOrder();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const approvalMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/prepress/orders/${id}/file-approvals/`, {
        method: "POST",
        body: { file_version: fileVersion, approval_text: approvalText.trim(), request_id: newKey() },
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("تأیید فایل ثبت شد.");
      setApprovalOpen(false);
      setApprovalText("");
      setFileVersion("");
      await invalidateOrder();
    },
    onError: (error) => {
      setApprovalError(error);
      setApprovalFieldErrors(fieldErrors(error));
    },
  });

  const submitApproval = () => {
    const errors: Record<string, string> = {};
    if (!fileVersion) errors.file_version = "نسخه فایل را انتخاب کنید.";
    if (!approvalText.trim()) errors.approval_text = "متن تأیید را وارد کنید.";
    if (Object.keys(errors).length > 0) {
      setApprovalFieldErrors(errors);
      return;
    }
    setApprovalError(null);
    setApprovalFieldErrors({});
    approvalMutation.mutate();
  };

  if (!id) return <ErrorBlock error={new Error("شناسه سفارش نامعتبر است.")} />;

  return (
    <QueryState query={orderQuery} loadingLabel="در حال دریافت سفارش…">
      {(order) => {
        const pendingRequest = (order.cancellation_requests ?? []).find((req) => req.status === "pending");
        const canRequestCancel =
          !pendingRequest &&
          !["cancelled", "refunded", "completed", "cancellation_requested", "rejected"].includes(order.status);
        const files = extractItems<DesignFile>(filesQuery.data);
        const inspections = inspectionsQuery.data?.results ?? [];
        const approvals = extractItems<FileApproval>(approvalsQuery.data);

        return (
          <div className="stack-lg">
            <DetailTitle
              backTo="/app/orders"
              title={<span className="mono">{order.order_number}</span>}
              badges={<StatusBadge kind="order" value={order.status} />}
              subtitle={`سفارش ثبت‌شده در ${formatDateTime(order.created_at)} — آخرین به‌روزرسانی ${formatDateTime(order.updated_at)}`}
              actions={
                <>
                  <Link to={`/app/files/upload?order=${order.id}`} className="btn btn-sm btn-soft">
                    <UploadCloud size={15} />
                    بارگذاری فایل
                  </Link>
                  {pendingRequest && (
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      onClick={() => setWithdrawTarget(pendingRequest)}
                    >
                      پس‌گرفتن درخواست لغو
                    </button>
                  )}
                  {canRequestCancel && (
                    <button type="button" className="btn btn-sm btn-accent" onClick={() => setCancelOpen(true)}>
                      <XCircle size={15} />
                      درخواست لغو سفارش
                    </button>
                  )}
                </>
              }
            />

            {order.status === "on_hold" && (
              <Alert tone="warn" title="سفارش در توقف موقت است">
                {order.on_hold_reason ? `دلیل توقف: ${order.on_hold_reason}` : "این سفارش توسط کارشناس به‌طور موقت متوقف شده است."}
              </Alert>
            )}
            {order.status === "cancelled" && (
              <Alert tone="danger" title="سفارش لغو شده است">
                {order.cancellation_reason ? `دلیل لغو: ${order.cancellation_reason}` : "این سفارش لغو شده است."}
              </Alert>
            )}

            <div className="split-2">
              <Section title="خلاصه مالی و تحویل">
                <KeyValue
                  columns={2}
                  items={[
                    { label: "جمع جزء", value: <span className="mono">{toman(order.subtotal_toman)}</span> },
                    { label: "تعدیلات", value: <span className="mono">{toman(order.adjustments_total_toman)}</span> },
                    { label: "مبلغ کل", value: <strong className="mono">{toman(order.grand_total_toman)}</strong> },
                    { label: "واحد پول", value: order.currency },
                    { label: "کانال ثبت", value: <StatusBadge kind="channel" value={order.channel} dot={false} /> },
                    { label: "نحوه تحویل", value: <StatusBadge kind="fulfillment" value={order.fulfillment_mode} dot={false} /> },
                    { label: "شماره ویرایش", value: toFaDigits(order.current_revision_number) },
                    { label: "زمان تأیید", value: formatDateTime(order.confirmed_at) },
                  ]}
                />
                {(order.contact || order.address) && (
                  <div style={{ marginTop: 16 }}>
                    <div className="pd-section-title">اطلاعات تحویل‌گیرنده</div>
                    <div className="grid-2">
                      {order.contact && (
                        <div className="note-card">
                          <strong>راه تماس</strong>
                          <div className="small">{order.contact.receiver_name}</div>
                          <div className="small mono">{toFaDigits(order.contact.phone)}</div>
                          {order.contact.email && <div className="small ltr">{order.contact.email}</div>}
                        </div>
                      )}
                      {order.address && (
                        <div className="note-card">
                          <strong>نشانی</strong>
                          <div className="small">
                            {order.address.province}، {order.address.city}، {order.address.address_line}
                          </div>
                          <div className="small muted">
                            کد پستی: <span className="mono">{toFaDigits(order.address.postal_code)}</span> — گیرنده:{" "}
                            {order.address.receiver_name} ({toFaDigits(order.address.receiver_phone)})
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </Section>

              <Section title="درخواست‌های لغو">
                {(order.cancellation_requests ?? []).length === 0 ? (
                  <EmptyState
                    icon={XCircle}
                    title="درخواست لغوی ثبت نشده است"
                    description="در صورت نیاز می‌توانید درخواست لغو ثبت کنید تا کارشناس بررسی کند."
                  />
                ) : (
                  <div className="stack-sm">
                    {(order.cancellation_requests ?? []).map((req) => (
                      <div className="note-card" key={req.id}>
                        <div className="row-between">
                          <StatusBadge kind="cancellation" value={req.status} />
                          <span className="small muted">{formatDateTime(req.created_at)}</span>
                        </div>
                        <div className="small" style={{ marginTop: 6 }}>
                          دلیل درخواست: {req.reason}
                        </div>
                        {req.decision_reason && (
                          <div className="small muted">تصمیم کارشناس: {req.decision_reason}</div>
                        )}
                        {req.reviewed_at && <div className="small muted">زمان بررسی: {formatDateTime(req.reviewed_at)}</div>}
                        {req.status === "pending" && (
                          <button
                            type="button"
                            className="btn btn-sm btn-ghost"
                            style={{ marginTop: 8 }}
                            onClick={() => setWithdrawTarget(req)}
                          >
                            پس‌گرفتن درخواست
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </Section>
            </div>

            <Section title="اقلام سفارش" subtitle="مبالغ نمایش‌داده‌شده از پیش‌فاکتور پذیرفته‌شده و سفارش رسمی می‌آید.">
              {(order.items ?? []).length === 0 ? (
                <EmptyState title="قلمی برای این سفارش ثبت نشده است" />
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>ردیف</th>
                        <th>شرح</th>
                        <th>مقدار</th>
                        <th>جمع ردیف</th>
                        <th>ریز محاسبه</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(order.items ?? []).map((item, index) => {
                        const components = visibleAmounts(item.components);
                        const adjustments = visibleAmounts(item.adjustments);
                        return (
                          <tr key={`${item.line_number}-${index}`}>
                            <td className="mono">{toFaDigits(item.line_number)}</td>
                            <td>
                              <div className="cell-main">{item.target_name ?? item.kind}</div>
                              <div className="cell-sub">
                                {item.target_kind} {item.target_reference ? `· ${item.target_reference}` : ""}
                              </div>
                            </td>
                            <td className="mono">
                              {item.quantity} {item.currency ?? ""}
                            </td>
                            <td className="mono">{toman(item.line_total_toman)}</td>
                            <td>
                              {components.length === 0 && adjustments.length === 0 ? (
                                <span className="muted">—</span>
                              ) : (
                                <details>
                                  <summary className="small" style={{ cursor: "pointer" }}>
                                    نمایش ریز اقلام
                                  </summary>
                                  <div className="stack-sm" style={{ marginTop: 8 }}>
                                    {components.map((part, partIndex) => (
                                      <div className="small row-between" key={`c-${partIndex}`}>
                                        <span>{part.label}</span>
                                        <span className="mono">{toman(part.amount_toman)}</span>
                                      </div>
                                    ))}
                                    {adjustments.map((part, partIndex) => (
                                      <div className="small row-between" key={`a-${partIndex}`}>
                                        <span>{part.label}</span>
                                        <span className="mono">{toman(part.amount_toman)}</span>
                                      </div>
                                    ))}
                                  </div>
                                </details>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Section>

            <div className="split-2">
              <Section title="یادداشت‌های قابل مشاهده" subtitle="یادداشت‌های داخلی کارکنان در این بخش نمایش داده نمی‌شوند.">
                {(order.notes ?? []).length === 0 ? (
                  <EmptyState icon={FileText} title="یادداشتی ثبت نشده است" />
                ) : (
                  <div className="stack-sm">
                    {(order.notes ?? []).map((note) => (
                      <div className="note-card" key={note.id}>
                        <div className="row-between">
                          <Badge tone="info">{infoFor("note_visibility", note.visibility).label}</Badge>
                          <span className="small muted">{formatDateTime(note.created_at)}</span>
                        </div>
                        <div style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>{note.body}</div>
                      </div>
                    ))}
                  </div>
                )}
              </Section>

              <Section title="تاریخچه وضعیت" subtitle="زمان‌بندی تغییر وضعیت‌های سفارش">
                {(order.status_history ?? []).length === 0 ? (
                  <EmptyState title="تاریخچه‌ای ثبت نشده است" />
                ) : (
                  <div className="timeline">
                    {(order.status_history ?? []).map((entry, index) => (
                      <div className="timeline-item" key={`${String(entry.sequence ?? index)}-${index}`}>
                        <span className="timeline-dot" />
                        <div className="timeline-body">
                          <div className="timeline-title">
                            {infoFor("order", String(entry.from_status ?? "")).label} ←{" "}
                            {infoFor("order", String(entry.to_status ?? "")).label}
                          </div>
                          <div className="timeline-meta">
                            {formatDateTime(String(entry.created_at ?? ""))}
                            {entry.reason ? ` — ${String(entry.reason)}` : ""}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Section>
            </div>

            <Section
              title="فایل‌های طراحی"
              subtitle="فایل‌های بارگذاری‌شده برای این سفارش"
              actions={
                <Link to={`/app/files/upload?order=${order.id}`} className="btn btn-sm btn-soft">
                  <UploadCloud size={15} />
                  بارگذاری فایل جدید
                </Link>
              }
            >
              {filesQuery.isLoading ? (
                <LoadingBlock />
              ) : filesQuery.isError ? (
                <ErrorBlock error={filesQuery.error} onRetry={() => void filesQuery.refetch()} />
              ) : files.length === 0 ? (
                <EmptyState
                  icon={FileText}
                  title="هنوز فایلی برای این سفارش بارگذاری نشده است"
                  description="پس از پرداخت و ورود سفارش به مرحله فایل، فایل طراحی را بارگذاری کنید."
                  action={
                    <Link to={`/app/files/upload?order=${order.id}`} className="btn btn-sm btn-primary">
                      شروع بارگذاری
                    </Link>
                  }
                />
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>نام فایل</th>
                        <th>نسخه فعلی</th>
                        <th>آخرین به‌روزرسانی</th>
                        <th>عملیات</th>
                      </tr>
                    </thead>
                    <tbody>
                      {files.map((file) => (
                        <tr key={file.id}>
                          <td className="cell-main">{file.display_name}</td>
                          <td className="mono">{toFaDigits(file.current_version_number)}</td>
                          <td className="small muted">{formatDateTime(file.updated_at)}</td>
                          <td>
                            <Link to={`/app/files/${file.id}`} className="btn btn-sm btn-soft">
                              مشاهده و دریافت
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Section>

            <Section title="بررسی پیش از چاپ و تأیید فایل" subtitle="نتیجه بررسی کارشناس و تأییدیه‌های ثبت‌شده روی نسخه‌های فایل">
              <div className="stack">
                <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                  <h3 className="pd-section-title" style={{ margin: 0 }}>
                    بررسی‌های پیش از چاپ
                  </h3>
                  <button
                    type="button"
                    className="btn btn-sm btn-soft"
                    onClick={() => {
                      setApprovalError(null);
                      setApprovalFieldErrors({});
                      setApprovalOpen(true);
                    }}
                    disabled={allVersions.length === 0}
                    title={allVersions.length === 0 ? "برای ثبت تأیید فایل ابتدا باید فایل بارگذاری شود." : undefined}
                  >
                    <FileCheck2 size={15} />
                    ثبت تأییدیه فایل
                  </button>
                </div>
                {inspectionsQuery.isLoading ? (
                  <LoadingBlock />
                ) : inspectionsQuery.isError ? (
                  <ErrorBlock error={inspectionsQuery.error} onRetry={() => void inspectionsQuery.refetch()} />
                ) : inspections.length === 0 ? (
                  <EmptyState title="بررسی پیش از چاپی ثبت نشده است" description="پس از بارگذاری فایل، کارشناس نتیجه بررسی را ثبت می‌کند." />
                ) : (
                  <div className="stack-sm">
                    {inspections.map((inspection) => (
                      <div className="note-card" key={inspection.id}>
                        <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                            <StatusBadge kind="inspection" value={inspection.status} />
                            <Badge tone="outline">منبع: {inspection.source}</Badge>
                          </div>
                          <span className="small muted">{formatDateTime(inspection.created_at)}</span>
                        </div>
                        <div style={{ marginTop: 8 }}>{inspection.summary}</div>
                        {(inspection.issues ?? []).length > 0 && (
                          <div className="stack-sm" style={{ marginTop: 8 }}>
                            {(inspection.issues ?? []).map((issue) => (
                              <div key={issue.id} className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                                <span>
                                  <strong>{issue.title}</strong>{" "}
                                  <span className="small muted">
                                    ({issue.code} · {infoFor("severity", issue.severity).label})
                                  </span>
                                </span>
                                <StatusBadge kind="issue" value={issue.status} dot={false} />
                              </div>
                            ))}
                          </div>
                        )}
                        {Boolean(inspection.checks) && <JsonDetails value={inspection.checks} summary="نمایش جزئیات چک‌لیست" />}
                      </div>
                    ))}
                  </div>
                )}

                <h3 className="pd-section-title" style={{ margin: "8px 0 0" }}>
                  تأییدیه‌های فایل
                </h3>
                {approvalsQuery.isLoading ? (
                  <LoadingBlock />
                ) : approvalsQuery.isError ? (
                  <ErrorBlock error={approvalsQuery.error} onRetry={() => void approvalsQuery.refetch()} />
                ) : approvals.length === 0 ? (
                  <EmptyState title="تأییدیه‌ای ثبت نشده است" description="پس از بررسی فایل، می‌توانید تأییدیه خود را ثبت کنید." />
                ) : (
                  <div className="stack-sm">
                    {approvals.map((approval) => (
                      <div className="note-card" key={approval.id}>
                        <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                          <StatusBadge kind="approval" value={approval.status} />
                          <span className="small muted">
                            نسخه {toFaDigits(approval.file_version_number)} — {formatDateTime(approval.approved_at)}
                          </span>
                        </div>
                        <div style={{ marginTop: 6 }}>{approval.approval_text}</div>
                        <div className="small muted mono ltr" style={{ wordBreak: "break-all" }}>
                          checksum: {approval.file_checksum_sha256}
                        </div>
                        {approval.revocation_reason && (
                          <div className="small" style={{ color: "var(--danger)" }}>
                            دلیل لغو تأیید: {approval.revocation_reason}
                          </div>
                        )}
                        {(approval.events ?? []).length > 0 && <JsonDetails value={approval.events} summary="رویدادهای تأییدیه" />}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Section>

            <JsonDetails value={order} summary="نمایش داده خام پاسخ سرور" />

            <ReasonDialog
              open={cancelOpen}
              title="ثبت درخواست لغو سفارش"
              description="درخواست لغو برای بررسی کارشناس ثبت می‌شود. لغو نهایی تنها پس از تأیید کارشناس اعمال خواهد شد."
              label="دلیل درخواست لغو"
              placeholder="دلیل لغو را بنویسید…"
              confirmLabel="ثبت درخواست"
              danger
              loading={cancelMutation.isPending}
              onClose={() => setCancelOpen(false)}
              onSubmit={(reason) => cancelMutation.mutate(reason)}
            />
            <ReasonDialog
              open={Boolean(withdrawTarget)}
              title="پس‌گرفتن درخواست لغو"
              description="درخواست لغو ثبت‌شده پس گرفته می‌شود و سفارش به روال عادی ادامه می‌دهد."
              label="دلیل پس‌گرفتن (اختیاری)"
              required={false}
              confirmLabel="پس‌گرفتن"
              loading={withdrawMutation.isPending}
              onClose={() => setWithdrawTarget(null)}
              onSubmit={(reason) => {
                if (withdrawTarget) withdrawMutation.mutate({ requestId: withdrawTarget.id, reason });
              }}
            />
            <Modal
              open={approvalOpen}
              title="ثبت تأییدیه فایل"
              onClose={() => setApprovalOpen(false)}
              footer={
                <>
                  <button type="button" className="btn btn-ghost" onClick={() => setApprovalOpen(false)} disabled={approvalMutation.isPending}>
                    انصراف
                  </button>
                  <button type="button" className="btn btn-primary" onClick={submitApproval} disabled={approvalMutation.isPending}>
                    {approvalMutation.isPending && <Spinner />}
                    ثبت تأییدیه
                  </button>
                </>
              }
            >
              <div className="stack">
                {approvalError ? <ErrorNotice error={approvalError} /> : null}
                <Field label="نسخه فایل" htmlFor="approval-version" required error={approvalFieldErrors.file_version}>
                  <select
                    id="approval-version"
                    className="select"
                    value={fileVersion}
                    onChange={(event) => setFileVersion(event.target.value)}
                  >
                    <option value="">انتخاب نسخه…</option>
                    {allVersions.map((version) => (
                      <option key={version.id} value={version.id}>
                        {version.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field
                  label="متن تأییدیه"
                  htmlFor="approval-text"
                  required
                  error={approvalFieldErrors.approval_text}
                  hint="با ثبت این متن، تأیید می‌کنید که نسخه انتخاب‌شده از نظر محتوا و مشخصات مورد تأیید شماست."
                >
                  <textarea
                    id="approval-text"
                    className="textarea"
                    rows={4}
                    value={approvalText}
                    onChange={(event) => setApprovalText(event.target.value)}
                  />
                </Field>
              </div>
            </Modal>
          </div>
        );
      }}
    </QueryState>
  );
}
