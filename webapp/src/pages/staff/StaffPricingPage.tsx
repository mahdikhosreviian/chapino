import { useMemo, useState } from "react";
import { apiFetch, newKey } from "../../api/client";
import { formatDateTime, toFaDigits, toman } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import { Alert, PageHead, StatusBadge, Tabs } from "../../components/ui";
import { ResourceManager, type FieldOption, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, jsonField, selectField, shortCode } from "./shared";
import type { Column } from "../../components/kit";

type Row = Record<string, unknown>;

function opts(entries: Array<[string, string]>): FieldOption[] {
  return entries.map(([value, label]) => ({ value, label }));
}

const ADJUSTMENT_OPTIONS = opts([
  ["percentage", "درصدی"],
  ["fixed_amount", "مبلغ ثابت"],
  ["group_price_adjustment", "تعدیل گروه مشتری"],
  ["tier_amount", "مبلغ پلکانی"],
]);

const COMPONENT_TYPE_OPTIONS = opts([
  ["base", "پایه"], ["setup", "راه‌اندازی"], ["fixed", "ثابت"], ["per_unit", "به ازای واحد"],
  ["per_area", "به ازای مساحت"], ["per_quantity", "به ازای تعداد"], ["production_method", "روش تولید"],
  ["machine_cost", "هزینه ماشین"], ["material_consumption", "مصرف مواد"], ["design", "طراحی"],
  ["prepress_plate", "زینک/پیش از چاپ"], ["post_processing", "پس از چاپ"], ["packaging", "بسته‌بندی"],
  ["urgency", "فوریت"], ["waste", "ضایعات"], ["outsourced_supplier", "تأمین‌کننده بیرونی"],
  ["shipping", "ارسال"], ["other", "سایر"],
]);

const PRICING_BASIS_OPTIONS = opts([
  ["fixed", "ثابت"], ["per_unit", "به ازای واحد"], ["per_area_m2", "به ازای متر مربع"],
  ["per_quantity", "به ازای تعداد"], ["per_thousand", "به ازای هزار"], ["per_hour", "به ازای ساعت"],
  ["per_kilogram", "به ازای کیلوگرم"], ["percentage", "درصدی"], ["formula", "فرمول"], ["other", "سایر"],
]);

const CONDITION_TYPE_OPTIONS = opts([
  ["attribute_comparison", "مقایسه ویژگی"], ["attribute_membership", "عضویت ویژگی"],
  ["quantity_range", "بازه تعداد"], ["color_count_range", "بازه تعداد رنگ"],
  ["production_method", "روش تولید"], ["boolean_flag", "پرچم بولی"], ["approved_input", "ورودی تأییدشده"],
]);

const OPERATOR_OPTIONS = opts([
  ["equals", "برابر"], ["not_equals", "نابرابر"], ["less_than", "کمتر از"],
  ["less_than_or_equal", "کمتر یا مساوی"], ["greater_than", "بیشتر از"],
  ["greater_than_or_equal", "بیشتر یا مساوی"], ["between", "بین"], ["in", "در مجموعه"],
  ["not_in", "خارج از مجموعه"], ["is_true", "درست است"], ["is_false", "نادرست است"],
]);

const STACKING_OPTIONS = opts([
  ["exclusive", "انحصاری"],
  ["stackable", "قابل جمع"],
]);

const OUTPUT_BASIS_OPTIONS = opts([
  ["toman", "تومان"], ["quantity", "تعداد"], ["other", "سایر"],
]);

interface TabDef {
  id: string;
  label: string;
  permission: string;
  config: ResourceConfig<Row>;
}

function versionField(required = true): FormField {
  return { ...fieldFrom("version", "نسخه تعریف قیمت", "select", { required }), optionsFrom: { path: "/pricing/admin/versions/", labelKey: "version_number", hintKey: "status" } };
}

function buildTabs(): TabDef[] {
  const serviceCodes: ResourceConfig<Row> = {
    title: "کدهای سرویس",
    description: "کدهای سرویس قابل استعلام (مثل طراحی اختصاصی) که مستقل از محصول قیمت‌گذاری می‌شوند.",
    path: "/pricing/admin/service-codes/",
    queryKey: "pricing-service-codes",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_pricingservicecode",
    editPermission: "pricing.change_pricingservicecode",
    deletePermission: "pricing.delete_pricingservicecode",
    columns: [
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code)}</span> },
      { key: "label", header: "عنوان", render: (r) => String(r.label ?? "—") },
      { key: "description", header: "توضیح", render: (r) => String(r.description ?? "—") },
      { key: "active", header: "فعال", render: (r) => <StatusBadge kind="approval" value={r.is_active ? "active" : "revoked"} dot={false} /> },
    ],
    fields: [
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("label", "عنوان", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      checkField("is_active", "فعال", true),
    ],
  };

  const rules: ResourceConfig<Row> = {
    title: "قواعد قیمت‌گذاری",
    description: "قاعده‌های منطقی قیمت‌گذاری؛ هر قاعده یک یا چند نسخه دارد که پس از انتشار معتبر می‌شوند.",
    path: "/pricing/admin/rules/",
    queryKey: "pricing-rules",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_pricingrule",
    editPermission: "pricing.change_pricingrule",
    deletePermission: "pricing.delete_pricingrule",
    columns: [
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code)}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "product", header: "محصول", render: (r) => shortCode(r.product) },
      { key: "service", header: "کد سرویس", render: (r) => shortCode(r.service_code) },
      { key: "group", header: "گروه مشتری", render: (r) => shortCode(r.customer_group) },
      { key: "desc", header: "توضیح", render: (r) => String(r.description ?? "—") },
    ],
    fields: [
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      { ...fieldFrom("product", "محصول"), type: "select", optionsFrom: { path: "/catalog/admin/products/", labelKey: "name", hintKey: "sku" } },
      { ...fieldFrom("service_code", "کد سرویس"), type: "select", optionsFrom: { path: "/pricing/admin/service-codes/", labelKey: "label", hintKey: "code" } },
      { ...fieldFrom("customer_group", "گروه مشتری"), type: "select", optionsFrom: { path: "/customer-groups/", labelKey: "name", hintKey: "code" } },
    ],
  };

  const versions: ResourceConfig<Row> = {
    title: "نسخه‌های قواعد",
    description: "نسخه‌های پیش‌نویس، منتشرشده و بازنشسته. انتشار و بازنشستگی با مجوز جداگانه و ثبت دلیل انجام می‌شود.",
    path: "/pricing/admin/versions/",
    queryKey: "pricing-versions",
    create: true, edit: true,
    createPermission: "pricing.add_pricingruleversion",
    editPermission: "pricing.change_pricingruleversion",
    columns: [
      { key: "rule", header: "قاعده", render: (r) => shortCode(r.rule) },
      { key: "ver", header: "نسخه", render: (r) => <span className="mono">{toFaDigits(String(r.version_number ?? "—"))}</span> },
      { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="rule_version" value={String(r.status ?? "")} /> },
      { key: "from", header: "اعتبار از", render: (r) => <span className="small">{formatDateTime(r.effective_from as string)}</span> },
      { key: "to", header: "اعتبار تا", render: (r) => <span className="small muted">{formatDateTime(r.effective_to as string)}</span> },
      { key: "base", header: "قیمت پایه", render: (r) => <span className="mono">{r.base_price_toman !== null && r.base_price_toman !== undefined ? toman(Number(r.base_price_toman)) : "—"}</span> },
      { key: "minq", header: "حداقل تعداد", render: (r) => <span className="mono">{String(r.minimum_quantity ?? "—")}</span> },
      { key: "summary", header: "شرح تغییر", render: (r) => String(r.change_summary ?? "—") },
    ],
    fields: [
      { ...fieldFrom("rule", "قاعده", "select", { required: true }), optionsFrom: { path: "/pricing/admin/rules/", labelKey: "name", hintKey: "code" } },
      fieldFrom("effective_from", "اعتبار از", "datetime", { required: true }),
      fieldFrom("effective_to", "اعتبار تا", "datetime"),
      fieldFrom("base_price_toman", "قیمت پایه (تومان)", "number", { integer: true, min: 0 }),
      fieldFrom("minimum_quantity", "حداقل تعداد", "text", { placeholder: "1.000000" }),
      fieldFrom("minimum_charge_toman", "حداقل مبلغ (تومان)", "number", { integer: true, min: 0 }),
      fieldFrom("change_summary", "شرح تغییر", "textarea"),
    ],
    rowActions: [
      {
        label: "انتشار",
        tone: "soft",
        permission: "pricing.publish_pricingruleversion",
        visible: (r) => r.status === "draft",
        confirm: {
          title: "انتشار نسخه قیمت‌گذاری",
          message: "پس از انتشار، این نسخه برای صدور پیش‌فاکتور معتبر می‌شود. انتشار تحت قفل‌های سرویس و اعتبارسنجی کامل سرور انجام می‌شود.",
          confirmLabel: "انتشار",
          withReason: true,
          reasonLabel: "دلیل انتشار",
        },
        run: (r, ctx) =>
          apiFetch(`/pricing/admin/versions/${String(r.id)}/publish/`, {
            method: "POST",
            idempotency: true,
            body: { request_id: newKey(), reason: ctx.reason },
          }),
        successMessage: "نسخه با موفقیت منتشر شد.",
      },
      {
        label: "بازنشستگی",
        tone: "danger",
        permission: "pricing.retire_pricingruleversion",
        visible: (r) => r.status === "published",
        confirm: {
          title: "بازنشستگی نسخه قیمت‌گذاری",
          message: "نسخه بازنشسته دیگر برای پیش‌فاکتورهای جدید استفاده نمی‌شود؛ پیش‌فاکتورهای صادرشده قبلی دست‌نخورده می‌مانند.",
          confirmLabel: "بازنشسته کن",
          withReason: true,
          reasonLabel: "دلیل بازنشستگی",
          danger: true,
        },
        run: (r, ctx) =>
          apiFetch(`/pricing/admin/versions/${String(r.id)}/retire/`, {
            method: "POST",
            idempotency: true,
            body: { request_id: newKey(), reason: ctx.reason },
          }),
        successMessage: "نسخه بازنشسته شد.",
      },
    ],
  };

  const formulas: ResourceConfig<Row> = {
    title: "فرمول‌ها",
    description: "فرمول‌های محاسباتی نسخه‌های قیمت‌گذاری. متن فرمول با parser امن سرور اعتبارسنجی می‌شود.",
    path: "/pricing/admin/formulas/",
    queryKey: "pricing-formulas",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_pricingformula",
    editPermission: "pricing.change_pricingformula",
    deletePermission: "pricing.delete_pricingformula",
    columns: [
      { key: "version", header: "نسخه", render: (r) => shortCode(r.version) },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code)}</span> },
      { key: "label", header: "عنوان", render: (r) => String(r.label ?? "—") },
      { key: "basis", header: "مبنای خروجی", render: (r) => String(r.output_basis ?? "—") },
      { key: "unit", header: "واحد", render: (r) => String(r.output_unit ?? "—") },
    ],
    fields: [
      versionField(),
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("label", "عنوان", "text", { required: true }),
      selectField("output_basis", "مبنای خروجی", OUTPUT_BASIS_OPTIONS, { required: true }),
      fieldFrom("output_unit", "واحد خروجی (اختیاری)"),
      fieldFrom("source", "متن فرمول", "textarea", { required: true }),
    ],
  };

  const components: ResourceConfig<Row> = {
    title: "اجزای قیمت",
    description: "اجزای تشکیل‌دهنده قیمت (پایه، راه‌اندازی، مواد، ماشین و …) در هر نسخه.",
    path: "/pricing/admin/components/",
    queryKey: "pricing-components",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_pricingcomponent",
    editPermission: "pricing.change_pricingcomponent",
    deletePermission: "pricing.delete_pricingcomponent",
    columns: [
      { key: "version", header: "نسخه", render: (r) => shortCode(r.version) },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code)}</span> },
      { key: "label", header: "عنوان", render: (r) => String(r.label ?? "—") },
      { key: "type", header: "نوع", render: (r) => String(r.component_type ?? "—") },
      { key: "basis", header: "مبنا", render: (r) => String(r.pricing_basis ?? "—") },
      { key: "rate", header: "نرخ", render: (r) => <span className="mono">{String(r.rate_amount ?? r.percentage_rate ?? "—")}</span> },
      { key: "visible", header: "نمایان به مشتری", render: (r) => (r.is_customer_visible ? "بله" : "خیر") },
    ],
    fields: [
      versionField(),
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("label", "عنوان", "text", { required: true }),
      selectField("component_type", "نوع جزء", COMPONENT_TYPE_OPTIONS, { required: true }),
      selectField("pricing_basis", "مبنای محاسبه", PRICING_BASIS_OPTIONS, { required: true }),
      fieldFrom("unit", "واحد"),
      fieldFrom("rate_amount", "نرخ مبلغی", "text", { placeholder: "0.000000" }),
      fieldFrom("percentage_rate", "نرخ درصدی", "text", { placeholder: "0.000000" }),
      fieldFrom("formula", "فرمول", "textarea"),
      { ...fieldFrom("production_method", "روش تولید"), type: "select", optionsFrom: { path: "/catalog/admin/production-methods/", labelKey: "name", hintKey: "code" } },
      checkField("is_customer_visible", "نمایان به مشتری", false),
      fieldFrom("internal_notes", "یادداشت داخلی", "textarea"),
      fieldFrom("sort_order", "ترتیب نمایش", "number", { integer: true, defaultValue: 0 }),
    ],
  };

  const tiers: ResourceConfig<Row> = {
    title: "پلکان‌های قیمت",
    description: "نرخ‌های پلکانی وابسته به تعداد برای اجزای قیمت.",
    path: "/pricing/admin/tiers/",
    queryKey: "pricing-tiers",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_pricingtier",
    editPermission: "pricing.change_pricingtier",
    deletePermission: "pricing.delete_pricingtier",
    columns: [
      { key: "component", header: "جزء", render: (r) => shortCode(r.component) },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code)}</span> },
      { key: "min", header: "از تعداد", render: (r) => <span className="mono">{toFaDigits(String(r.min_quantity ?? "—"))}</span> },
      { key: "max", header: "تا تعداد", render: (r) => <span className="mono">{r.max_quantity !== null && r.max_quantity !== undefined ? toFaDigits(String(r.max_quantity)) : "∞"}</span> },
      { key: "rate", header: "نرخ واحد", render: (r) => <span className="mono">{String(r.unit_rate ?? "—")}</span> },
      { key: "pct", header: "نرخ درصدی", render: (r) => <span className="mono">{String(r.percentage_rate ?? "—")}</span> },
    ],
    fields: [
      { ...fieldFrom("component", "جزء قیمت", "select", { required: true }), optionsFrom: { path: "/pricing/admin/components/", labelKey: "label", hintKey: "code" } },
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("min_quantity", "حداقل تعداد", "number", { required: true, integer: true, min: 0 }),
      fieldFrom("max_quantity", "حداکثر تعداد", "number", { integer: true, min: 0 }),
      fieldFrom("unit_rate", "نرخ واحد", "text"),
      fieldFrom("percentage_rate", "نرخ درصدی", "text"),
      fieldFrom("formula", "فرمول", "textarea"),
    ],
  };

  const ruleFields = (typeName: "discount_type" | "surcharge_type", typeLabel: string): FormField[] => [
    versionField(),
    fieldFrom("code", "کد", "text", { required: true }),
    fieldFrom("label", "عنوان", "text", { required: true }),
    selectField(typeName, typeLabel, ADJUSTMENT_OPTIONS, { required: true }),
    fieldFrom("percentage", "درصد", "text", { placeholder: "0.000000" }),
    fieldFrom("amount_toman", "مبلغ (تومان)", "number", { integer: true, min: 0 }),
    fieldFrom("cap_toman", "سقف (تومان)", "number", { integer: true, min: 0 }),
    fieldFrom("floor_toman", "کف (تومان)", "number", { integer: true, min: 0 }),
    fieldFrom("min_quantity", "حداقل تعداد", "text"),
    fieldFrom("max_quantity", "حداکثر تعداد", "text"),
    fieldFrom("priority", "اولویت", "number", { integer: true, defaultValue: 0 }),
    selectField("stacking_behavior", "رفتار ترکیب", STACKING_OPTIONS, { required: true, defaultValue: "exclusive" }),
    checkField("is_active", "فعال", true),
  ];

  const adjustmentColumns = (typeKey: string): Column<Row>[] => [
    { key: "version", header: "نسخه", render: (r) => shortCode(r.version) },
    { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code)}</span> },
    { key: "label", header: "عنوان", render: (r) => String(r.label ?? "—") },
    { key: typeKey, header: "نوع", render: (r) => String(r[typeKey] ?? "—") },
    { key: "percentage", header: "درصد", render: (r) => <span className="mono">{String(r.percentage ?? "—")}</span> },
    { key: "amount", header: "مبلغ", render: (r) => <span className="mono">{r.amount_toman !== null && r.amount_toman !== undefined ? toman(Number(r.amount_toman)) : "—"}</span> },
    { key: "priority", header: "اولویت", render: (r) => <span className="mono">{toFaDigits(String(r.priority ?? "—"))}</span> },
    { key: "stacking", header: "ترکیب", render: (r) => String(r.stacking_behavior ?? "—") },
    { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
  ];

  const discounts: ResourceConfig<Row> = {
    title: "تخفیف‌ها",
    description: "قواعد تخفیف قابل اعمال در نسخه‌های قیمت‌گذاری.",
    path: "/pricing/admin/discounts/",
    queryKey: "pricing-discounts",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_discountrule",
    editPermission: "pricing.change_discountrule",
    deletePermission: "pricing.delete_discountrule",
    columns: adjustmentColumns("discount_type"),
    fields: ruleFields("discount_type", "نوع تخفیف"),
  };

  const surcharges: ResourceConfig<Row> = {
    title: "هزینه‌های افزوده",
    description: "قواعد هزینه افزوده (فوریت، خدمات ویژه و …).",
    path: "/pricing/admin/surcharges/",
    queryKey: "pricing-surcharges",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_surchargerule",
    editPermission: "pricing.change_surchargerule",
    deletePermission: "pricing.delete_surchargerule",
    columns: adjustmentColumns("surcharge_type"),
    fields: ruleFields("surcharge_type", "نوع هزینه افزوده"),
  };

  const conditions: ResourceConfig<Row> = {
    title: "شرایط اعمال",
    description: "شرایط اعمال اجزا، تخفیف‌ها و هزینه‌های افزوده بر اساس ویژگی‌ها یا بازه‌ها.",
    path: "/pricing/admin/conditions/",
    queryKey: "pricing-conditions",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "pricing.add_pricingcondition",
    editPermission: "pricing.change_pricingcondition",
    deletePermission: "pricing.delete_pricingcondition",
    columns: [
      { key: "version", header: "نسخه", render: (r) => shortCode(r.version) },
      { key: "component", header: "جزء", render: (r) => shortCode(r.component) },
      { key: "discount", header: "تخفیف", render: (r) => shortCode(r.discount_rule) },
      { key: "surcharge", header: "هزینه افزوده", render: (r) => shortCode(r.surcharge_rule) },
      { key: "type", header: "نوع شرط", render: (r) => String(r.condition_type ?? "—") },
      { key: "attr", header: "ویژگی", render: (r) => <span className="mono">{String(r.attribute_code ?? "—")}</span> },
      { key: "op", header: "عملگر", render: (r) => String(r.operator ?? "—") },
    ],
    fields: [
      versionField(),
      { ...fieldFrom("component", "جزء قیمت"), type: "select", optionsFrom: { path: "/pricing/admin/components/", labelKey: "label", hintKey: "code" } },
      { ...fieldFrom("discount_rule", "قاعده تخفیف"), type: "select", optionsFrom: { path: "/pricing/admin/discounts/", labelKey: "label", hintKey: "code" } },
      { ...fieldFrom("surcharge_rule", "قاعده هزینه افزوده"), type: "select", optionsFrom: { path: "/pricing/admin/surcharges/", labelKey: "label", hintKey: "code" } },
      selectField("condition_type", "نوع شرط", CONDITION_TYPE_OPTIONS, { required: true }),
      fieldFrom("attribute_code", "کد ویژگی"),
      selectField("operator", "عملگر", OPERATOR_OPTIONS, { defaultValue: "equals" }),
      jsonField("value_json", "مقدار (JSON)"),
      fieldFrom("min_value", "حداقل مقدار"),
      fieldFrom("max_value", "حداکثر مقدار"),
      { ...fieldFrom("production_method", "روش تولید"), type: "select", optionsFrom: { path: "/catalog/admin/production-methods/", labelKey: "name", hintKey: "code" } },
      checkField("expected_boolean", "مقدار بولی مورد انتظار", false),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
    ],
  };

  return [
    { id: "service-codes", label: "کدهای سرویس", permission: "pricing.view_pricingservicecode", config: serviceCodes },
    { id: "rules", label: "قواعد", permission: "pricing.view_pricingrule", config: rules },
    { id: "versions", label: "نسخه‌ها", permission: "pricing.view_pricingruleversion", config: versions },
    { id: "formulas", label: "فرمول‌ها", permission: "pricing.view_pricingformula", config: formulas },
    { id: "components", label: "اجزا", permission: "pricing.view_pricingcomponent", config: components },
    { id: "tiers", label: "پلکان‌ها", permission: "pricing.view_pricingtier", config: tiers },
    { id: "discounts", label: "تخفیف‌ها", permission: "pricing.view_discountrule", config: discounts },
    { id: "surcharges", label: "هزینه‌های افزوده", permission: "pricing.view_surchargerule", config: surcharges },
    { id: "conditions", label: "شرایط", permission: "pricing.view_pricingcondition", config: conditions },
  ];
}

export function StaffPricingPage() {
  const { hasPermission } = useAuth();
  const allTabs = useMemo(buildTabs, []);
  const visibleTabs = allTabs.filter((tab) => hasPermission(tab.permission));
  const [active, setActive] = useState(visibleTabs[0]?.id ?? "");
  const current = visibleTabs.find((tab) => tab.id === active) ?? visibleTabs[0];

  return (
    <div className="stack-lg">
      <PageHead
        title="تعاریف قیمت‌گذاری"
        subtitle="مدیریت کدهای سرویس، قواعد، نسخه‌ها، فرمول‌ها، اجزا، پلکان‌ها، تخفیف‌ها، هزینه‌های افزوده و شرایط. قیمت‌ها فقط از طریق تعاریف منتشرشده محاسبه می‌شوند."
      />
      <Alert tone="warn">
        این بخش «تعریف» قیمت‌گذاری است، نه صدور پیش‌فاکتور. هر تغییری که منتشر شود بر پیش‌فاکتورهای جدید اثر می‌گذارد و
        snapshotهای مالی قبلی تغییر نمی‌کنند. انتشار/بازنشستگی نسخه‌ها مجوز جداگانه و ثبت دلیل الزامی دارد.
      </Alert>
      <Tabs tabs={visibleTabs.map((tab) => ({ id: tab.id, label: tab.label }))} active={current?.id ?? ""} onChange={setActive} />
      {current ? (
        <ResourceManager config={current.config} />
      ) : (
        <Alert tone="warn">هیچ مجوز مشاهده‌ای برای تعاریف قیمت‌گذاری ندارید.</Alert>
      )}
    </div>
  );
}
