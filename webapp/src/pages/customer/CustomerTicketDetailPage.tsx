import { useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Flag, Paperclip, Send } from "lucide-react";
import { apiFetch, faErrorMessage, newKey } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatBytes, formatDateTime, infoFor, toFaDigits } from "../../api/labels";
import type { SupportAttachment, Ticket, TicketMessage } from "../../api/types";
import {
  Badge,
  EmptyState,
  ErrorBlock,
  LoadingBlock,
  Pagination,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import { DetailTitle, QueryState, ReasonDialog, Section, useProtectedDownload } from "../../components/kit";
import { useToast } from "../../components/toast";

export function CustomerTicketDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { download, busyId } = useProtectedDownload();

  const [body, setBody] = useState("");
  const [page, setPage] = useState(1);
  const [uploadingFor, setUploadingFor] = useState<string | null>(null);
  const [reportTarget, setReportTarget] = useState<string | null>(null);

  const detailQuery = useQuery<Ticket>({
    queryKey: ["customer", "support", "ticket", id],
    queryFn: () => apiFetch<Ticket>(`/support/tickets/${id}/`),
    enabled: Boolean(id),
  });

  const messagesQuery = usePaginated<TicketMessage>(
    ["customer", "support", "ticket-messages", id],
    `/support/tickets/${id}/messages/`,
    { ordering: "created_at", page },
    { enabled: Boolean(id) },
  );

  const invalidateMessages = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["customer", "support", "ticket-messages", id] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "support", "ticket", id] }),
    ]);

  const sendMutation = useMutation({
    mutationFn: () =>
      apiFetch<TicketMessage>(`/support/tickets/${id}/messages/`, {
        method: "POST",
        idempotency: true,
        body: { body: body.trim(), request_id: newKey() },
      }),
    onSuccess: async () => {
      setBody("");
      toast.success("پیام ارسال شد.");
      await invalidateMessages();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const attachmentMutation = useMutation({
    mutationFn: async ({ messageId, file }: { messageId: string; file: File }) => {
      const form = new FormData();
      form.append("file", file, file.name);
      form.append("request_id", newKey());
      return apiFetch<SupportAttachment>(`/support/messages/${messageId}/attachments/`, {
        method: "POST",
        formData: form,
        idempotency: true,
      });
    },
    onMutate: ({ messageId }) => setUploadingFor(messageId),
    onSuccess: async () => {
      toast.success("پیوست با موفقیت بارگذاری شد.");
      await invalidateMessages();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
    onSettled: () => setUploadingFor(null),
  });

  const reportMutation = useMutation({
    mutationFn: ({ targetId, reason }: { targetId: string; reason: string }) =>
      apiFetch("/support/moderation/reports/", {
        method: "POST",
        idempotency: true,
        body: {
          target_type: "ticket_message",
          target_id: targetId,
          reason,
          request_id: newKey(),
        },
      }),
    onSuccess: () => {
      toast.success("گزارش شما برای بررسی تیم پشتیبانی ثبت شد.");
      setReportTarget(null);
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  return (
    <QueryState query={detailQuery} loadingLabel="در حال دریافت تیکت…">
      {(ticket) => (
        <div className="stack-lg">
          <DetailTitle
            backTo="/app/support"
            backLabel="بازگشت به پشتیبانی"
            title={ticket.subject}
            badges={<StatusBadge kind="ticket" value={ticket.status} />}
            subtitle={
              <>
                شماره تیکت <span className="mono">{ticket.ticket_number}</span> — ثبت‌شده در {formatDateTime(ticket.created_at)}
              </>
            }
          />

          {ticket.status === "closed" && (
            <div className="alert alert-info">
              این تیکت بسته شده است. {ticket.resolution_summary ? `خلاصه نتیجه: ${ticket.resolution_summary}` : ""}
            </div>
          )}

          <Section title="مشخصات تیکت">
            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">دسته‌بندی</div>
                <div className="kv-value">{infoFor("ticket_category", ticket.category).label}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">اولویت</div>
                <div className="kv-value">
                  <StatusBadge kind="priority" value={ticket.priority} dot={false} />
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">سفارش مرتبط</div>
                <div className="kv-value mono ltr">{ticket.order ?? "—"}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">آخرین به‌روزرسانی</div>
                <div className="kv-value">{formatDateTime(ticket.updated_at)}</div>
              </div>
            </div>
            <div className="note-card" style={{ marginTop: 14 }}>
              <div className="small muted" style={{ marginBottom: 4 }}>
                شرح اولیه
              </div>
              <div style={{ whiteSpace: "pre-wrap" }}>{ticket.description}</div>
            </div>
          </Section>

          <Section
            title="گفت‌وگوی تیکت"
            subtitle="پیام‌های شما و پاسخ کارشناسان؛ یادداشت‌های داخلی کارکنان نمایش داده نمی‌شوند."
          >
            <div className="stack">
              {messagesQuery.isLoading ? (
                <LoadingBlock />
              ) : messagesQuery.isError ? (
                <ErrorBlock error={messagesQuery.error} onRetry={() => void messagesQuery.refetch()} />
              ) : (messagesQuery.data?.results ?? []).length === 0 ? (
                <EmptyState title="هنوز پیامی ثبت نشده است" description="می‌توانید اولین پیام را در ادامه ارسال کنید." />
              ) : (
                <div className="message-list">
                  {(messagesQuery.data?.results ?? []).map((message) => {
                    const mine = !message.is_staff_reply;
                    return (
                      <div className={`message-bubble ${mine ? "mine" : "staff"}`} key={message.id}>
                        <div className="message-meta">
                          <span>
                            {mine ? "شما" : "کارشناس پشتیبانی"}
                            {message.is_staff_reply && <Badge tone="info" className="spacer" >پاسخ کارشناس</Badge>}
                          </span>
                          <span>{formatDateTime(message.created_at)}</span>
                        </div>
                        <div style={{ whiteSpace: "pre-wrap" }}>{message.body}</div>

                        {(message.attachments ?? []).length > 0 && (
                          <div className="stack-sm" style={{ marginTop: 8 }}>
                            {(message.attachments ?? []).map((attachment) => {
                              const key = `att-${attachment.id}`;
                              return (
                                <div className="row-between" key={attachment.id}>
                                  <span className="small row" style={{ gap: 6 }}>
                                    <Paperclip size={13} />
                                    {attachment.original_filename}
                                    <span className="muted">({formatBytes(attachment.size_bytes)})</span>
                                  </span>
                                  <button
                                    type="button"
                                    className="btn btn-sm btn-ghost"
                                    onClick={() =>
                                      void download(
                                        `/support/attachments/${attachment.id}/download/`,
                                        attachment.original_filename,
                                        key,
                                      )
                                    }
                                    disabled={busyId === key}
                                  >
                                    {busyId === key ? <Spinner /> : <Download size={14} />}
                                    دانلود
                                  </button>
                                </div>
                              );
                            })}
                          </div>
                        )}

                        {mine && (
                          <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
                            <label className="btn btn-sm btn-ghost" style={{ cursor: "pointer" }}>
                              {uploadingFor === message.id ? <Spinner /> : <Paperclip size={14} />}
                              افزودن پیوست
                              <input
                                type="file"
                                hidden
                                disabled={uploadingFor !== null}
                                onChange={(event) => {
                                  const file = event.target.files?.[0];
                                  event.target.value = "";
                                  if (file) attachmentMutation.mutate({ messageId: message.id, file });
                                }}
                              />
                            </label>
                              
                          </div>
                        )}
                        {!mine && (
                          <div className="row" style={{ marginTop: 8 }}>
                            <button
                              type="button"
                              className="btn btn-sm btn-ghost"
                              onClick={() => setReportTarget(message.id)}
                            >
                              <Flag size={13} />
                              گزارش این پیام
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              <Pagination
                page={page}
                count={messagesQuery.data?.count}
                hasNext={Boolean(messagesQuery.data?.next)}
                hasPrevious={Boolean(messagesQuery.data?.previous) || page > 1}
                onPage={setPage}
              />

              {ticket.status !== "closed" && (
                <div className="panel panel-pad">
                  <div className="field">
                    <label className="field-label" htmlFor="ticket-reply">
                      ارسال پیام جدید
                    </label>
                    <textarea
                      id="ticket-reply"
                      className="textarea"
                      rows={3}
                      placeholder="پاسخ یا توضیح خود را بنویسید…"
                      value={body}
                      onChange={(event) => setBody(event.target.value)}
                    />
                  </div>
                  <div className="btn-row" style={{ marginTop: 10 }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={!body.trim() || sendMutation.isPending}
                      onClick={() => sendMutation.mutate()}
                    >
                      {sendMutation.isPending ? <Spinner /> : <Send size={15} />}
                      ارسال پیام
                    </button>
                    <span className="small muted">
                      برای افزودن پیوست، ابتدا پیام را ارسال کنید و سپس از دکمه «افزودن پیوست» استفاده کنید.
                    </span>
                  </div>
                </div>
              )}
              {ticket.status === "closed" && (
                <div className="small muted">
                  برای ادامه پیگیری این موضوع، می‌توانید تیکت جدیدی ثبت کنید. مجموع پیام‌ها:{" "}
                  {toFaDigits(messagesQuery.data?.count ?? 0)}
                </div>
              )}
            </div>
          </Section>

          <ReasonDialog
            open={Boolean(reportTarget)}
            title="گزارش پیام نامناسب"
            description="گزارش شما محرمانه برای بررسی تیم پشتیبانی ثبت می‌شود."
            label="دلیل گزارش"
            confirmLabel="ثبت گزارش"
            danger
            loading={reportMutation.isPending}
            onClose={() => setReportTarget(null)}
            onSubmit={(reason) => {
              if (reportTarget) reportMutation.mutate({ targetId: reportTarget, reason });
            }}
          />
        </div>
      )}
    </QueryState>
  );
}

