import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Download, FileSpreadsheet, Play, RefreshCw } from "lucide-react";
import { apiDownload, apiFetch, triggerBlobDownload } from "../../api/client";
import { cleanParams } from "../../api/hooks";
import { REPORT_TITLES_FA, formatDateTime, toFaDigits } from "../../api/labels";
import type {
  ReportCatalogItem,
  ReportEnvelope,
  ReportExportJob,
} from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  EmptyState,
  ErrorBlock,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  Modal,
  PageHead,
  SmartDataView,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { Section, useProtectedDownload } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { fieldFrom, selectField } from "./shared";

type Row = Record<string, unknown>;
type TabId = "reports" | "exports";

function reportLabel(item: ReportCatalogItem): string {
  return `${REPORT_TITLES_FA[item.code] ?? item.title} (${item.code})`;
}

function formatBytes(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  const bytes = Number(value);
  if (!Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${toFaDigits(bytes)} بایت`;
  if (bytes < 1024 * 1024) return `${toFaDigits((bytes / 1024).toFixed(1))} کیلوبایت`;
  return `${toFaDigits((bytes / (1024 * 1024)).toFixed(2))} مگابایت`;
}

export function StaffReportsPage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission, permissions } = useAuth();

  const canView = hasPermission("reports.view_report");
  const canExport = hasPermission("reports.export_report");

  const [tab, setTab] = useState<TabId>("reports");
  const [selectedCode, setSelectedCode] = useState("");
  const [draftStart, setDraftStart] = useState("");
  const [draftEnd, setDraftEnd] = useState("");
  const [appliedStart, setAppliedStart] = useState("");
  const [appliedEnd, setAppliedEnd] = useState("");
  const [rangeError, setRangeError] = useState("");
  const [exportOpen, setExportOpen] = useState(false);
  const [exportDetailId, setExportDetailId] = useState("");
  const { download: downloadExport, busyId } = useProtectedDownload();

  const catalogQuery = useQuery<ReportCatalogItem[]>({
    queryKey: ["staff-report-catalog"],
    queryFn: () => apiFetch<ReportCatalogItem[]>("/reports/admin/"),
    enabled: canView,
    staleTime: 60_000,
  });

  const catalog = useMemo(
    () => (Array.isArray(catalogQuery.data) ? catalogQuery.data : []),
    [catalogQuery.data],
  );
  const selectedItem = catalog.find((item) => item.code === selectedCode) ?? null;
  const missingPermissions = selectedItem
    ? selectedItem.required_permissions.filter((permission) => !permissions.has(permission))
    : [];
  const selectedAllowed = Boolean(selectedItem) && missingPermissions.length === 0;

  const reportQuery = useQuery<ReportEnvelope>({
    queryKey: ["staff-report-run", selectedCode, appliedStart, appliedEnd],
    queryFn: () =>
      apiFetch<ReportEnvelope>(`/reports/admin/${encodeURIComponent(selectedCode)}/`, {
        query: cleanParams({ start_date: appliedStart, end_date: appliedEnd }),
      }),
    enabled: Boolean(selectedCode) && selectedAllowed,
    retry: false,
  });

  const exportDetailQuery = useQuery<ReportExportJob>({
    queryKey: ["staff-report-export-detail", exportDetailId],
    queryFn: () => apiFetch<ReportExportJob>(`/reports/admin/exports/${exportDetailId}/`),
    enabled: Boolean(exportDetailId) && canExport,
  });

  const applyRange = () => {
    if ((draftStart && !draftEnd) || (!draftStart && draftEnd)) {
      setRangeError("برای بازه سفارشی، تاریخ شروع و پایان را هر دو وارد کنید یا هر دو را خالی بگذارید.");
      return;
    }
    if (draftStart && draftEnd && draftStart > draftEnd) {
      setRangeError("تاریخ شروع نمی‌تواند بعد از تاریخ پایان باشد.");
      return;
    }
    if (selectedItem && draftStart && draftEnd) {
      const days =
        Math.floor((Date.parse(`${draftEnd}T00:00:00`) - Date.parse(`${draftStart}T00:00:00`)) / 86_400_000) + 1;
      if (days > selectedItem.max_range_days) {
        setRangeError(
          `بازه انتخابی ${toFaDigits(days)} روز است؛ حداکثر بازه مجاز این گزارش ${toFaDigits(selectedItem.max_range_days)} روز است.`,
        );
        return;
      }
    }
    setRangeError("");
    setAppliedStart(draftStart);
    setAppliedEnd(draftEnd);
  };

  const resetRange = () => {
    setDraftStart("");
    setDraftEnd("");
    setAppliedStart("");
    setAppliedEnd("");
    setRangeError("");
  };

  const selectReport = (code: string) => {
    setSelectedCode(code);
    resetRange();
  };

  const exportsConfig: ResourceConfig<Row> = {
    title: "خروجی‌های گزارش",
    description: canExport
      ? "خروجی‌های CSV درخواستی شما؛ تنها خروجی‌های با وضعیت «تکمیل‌شده» قابل دریافت هستند."
      : "برای ایجاد یا دریافت خروجی جدید به مجوز reports.export_report نیاز است.",
    path: "/reports/admin/exports/",
    queryKey: "report-exports",
    create: false,
    edit: false,
    remove: false,
    columns: [
      { key: "created", header: "زمان درخواست", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      {
        key: "report",
        header: "گزارش",
        render: (r) => (
          <div>
            <div className="strong">{REPORT_TITLES_FA[String(r.report_code ?? "")] ?? String(r.report_code ?? "—")}</div>
            <div className="mono small muted">{String(r.report_code ?? "")}</div>
          </div>
        ),
      },
      { key: "format", header: "قالب", render: (r) => <Badge tone="info">{String(r.export_format ?? "csv").toUpperCase()}</Badge> },
      {
        key: "parameters",
        header: "بازه",
        render: (r) => {
          const params = (r.parameters && typeof r.parameters === "object" ? r.parameters : {}) as Row;
          return (
            <span className="mono small ltr">
              {String(params.start_date ?? "—")} ← {String(params.end_date ?? "—")}
            </span>
          );
        },
      },
      { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="export" value={String(r.status ?? "")} /> },
      {
        key: "file",
        header: "فایل",
        render: (r) => (
          <div>
            <div className="mono small">{String(r.result_filename ?? "") || "—"}</div>
            <div className="small muted">{formatBytes(r.size_bytes)}</div>
          </div>
        ),
      },
      {
        key: "error",
        header: "خطا",
        render: (r) =>
          r.error_code || r.error_message ? (
            <span className="small">
              <span className="mono">{String(r.error_code ?? "")}</span> {String(r.error_message ?? "")}
            </span>
          ) : (
            "—"
          ),
      },
      { key: "completed", header: "زمان تکمیل", render: (r) => <span className="small muted">{formatDateTime(r.completed_at as string)}</span> },
    ],
    rowActions: [
      {
        label: "جزئیات",
        onSelect: (row) => setExportDetailId(String(row.id)),
        run: async () => undefined,
      },
      {
        label: "دانلود",
        permission: "reports.export_report",
        visible: (row) => row.status === "completed",
        run: async (row) => {
          const blob = await apiDownload(`/reports/admin/exports/${String(row.id)}/download/`);
          triggerBlobDownload(blob, String(row.result_filename || `${String(row.report_code ?? "report")}.csv`));
          return row;
        },
        successMessage: "دانلود خروجی آغاز شد.",
      },
    ],
    emptyTitle: "خروجی‌ای درخواست نشده است",
    emptyDescription:
      "برای ساخت خروجی، یک گزارش را اجرا کنید و از دکمه «ایجاد خروجی CSV» استفاده کنید. قالب‌های XLSX و PDF در این نسخه غیرفعال هستند.",
  };

  if (!canView) {
    return (
      <div className="stack-lg">
        <PageHead title="گزارش‌های مدیریتی" />
        <Alert tone="warn">
          برای مشاهده گزارش‌های مدیریتی به مجوز <span className="mono">reports.view_report</span> نیاز است.
        </Alert>
      </div>
    );
  }

  const tabs = [
    { id: "reports", label: "اجرای گزارش‌ها", icon: BarChart3 },
    ...(canExport ? [{ id: "exports", label: "خروجی‌های CSV", icon: FileSpreadsheet }] : []),
  ];
  const activeTab: TabId = tab === "exports" && !canExport ? "reports" : tab;
  const envelope = reportQuery.data;
  const detail = exportDetailQuery.data;

  return (
    <div className="stack-lg">
      <PageHead
        title="گزارش‌های مدیریتی"
        subtitle="اجرای گزارش‌های مدیریتی بر اساس بازه تاریخ و ساخت خروجی CSV؛ همه اعداد مستقیماً از سرور محاسبه می‌شوند."
      />

      <Alert tone="info">
        گزارش‌ها فقط خواندنی هستند و هیچ داده‌ای را تغییر نمی‌دهند. هر گزارش علاوه بر مجوز{" "}
        <span className="mono">reports.view_report</span> ممکن است به مجوزهای تخصصی دامنه خود نیز نیاز داشته باشد؛ مجوزهای
        لازم روی هر گزارش نمایش داده شده است. قالب‌های خروجی XLSX و PDF در این نسخه غیرفعال هستند (fail-closed) و فقط خروجی
        CSV پشتیبانی می‌شود.
      </Alert>

      <Tabs tabs={tabs} active={activeTab} onChange={(id) => setTab(id as TabId)} />

      {activeTab === "reports" && (
        <>
          {selectedCode && selectedItem ? (
            <Section
              title={REPORT_TITLES_FA[selectedItem.code] ?? selectedItem.title}
              subtitle={selectedItem.description}
              actions={
                <>
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    onClick={() => {
                      setSelectedCode("");
                      resetRange();
                    }}
                  >
                    بازگشت به فهرست گزارش‌ها
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    onClick={() => void reportQuery.refetch()}
                    disabled={!selectedAllowed}
                  >
                    <RefreshCw size={14} />
                    اجرای مجدد
                  </button>
                  {canExport ? (
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      onClick={() => setExportOpen(true)}
                      disabled={!selectedAllowed}
                    >
                      <FileSpreadsheet size={14} />
                      ایجاد خروجی CSV
                    </button>
                  ) : null}
                </>
              }
            >
              <div className="stack">
                <div className="btn-row" style={{ flexWrap: "wrap" }}>
                  <Badge tone="neutral" className="mono">
                    {selectedItem.code}
                  </Badge>
                  <Badge tone="info">بازه پیش‌فرض: {toFaDigits(selectedItem.default_range_days)} روز</Badge>
                  <Badge tone="info">حداکثر بازه: {toFaDigits(selectedItem.max_range_days)} روز</Badge>
                </div>
                <div className="small muted">
                  مجوزهای لازم:{" "}
                  {selectedItem.required_permissions.length > 0 ? (
                    selectedItem.required_permissions.map((permission) => (
                      <span key={permission} className="mono" style={{ marginInlineEnd: 8 }}>
                        {permission}
                      </span>
                    ))
                  ) : (
                    <span className="mono">reports.view_report</span>
                  )}
                </div>
                {missingPermissions.length > 0 ? (
                  <Alert tone="warn" title="مجوز لازم برای اجرای این گزارش را ندارید">
                    برای اجرای این گزارش مجوزهای زیر نیز لازم است:{" "}
                    {missingPermissions.map((permission) => (
                      <span key={permission} className="mono" style={{ marginInlineEnd: 6 }}>
                        {permission}
                      </span>
                    ))}
                  </Alert>
                ) : null}
                <div className="filter-bar">
                  <div className="field">
                    <label className="field-label" htmlFor="report-start">
                      از تاریخ (اختیاری)
                    </label>
                    <input
                      id="report-start"
                      type="date"
                      className="input"
                      value={draftStart}
                      onChange={(event) => {
                        setDraftStart(event.target.value);
                        if (rangeError) setRangeError("");
                      }}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="report-end">
                      تا تاریخ (اختیاری)
                    </label>
                    <input
                      id="report-end"
                      type="date"
                      className="input"
                      value={draftEnd}
                      onChange={(event) => {
                        setDraftEnd(event.target.value);
                        if (rangeError) setRangeError("");
                      }}
                    />
                  </div>
                  <div className="btn-row">
                    <button type="button" className="btn btn-primary" onClick={applyRange} disabled={!selectedAllowed}>
                      <Play size={14} />
                      اجرای گزارش
                    </button>
                    <button type="button" className="btn btn-soft" onClick={resetRange} disabled={!selectedAllowed}>
                      بازه پیش‌فرض سرور
                    </button>
                  </div>
                  {rangeError ? <div className="field-error span-2">{rangeError}</div> : null}
                </div>
                <div className="small muted">
                  با خالی گذاشتن هر دو تاریخ، سرور بازه پیش‌فرض همین گزارش ({toFaDigits(selectedItem.default_range_days)}{" "}
                  روز) را اعمال می‌کند.
                </div>

                {!selectedAllowed ? null : reportQuery.isLoading ? (
                  <LoadingBlock />
                ) : reportQuery.isError ? (
                  <ErrorBlock error={reportQuery.error} onRetry={() => void reportQuery.refetch()} />
                ) : envelope ? (
                  <div className="stack">
                    <KeyValue
                      columns={2}
                      items={[
                        { label: "عنوان گزارش", value: envelope.title || selectedItem.title },
                        { label: "کد گزارش", value: <span className="mono">{envelope.report_code}</span> },
                        {
                          label: "بازه گزارش",
                          value: (
                            <span className="mono ltr">
                              {envelope.parameters.start_date} ← {envelope.parameters.end_date}
                            </span>
                          ),
                        },
                        { label: "زمان تولید", value: formatDateTime(envelope.generated_at) },
                        { label: "ارز", value: <span className="mono">{envelope.currency}</span> },
                        {
                          label: "مجوزهای لازم",
                          value: <span className="mono small">{envelope.required_permissions.join("، ")}</span>,
                        },
                      ]}
                    />
                    <div>
                      <div className="pd-section-title">داده گزارش</div>
                      <SmartDataView value={envelope.data} />
                    </div>
                    <JsonDetails value={envelope} summary="نمایش پاسخ کامل گزارش (JSON)" />
                  </div>
                ) : null}
              </div>
            </Section>
          ) : (
            <Section
              title="فهرست گزارش‌های مدیریتی"
              subtitle="برای اجرا، ابتدا یک گزارش را انتخاب کنید؛ سپس می‌توانید بازه تاریخ دلخواه را تعیین کنید. گزارش‌ها از داده‌های واقعی ثبت‌شده در سرور محاسبه می‌شوند."
            >
              {catalogQuery.isLoading ? (
                <LoadingBlock />
              ) : catalogQuery.isError ? (
                <ErrorBlock error={catalogQuery.error} onRetry={() => void catalogQuery.refetch()} />
              ) : catalog.length === 0 ? (
                <EmptyState title="گزارشی تعریف نشده است" description="سرور فهرست گزارش‌های مدیریتی را برنگرداند." />
              ) : (
                <div className="grid-2">
                  {catalog.map((item) => {
                    const missing = item.required_permissions.filter((permission) => !permissions.has(permission));
                    return (
                      <div key={item.code} className="panel panel-pad" style={{ boxShadow: "none" }}>
                        <div className="row-between" style={{ alignItems: "flex-start", gap: 10 }}>
                          <div>
                            <h3 className="panel-title" style={{ marginBottom: 4 }}>
                              {REPORT_TITLES_FA[item.code] ?? item.title}
                            </h3>
                            <div className="mono small muted">{item.code}</div>
                          </div>
                          <Badge tone={missing.length === 0 ? "success" : "warn"}>
                            {missing.length === 0 ? "قابل اجرا" : "نیازمند مجوز"}
                          </Badge>
                        </div>
                        <p className="small muted" style={{ marginTop: 10, lineHeight: 1.9 }}>
                          {item.description}
                        </p>
                        <div className="small" style={{ marginTop: 10 }}>
                          بازه پیش‌فرض: {toFaDigits(item.default_range_days)} روز · حداکثر بازه:{" "}
                          {toFaDigits(item.max_range_days)} روز
                        </div>
                        <div className="small muted" style={{ marginTop: 8 }}>
                          مجوزهای لازم:{" "}
                          <span className="mono">
                            {item.required_permissions.length > 0
                              ? item.required_permissions.join("، ")
                              : "reports.view_report"}
                          </span>
                        </div>
                        {missing.length > 0 ? (
                          <div className="small" style={{ marginTop: 6, color: "var(--danger)" }}>
                            مجوزهای ناقص: <span className="mono">{missing.join("، ")}</span>
                          </div>
                        ) : null}
                        <div className="btn-row" style={{ marginTop: 14 }}>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() => selectReport(item.code)}
                            disabled={missing.length > 0}
                          >
                            <Play size={14} />
                            اجرای گزارش
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </Section>
          )}
        </>
      )}

      {activeTab === "exports" && canExport && (
        <>
          <Alert tone="info">
            خروجی‌ها به‌صورت غیرهم‌زمان توسط سرور تولید می‌شوند؛ پس از آماده شدن، فایل CSV از طریق دکمه دانلود با احراز هویت
            دریافت می‌شود. در این نسخه فقط قالب CSV فعال است و XLSX/PDF مسدود هستند.
          </Alert>
          <ResourceManager config={exportsConfig} />
        </>
      )}

      {exportOpen ? (
        <StaffFormModal
          open
          title="ایجاد خروجی گزارش"
          description="خروجی CSV برای گزارش و بازه انتخاب‌شده ساخته می‌شود. قالب‌های XLSX و PDF در این نسخه غیرفعال هستند."
          fields={[
            selectField(
              "report_code",
              "گزارش",
              catalog.map((item) => ({ value: item.code, label: reportLabel(item) })),
              { required: true, span: 2, defaultValue: selectedCode },
            ),
            selectField(
              "export_format",
              "قالب خروجی",
              [{ value: "csv", label: "CSV (تنها قالب فعال)" }],
              {
                required: true,
                span: 2,
                defaultValue: "csv",
                hint: "قالب‌های XLSX و PDF در این نسخه غیرفعال (fail-closed) هستند.",
              },
            ),
            fieldFrom("start_date", "از تاریخ (اختیاری)", "date"),
            fieldFrom("end_date", "تا تاریخ (اختیاری)", "date"),
          ]}
          initial={{
            report_code: selectedCode,
            export_format: "csv",
            start_date: appliedStart,
            end_date: appliedEnd,
          }}
          submitLabel="ثبت درخواست خروجی"
          onSubmit={async (body, values) => {
            const payload: Record<string, unknown> = { ...body, export_format: "csv" };
            const start = typeof values.start_date === "string" ? values.start_date.trim() : "";
            const end = typeof values.end_date === "string" ? values.end_date.trim() : "";
            if ((start && !end) || (!start && end)) {
              throw new Error("برای بازه سفارشی خروجی، تاریخ شروع و پایان را هر دو وارد کنید.");
            }
            if (start && end) {
              if (start > end) {
                throw new Error("تاریخ شروع نمی‌تواند بعد از تاریخ پایان باشد.");
              }
              const code = typeof values.report_code === "string" ? values.report_code : "";
              const item = catalog.find((entry) => entry.code === code);
              if (item) {
                const days = Math.floor((Date.parse(`${end}T00:00:00`) - Date.parse(`${start}T00:00:00`)) / 86_400_000) + 1;
                if (days > item.max_range_days) {
                  throw new Error(
                    `بازه انتخابی ${toFaDigits(days)} روز است؛ حداکثر بازه مجاز این گزارش ${toFaDigits(item.max_range_days)} روز است.`,
                  );
                }
              }
              payload.start_date = start;
              payload.end_date = end;
            } else {
              delete payload.start_date;
              delete payload.end_date;
            }
            await apiFetch<ReportExportJob>("/reports/admin/exports/", {
              method: "POST",
              body: payload,
              idempotency: true,
            });
            toast.success("درخواست خروجی ثبت شد؛ پس از آماده شدن در زبانه «خروجی‌های CSV» قابل دانلود است.");
            await queryClient.invalidateQueries({ queryKey: ["resource", "report-exports"] });
            setTab("exports");
          }}
          onClose={() => setExportOpen(false)}
        />
      ) : null}

      <Modal
        open={Boolean(exportDetailId)}
        title={`جزئیات خروجی${detail ? ` — ${String(detail.report_code)}` : ""}`}
        onClose={() => setExportDetailId("")}
        size="lg"
        footer={
          <>
            {detail && detail.status === "completed" && canExport ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={busyId === `/reports/admin/exports/${detail.id}/download/`}
                onClick={() =>
                  void downloadExport(
                    `/reports/admin/exports/${detail.id}/download/`,
                    detail.result_filename || `${detail.report_code}.csv`,
                  )
                }
              >
                <Download size={15} />
                دانلود فایل
              </button>
            ) : null}
            <button type="button" className="btn btn-ghost" onClick={() => setExportDetailId("")}>
              بستن
            </button>
          </>
        }
      >
        {exportDetailQuery.isLoading ? (
          <LoadingBlock />
        ) : exportDetailQuery.isError ? (
          <ErrorBlock error={exportDetailQuery.error} onRetry={() => void exportDetailQuery.refetch()} />
        ) : detail ? (
          <div className="stack">
            <KeyValue
              columns={2}
              items={[
                { label: "گزارش", value: REPORT_TITLES_FA[detail.report_code] ?? detail.report_code },
                { label: "قالب", value: detail.export_format.toUpperCase() },
                { label: "وضعیت", value: <StatusBadge kind="export" value={detail.status} /> },
                { label: "فایل نتیجه", value: <span className="mono small">{detail.result_filename || "—"}</span> },
                { label: "حجم فایل", value: formatBytes(detail.size_bytes) },
                { label: "زمان ایجاد", value: formatDateTime(detail.created_at) },
                { label: "شروع پردازش", value: formatDateTime(detail.started_at) },
                { label: "زمان تکمیل", value: formatDateTime(detail.completed_at) },
                {
                  label: "خطا",
                  value:
                    detail.error_code || detail.error_message ? (
                      <span className="small">
                        <span className="mono">{detail.error_code}</span> {detail.error_message}
                      </span>
                    ) : (
                      "—"
                    ),
                },
              ]}
            />
            <div className="small muted">
              شناسه خروجی: <span className="mono ltr">{detail.id}</span> · چک‌سام SHA-256:{" "}
              <span className="mono small ltr">{detail.checksum_sha256 || "—"}</span>
            </div>
            <div>
              <div className="pd-section-title">پارامترها</div>
              <SmartDataView value={detail.parameters} />
            </div>
            <JsonDetails value={detail} summary="نمایش داده کامل خروجی (JSON)" />
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
