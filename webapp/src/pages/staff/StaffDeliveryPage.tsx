import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ClipboardCheck, MapPin, Package, Truck } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime, toman } from "../../api/labels";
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
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, selectField, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId = "providers" | "rates" | "shipments" | "deliveries" | "confirmations";

const PROVIDER_TYPE_OPTIONS = [
  { value: "courier", label: "پیک" },
  { value: "freight", label: "باربری" },
  { value: "postal", label: "پستی" },
  { value: "other", label: "سایر" },
];

const DELIVERY_METHOD_OPTIONS = [
  { value: "pickup", label: "تحویل حضوری" },
  { value: "courier", label: "پیک" },
  { value: "freight", label: "باربری" },
];

const providerOptions = {
  path: "/delivery/admin/shipping-providers/",
  labelKey: "name",
  hintKey: "code",
};

const rateOptions = {
  path: "/delivery/admin/shipping-rates/",
  labelKey: "name",
  hintKey: "code",
};

const optionalSelect = (name: string, label: string, source: FormField["optionsFrom"]): FormField => ({
  ...fieldFrom(name, label, "select"),
  optionsFrom: source,
});

export function StaffDeliveryPage() {
  const { hasPermission } = useAuth();
  const canExecute = hasPermission("delivery.execute_delivery");
  const canConfirm = hasPermission("delivery.confirm_delivery");
  const [tab, setTab] = useState<TabId>("shipments");
  const [detailRow, setDetailRow] = useState<Row | null>(null);

  const configs = useMemo(() => {
    const providers: ResourceConfig<Row> = {
      title: "شرکت‌های حمل",
      description: "تعریف شرکت‌های پیک، باربری و پستی؛ عملیات واگذاری واقعی به شرکت حمل در این نسخه غیرفعال است.",
      path: "/delivery/admin/shipping-providers/",
      queryKey: "delivery-providers",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن شرکت حمل",
      createPermission: "delivery.manage_shipping_setup",
      editPermission: "delivery.manage_shipping_setup",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        {
          key: "type",
          header: "نوع",
          render: (r) => <StatusBadge kind="provider_type" value={String(r.provider_type ?? "")} dot={false} />,
        },
        { key: "phone", header: "تلفن", render: (r) => <span className="mono small ltr">{String(r.phone ?? "—") || "—"}</span> },
        { key: "email", header: "ایمیل", render: (r) => <span className="small ltr">{String(r.email ?? "—") || "—"}</span> },
        {
          key: "tracking",
          header: "الگوی پیگیری",
          render: (r) => <span className="small ltr">{String(r.tracking_url_template ?? "—") || "—"}</span>,
        },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        fieldFrom("code", "کد شرکت", "text", { required: true }),
        fieldFrom("name", "نام شرکت", "text", { required: true }),
        selectField("provider_type", "نوع شرکت حمل", PROVIDER_TYPE_OPTIONS, { required: true }),
        fieldFrom("phone", "تلفن", "text"),
        fieldFrom("email", "ایمیل", "text"),
        fieldFrom("tracking_url_template", "الگوی نشانی پیگیری (اختیاری)", "text", {
          span: 2,
          placeholder: "https://example.com/track/{tracking_code}",
        }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام شرکت", "text", { required: true }),
        selectField("provider_type", "نوع شرکت حمل", PROVIDER_TYPE_OPTIONS, { required: true }),
        fieldFrom("phone", "تلفن", "text"),
        fieldFrom("email", "ایمیل", "text"),
        fieldFrom("tracking_url_template", "الگوی نشانی پیگیری (اختیاری)", "text", { span: 2 }),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "شرکت حملی ثبت نشده است",
    };

    const rates: ResourceConfig<Row> = {
      title: "نرخ‌های ارسال",
      description: "تعریف نرخ‌های ثابت ارسال به تومان؛ محاسبه خودکار هزینه ارسال بر اساس وزن/مقصد در این نسخه فعال نیست.",
      path: "/delivery/admin/shipping-rates/",
      queryKey: "delivery-rates",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن نرخ ارسال",
      createPermission: "delivery.manage_shipping_setup",
      editPermission: "delivery.manage_shipping_setup",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام نرخ", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "provider", header: "شرکت حمل", render: (r) => shortCode(r.provider_id) },
        { key: "price", header: "مبلغ (تومان)", render: (r) => <span className="mono">{toman(Number(r.price_toman ?? 0))}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      ],
      fields: [
        {
          ...fieldFrom("provider", "شرکت حمل", "select", { required: true, span: 2 }),
          optionsFrom: providerOptions,
        },
        fieldFrom("code", "کد نرخ", "text", { required: true }),
        fieldFrom("name", "نام نرخ", "text", { required: true }),
        fieldFrom("price_toman", "مبلغ (تومان)", "number", { required: true, integer: true, min: 0, span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام نرخ", "text", { required: true }),
        fieldFrom("price_toman", "مبلغ (تومان)", "number", { required: true, integer: true, min: 0, span: 2 }),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "نرخ ارسالی ثبت نشده است",
    };

    const shipments: ResourceConfig<Row> = {
      title: "مرسولات",
      description: "ایجاد و پیگیری مرسوله سفارش‌ها؛ وضعیت‌ها شامل برنامه‌ریزی، ارسال، در مسیر، تحویل، ناموفق و لغو است.",
      path: "/delivery/admin/shipments/",
      queryKey: "delivery-shipments",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ایجاد مرسوله",
      createPermission: "delivery.manage_shipment",
      columns: [
        { key: "number", header: "شماره مرسوله", render: (r) => <span className="mono small">{String(r.shipment_number ?? "—")}</span> },
        {
          key: "order",
          header: "سفارش",
          render: (r) =>
            r.order_id ? (
              <Link className="mono small" to={`/console/orders/${String(r.order_id)}`}>
                {String(r.order_id).slice(0, 8)}…
              </Link>
            ) : (
              "—"
            ),
        },
        {
          key: "method",
          header: "روش تحویل",
          render: (r) => <StatusBadge kind="delivery_method" value={String(r.delivery_method ?? "")} dot={false} />,
        },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="shipment" value={String(r.status ?? "")} /> },
        {
          key: "cost",
          header: "هزینه ارسال",
          render: (r) => <span className="mono small">{toman(Number(r.shipping_cost_toman ?? 0))}</span>,
        },
        { key: "tracking", header: "کد پیگیری", render: (r) => <span className="mono small ltr">{String(r.tracking_code ?? "—") || "—"}</span> },
        { key: "created", header: "زمان ایجاد", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("order", "سفارش", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/orders/admin/", labelKey: "order_number", hintKey: "status" },
        },
        selectField("delivery_method", "روش تحویل", DELIVERY_METHOD_OPTIONS, { required: true }),
        optionalSelect("provider", "شرکت حمل (اختیاری)", providerOptions),
        optionalSelect("rate", "نرخ ارسال (اختیاری)", rateOptions),
        fieldFrom("shipping_cost_toman", "هزینه ارسال (تومان، اختیاری)", "number", { integer: true, min: 0 }),
        fieldFrom("tracking_code", "کد پیگیری (اختیاری)", "text"),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      rowActions: [
        {
          label: "جزئیات",
          onSelect: (row) => setDetailRow(row),
          run: async () => undefined,
        },
        {
          label: "لغو مرسوله",
          tone: "danger",
          permission: "delivery.manage_shipment",
          visible: (row) => row.status === "planned",
          form: {
            title: "لغو مرسوله",
            fields: [fieldFrom("cancellation_reason", "دلیل لغو", "textarea", { required: true, span: 2 })],
            submitLabel: "ثبت لغو",
            submit: (row, body) =>
              apiFetch(`/delivery/admin/shipments/${String(row.id)}/cancel/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "مرسوله لغو شد.",
          run: (row) => Promise.resolve(row),
        },
        {
          label: "ارسال",
          permission: "delivery.execute_delivery",
          visible: (row) => row.status === "planned",
          form: {
            title: "ثبت ارسال مرسوله",
            description: "مسئول تحویل به شرکت حمل را ثبت کنید؛ ارسال واقعی به شرکت حمل انجام نمی‌شود.",
            fields: [
              fieldFrom("responsible_person_name", "نام مسئول ارسال / تحویل", "text", { required: true, span: 2 }),
              fieldFrom("tracking_code", "کد پیگیری (اختیاری)", "text"),
              fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
            ],
            submitLabel: "ثبت ارسال",
            submit: (row, body) =>
              apiFetch(`/delivery/admin/shipments/${String(row.id)}/dispatch/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "مرسوله ارسال شد.",
          run: (row) => Promise.resolve(row),
        },
        {
          label: "در مسیر",
          permission: "delivery.execute_delivery",
          visible: (row) => row.status === "dispatched",
          form: {
            title: "ثبت در مسیر بودن مرسوله",
            fields: [fieldFrom("tracking_code", "کد پیگیری (اختیاری)", "text", { span: 2 })],
            submitLabel: "ثبت در مسیر",
            submit: (row, body) =>
              apiFetch(`/delivery/admin/shipments/${String(row.id)}/in-transit/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "وضعیت مرسوله «در مسیر» ثبت شد.",
          run: (row) => Promise.resolve(row),
        },
        {
          label: "ثبت ناموفق",
          tone: "danger",
          permission: "delivery.execute_delivery",
          visible: (row) => row.status === "dispatched" || row.status === "in_transit",
          form: {
            title: "ثبت ناموفق بودن تحویل",
            fields: [fieldFrom("failure_reason", "دلیل ناموفق بودن", "textarea", { required: true, span: 2 })],
            submitLabel: "ثبت ناموفق",
            submit: (row, body) =>
              apiFetch(`/delivery/admin/shipments/${String(row.id)}/fail/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "تحویل ناموفق ثبت شد.",
          run: (row) => Promise.resolve(row),
        },
        {
          label: "تأیید تحویل",
          permission: "delivery.confirm_delivery",
          visible: (row) => row.status === "dispatched" || row.status === "in_transit",
          form: {
            title: "تأیید تحویل مرسوله",
            description: "اطلاعات تحویل‌گیرنده و وضعیت مغایرت یا آسیب را ثبت کنید.",
            fields: [
              fieldFrom("recipient_name", "نام تحویل‌گیرنده", "text", { required: true, span: 2 }),
              checkField("signature_recorded", "امضای گیرنده ثبت شد", false),
              fieldFrom("proof_note", "توضیح مدرک تحویل (اختیاری)", "text", { span: 2 }),
              checkField("has_discrepancy", "مغایرت وجود دارد", false),
              checkField("has_damage", "آسیب وجود دارد", false),
              fieldFrom("discrepancy_notes", "توضیح مغایرت", "textarea", { span: 2 }),
              fieldFrom("damage_notes", "توضیح آسیب", "textarea", { span: 2 }),
            ],
            submitLabel: "تأیید تحویل",
            submit: (row, body) =>
              apiFetch(`/delivery/admin/shipments/${String(row.id)}/confirm/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "تحویل مرسوله تأیید شد.",
          run: (row) => Promise.resolve(row),
        },
      ],
      emptyTitle: "مرسوله‌ای ثبت نشده است",
    };

    const deliveries: ResourceConfig<Row> = {
      title: "سوابق ارسال",
      description: "ثبت‌های ارسال مرسولات؛ فقط خواندنی.",
      path: "/delivery/admin/deliveries/",
      queryKey: "delivery-deliveries",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "shipment", header: "مرسوله", render: (r) => shortCode(r.shipment_id) },
        {
          key: "responsible",
          header: "مسئول ارسال",
          render: (r) => <span className="strong">{String(r.responsible_person_name ?? "—")}</span>,
        },
        { key: "tracking", header: "کد پیگیری", render: (r) => <span className="mono small ltr">{String(r.tracking_code ?? "—") || "—"}</span> },
        { key: "dispatched", header: "زمان ارسال", render: (r) => <span className="small muted">{formatDateTime(r.dispatched_at as string)}</span> },
        {
          key: "delivered",
          header: "تحویل",
          render: (r) =>
            r.delivered_at ? (
              <Badge tone="success">تحویل‌شده {formatDateTime(r.delivered_at as string)}</Badge>
            ) : (
              <Badge tone="warn">در جریان</Badge>
            ),
        },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      ],
      emptyTitle: "سابقه ارسالی ثبت نشده است",
    };

    const confirmations: ResourceConfig<Row> = {
      title: "تأییدهای تحویل",
      description: "سوابق تأیید تحویل مرسولات؛ فقط خواندنی.",
      path: "/delivery/admin/delivery-confirmations/",
      queryKey: "delivery-confirmations",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "delivery", header: "ارسال", render: (r) => shortCode(r.delivery_id) },
        {
          key: "recipient",
          header: "تحویل‌گیرنده",
          render: (r) => <span className="strong">{String(r.recipient_name ?? "—")}</span>,
        },
        { key: "signature", header: "امضا", render: (r) => yesNo(r.signature_recorded) },
        {
          key: "discrepancy",
          header: "مغایرت",
          render: (r) =>
            r.has_discrepancy ? <Badge tone="warn">{String(r.discrepancy_notes ?? "دارد")}</Badge> : <Badge tone="success">ندارد</Badge>,
        },
        {
          key: "damage",
          header: "آسیب",
          render: (r) => (r.has_damage ? <Badge tone="danger">{String(r.damage_notes ?? "دارد")}</Badge> : <Badge tone="success">ندارد</Badge>),
        },
        { key: "confirmed", header: "زمان تأیید", render: (r) => <span className="small muted">{formatDateTime(r.confirmed_at as string)}</span> },
      ],
      emptyTitle: "تأیید تحویلی ثبت نشده است",
    };

    return { providers, rates, shipments, deliveries, confirmations };
  }, []);

  const tabs = [
    { id: "shipments", label: "مرسولات", icon: Truck },
    { id: "providers", label: "شرکت‌های حمل", icon: Package },
    { id: "rates", label: "نرخ‌های ارسال", icon: Package },
    { id: "deliveries", label: "سوابق ارسال", icon: MapPin },
    { id: "confirmations", label: "تأیید تحویل", icon: ClipboardCheck },
  ];

  const detailItems = detailRow && Array.isArray(detailRow.items) ? (detailRow.items as Row[]) : [];

  return (
    <div className="stack-lg">
      <PageHead
        title="ارسال و تحویل"
        subtitle="مدیریت شرکت‌های حمل، نرخ‌های ارسال، مرسولات، سوابق ارسال و تأییدهای تحویل."
      />

      <Alert tone="warn" title="عملیات شرکت‌های حمل غیرفعال است (fail-closed)">
        در این نسخه هیچ ارتباط واقعی با شرکت حمل، ثبت بارنامه یا رهگیری آنلاین انجام نمی‌شود. وضعیت‌های ارسال، در مسیر، تحویل و
        ناموفق به‌صورت دستی توسط کارکنان مجاز ثبت می‌شوند.
      </Alert>

      <Tabs tabs={tabs} active={tab} onChange={(id) => setTab(id as TabId)} />

      {tab === "shipments" && <ResourceManager config={configs.shipments} />}
      {tab === "providers" && <ResourceManager config={configs.providers} />}
      {tab === "rates" && <ResourceManager config={configs.rates} />}
      {tab === "deliveries" && <ResourceManager config={configs.deliveries} />}
      {tab === "confirmations" && <ResourceManager config={configs.confirmations} />}

      {!canExecute && !canConfirm ? (
        <div className="small muted">
          برای ثبت ارسال، در مسیر، ناموفق یا تأیید تحویل به مجوزهای{" "}
          <span className="mono">delivery.execute_delivery</span> و{" "}
          <span className="mono">delivery.confirm_delivery</span> نیاز است.
        </div>
      ) : null}

      <Modal
        open={Boolean(detailRow)}
        title={`جزئیات مرسوله${detailRow ? ` — ${String(detailRow.shipment_number ?? "")}` : ""}`}
        onClose={() => setDetailRow(null)}
        size="lg"
        footer={
          <button type="button" className="btn btn-ghost" onClick={() => setDetailRow(null)}>
            بستن
          </button>
        }
      >
        {detailRow ? (
          <div className="stack">
            <Section title="اقلام مرسوله">
              {detailItems.length === 0 ? (
                <Alert tone="info">قلمی برای این مرسوله ثبت نشده است.</Alert>
              ) : (
                <SmartDataView value={detailItems} />
              )}
            </Section>
            <Section title="نشانی تحویل (Snapshot)">
              {detailRow.address_snapshot ? (
                <SmartDataView value={detailRow.address_snapshot} />
              ) : (
                <span className="muted">نشانی ثبت نشده است.</span>
              )}
            </Section>
            <JsonDetails value={detailRow} summary="نمایش داده کامل مرسوله" />
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
