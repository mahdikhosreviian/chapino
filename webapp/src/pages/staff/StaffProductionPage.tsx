import { useMemo, useState } from "react";
import { Factory, ListOrdered } from "lucide-react";
import { formatDateTime, toFaDigits, toman } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import { Alert, PageHead, StatusBadge, Tabs } from "../../components/ui";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId = "jobs" | "templates";

export function StaffProductionPage() {
  const { hasPermission } = useAuth();
  const canManageJob = hasPermission("production.manage_productionjob");
  const canManageTemplate = hasPermission("production.manage_stagetemplate");
  const [tab, setTab] = useState<TabId>("jobs");

  const orderField = (required = true): FormField => ({
    ...fieldFrom("order", "سفارش", "select", { required, span: 2 }),
    optionsFrom: { path: "/orders/admin/", labelKey: "order_number", hintKey: "status" },
  });

  const jobsConfig: ResourceConfig<Row> = useMemo(
    () => ({
      title: "کارهای تولید",
      description:
        "برای هر سفارش یک کار تولید ایجاد می‌شود؛ مراحل تولید، ماشین‌ها، اپراتورها، مصرف مواد، ضایعات، کنترل کیفیت و برون‌سپاری از صفحه جزئیات کار مدیریت می‌شوند.",
      path: "/production/admin/jobs/",
      queryKey: "production-jobs",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ایجاد کار تولید",
      createPermission: "production.manage_productionjob",
      searchable: true,
      searchPlaceholder: "جست‌وجو بر اساس شماره کار، سفارش، …",
      detailPath: (row) => `/console/production/jobs/${String(row.id)}`,
      detailLabel: "مدیریت کار",
      columns: [
        { key: "job_number", header: "شماره کار", render: (r) => <span className="mono small">{String(r.job_number ?? "—")}</span> },
        {
          key: "order",
          header: "سفارش",
          render: (r) => <span className="mono small">{String(r.order_id ?? "—").slice(0, 8)}…</span>,
        },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="job" value={String(r.status ?? "")} /> },
        {
          key: "approved",
          header: "نسخه‌های تأییدشده",
          render: (r) => {
            const versions = Array.isArray(r.approved_versions) ? r.approved_versions : [];
            return <span className="mono">{toFaDigits(versions.length)}</span>;
          },
        },
        {
          key: "planned",
          header: "شروع برنامه‌ریزی‌شده",
          render: (r) => <span className="small muted">{formatDateTime(r.planned_start_at as string)}</span>,
        },
        {
          key: "actual_start",
          header: "شروع واقعی",
          render: (r) => <span className="small muted">{formatDateTime(r.actual_start_at as string)}</span>,
        },
        {
          key: "cost",
          header: "هزینه واقعی",
          render: (r) =>
            r.actual_cost_toman !== null && r.actual_cost_toman !== undefined ? (
              <span className="mono small">{toman(Number(r.actual_cost_toman))}</span>
            ) : (
              "—"
            ),
        },
        {
          key: "created",
          header: "زمان ایجاد",
          render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span>,
        },
      ],
      fields: [
        orderField(true),
        fieldFrom("order_item", "شناسه قلم سفارش (اختیاری)", "text", {
          placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
          hint: "در صورت خالی بودن، کار برای کل سفارش ایجاد می‌شود.",
        }),
        fieldFrom("planned_start_at", "زمان شروع برنامه‌ریزی‌شده (اختیاری)", "datetime"),
      ],
      emptyTitle: "کار تولیدی ثبت نشده است",
      emptyDescription: "پس از آماده شدن فایل برای تولید، نخستین کار تولید را ایجاد کنید.",
    }),
    [],
  );

  const templatesConfig: ResourceConfig<Row> = useMemo(
    () => ({
      title: "الگوهای مراحل تولید",
      description: "الگوهای مراحل قابل استفاده برای محصولات؛ ترتیب، نیاز به کنترل کیفیت و مدت زمان برنامه‌ریزی‌شده هر مرحله را تعیین می‌کنند.",
      path: "/production/admin/stage-templates/",
      queryKey: "production-stage-templates",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن الگوی مرحله",
      createPermission: "production.manage_stagetemplate",
      editPermission: "production.manage_stagetemplate",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام مرحله", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "product", header: "محصول", render: (r) => shortCode(r.product_id) },
        { key: "sequence", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sequence ?? "—"))}</span> },
        { key: "qc", header: "کنترل کیفیت", render: (r) => yesNo(r.requires_quality_check) },
        {
          key: "duration",
          header: "مدت برنامه‌ریزی (دقیقه)",
          render: (r) =>
            r.planned_duration_minutes !== null && r.planned_duration_minutes !== undefined ? (
              <span className="mono">{toFaDigits(String(r.planned_duration_minutes))}</span>
            ) : (
              "—"
            ),
        },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
        { key: "updated", header: "آخرین تغییر", render: (r) => <span className="small muted">{formatDateTime(r.updated_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("product", "محصول (اختیاری)", "select"),
          optionsFrom: { path: "/catalog/admin/products/", labelKey: "name", hintKey: "sku" },
        },
        fieldFrom("code", "کد مرحله", "text", { required: true }),
        fieldFrom("name", "نام مرحله", "text", { required: true }),
        fieldFrom("sequence", "ترتیب", "number", { required: true, integer: true, min: 1, defaultValue: 1 }),
        checkField("requires_quality_check", "نیازمند کنترل کیفیت", false),
        fieldFrom("planned_duration_minutes", "مدت برنامه‌ریزی‌شده (دقیقه)", "number", { integer: true, min: 0 }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام مرحله", "text", { required: true }),
        checkField("requires_quality_check", "نیازمند کنترل کیفیت", false),
        fieldFrom("planned_duration_minutes", "مدت برنامه‌ریزی‌شده (دقیقه)", "number", { integer: true, min: 0 }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      ],
      emptyTitle: "الگوی مرحله‌ای ثبت نشده است",
      emptyDescription: "برای شروع، الگوهای مراحل تولید (مثل طراحی، چاپ، برش، صحافی) را تعریف کنید.",
    }),
    [],
  );

  return (
    <div className="stack-lg">
      <PageHead
        title="تولید و مراحل"
        subtitle="مدیریت کارهای تولید سفارش‌ها، مراحل، ماشین‌ها، اپراتورها، مصرف مواد، ضایعات، کنترل کیفیت و برون‌سپاری."
      />

      {!canManageJob && !canManageTemplate ? (
        <Alert tone="info">
          شما مجوز مشاهده کارهای تولید را دارید؛ برای ایجاد یا تغییر کارها و الگوهای مراحل به مجوز مدیریت تولید نیاز است.
        </Alert>
      ) : null}

      <Tabs
        tabs={[
          { id: "jobs", label: "کارهای تولید", icon: Factory },
          { id: "templates", label: "الگوهای مراحل", icon: ListOrdered },
        ]}
        active={tab}
        onChange={(id) => setTab(id as TabId)}
      />

      {tab === "jobs" ? <ResourceManager config={jobsConfig} /> : <ResourceManager config={templatesConfig} />}
    </div>
  );
}
