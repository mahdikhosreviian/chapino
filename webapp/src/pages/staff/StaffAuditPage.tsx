import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, FileText, ShieldCheck } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  ErrorBlock,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  Modal,
  PageHead,
  SmartDataView,
  Tabs,
} from "../../components/ui";
import { Section } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId = "audit" | "security" | "data-access";

const OUTCOME_TONE: Record<string, "success" | "danger" | "warn" | "neutral" | "info"> = {
  success: "success",
  failure: "danger",
  denied: "warn",
  rate_limited: "info",
};

const OUTCOME_LABEL: Record<string, string> = {
  success: "موفق",
  failure: "ناموفق",
  denied: "ردشده",
  rate_limited: "محدودشده نرخ",
};

function OutcomeBadge({ value }: { value: string }) {
  return <Badge tone={OUTCOME_TONE[value] ?? "neutral"}>{OUTCOME_LABEL[value] ?? (value || "—")}</Badge>;
}

function ActorCell({ row }: { row: Row }) {
  if (row.system_actor === true) return <Badge tone="info">سیستمی</Badge>;
  if (row.actor_id === null || row.actor_id === undefined || row.actor_id === "") {
    return <span className="muted">—</span>;
  }
  return shortCode(row.actor_id);
}

function truncateCell(value: unknown, max = 66): string {
  if (value === null || value === undefined || value === "") return "—";
  const text = String(value);
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

export function StaffAuditPage() {
  const { hasPermission } = useAuth();

  const canAudit = hasPermission("audit.view_auditlog");
  const canSecurity = hasPermission("audit.view_securityevent");
  const canDataAccess = hasPermission("audit.view_dataaccesslog");

  const [tab, setTab] = useState<TabId>("audit");
  const [selected, setSelected] = useState<{ kind: TabId; row: Row } | null>(null);

  const availableTabs = useMemo(() => {
    const list: Array<{ id: TabId; label: string; icon: typeof Activity }> = [];
    if (canAudit) list.push({ id: "audit", label: "گزارش حسابرسی", icon: ShieldCheck });
    if (canSecurity) list.push({ id: "security", label: "رویدادهای امنیتی", icon: Activity });
    if (canDataAccess) list.push({ id: "data-access", label: "سوابق دسترسی به داده", icon: FileText });
    return list;
  }, [canAudit, canSecurity, canDataAccess]);

  const activeTab: TabId | null =
    availableTabs.find((item) => item.id === tab)?.id ?? availableTabs[0]?.id ?? null;

  const detailEndpoint =
    selected?.kind === "audit"
      ? `/admin/audit-logs/${String(selected.row.id)}/`
      : selected?.kind === "security"
        ? `/admin/security-events/${String(selected.row.id)}/`
        : selected?.kind === "data-access"
          ? `/admin/data-access-logs/${String(selected.row.id)}/`
          : "";

  const detailQuery = useQuery<Row>({
    queryKey: ["staff-audit-detail", selected?.kind, selected?.row.id],
    queryFn: () => apiFetch<Row>(detailEndpoint),
    enabled: Boolean(selected) && Boolean(detailEndpoint),
  });

  const configs = useMemo(() => {
    const audit: ResourceConfig<Row> = {
      title: "گزارش حسابرسی (Audit Log)",
      description:
        "سوابق فقط‌خواندنی اقدامات حساس سامانه شامل کنشگر، عملیات، موجودیت هدف و وضعیت قبل/بعد. این سوابق تغییرناپذیرند و از این رابط قابل ویرایش یا حذف نیستند.",
      path: "/admin/audit-logs/",
      queryKey: "audit-logs",
      create: false,
      edit: false,
      remove: false,
      searchPlaceholder: "جست‌وجو در عملیات، نوع موجودیت، شناسه یا request_id…",
      columns: [
        { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
        { key: "actor", header: "کنشگر", render: (r) => <ActorCell row={r} /> },
        { key: "action", header: "عملیات", render: (r) => <span className="mono small">{String(r.action ?? "—")}</span> },
        {
          key: "entity",
          header: "موجودیت هدف",
          render: (r) => (
            <div>
              <div className="small">{String(r.entity_type ?? "—")}</div>
              <div className="mono small muted">{truncateCell(r.entity_id, 24)}</div>
            </div>
          ),
        },
        { key: "reason", header: "دلیل", render: (r) => <span className="small">{truncateCell(r.reason, 60)}</span> },
        {
          key: "request",
          header: "شناسه درخواست",
          render: (r) => <span className="mono small ltr">{truncateCell(r.request_id, 18)}</span>,
        },
        {
          key: "actions",
          header: "عملیات",
          render: (r) => (
            <button
              type="button"
              className="btn btn-sm btn-soft"
              onClick={() => setSelected({ kind: "audit", row: r })}
            >
              جزئیات
            </button>
          ),
        },
      ],
      emptyTitle: "سابقه حسابرسی ثبت نشده است",
    };

    const security: ResourceConfig<Row> = {
      title: "رویدادهای امنیتی",
      description:
        "رویدادهای امنیتی مانند ورود موفق/ناموفق، رد دسترسی و محدودیت نرخ. این رویدادها فقط‌خواندنی هستند.",
      path: "/admin/security-events/",
      queryKey: "security-events",
      create: false,
      edit: false,
      remove: false,
      searchPlaceholder: "جست‌وجو در نوع رویداد، شناسه، مسیر یا request_id…",
      columns: [
        { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
        { key: "event_type", header: "نوع رویداد", render: (r) => <span className="mono small">{String(r.event_type ?? "—")}</span> },
        { key: "outcome", header: "نتیجه", render: (r) => <OutcomeBadge value={String(r.outcome ?? "")} /> },
        { key: "actor", header: "کنشگر", render: (r) => shortCode(r.actor_id) },
        { key: "identifier", header: "شناسه / ورودی", render: (r) => <span className="small">{truncateCell(r.identifier, 40)}</span> },
        { key: "ip", header: "IP", render: (r) => <span className="mono small ltr">{String(r.ip_address ?? "—") || "—"}</span> },
        { key: "path", header: "مسیر", render: (r) => <span className="mono small ltr">{truncateCell(r.path, 42)}</span> },
        {
          key: "actions",
          header: "عملیات",
          render: (r) => (
            <button
              type="button"
              className="btn btn-sm btn-soft"
              onClick={() => setSelected({ kind: "security", row: r })}
            >
              جزئیات
            </button>
          ),
        },
      ],
      emptyTitle: "رویداد امنیتی ثبت نشده است",
    };

    const dataAccess: ResourceConfig<Row> = {
      title: "سوابق دسترسی به داده",
      description:
        "سوابق دسترسی کارکنان به داده‌های حساس مشتریان، سفارش‌ها و پرونده‌ها به همراه دلیل و شناسه درخواست؛ فقط‌خواندنی.",
      path: "/admin/data-access-logs/",
      queryKey: "data-access-logs",
      create: false,
      edit: false,
      remove: false,
      searchPlaceholder: "جست‌وجو در نوع دسترسی، نوع موجودیت، شناسه یا request_id…",
      columns: [
        { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
        { key: "actor", header: "کنشگر", render: (r) => <ActorCell row={r} /> },
        { key: "access_type", header: "نوع دسترسی", render: (r) => <span className="mono small">{String(r.access_type ?? "—")}</span> },
        {
          key: "entity",
          header: "موجودیت هدف",
          render: (r) => (
            <div>
              <div className="small">{String(r.entity_type ?? "—")}</div>
              <div className="mono small muted">{truncateCell(r.entity_id, 24)}</div>
            </div>
          ),
        },
        { key: "reason", header: "دلیل", render: (r) => <span className="small">{truncateCell(r.reason, 56)}</span> },
        { key: "ip", header: "IP", render: (r) => <span className="mono small ltr">{String(r.ip_address ?? "—") || "—"}</span> },
        {
          key: "actions",
          header: "عملیات",
          render: (r) => (
            <button
              type="button"
              className="btn btn-sm btn-soft"
              onClick={() => setSelected({ kind: "data-access", row: r })}
            >
              جزئیات
            </button>
          ),
        },
      ],
      emptyTitle: "سابقه دسترسی به داده ثبت نشده است",
    };

    return { audit, security, "data-access": dataAccess };
  }, []);

  if (availableTabs.length === 0) {
    return (
      <div className="stack-lg">
        <PageHead title="حسابرسی و امنیت" />
        <Alert tone="info">
          برای دسترسی به این بخش به یکی از مجوزهای <span className="mono">audit.view_auditlog</span>،{" "}
          <span className="mono">audit.view_securityevent</span> یا <span className="mono">audit.view_dataaccesslog</span>{" "}
          نیاز است.
        </Alert>
      </div>
    );
  }

  const detail = detailQuery.data;

  return (
    <div className="stack-lg">
      <PageHead
        title="حسابرسی و امنیت"
        subtitle="مشاهده فقط‌خواندنی گزارش حسابرسی، رویدادهای امنیتی و سوابق دسترسی به داده‌های حساس."
      />

      <Alert tone="info">
        این بخش کاملاً فقط‌خواندنی است؛ هیچ رکورد حسابرسی، رویداد امنیتی یا سابقه دسترسی از این رابط قابل ویرایش یا حذف نیست.
        داده‌ها به‌صورت صفحه‌بندی‌شده از سرور دریافت می‌شوند و جست‌وجو روی فیلدهای مجاز هر فهرست انجام می‌شود.
      </Alert>

      <Tabs tabs={availableTabs} active={activeTab ?? ""} onChange={(id) => setTab(id as TabId)} />

      {activeTab && <ResourceManager config={configs[activeTab]} />}

      <Modal
        open={Boolean(selected)}
        title={
          selected?.kind === "audit"
            ? "جزئیات سابقه حسابرسی"
            : selected?.kind === "security"
              ? "جزئیات رویداد امنیتی"
              : "جزئیات سابقه دسترسی به داده"
        }
        onClose={() => setSelected(null)}
        size="lg"
        footer={
          <button type="button" className="btn btn-ghost" onClick={() => setSelected(null)}>
            بستن
          </button>
        }
      >
        {detailQuery.isLoading ? (
          <LoadingBlock />
        ) : detailQuery.isError ? (
          <ErrorBlock error={detailQuery.error} onRetry={() => void detailQuery.refetch()} />
        ) : detail ? (
          <div className="stack">
            {selected?.kind === "audit" && (
              <>
                <KeyValue
                  columns={2}
                  items={[
                    { label: "شناسه", value: <span className="mono ltr">{String(detail.id ?? "—")}</span> },
                    { label: "زمان", value: formatDateTime(detail.created_at as string) },
                    { label: "کنشگر", value: <ActorCell row={detail} /> },
                    { label: "عملیات", value: <span className="mono">{String(detail.action ?? "—")}</span> },
                    { label: "نوع موجودیت", value: String(detail.entity_type ?? "—") },
                    { label: "شناسه موجودیت", value: <span className="mono ltr">{String(detail.entity_id ?? "—") || "—"}</span> },
                    { label: "دلیل", value: String(detail.reason ?? "—") || "—" },
                    { label: "شناسه درخواست", value: <span className="mono small ltr">{String(detail.request_id ?? "—") || "—"}</span> },
                    { label: "کنشگر سیستمی", value: yesNo(detail.system_actor) },
                  ]}
                />
                <Section title="وضعیت قبل از تغییر">
                  <SmartDataView value={detail.before_state} />
                </Section>
                <Section title="وضعیت بعد از تغییر">
                  <SmartDataView value={detail.after_state} />
                </Section>
              </>
            )}
            {selected?.kind === "security" && (
              <>
                <KeyValue
                  columns={2}
                  items={[
                    { label: "شناسه", value: <span className="mono ltr">{String(detail.id ?? "—")}</span> },
                    { label: "زمان", value: formatDateTime(detail.created_at as string) },
                    { label: "نوع رویداد", value: <span className="mono">{String(detail.event_type ?? "—")}</span> },
                    { label: "نتیجه", value: <OutcomeBadge value={String(detail.outcome ?? "")} /> },
                    { label: "کنشگر", value: shortCode(detail.actor_id) },
                    { label: "شناسه / ورودی", value: String(detail.identifier ?? "—") || "—" },
                    { label: "نشانی IP", value: <span className="mono ltr">{String(detail.ip_address ?? "—") || "—"}</span> },
                    { label: "شناسه درخواست", value: <span className="mono small ltr">{String(detail.request_id ?? "—") || "—"}</span> },
                    { label: "مسیر درخواست", value: <span className="mono small ltr">{String(detail.path ?? "—") || "—"}</span> },
                  ]}
                />
                <Section title="فراداده رویداد">
                  <SmartDataView value={detail.metadata} />
                </Section>
              </>
            )}
            {selected?.kind === "data-access" && (
              <>
                <KeyValue
                  columns={2}
                  items={[
                    { label: "شناسه", value: <span className="mono ltr">{String(detail.id ?? "—")}</span> },
                    { label: "زمان", value: formatDateTime(detail.created_at as string) },
                    { label: "کنشگر", value: <ActorCell row={detail} /> },
                    { label: "نوع دسترسی", value: <span className="mono">{String(detail.access_type ?? "—")}</span> },
                    { label: "نوع موجودیت", value: String(detail.entity_type ?? "—") },
                    { label: "شناسه موجودیت", value: <span className="mono ltr">{String(detail.entity_id ?? "—") || "—"}</span> },
                    { label: "دلیل", value: String(detail.reason ?? "—") || "—" },
                    { label: "نشانی IP", value: <span className="mono ltr">{String(detail.ip_address ?? "—") || "—"}</span> },
                    { label: "شناسه درخواست", value: <span className="mono small ltr">{String(detail.request_id ?? "—") || "—"}</span> },
                    { label: "کنشگر سیستمی", value: yesNo(detail.system_actor) },
                  ]}
                />
                <Section title="فراداده دسترسی">
                  <SmartDataView value={detail.metadata} />
                </Section>
              </>
            )}
            <JsonDetails value={detail} summary="نمایش داده کامل (JSON)" />
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
