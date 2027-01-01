import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Flag, Send } from "lucide-react";
import { apiFetch, faErrorMessage, newKey } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDate, formatDateTime } from "../../api/labels";
import type { Conversation, ConversationMessage } from "../../api/types";
import {
  EmptyState,
  ErrorBlock,
  LoadingBlock,
  Pagination,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import { DetailTitle, QueryState, ReasonDialog, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

export function CustomerConversationDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [body, setBody] = useState("");
  const [page, setPage] = useState(1);
  const [reportTarget, setReportTarget] = useState<string | null>(null);

  const conversationQuery = useQuery<Conversation>({
    queryKey: ["customer", "support", "conversation", id],
    queryFn: () => apiFetch<Conversation>(`/support/conversations/${id}/`),
    enabled: Boolean(id),
  });

  const messagesQuery = usePaginated<ConversationMessage>(
    ["customer", "support", "conversation-messages", id],
    `/support/conversations/${id}/messages/`,
    { ordering: "created_at", page },
    { enabled: Boolean(id) },
  );

  const invalidate = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["customer", "support", "conversation-messages", id] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "support", "conversation", id] }),
    ]);

  const sendMutation = useMutation({
    mutationFn: () =>
      apiFetch<ConversationMessage>(`/support/conversations/${id}/messages/`, {
        method: "POST",
        idempotency: true,
        body: { body: body.trim(), request_id: newKey() },
      }),
    onSuccess: async () => {
      setBody("");
      toast.success("پیام ارسال شد.");
      await invalidate();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const reportMutation = useMutation({
    mutationFn: ({ targetId, reason }: { targetId: string; reason: string }) =>
      apiFetch("/support/moderation/reports/", {
        method: "POST",
        idempotency: true,
        body: {
          target_type: "conversation_message",
          target_id: targetId,
          reason,
          request_id: newKey(),
        },
      }),
    onSuccess: () => {
      toast.success("گزارش شما ثبت شد.");
      setReportTarget(null);
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  return (
    <QueryState query={conversationQuery} loadingLabel="در حال دریافت گفت‌وگو…">
      {(conversation) => (
        <div className="stack-lg">
          <DetailTitle
            backTo="/app/support"
            backLabel="بازگشت به پشتیبانی"
            title={conversation.subject}
            badges={<StatusBadge kind="ticket" value={conversation.status} />}
            subtitle={
              <>
                شماره گفت‌وگو <span className="mono">{conversation.conversation_number}</span> — ایجاد{" "}
                {formatDate(conversation.created_at)}
              </>
            }
          />

          {conversation.order && (
            <div className="small muted">
              سفارش مرتبط:{" "}
              <Link to={`/app/orders/${conversation.order}`} className="mono">
                {conversation.order}
              </Link>
            </div>
          )}

          <Section title="پیام‌ها" subtitle="گفت‌وگوی مستقیم شما با تیم پشتیبانی چاپینو">
            <div className="stack">
              {messagesQuery.isLoading ? (
                <LoadingBlock />
              ) : messagesQuery.isError ? (
                <ErrorBlock error={messagesQuery.error} onRetry={() => void messagesQuery.refetch()} />
              ) : (messagesQuery.data?.results ?? []).length === 0 ? (
                <EmptyState title="هنوز پیامی ثبت نشده است" description="اولین پیام را ارسال کنید." />
              ) : (
                <div className="message-list">
                  {(messagesQuery.data?.results ?? []).map((message) => {
                    const mine = !message.is_staff_reply;
                    return (
                      <div className={`message-bubble ${mine ? "mine" : "staff"}`} key={message.id}>
                        <div className="message-meta">
                          <span>{mine ? "شما" : "کارشناس پشتیبانی"}</span>
                          <span>{formatDateTime(message.created_at)}</span>
                        </div>
                        <div style={{ whiteSpace: "pre-wrap" }}>{message.body}</div>
                        {!mine && (
                          <div style={{ marginTop: 8 }}>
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

              {conversation.status !== "closed" ? (
                <div className="panel panel-pad">
                  <div className="field">
                    <label className="field-label" htmlFor="conversation-reply">
                      پیام جدید
                    </label>
                    <textarea
                      id="conversation-reply"
                      className="textarea"
                      rows={3}
                      value={body}
                      placeholder="پیام خود را بنویسید…"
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
                  </div>
                </div>
              ) : (
                <div className="alert alert-info">این گفت‌وگو بسته شده است و امکان ارسال پیام جدید وجود ندارد.</div>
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
