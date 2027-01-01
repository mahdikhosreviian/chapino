import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Printer, Settings2, Wrench } from "lucide-react";
import { apiFetch, newKey } from "../../api/client";
import { formatDateTime, formatQty, toFaDigits } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import { Alert, Badge, PageHead, StatusBadge, Tabs } from "../../components/ui";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, selectField, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId = "machines" | "capabilities" | "compatibilities" | "operators" | "maintenances" | "downtimes" | "logs";

const MAINTENANCE_TYPE_OPTIONS = [
  { value: "preventive", label: "پیشگیرانه" },
  { value: "corrective", label: "اصلاحی" },
];

const DOWNTIME_TYPE_OPTIONS = [
  { value: "breakdown", label: "خرابی" },
  { value: "maintenance", label: "تعمیرات" },
  { value: "other", label: "سایر" },
];

export function StaffMachinesPage() {
  const { hasPermission } = useAuth();
  const canManage = hasPermission("machines.manage_machine");
  const canLogDowntime = hasPermission("machines.log_downtime");
  const canViewInventory = hasPermission("inventory.view_inventory");
  const [tab, setTab] = useState<TabId>("machines");

  const machineOptions = { path: "/machines/admin/machines/", labelKey: "name", hintKey: "code" };

  const machineField = (extra: Partial<FormField> = {}): FormField => ({
    ...fieldFrom("machine", "ماشین", "select", { required: true, ...extra }),
    optionsFrom: machineOptions,
  });

  const materialField = (): FormField =>
    canViewInventory
      ? {
          ...fieldFrom("material", "ماده", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/inventory/admin/materials/", labelKey: "name", hintKey: "code" },
        }
      : fieldFrom("material", "شناسه ماده (UUID)", "text", {
          required: true,
          span: 2,
          placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
          hint: "برای انتخاب ماده از فهرست به مجوز مشاهده انبار نیاز است.",
        });

  const configs = useMemo(() => {
    const machines: ResourceConfig<Row> = {
      title: "ماشین‌ها",
      description: "ثبت و مدیریت ماشین‌های چاپ و تولید، ظرفیت و وضعیت عملیاتی آن‌ها.",
      path: "/machines/admin/machines/",
      queryKey: "machines",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن ماشین",
      editPermission: "machines.manage_machine",
      createPermission: "machines.manage_machine",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام ماشین", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="machine_status" value={String(r.status ?? "")} /> },
        {
          key: "dimensions",
          header: "حداکثر ابعاد (میلی‌متر)",
          render: (r) =>
            r.max_width_mm || r.max_height_mm ? (
              <span className="mono small">
                {r.max_width_mm ? formatQty(String(r.max_width_mm)) : "—"} × {r.max_height_mm ? formatQty(String(r.max_height_mm)) : "—"}
              </span>
            ) : (
              "—"
            ),
        },
        {
          key: "capacity",
          header: "ظرفیت (واحد/ساعت)",
          render: (r) =>
            r.max_units_per_hour !== null && r.max_units_per_hour !== undefined ? (
              <span className="mono">{toFaDigits(String(r.max_units_per_hour))}</span>
            ) : (
              "—"
            ),
        },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
        { key: "updated", header: "آخرین تغییر", render: (r) => <span className="small muted">{formatDateTime(r.updated_at as string)}</span> },
      ],
      fields: [
        fieldFrom("code", "کد ماشین", "text", { required: true }),
        fieldFrom("name", "نام ماشین", "text", { required: true }),
        fieldFrom("max_width_mm", "حداکثر عرض (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("max_height_mm", "حداکثر ارتفاع (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("max_units_per_hour", "ظرفیت (واحد در ساعت)", "number", { integer: true, min: 0 }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام ماشین", "text", { required: true }),
        fieldFrom("max_width_mm", "حداکثر عرض (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("max_height_mm", "حداکثر ارتفاع (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("max_units_per_hour", "ظرفیت (واحد در ساعت)", "number", { integer: true, min: 0 }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "ماشینی ثبت نشده است",
    };

    const capabilities: ResourceConfig<Row> = {
      title: "قابلیت‌های ماشین",
      description: "تعریف روش تولید قابل اجرا روی هر ماشین و بازه ابعاد مجاز.",
      path: "/machines/admin/capabilities/",
      queryKey: "machine-capabilities",
      create: true,
      edit: false,
      remove: false,
      createLabel: "افزودن قابلیت",
      createPermission: "machines.manage_machine",
      columns: [
        { key: "machine", header: "ماشین", render: (r) => shortCode(r.machine_id) },
        { key: "method", header: "روش تولید", render: (r) => shortCode(r.production_method_id) },
        {
          key: "width",
          header: "بازه عرض (میلی‌متر)",
          render: (r) => (
            <span className="mono small">
              {r.min_width_mm ? formatQty(String(r.min_width_mm)) : "—"} تا {r.max_width_mm ? formatQty(String(r.max_width_mm)) : "—"}
            </span>
          ),
        },
        {
          key: "height",
          header: "بازه ارتفاع (میلی‌متر)",
          render: (r) => (
            <span className="mono small">
              {r.min_height_mm ? formatQty(String(r.min_height_mm)) : "—"} تا {r.max_height_mm ? formatQty(String(r.max_height_mm)) : "—"}
            </span>
          ),
        },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      ],
      fields: [
        machineField({ span: 2 }),
        {
          ...fieldFrom("production_method", "روش تولید", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/catalog/production-methods/", labelKey: "name", hintKey: "code" },
        },
        fieldFrom("min_width_mm", "حداقل عرض (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("max_width_mm", "حداکثر عرض (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("min_height_mm", "حداقل ارتفاع (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("max_height_mm", "حداکثر ارتفاع (میلی‌متر)", "number", { step: 0.01, min: 0 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "قابلیتی ثبت نشده است",
    };

    const compatibilities: ResourceConfig<Row> = {
      title: "سازگاری ماشین و ماده",
      description: "تعیین موادی که هر ماشین می‌تواند پردازش کند.",
      path: "/machines/admin/compatibilities/",
      queryKey: "machine-compatibilities",
      create: true,
      edit: false,
      remove: false,
      createLabel: "افزودن سازگاری",
      createPermission: "machines.manage_machine",
      columns: [
        { key: "machine", header: "ماشین", render: (r) => shortCode(r.machine_id) },
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [machineField({ span: 2 }), materialField(), fieldFrom("notes", "یادداشت", "textarea", { span: 2 })],
      emptyTitle: "سازگاری ثبت نشده است",
    };

    const operators: ResourceConfig<Row> = {
      title: "تخصیص اپراتور به ماشین",
      description: "کاربران کارمند فعال را به ماشین‌ها تخصیص دهید؛ تخصیص‌های غیرفعال قابل بازگشت نیستند.",
      path: "/machines/admin/operator-assignments/",
      queryKey: "machine-operator-assignments",
      create: true,
      edit: false,
      remove: false,
      createLabel: "تخصیص اپراتور",
      createPermission: "machines.manage_machine",
      columns: [
        { key: "machine", header: "ماشین", render: (r) => shortCode(r.machine_id) },
        { key: "operator", header: "اپراتور", render: (r) => shortCode(r.operator_id) },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
        { key: "assigned", header: "زمان تخصیص", render: (r) => <span className="small muted">{formatDateTime(r.assigned_at as string)}</span> },
        { key: "ended", header: "زمان پایان", render: (r) => <span className="small muted">{formatDateTime(r.ended_at as string)}</span> },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      ],
      fields: [
        machineField({ span: 2 }),
        fieldFrom("operator", "شناسه اپراتور (UUID کاربر کارمند)", "text", {
          required: true,
          span: 2,
          placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
        }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      rowActions: [
        {
          label: "غیرفعال‌سازی",
          tone: "danger",
          permission: "machines.manage_machine",
          visible: (row) => Boolean(row.is_active),
          confirm: {
            title: "غیرفعال‌سازی تخصیص اپراتور",
            message: "با غیرفعال‌سازی، این اپراتور دیگر به این ماشین تخصیص فعال نخواهد داشت. ادامه می‌دهید؟",
            confirmLabel: "غیرفعال‌سازی",
            danger: true,
          },
          run: (row) =>
            apiFetch(`/machines/admin/operator-assignments/${String(row.id)}/deactivate/`, {
              method: "POST",
              body: { request_id: newKey() },
              idempotency: true,
            }),
          successMessage: "تخصیص اپراتور غیرفعال شد.",
        },
      ],
      emptyTitle: "تخصیص اپراتوری ثبت نشده است",
    };

    const maintenances: ResourceConfig<Row> = {
      title: "برنامه تعمیر و نگهداری",
      description: "ثبت و پیگیری تعمیرات پیشگیرانه و اصلاحی ماشین‌ها.",
      path: "/machines/admin/maintenances/",
      queryKey: "machine-maintenances",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت تعمیرات",
      createPermission: "machines.manage_machine",
      columns: [
        { key: "machine", header: "ماشین", render: (r) => shortCode(r.machine_id) },
        { key: "title", header: "عنوان", render: (r) => <span className="strong">{String(r.title ?? "—")}</span> },
        { key: "type", header: "نوع", render: (r) => <StatusBadge kind="maintenance_type" value={String(r.maintenance_type ?? "")} dot={false} /> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="maintenance_status" value={String(r.status ?? "")} /> },
        { key: "scheduled", header: "بازه برنامه‌ریزی", render: (r) => <span className="small muted">{formatDateTime(r.scheduled_start_at as string)} تا {formatDateTime(r.scheduled_end_at as string)}</span> },
        { key: "actual", header: "شروع / پایان واقعی", render: (r) => <span className="small muted">{formatDateTime(r.actual_start_at as string)} / {formatDateTime(r.actual_end_at as string)}</span> },
      ],
      fields: [
        machineField({ span: 2 }),
        fieldFrom("title", "عنوان", "text", { required: true }),
        selectField("maintenance_type", "نوع تعمیرات", MAINTENANCE_TYPE_OPTIONS, { required: true }),
        fieldFrom("scheduled_start_at", "شروع برنامه‌ریزی‌شده", "datetime", { required: true }),
        fieldFrom("scheduled_end_at", "پایان برنامه‌ریزی‌شده", "datetime", { required: true }),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      rowActions: [
        {
          label: "شروع تعمیرات",
          permission: "machines.manage_machine",
          visible: (row) => row.status === "scheduled",
          confirm: {
            title: "شروع تعمیرات",
            message: "با شروع تعمیرات، وضعیت ماشین به «در حال تعمیر» تغییر می‌کند. ادامه می‌دهید؟",
            confirmLabel: "شروع",
          },
          run: (row) =>
            apiFetch(`/machines/admin/maintenances/${String(row.id)}/start/`, {
              method: "POST",
              body: { request_id: newKey() },
              idempotency: true,
            }),
          successMessage: "تعمیرات آغاز شد.",
        },
        {
          label: "تکمیل تعمیرات",
          permission: "machines.manage_machine",
          visible: (row) => row.status === "in_progress",
          form: {
            title: "تکمیل تعمیرات",
            fields: [fieldFrom("notes", "یادداشت تکمیل (اختیاری)", "textarea", { span: 2 })],
            submitLabel: "ثبت تکمیل",
            submit: (row, body) =>
              apiFetch(`/machines/admin/maintenances/${String(row.id)}/complete/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "تعمیرات تکمیل شد.",
          run: (row) =>
            apiFetch(`/machines/admin/maintenances/${String(row.id)}/complete/`, {
              method: "POST",
              body: { request_id: newKey() },
              idempotency: true,
            }),
        },
      ],
      emptyTitle: "تعمیراتی ثبت نشده است",
    };

    const downtimes: ResourceConfig<Row> = {
      title: "توقف‌های ماشین",
      description: "ثبت خرابی، توقف تعمیراتی یا سایر توقف‌ها و بستن آن‌ها پس از رفع مشکل.",
      path: "/machines/admin/downtimes/",
      queryKey: "machine-downtimes",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت توقف",
      createPermission: "machines.log_downtime",
      columns: [
        { key: "machine", header: "ماشین", render: (r) => shortCode(r.machine_id) },
        { key: "type", header: "نوع توقف", render: (r) => <StatusBadge kind="downtime_type" value={String(r.downtime_type ?? "")} dot={false} /> },
        { key: "reason", header: "دلیل", render: (r) => String(r.reason ?? "—") },
        { key: "started", header: "زمان شروع", render: (r) => <span className="small muted">{formatDateTime(r.started_at as string)}</span> },
        {
          key: "ended",
          header: "وضعیت",
          render: (r) => (r.ended_at ? <Badge tone="success">پایان‌یافته {formatDateTime(r.ended_at as string)}</Badge> : <Badge tone="warn">باز</Badge>),
        },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      ],
      fields: [
        machineField({ span: 2 }),
        selectField("downtime_type", "نوع توقف", DOWNTIME_TYPE_OPTIONS, { required: true }),
        fieldFrom("reason", "دلیل توقف", "text", { required: true }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      rowActions: [
        {
          label: "پایان توقف",
          permission: "machines.log_downtime",
          visible: (row) => !row.ended_at,
          form: {
            title: "ثبت پایان توقف",
            fields: [fieldFrom("notes", "یادداشت پایان توقف (اختیاری)", "textarea", { span: 2 })],
            submitLabel: "ثبت پایان توقف",
            submit: (row, body) =>
              apiFetch(`/machines/admin/downtimes/${String(row.id)}/end/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "توقف ماشین پایان یافت.",
          run: (row) =>
            apiFetch(`/machines/admin/downtimes/${String(row.id)}/end/`, {
              method: "POST",
              body: { request_id: newKey() },
              idempotency: true,
            }),
        },
      ],
      emptyTitle: "توقفی ثبت نشده است",
    };

    const logs: ResourceConfig<Row> = {
      title: "گزارش تولید ماشین‌ها",
      description: "سابقه اجرای مراحل تولید روی ماشین‌ها؛ این فهرست فقط خواندنی است.",
      path: "/machines/admin/production-logs/",
      queryKey: "machine-production-logs",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "machine", header: "ماشین", render: (r) => shortCode(r.machine_id) },
        { key: "job", header: "کار تولید", render: (r) => shortCode(r.production_job_id) },
        { key: "stage", header: "مرحله", render: (r) => shortCode(r.production_stage_id) },
        { key: "operator", header: "اپراتور", render: (r) => shortCode(r.operator_id) },
        { key: "started", header: "شروع", render: (r) => <span className="small muted">{formatDateTime(r.started_at as string)}</span> },
        { key: "ended", header: "پایان", render: (r) => <span className="small muted">{formatDateTime(r.ended_at as string)}</span> },
        {
          key: "good",
          header: "سالم / معیوب",
          render: (r) => (
            <span className="mono small">
              {toFaDigits(String(r.good_quantity ?? "—"))} / {toFaDigits(String(r.defective_quantity ?? "—"))}
            </span>
          ),
        },
      ],
      emptyTitle: "گزارش تولیدی ثبت نشده است",
    };

    return { machines, capabilities, compatibilities, operators, maintenances, downtimes, logs };
  }, [canViewInventory]);

  const tabs = [
    { id: "machines", label: "ماشین‌ها", icon: Printer },
    { id: "capabilities", label: "قابلیت‌ها", icon: Settings2 },
    { id: "compatibilities", label: "سازگاری مواد", icon: Settings2 },
    { id: "operators", label: "اپراتورها", icon: Settings2 },
    { id: "maintenances", label: "تعمیرات", icon: Wrench },
    { id: "downtimes", label: "توقف‌ها", icon: Wrench },
    { id: "logs", label: "گزارش تولید", icon: Printer },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="ماشین‌ها و تجهیزات"
        subtitle="مدیریت ماشین‌ها، قابلیت‌ها، سازگاری مواد، تخصیص اپراتور، تعمیرات، توقف‌ها و گزارش تولید."
      />

      {!canManage ? (
        <Alert tone="info">
          شما مجوز مشاهده ماشین‌ها را دارید؛ برای ایجاد یا تغییر ماشین‌ها، قابلیت‌ها، سازگاری‌ها، اپراتورها و تعمیرات به مجوز{" "}
          <span className="mono">machines.manage_machine</span> نیاز است.
          {canLogDowntime ? " ثبت و پایان توقف‌ها با مجوز شما ممکن است." : " برای ثبت توقف به مجوز machines.log_downtime نیاز است."}
        </Alert>
      ) : null}

      <Tabs tabs={tabs} active={tab} onChange={(id) => setTab(id as TabId)} />

      {tab === "machines" && <ResourceManager config={configs.machines} />}
      {tab === "capabilities" && <ResourceManager config={configs.capabilities} />}
      {tab === "compatibilities" && <ResourceManager config={configs.compatibilities} />}
      {tab === "operators" && (
        <>
          <Alert tone="info">
            برای مدیریت کاربران کارمند می‌توانید از بخش مشتریان / کاربران استفاده کنید. شناسه کاربری اپراتور باید UUID یک کاربر کارمند فعال باشد.
          </Alert>
          <ResourceManager config={configs.operators} />
        </>
      )}
      {tab === "maintenances" && <ResourceManager config={configs.maintenances} />}
      {tab === "downtimes" && <ResourceManager config={configs.downtimes} />}
      {tab === "logs" && <ResourceManager config={configs.logs} />}

      <div className="small muted">
        برای مشاهده کارهای تولید از <Link to="/console/production" className="link">بخش تولید</Link> استفاده کنید.
      </div>
    </div>
  );
}
