import { useMemo, useState } from "react";
import { Bell, FileText, Inbox, Server } from "lucide-react";
import { apiFetch, newKey } from "../../api/client";
import {
  NOTIFICATION_EVENT_LABELS,
  NOTIFICATION_EVENT_OPTIONS,
  formatDateTime,
  toFaDigits,
} from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  JsonDetails,
  Modal,
  PageHead,
  SmartDataView,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { Section } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, selectField, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId = "templates" | "providers" | "deliveries";

const CHANNEL_OPTIONS = [
  { value: "in_app", label: "درون‌برنامه‌ای" },
  { value: "email", label: "ایمیل (ارسال واقعی غیرفعال)" },
  { value: "sms", label: "پیامک (ارسال واقعی غیرفعال)" },
];

const EVENT_OPTIONS = NOTIFICATION_EVENT_OPTIONS.map((event) => ({
  value: event,
  label: `${NOTIFICATION_EVENT_LABELS[event] ?? event} (${event})`,
}));

const PROVIDER_KIND_OPTIONS = [
  { value: "in_app_internal", label: "درون‌برنامه‌ای داخلی" },
  { value: "django_email", label: "ایمیل Django (ارسال واقعی غیرفعال)" },
  { value: "configured_sms", label: "پیامک پیکربندی‌شده (ارسال واقعی غیرفعال)" },
  { value: "disabled", label: "غیرفعال" },
];

function eventLabel(value: unknown): string {
  const key = String(value ?? "");
  const label = NOTIFICATION_EVENT_LABELS[key];
  return label ? `${label} (${key})` : key || "—";
}

export function StaffNotificationsPage() {
  const { hasPermission } = useAuth();

  const canTemplates = hasPermission("notifications.view_notificationtemplate");
  const canAddTemplate = hasPermission("notifications.add_notificationtemplate");
  const canChangeTemplate = hasPermission("notifications.change_notificationtemplate");
  const canDeleteTemplate = hasPermission("notifications.delete_notificationtemplate");
  const canProviders = hasPermission("notifications.view_notificationprovider");
  const canManageProvider = hasPermission("notifications.manage_notificationprovider");
  const canDeliveries = hasPermission("notifications.view_notificationdelivery");
  const canRetry = hasPermission("notifications.retry_notificationdelivery");

  const [tab, setTab] = useState<TabId>("templates");
  const [deliveryRow, setDeliveryRow] = useState<Row | null>(null);

  const availableTabs = useMemo(() => {
    const list: Array<{ id: TabId; label: string; icon: typeof Bell }> = [];
    if (canTemplates) list.push({ id: "templates", label: "قالب‌های اعلان", icon: FileText });
    if (canProviders) list.push({ id: "providers", label: "سرویس‌دهنده‌ها", icon: Server });
    if (canDeliveries) list.push({ id: "deliveries", label: "تحویل‌ها", icon: Inbox });
    return list;
  }, [canTemplates, canProviders, canDeliveries]);

  const activeTab: TabId | null =
    availableTabs.find((item) => item.id === tab)?.id ?? availableTabs[0]?.id ?? null;

  const configs = useMemo(() => {
    const templates: ResourceConfig<Row> = {
      title: "قالب‌های اعلان",
      description:
        "قالب متن اعلان‌ها بر اساس رویداد و کانال. ارسال واقعی ایمیل و پیامک در این نسخه غیرفعال است؛ قالب‌ها برای آمادگی آینده و اعلان درون‌برنامه‌ای استفاده می‌شوند.",
      path: "/notifications/admin/templates/",
      queryKey: "notification-templates",
      create: canAddTemplate,
      edit: canChangeTemplate,
      remove: canDeleteTemplate,
      createLabel: "افزودن قالب",
      createPermission: "notifications.add_notificationtemplate",
      editPermission: "notifications.change_notificationtemplate",
      deletePermission: "notifications.delete_notificationtemplate",
      columns: [
        { key: "code", header: "کد قالب", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "event", header: "رویداد", render: (r) => <span className="small">{eventLabel(r.event_type)}</span> },
        {
          key: "channel",
          header: "کانال",
          render: (r) => <StatusBadge kind="notification_channel" value={String(r.channel ?? "")} dot={false} />,
        },
        {
          key: "subject",
          header: "موضوع",
          render: (r) => <span className="small">{String(r.subject_template ?? "—") || "—"}</span>,
        },
        {
          key: "body",
          header: "متن",
          render: (r) => {
            const text = String(r.body_template ?? "");
            return (
              <span className="small" title={text}>
                {text.length > 70 ? `${text.slice(0, 70)}…` : text || "—"}
              </span>
            );
          },
        },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
        { key: "updated", header: "آخرین تغییر", render: (r) => <span className="small muted">{formatDateTime(r.updated_at as string)}</span> },
      ],
      fields: [
        fieldFrom("code", "کد قالب", "text", { required: true }),
        fieldFrom("name", "نام قالب", "text", { required: true }),
        selectField("event_type", "رویداد", EVENT_OPTIONS, { required: true }),
        selectField("channel", "کانال", CHANNEL_OPTIONS, { required: true }),
        fieldFrom("subject_template", "موضوع (اختیاری)", "text", { span: 2 }),
        fieldFrom("body_template", "متن قالب", "textarea", { required: true, span: 2 }),
        checkField("is_active", "فعال", true),
      ],
      editFields: [
        fieldFrom("code", "کد قالب", "text", { required: true }),
        fieldFrom("name", "نام قالب", "text", { required: true }),
        selectField("event_type", "رویداد", EVENT_OPTIONS, { required: true }),
        selectField("channel", "کانال", CHANNEL_OPTIONS, { required: true }),
        fieldFrom("subject_template", "موضوع (اختیاری)", "text", { span: 2 }),
        fieldFrom("body_template", "متن قالب", "textarea", { required: true, span: 2 }),
        checkField("is_active", "فعال", true),
      ],
      emptyTitle: "قالبی ثبت نشده است",
    };

    const providers: ResourceConfig<Row> = {
      title: "سرویس‌دهنده‌های اعلان",
      description:
        "پیکربندی کانال‌های اعلان. ارسال واقعی ایمیل و پیامک در این نسخه fail-closed است و فقط اعلان درون‌برنامه‌ای داخلی تحویل می‌شود.",
      path: "/notifications/admin/providers/",
      queryKey: "notification-providers",
      create: canManageProvider,
      edit: canManageProvider,
      remove: false,
      createLabel: "افزودن سرویس‌دهنده",
      createPermission: "notifications.manage_notificationprovider",
      editPermission: "notifications.manage_notificationprovider",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        {
          key: "channel",
          header: "کانال",
          render: (r) => <StatusBadge kind="notification_channel" value={String(r.channel ?? "")} dot={false} />,
        },
        {
          key: "kind",
          header: "نوع سرویس‌دهنده",
          render: (r) => <StatusBadge kind="provider_kind" value={String(r.provider_kind ?? "")} dot={false} />,
        },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
        { key: "default", header: "پیش‌فرض", render: (r) => yesNo(r.is_default) },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      ],
      fields: [
        selectField("channel", "کانال", CHANNEL_OPTIONS, { required: true }),
        selectField("provider_kind", "نوع سرویس‌دهنده", PROVIDER_KIND_OPTIONS, { required: true }),
        fieldFrom("code", "کد سرویس‌دهنده", "text", { required: true }),
        fieldFrom("name", "نام سرویس‌دهنده", "text", { required: true }),
        checkField("is_active", "فعال", true),
        checkField("is_default", "پیش‌فرض این کانال", false),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        selectField("channel", "کانال", CHANNEL_OPTIONS, { required: true }),
        selectField("provider_kind", "نوع سرویس‌دهنده", PROVIDER_KIND_OPTIONS, { required: true }),
        fieldFrom("code", "کد سرویس‌دهنده", "text", { required: true }),
        fieldFrom("name", "نام سرویس‌دهنده", "text", { required: true }),
        checkField("is_active", "فعال", true),
        checkField("is_default", "پیش‌فرض این کانال", false),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "سرویس‌دهنده‌ای ثبت نشده است",
    };

    const deliveries: ResourceConfig<Row> = {
      title: "تحویل‌های اعلان",
      description:
        "وضعیت تحویل هر اعلان به کاربران. تحویل‌های ناموفق یا ردشده (skipped) را می‌توان دوباره در صف پردازش قرار داد؛ صف پردازش همچنان ارسال واقعی ایمیل/پیامک را انجام نمی‌دهد.",
      path: "/notifications/admin/deliveries/",
      queryKey: "notification-deliveries",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "channel", header: "کانال", render: (r) => <StatusBadge kind="notification_channel" value={String(r.channel ?? "")} dot={false} /> },
        {
          key: "status",
          header: "وضعیت",
          render: (r) => <StatusBadge kind="delivery_status" value={String(r.status ?? "")} />,
        },
        {
          key: "recipient",
          header: "اعلان / کاربر",
          render: (r) => (
            <div>
              <div className="mono small">{shortCode(r.notification_id ?? r.notification)}</div>
              <div className="small muted">{r.recipient_id || r.user_id ? shortCode(r.recipient_id ?? r.user_id) : "—"}</div>
            </div>
          ),
        },
        {
          key: "provider",
          header: "سرویس‌دهنده",
          render: (r) => (
            <div>
              <div className="small">{String(r.provider_code ?? "—")}</div>
              <div className="mono small muted">{shortCode(r.provider_id ?? r.provider)}</div>
            </div>
          ),
        },
        {
          key: "attempts",
          header: "تلاش‌ها",
          render: (r) => (
            <span className="mono small">
              {toFaDigits(String(r.attempt_count ?? 0))} / {toFaDigits(String(r.max_attempts ?? 0))}
            </span>
          ),
        },
        {
          key: "error",
          header: "آخرین خطا",
          render: (r) =>
            r.last_error_code || r.last_error_message ? (
              <div>
                <Badge tone="danger">{String(r.last_error_code ?? "خطا")}</Badge>
                <div className="small" style={{ marginTop: 4 }}>{String(r.last_error_message ?? "")}</div>
              </div>
            ) : (
              "—"
            ),
        },
        { key: "sent", header: "زمان ارسال", render: (r) => <span className="small muted">{formatDateTime(r.sent_at as string)}</span> },
        { key: "created", header: "زمان ایجاد", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      rowActions: [
        {
          label: "مشاهده جزئیات",
          onSelect: (row) => setDeliveryRow(row),
          run: async () => undefined,
        },
        {
          label: "تلاش مجدد",
          permission: "notifications.retry_notificationdelivery",
          visible: (row) => row.status === "failed" || row.status === "skipped",
          confirm: {
            title: "قرار دادن مجدد در صف ارسال",
            message:
              "این تحویل مجدداً در وضعیت «در انتظار» قرار می‌گیرد و تلاش‌ها از صفر آغاز می‌شود. توجه: ارسال واقعی ایمیل/پیامک در این نسخه غیرفعال است و تحویل ممکن است دوباره رد شود.",
            confirmLabel: "تلاش مجدد",
          },
          run: (row) =>
            apiFetch(`/notifications/admin/deliveries/${String(row.id)}/retry/`, {
              method: "POST",
              body: { request_id: newKey() },
            }),
          successMessage: "تحویل برای تلاش مجدد در صف قرار گرفت.",
        },
      ],
      emptyTitle: "تحویلی ثبت نشده است",
    };

    return { templates, providers, deliveries };
  }, [canAddTemplate, canChangeTemplate, canDeleteTemplate, canManageProvider, canRetry]);

  if (availableTabs.length === 0) {
    return (
      <div className="stack-lg">
        <PageHead title="اعلان‌ها و قالب‌ها" />
        <Alert tone="info">
          برای دسترسی به این بخش به یکی از مجوزهای <span className="mono">notifications.view_notificationtemplate</span>،{" "}
          <span className="mono">notifications.view_notificationprovider</span> یا{" "}
          <span className="mono">notifications.view_notificationdelivery</span> نیاز است.
        </Alert>
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <PageHead
        title="اعلان‌ها و قالب‌ها"
        subtitle="مدیریت قالب‌های اعلان، سرویس‌دهنده‌های کانال‌ها و پیگیری تحویل اعلان‌ها."
      />

      <Alert tone="warn" title="ارسال واقعی ایمیل و پیامک غیرفعال است (fail-closed)">
        در این نسخه هیچ ایمیل یا پیامک واقعی ارسال نمی‌شود. تحویل کانال‌های email و sms به‌صورت ردشده (skipped) ثبت می‌شود و فقط
        اعلان‌های درون‌برنامه‌ای (in_app) به‌صورت واقعی در حساب کاربر تحویل می‌شوند. فعال بودن سرویس‌دهنده یا قالب به معنی ارسال
        واقعی نیست.
      </Alert>

      <Tabs tabs={availableTabs} active={activeTab ?? ""} onChange={(id) => setTab(id as TabId)} />

      {activeTab === "templates" && <ResourceManager config={configs.templates} />}
      {activeTab === "providers" && (
        <>
          {!canManageProvider ? (
            <Alert tone="info">
              فهرست سرویس‌دهنده‌ها فقط خواندنی است؛ برای ایجاد یا ویرایش به مجوز{" "}
              <span className="mono">notifications.manage_notificationprovider</span> نیاز است.
            </Alert>
          ) : null}
          <ResourceManager config={configs.providers} />
        </>
      )}
      {activeTab === "deliveries" && (
        <>
          {!canRetry ? (
            <Alert tone="info">
              فهرست تحویل‌ها فقط خواندنی است؛ برای تلاش مجدد به مجوز{" "}
              <span className="mono">notifications.retry_notificationdelivery</span> نیاز است.
            </Alert>
          ) : null}
          <ResourceManager config={configs.deliveries} />
        </>
      )}

      <Modal
        open={Boolean(deliveryRow)}
        title="جزئیات تحویل اعلان"
        onClose={() => setDeliveryRow(null)}
        size="lg"
        footer={
          <button type="button" className="btn btn-ghost" onClick={() => setDeliveryRow(null)}>
            بستن
          </button>
        }
      >
        {deliveryRow ? (
          <div className="stack">
            <Section title="متن رندرشده">
              <div className="stack">
                <div>
                  <div className="kv-label">موضوع</div>
                  <div>{String(deliveryRow.rendered_subject ?? "—") || "—"}</div>
                </div>
                <div>
                  <div className="kv-label">متن</div>
                  <div style={{ whiteSpace: "pre-wrap" }}>{String(deliveryRow.rendered_body ?? "—") || "—"}</div>
                </div>
              </div>
            </Section>
            <Section title="وضعیت تحویل">
              <div className="stack">
                <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                  <div className="btn-row" style={{ flexWrap: "wrap" }}>
                    <StatusBadge kind="notification_channel" value={String(deliveryRow.channel ?? "")} dot={false} />
                    <StatusBadge kind="delivery_status" value={String(deliveryRow.status ?? "")} />
                    <Badge tone="neutral">
                      تلاش {toFaDigits(String(deliveryRow.attempt_count ?? 0))} از {toFaDigits(String(deliveryRow.max_attempts ?? 0))}
                    </Badge>
                  </div>
                  <span className="small muted">ایجاد: {formatDateTime(deliveryRow.created_at as string)}</span>
                </div>
                <JsonDetails value={deliveryRow} summary="نمایش داده کامل تحویل" />
                <SmartDataView value={deliveryRow} />
              </div>
            </Section>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
