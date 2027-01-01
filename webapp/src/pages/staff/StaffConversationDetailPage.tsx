import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, RefreshCw } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  ErrorBlock,
  KeyValue,
  LoadingBlock,
  PageHead,
  StatusBadge,
} from "../../components/ui";
import { DetailTitle, Section } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { fieldFrom, selectField, shortCode } from "./shared";

type Row = Record<string, unknown>;

const CONVERSATION_STATUS_OPTIONS = [
  { value: "open", label: "باز" },
  { value: "in_progress", label: "در حال بررسی" },
  { value: "closed", label: "بسته‌شده" },
];

export function StaffConversationDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();

  const canView = hasPermission("support.view_conversation");
  const canAccessPrivate = hasPermission("support.access_private_conversation");
  const canViewMessages = canView && canAccessPrivate;
  const canChange = hasPermission("support.change_conversation");
  const canAddMessage = canViewMessages && hasPermission("support.add_conversationmessage");

  const [editOpen, setEditOpen] = useState(false);

  const conversationQuery = useQuery<Row>({
    queryKey: ["staff-support-conversation", id],
    queryFn: () => apiFetch<Row>(`/support/admin/conversations/${id}/`),
    enabled: Boolean(id) && canView && canAccessPrivate,
  });

  const conversation = conversationQuery.data;

  const messagesConfig: ResourceConfig<Row> = {
    title: "پیام‌های گفت‌وگو",
    description: "گفت‌وگوی خصوصی مشتری با پشتیبانی؛ مشاهده و ارسال پیام نیازمند مجوزهای مربوط به گفت‌وگوی خصوصی است.",
    path: `/support/admin/conversations/${id}/messages/`,
    queryKey: `support-conversation-messages-${id}`,
    create: canAddMessage,
    edit: false,
    remove: false,
    createLabel: "ارسال پاسخ",
    createPermission: "support.add_conversationmessage",
    searchable: false,
    columns: [
      { key: "sender", header: "فرستنده", render: (r) => shortCode(r.sender_id ?? r.sender) },
      {
        key: "body",
        header: "متن پیام",
        render: (r) => <span className="small" style={{ whiteSpace: "pre-wrap" }}>{String(r.body ?? "—")}</span>,
      },
      {
        key: "moderation",
        header: "وضعیت بازرسی",
        render: (r) => <StatusBadge kind="moderation_status" value={String(r.moderation_status ?? "")} />,
      },
      { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
    ],
    fields: [fieldFrom("body", "متن پاسخ", "textarea", { required: true, span: 2 })],
    emptyTitle: "پیامی برای این گفت‌وگو ثبت نشده است",
  };

  if (!canView || !canAccessPrivate) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات گفت‌وگو" />
        <Alert tone="warn" title="دسترسی به گفت‌وگوهای خصوصی نیازمند دو مجوز است">
          مشاهده و مدیریت گفت‌وگوهای خصوصی به هر دو مجوز <span className="mono">support.view_conversation</span> و{" "}
          <span className="mono">support.access_private_conversation</span> نیاز دارد.
        </Alert>
      </div>
    );
  }

  if (conversationQuery.isLoading) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات گفت‌وگو" />
        <LoadingBlock />
      </div>
    );
  }

  if (conversationQuery.isError || !conversation) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات گفت‌وگو" />
        <ErrorBlock error={conversationQuery.error} onRetry={() => void conversationQuery.refetch()} />
      </div>
    );
  }

  const assignedInitial = conversation.assigned_to ? String(conversation.assigned_to) : "";

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/support"
        backLabel="بازگشت به میز پشتیبانی"
        title={`گفت‌وگو ${String(conversation.conversation_number ?? "")}`}
        subtitle={String(conversation.subject ?? "")}
        badges={<StatusBadge kind="ticket" value={String(conversation.status ?? "")} />}
        actions={
          <>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => {
                void conversationQuery.refetch();
                void queryClient.invalidateQueries({ queryKey: ["resource", `support-conversation-messages-${id}`] });
              }}
            >
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {canChange && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setEditOpen(true)}>
                <Pencil size={14} />
                ویرایش گفت‌وگو
              </button>
            )}
          </>
        }
      />

      <Section title="مشخصات گفت‌وگو">
        <KeyValue
          columns={2}
          items={[
            {
              label: "شماره گفت‌وگو",
              value: <span className="mono">{String(conversation.conversation_number ?? "—")}</span>,
            },
            { label: "موضوع", value: String(conversation.subject ?? "—") },
            { label: "مشتری", value: shortCode(conversation.customer_id ?? conversation.customer) },
            {
              label: "سفارش مرتبط",
              value:
                conversation.order_id || conversation.order ? (
                  <Link to={`/console/orders/${String(conversation.order_id ?? conversation.order)}`} className="mono small">
                    {String(conversation.order_id ?? conversation.order)}
                  </Link>
                ) : (
                  "—"
                ),
            },
            { label: "ایجادکننده", value: shortCode(conversation.created_by_id ?? conversation.created_by) },
            { label: "کارشناس مسئول", value: shortCode(conversation.assigned_to_id ?? conversation.assigned_to) },
            { label: "وضعیت", value: <StatusBadge kind="ticket" value={String(conversation.status ?? "")} /> },
            { label: "زمان ایجاد", value: formatDateTime(conversation.created_at as string) },
            { label: "آخرین به‌روزرسانی", value: formatDateTime(conversation.updated_at as string) },
            { label: "زمان بسته‌شدن", value: formatDateTime(conversation.closed_at as string) },
            { label: "بسته‌شده توسط", value: shortCode(conversation.closed_by_id ?? conversation.closed_by) },
          ]}
        />
      </Section>

      {!canViewMessages ? (
        <Alert tone="info">برای مشاهده پیام‌های گفت‌وگو به مجوزهای گفت‌وگوی خصوصی نیاز است.</Alert>
      ) : (
        <Section
          title="گفت‌وگوی خصوصی"
          subtitle="پیام‌ها به ترتیب زمان ثبت نمایش داده می‌شوند."
        >
          <ResourceManager config={messagesConfig} />
          {!canAddMessage ? (
            <div className="small muted" style={{ marginTop: 10 }}>
              برای ارسال پاسخ در گفت‌وگو به مجوز <span className="mono">support.add_conversationmessage</span> همراه با
              مجوزهای گفت‌وگوی خصوصی نیاز است.
            </div>
          ) : null}
        </Section>
      )}

      {editOpen ? (
        <StaffFormModal
          open
          title="ویرایش گفت‌وگو"
          description="وضعیت و کارشناس مسئول گفت‌وگو را تغییر دهید. برای حذف تخصیص، فیلد شناسه را خالی کنید."
          fields={[
            selectField("status", "وضعیت", CONVERSATION_STATUS_OPTIONS, {
              required: true,
              defaultValue: conversation.status ?? "open",
            }),
            fieldFrom("assigned_to", "شناسه کارشناس مسئول (UUID، اختیاری)", "text", {
              span: 2,
              placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
              hint: "برای حفظ تخصیص فعلی، مقدار موجود را نگه دارید؛ برای حذف تخصیص، فیلد را خالی کنید.",
            }),
          ]}
          initial={{
            status: conversation.status ?? "open",
            assigned_to: assignedInitial,
          }}
          submitLabel="ذخیره تغییرات"
          allowClear
          transform={(body, values) => {
            const next: Record<string, unknown> = { ...body };
            const assigned = typeof values.assigned_to === "string" ? values.assigned_to.trim() : "";
            if (assigned) next.assigned_to = assigned;
            else if (assignedInitial) next.assigned_to = null;
            else delete next.assigned_to;
            return next;
          }}
          onSubmit={async (body) => {
            await apiFetch<Row>(`/support/admin/conversations/${id}/`, { method: "PATCH", body });
            toast.success("گفت‌وگو به‌روزرسانی شد.");
            await queryClient.invalidateQueries({ queryKey: ["staff-support-conversation", id] });
            await queryClient.invalidateQueries({ queryKey: ["resource", "support-conversations"] });
          }}
          onClose={() => setEditOpen(false)}
        />
      ) : null}
    </div>
  );
}
