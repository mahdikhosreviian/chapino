import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  Clock,
  Gauge,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Wrench,
} from "lucide-react";
import { apiFetch, faErrorMessage, newKey } from "../../api/client";
import { formatDateTime, formatQty, toFaDigits, toman } from "../../api/labels";
import type {
  OutsourcedProduction,
  ProductionEstimate,
  ProductionIssue,
  ProductionJob,
  ProductionQualityCheck,
  ProductionStage,
} from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  ConfirmDialog,
  ErrorBlock,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  PageHead,
  StatusBadge,
} from "../../components/ui";
import { DetailTitle, ErrorNotice, Section } from "../../components/kit";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { checkField, fieldFrom, jsonField, latinNum, selectField, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;

function stageFieldOptions(stages: ProductionStage[]) {
  return stages.map((stage) => ({
    value: stage.id,
    label: `${toFaDigits(stage.sequence)}. ${stage.name} (${stage.code}) — ${stage.status}`,
  }));
}

export function StaffProductionJobDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();

  const canExecute = hasPermission("production.execute_production");
  const canManageJob = hasPermission("production.manage_productionjob");
  const canRecordCost = hasPermission("production.record_cost");
  const canRecordUsage =
    hasPermission("production.record_materialusage") && hasPermission("inventory.consume_stock");
  const canManageQc = hasPermission("production.manage_qualitycheck");
  const canManageOutsourcing = hasPermission("production.manage_outsourcing");

  const [selectedStageId, setSelectedStageId] = useState("");
  const [confirm, setConfirm] = useState<{ title: string; message: string; run: () => Promise<unknown> } | null>(null);
  const [pauseOpen, setPauseOpen] = useState(false);
  const [costOpen, setCostOpen] = useState(false);
  const [stagePause, setStagePause] = useState<ProductionStage | null>(null);
  const [stageComplete, setStageComplete] = useState<ProductionStage | null>(null);
  const [assignMachine, setAssignMachine] = useState<ProductionStage | null>(null);
  const [assignOperator, setAssignOperator] = useState<ProductionStage | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const jobQuery = useQuery<ProductionJob>({
    queryKey: ["staff-production-job", id],
    queryFn: () => apiFetch<ProductionJob>(`/production/admin/jobs/${id}/`),
    enabled: Boolean(id),
  });

  const estimateQuery = useQuery<ProductionEstimate>({
    queryKey: ["staff-production-job-estimate", id],
    queryFn: () => apiFetch<ProductionEstimate>(`/production/admin/jobs/${id}/estimate/`),
    enabled: Boolean(id),
    retry: false,
  });

  const job = jobQuery.data;
  const stages = useMemo(
    () => [...(job?.stages ?? [])].sort((a, b) => a.sequence - b.sequence),
    [job?.stages],
  );
  const selectedStage = stages.find((stage) => stage.id === selectedStageId) ?? null;

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-production-job", id] });
    await queryClient.invalidateQueries({ queryKey: ["staff-production-job-estimate", id] });
  };

  const post = (path: string, body: Record<string, unknown> = {}) =>
    apiFetch(path, { method: "POST", body: { request_id: newKey(), ...body }, idempotency: true });

  const runPost = async (path: string, body: Record<string, unknown>, successMessage: string) => {
    try {
      await post(path, body);
      toast.success(successMessage);
      await refresh();
    } catch (error) {
      toast.error(faErrorMessage(error));
      throw error;
    }
  };

  const confirmMutation = useMutation({
    mutationFn: async () => {
      if (!confirm) return;
      await confirm.run();
    },
    onSettled: () => setConfirmBusy(false),
  });

  const executeConfirm = () => {
    if (!confirm) return;
    setConfirmBusy(true);
    confirmMutation.mutate();
  };

  const stageField = (required = false): FormField =>
    selectField("stage", "مرحله تولید (اختیاری)", stageFieldOptions(stages), { required });

  const jobColumns = [
    {
      key: "number",
      header: "شماره کار",
      render: (r: Row) => <span className="mono small">{String(r.job_number ?? "—")}</span>,
    },
    { key: "status", header: "وضعیت", render: (r: Row) => <StatusBadge kind="job" value={String(r.status ?? "")} /> },
    { key: "stage", header: "مرحله", render: (r: Row) => shortCode(r.stage_id) },
    { key: "title", header: "عنوان", render: (r: Row) => <span className="strong">{String(r.title ?? "—")}</span> },
    { key: "type", header: "نوع", render: (r: Row) => <span className="mono small">{String(r.issue_type ?? "—")}</span> },
    { key: "blocking", header: "بازدارنده", render: (r: Row) => yesNo(r.is_blocking) },
    {
      key: "resolution",
      header: "یادداشت رفع",
      render: (r: Row) => <span className="small">{String(r.resolution_note ?? "—") || "—"}</span>,
    },
  ];

  const issuesConfig: ResourceConfig<ProductionIssue & Row> = {
    title: "مسائل و موانع تولید",
    description: "ثبت و پیگیری مسائل کار تولید؛ مسائل بازدارنده باید پیش از تکمیل مرحله رفع شوند.",
    path: `/production/admin/jobs/${id}/issues/`,
    queryKey: `production-job-issues-${id}`,
    create: canManageJob,
    edit: false,
    remove: false,
    createLabel: "ثبت مسئله",
    createPermission: "production.manage_productionjob",
    columns: jobColumns,
    fields: [
      stageField(false),
      fieldFrom("issue_type", "نوع مسئله", "text", { required: true, placeholder: "مثلاً machine_jam" }),
      fieldFrom("title", "عنوان", "text", { required: true }),
      checkField("is_blocking", "بازدارنده است", false),
      fieldFrom("description", "توضیح", "textarea", { span: 2 }),
    ],
    rowActions: [
      {
        label: "ثبت رفع",
        permission: "production.manage_productionjob",
        visible: (row) => row.status === "open",
        form: {
          title: "ثبت رفع مسئله",
          fields: [fieldFrom("resolution_note", "یادداشت رفع", "textarea", { required: true, span: 2 })],
          submitLabel: "ثبت رفع",
          submit: (row, body) =>
            apiFetch<ProductionIssue>(`/production/admin/issues/${row.id}/resolve/`, {
              method: "POST",
              body,
              idempotency: true,
            }),
        },
        successMessage: "مسئله رفع شد.",
        // executeAction is unused when form is provided; kept for type completeness.
        run: (row, ctx) =>
          apiFetch<ProductionIssue>(`/production/admin/issues/${row.id}/resolve/`, {
            method: "POST",
            body: { request_id: newKey(), resolution_note: ctx.reason ?? "" },
            idempotency: true,
          }),
      },
    ],
    emptyTitle: "مسئله‌ای ثبت نشده است",
  };

  const qcConfig: ResourceConfig<ProductionQualityCheck & Row> = {
    title: "کنترل کیفیت",
    description: "ثبت بازرسی‌های کیفی مراحل و تصمیم‌گیری درباره نتیجه آن‌ها.",
    path: `/production/admin/jobs/${id}/quality-checks/`,
    queryKey: `production-job-qc-${id}`,
    create: canManageQc,
    edit: false,
    remove: false,
    createLabel: "ثبت کنترل کیفیت",
    createPermission: "production.manage_qualitycheck",
    columns: [
      { key: "stage", header: "مرحله", render: (r) => shortCode(r.stage_id) },
      { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="quality_check" value={String(r.status ?? "")} /> },
      { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
      { key: "checked", header: "زمان بررسی", render: (r) => <span className="small muted">{formatDateTime(r.checked_at as string)}</span> },
      { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      {
        key: "checklist",
        header: "چک‌لیست",
        render: (r) => (
          <JsonDetails value={r.checklist ?? {}} summary="نمایش چک‌لیست" />
        ),
      },
    ],
    fields: [
      stageField(false),
      jsonField("checklist", "چک‌لیست (JSON اختیاری)", { span: 2 }),
      fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
    ],
    rowActions: [
      {
        label: "ثبت تصمیم",
        permission: "production.manage_qualitycheck",
        visible: (row) => row.status === "pending",
        form: {
          title: "تصمیم کنترل کیفیت",
          fields: [
            selectField(
              "status",
              "نتیجه",
              [
                { value: "passed", label: "تأییدشده (passed)" },
                { value: "failed", label: "ردشده (failed)" },
              ],
              { required: true, span: 2 },
            ),
            fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
          ],
          submitLabel: "ثبت تصمیم",
          submit: (row, body) =>
            apiFetch<ProductionQualityCheck>(`/production/admin/quality-checks/${row.id}/decide/`, {
              method: "POST",
              body,
              idempotency: true,
            }),
        },
        successMessage: "تصمیم کنترل کیفیت ثبت شد.",
        run: (row) => apiFetch(`/production/admin/quality-checks/${row.id}/decide/`, { method: "POST", body: { request_id: newKey(), status: "passed" }, idempotency: true }),
      },
    ],
    emptyTitle: "کنترل کیفی ثبت نشده است",
  };

  const outsourcingConfig: ResourceConfig<OutsourcedProduction & Row> = {
    title: "برون‌سپاری",
    description: "ثبت کارهای برون‌سپاری‌شده مراحل تولید و پیگیری شروع و تکمیل آن‌ها.",
    path: `/production/admin/jobs/${id}/outsourcing/`,
    queryKey: `production-job-outsourcing-${id}`,
    create: canManageOutsourcing,
    edit: false,
    remove: false,
    createLabel: "ثبت برون‌سپاری",
    createPermission: "production.manage_outsourcing",
    columns: [
      { key: "stage", header: "مرحله", render: (r) => shortCode(r.stage_id) },
      { key: "supplier", header: "تأمین‌کننده", render: (r) => <span className="strong">{String(r.supplier_name ?? "—")}</span> },
      { key: "description", header: "توضیح", render: (r) => <span className="small">{String(r.description ?? "—") || "—"}</span> },
      { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="outsourcing" value={String(r.status ?? "")} /> },
      {
        key: "cost",
        header: "هزینه",
        render: (r) =>
          r.cost_toman !== null && r.cost_toman !== undefined ? <span className="mono small">{toman(Number(r.cost_toman))}</span> : "—",
      },
      { key: "reference", header: "ارجاع خارجی", render: (r) => <span className="mono small ltr">{String(r.external_reference ?? "—") || "—"}</span> },
    ],
    fields: [
      stageField(false),
      fieldFrom("supplier_name", "نام تأمین‌کننده", "text", { required: true }),
      fieldFrom("cost_toman", "هزینه برآوردی (تومان، اختیاری)", "number", { integer: true, min: 0 }),
      fieldFrom("external_reference", "شماره / ارجاع خارجی (اختیاری)", "text"),
      fieldFrom("description", "توضیح", "textarea", { span: 2 }),
    ],
    rowActions: [
      {
        label: "شروع",
        permission: "production.manage_outsourcing",
        visible: (row) => row.status === "planned",
        run: (row) =>
          apiFetch(`/production/admin/outsourcing/${row.id}/start/`, {
            method: "POST",
            body: { request_id: newKey() },
            idempotency: true,
          }),
        successMessage: "برون‌سپاری آغاز شد.",
      },
      {
        label: "تکمیل",
        permission: "production.manage_outsourcing",
        visible: (row) => row.status === "in_progress",
        form: {
          title: "تکمیل برون‌سپاری",
          fields: [
            fieldFrom("cost_toman", "هزینه نهایی (تومان، اختیاری)", "number", { integer: true, min: 0 }),
            fieldFrom("external_reference", "ارجاع خارجی (اختیاری)", "text"),
          ],
          submitLabel: "ثبت تکمیل",
          submit: (row, body) =>
            apiFetch<OutsourcedProduction>(`/production/admin/outsourcing/${row.id}/complete/`, {
              method: "POST",
              body,
              idempotency: true,
            }),
        },
        successMessage: "برون‌سپاری تکمیل شد.",
        run: (row) =>
          apiFetch(`/production/admin/outsourcing/${row.id}/complete/`, {
            method: "POST",
            body: { request_id: newKey() },
            idempotency: true,
          }),
      },
    ],
    emptyTitle: "برون‌سپاری ثبت نشده است",
  };

  const usageConfig: ResourceConfig<Row> | null = selectedStage
    ? {
        title: "مصرف مواد مرحله",
        description: "ثبت مصرف مواد از انبار برای این مرحله؛ نیازمند هر دو مجوز production.record_materialusage و inventory.consume_stock است.",
        path: `/production/admin/stages/${selectedStage.id}/material-usages/`,
        queryKey: `production-stage-usage-${selectedStage.id}`,
        create: canRecordUsage,
        edit: false,
        remove: false,
        createLabel: "ثبت مصرف مواد",
        createPermission: "production.record_materialusage",
        columns: [
          { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
          { key: "location", header: "محل انبار", render: (r) => shortCode(r.location_id) },
          { key: "lot", header: "لات", render: (r) => shortCode(r.lot_id) },
          {
            key: "quantity",
            header: "مقدار",
            render: (r) => (
              <span className="mono">
                {formatQty(String(r.quantity ?? ""))} {String(r.unit ?? "")}
              </span>
            ),
          },
          { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
        ],
        fields: [
          {
            ...fieldFrom("material", "ماده", "select", { required: true, span: 2 }),
            optionsFrom: { path: "/inventory/admin/materials/", labelKey: "name", hintKey: "code" },
          },
          {
            ...fieldFrom("location", "محل انبار", "select", { required: true, span: 2 }),
            optionsFrom: { path: "/inventory/admin/locations/", labelKey: "name", hintKey: "code" },
          },
          fieldFrom("quantity", "مقدار مصرف", "text", { required: true, placeholder: "مثلاً 12.5" }),
          fieldFrom("reason", "دلیل مصرف", "text", { required: true }),
          fieldFrom("lot", "شناسه لات (اختیاری)", "text", { placeholder: "UUID لات" }),
          fieldFrom("reservation", "شناسه رزرو (اختیاری)", "text", { placeholder: "UUID رزرو" }),
        ],
        transformCreate: (body, values) => {
          const next: Record<string, unknown> = { ...body };
          const quantity = latinNum(values, "quantity");
          if (quantity !== undefined) next.quantity = quantity;
          return next;
        },
        emptyTitle: "مصرف موادی برای این مرحله ثبت نشده است",
      }
    : null;

  const wasteConfig: ResourceConfig<Row> | null = selectedStage
    ? {
        title: "ضایعات مرحله",
        description: "ثبت ضایعات این مرحله.",
        path: `/production/admin/stages/${selectedStage.id}/waste/`,
        queryKey: `production-stage-waste-${selectedStage.id}`,
        create: canRecordUsage,
        edit: false,
        remove: false,
        createLabel: "ثبت ضایعات",
        createPermission: "production.record_materialusage",
        columns: [
          { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
          { key: "quantity", header: "مقدار", render: (r) => <span className="mono">{formatQty(String(r.quantity ?? ""))} {String(r.unit ?? "")}</span> },
          { key: "reason", header: "دلیل", render: (r) => String(r.reason ?? "—") },
          { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
        ],
        fields: [
          fieldFrom("quantity", "مقدار ضایعات", "text", { required: true, placeholder: "مثلاً 1.25" }),
          fieldFrom("reason", "دلیل ضایعات", "text", { required: true }),
          fieldFrom("unit", "واحد (اختیاری)", "text", { placeholder: "مثلاً sheet" }),
          {
            ...fieldFrom("material", "ماده (اختیاری)", "select"),
            optionsFrom: { path: "/inventory/admin/materials/", labelKey: "name", hintKey: "code" },
          },
          {
            ...fieldFrom("location", "محل انبار (اختیاری)", "select"),
            optionsFrom: { path: "/inventory/admin/locations/", labelKey: "name", hintKey: "code" },
          },
          fieldFrom("lot", "شناسه لات (اختیاری)", "text"),
          fieldFrom("reservation", "شناسه رزرو (اختیاری)", "text"),
        ],
        transformCreate: (body, values) => {
          const next: Record<string, unknown> = { ...body };
          const quantity = latinNum(values, "quantity");
          if (quantity !== undefined) next.quantity = quantity;
          return next;
        },
        emptyTitle: "ضایعاتی برای این مرحله ثبت نشده است",
      }
    : null;

  if (jobQuery.isLoading) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات کار تولید" />
        <LoadingBlock />
      </div>
    );
  }
  if (jobQuery.isError || !job) {
    return (
      <div className="stack-lg">
        <PageHead title="جزئیات کار تولید" />
        <ErrorBlock error={jobQuery.error} onRetry={() => void jobQuery.refetch()} />
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/production"
        backLabel="بازگشت به تولید"
        title={`کار تولید ${job.job_number}`}
        subtitle={`سفارش ${job.order_id}`}
        badges={<StatusBadge kind="job" value={job.status} />}
        actions={
          <>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => void refresh()}>
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {canExecute && job.status === "planned" && (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() =>
                  setConfirm({
                    title: "شروع کار تولید",
                    message: "آیا اجرای این کار تولید آغاز شود؟ پیش‌نیازهای آمادگی تولید باید برقرار باشند.",
                    run: async () => {
                      await runPost(`/production/admin/jobs/${job.id}/start/`, {}, "کار تولید آغاز شد.");
                      setConfirm(null);
                    },
                  })
                }
              >
                <Play size={14} />
                شروع کار
              </button>
            )}
            {canExecute && job.status === "in_progress" && (
              <>
                <button type="button" className="btn btn-sm btn-soft" onClick={() => setPauseOpen(true)}>
                  <Pause size={14} />
                  توقف موقت
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() =>
                    setConfirm({
                      title: "تکمیل کار تولید",
                      message: "با تکمیل کار تولید، همه مراحل باید تکمیل شده باشند و مسئله بازدارنده‌ای باقی نمانده باشد.",
                      run: async () => {
                        await runPost(`/production/admin/jobs/${job.id}/complete/`, {}, "کار تولید تکمیل شد.");
                        setConfirm(null);
                      },
                    })
                  }
                >
                  <CheckCircle2 size={14} />
                  تکمیل کار
                </button>
              </>
            )}
            {canExecute && job.status === "paused" && (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() =>
                  setConfirm({
                    title: "ادامه کار تولید",
                    message: "اجرای کار تولید از سر گرفته می‌شود.",
                    run: async () => {
                      await runPost(`/production/admin/jobs/${job.id}/resume/`, {}, "کار تولید ادامه یافت.");
                      setConfirm(null);
                    },
                  })
                }
              >
                <RotateCcw size={14} />
                ادامه کار
              </button>
            )}
            {canRecordCost && (
              <button type="button" className="btn btn-sm btn-soft" onClick={() => setCostOpen(true)}>
                ثبت هزینه واقعی
              </button>
            )}
          </>
        }
      />

      {job.pause_reason && job.status === "paused" ? (
        <Alert tone="warn" icon={<Pause size={18} />} title="دلیل توقف کار">
          {job.pause_reason}
        </Alert>
      ) : null}

      <Section title="مشخصات کار تولید">
        <KeyValue
          columns={2}
          items={[
            {
              label: "سفارش",
              value: (
                <Link to={`/console/orders/${job.order_id}`} className="mono small">
                  {job.order_id}
                </Link>
              ),
            },
            { label: "قلم سفارش", value: shortCode(job.order_item_id) },
            { label: "شماره کار", value: <span className="mono">{job.job_number}</span> },
            { label: "وضعیت", value: <StatusBadge kind="job" value={job.status} /> },
            { label: "شروع برنامه‌ریزی‌شده", value: formatDateTime(job.planned_start_at) },
            { label: "شروع واقعی", value: formatDateTime(job.actual_start_at) },
            { label: "پایان واقعی", value: formatDateTime(job.actual_end_at) },
            {
              label: "هزینه واقعی",
              value:
                job.actual_cost_toman !== null && job.actual_cost_toman !== undefined ? (
                  <span className="mono">{toman(job.actual_cost_toman)}</span>
                ) : (
                  "—"
                ),
            },
            { label: "دلیل هزینه", value: job.cost_reason || "—" },
            { label: "هش خلاصه آمادگی", value: <span className="mono small ltr" title={job.readiness_snapshot_hash}>{job.readiness_snapshot_hash ? `${job.readiness_snapshot_hash.slice(0, 16)}…` : "—"}</span> },
            { label: "زمان ایجاد", value: formatDateTime(job.created_at) },
            { label: "آخرین به‌روزرسانی", value: formatDateTime(job.updated_at) },
          ]}
        />
        <div style={{ marginTop: 14 }}>
          <JsonDetails value={job.approved_versions ?? []} summary="نمایش نسخه‌های تأییدشده (Snapshot)" />
        </div>
      </Section>

      <Section
        title="برآورد زمان تکمیل"
        subtitle="برآورد محاسبه‌شده توسط سرور بر اساس مدت زمان برنامه‌ریزی‌شده مراحل باقی‌مانده."
        actions={
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => void estimateQuery.refetch()}>
            <Gauge size={14} />
            به‌روزرسانی برآورد
          </button>
        }
      >
        {estimateQuery.isLoading ? (
          <LoadingBlock />
        ) : estimateQuery.isError ? (
          <ErrorNotice error={estimateQuery.error} />
        ) : estimateQuery.data ? (
          <div className="stack">
            {estimateQuery.data.available ? (
              <Alert tone="success" icon={<Clock size={18} />} title="برآورد در دسترس است">
                زمان تخمینی تکمیل: <strong>{formatDateTime(estimateQuery.data.estimated_completion_at)}</strong> — مدت باقی‌مانده:{" "}
                <strong className="mono">{toFaDigits(estimateQuery.data.estimated_remaining_minutes ?? 0)}</strong> دقیقه
              </Alert>
            ) : (
              <Alert tone="warn" icon={<AlertTriangle size={18} />} title="برآورد دقیق در دسترس نیست">
                {estimateQuery.data.reason || "برخی مراحل مدت زمان برنامه‌ریزی‌شده ندارند."}
                {estimateQuery.data.missing_durations.length > 0 ? (
                  <div className="small" style={{ marginTop: 6 }}>
                    مراحل بدون مدت زمان: {estimateQuery.data.missing_durations.join("، ")}
                  </div>
                ) : null}
              </Alert>
            )}
            {estimateQuery.data.stage_estimates.length > 0 ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>مرحله</th>
                      <th>کد</th>
                      <th>وضعیت</th>
                      <th>مدت برنامه‌ریزی (دقیقه)</th>
                      <th>تخمین باقی‌مانده (دقیقه)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {estimateQuery.data.stage_estimates.map((item) => (
                      <tr key={item.stage_id}>
                        <td>{shortCode(item.stage_id)}</td>
                        <td className="mono small">{item.code}</td>
                        <td><StatusBadge kind="stage" value={item.status} /></td>
                        <td className="mono">{item.planned_duration_minutes ?? "—"}</td>
                        <td className="mono">{item.estimated_minutes ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        ) : null}
      </Section>

      <Section
        title="مراحل تولید"
        subtitle="اجرای هر مرحله، تخصیص ماشین و اپراتور، و مشاهده مصرف مواد و ضایعات."
      >
        {stages.length === 0 ? (
          <Alert tone="info">برای این کار تولید مرحله‌ای ثبت نشده است. مراحل از الگوهای مرحله محصول در زمان ایجاد کار ساخته می‌شوند.</Alert>
        ) : (
          <div className="stack">
            {stages.map((stage) => (
              <div key={stage.id} className="panel panel-pad" style={{ boxShadow: "none" }}>
                <div className="row-between" style={{ flexWrap: "wrap", gap: 10, alignItems: "flex-start" }}>
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <span className="mono small muted">#{toFaDigits(stage.sequence)}</span>
                      <strong>{stage.name}</strong>
                      <Badge tone="neutral">{stage.code}</Badge>
                      <StatusBadge kind="stage" value={stage.status} />
                      {stage.requires_quality_check ? <Badge tone="info">نیازمند کنترل کیفیت</Badge> : null}
                    </div>
                    <div className="small muted" style={{ marginTop: 6 }}>
                      شروع: {formatDateTime(stage.actual_start_at)} · پایان: {formatDateTime(stage.actual_end_at)}
                      {stage.good_quantity !== null ? ` · سالم: ${toFaDigits(stage.good_quantity)}` : ""}
                      {stage.defective_quantity !== null ? ` · معیوب: ${toFaDigits(stage.defective_quantity)}` : ""}
                    </div>
                    {stage.pause_reason && stage.status === "paused" ? (
                      <div className="small" style={{ marginTop: 4 }}>دلیل توقف: {stage.pause_reason}</div>
                    ) : null}
                    {stage.notes ? <div className="small muted" style={{ marginTop: 4 }}>یادداشت: {stage.notes}</div> : null}
                  </div>
                  <div className="btn-row" style={{ flexWrap: "wrap", gap: 6 }}>
                    {canExecute && stage.status === "pending" && (
                      <button
                        type="button"
                        className="btn btn-sm btn-primary"
                        onClick={() =>
                          setConfirm({
                            title: `شروع مرحله «${stage.name}»`,
                            message: "اجرای این مرحله آغاز می‌شود؛ پیش‌نیازهای ماشین و مرحله قبل باید برقرار باشند.",
                            run: async () => {
                              await runPost(`/production/admin/stages/${stage.id}/start/`, {}, "مرحله آغاز شد.");
                              setConfirm(null);
                            },
                          })
                        }
                      >
                        <Play size={14} />
                        شروع مرحله
                      </button>
                    )}
                    {canExecute && stage.status === "in_progress" && (
                      <>
                        <button type="button" className="btn btn-sm btn-soft" onClick={() => setStagePause(stage)}>
                          <Pause size={14} />
                          توقف
                        </button>
                        <button type="button" className="btn btn-sm btn-primary" onClick={() => setStageComplete(stage)}>
                          <CheckCircle2 size={14} />
                          تکمیل مرحله
                        </button>
                      </>
                    )}
                    {canExecute && stage.status === "paused" && (
                      <button
                        type="button"
                        className="btn btn-sm btn-primary"
                        onClick={() =>
                          setConfirm({
                            title: `ادامه مرحله «${stage.name}»`,
                            message: "اجرای این مرحله از سر گرفته می‌شود.",
                            run: async () => {
                              await runPost(`/production/admin/stages/${stage.id}/resume/`, {}, "مرحله ادامه یافت.");
                              setConfirm(null);
                            },
                          })
                        }
                      >
                        <RotateCcw size={14} />
                        ادامه
                      </button>
                    )}
                    {canManageJob && stage.status !== "completed" && (
                      <>
                        <button type="button" className="btn btn-sm btn-soft" onClick={() => setAssignMachine(stage)}>
                          <Wrench size={14} />
                          تخصیص ماشین
                        </button>
                        <button type="button" className="btn btn-sm btn-soft" onClick={() => setAssignOperator(stage)}>
                          تخصیص اپراتور
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      className={`btn btn-sm ${selectedStageId === stage.id ? "btn-primary" : "btn-soft"}`}
                      onClick={() => setSelectedStageId(selectedStageId === stage.id ? "" : stage.id)}
                    >
                      <Boxes size={14} />
                      مصرف و ضایعات
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>

      {selectedStage && usageConfig && wasteConfig ? (
        <>
          <Section
            title={`مصرف مواد و ضایعات — ${selectedStage.name}`}
            subtitle={`مرحله #${toFaDigits(selectedStage.sequence)} (${selectedStage.code})`}
            actions={
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSelectedStageId("")}>
                بستن
              </button>
            }
          >
            <div className="stack-lg">
              {!canRecordUsage ? (
                <Alert tone="info">
                  برای ثبت مصرف مواد یا ضایعات به هر دو مجوز <span className="mono">production.record_materialusage</span> و{" "}
                  <span className="mono">inventory.consume_stock</span> نیاز است؛ فهرست‌ها فقط خواندنی هستند.
                </Alert>
              ) : null}
              <ResourceManager config={usageConfig} />
              <ResourceManager config={wasteConfig} />
            </div>
          </Section>
        </>
      ) : null}

      <Section title="مسائل، کنترل کیفیت و برون‌سپاری">
        <div className="stack-lg">
          <ResourceManager config={issuesConfig} />
          <ResourceManager config={qcConfig} />
          <ResourceManager config={outsourcingConfig} />
        </div>
      </Section>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm?.title ?? ""}
        message={confirm?.message ?? ""}
        confirmLabel="تأیید"
        loading={confirmBusy}
        onConfirm={executeConfirm}
        onClose={() => {
          if (!confirmBusy) setConfirm(null);
        }}
      />

      {pauseOpen ? (
        <StaffFormModal
          open
          title="توقف موقت کار تولید"
          fields={[fieldFrom("reason", "دلیل توقف", "textarea", { required: true, span: 2 })]}
          submitLabel="ثبت توقف"
          onSubmit={async (body) => {
            await runPost(`/production/admin/jobs/${job.id}/pause/`, body, "کار تولید متوقف شد.");
            setPauseOpen(false);
          }}
          onClose={() => setPauseOpen(false)}
        />
      ) : null}

      {costOpen ? (
        <StaffFormModal
          open
          title="ثبت هزینه واقعی کار تولید"
          fields={[
            fieldFrom("actual_cost_toman", "هزینه واقعی (تومان)", "number", { required: true, integer: true, min: 0 }),
            fieldFrom("reason", "دلیل ثبت هزینه", "textarea", { required: true, span: 2 }),
          ]}
          submitLabel="ثبت هزینه"
          onSubmit={async (body) => {
            await runPost(`/production/admin/jobs/${job.id}/actual-cost/`, body, "هزینه واقعی ثبت شد.");
            setCostOpen(false);
          }}
          onClose={() => setCostOpen(false)}
        />
      ) : null}

      {stagePause ? (
        <StaffFormModal
          open
          title={`توقف مرحله «${stagePause.name}»`}
          fields={[fieldFrom("reason", "دلیل توقف", "textarea", { required: true, span: 2 })]}
          submitLabel="ثبت توقف"
          onSubmit={async (body) => {
            await runPost(`/production/admin/stages/${stagePause.id}/pause/`, body, "مرحله متوقف شد.");
            setStagePause(null);
          }}
          onClose={() => setStagePause(null)}
        />
      ) : null}

      {stageComplete ? (
        <StaffFormModal
          open
          title={`تکمیل مرحله «${stageComplete.name}»`}
          description="مقدار تولید سالم و معیوب این مرحله را ثبت کنید."
          fields={[
            fieldFrom("good_quantity", "تعداد سالم", "number", { required: true, integer: true, min: 0 }),
            fieldFrom("defective_quantity", "تعداد معیوب", "number", { required: true, integer: true, min: 0 }),
            fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
          ]}
          submitLabel="ثبت تکمیل مرحله"
          onSubmit={async (body) => {
            await runPost(`/production/admin/stages/${stageComplete.id}/complete/`, body, "مرحله تکمیل شد.");
            setStageComplete(null);
          }}
          onClose={() => setStageComplete(null)}
        />
      ) : null}

      {assignMachine ? (
        <StaffFormModal
          open
          title={`تخصیص ماشین به مرحله «${assignMachine.name}»`}
          fields={[
            {
              ...fieldFrom("machine", "ماشین", "select", { required: true, span: 2 }),
              optionsFrom: { path: "/machines/admin/machines/", labelKey: "name", hintKey: "code" },
            },
            fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
          ]}
          submitLabel="تخصیص ماشین"
          onSubmit={async (body) => {
            await runPost(
              `/production/admin/jobs/${job.id}/stages/${assignMachine.id}/assign-machine/`,
              body,
              "ماشین به مرحله تخصیص یافت.",
            );
            setAssignMachine(null);
          }}
          onClose={() => setAssignMachine(null)}
        />
      ) : null}

      {assignOperator ? (
        <StaffFormModal
          open
          title={`تخصیص اپراتور به مرحله «${assignOperator.name}»`}
          description="شناسه کاربر کارمند فعال (UUID) را وارد کنید."
          fields={[
            fieldFrom("operator", "شناسه اپراتور (UUID کاربر کارمند)", "text", {
              required: true,
              span: 2,
              placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
            }),
            fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
          ]}
          submitLabel="تخصیص اپراتور"
          onSubmit={async (body) => {
            await runPost(
              `/production/admin/jobs/${job.id}/stages/${assignOperator.id}/assign-operator/`,
              body,
              "اپراتور به مرحله تخصیص یافت.",
            );
            setAssignOperator(null);
          }}
          onClose={() => setAssignOperator(null)}
        />
      ) : null}
    </div>
  );
}
