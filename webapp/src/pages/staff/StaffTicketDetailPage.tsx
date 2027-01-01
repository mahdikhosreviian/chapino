import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Send, Pencil } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  ErrorBlock,
  KeyValue,
  LoadingBlock,
  PageHead,
  StatusBadge,
} from "../../components/ui";
import {
  DetailTitle,
  Section,
  useProtectedDownload,
} from "../../components/kit";
import {
  ResourceManager,
  type ResourceConfig,
} from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { checkField, fieldFrom, selectField, shortCode } from "./shared";

type Row = Record<string, unknown>;

const TICKET_STATUS_OPTIONS = [
  { value: "open", label: "باز" },
  { value: "in_progress", label: "در حال بررسی" },
  { value: "closed", label: "بسته‌شده" },
];

const TICKET_PRIORITY_OPTIONS = [
  { value: "low", label: "کم" },
  { value: "normal", label: "عادی" },
  { value: "high", label: "زیاد" },
  { value: "urgent", label: "فوری" },
];

const TICKET_CATEGORY_OPTIONS = [
  { value: "general", label: "عمومی" },
  { value: "order", label: "سفارش" },
  { value: "payment", label: "پرداخت" },
  { value: "file", label: "فایل طراحی" },
  { value: "delivery", label: "ارسال" },
  { value: "product", label: "محصول" },
  { value: "technical", label: "فنی" },
  { value: "other", label: "سایر" },
];

function MessageAttachments({ attachments }: { attachments: unknown }) {
  const { download, busyId } = useProtectedDownload();
  const list = Array.isArray(attachments) ? (attachments as Row[]) : [];
  if (list.length === 0) return <span className="muted">—</span>;
  return (
    <div className="btn-row" style={{ flexWrap: "wrap", gap: 6 }}>
      {list.map((attachment) => {
        const id = String(attachment.id ?? "");
        const filename = String(attachment.original_filename ?? "attachment");
        const path = `/support/attachments/${id}/download/`;
        return (
          <button
            key={id}
            type="button"
            className="btn btn-sm btn-soft"
            disabled={busyId === path}
            onClick={() => void download(path, filename)}
            title={`دریافت ${filename}`}
          >
            {filename}
          </button>
        );
      })}
    </div>
  );
}

export function StaffTicketDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();

  const canView = hasPermission("support.view_supportticket");
  const canChange = hasPermission("support.change_supportticket");
  const canViewMessages = hasPermission("support.view_ticketmessage");
  const canAddMessage = hasPermission("support.add_ticketmessage");

  const [editOpen, setEditOpen] = useState(false);

  const ticketQuery = useQuery<Row>({
    queryKey: ["staff-support-ticket", id],
    queryFn: () => apiFetch<Row>(`/support/admin/tickets/${id}/`),
    enabled: Boolean(id) && canView,
  });

  const ticket = ticketQuery.data;

  const messagesConfig: ResourceConfig<Row> = {
    title: "پیام‌های تیکت",
    description: "گفت‌وگوی مشتری و پاسخ‌های کارشناسان؛ یادداشت داخلی فقط برای کارکنان نمایش داده می‌شود و برای مشتری قابل مشاهده نیست.",
    path: `/support/admin/tickets/${id}/messages/`,
    queryKey: `support-ticket-messages-${id}`,
    create: canAddMessage,
    edit: false,
    remove: false,
    createLabel: "ارسال پیام / یادداشت",
    createPermission: "support.add_ticketmessage",
    searchable: false,
    columns: [
      { key: "author", header: "فرستنده", render: (r) => shortCode(r.author_id ?? r.author) },
      {
        key: "body",
        header: "متن پیام",
        render: (r) => <span className="small" style={{ whiteSpace: "pre-wrap" }}>{String(r.body ?? "—")}</span>,
      },
      {
        key: "internal",
        header: "یادداشت داخلی",
        render: (r) => (r.is_internal_note ? <Badge tone="warn">داخلی</Badge> : <Badge tone="info">پاسخ به مشتری</Badge>),
      },
      {
        key: "moderation",
        header: "وضعیت بازرسی",
        render: (r) => <StatusBadge kind="moderation_status" value={String(r.moderation_status ?? "")} />,
      },
      { key: "attachments", header: "پیوست‌ها", render: (r) => <MessageAttachments attachments={r.attachments} /> },
      { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
    ],
    fields: [
      fieldFrom("body", "متن پیام", "textarea", { required: true, span: 2 }),
      checkField("is_internal_note", "یادداشت داخلی (برای مشتری نمایش داده نمی‌شود)", false, { span: 2 }),
    ],
    emptyTitle: "پیامی برای این تیکت ثبت نشده است",
  };

  if (!canView) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات تیکت" />
        <Alert tone="warn">
          برای مشاهده این تیکت به مجوز <span className="mono">support.view_supportticket</span> نیاز است.
        </Alert>
      </div>
    );
  }

  if (ticketQuery.isLoading) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات تیکت" />
        <LoadingBlock />
      </div>
    );
  }

  if (ticketQuery.isError || !ticket) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات تیکت" />
        <ErrorBlock error={ticketQuery.error} onRetry={() => void ticketQuery.refetch()} />
      </div>
    );
  }

  const assignedInitial = ticket.assigned_to ? String(ticket.assigned_to) : "";
  const summaryInitial = ticket.resolution_summary ? String(ticket.resolution_summary) : "";

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/support"
        backLabel="بازگشت به میز پشتیبانی"
        title={`تیکت ${String(ticket.ticket_number ?? "")}`}
        subtitle={String(ticket.subject ?? "")}
        badges={
          <>
            <StatusBadge kind="ticket" value={String(ticket.status ?? "")} />
            <StatusBadge kind="priority" value={String(ticket.priority ?? "")} dot={false} />
            <StatusBadge kind="ticket_category" value={String(ticket.category ?? "")} dot={false} />
          </>
        }
        actions={
          <>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => {
                void ticketQuery.refetch();
                void queryClient.invalidateQueries({ queryKey: ["resource", `support-ticket-messages-${id}`] });
              }}
            >
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {canChange && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setEditOpen(true)}>
                <Pencil size={14} />
                ویرایش تیکت
              </button>
            )}
          </>
        }
      />

      <Section title="مشخصات تیکت">
        <KeyValue
          columns={2}
          items={[
            { label: "شماره تیکت", value: <span className="mono">{String(ticket.ticket_number ?? "—")}</span> },
            { label: "موضوع", value: String(ticket.subject ?? "—") },
            { label: "مشتری", value: shortCode(ticket.customer_id ?? ticket.customer) },
            {
              label: "سفارش مرتبط",
              value:
                ticket.order_id || ticket.order ? (
                  <Link to={`/console/orders/${String(ticket.order_id ?? ticket.order)}`} className="mono small">
                    {String(ticket.order_id ?? ticket.order)}
                  </Link>
                ) : (
                  "—"
                ),
            },
            { label: "ایجادکننده", value: shortCode(ticket.created_by_id ?? ticket.created_by) },
            { label: "کارشناس مسئول", value: shortCode(ticket.assigned_to_id ?? ticket.assigned_to) },
            { label: "وضعیت", value: <StatusBadge kind="ticket" value={String(ticket.status ?? "")} /> },
            { label: "اولویت", value: <StatusBadge kind="priority" value={String(ticket.priority ?? "")} dot={false} /> },
            {
              label: "دسته‌بندی",
              value: <StatusBadge kind="ticket_category" value={String(ticket.category ?? "")} dot={false} />,
            },
            { label: "زمان ثبت", value: formatDateTime(ticket.created_at as string) },
            { label: "آخرین به‌روزرسانی", value: formatDateTime(ticket.updated_at as string) },
            { label: "زمان بسته‌شدن", value: formatDateTime(ticket.closed_at as string) },
            {
              label: "شرح مشکل",
              value: (
                <span style={{ whiteSpace: "pre-wrap" }}>{String(ticket.description ?? "—") || "—"}</span>
              ),
            },
            {
              label: "خلاصه راه‌حل",
              value: (
                <span style={{ whiteSpace: "pre-wrap" }}>{String(ticket.resolution_summary ?? "") || "—"}</span>
              ),
            },
          ]}
        />
      </Section>

      {!canViewMessages ? (
        <Alert tone="info">
          برای مشاهده پیام‌های این تیکت به مجوز <span className="mono">support.view_ticketmessage</span> نیاز است.
          {canAddMessage ? " امکان ارسال پیام با مجوز شما وجود دارد؛ اما فهرست پیام‌ها قابل مشاهده نیست." : ""}
        </Alert>
      ) : (
        <Section
          title="گفت‌وگوی تیکت"
          subtitle="پیام‌ها به ترتیب زمان ثبت نمایش داده می‌شوند. برای ارسال پیام جدید از دکمه «ارسال پیام / یادداشت» استفاده کنید."
        >
          <ResourceManager config={messagesConfig} />
          {canAddMessage ? (
            <div className="small muted" style={{ marginTop: 10 }}>
              <Send size={13} style={{ verticalAlign: "middle", marginInlineEnd: 4 }} />
              هنگام ثبت پیام، یادداشت داخلی فقط در پنل کارکنان نمایش داده می‌شود و به مشتری نشان داده نمی‌شود.
            </div>
          ) : (
            <div className="small muted" style={{ marginTop: 10 }}>
              برای ارسال پیام یا یادداشت داخلی به مجوز <span className="mono">support.add_ticketmessage</span> نیاز است.
            </div>
          )}
        </Section>
      )}

      {editOpen ? (
        <StaffFormModal
          open
          title="ویرایش تیکت"
          description="فقط فیلدهایی که تغییر می‌دهید ارسال می‌شوند. برای حذف تخصیص کارشناس، فیلد شناسه را خالی کنید."
          fields={[
            selectField("status", "وضعیت", TICKET_STATUS_OPTIONS, {
              required: true,
              defaultValue: ticket.status ?? "open",
            }),
            selectField("priority", "اولویت", TICKET_PRIORITY_OPTIONS, {
              required: true,
              defaultValue: ticket.priority ?? "normal",
            }),
            selectField("category", "دسته‌بندی", TICKET_CATEGORY_OPTIONS, {
              required: true,
              defaultValue: ticket.category ?? "general",
            }),
            fieldFrom("assigned_to", "شناسه کارشناس مسئول (UUID، اختیاری)", "text", {
              span: 2,
              placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
              hint: "برای حفظ تخصیص فعلی، مقدار موجود را نگه دارید؛ برای حذف تخصیص، فیلد را خالی کنید.",
            }),
            fieldFrom("resolution_summary", "خلاصه راه‌حل (اختیاری)", "textarea", { span: 2 }),
          ]}
          initial={{
            status: ticket.status ?? "open",
            priority: ticket.priority ?? "normal",
            category: ticket.category ?? "general",
            assigned_to: assignedInitial,
            resolution_summary: summaryInitial,
          }}
          submitLabel="ذخیره تغییرات"
          allowClear
          transform={(body, values) => {
            const next: Record<string, unknown> = { ...body };
            const assigned = typeof values.assigned_to === "string" ? values.assigned_to.trim() : "";
            if (assigned) next.assigned_to = assigned;
            else if (assignedInitial) next.assigned_to = null;
            else delete next.assigned_to;
            const summary = typeof values.resolution_summary === "string" ? values.resolution_summary.trim() : "";
            if (summary) next.resolution_summary = summary;
            else if (summaryInitial) next.resolution_summary = "";
            else delete next.resolution_summary;
            return next;
          }}
          onSubmit={async (body) => {
            await apiFetch<Row>(`/support/admin/tickets/${id}/`, { method: "PATCH", body });
            toast.success("تیکت به‌روزرسانی شد.");
            await queryClient.invalidateQueries({ queryKey: ["staff-support-ticket", id] });
            await queryClient.invalidateQueries({ queryKey: ["resource", "support-tickets"] });
          }}
          onClose={() => setEditOpen(false)}
        />
      ) : null}
    </div>
  );
}
