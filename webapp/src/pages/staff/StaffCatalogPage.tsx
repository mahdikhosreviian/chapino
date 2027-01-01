import { useMemo, useState } from "react";
import { toFaDigits } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import { Alert, PageHead, StatusBadge, Tabs } from "../../components/ui";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, jsonField, selectField } from "./shared";

type Row = Record<string, unknown>;

const AVAILABILITY_OPTIONS = [
  { value: "available", label: "موجود" },
  { value: "out_of_stock", label: "ناموجود" },
  { value: "quote_required", label: "استعلامی" },
  { value: "supplier_sourced", label: "تأمین از تأمین‌کننده" },
  { value: "temporarily_unavailable", label: "موقتاً ناموجود" },
  { value: "discontinued", label: "توقف تولید" },
];

const DATA_TYPE_OPTIONS = [
  { value: "text", label: "متن" },
  { value: "integer", label: "عدد صحیح" },
  { value: "decimal", label: "عدد اعشاری" },
  { value: "single_choice", label: "انتخاب تکی" },
  { value: "multi_choice", label: "انتخاب چندگانه" },
  { value: "boolean", label: "بولی" },
  { value: "dimension", label: "ابعاد" },
  { value: "file", label: "فایل" },
  { value: "color", label: "رنگ" },
];

function productSelect(required = true): FormField {
  return { ...fieldFrom("product", "محصول", "select", { required }), optionsFrom: { path: "/catalog/admin/products/", labelKey: "name", hintKey: "sku" } };
}

function boolCell(value: unknown) {
  return value ? <StatusBadge kind="approval" value="active" dot={false} /> : <StatusBadge kind="approval" value="revoked" dot={false} />;
}

interface TabDef {
  id: string;
  label: string;
  permission: string;
  config: ResourceConfig<Row>;
}

function buildTabs(): TabDef[] {
  const categories: ResourceConfig<Row> = {
    title: "دسته‌بندی‌ها",
    path: "/catalog/admin/categories/",
    queryKey: "catalog-categories",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productcategory",
    editPermission: "catalog.change_productcategory",
    deletePermission: "catalog.delete_productcategory",
    columns: [
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "parent", header: "والد", render: (r) => (r.parent ? <span className="mono small">{String(r.parent).slice(0, 8)}…</span> : "—") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
      { key: "active", header: "فعال", render: (r) => boolCell(r.is_active) },
    ],
    fields: [
      { ...fieldFrom("parent", "دسته والد"), type: "select", optionsFrom: { path: "/catalog/admin/categories/", labelKey: "name", hintKey: "code" } },
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      checkField("is_active", "فعال", true),
      fieldFrom("sort_order", "ترتیب نمایش", "number", { integer: true, defaultValue: 0 }),
    ],
  };

  const productionMethods: ResourceConfig<Row> = {
    title: "روش‌های تولید",
    path: "/catalog/admin/production-methods/",
    queryKey: "catalog-production-methods",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productionmethod",
    editPermission: "catalog.change_productionmethod",
    deletePermission: "catalog.delete_productionmethod",
    columns: [
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
      { key: "active", header: "فعال", render: (r) => boolCell(r.is_active) },
    ],
    fields: [
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      checkField("is_active", "فعال", true),
      fieldFrom("sort_order", "ترتیب نمایش", "number", { integer: true, defaultValue: 0 }),
    ],
  };

  const products: ResourceConfig<Row> = {
    title: "محصولات",
    description: "محصولات کاتالوگ؛ انتشار در وب‌سایت عمومی فقط با is_published و is_active کنترل می‌شود و قیمتی روی محصول ذخیره نمی‌شود.",
    path: "/catalog/admin/products/",
    queryKey: "catalog-products",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_product",
    editPermission: "catalog.change_product",
    deletePermission: "catalog.delete_product",
    columns: [
      { key: "sku", header: "SKU", render: (r) => <span className="mono small">{String(r.sku ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "slug", header: "نامک", render: (r) => <span className="mono small ltr">{String(r.slug ?? "—")}</span> },
      { key: "category", header: "دسته", render: (r) => <span className="mono small">{String(r.category ?? "—").slice(0, 8)}…</span> },
      { key: "availability", header: "موجودی", render: (r) => <StatusBadge kind="availability" value={String(r.availability_status ?? "")} dot={false} /> },
      { key: "published", header: "منتشرشده", render: (r) => boolCell(r.is_published) },
      { key: "active", header: "فعال", render: (r) => boolCell(r.is_active) },
    ],
    fields: [
      { ...fieldFrom("category", "دسته‌بندی", "select", { required: true }), optionsFrom: { path: "/catalog/admin/categories/", labelKey: "name", hintKey: "code" } },
      fieldFrom("sku", "SKU", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("slug", "نامک (slug)", "text", { required: true }),
      fieldFrom("short_description", "توضیح کوتاه", "textarea", { span: 2 }),
      fieldFrom("description", "توضیح کامل", "textarea", { span: 2 }),
      selectField("availability_status", "وضعیت موجودی", AVAILABILITY_OPTIONS, { required: true, defaultValue: "quote_required" }),
      fieldFrom("supplier_source", "منبع تأمین (در صورت supplier_sourced)"),
      fieldFrom("supplier_lead_time_days", "زمان تأمین (روز)", "number", { integer: true, min: 0 }),
      checkField("is_active", "فعال", true),
      checkField("is_published", "منتشرشده در وب‌سایت", false),
    ],
  };

  const productMethods: ResourceConfig<Row> = {
    title: "روش‌های تولید محصول",
    path: "/catalog/admin/product-production-methods/",
    queryKey: "catalog-product-methods",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productproductionmethod",
    editPermission: "catalog.change_productproductionmethod",
    deletePermission: "catalog.delete_productproductionmethod",
    columns: [
      { key: "product", header: "محصول", render: (r) => <span className="mono small">{String(r.product ?? "—").slice(0, 8)}…</span> },
      { key: "method", header: "روش تولید", render: (r) => <span className="mono small">{String(r.production_method ?? "—").slice(0, 8)}…</span> },
      { key: "available", header: "در دسترس", render: (r) => (r.is_available ? "بله" : "خیر") },
    ],
    fields: [
      productSelect(),
      { ...fieldFrom("production_method", "روش تولید", "select", { required: true }), optionsFrom: { path: "/catalog/admin/production-methods/", labelKey: "name", hintKey: "code" } },
      checkField("is_available", "در دسترس", true),
    ],
  };

  const attributes: ResourceConfig<Row> = {
    title: "ویژگی‌های محصول",
    path: "/catalog/admin/attributes/",
    queryKey: "catalog-attributes",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productattribute",
    editPermission: "catalog.change_productattribute",
    deletePermission: "catalog.delete_productattribute",
    columns: [
      { key: "product", header: "محصول", render: (r) => <span className="mono small">{String(r.product ?? "—").slice(0, 8)}…</span> },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "label", header: "برچسب", render: (r) => String(r.label ?? "—") },
      { key: "type", header: "نوع داده", render: (r) => String(r.data_type ?? "—") },
      { key: "unit", header: "واحد", render: (r) => String(r.unit || "—") },
      { key: "required", header: "الزامی", render: (r) => (r.is_required ? "بله" : "خیر") },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      productSelect(),
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("label", "برچسب", "text", { required: true }),
      selectField("data_type", "نوع داده", DATA_TYPE_OPTIONS, { required: true, defaultValue: "text" }),
      fieldFrom("unit", "واحد"),
      checkField("is_required", "الزامی", false),
      jsonField("options", "گزینه‌ها (JSON آرایه)", { span: 2 }),
      jsonField("validation_rules", "قواعد اعتبارسنجی (JSON)", { span: 2 }),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
      checkField("is_active", "فعال", true),
    ],
  };

  const attributeValues: ResourceConfig<Row> = {
    title: "مقادیر ویژگی‌ها",
    path: "/catalog/admin/attribute-values/",
    queryKey: "catalog-attribute-values",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productattributevalue",
    editPermission: "catalog.change_productattributevalue",
    deletePermission: "catalog.delete_productattributevalue",
    columns: [
      { key: "attribute", header: "ویژگی", render: (r) => <span className="mono small">{String(r.attribute ?? "—").slice(0, 8)}…</span> },
      { key: "value", header: "مقدار", render: (r) => <span className="small">{JSON.stringify(r.value)}</span> },
      { key: "created", header: "ثبت", render: (r) => <span className="small muted">{String(r.created_at ?? "").slice(0, 10)}</span> },
    ],
    fields: [
      { ...fieldFrom("attribute", "ویژگی", "select", { required: true }), optionsFrom: { path: "/catalog/admin/attributes/", labelKey: "label", hintKey: "code" } },
      jsonField("value", "مقدار (JSON)", { required: true, span: 2 }),
    ],
  };

  const optionGroups: ResourceConfig<Row> = {
    title: "گروه‌های گزینه",
    path: "/catalog/admin/option-groups/",
    queryKey: "catalog-option-groups",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productoptiongroup",
    editPermission: "catalog.change_productoptiongroup",
    deletePermission: "catalog.delete_productoptiongroup",
    columns: [
      { key: "product", header: "محصول", render: (r) => <span className="mono small">{String(r.product ?? "—").slice(0, 8)}…</span> },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      productSelect(),
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
      checkField("is_active", "فعال", true),
    ],
  };

  const options: ResourceConfig<Row> = {
    title: "گزینه‌ها",
    path: "/catalog/admin/options/",
    queryKey: "catalog-options",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productoption",
    editPermission: "catalog.change_productoption",
    deletePermission: "catalog.delete_productoption",
    columns: [
      { key: "group", header: "گروه", render: (r) => <span className="mono small">{String(r.group ?? "—").slice(0, 8)}…</span> },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      { ...fieldFrom("group", "گروه گزینه", "select", { required: true }), optionsFrom: { path: "/catalog/admin/option-groups/", labelKey: "name", hintKey: "code" } },
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
      checkField("is_active", "فعال", true),
    ],
  };

  const optionValues: ResourceConfig<Row> = {
    title: "مقادیر گزینه‌ها",
    path: "/catalog/admin/option-values/",
    queryKey: "catalog-option-values",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productoptionvalue",
    editPermission: "catalog.change_productoptionvalue",
    deletePermission: "catalog.delete_productoptionvalue",
    columns: [
      { key: "option", header: "گزینه", render: (r) => <span className="mono small">{String(r.option ?? "—").slice(0, 8)}…</span> },
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      { ...fieldFrom("option", "گزینه", "select", { required: true }), optionsFrom: { path: "/catalog/admin/options/", labelKey: "name", hintKey: "code" } },
      fieldFrom("code", "کد", "text", { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
      checkField("is_active", "فعال", true),
      jsonField("incompatible_value_ids", "شناسه مقادیر ناسازگار (JSON آرایه UUID)", { span: 2 }),
    ],
  };

  const variants: ResourceConfig<Row> = {
    title: "واریانت‌ها",
    path: "/catalog/admin/variants/",
    queryKey: "catalog-variants",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productvariant",
    editPermission: "catalog.change_productvariant",
    deletePermission: "catalog.delete_productvariant",
    columns: [
      { key: "product", header: "محصول", render: (r) => <span className="mono small">{String(r.product ?? "—").slice(0, 8)}…</span> },
      { key: "sku", header: "SKU", render: (r) => <span className="mono small">{String(r.sku ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name || "—") },
      { key: "active", header: "فعال", render: (r) => boolCell(r.is_active) },
    ],
    fields: [
      productSelect(),
      fieldFrom("sku", "SKU", "text", { required: true }),
      fieldFrom("name", "نام"),
      checkField("is_active", "فعال", true),
      jsonField("option_value_ids", "شناسه مقادیر گزینه (JSON آرایه UUID)", { span: 2 }),
    ],
  };

  const images: ResourceConfig<Row> = {
    title: "تصاویر محصولات",
    path: "/catalog/admin/images/",
    queryKey: "catalog-images",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productimage",
    editPermission: "catalog.change_productimage",
    deletePermission: "catalog.delete_productimage",
    columns: [
      { key: "product", header: "محصول", render: (r) => <span className="mono small">{String(r.product ?? "—").slice(0, 8)}…</span> },
      { key: "url", header: "نشانی تصویر", render: (r) => <span className="small ltr" style={{ wordBreak: "break-all" }}>{String(r.url ?? "—")}</span> },
      { key: "alt", header: "متن جایگزین", render: (r) => String(r.alt_text || "—") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
    ],
    fields: [
      productSelect(),
      fieldFrom("url", "نشانی تصویر (URL)", "text", { required: true, span: 2 }),
      fieldFrom("alt_text", "متن جایگزین"),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
    ],
  };

  const documents: ResourceConfig<Row> = {
    title: "اسناد محصولات",
    path: "/catalog/admin/documents/",
    queryKey: "catalog-documents",
    withRequestId: false,
    create: true, edit: true, remove: true,
    createPermission: "catalog.add_productdocument",
    editPermission: "catalog.change_productdocument",
    deletePermission: "catalog.delete_productdocument",
    columns: [
      { key: "product", header: "محصول", render: (r) => <span className="mono small">{String(r.product ?? "—").slice(0, 8)}…</span> },
      { key: "title", header: "عنوان", render: (r) => String(r.title ?? "—") },
      { key: "url", header: "نشانی", render: (r) => <span className="small ltr" style={{ wordBreak: "break-all" }}>{String(r.url ?? "—")}</span> },
      { key: "public", header: "عمومی", render: (r) => (r.is_public ? "بله" : "خیر") },
      { key: "sort", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sort_order ?? 0))}</span> },
    ],
    fields: [
      productSelect(),
      fieldFrom("title", "عنوان", "text", { required: true }),
      fieldFrom("url", "نشانی سند (URL)", "text", { required: true, span: 2 }),
      checkField("is_public", "عمومی", false),
      fieldFrom("sort_order", "ترتیب", "number", { integer: true, defaultValue: 0 }),
    ],
  };

  return [
    { id: "products", label: "محصولات", permission: "catalog.view_product", config: products },
    { id: "categories", label: "دسته‌بندی‌ها", permission: "catalog.view_productcategory", config: categories },
    { id: "methods", label: "روش‌های تولید", permission: "catalog.view_productionmethod", config: productionMethods },
    { id: "product-methods", label: "روش‌های محصول", permission: "catalog.view_productproductionmethod", config: productMethods },
    { id: "attributes", label: "ویژگی‌ها", permission: "catalog.view_productattribute", config: attributes },
    { id: "attribute-values", label: "مقادیر ویژگی", permission: "catalog.view_productattributevalue", config: attributeValues },
    { id: "option-groups", label: "گروه‌های گزینه", permission: "catalog.view_productoptiongroup", config: optionGroups },
    { id: "options", label: "گزینه‌ها", permission: "catalog.view_productoption", config: options },
    { id: "option-values", label: "مقادیر گزینه", permission: "catalog.view_productoptionvalue", config: optionValues },
    { id: "variants", label: "واریانت‌ها", permission: "catalog.view_productvariant", config: variants },
    { id: "images", label: "تصاویر", permission: "catalog.view_productimage", config: images },
    { id: "documents", label: "اسناد", permission: "catalog.view_productdocument", config: documents },
  ];
}

export function StaffCatalogPage() {
  const { hasPermission } = useAuth();
  const allTabs = useMemo(buildTabs, []);
  const visibleTabs = allTabs.filter((tab) => hasPermission(tab.permission));
  const [active, setActive] = useState(visibleTabs[0]?.id ?? "");
  const current = visibleTabs.find((tab) => tab.id === active) ?? visibleTabs[0];

  return (
    <div className="stack-lg">
      <PageHead
        title="کاتالوگ محصولات"
        subtitle="مدیریت محصولات، دسته‌بندی‌ها، روش‌های تولید، ویژگی‌ها، گزینه‌ها، واریانت‌ها، تصاویر و اسناد. محصولات هیچ قیمتی ذخیره نمی‌کنند."
      />
      <Alert tone="info">
        هر تغییر در کاتالوگ فقط بر داده‌های عمومی و استعلام‌ها اثر می‌گذارد؛ قیمت‌گذاری همچنان صرفاً از طریق تعاریف
        قیمت‌گذاری و صدور پیش‌فاکتور رسمی انجام می‌شود.
      </Alert>
      <Tabs tabs={visibleTabs.map((tab) => ({ id: tab.id, label: tab.label }))} active={current?.id ?? ""} onChange={setActive} />
      {current ? (
        <ResourceManager config={current.config} />
      ) : (
        <Alert tone="warn">هیچ مجوز مشاهده‌ای برای بخش‌های کاتالوگ ندارید.</Alert>
      )}
    </div>
  );
}
