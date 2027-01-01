import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Pencil, RefreshCw, Save } from "lucide-react";
import { ApiError, apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import {
  formatDateTime,
  fullName,
  normalizeToLatinDigits,
  toman,
} from "../../api/labels";
import type { CustomerCreditAccount, StaffCustomerDetail } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Badge,
  ErrorBlock,
  Field,
  KeyValue,
  LoadingBlock,
  Modal,
  Spinner,
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { DataTable, DetailTitle, ErrorNotice, Section, type Column } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { checkField, fieldFrom, selectField } from "./shared";

type TabId = "overview" | "contacts" | "notes" | "tags" | "discounts" | "credit" | "activity";

const DISCOUNT_TYPE_OPTIONS = [
  { value: "percentage", label: "درصدی" },
  { value: "fixed_amount", label: "مبلغ ثابت" },
];

export function StaffCustomerDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const [tab, setTab] = useState<TabId>("overview");
  const [editOpen, setEditOpen] = useState(false);
  const [form, setForm] = useState({
    customer_type: "individual",
    company_name: "",
    national_id: "",
    economic_code: "",
    group: "",
  });
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = useQuery<StaffCustomerDetail>({
    queryKey: ["staff-customer", id],
    queryFn: () => apiFetch<StaffCustomerDetail>(`/customers/${id}/`),
    enabled: Boolean(id),
  });

  useEffect(() => {
    if (query.data) {
      const c = query.data;
      setForm({
        customer_type: c.customer_type,
        company_name: c.company_name ?? "",
        national_id: c.national_id ?? "",
        economic_code: c.economic_code ?? "",
        group: c.group?.id ?? "",
      });
    }
  }, [query.data]);

  const groupsQuery = useQuery<{ results?: Array<{ id: string; name: string; code: string }> } | Array<{ id: string; name: string; code: string }>>({
    queryKey: ["staff-customer-groups-options"],
    queryFn: () => apiFetch("/customer-groups/"),
    enabled: editOpen && hasPermission("customers.view_customergroup"),
    staleTime: 60_000,
  });
  const groupRows = Array.isArray(groupsQuery.data) ? groupsQuery.data : groupsQuery.data?.results ?? [];

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-customer", id] });
    await queryClient.invalidateQueries({ queryKey: ["resource"] });
  };

  const updateMutation = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        request_id: newKey(),
        customer_type: form.customer_type,
        company_name: form.company_name.trim(),
        national_id: form.national_id.trim(),
        economic_code: form.economic_code.trim(),
        group: form.group || null,
      };
      return apiFetch<StaffCustomerDetail>(`/customers/${id}/`, { method: "PATCH", body });
    },
    onSuccess: async () => {
      toast.success("اطلاعات مشتری ذخیره شد.");
      setEditOpen(false);
      await refresh();
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
    },
  });

  const can = hasPermission;
  const tabs = useMemo(() => {
    const list: Array<{ id: TabId; label: string }> = [{ id: "overview", label: "نمای کلی" }];
    if (can("customers.view_customercontact")) list.push({ id: "contacts", label: "مخاطبان" });
    if (can("customers.view_customernote")) list.push({ id: "notes", label: "یادداشت‌ها" });
    if (can("customers.view_customertag")) list.push({ id: "tags", label: "برچسب‌ها" });
    if (can("customers.view_customerdiscount")) list.push({ id: "discounts", label: "تخفیف‌ها" });
    if (can("customers.view_customercreditaccount")) list.push({ id: "credit", label: "حساب اعتباری" });
    if (can("customers.view_customeractivity")) list.push({ id: "activity", label: "فعالیت‌ها" });
    return list;
  }, [can]);
  const activeTab = tabs.some((item) => item.id === tab) ? tab : tabs[0]?.id ?? "overview";

  const contactsConfig: ResourceConfig<Record<string, unknown>> = {
    title: "مخاطبان مشتری",
    path: `/customers/${id}/contacts/`,
    queryKey: `customer-contacts-${id}`,
    create: true,
    edit: true,
    remove: true,
    createPermission: "customers.add_customercontact",
    editPermission: "customers.change_customercontact",
    deletePermission: "customers.delete_customercontact",
    columns: [
      { key: "full_name", header: "نام", render: (r) => String(r.full_name ?? "—") },
      { key: "role", header: "سمت", render: (r) => String(r.role_title ?? "—") },
      { key: "phone", header: "تلفن", render: (r) => <span className="mono ltr">{String(r.phone ?? "—")}</span> },
      { key: "email", header: "ایمیل", render: (r) => <span className="ltr">{String(r.email ?? "—")}</span> },
      { key: "primary", header: "اصلی", render: (r) => (r.is_primary ? <Badge tone="info">اصلی</Badge> : "—") },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      fieldFrom("full_name", "نام کامل", "text", { required: true }),
      fieldFrom("role_title", "سمت"),
      fieldFrom("phone", "تلفن"),
      fieldFrom("email", "ایمیل"),
      fieldFrom("notes", "یادداشت", "textarea"),
      checkField("is_primary", "مخاطب اصلی", false),
      checkField("is_active", "فعال", true),
    ],
  };

  const notesConfig: ResourceConfig<Record<string, unknown>> = {
    title: "یادداشت‌های داخلی مشتری",
    path: `/customers/${id}/notes/`,
    queryKey: `customer-notes-${id}`,
    create: true,
    edit: true,
    remove: false,
    createPermission: "customers.add_customernote",
    editPermission: "customers.change_customernote",
    columns: [
      { key: "body", header: "متن", render: (r) => <div style={{ whiteSpace: "pre-wrap" }}>{String(r.body ?? "—")}</div> },
      { key: "author", header: "نویسنده", render: (r) => String(r.author_username ?? "—") },
      { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
    ],
    fields: [fieldFrom("body", "متن یادداشت", "textarea", { required: true, span: 2 })],
    editFields: [fieldFrom("body", "متن یادداشت", "textarea", { required: true, span: 2 })],
  };

  const tagsConfig: ResourceConfig<Record<string, unknown>> = {
    title: "برچسب‌ها",
    path: `/customers/${id}/tags/`,
    queryKey: `customer-tags-${id}`,
    create: true,
    edit: false,
    remove: true,
    createPermission: "customers.add_customertag",
    deletePermission: "customers.delete_customertag",
    columns: [
      { key: "label", header: "برچسب", render: (r) => <Badge tone="outline">{String(r.label ?? "—")}</Badge> },
      { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
    ],
    fields: [fieldFrom("label", "برچسب", "text", { required: true })],
  };

  const discountsConfig: ResourceConfig<Record<string, unknown>> = {
    title: "تخفیف‌های اختصاصی مشتری",
    description: "تخفیف‌های اختصاصی فقط در محدوده تاریخ اعتبار و بر اساس سیاست‌های قیمت‌گذاری سرور اعمال می‌شوند.",
    path: `/customers/${id}/discounts/`,
    queryKey: `customer-discounts-${id}`,
    create: true,
    edit: true,
    remove: false,
    createPermission: "customers.add_customerdiscount",
    editPermission: "customers.change_customerdiscount",
    columns: [
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "type", header: "نوع", render: (r) => <StatusBadge kind="discount_type" value={String(r.discount_type ?? "")} dot={false} /> },
      { key: "value", header: "مقدار", render: (r) => <span className="mono">{r.discount_type === "percentage" ? `${String(r.percentage ?? "—")}٪` : r.amount_toman !== null && r.amount_toman !== undefined ? toman(Number(r.amount_toman)) : "—"}</span> },
      { key: "from", header: "از", render: (r) => <span className="small">{formatDateTime(r.valid_from as string)}</span> },
      { key: "until", header: "تا", render: (r) => <span className="small">{formatDateTime(r.valid_until as string)}</span> },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      selectField("discount_type", "نوع تخفیف", DISCOUNT_TYPE_OPTIONS, { required: true, defaultValue: "percentage" }),
      fieldFrom("percentage", "درصد (برای نوع درصدی)", "text"),
      fieldFrom("amount_toman", "مبلغ (تومان، برای نوع ثابت)", "number", { integer: true, min: 0 }),
      fieldFrom("valid_from", "اعتبار از", "datetime", { required: true }),
      fieldFrom("valid_until", "اعتبار تا", "datetime", { required: true }),
      checkField("is_active", "فعال", true),
    ],
  };

  const activitiesConfig: ResourceConfig<Record<string, unknown>> = {
    title: "فعالیت‌های مشتری",
    description: "تاریخچه فعالیت‌های ثبت‌شده توسط سامانه و کارکنان (فقط خواندنی).",
    path: `/customers/${id}/activities/`,
    queryKey: `customer-activities-${id}`,
    create: false,
    edit: false,
    remove: false,
    searchable: false,
    columns: [
      { key: "type", header: "نوع", render: (r) => <span className="mono small">{String(r.activity_type ?? "—")}</span> },
      { key: "summary", header: "خلاصه", render: (r) => String(r.summary ?? "—") },
      { key: "description", header: "توضیح", render: (r) => String(r.description ?? "—") },
      { key: "created", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
    ],
  };

  const addressColumns: Column<StaffCustomerDetail["addresses"][number]>[] = [
    { key: "label", header: "عنوان", render: (r) => r.label || "—" },
    { key: "receiver", header: "گیرنده", render: (r) => `${r.receiver_name} — ${r.receiver_phone}` },
    { key: "city", header: "استان / شهر", render: (r) => `${r.province} / ${r.city}` },
    { key: "postal", header: "کد پستی", render: (r) => <span className="mono ltr">{r.postal_code}</span> },
    { key: "line", header: "نشانی", render: (r) => r.address_line },
    { key: "default", header: "پیش‌فرض", render: (r) => (r.is_default ? <Badge tone="info">پیش‌فرض</Badge> : "—") },
  ];

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/customers"
        title={query.data ? fullName(query.data.user) : "پرونده مشتری"}
        subtitle={query.data ? `${query.data.user.phone_number ?? query.data.user.username} · عضویت ${formatDateTime(query.data.created_at)}` : undefined}
        badges={query.data ? <StatusBadge kind="customer_type" value={query.data.customer_type} /> : undefined}
        actions={
          <>
            <button type="button" className="btn btn-sm btn-soft" onClick={() => void refresh()}>
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {query.data && can("customers.change_customer") && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => { setFormError(null); setErrors({}); setEditOpen(true); }}>
                <Pencil size={14} />
                ویرایش اطلاعات
              </button>
            )}
          </>
        }
      />

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError || !query.data ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <Tabs tabs={tabs} active={activeTab} onChange={(next) => setTab(next as TabId)} />

          {activeTab === "overview" && (
            <div className="stack">
              <Section title="اطلاعات پرونده">
                <KeyValue
                  columns={3}
                  items={[
                    { label: "نام کاربری", value: <span className="ltr">{query.data.user.username}</span> },
                    { label: "تلفن", value: <span className="ltr">{query.data.user.phone_number ?? "—"}</span> },
                    { label: "ایمیل", value: <span className="ltr">{query.data.user.email || "—"}</span> },
                    { label: "نوع مشتری", value: <StatusBadge kind="customer_type" value={query.data.customer_type} dot={false} /> },
                    { label: "نام شرکت", value: query.data.company_name || "—" },
                    { label: "گروه مشتری", value: query.data.group ? `${query.data.group.name} (${query.data.group.code})` : "—" },
                    { label: "شناسه ملی", value: <span className="ltr">{query.data.national_id || "—"}</span> },
                    { label: "کد اقتصادی", value: <span className="ltr">{query.data.economic_code || "—"}</span> },
                    { label: "شناسه مشتری", value: <span className="mono small ltr">{query.data.id}</span> },
                  ]}
                />
              </Section>
              <Section title="نشانی‌های ثبت‌شده">
                <DataTable rows={query.data.addresses} columns={addressColumns} rowKey={(row) => row.id} emptyTitle="نشانی‌ای ثبت نشده است" />
              </Section>
            </div>
          )}

          {activeTab === "contacts" && <ResourceManager config={contactsConfig} />}
          {activeTab === "notes" && <ResourceManager config={notesConfig} />}
          {activeTab === "tags" && <ResourceManager config={tagsConfig} />}
          {activeTab === "discounts" && <ResourceManager config={discountsConfig} />}
          {activeTab === "credit" && <CreditAccountPanel customerId={id} canAdd={can("customers.add_customercreditaccount")} />}
          {activeTab === "activity" && <ResourceManager config={activitiesConfig} />}
        </>
      )}

      <Modal
        open={editOpen}
        title="ویرایش اطلاعات مشتری"
        onClose={() => setEditOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setEditOpen(false)} disabled={updateMutation.isPending}>انصراف</button>
            <button type="button" className="btn btn-primary" onClick={() => updateMutation.mutate()} disabled={updateMutation.isPending}>
              {updateMutation.isPending ? <Spinner /> : <Save size={15} />}
              ذخیره تغییرات
            </button>
          </>
        }
      >
        <div className="stack">
          {formError ? <ErrorNotice error={formError} /> : null}
          <div className="form-grid">
            <Field label="نوع مشتری" htmlFor="cust-edit-type" error={errors.customer_type}>
              <select id="cust-edit-type" className="select" value={form.customer_type} onChange={(event) => setForm((prev) => ({ ...prev, customer_type: event.target.value }))}>
                <option value="individual">حقیقی</option>
                <option value="legal">حقوقی</option>
              </select>
            </Field>
            <Field label="گروه مشتری" htmlFor="cust-edit-group" error={errors.group}>
              <select id="cust-edit-group" className="select" value={form.group} onChange={(event) => setForm((prev) => ({ ...prev, group: event.target.value }))}>
                <option value="">— بدون گروه —</option>
                {groupRows.map((group) => (
                  <option key={group.id} value={group.id}>{group.name} ({group.code})</option>
                ))}
              </select>
            </Field>
            <Field label="نام شرکت" htmlFor="cust-edit-company" error={errors.company_name}>
              <input id="cust-edit-company" className="input" value={form.company_name} onChange={(event) => setForm((prev) => ({ ...prev, company_name: event.target.value }))} />
            </Field>
            <Field label="شناسه ملی" htmlFor="cust-edit-national" error={errors.national_id}>
              <input id="cust-edit-national" className="input ltr" value={form.national_id} onChange={(event) => setForm((prev) => ({ ...prev, national_id: normalizeToLatinDigits(event.target.value) }))} />
            </Field>
            <Field label="کد اقتصادی" htmlFor="cust-edit-economic" error={errors.economic_code}>
              <input id="cust-edit-economic" className="input ltr" value={form.economic_code} onChange={(event) => setForm((prev) => ({ ...prev, economic_code: normalizeToLatinDigits(event.target.value) }))} />
            </Field>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function CreditAccountPanel({ customerId, canAdd }: { customerId: string; canAdd: boolean }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [limit, setLimit] = useState("");
  const [notes, setNotes] = useState("");
  const [formError, setFormError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const query = useQuery<CustomerCreditAccount>({
    queryKey: ["staff-customer-credit", customerId],
    queryFn: () => apiFetch<CustomerCreditAccount>(`/customers/${customerId}/credit-account/`),
    retry: false,
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const normalized = normalizeToLatinDigits(limit.trim()).replace(/,/g, "");
      return apiFetch<CustomerCreditAccount>(`/customers/${customerId}/credit-account/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey(), credit_limit_toman: Math.trunc(Number(normalized)), notes: notes.trim() },
      });
    },
    onSuccess: async () => {
      toast.success("حساب اعتباری ثبت شد.");
      setLimit("");
      setNotes("");
      await queryClient.invalidateQueries({ queryKey: ["staff-customer-credit", customerId] });
    },
    onError: (error) => {
      setFormError(error);
      setErrors(fieldErrors(error));
      toast.error(faErrorMessage(error));
    },
  });

  const notFound = query.error instanceof ApiError && query.error.status === 404;

  return (
    <div className="stack">
      <Alert tone="warn">
        امکان اعتبار مشتری در سیاست فعلی سامانه به‌صورت fail-closed غیرفعال است؛ ثبت یا تغییر حساب اعتباری فقط پس از
        فعال‌سازی رسمی سیاست اعتبار در سرور معنا دارد و در غیر این صورت سرور درخواست را رد می‌کند.
      </Alert>

      {query.isLoading ? (
        <LoadingBlock />
      ) : notFound ? (
        <Alert tone="info">برای این مشتری حساب اعتباری ثبت نشده است.</Alert>
      ) : query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data ? (
        <Section title="حساب اعتباری مشتری">
          <KeyValue
            columns={2}
            items={[
              { label: "سقف اعتبار", value: <span className="mono">{toman(query.data.credit_limit_toman)}</span> },
              { label: "مانده استفاده‌شده", value: <span className="mono">{toman(query.data.outstanding_balance_toman)}</span> },
              { label: "ارز", value: query.data.currency },
              { label: "وضعیت", value: query.data.is_active ? <Badge tone="success">فعال</Badge> : <Badge tone="neutral">غیرفعال</Badge> },
              { label: "تأیید شده در", value: formatDateTime(query.data.approved_at) },
              { label: "توضیحات", value: query.data.notes || "—" },
            ]}
          />
        </Section>
      ) : null}

      {canAdd && (
        <Section title="ثبت / به‌روزرسانی حساب اعتباری">
          {formError ? <ErrorNotice error={formError} /> : null}
          <div className="form-grid">
            <Field label="سقف اعتبار (تومان)" htmlFor="credit-limit" required error={errors.credit_limit_toman}>
              <input id="credit-limit" className="input mono ltr" inputMode="numeric" value={limit} onChange={(event) => setLimit(event.target.value)} />
            </Field>
            <Field label="توضیحات" htmlFor="credit-notes" error={errors.notes} className="span-2">
              <textarea id="credit-notes" className="textarea" rows={2} value={notes} onChange={(event) => setNotes(event.target.value)} />
            </Field>
          </div>
          <div style={{ marginTop: 12 }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={createMutation.isPending}
              onClick={() => {
                const normalized = normalizeToLatinDigits(limit.trim()).replace(/,/g, "");
                if (!/^\d+$/.test(normalized)) {
                  setErrors({ credit_limit_toman: "سقف اعتبار باید عدد صحیح غیرمنفی باشد." });
                  return;
                }
                setErrors({});
                setFormError(null);
                createMutation.mutate();
              }}
            >
              {createMutation.isPending && <Spinner />}
              ثبت حساب اعتباری
            </button>
          </div>
        </Section>
      )}

      {!canAdd && !query.isLoading && (
        <div className="small muted">
          <AlertCircle size={14} /> برای ثبت حساب اعتباری مجوز لازم را ندارید.
        </div>
      )}
    </div>
  );
}
