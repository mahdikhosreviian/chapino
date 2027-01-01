import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, MapPin, Save, UserRound, UsersRound } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors } from "../../api/client";
import { optionsFor } from "../../api/labels";
import type {
  CustomerAddress,
  CustomerContact,
  CustomerProfile,
} from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  ErrorBlock,
  Field,
  LoadingBlock,
  PageHead,
  Spinner,
  Tabs,
} from "../../components/ui";
import { ErrorNotice, Section } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";

type TabId = "profile" | "addresses" | "contacts";

const addressConfig: ResourceConfig<CustomerAddress & Record<string, unknown>> = {
  title: "نشانی‌های من",
  description: "نشانی‌های ذخیره‌شده برای استفاده در تبدیل پیش‌فاکتور به سفارش و ارسال مرسوله.",
  path: "/customers/me/addresses/",
  queryKey: "customer-addresses",
  withRequestId: false,
  create: true,
  edit: true,
  remove: true,
  createLabel: "افزودن نشانی",
  searchPlaceholder: "جست‌وجوی نشانی…",
  fields: [
    { name: "label", label: "برچسب (مثلاً دفتر مرکزی)", type: "text", span: 2 },
    { name: "receiver_name", label: "نام گیرنده", type: "text", required: true },
    { name: "receiver_phone", label: "شماره تماس گیرنده", type: "text", required: true },
    { name: "province", label: "استان", type: "text", required: true },
    { name: "city", label: "شهر", type: "text", required: true },
    { name: "postal_code", label: "کد پستی", type: "text", required: true },
    { name: "address_line", label: "نشانی کامل", type: "textarea", required: true, span: 2 },
    { name: "is_default", label: "نشانی پیش‌فرض", type: "checkbox", defaultValue: false },
  ],
  columns: [
    {
      key: "label",
      header: "نشانی",
      render: (row) => (
        <div>
          <div className="cell-main">
            {row.label || "نشانی"} {row.is_default && <span className="badge badge-info">پیش‌فرض</span>}
          </div>
          <div className="cell-sub">
            {row.province}، {row.city}، {row.address_line}
          </div>
        </div>
      ),
    },
    {
      key: "receiver",
      header: "گیرنده",
      render: (row) => (
        <div>
          <div className="cell-main">{row.receiver_name}</div>
          <div className="cell-sub mono">{row.receiver_phone}</div>
        </div>
      ),
    },
    { key: "postal", header: "کد پستی", render: (row) => <span className="mono">{row.postal_code}</span> },
  ],
  emptyTitle: "نشانی‌ای ثبت نشده است",
  emptyDescription: "برای استفاده در سفارش‌ها، حداقل یک نشانی تحویل اضافه کنید.",
};

const contactConfig: ResourceConfig<CustomerContact & Record<string, unknown>> = {
  title: "راه‌های تماس من",
  description: "افراد و راه‌های تماس تکمیلی حساب شما برای هماهنگی سفارش‌ها.",
  path: "/customers/me/contacts/",
  queryKey: "customer-contacts",
  withRequestId: true,
  create: true,
  edit: true,
  remove: true,
  createLabel: "افزودن راه تماس",
  searchPlaceholder: "جست‌وجوی نام یا سمت…",
  fields: [
    { name: "full_name", label: "نام و نام خانوادگی", type: "text", required: true },
    { name: "role_title", label: "سمت", type: "text" },
    { name: "phone", label: "شماره تماس", type: "text" },
    { name: "email", label: "ایمیل", type: "text" },
    { name: "notes", label: "یادداشت", type: "textarea", span: 2 },
    { name: "is_primary", label: "تماس اصلی", type: "checkbox", defaultValue: false },
    { name: "is_active", label: "فعال", type: "checkbox", defaultValue: true },
  ],
  columns: [
    {
      key: "name",
      header: "نام",
      render: (row) => (
        <div>
          <div className="cell-main">
            {row.full_name}{" "}
            {row.is_primary && <span className="badge badge-info">اصلی</span>}{" "}
            {!row.is_active && <span className="badge">غیرفعال</span>}
          </div>
          <div className="cell-sub">{row.role_title || "—"}</div>
        </div>
      ),
    },
    {
      key: "phone",
      header: "راه تماس",
      render: (row) => (
        <div>
          <div className="cell-main mono">{row.phone || "—"}</div>
          <div className="cell-sub ltr">{row.email || "—"}</div>
        </div>
      ),
    },
    { key: "notes", header: "یادداشت", render: (row) => <span className="small muted">{row.notes || "—"}</span> },
  ],
  emptyTitle: "راه تماس تکمیلی ثبت نشده است",
  emptyDescription: "در صورت نیاز می‌توانید افراد یا شماره‌های تماس تکمیلی اضافه کنید.",
};

export function CustomerProfilePage() {
  const { user, reloadMe } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<TabId>("profile");

  const profileQuery = useQuery<CustomerProfile>({
    queryKey: ["customer", "profile"],
    queryFn: () => apiFetch("/customers/me/"),
  });

  const [form, setForm] = useState({
    email: "",
    first_name: "",
    last_name: "",
    customer_type: "individual",
    company_name: "",
    national_id: "",
    economic_code: "",
  });
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const [saveError, setSaveError] = useState<unknown>(null);

  useEffect(() => {
    if (!profileQuery.data) return;
    const profile = profileQuery.data;
    setForm({
      email: profile.email ?? "",
      first_name: profile.first_name ?? "",
      last_name: profile.last_name ?? "",
      customer_type: profile.customer_type ?? "individual",
      company_name: profile.company_name ?? "",
      national_id: profile.national_id ?? "",
      economic_code: profile.economic_code ?? "",
    });
  }, [profileQuery.data]);

  const updateMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<CustomerProfile>("/customers/me/", { method: "PATCH", body }),
    onSuccess: async (updated) => {
      toast.success("اطلاعات پروفایل ذخیره شد.");
      queryClient.setQueryData(["customer", "profile"], updated);
      await queryClient.invalidateQueries({ queryKey: ["customer", "profile"] });
      await reloadMe();
    },
    onError: (error) => {
      setSaveError(error);
      setLocalErrors(fieldErrors(error));
      toast.error(faErrorMessage(error));
    },
  });

  const submitProfile = () => {
    const errors: Record<string, string> = {};
    if (!form.first_name.trim() && !form.last_name.trim()) {
      errors.first_name = "حداقل نام یا نام خانوادگی را وارد کنید.";
    }
    if (form.customer_type === "legal" && !form.company_name.trim()) {
      errors.company_name = "نام شرکت برای مشتری حقوقی الزامی است.";
    }
    if (form.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
      errors.email = "قالب ایمیل معتبر نیست.";
    }
    if (Object.keys(errors).length > 0) {
      setLocalErrors(errors);
      return;
    }
    setSaveError(null);
    setLocalErrors({});
    updateMutation.mutate({
      email: form.email.trim(),
      first_name: form.first_name.trim(),
      last_name: form.last_name.trim(),
      customer_type: form.customer_type,
      company_name: form.company_name.trim(),
      national_id: form.national_id.trim(),
      economic_code: form.economic_code.trim(),
    });
  };

  const profile = profileQuery.data;

  return (
    <div className="stack-lg">
      <PageHead
        title="پروفایل و اطلاعات حساب"
        subtitle="اطلاعات شخصی/حقوقی، نشانی‌های تحویل و راه‌های تماس تکمیلی شما"
      />

      <Tabs
        tabs={[
          { id: "profile", label: "اطلاعات حساب", icon: UserRound },
          { id: "addresses", label: "نشانی‌ها", icon: MapPin },
          { id: "contacts", label: "راه‌های تماس", icon: UsersRound },
        ]}
        active={tab}
        onChange={(value) => setTab(value as TabId)}
      />

      {tab === "profile" ? (
        profileQuery.isLoading ? (
          <LoadingBlock />
        ) : profileQuery.isError ? (
          <ErrorBlock error={profileQuery.error} onRetry={() => void profileQuery.refetch()} />
        ) : (
          <div className="split-2">
            <Section title="اطلاعات حساب کاربری">
              <div className="stack">
                {saveError ? <ErrorNotice error={saveError} /> : null}
                <div className="note-card">
                  <div className="row" style={{ gap: 8 }}>
                    <UserRound size={16} />
                    <strong>{user?.username}</strong>
                  </div>
                  <div className="small muted mono" style={{ marginTop: 4 }}>
                    {profile?.phone_number || user?.phone_number || "—"}
                  </div>
                  <div className="small muted" style={{ marginTop: 4 }}>
                    نام کاربری و شماره موبایل توسط پشتیبانی مدیریت می‌شود.
                  </div>
                </div>

                <div className="form-grid">
                  <Field label="نام" htmlFor="profile-first-name" error={localErrors.first_name}>
                    <input
                      id="profile-first-name"
                      className="input"
                      value={form.first_name}
                      onChange={(event) => setForm({ ...form, first_name: event.target.value })}
                    />
                  </Field>
                  <Field label="نام خانوادگی" htmlFor="profile-last-name" error={localErrors.last_name}>
                    <input
                      id="profile-last-name"
                      className="input"
                      value={form.last_name}
                      onChange={(event) => setForm({ ...form, last_name: event.target.value })}
                    />
                  </Field>
                  <Field label="ایمیل" htmlFor="profile-email" error={localErrors.email}>
                    <input
                      id="profile-email"
                      className="input ltr"
                      dir="ltr"
                      type="email"
                      value={form.email}
                      onChange={(event) => setForm({ ...form, email: event.target.value })}
                    />
                  </Field>
                  <Field label="نوع مشتری" htmlFor="profile-type" error={localErrors.customer_type}>
                    <select
                      id="profile-type"
                      className="select"
                      value={form.customer_type}
                      onChange={(event) => setForm({ ...form, customer_type: event.target.value })}
                    >
                      {optionsFor("customer_type").map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field
                    label="نام شرکت"
                    htmlFor="profile-company"
                    error={localErrors.company_name}
                    hint={form.customer_type === "legal" ? "برای مشتری حقوقی الزامی است." : "اختیاری"}
                  >
                    <input
                      id="profile-company"
                      className="input"
                      value={form.company_name}
                      onChange={(event) => setForm({ ...form, company_name: event.target.value })}
                    />
                  </Field>
                  <Field label="شناسه ملی" htmlFor="profile-national-id" error={localErrors.national_id}>
                    <input
                      id="profile-national-id"
                      className="input ltr"
                      dir="ltr"
                      value={form.national_id}
                      onChange={(event) => setForm({ ...form, national_id: event.target.value })}
                    />
                  </Field>
                  <Field label="کد اقتصادی" htmlFor="profile-economic-code" error={localErrors.economic_code} className="span-2">
                    <input
                      id="profile-economic-code"
                      className="input ltr"
                      dir="ltr"
                      value={form.economic_code}
                      onChange={(event) => setForm({ ...form, economic_code: event.target.value })}
                    />
                  </Field>
                </div>

                <div className="btn-row">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={submitProfile}
                    disabled={updateMutation.isPending}
                  >
                    {updateMutation.isPending ? <Spinner /> : <Save size={16} />}
                    ذخیره تغییرات
                  </button>
                </div>
              </div>
            </Section>

            <Section title="گروه مشتری و اطلاعات سازمانی">
              <div className="stack">
                <div className="note-card">
                  <div className="row" style={{ gap: 8 }}>
                    <Building2 size={16} />
                    <strong>گروه مشتری</strong>
                  </div>
                  <div style={{ marginTop: 8 }}>
                    {profile?.group ? (
                      <>
                        <span className="badge badge-info">{profile.group.name}</span>{" "}
                        <span className="small muted mono">({profile.group.code})</span>
                      </>
                    ) : (
                      <span className="small muted">گروهی برای حساب شما تعیین نشده است.</span>
                    )}
                  </div>
                  <div className="small muted" style={{ marginTop: 8 }}>
                    گروه مشتری و سیاست‌های تخفیف/قیمت‌گذاری توسط کارشناسان مدیریت می‌شود و از این صفحه قابل تغییر نیست.
                  </div>
                </div>
                <div className="kv-grid" style={{ gridTemplateColumns: "1fr" }}>
                  <div className="kv-item">
                    <div className="kv-label">نوع نمایشی</div>
                    <div className="kv-value">{profile?.customer_type_display || "—"}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">شناسه مشتری</div>
                    <div className="kv-value mono ltr small">{profile?.id || "—"}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">تاریخ عضویت</div>
                    <div className="kv-value small">{profile?.created_at ? new Date(profile.created_at).toLocaleDateString("fa-IR") : "—"}</div>
                  </div>
                </div>
                <Alert tone="warn" title="اعتبار مشتری (خرید اعتباری)">
                  امکان استفاده از اعتبار مشتری در وضعیت فعلی غیرفعال است (fail-closed). فعال‌سازی و تخصیص اعتبار
                  فقط توسط کارشناسان مجاز و پس از سیاست‌گذاری رسمی انجام می‌شود.
                </Alert>
              </div>
            </Section>
          </div>
        )
      ) : null}

      {tab === "addresses" ? (
        <div className="panel panel-pad">
          <ResourceManager config={addressConfig} />
        </div>
      ) : null}

      {tab === "contacts" ? (
        <div className="panel panel-pad">
          <ResourceManager config={contactConfig} />
        </div>
      ) : null}
    </div>
  );
}
