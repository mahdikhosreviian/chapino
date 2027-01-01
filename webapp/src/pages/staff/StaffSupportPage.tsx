import { useMemo, useState } from "react";
import { Flag, LifeBuoy, MessagesSquare, ShieldAlert } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  JsonDetails,
  PageHead,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { fieldFrom, selectField, shortCode } from "./shared";

type Row = Record<string, unknown>;
type TabId = "tickets" | "conversations" | "moderation";

const MODERATION_ACTION_OPTIONS = [
  { value: "hidden", label: "پنهان‌سازی پیام (hidden)" },
  { value: "removed", label: "حذف پیام (removed)" },
  { value: "dismissed", label: "رد گزارش (dismissed)" },
  { value: "restored", label: "بازگردانی پیام (restored)" },
];

const MODERATION_TARGET_OPTIONS = [
  { value: "ticket_message", label: "پیام تیکت (ticket_message)" },
  { value: "conversation_message", label: "پیام گفت‌وگو (conversation_message)" },
];

export function StaffSupportPage() {
  const toast = useToast();
  const { hasPermission } = useAuth();

  const canTickets = hasPermission("support.view_supportticket");
  const canConversationView = hasPermission("support.view_conversation");
  const canConversationAccess = hasPermission("support.access_private_conversation");
  const canConversations = canConversationView && canConversationAccess;
  const canModeration = hasPermission("support.moderate_content");

  const [tab, setTab] = useState<TabId>("tickets");
  const [moderationModalOpen, setModerationModalOpen] = useState(false);

  const availableTabs = useMemo(() => {
    const list: Array<{ id: TabId; label: string; icon: typeof LifeBuoy }> = [];
    if (canTickets) list.push({ id: "tickets", label: "تیکت‌ها", icon: LifeBuoy });
    if (canConversations) list.push({ id: "conversations", label: "گفت‌وگوهای خصوصی", icon: MessagesSquare });
    if (canModeration) list.push({ id: "moderation", label: "بازرسی محتوا", icon: ShieldAlert });
    return list;
  }, [canTickets, canConversations, canModeration]);

  const activeTab: TabId | null =
    availableTabs.find((item) => item.id === tab)?.id ?? availableTabs[0]?.id ?? null;

  const configs = useMemo(() => {
    const tickets: ResourceConfig<Row> = {
      title: "تیکت‌های پشتیبانی",
      description: "فهرست تیکت‌های ثبت‌شده مشتریان؛ برای مشاهده پیام‌ها، پاسخ‌دهی و تغییر وضعیت روی «مشاهده تیکت» بزنید.",
      path: "/support/admin/tickets/",
      queryKey: "support-tickets",
      create: false,
      edit: false,
      remove: false,
      searchPlaceholder: "جست‌وجوی شماره تیکت یا موضوع…",
      columns: [
        { key: "number", header: "شماره تیکت", render: (r) => <span className="mono small">{String(r.ticket_number ?? "—")}</span> },
        { key: "subject", header: "موضوع", render: (r) => <span className="strong">{String(r.subject ?? "—")}</span> },
        { key: "customer", header: "مشتری", render: (r) => shortCode(r.customer_id ?? r.customer) },
        {
          key: "order",
          header: "سفارش",
          render: (r) => shortCode(r.order_id ?? r.order),
        },
        {
          key: "category",
          header: "دسته",
          render: (r) => <StatusBadge kind="ticket_category" value={String(r.category ?? "")} dot={false} />,
        },
        {
          key: "priority",
          header: "اولویت",
          render: (r) => <StatusBadge kind="priority" value={String(r.priority ?? "")} dot={false} />,
        },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="ticket" value={String(r.status ?? "")} /> },
        {
          key: "assigned",
          header: "کارشناس مسئول",
          render: (r) => shortCode(r.assigned_to_id ?? r.assigned_to),
        },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      detailPath: (row) => `/console/support/tickets/${String(row.id)}`,
      detailLabel: "مشاهده تیکت",
      emptyTitle: "تیکتی ثبت نشده است",
    };

    const conversations: ResourceConfig<Row> = {
      title: "گفت‌وگوهای خصوصی مشتریان",
      description: "دسترسی به گفت‌وگوهای خصوصی تنها با داشتن هم‌زمان مجوزهای support.view_conversation و support.access_private_conversation ممکن است.",
      path: "/support/admin/conversations/",
      queryKey: "support-conversations",
      create: false,
      edit: false,
      remove: false,
      searchPlaceholder: "جست‌وجوی شماره گفت‌وگو یا موضوع…",
      columns: [
        {
          key: "number",
          header: "شماره گفت‌وگو",
          render: (r) => <span className="mono small">{String(r.conversation_number ?? "—")}</span>,
        },
        { key: "subject", header: "موضوع", render: (r) => <span className="strong">{String(r.subject ?? "—")}</span> },
        { key: "customer", header: "مشتری", render: (r) => shortCode(r.customer_id ?? r.customer) },
        { key: "order", header: "سفارش", render: (r) => shortCode(r.order_id ?? r.order) },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="ticket" value={String(r.status ?? "")} /> },
        { key: "assigned", header: "کارشناس مسئول", render: (r) => shortCode(r.assigned_to_id ?? r.assigned_to) },
        { key: "created", header: "زمان ایجاد", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      detailPath: (row) => `/console/support/conversations/${String(row.id)}`,
      detailLabel: "مشاهده گفت‌وگو",
      emptyTitle: "گفت‌وگویی ثبت نشده است",
    };

    const moderation: ResourceConfig<Row> = {
      title: "رویدادهای بازرسی محتوا",
      description: "گزارش‌های محتوای نامناسب و اقدامات بازرسی انجام‌شده روی پیام‌های تیکت و گفت‌وگو.",
      path: "/support/admin/moderation/",
      queryKey: "support-moderation",
      create: false,
      edit: false,
      remove: false,
      extraToolbar: (
        <button type="button" className="btn btn-sm btn-primary" onClick={() => setModerationModalOpen(true)}>
          <Flag size={15} />
          اقدام بازرسی جدید
        </button>
      ),
      columns: [
        { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
        {
          key: "target_type",
          header: "نوع هدف",
          render: (r) => <StatusBadge kind="moderation_target" value={String(r.target_type ?? "")} dot={false} />,
        },
        { key: "target_id", header: "شناسه هدف", render: (r) => <span className="mono small ltr">{String(r.target_id ?? "—")}</span> },
        {
          key: "action",
          header: "اقدام",
          render: (r) => <StatusBadge kind="moderation_action" value={String(r.action ?? "")} dot={false} />,
        },
        { key: "reason", header: "دلیل", render: (r) => <span className="small">{String(r.reason ?? "—")}</span> },
        { key: "reporter", header: "گزارش‌دهنده", render: (r) => shortCode(r.reporter_id ?? r.reporter) },
        { key: "moderator", header: "بازرس", render: (r) => shortCode(r.moderator_id ?? r.moderator) },
        {
          key: "metadata",
          header: "فراداده",
          render: (r) => (r.metadata ? <JsonDetails value={r.metadata} summary="نمایش" /> : "—"),
        },
      ],
      rowActions: [
        {
          label: "اقدام روی هدف",
          permission: "support.moderate_content",
          visible: (row) =>
            row.target_type === "ticket_message" || row.target_type === "conversation_message",
          form: {
            title: "اقدام بازرسی روی پیام",
            description:
              "اقدام بازرسی روی همان پیام هدف این رویداد ثبت می‌شود. برای هدف دیگر از «اقدام بازرسی جدید» استفاده کنید.",
            fields: [
              selectField("action", "اقدام", MODERATION_ACTION_OPTIONS, { required: true, span: 2 }),
              fieldFrom("reason", "دلیل اقدام", "textarea", { required: true, span: 2 }),
            ],
            submitLabel: "ثبت اقدام",
            submit: (row, body) =>
              apiFetch("/support/admin/moderation/actions/", {
                method: "POST",
                body: {
                  ...body,
                  target_type: String(row.target_type),
                  target_id: String(row.target_id),
                },
                idempotency: true,
              }),
          },
          successMessage: "اقدام بازرسی ثبت شد.",
          run: (row) => Promise.resolve(row),
        },
      ],
      emptyTitle: "رویدادی ثبت نشده است",
    };

    return { tickets, conversations, moderation };
  }, []);

  if (availableTabs.length === 0) {
    return (
      <div className="stack-lg">
        <PageHead title="میز پشتیبانی" />
        {canConversationView && !canConversationAccess ? (
          <Alert tone="warn" title="دسترسی به گفت‌وگوهای خصوصی ناقص است">
            حساب شما مجوز <span className="mono">support.view_conversation</span> را دارد؛ اما مشاهده گفت‌وگوهای خصوصی علاوه بر آن
            به مجوز <span className="mono">support.access_private_conversation</span> نیز نیاز دارد. تا زمان دریافت این مجوز،
            گفت‌وگوها برای شما قابل مشاهده نیستند.
          </Alert>
        ) : (
          <Alert tone="info">
            برای مشاهده تیکت‌ها به مجوز <span className="mono">support.view_supportticket</span>، برای گفت‌وگوهای خصوصی به هر دو
            مجوز <span className="mono">support.view_conversation</span> و{" "}
            <span className="mono">support.access_private_conversation</span> و برای بازرسی محتوا به مجوز{" "}
            <span className="mono">support.moderate_content</span> نیاز است.
          </Alert>
        )}
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <PageHead
        title="میز پشتیبانی"
        subtitle="مدیریت تیکت‌ها، گفت‌وگوهای خصوصی مشتریان و بازرسی محتوا با کنترل دقیق مجوزها."
      />

      {canConversationView && !canConversationAccess ? (
        <Alert tone="info">
          گفت‌وگوهای خصوصی به دلیل نداشتن مجوز <span className="mono">support.access_private_conversation</span> نمایش داده
          نمی‌شوند؛ مشاهده آن‌ها به هر دو مجوز <span className="mono">support.view_conversation</span> و{" "}
          <span className="mono">support.access_private_conversation</span> نیاز دارد.
        </Alert>
      ) : null}

      <Tabs
        tabs={availableTabs}
        active={activeTab ?? ""}
        onChange={(id) => setTab(id as TabId)}
      />

      {activeTab === "tickets" && <ResourceManager config={configs.tickets} />}
      {activeTab === "conversations" && <ResourceManager config={configs.conversations} />}
      {activeTab === "moderation" && <ResourceManager config={configs.moderation} />}

      {moderationModalOpen ? (
        <StaffFormModal
          open
          title="اقدام بازرسی جدید"
          description="اقدام بازرسی روی پیام هدف (تیکت یا گفت‌وگو). شناسه هدف باید UUID پیام باشد."
          fields={[
            selectField("target_type", "نوع هدف", MODERATION_TARGET_OPTIONS, { required: true, span: 2 }),
            fieldFrom("target_id", "شناسه پیام هدف (UUID)", "text", {
              required: true,
              span: 2,
              placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
            }),
            selectField("action", "اقدام", MODERATION_ACTION_OPTIONS, { required: true, span: 2 }),
            fieldFrom("reason", "دلیل اقدام", "textarea", { required: true, span: 2 }),
          ]}
          submitLabel="ثبت اقدام"
          onSubmit={async (body) => {
            await apiFetch("/support/admin/moderation/actions/", {
              method: "POST",
              body,
              idempotency: true,
            });
            toast.success("اقدام بازرسی ثبت شد.");
            setModerationModalOpen(false);
          }}
          onClose={() => setModerationModalOpen(false)}
        />
      ) : null}

      <div className="small muted">
        تیکت‌ها، گفت‌وگوها و رویدادهای بازرسی به‌صورت صفحه‌بندی‌شده نمایش داده می‌شوند؛ برای جزئیات هر مورد روی دکمه مشاهده کلیک کنید.
      </div>
    </div>
  );
}
