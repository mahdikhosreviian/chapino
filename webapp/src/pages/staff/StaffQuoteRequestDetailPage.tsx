import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, FileCheck2, RefreshCw } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { formatDateTime, toFaDigits } from "../../api/labels";
import type { StaffQuoteRequest } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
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

export function StaffQuoteRequestDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const [issueOpen, setIssueOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [manualQuantity, setManualQuantity] = useState("1");
  const [decisionReason, setDecisionReason] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = useQuery<StaffQuoteRequest>({
    queryKey: ["staff-quote-request", id],
    queryFn: () => apiFetch<StaffQuoteRequest>(`/pricing/admin/quote-requests/${id}/`),
    enabled: Boolean(id),
  });

  const requestedQuantity = query.data?.requested_attributes?.quantity;
  const quantity = String(requestedQuantity ?? manualQuantity);

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-quote-request", id] });
    await queryClient.invalidateQueries({ queryKey: ["staff-quote-requests"] });
  };

  const issueMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/pricing/admin/quote-requests/${id}/issue/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey(), quantity: quantity.trim(), decision_reason: decisionReason.trim() },
      }),
    onSuccess: async () => {
      toast.success("پیش‌فاکتور صادر شد.");
      setIssueOpen(false);
      await refresh();
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const rejectMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/pricing/admin/quote-requests/${id}/reject/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey(), reason: rejectReason.trim() },
      }),
    onSuccess: async () => {
      toast.success("درخواست رد شد.");
      setRejectOpen(false);
      await refresh();
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const canDecide = hasPermission("pricing.change_pricequoterequest");

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/quote-requests"
        title={query.data ? `درخواست استعلام ${toFaDigits(query.data.id.slice(0, 8))}…` : "درخواست استعلام"}
        subtitle={query.data ? formatDateTime(query.data.created_at) : undefined}
        badges={query.data ? <StatusBadge kind="quote_request" value={query.data.status} /> : undefined}
        actions={
          <>
            <button type="button" className="btn btn-sm btn-soft" onClick={() => void refresh()}>
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {query.data && query.data.status === "submitted" && canDecide && (
              <>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  onClick={() => { setFormError(null); setErrors({}); setRejectOpen(true); }}
                >
                  <Ban size={14} />
                  رد درخواست
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => { setFormError(null); setErrors({}); setManualQuantity("1"); setIssueOpen(true); }}
                >
                  <FileCheck2 size={14} />
                  صدور پیش‌فاکتور
                </button>
              </>
            )}
          </>
        }
      />

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError || !query.data ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="stack">
          <Section title="اطلاعات درخواست">
            <KeyValue
              columns={2}
              items={[
                { label: "شناسه", value: <span className="mono small ltr">{query.data.id}</span> },
                { label: "مشتری", value: <span className="mono small ltr">{query.data.customer_id}</span> },
                { label: "محصول", value: query.data.product_id ? <span className="mono small ltr">{query.data.product_id}</span> : "—" },
                { label: "کد سرویس", value: query.data.service_code_id ? <span className="mono small ltr">{query.data.service_code_id}</span> : "—" },
                { label: "ثبت‌شده", value: formatDateTime(query.data.created_at) },
                { label: "آخرین به‌روزرسانی", value: formatDateTime(query.data.updated_at) },
                { label: "بررسی‌شده در", value: formatDateTime(query.data.reviewed_at) },
                { label: "بررسی‌کننده", value: query.data.reviewer_id ? <span className="mono small ltr">{query.data.reviewer_id}</span> : "—" },
                { label: "یادداشت مشتری", value: query.data.notes || "—" },
                { label: "دلیل تصمیم", value: query.data.decision_reason || "—" },
              ]}
            />
          </Section>

          <Section title="ویژگی‌های درخواستی">
            <JsonDetails value={query.data.requested_attributes} summary="نمایش JSON ویژگی‌ها" />
            {Object.keys(query.data.requested_attributes ?? {}).length === 0 && <p className="small muted">ویژگی خاصی ثبت نشده است.</p>}
          </Section>

          {query.data.resulting_quote_id && (
            <Alert tone="success" title="پیش‌فاکتور صادر شده">
              پیش‌فاکتور رسمی برای این درخواست صادر شده است.{" "}
              <Link to={`/console/quotes/${query.data.resulting_quote_id}`} className="strong">
                مشاهده پیش‌فاکتور
              </Link>
            </Alert>
          )}
        </div>
      )}

      <Modal
        open={issueOpen}
        title="صدور پیش‌فاکتور رسمی"
        onClose={() => setIssueOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setIssueOpen(false)} disabled={issueMutation.isPending}>انصراف</button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={issueMutation.isPending}
              onClick={() => {
                if (!quantity.trim()) {
                  setErrors({ quantity: "تعداد الزامی است." });
                  return;
                }
                setErrors({});
                setFormError(null);
                issueMutation.mutate();
              }}
            >
              {issueMutation.isPending && <Spinner />}
              صدور پیش‌فاکتور
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Alert tone="info">
            قیمت‌گذاری بر اساس تعاریف منتشرشده سرور محاسبه می‌شود. در صورت نبود تعرفه معتبر، صدور پیش‌فاکتور توسط سرور رد می‌شود.
          </Alert>
          <Field label="تعداد" htmlFor="issue-qty" required error={errors.quantity}>
            <input id="issue-qty" className="input mono ltr" value={quantity} readOnly={requestedQuantity != null} onChange={(event) => setManualQuantity(event.target.value)} />
            {requestedQuantity != null && <small>تیراژ از استعلام مشتری گرفته شده است.</small>}
          </Field>
          <Field label="توضیح تصمیم" htmlFor="issue-reason" error={errors.decision_reason}>
            <textarea id="issue-reason" className="textarea" rows={2} value={decisionReason} onChange={(event) => setDecisionReason(event.target.value)} />
          </Field>
        </div>
      </Modal>

      <Modal
        open={rejectOpen}
        title="رد درخواست استعلام"
        onClose={() => setRejectOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setRejectOpen(false)} disabled={rejectMutation.isPending}>انصراف</button>
            <button
              type="button"
              className="btn btn-accent"
              disabled={rejectMutation.isPending}
              onClick={() => {
                if (!rejectReason.trim()) {
                  setErrors({ reason: "دلیل رد الزامی است." });
                  return;
                }
                setErrors({});
                setFormError(null);
                rejectMutation.mutate();
              }}
            >
              {rejectMutation.isPending && <Spinner />}
              رد درخواست
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Field label="دلیل رد" htmlFor="reject-reason" required error={errors.reason}>
            <textarea id="reject-reason" className="textarea" rows={3} value={rejectReason} onChange={(event) => setRejectReason(event.target.value)} />
          </Field>
          {issueMutation.isError ? <div className="small muted">{faErrorMessage(issueMutation.error)}</div> : null}
        </div>
      </Modal>
    </div>
  );
}
