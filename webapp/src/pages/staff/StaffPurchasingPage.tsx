import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, ClipboardList, ShoppingCart, Truck, Users } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime, formatQty, toFaDigits, toman } from "../../api/labels";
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
  StatusBadge,
  Tabs,
} from "../../components/ui";
import { ErrorNotice, Section } from "../../components/kit";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, jsonField, latinNum, selectField, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId =
  | "suppliers"
  | "contacts"
  | "products"
  | "inquiries"
  | "purchase-orders"
  | "receipts"
  | "invoices"
  | "payments"
  | "sourcing";

const SUPPLIER_PAYMENT_METHODS = [
  { value: "cash", label: "نقدی" },
  { value: "card_reader", label: "کارت‌خوان" },
  { value: "bank_transfer", label: "انتقال بانکی" },
  { value: "other", label: "سایر" },
];

const supplierOptions = { path: "/purchasing/admin/suppliers/", labelKey: "name", hintKey: "code" };

interface SupplierPerformance {
  supplier_id: string;
  supplier_code: string;
  supplier_name: string;
  purchase_order_count: number;
  goods_receipt_count: number;
  discrepancy_receipt_count: number;
  on_time_eligible_receipt_count: number;
  on_time_receipt_count: number;
  on_time_rate_available: boolean;
  average_quality_rating: string | null;
  quality_rating_count: number;
  total_purchase_line_value_toman: number;
  total_supplier_payments_toman: number;
  availability: Record<string, boolean>;
}

interface SourcingComparison {
  order_id: string;
  production?: { available?: boolean; recorded_total_toman?: number | null; jobs?: Row[] };
  outsourcing?: { available?: boolean; recorded_total_toman?: number | null; records?: Row[] };
  purchasing?: { available?: boolean; recorded_total_toman?: number | null; purchase_orders?: Row[] };
  recommendation?: unknown;
}

const ORDER_UUID_RE = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

function withDecimals(keys: string[]) {
  return (body: Record<string, unknown>, values: Record<string, unknown>) => {
    const next: Record<string, unknown> = { ...body };
    keys.forEach((key) => {
      const raw = values[key];
      if (raw === undefined || raw === null || String(raw).trim() === "") {
        delete next[key];
        return;
      }
      const normalized = latinNum(values, key);
      if (normalized !== undefined) next[key] = normalized;
    });
    return next;
  };
}

export function StaffPurchasingPage() {
  const { hasPermission } = useAuth();
  const canViewInventory = hasPermission("inventory.view_inventory");
  const canViewCatalog = hasPermission("catalog.view_product");
  const canViewFinance = hasPermission("finance.view_finance");
  const [tab, setTab] = useState<TabId>("suppliers");
  const [perfSupplier, setPerfSupplier] = useState<Row | null>(null);
  const [sourcingInput, setSourcingInput] = useState("");
  const [sourcingOrder, setSourcingOrder] = useState("");
  const [sourcingError, setSourcingError] = useState("");

  const perfQuery = useQuery<SupplierPerformance>({
    queryKey: ["supplier-performance", perfSupplier?.id],
    queryFn: () => apiFetch<SupplierPerformance>(`/purchasing/admin/suppliers/${String(perfSupplier?.id)}/performance/`),
    enabled: Boolean(perfSupplier?.id),
  });

  const sourcingQuery = useQuery<SourcingComparison>({
    queryKey: ["sourcing-comparison", sourcingOrder],
    queryFn: () =>
      apiFetch<SourcingComparison>("/purchasing/admin/sourcing-comparison/", { query: { order: sourcingOrder } }),
    enabled: Boolean(sourcingOrder),
    retry: false,
  });

  const materialOptionalField = (): FormField =>
    canViewInventory
      ? {
          ...fieldFrom("material", "ماده (اختیاری)", "select"),
          optionsFrom: { path: "/inventory/admin/materials/", labelKey: "name", hintKey: "code" },
        }
      : fieldFrom("material", "شناسه ماده (UUID اختیاری)", "text");

  const productOptionalField = (): FormField =>
    canViewCatalog
      ? {
          ...fieldFrom("product", "محصول (اختیاری)", "select"),
          optionsFrom: { path: "/catalog/admin/products/", labelKey: "name", hintKey: "sku" },
        }
      : fieldFrom("product", "شناسه محصول (UUID اختیاری)", "text");

  const locationField = (): FormField =>
    canViewInventory
      ? {
          ...fieldFrom("location", "محل انبار (اختیاری)", "select"),
          optionsFrom: { path: "/inventory/admin/locations/", labelKey: "name", hintKey: "code" },
        }
      : fieldFrom("location", "شناسه محل انبار (UUID اختیاری)", "text");

  const cashAccountField = (): FormField =>
    canViewFinance
      ? {
          ...fieldFrom("cash_account", "حساب صندوق / بانک", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/finance/admin/cash-accounts/", labelKey: "name", hintKey: "code" },
        }
      : fieldFrom("cash_account", "شناسه حساب صندوق / بانک (UUID)", "text", {
          required: true,
          span: 2,
          placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
        });

  const configs = useMemo(() => {
    const suppliers: ResourceConfig<Row> = {
      title: "تأمین‌کنندگان",
      description: "مدیریت اطلاعات تأمین‌کنندگان، اطلاعات تماس و وضعیت همکاری.",
      path: "/purchasing/admin/suppliers/",
      queryKey: "purchasing-suppliers",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن تأمین‌کننده",
      createPermission: "purchasing.manage_supplier_setup",
      editPermission: "purchasing.manage_supplier_setup",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "legal_name", header: "نام حقوقی", render: (r) => <span className="small">{String(r.legal_name ?? "—") || "—"}</span> },
        { key: "phone", header: "تلفن", render: (r) => <span className="mono small ltr">{String(r.phone ?? "—") || "—"}</span> },
        { key: "email", header: "ایمیل", render: (r) => <span className="small ltr">{String(r.email ?? "—") || "—"}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        fieldFrom("code", "کد تأمین‌کننده", "text", { required: true }),
        fieldFrom("name", "نام تأمین‌کننده", "text", { required: true }),
        fieldFrom("legal_name", "نام حقوقی", "text"),
        fieldFrom("phone", "تلفن", "text"),
        fieldFrom("email", "ایمیل", "text"),
        fieldFrom("address", "نشانی", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام تأمین‌کننده", "text", { required: true }),
        fieldFrom("legal_name", "نام حقوقی", "text"),
        fieldFrom("phone", "تلفن", "text"),
        fieldFrom("email", "ایمیل", "text"),
        fieldFrom("address", "نشانی", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
        checkField("is_active", "فعال", true),
      ],
      rowActions: [
        {
          label: "عملکرد",
          onSelect: (row) => setPerfSupplier(row),
          run: async () => undefined,
        },
      ],
      emptyTitle: "تأمین‌کننده‌ای ثبت نشده است",
    };

    const contacts: ResourceConfig<Row> = {
      title: "افراد تماس تأمین‌کنندگان",
      description: "ثبت مخاطبان هر تأمین‌کننده و مشخص کردن مخاطب اصلی.",
      path: "/purchasing/admin/supplier-contacts/",
      queryKey: "purchasing-contacts",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن مخاطب",
      createPermission: "purchasing.manage_supplier_setup",
      editPermission: "purchasing.manage_supplier_setup",
      columns: [
        { key: "supplier", header: "تأمین‌کننده", render: (r) => shortCode(r.supplier_id) },
        { key: "name", header: "نام", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "role", header: "سمت", render: (r) => <span className="small">{String(r.role ?? "—") || "—"}</span> },
        { key: "phone", header: "تلفن", render: (r) => <span className="mono small ltr">{String(r.phone ?? "—") || "—"}</span> },
        { key: "email", header: "ایمیل", render: (r) => <span className="small ltr">{String(r.email ?? "—") || "—"}</span> },
        { key: "primary", header: "مخاطب اصلی", render: (r) => yesNo(r.is_primary) },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        {
          ...fieldFrom("supplier", "تأمین‌کننده", "select", { required: true, span: 2 }),
          optionsFrom: supplierOptions,
        },
        fieldFrom("name", "نام مخاطب", "text", { required: true }),
        fieldFrom("role", "سمت", "text"),
        fieldFrom("phone", "تلفن", "text"),
        fieldFrom("email", "ایمیل", "text"),
        checkField("is_primary", "مخاطب اصلی", false),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام مخاطب", "text", { required: true }),
        fieldFrom("role", "سمت", "text"),
        fieldFrom("phone", "تلفن", "text"),
        fieldFrom("email", "ایمیل", "text"),
        checkField("is_primary", "مخاطب اصلی", false),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "مخاطبی ثبت نشده است",
    };

    const products: ResourceConfig<Row> = {
      title: "کالاهای تأمین‌کننده",
      description: "فهرست مواد یا محصولات قابل تأمین از هر تأمین‌کننده همراه قیمت و زمان تحویل.",
      path: "/purchasing/admin/supplier-products/",
      queryKey: "purchasing-products",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن کالا",
      createPermission: "purchasing.manage_supplier_setup",
      editPermission: "purchasing.manage_supplier_setup",
      columns: [
        { key: "supplier", header: "تأمین‌کننده", render: (r) => shortCode(r.supplier_id) },
        { key: "sku", header: "کد تأمین‌کننده", render: (r) => <span className="mono small">{String(r.supplier_sku ?? "—") || "—"}</span> },
        { key: "description", header: "توضیح", render: (r) => String(r.description ?? "—") || "—" },
        { key: "unit", header: "واحد", render: (r) => <span className="mono small">{String(r.unit ?? "—") || "—"}</span> },
        {
          key: "price",
          header: "قیمت واحد",
          render: (r) =>
            r.unit_price_toman !== null && r.unit_price_toman !== undefined ? (
              <span className="mono small">{toman(Number(r.unit_price_toman))}</span>
            ) : (
              "—"
            ),
        },
        {
          key: "lead",
          header: "زمان تحویل (روز)",
          render: (r) => (r.lead_time_days !== null && r.lead_time_days !== undefined ? toFaDigits(String(r.lead_time_days)) : "—"),
        },
        { key: "moq", header: "حداقل سفارش", render: (r) => <span className="mono small">{r.minimum_order_quantity ? formatQty(String(r.minimum_order_quantity)) : "—"}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        {
          ...fieldFrom("supplier", "تأمین‌کننده", "select", { required: true, span: 2 }),
          optionsFrom: supplierOptions,
        },
        materialOptionalField(),
        productOptionalField(),
        fieldFrom("supplier_sku", "کد کالا نزد تأمین‌کننده", "text"),
        fieldFrom("unit", "واحد", "text"),
        fieldFrom("unit_price_toman", "قیمت واحد (تومان)", "number", { integer: true, min: 0 }),
        fieldFrom("lead_time_days", "زمان تحویل (روز)", "number", { integer: true, min: 0 }),
        fieldFrom("minimum_order_quantity", "حداقل مقدار سفارش", "text", { placeholder: "مثلاً 100" }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        materialOptionalField(),
        productOptionalField(),
        fieldFrom("supplier_sku", "کد کالا نزد تأمین‌کننده", "text"),
        fieldFrom("unit", "واحد", "text"),
        fieldFrom("unit_price_toman", "قیمت واحد (تومان)", "number", { integer: true, min: 0 }),
        fieldFrom("lead_time_days", "زمان تحویل (روز)", "number", { integer: true, min: 0 }),
        fieldFrom("minimum_order_quantity", "حداقل مقدار سفارش", "text"),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      transformCreate: withDecimals(["minimum_order_quantity"]),
      transformUpdate: withDecimals(["minimum_order_quantity"]),
      emptyTitle: "کالایی ثبت نشده است",
    };

    const inquiries: ResourceConfig<Row> = {
      title: "استعلام قیمت",
      description: "درخواست قیمت از تأمین‌کنندگان، ثبت پاسخ آن‌ها و بستن استعلام.",
      path: "/purchasing/admin/price-inquiries/",
      queryKey: "purchasing-inquiries",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت استعلام",
      createPermission: "purchasing.manage_priceinquiry",
      columns: [
        { key: "number", header: "شماره استعلام", render: (r) => <span className="mono small">{String(r.inquiry_number ?? "—")}</span> },
        { key: "supplier", header: "تأمین‌کننده", render: (r) => shortCode(r.supplier_id) },
        { key: "description", header: "توضیح", render: (r) => String(r.description ?? "—") },
        { key: "qty", header: "مقدار", render: (r) => <span className="mono">{formatQty(String(r.quantity ?? "0"))} {String(r.unit ?? "")}</span> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="inquiry" value={String(r.status ?? "")} /> },
        {
          key: "quote",
          header: "قیمت اعلامی",
          render: (r) =>
            r.quoted_unit_price_toman !== null && r.quoted_unit_price_toman !== undefined ? (
              <span className="mono small">{toman(Number(r.quoted_unit_price_toman))}</span>
            ) : (
              "—"
            ),
        },
        {
          key: "lead",
          header: "زمان تحویل",
          render: (r) => (r.quoted_lead_time_days !== null && r.quoted_lead_time_days !== undefined ? `${toFaDigits(String(r.quoted_lead_time_days))} روز` : "—"),
        },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("supplier", "تأمین‌کننده", "select", { required: true, span: 2 }),
          optionsFrom: supplierOptions,
        },
        materialOptionalField(),
        productOptionalField(),
        fieldFrom("description", "شرح درخواست", "text", { required: true, span: 2 }),
        fieldFrom("quantity", "مقدار", "text", { required: true, placeholder: "مثلاً 500" }),
        fieldFrom("unit", "واحد", "text", { required: true, placeholder: "مثلاً sheet" }),
      ],
      transformCreate: withDecimals(["quantity"]),
      rowActions: [
        {
          label: "ثبت پاسخ",
          permission: "purchasing.manage_priceinquiry",
          visible: (row) => row.status === "open",
          form: {
            title: "ثبت پاسخ استعلام قیمت",
            fields: [
              fieldFrom("quoted_unit_price_toman", "قیمت واحد اعلامی (تومان)", "number", { required: true, integer: true, min: 0 }),
              fieldFrom("quoted_lead_time_days", "زمان تحویل (روز)", "number", { integer: true, min: 0 }),
              fieldFrom("valid_until", "اعتبار قیمت تا تاریخ", "date"),
              fieldFrom("response_notes", "یادداشت پاسخ", "textarea", { span: 2 }),
            ],
            submitLabel: "ثبت پاسخ",
            submit: (row, body) =>
              apiFetch(`/purchasing/admin/price-inquiries/${String(row.id)}/respond/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "پاسخ استعلام ثبت شد.",
          run: (row) => Promise.resolve(row),
        },
        {
          label: "بستن استعلام",
          permission: "purchasing.manage_priceinquiry",
          visible: (row) => row.status !== "closed",
          form: {
            title: "بستن استعلام قیمت",
            fields: [fieldFrom("close_reason", "دلیل بستن", "textarea", { required: true, span: 2 })],
            submitLabel: "بستن استعلام",
            submit: (row, body) =>
              apiFetch(`/purchasing/admin/price-inquiries/${String(row.id)}/close/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "استعلام بسته شد.",
          run: (row) => Promise.resolve(row),
        },
      ],
      emptyTitle: "استعلامی ثبت نشده است",
    };

    const purchaseOrders: ResourceConfig<Row> = {
      title: "سفارش‌های خرید",
      description: "ایجاد سفارش خرید برای تأمین‌کننده با ردیف‌های کالا/ماده؛ اقلام به‌صورت آرایه JSON وارد می‌شوند.",
      path: "/purchasing/admin/purchase-orders/",
      queryKey: "purchasing-purchase-orders",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ایجاد سفارش خرید",
      createPermission: "purchasing.manage_purchaseorder",
      columns: [
        { key: "number", header: "شماره سفارش", render: (r) => <span className="mono small">{String(r.po_number ?? "—")}</span> },
        { key: "supplier", header: "تأمین‌کننده", render: (r) => shortCode(r.supplier_id) },
        { key: "order", header: "سفارش مشتری", render: (r) => (r.order_id ? <Link className="mono small" to={`/console/orders/${String(r.order_id)}`}>{String(r.order_id).slice(0, 8)}…</Link> : "—") },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="purchase_order" value={String(r.status ?? "")} /> },
        {
          key: "items",
          header: "اقلام",
          render: (r) => {
            const items = Array.isArray(r.items) ? (r.items as Row[]) : [];
            return <Badge tone="neutral">{toFaDigits(items.length)} ردیف</Badge>;
          },
        },
        {
          key: "total",
          header: "جمع کل",
          render: (r) => {
            const items = Array.isArray(r.items) ? (r.items as Row[]) : [];
            const total = items.reduce((sum, item) => sum + Number(item.line_total_toman ?? 0), 0);
            return <span className="mono small">{toman(total)}</span>;
          },
        },
        { key: "expected", header: "تحویل مورد انتظار", render: (r) => <span className="small muted">{formatDateTime(r.expected_delivery_date as string)}</span> },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("supplier", "تأمین‌کننده", "select", { required: true, span: 2 }),
          optionsFrom: supplierOptions,
        },
        {
          ...fieldFrom("order", "سفارش مشتری (اختیاری)", "select"),
          optionsFrom: { path: "/orders/admin/", labelKey: "order_number", hintKey: "status" },
        },
        fieldFrom("expected_delivery_date", "تاریخ تحویل مورد انتظار (اختیاری)", "date"),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
        jsonField("items", "ردیف‌های سفارش (JSON)", {
          required: true,
          span: 2,
          hint: 'آرایه‌ای از ردیف‌ها؛ نمونه: [{"description":"کاغذ گلاسه ۱۳۵ گرم","quantity":"500","unit":"sheet","unit_price_toman":25000,"material":null,"supplier_product":null}] — quantity به‌صورت رشته عددی و unit_price_toman به تومان است.',
        }),
      ],
      rowActions: [
        {
          label: "لغو سفارش",
          tone: "danger",
          permission: "purchasing.manage_purchaseorder",
          visible: (row) => row.status === "ordered" || row.status === "partially_received",
          form: {
            title: "لغو سفارش خرید",
            fields: [fieldFrom("reason", "دلیل لغو", "textarea", { required: true, span: 2 })],
            submitLabel: "ثبت لغو",
            submit: (row, body) =>
              apiFetch(`/purchasing/admin/purchase-orders/${String(row.id)}/cancel/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "سفارش خرید لغو شد.",
          run: (row) => Promise.resolve(row),
        },
      ],
      emptyTitle: "سفارش خریدی ثبت نشده است",
    };

    const receipts: ResourceConfig<Row> = {
      title: "رسیدهای کالا",
      description: "ثبت تحویل کالاهای سفارش خرید؛ مقدار پذیرفته‌شده مبنای به‌روزرسانی موجودی انبار است.",
      path: "/purchasing/admin/goods-receipts/",
      queryKey: "purchasing-receipts",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت رسید کالا",
      createPermission: "purchasing.receive_goods",
      columns: [
        { key: "number", header: "شماره رسید", render: (r) => <span className="mono small">{String(r.receipt_number ?? "—")}</span> },
        { key: "po", header: "سفارش خرید", render: (r) => shortCode(r.purchase_order_id) },
        { key: "item", header: "ردیف", render: (r) => shortCode(r.item_id) },
        { key: "received", header: "دریافت‌شده", render: (r) => <span className="mono">{formatQty(String(r.received_quantity ?? "0"))}</span> },
        { key: "accepted", header: "پذیرفته‌شده", render: (r) => <span className="mono strong">{formatQty(String(r.accepted_quantity ?? "0"))}</span> },
        {
          key: "discrepancy",
          header: "مغایرت",
          render: (r) => (r.discrepancy_reason ? <Badge tone="warn">{String(r.discrepancy_reason)}</Badge> : <Badge tone="success">بدون مغایرت</Badge>),
        },
        {
          key: "quality",
          header: "کیفیت",
          render: (r) => (r.quality_rating !== null && r.quality_rating !== undefined ? `${toFaDigits(String(r.quality_rating))} از ۵` : "—"),
        },
        { key: "received_at", header: "زمان رسید", render: (r) => <span className="small muted">{formatDateTime(r.received_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("purchase_order", "سفارش خرید", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/purchasing/admin/purchase-orders/", labelKey: "po_number" },
        },
        fieldFrom("item", "شناسه ردیف سفارش خرید (UUID)", "text", {
          required: true,
          span: 2,
          placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
          hint: "شناسه ردیف (item) از جزئیات سفارش خرید؛ در فهرست سفارش‌های خرید قابل مشاهده است.",
        }),
        fieldFrom("received_quantity", "مقدار دریافت‌شده", "text", { required: true, placeholder: "مثلاً 500" }),
        fieldFrom("accepted_quantity", "مقدار پذیرفته‌شده", "text", { required: true, placeholder: "مثلاً 480" }),
        locationField(),
        fieldFrom("lot", "شناسه لات (UUID اختیاری)", "text"),
        fieldFrom("quality_rating", "امتیاز کیفیت (۰ تا ۵، اختیاری)", "number", { integer: true, min: 0, max: 5 }),
        fieldFrom("discrepancy_reason", "دلیل مغایرت (اختیاری)", "textarea", { span: 2 }),
        fieldFrom("quality_notes", "یادداشت کیفیت (اختیاری)", "textarea", { span: 2 }),
        fieldFrom("notes", "یادداشت (اختیاری)", "textarea", { span: 2 }),
      ],
      transformCreate: withDecimals(["received_quantity", "accepted_quantity"]),
      emptyTitle: "رسید کالایی ثبت نشده است",
    };

    const invoices: ResourceConfig<Row> = {
      title: "فاکتورهای تأمین‌کننده",
      description: "ثبت فاکتور خرید و پیگیری مبلغ و مهلت پرداخت.",
      path: "/purchasing/admin/supplier-invoices/",
      queryKey: "purchasing-invoices",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت فاکتور",
      createPermission: "purchasing.manage_supplierinvoice",
      columns: [
        { key: "number", header: "شماره فاکتور", render: (r) => <span className="mono small">{String(r.supplier_invoice_number ?? "—")}</span> },
        { key: "supplier", header: "تأمین‌کننده", render: (r) => shortCode(r.supplier_id) },
        { key: "po", header: "سفارش خرید", render: (r) => shortCode(r.purchase_order_id) },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "issue", header: "تاریخ صدور", render: (r) => <span className="small">{String(r.issue_date ?? "—")}</span> },
        { key: "due", header: "مهلت پرداخت", render: (r) => <span className="small">{String(r.due_date ?? "—") || "—"}</span> },
        { key: "recorded", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.recorded_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("supplier", "تأمین‌کننده", "select", { required: true, span: 2 }),
          optionsFrom: supplierOptions,
        },
        {
          ...fieldFrom("purchase_order", "سفارش خرید", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/purchasing/admin/purchase-orders/", labelKey: "po_number" },
        },
        fieldFrom("supplier_invoice_number", "شماره فاکتور تأمین‌کننده", "text", { required: true }),
        fieldFrom("amount_toman", "مبلغ فاکتور (تومان)", "number", { required: true, integer: true, min: 0 }),
        fieldFrom("issue_date", "تاریخ صدور", "date", { required: true }),
        fieldFrom("due_date", "مهلت پرداخت (اختیاری)", "date"),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "فاکتوری ثبت نشده است",
    };

    const payments: ResourceConfig<Row> = {
      title: "پرداخت‌های به تأمین‌کنندگان",
      description: "ثبت پرداخت نقدی/بانکی/کارت‌خوان به تأمین‌کنندگان از حساب صندوق یا بانک.",
      path: "/purchasing/admin/supplier-payments/",
      queryKey: "purchasing-payments",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت پرداخت",
      createPermission: "purchasing.record_supplierpayment",
      columns: [
        { key: "number", header: "شماره پرداخت", render: (r) => <span className="mono small">{String(r.payment_number ?? "—")}</span> },
        { key: "supplier", header: "تأمین‌کننده", render: (r) => shortCode(r.supplier_id) },
        { key: "invoice", header: "فاکتور", render: (r) => shortCode(r.supplier_invoice_id) },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "method", header: "روش پرداخت", render: (r) => <StatusBadge kind="supplier_payment_method" value={String(r.method ?? "")} dot={false} /> },
        { key: "account", header: "حساب", render: (r) => shortCode(r.cash_account_id) },
        { key: "reference", header: "پیگیری / مرجع", render: (r) => <span className="mono small ltr">{String(r.reference_text ?? "—") || "—"}</span> },
        { key: "paid", header: "زمان پرداخت", render: (r) => <span className="small muted">{formatDateTime(r.paid_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("supplier_invoice", "فاکتور تأمین‌کننده", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/purchasing/admin/supplier-invoices/", labelKey: "supplier_invoice_number" },
        },
        fieldFrom("amount_toman", "مبلغ پرداخت (تومان)", "number", { required: true, integer: true, min: 0 }),
        selectField("method", "روش پرداخت", SUPPLIER_PAYMENT_METHODS, { required: true }),
        cashAccountField(),
        fieldFrom("reference_text", "شماره پیگیری / مرجع", "text"),
        fieldFrom("paid_at", "زمان پرداخت (اختیاری)", "datetime"),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "پرداختی ثبت نشده است",
    };

    return { suppliers, contacts, products, inquiries, purchaseOrders, receipts, invoices, payments };
  }, [canViewCatalog, canViewFinance, canViewInventory]);

  const tabs = [
    { id: "suppliers", label: "تأمین‌کنندگان", icon: Users },
    { id: "contacts", label: "مخاطبان", icon: Users },
    { id: "products", label: "کالاهای تأمین‌کننده", icon: ShoppingCart },
    { id: "inquiries", label: "استعلام قیمت", icon: ClipboardList },
    { id: "purchase-orders", label: "سفارش‌های خرید", icon: ShoppingCart },
    { id: "receipts", label: "رسید کالا", icon: Truck },
    { id: "invoices", label: "فاکتورها", icon: ClipboardList },
    { id: "payments", label: "پرداخت‌ها", icon: ClipboardList },
    { id: "sourcing", label: "مقایسه تأمین", icon: BarChart3 },
  ];

  const submitSourcing = () => {
    const next = sourcingInput.trim();
    if (!next) {
      setSourcingError("شناسه سفارش را وارد کنید.");
      return;
    }
    if (!ORDER_UUID_RE.test(next)) {
      setSourcingError("شناسه سفارش باید UUID معتبر باشد.");
      return;
    }
    setSourcingError("");
    setSourcingOrder(next);
  };

  return (
    <div className="stack-lg">
      <PageHead
        title="خرید و تأمین‌کنندگان"
        subtitle="مدیریت تأمین‌کنندگان، کالاها، استعلام قیمت، سفارش خرید، رسید کالا، فاکتور و پرداخت‌ها."
      />

      <Alert tone="info">
        تمام عملیات این بخش ثبت داخلی هستند؛ هیچ سفارش، استعلام یا پرداختی به‌صورت خودکار به تأمین‌کننده ارسال نمی‌شود و تأیید
        نهایی بر عهده کارشناس است.
      </Alert>

      <Tabs tabs={tabs} active={tab} onChange={(id) => setTab(id as TabId)} />

      {tab === "suppliers" && <ResourceManager config={configs.suppliers} />}
      {tab === "contacts" && <ResourceManager config={configs.contacts} />}
      {tab === "products" && <ResourceManager config={configs.products} />}
      {tab === "inquiries" && <ResourceManager config={configs.inquiries} />}
      {tab === "purchase-orders" && <ResourceManager config={configs.purchaseOrders} />}
      {tab === "receipts" && <ResourceManager config={configs.receipts} />}
      {tab === "invoices" && <ResourceManager config={configs.invoices} />}
      {tab === "payments" && <ResourceManager config={configs.payments} />}
      {tab === "sourcing" && (
        <Section
          title="مقایسه منابع تأمین سفارش"
          subtitle="مقایسه هزینه‌های ثبت‌شده تولید داخلی، برون‌سپاری و خرید برای یک سفارش (فقط خواندنی)."
        >
          <div className="filter-bar" style={{ marginBottom: 0 }}>
            <div className="field grow">
              <label className="field-label" htmlFor="sourcing-order">
                شناسه سفارش (UUID)
              </label>
              <input
                id="sourcing-order"
                className={`input mono ltr ${sourcingError ? "has-error" : ""}`.trim()}
                value={sourcingInput}
                onChange={(event) => {
                  setSourcingInput(event.target.value);
                  if (sourcingError) setSourcingError("");
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter") submitSourcing();
                }}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
              />
              {sourcingError ? <span className="field-error">{sourcingError}</span> : null}
            </div>
            <div className="field" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-primary" onClick={submitSourcing}>
                نمایش مقایسه
              </button>
            </div>
          </div>

          {sourcingOrder ? (
            <div style={{ marginTop: 16 }}>
              {sourcingQuery.isLoading ? (
                <LoadingBlock />
              ) : sourcingQuery.isError ? (
                <ErrorBlock error={sourcingQuery.error} onRetry={() => void sourcingQuery.refetch()} />
              ) : sourcingQuery.data ? (
                <div className="stack">
                  {!sourcingQuery.data.production?.available ||
                  !sourcingQuery.data.outsourcing?.available ||
                  !sourcingQuery.data.purchasing?.available ? (
                    <Alert tone="warn">
                      بخشی از داده‌های مقایسه در دسترس نیست؛ اعداد نمایش‌داده‌شده تنها شامل داده‌های ثبت‌شده موجود است.
                    </Alert>
                  ) : null}
                  <div className="stat-grid">
                    <div className="stat-card">
                      <span className="stat-label">هزینه ثبت‌شده تولید داخلی</span>
                      <strong className="stat-value mono">{toman(sourcingQuery.data.production?.recorded_total_toman ?? 0)}</strong>
                    </div>
                    <div className="stat-card">
                      <span className="stat-label">هزینه ثبت‌شده برون‌سپاری</span>
                      <strong className="stat-value mono">{toman(sourcingQuery.data.outsourcing?.recorded_total_toman ?? 0)}</strong>
                    </div>
                    <div className="stat-card">
                      <span className="stat-label">هزینه ثبت‌شده خرید</span>
                      <strong className="stat-value mono">{toman(sourcingQuery.data.purchasing?.recorded_total_toman ?? 0)}</strong>
                    </div>
                  </div>
                  <div>
                    <div className="pd-section-title">پیشنهاد سرور</div>
                    <Alert tone="info">
                      <JsonDetails value={sourcingQuery.data.recommendation ?? "—"} summary="نمایش جزئیات پیشنهاد" />
                    </Alert>
                  </div>
                  <KeyValue
                    columns={1}
                    items={[
                      {
                        label: "سفارش",
                        value: (
                          <Link to={`/console/orders/${sourcingQuery.data.order_id}`} className="mono small">
                            {sourcingQuery.data.order_id}
                          </Link>
                        ),
                      },
                    ]}
                  />
                  {(sourcingQuery.data.purchasing?.purchase_orders ?? []).length > 0 ? (
                    <div className="table-wrap">
                      <table className="table">
                        <thead>
                          <tr>
                            <th>شماره سفارش خرید</th>
                            <th>وضعیت</th>
                            <th>جمع ردیف‌ها</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(sourcingQuery.data.purchasing?.purchase_orders ?? []).map((po) => (
                            <tr key={String(po.purchase_order_id)}>
                              <td className="mono small">{String(po.po_number ?? "—")}</td>
                              <td>
                                <StatusBadge kind="purchase_order" value={String(po.status ?? "")} />
                              </td>
                              <td className="mono small">{toman(Number(po.line_total_toman ?? 0))}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : null}
                  <JsonDetails value={sourcingQuery.data} summary="نمایش پاسخ کامل مقایسه" />
                </div>
              ) : null}
            </div>
          ) : (
            <div className="small muted" style={{ marginTop: 12 }}>
              برای مشاهده مقایسه، شناسه سفارش را وارد کنید.
            </div>
          )}
        </Section>
      )}

      <Modal
        open={Boolean(perfSupplier)}
        title={`عملکرد تأمین‌کننده${perfSupplier ? ` — ${String(perfSupplier.name ?? "")}` : ""}`}
        onClose={() => setPerfSupplier(null)}
        size="lg"
        footer={
          <button type="button" className="btn btn-ghost" onClick={() => setPerfSupplier(null)}>
            بستن
          </button>
        }
      >
        {perfQuery.isLoading ? (
          <LoadingBlock />
        ) : perfQuery.isError ? (
          <ErrorNotice error={perfQuery.error} />
        ) : perfQuery.data ? (
          <div className="stack">
            <div className="stat-grid">
              <div className="stat-card">
                <span className="stat-label">سفارش‌های خرید</span>
                <strong className="stat-value mono">{toFaDigits(perfQuery.data.purchase_order_count)}</strong>
              </div>
              <div className="stat-card">
                <span className="stat-label">رسیدهای کالا</span>
                <strong className="stat-value mono">{toFaDigits(perfQuery.data.goods_receipt_count)}</strong>
              </div>
              <div className="stat-card">
                <span className="stat-label">رسیدهای دارای مغایرت</span>
                <strong className="stat-value mono">{toFaDigits(perfQuery.data.discrepancy_receipt_count)}</strong>
              </div>
              <div className="stat-card">
                <span className="stat-label">تحویل به‌موقع</span>
                <strong className="stat-value mono">
                  {perfQuery.data.on_time_rate_available
                    ? `${toFaDigits(perfQuery.data.on_time_receipt_count)} از ${toFaDigits(perfQuery.data.on_time_eligible_receipt_count)}`
                    : "داده کافی نیست"}
                </strong>
              </div>
              <div className="stat-card">
                <span className="stat-label">میانگین امتیاز کیفیت</span>
                <strong className="stat-value mono">
                  {perfQuery.data.average_quality_rating ? formatQty(perfQuery.data.average_quality_rating) : "—"}
                </strong>
              </div>
              <div className="stat-card">
                <span className="stat-label">ارزش کل سفارش‌های خرید</span>
                <strong className="stat-value mono">{toman(perfQuery.data.total_purchase_line_value_toman)}</strong>
              </div>
              <div className="stat-card">
                <span className="stat-label">مجموع پرداخت‌ها</span>
                <strong className="stat-value mono">{toman(perfQuery.data.total_supplier_payments_toman)}</strong>
              </div>
            </div>
            <JsonDetails value={perfQuery.data} summary="نمایش پاسخ کامل عملکرد" />
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
