import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LifeBuoy, MessagesSquare, Plus, Ticket as TicketIcon } from "lucide-react";
import { apiFetch, fieldErrors, newKey } from "../../api/client";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import { formatDate, infoFor, optionsFor, toFaDigits } from "../../api/labels";
import type {
  Conversation,
  OrderSummary,
  Paginated,
  Ticket,
} from "../../api/types";
import {
  EmptyState,
  ErrorBlock,
  Field,
  LoadingBlock,
  Modal,
  PageHead,
  Pagination,
  Spinner,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { DataTable, ErrorNotice, type Column } from "../../components/kit";
import { useToast } from "../../components/toast";

export function CustomerSupportPage() {
  const [tab, setTab] = useState<"tickets" | "conversations">("tickets");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);
  const [conversationOpen, setConversationOpen] = useState(false);
  const [subject, setSubject] = useState("");
  const [orderId, setOrderId] = useState("");
  const [formError, setFormError] = useState<unknown>(null);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});

  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  useEffect(() => {
    setPage(1);
    setStatus("");
  }, [tab, debounced]);

  const ticketsQuery = usePaginated<Ticket>(
    ["customer", "support", "tickets"],
    "/support/tickets/",
    { status: status || undefined, search: debounced.trim() || undefined, ordering: "-created_at", page },
    { enabled: tab === "tickets" },
  );
  const conversationsQuery = usePaginated<Conversation>(
    ["customer", "support", "conversations"],
    "/support/conversations/",
    { status: status || undefined, search: debounced.trim() || undefined, ordering: "-created_at", page },
    { enabled: tab === "conversations" },
  );
  const ordersQuery = useQuery<Paginated<OrderSummary>>({
    queryKey: ["customer", "orders", "support-picker"],
    queryFn: () => apiFetch("/orders/", { query: { page: 1, ordering: "-created_at" } }),
    enabled: conversationOpen,
  });

  const createConversation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<Conversation>("/support/conversations/", { method: "POST", body, idempotency: true }),
    onSuccess: async (conversation) => {
      toast.success("گفت‌وگو ایجاد شد.");
      setConversationOpen(false);
      setSubject("");
      setOrderId("");
      await queryClient.invalidateQueries({ queryKey: ["customer", "support", "conversations"] });
      navigate(`/app/support/conversations/${conversation.id}`);
    },
    onError: (error) => {
      setFormError(error);
      setLocalErrors(fieldErrors(error));
    },
  });

  const submitConversation = () => {
    if (!subject.trim()) {
      setLocalErrors({ subject: "موضوع گفت‌وگو را وارد کنید." });
      return;
    }
    setFormError(null);
    setLocalErrors({});
    createConversation.mutate({
      subject: subject.trim(),
      order_id: orderId || undefined,
      request_id: newKey(),
    });
  };

  const activeQuery = tab === "tickets" ? ticketsQuery : conversationsQuery;

  const ticketColumns: Column<Ticket>[] = [
    {
      key: "number",
      header: "شماره تیکت",
      render: (row) => (
        <Link to={`/app/support/tickets/${row.id}`} className="mono strong">
          {row.ticket_number}
        </Link>
      ),
    },
    { key: "subject", header: "موضوع", render: (row) => <span className="cell-main">{row.subject}</span> },
    { key: "category", header: "دسته", render: (row) => <span className="small">{infoFor("ticket_category", row.category).label}</span> },
    { key: "priority", header: "اولویت", render: (row) => <StatusBadge kind="priority" value={row.priority} dot={false} /> },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="ticket" value={row.status} /> },
    { key: "created", header: "تاریخ ثبت", render: (row) => <span className="small muted">{formatDate(row.created_at)}</span> },
  ];

  const conversationColumns: Column<Conversation>[] = [
    {
      key: "number",
      header: "شماره گفت‌وگو",
      render: (row) => (
        <Link to={`/app/support/conversations/${row.id}`} className="mono strong">
          {row.conversation_number}
        </Link>
      ),
    },
    { key: "subject", header: "موضوع", render: (row) => <span className="cell-main">{row.subject}</span> },
    { key: "status", header: "وضعیت", render: (row) => <StatusBadge kind="ticket" value={row.status} /> },
    { key: "created", header: "آخرین به‌روزرسانی", render: (row) => <span className="small muted">{formatDate(row.updated_at)}</span> },
  ];

  const rows = activeQuery.data?.results ?? [];

  return (
    <div className="stack-lg">
      <PageHead
        title="پشتیبانی"
        subtitle="تیکت‌های پشتیبانی و گفت‌وگوهای شما با کارشناسان چاپینو"
        actions={
          <>
            <button type="button" className="btn btn-soft" onClick={() => setConversationOpen(true)}>
              <MessagesSquare size={16} />
              گفت‌وگوی جدید
            </button>
            <Link to="/app/support/tickets/new" className="btn btn-primary">
              <Plus size={16} />
              تیکت جدید
            </Link>
          </>
        }
      />

      <Tabs
        tabs={[
          { id: "tickets", label: "تیکت‌ها", icon: TicketIcon },
          { id: "conversations", label: "گفت‌وگوها", icon: MessagesSquare },
        ]}
        active={tab}
        onChange={(value) => setTab(value as "tickets" | "conversations")}
      />

      <div className="filter-bar">
        <div className="field narrow">
          <label className="field-label" htmlFor="support-status">
            وضعیت
          </label>
          <select id="support-status" className="select" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("ticket").map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field grow">
          <label className="field-label" htmlFor="support-search">
            جست‌وجو
          </label>
          <input
            id="support-search"
            className="input"
            placeholder="موضوع یا شماره…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>

      <section className="panel">
        {activeQuery.isLoading ? (
          <LoadingBlock />
        ) : activeQuery.isError ? (
          <ErrorBlock error={activeQuery.error} onRetry={() => void activeQuery.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={tab === "tickets" ? TicketIcon : MessagesSquare}
            title={tab === "tickets" ? "تیکتی ثبت نشده است" : "گفت‌وگویی ثبت نشده است"}
            description={
              tab === "tickets"
                ? "برای پیگیری موضوعات سفارش، پرداخت، فایل یا فنی تیکت جدید ثبت کنید."
                : "برای گفت‌وگوی مستقیم با پشتیبانی، گفت‌وگوی جدیدی شروع کنید."
            }
          />
        ) : (
          <>
            {tab === "tickets" ? (
              <DataTable rows={rows as Ticket[]} columns={ticketColumns} rowKey={(row) => row.id} />
            ) : (
              <DataTable rows={rows as Conversation[]} columns={conversationColumns} rowKey={(row) => row.id} />
            )}
            <div style={{ padding: "0 16px 14px" }}>
              <Pagination
                page={page}
                count={activeQuery.data?.count}
                hasNext={Boolean(activeQuery.data && "next" in activeQuery.data && activeQuery.data.next)}
                hasPrevious={page > 1 || Boolean(activeQuery.data && "previous" in activeQuery.data && activeQuery.data.previous)}
                onPage={setPage}
              />
            </div>
          </>
        )}
      </section>

      <div className="small muted row" style={{ gap: 6 }}>
        <LifeBuoy size={14} />
        پاسخ‌های کارشناسان و وضعیت پیگیری در صفحه هر تیکت یا گفت‌وگو نمایش داده می‌شود. برای گزارش محتوای نامناسب
        می‌توانید از دکمه «گزارش» درون پیام‌ها استفاده کنید.
      </div>

      <Modal
        open={conversationOpen}
        title="شروع گفت‌وگوی جدید"
        onClose={() => setConversationOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setConversationOpen(false)} disabled={createConversation.isPending}>
              انصراف
            </button>
            <button type="button" className="btn btn-primary" onClick={submitConversation} disabled={createConversation.isPending}>
              {createConversation.isPending && <Spinner />}
              ایجاد گفت‌وگو
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <Field label="موضوع" htmlFor="conversation-subject" required error={localErrors.subject}>
            <input
              id="conversation-subject"
              className={`input ${localErrors.subject ? "has-error" : ""}`.trim()}
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
            />
          </Field>
          <Field label="سفارش مرتبط (اختیاری)" htmlFor="conversation-order" hint="اگر گفت‌وگو درباره سفارش خاصی است، آن را انتخاب کنید.">
            <select
              id="conversation-order"
              className="select"
              value={orderId}
              onChange={(event) => setOrderId(event.target.value)}
            >
              <option value="">بدون سفارش مرتبط</option>
              {(ordersQuery.data?.results ?? []).map((order) => (
                <option key={order.id} value={order.id}>
                  {order.order_number} — {infoFor("order", order.status).label}
                </option>
              ))}
            </select>
          </Field>
          <div className="small muted">
            {toFaDigits((ordersQuery.data?.results ?? []).length)} سفارش اخیر در فهرست نمایش داده شده است.
          </div>
        </div>
      </Modal>
    </div>
  );
}
