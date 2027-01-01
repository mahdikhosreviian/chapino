import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileWarning,
  Plus,
  RefreshCw,
  Search,
  Wrench,
} from "lucide-react";
import { apiFetch } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, toFaDigits } from "../../api/labels";
import type { Paginated, StaffDesignFile } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  ErrorBlock,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  PageHead,
  Pagination,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { DataTable, ErrorNotice, Section, useDebounced, type Column } from "../../components/kit";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { checkField, fieldFrom, jsonField, selectField, shortCode, yesNo } from "./shared";

interface PrepressProfile {
  id: string;
  name: string;
  description: string;
  is_active: boolean;
  checklist_items: Array<Record<string, unknown>>;
  created_at: string;
  updated_at: string;
}

interface PrepressIssue {
  id: string;
  inspection_id: string;
  file_version_id: string;
  code: string;
  severity: string;
  title: string;
  description: string;
  status: string;
  resolution_note: string;
  resolved_at: string | null;
  resolved_by_id: string | null;
  created_at: string;
  updated_at: string;
}

interface StaffPrepressInspection {
  id: string;
  order_id: string;
  file_version_id: string;
  design_file_id: string;
  source: string;
  status: string;
  summary: string;
  checks: unknown;
  issues: PrepressIssue[];
  created_at: string;
  profile_id: string | null;
  inspector_id: string;
  request_id: string;
  updated_at: string;
}

interface ProductionReadiness {
  order_id: string;
  ready: boolean;
  blockers: Array<{ code: string; message: string; design_file_id?: string | null; version_id?: string | null }>;
  approved_version_ids: string[];
}

const SEVERITY_OPTIONS = [
  { value: "info", label: "اطلاعاتی" },
  { value: "warning", label: "هشدار" },
  { value: "blocking", label: "بازدارنده" },
];

const RESOLVE_STATUS_OPTIONS = [
  { value: "resolved", label: "رفع‌شده" },
  { value: "waived", label: "بخشیده‌شده" },
];

const ORDER_UUID_RE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

type TabId = "inspections" | "profiles";

export function StaffPrepressPage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const canInspect = hasPermission("prepress.view_prepressinspection");
  const canProfile = hasPermission("prepress.view_prepressprofile");
  const canManualInspect = hasPermission("prepress.inspect_file");
  const canManageIssue = hasPermission("prepress.manage_prepressissue");
  const canRequestRevision = hasPermission("prepress.request_file_revision");
  const canViewFiles = hasPermission("files.view_designfile");

  const initialOrder = searchParams.get("order") ?? "";
  const [tab, setTab] = useState<TabId>(canInspect ? "inspections" : "profiles");
  const [orderInput, setOrderInput] = useState(initialOrder);
  const [orderId, setOrderId] = useState(initialOrder);
  const [orderInputError, setOrderInputError] = useState("");

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounced(search);
  const [selectedInspectionId, setSelectedInspectionId] = useState("");
  const [inspectionOpen, setInspectionOpen] = useState(false);
  const [revisionOpen, setRevisionOpen] = useState(false);
  const [issueOpen, setIssueOpen] = useState(false);
  const [resolveIssue, setResolveIssue] = useState<PrepressIssue | null>(null);

  useEffect(() => {
    const fromUrl = searchParams.get("order") ?? "";
    if (fromUrl && fromUrl !== orderId) {
      setOrderInput(fromUrl);
      setOrderId(fromUrl);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const tabs = useMemo(
    () =>
      [
        canInspect ? { id: "inspections" as TabId, label: "بازرسی سفارش‌ها", icon: ClipboardCheck } : null,
        canProfile ? { id: "profiles" as TabId, label: "پروفایل‌های بازرسی", icon: Wrench } : null,
      ].filter((item): item is { id: TabId; label: string; icon: typeof ClipboardCheck } => item !== null),
    [canInspect, canProfile],
  );
  const activeTab = tabs.some((item) => item.id === tab) ? tab : tabs[0]?.id ?? "inspections";

  const applyOrder = () => {
    const next = orderInput.trim();
    if (!next) {
      setOrderInputError("شناسه سفارش را وارد کنید.");
      return;
    }
    if (!ORDER_UUID_RE.test(next)) {
      setOrderInputError("شناسه سفارش باید UUID معتبر باشد.");
      return;
    }
    setOrderInputError("");
    setOrderId(next);
    setPage(1);
    setSelectedInspectionId("");
    setSearchParams({ order: next }, { replace: true });
    void queryClient.invalidateQueries({ queryKey: ["staff-prepress-inspections"] });
    void queryClient.invalidateQueries({ queryKey: ["staff-prepress-readiness"] });
  };

  const readinessQuery = useQuery<ProductionReadiness>({
    queryKey: ["staff-prepress-readiness", orderId],
    queryFn: () => apiFetch<ProductionReadiness>(`/prepress/admin/orders/${orderId}/production-readiness/`),
    enabled: Boolean(orderId) && canInspect,
    retry: false,
  });

  const inspectionsQuery = usePaginated<StaffPrepressInspection>(
    ["staff-prepress-inspections"],
    `/prepress/admin/orders/${orderId}/inspections/`,
    { page, search: debouncedSearch.trim() || undefined, ordering: "-created_at" },
    { enabled: Boolean(orderId) && canInspect },
  );

  const profilesQuery = useQuery<PrepressProfile[]>({
    queryKey: ["prepress-profiles-options"],
    queryFn: () => apiFetch<PrepressProfile[]>("/prepress/admin/profiles/"),
    enabled: canProfile && (inspectionOpen || activeTab === "profiles"),
    staleTime: 60_000,
  });
  const profiles = Array.isArray(profilesQuery.data) ? profilesQuery.data : [];

  const filesQuery = useQuery<Paginated<StaffDesignFile>>({
    queryKey: ["staff-prepress-order-files", orderId],
    queryFn: () => apiFetch<Paginated<StaffDesignFile>>("/files/admin/files/", { query: { order: orderId, page: 1 } }),
    enabled: Boolean(orderId) && canViewFiles,
    staleTime: 30_000,
  });

  const versionOptions = useMemo(() => {
    const files = filesQuery.data?.results ?? [];
    const options: Array<{ value: string; label: string }> = [];
    files.forEach((file) => {
      (file.versions ?? []).forEach((version) => {
        options.push({
          value: version.id,
          label: `${file.display_name} — نسخه ${toFaDigits(version.version_number)} (${version.original_filename})`,
        });
      });
    });
    return options;
  }, [filesQuery.data]);

  const selectedInspectionQuery = useQuery<StaffPrepressInspection>({
    queryKey: ["staff-prepress-inspection", selectedInspectionId],
    queryFn: () => apiFetch<StaffPrepressInspection>(`/prepress/admin/inspections/${selectedInspectionId}/`),
    enabled: Boolean(selectedInspectionId) && canInspect,
  });

  const refreshAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-prepress-inspections"] });
    await queryClient.invalidateQueries({ queryKey: ["staff-prepress-readiness", orderId] });
    if (selectedInspectionId) {
      await queryClient.invalidateQueries({ queryKey: ["staff-prepress-inspection", selectedInspectionId] });
    }
  };

  const createInspectionMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<StaffPrepressInspection>(`/prepress/admin/orders/${orderId}/inspections/`, {
        method: "POST",
        body,
        idempotency: true,
      }),
    onSuccess: async (created) => {
      toast.success("بازرسی دستی ثبت شد.");
      setInspectionOpen(false);
      setSelectedInspectionId(created.id);
      await refreshAll();
    },
  });

  const revisionMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch(`/prepress/admin/orders/${orderId}/request-revision/`, {
        method: "POST",
        body,
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("درخواست اصلاح فایل ثبت شد.");
      setRevisionOpen(false);
      await refreshAll();
      await queryClient.invalidateQueries({ queryKey: ["staff-order", orderId] });
    },
  });

  const issueMutation = useMutation({
    mutationFn: ({ inspectionId, body }: { inspectionId: string; body: Record<string, unknown> }) =>
      apiFetch<PrepressIssue>(`/prepress/admin/inspections/${inspectionId}/issues/`, {
        method: "POST",
        body,
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("ایراد جدید ثبت شد.");
      setIssueOpen(false);
      await refreshAll();
    },
  });

  const resolveMutation = useMutation({
    mutationFn: ({ issueId, body }: { issueId: string; body: Record<string, unknown> }) =>
      apiFetch<PrepressIssue>(`/prepress/admin/issues/${issueId}/resolve/`, {
        method: "POST",
        body,
        idempotency: true,
      }),
    onSuccess: async () => {
      toast.success("وضعیت ایراد به‌روزرسانی شد.");
      setResolveIssue(null);
      await refreshAll();
    },
  });

  const versionField = (required = true): FormField =>
    versionOptions.length > 0
      ? selectField("file_version", "نسخه فایل طراحی", versionOptions, { required, span: 2 })
      : fieldFrom("file_version", "شناسه نسخه فایل طراحی (UUID)", "text", {
          required,
          span: 2,
          placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
          hint: canViewFiles
            ? "برای این سفارش فایلی یافت نشد یا هنوز بارگذاری نشده؛ شناسه نسخه را دستی وارد کنید."
            : "برای انتخاب از فهرست به مجوز files.view_designfile نیاز است؛ شناسه نسخه را دستی وارد کنید.",
        });

  const inspections = inspectionsQuery.data?.results ?? [];
  const inspectionColumns: Column<StaffPrepressInspection>[] = [
    {
      key: "created",
      header: "زمان بازرسی",
      render: (row) => <span className="small">{formatDateTime(row.created_at)}</span>,
    },
    {
      key: "status",
      header: "نتیجه",
      render: (row) => <StatusBadge kind="inspection" value={row.status} />,
    },
    { key: "source", header: "منبع", render: (row) => <Badge tone="neutral">{row.source === "manual" ? "دستی" : row.source}</Badge> },
    {
      key: "summary",
      header: "خلاصه",
      render: (row) => <span style={{ display: "inline-block", maxWidth: 360 }}>{row.summary || "—"}</span>,
    },
    { key: "version", header: "نسخه فایل", render: (row) => shortCode(row.file_version_id) },
    {
      key: "issues",
      header: "ایرادها",
      render: (row) => {
        const issues = row.issues ?? [];
        const open = issues.filter((issue) => issue.status === "open").length;
        return (
          <div className="tag-list">
            <Badge tone={open > 0 ? "danger" : "success"}>باز: {toFaDigits(open)}</Badge>
            <Badge tone="neutral">کل: {toFaDigits(issues.length)}</Badge>
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "عملیات",
      render: (row) => (
        <button
          type="button"
          className={`btn btn-sm ${selectedInspectionId === row.id ? "btn-primary" : "btn-soft"}`}
          onClick={() => setSelectedInspectionId(row.id)}
        >
          مشاهده و مدیریت ایرادها
        </button>
      ),
    },
  ];

  const profilesConfig: ResourceConfig<Record<string, unknown>> = {
    title: "پروفایل‌های بازرسی پیش از چاپ",
    description: "پروفایل‌ها مجموعه‌ای از آیتم‌های چک‌لیست (نوع بررسی، شدت خطا، اجباری بودن) را تعریف می‌کنند.",
    path: "/prepress/admin/profiles/",
    queryKey: "prepress-profiles",
    searchable: false,
    create: true,
    edit: true,
    remove: false,
    createLabel: "افزودن پروفایل",
    createPermission: "prepress.manage_prepressprofile",
    editPermission: "prepress.manage_prepressprofile",
    columns: [
      { key: "name", header: "نام پروفایل", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
      { key: "description", header: "توضیح", render: (r) => String(r.description ?? "—") },
      {
        key: "items",
        header: "آیتم‌های چک‌لیست",
        render: (r) => {
          const items = Array.isArray(r.checklist_items) ? (r.checklist_items as Array<Record<string, unknown>>) : [];
          if (items.length === 0) return <span className="muted">بدون آیتم</span>;
          return (
            <div className="tag-list">
              {items.slice(0, 4).map((item, index) => (
                <Badge key={index} tone="info">
                  {String(item.label ?? item.code ?? "آیتم")}
                </Badge>
              ))}
              {items.length > 4 ? <Badge tone="neutral">+{toFaDigits(items.length - 4)}</Badge> : null}
            </div>
          );
        },
      },
      { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      { key: "updated", header: "آخرین تغییر", render: (r) => <span className="small muted">{formatDateTime(r.updated_at as string)}</span> },
    ],
    fields: [
      fieldFrom("name", "نام پروفایل", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      jsonField("checklist_items", "آیتم‌های چک‌لیست (JSON)", {
        span: 2,
        hint: 'آرایه JSON مانند [{"code":"bleed","label":"حاشیه برش","check_type":"bleed","severity_on_fail":"blocking","is_required":true,"sequence":1,"config":{}}]',
      }),
    ],
    editFields: [
      fieldFrom("name", "نام پروفایل", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      checkField("is_active", "فعال", true),
    ],
    emptyTitle: "پروفایل بازرسی ثبت نشده است",
  };

  const selectedInspection = selectedInspectionQuery.data;
  const readiness = readinessQuery.data;

  if (tabs.length === 0) {
    return (
      <div className="stack-lg">
        <PageHead title="پیش از چاپ" />
        <Alert tone="warn">برای مشاهده این بخش به مجوز بازرسی یا مدیریت پروفایل‌های پیش از چاپ نیاز دارید.</Alert>
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <PageHead
        title="پیش از چاپ"
        subtitle="بازرسی دستی نسخه‌های فایل طراحی، ثبت و پیگیری ایرادها، بررسی آمادگی تولید و درخواست اصلاح فایل."
        actions={
          canInspect ? (
            <button
              type="button"
              className="btn btn-sm btn-soft"
              onClick={() => {
                void refreshAll();
              }}
              disabled={!orderId}
            >
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
          ) : undefined
        }
      />

      <Tabs tabs={tabs} active={activeTab} onChange={(id) => setTab(id as TabId)} />

      {activeTab === "profiles" ? (
        <ResourceManager config={profilesConfig} />
      ) : (
        <>
          <Section title="انتخاب سفارش" subtitle="شناسه سفارش (UUID) را وارد کنید تا بازرسی‌ها، امادگی تولید و فایل‌های آن بارگذاری شوند.">
            <div className="filter-bar" style={{ marginBottom: 0 }}>
              <div className="field grow">
                <label className="field-label" htmlFor="prepress-order-input">
                  شناسه سفارش (UUID)
                </label>
                <input
                  id="prepress-order-input"
                  className={`input mono ltr ${orderInputError ? "has-error" : ""}`.trim()}
                  value={orderInput}
                  onChange={(event) => {
                    setOrderInput(event.target.value);
                    if (orderInputError) setOrderInputError("");
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") applyOrder();
                  }}
                  placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                />
                {orderInputError ? <span className="field-error">{orderInputError}</span> : null}
              </div>
              <div className="field" style={{ justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-primary" onClick={applyOrder}>
                  <Search size={15} />
                  بارگذاری سفارش
                </button>
              </div>
              {orderId ? (
                <div className="field" style={{ justifyContent: "flex-end" }}>
                  <Link to={`/console/orders/${orderId}`} className="btn btn-soft">
                    مشاهده سفارش
                  </Link>
                </div>
              ) : null}
            </div>
          </Section>

          {!orderId ? (
            <Alert tone="info">
              برای شروع، شناسه سفارش را وارد کنید. می‌توانید از صفحه سفارش نیز با پیوند «بررسی پیش از چاپ» به اینجا بیایید.
            </Alert>
          ) : (
            <>
              <Section
                title="آمادگی برای تولید"
                subtitle="نتیجه محاسبه سرور بر اساس فایل‌های تأییدشده و قوانین پیش از چاپ؛ این بخش فقط خواندنی است."
                actions={
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => void readinessQuery.refetch()}>
                    <RefreshCw size={14} />
                    به‌روزرسانی
                  </button>
                }
              >
                {readinessQuery.isLoading ? (
                  <LoadingBlock />
                ) : readinessQuery.isError ? (
                  <ErrorNotice error={readinessQuery.error} />
                ) : readiness ? (
                  <div className="stack">
                    {readiness.ready ? (
                      <Alert tone="success" icon={<CheckCircle2 size={18} />} title="سفارش آماده تولید است">
                        تمام پیش‌نیازهای پیش از چاپ برآورده شده‌اند. نسخه‌های تأییدشده:{" "}
                        {readiness.approved_version_ids.length > 0
                          ? readiness.approved_version_ids.map((versionId, index) => (
                              <span key={versionId}>
                                {index > 0 ? "، " : null}
                                {shortCode(versionId)}
                              </span>
                            ))
                          : "—"}
                      </Alert>
                    ) : (
                      <Alert tone="warn" icon={<AlertTriangle size={18} />} title="سفارش هنوز آماده تولید نیست">
                        موانع زیر باید برطرف شوند:
                      </Alert>
                    )}
                    {readiness.blockers.length > 0 ? (
                      <div className="table-wrap">
                        <table className="table">
                          <thead>
                            <tr>
                              <th>کد مانع</th>
                              <th>پیام</th>
                              <th>فایل</th>
                              <th>نسخه</th>
                            </tr>
                          </thead>
                          <tbody>
                            {readiness.blockers.map((blocker, index) => (
                              <tr key={`${blocker.code}-${index}`}>
                                <td>
                                  <span className="mono small">{blocker.code}</span>
                                </td>
                                <td>{blocker.message}</td>
                                <td>{shortCode(blocker.design_file_id)}</td>
                                <td>{shortCode(blocker.version_id)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : null}
                    <KeyValue
                      columns={2}
                      items={[
                        { label: "شناسه سفارش", value: <span className="mono small ltr">{readiness.order_id}</span> },
                        { label: "تعداد نسخه‌های تأییدشده", value: <span className="mono">{toFaDigits(readiness.approved_version_ids.length)}</span> },
                      ]}
                    />
                  </div>
                ) : null}
              </Section>

              <Section
                title="بازرسی‌های ثبت‌شده"
                subtitle="بازرسی‌های خودکار و دستی این سفارش به ترتیب زمان ثبت."
                actions={
                  <>
                    {canRequestRevision ? (
                      <button type="button" className="btn btn-sm btn-soft" onClick={() => setRevisionOpen(true)}>
                        <FileWarning size={14} />
                        درخواست اصلاح فایل
                      </button>
                    ) : null}
                    {canManualInspect ? (
                      <button type="button" className="btn btn-sm btn-primary" onClick={() => setInspectionOpen(true)}>
                        <Plus size={14} />
                        بازرسی دستی جدید
                      </button>
                    ) : null}
                  </>
                }
              >
                <div className="filter-bar">
                  <div className="field grow">
                    <label className="field-label" htmlFor="prepress-inspection-search">
                      جست‌وجو در بازرسی‌ها
                    </label>
                    <input
                      id="prepress-inspection-search"
                      className="input"
                      value={search}
                      onChange={(event) => {
                        setSearch(event.target.value);
                        setPage(1);
                      }}
                      placeholder="خلاصه، کد ایراد، …"
                    />
                  </div>
                </div>
                {inspectionsQuery.isLoading ? (
                  <LoadingBlock />
                ) : inspectionsQuery.isError ? (
                  <ErrorBlock error={inspectionsQuery.error} onRetry={() => void inspectionsQuery.refetch()} />
                ) : (
                  <>
                    <DataTable
                      rows={inspections}
                      columns={inspectionColumns}
                      rowKey={(row) => row.id}
                      emptyTitle="بازرسی‌ای برای این سفارش ثبت نشده است"
                      emptyDescription="پس از بررسی فایل توسط کارشناس یا سیستم، نتایج اینجا نمایش داده می‌شود."
                    />
                    <Pagination
                      page={page}
                      count={inspectionsQuery.data?.count}
                      hasNext={Boolean(inspectionsQuery.data?.next)}
                      hasPrevious={Boolean(inspectionsQuery.data?.previous) || page > 1}
                      onPage={setPage}
                    />
                  </>
                )}
              </Section>

              {selectedInspectionId ? (
                <Section
                  title="جزئیات بازرسی و ایرادها"
                  subtitle={selectedInspection ? `بازرسی ${selectedInspection.id.slice(0, 8)}… — ${formatDateTime(selectedInspection.created_at)}` : undefined}
                  actions={
                    <>
                      {canManualInspect && selectedInspection ? (
                        <button type="button" className="btn btn-sm btn-soft" onClick={() => setIssueOpen(true)}>
                          <Plus size={14} />
                          افزودن ایراد
                        </button>
                      ) : null}
                      <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSelectedInspectionId("")}>
                        بستن
                      </button>
                    </>
                  }
                >
                  {selectedInspectionQuery.isLoading ? (
                    <LoadingBlock />
                  ) : selectedInspectionQuery.isError ? (
                    <ErrorBlock error={selectedInspectionQuery.error} onRetry={() => void selectedInspectionQuery.refetch()} />
                  ) : selectedInspection ? (
                    <div className="stack">
                      <KeyValue
                        columns={2}
                        items={[
                          { label: "نتیجه", value: <StatusBadge kind="inspection" value={selectedInspection.status} /> },
                          { label: "منبع", value: selectedInspection.source === "manual" ? "بازرسی دستی" : selectedInspection.source },
                          { label: "نسخه فایل", value: shortCode(selectedInspection.file_version_id) },
                          { label: "فایل طراحی", value: shortCode(selectedInspection.design_file_id) },
                          { label: "پروفایل", value: selectedInspection.profile_id ? shortCode(selectedInspection.profile_id) : "—" },
                          { label: "بازرس", value: shortCode(selectedInspection.inspector_id) },
                          { label: "زمان ثبت", value: formatDateTime(selectedInspection.created_at) },
                          { label: "آخرین به‌روزرسانی", value: formatDateTime(selectedInspection.updated_at) },
                        ]}
                      />
                      <div>
                        <div className="pd-section-title">خلاصه بازرسی</div>
                        <p style={{ lineHeight: 1.9 }}>{selectedInspection.summary || "—"}</p>
                      </div>

                      <div>
                        <div className="pd-section-title">ایرادهای ثبت‌شده</div>
                        {selectedInspection.issues.length === 0 ? (
                          <Alert tone="success" icon={<CheckCircle2 size={18} />}>
                            ایرادی برای این بازرسی ثبت نشده است.
                          </Alert>
                        ) : (
                          <div className="table-wrap">
                            <table className="table">
                              <thead>
                                <tr>
                                  <th>کد</th>
                                  <th>عنوان</th>
                                  <th>شدت</th>
                                  <th>وضعیت</th>
                                  <th>توضیح / یادداشت رفع</th>
                                  <th>عملیات</th>
                                </tr>
                              </thead>
                              <tbody>
                                {selectedInspection.issues.map((issue) => (
                                  <tr key={issue.id}>
                                    <td>
                                      <span className="mono small">{issue.code}</span>
                                    </td>
                                    <td>
                                      <div className="strong">{issue.title}</div>
                                      {issue.description ? <div className="small muted">{issue.description}</div> : null}
                                    </td>
                                    <td>
                                      <StatusBadge kind="severity" value={issue.severity} dot={false} />
                                    </td>
                                    <td>
                                      <StatusBadge kind="issue" value={issue.status} />
                                      {issue.resolved_at ? (
                                        <div className="small muted">{formatDateTime(issue.resolved_at)}</div>
                                      ) : null}
                                    </td>
                                    <td>
                                      {issue.resolution_note ? (
                                        <span className="small">{issue.resolution_note}</span>
                                      ) : (
                                        <span className="muted">—</span>
                                      )}
                                    </td>
                                    <td>
                                      {canManageIssue && issue.status === "open" ? (
                                        <button type="button" className="btn btn-sm btn-soft" onClick={() => setResolveIssue(issue)}>
                                          ثبت رفع / بخشش
                                        </button>
                                      ) : (
                                        <span className="small muted">—</span>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>

                      <JsonDetails value={{ checks: selectedInspection.checks }} summary="نمایش چک‌های فنی (JSON)" />
                      <div className="btn-row">
                        <Link to={`/console/orders/${orderId}`} className="btn btn-sm btn-ghost">
                          مشاهده سفارش
                        </Link>
                      </div>
                    </div>
                  ) : null}
                </Section>
              ) : null}
            </>
          )}
        </>
      )}

      {inspectionOpen ? (
        <StaffFormModal
          open
          title="ثبت بازرسی دستی جدید"
          description="نتیجه بررسی دستی فایل را ثبت کنید. در صورت وجود ایراد، می‌توانید پس از ثبت بازرسی ایرادها را اضافه کنید."
          fields={[
            versionField(true),
            selectField(
              "status",
              "نتیجه بازرسی",
              [
                { value: "passed", label: "تأییدشده (passed)" },
                { value: "issues_found", label: "دارای ایراد (issues_found)" },
              ],
              { required: true, defaultValue: "passed" },
            ),
            fieldFrom("summary", "خلاصه بازرسی", "textarea", { required: true, span: 2 }),
            profiles.length > 0
              ? selectField(
                  "profile",
                  "پروفایل بازرسی (اختیاری)",
                  profiles.filter((p) => p.is_active).map((p) => ({ value: p.id, label: p.name })),
                )
              : fieldFrom("profile", "شناسه پروفایل بازرسی (اختیاری)", "text", { placeholder: "UUID پروفایل" }),
            jsonField("checks", "چک‌های فنی (JSON اختیاری)", {
              span: 2,
              hint: "اختیاری؛ در صورت خالی بودن ارسال نمی‌شود.",
            }),
          ]}
          submitLabel="ثبت بازرسی"
          onSubmit={async (body) => {
            await createInspectionMutation.mutateAsync(body);
          }}
          onClose={() => setInspectionOpen(false)}
        />
      ) : null}

      {revisionOpen ? (
        <StaffFormModal
          open
          title="درخواست اصلاح فایل"
          description="با ثبت این درخواست، سفارش در وضعیت انتظار اصلاح فایل قرار می‌گیرد و به مشتری اطلاع داده می‌شود."
          fields={[versionField(true), fieldFrom("reason", "دلیل درخواست اصلاح", "textarea", { required: true, span: 2 })]}
          submitLabel="ثبت درخواست اصلاح"
          onSubmit={async (body) => {
            await revisionMutation.mutateAsync(body);
          }}
          onClose={() => setRevisionOpen(false)}
        />
      ) : null}

      {issueOpen && selectedInspection ? (
        <StaffFormModal
          open
          title="افزودن ایراد به بازرسی"
          fields={[
            fieldFrom("code", "کد ایراد", "text", { required: true, placeholder: "مثلاً bleed_missing" }),
            selectField("severity", "شدت", SEVERITY_OPTIONS, { required: true, defaultValue: "warning" }),
            fieldFrom("title", "عنوان ایراد", "text", { required: true, span: 2 }),
            fieldFrom("description", "توضیح", "textarea", { span: 2 }),
          ]}
          submitLabel="ثبت ایراد"
          onSubmit={async (body) => {
            await issueMutation.mutateAsync({ inspectionId: selectedInspection.id, body });
          }}
          onClose={() => setIssueOpen(false)}
        />
      ) : null}

      {resolveIssue ? (
        <StaffFormModal
          open
          title={`رفع ایراد: ${resolveIssue.title}`}
          description="وضعیت نهایی ایراد و یادداشت رفع یا بخشش آن را ثبت کنید."
          fields={[
            selectField("status", "وضعیت", RESOLVE_STATUS_OPTIONS, { required: true, defaultValue: "resolved" }),
            fieldFrom("resolution_note", "یادداشت رفع / بخشش", "textarea", { required: true, span: 2 }),
          ]}
          submitLabel="ثبت وضعیت"
          onSubmit={async (body) => {
            await resolveMutation.mutateAsync({ issueId: resolveIssue.id, body });
          }}
          onClose={() => setResolveIssue(null)}
        />
      ) : null}
    </div>
  );
}
