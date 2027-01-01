import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Boxes, ClipboardList, PackagePlus, Warehouse } from "lucide-react";
import { apiFetch, newKey } from "../../api/client";
import { formatDateTime, formatQty, toFaDigits } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import { Alert, Badge, PageHead, StatusBadge, Tabs } from "../../components/ui";
import { ResourceManager, type FormField, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { checkField, fieldFrom, latinNum, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId =
  | "categories"
  | "warehouses"
  | "locations"
  | "materials"
  | "lots"
  | "balances"
  | "movements"
  | "adjustments"
  | "reservations"
  | "stock-counts"
  | "usages";

type StockModalKind = "receipt" | "transfer" | null;

const materialOptions = { path: "/inventory/admin/materials/", labelKey: "name", hintKey: "code" };
const locationOptions = { path: "/inventory/admin/locations/", labelKey: "name", hintKey: "code" };
const orderOptions = { path: "/orders/admin/", labelKey: "order_number", hintKey: "status" };

const decimalField = (name: string, label: string, extra: Partial<FormField> = {}): FormField =>
  fieldFrom(name, label, "text", { required: true, placeholder: "مثلاً 12.5", ...extra });

function selectWithOptions(name: string, label: string, source: FormField["optionsFrom"], extra: Partial<FormField> = {}): FormField {
  return { ...fieldFrom(name, label, "select", extra), optionsFrom: source };
}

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

export function StaffInventoryPage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const canSetup = hasPermission("inventory.manage_inventory_setup");
  const canMove = hasPermission("inventory.move_stock");

  const [tab, setTab] = useState<TabId>("balances");
  const [stockModal, setStockModal] = useState<StockModalKind>(null);

  const invalidateStock = async () => {
    await queryClient.invalidateQueries({ queryKey: ["resource", "inventory-movements"] });
    await queryClient.invalidateQueries({ queryKey: ["resource", "inventory-balances"] });
    await queryClient.invalidateQueries({ queryKey: ["resource", "inventory-adjustments"] });
    await queryClient.invalidateQueries({ queryKey: ["resource", "inventory-reservations"] });
    await queryClient.invalidateQueries({ queryKey: ["resource", "inventory-stock-counts"] });
  };

  const lotField = (): FormField =>
    fieldFrom("lot", "شناسه لات (اختیاری)", "text", { placeholder: "UUID لات", hint: "برای مواد لات‌دار، شناسه لات را وارد کنید." });

  const configs = useMemo(() => {
    const categories: ResourceConfig<Row> = {
      title: "دسته‌بندی مواد",
      description: "دسته‌بندی مواد مصرفی تولید.",
      path: "/inventory/admin/material-categories/",
      queryKey: "inventory-categories",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن دسته",
      createPermission: "inventory.manage_inventory_setup",
      editPermission: "inventory.manage_inventory_setup",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "description", header: "توضیح", render: (r) => <span className="small">{String(r.description ?? "—") || "—"}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        fieldFrom("code", "کد دسته", "text", { required: true }),
        fieldFrom("name", "نام دسته", "text", { required: true }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام دسته", "text", { required: true }),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      ],
      emptyTitle: "دسته‌ای ثبت نشده است",
    };

    const warehouses: ResourceConfig<Row> = {
      title: "انبارها",
      description: "تعریف انبارهای فیزیکی سازمان.",
      path: "/inventory/admin/warehouses/",
      queryKey: "inventory-warehouses",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن انبار",
      createPermission: "inventory.manage_inventory_setup",
      editPermission: "inventory.manage_inventory_setup",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام انبار", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "address", header: "نشانی", render: (r) => <span className="small">{String(r.address ?? "—") || "—"}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        fieldFrom("code", "کد انبار", "text", { required: true }),
        fieldFrom("name", "نام انبار", "text", { required: true }),
        checkField("is_active", "فعال", true),
        fieldFrom("address", "نشانی", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام انبار", "text", { required: true }),
        checkField("is_active", "فعال", true),
        fieldFrom("address", "نشانی", "textarea", { span: 2 }),
      ],
      emptyTitle: "انباری ثبت نشده است",
    };

    const locations: ResourceConfig<Row> = {
      title: "محل‌های انبار",
      description: "قفسه‌ها و محل‌های نگهداری مواد در هر انبار.",
      path: "/inventory/admin/locations/",
      queryKey: "inventory-locations",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن محل",
      createPermission: "inventory.manage_inventory_setup",
      editPermission: "inventory.manage_inventory_setup",
      columns: [
        { key: "warehouse", header: "انبار", render: (r) => shortCode(r.warehouse_id) },
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام محل", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        selectWithOptions("warehouse", "انبار", { path: "/inventory/admin/warehouses/", labelKey: "name", hintKey: "code" }, { required: true, span: 2 }),
        fieldFrom("code", "کد محل", "text", { required: true }),
        fieldFrom("name", "نام محل", "text", { required: true }),
        checkField("is_active", "فعال", true),
      ],
      editFields: [
        fieldFrom("name", "نام محل", "text", { required: true }),
        checkField("is_active", "فعال", true),
      ],
      emptyTitle: "محلی ثبت نشده است",
    };

    const materials: ResourceConfig<Row> = {
      title: "مواد مصرفی",
      description: "تعریف مواد اولیه، واحد شمارش، حداقل موجودی و لات‌داری.",
      path: "/inventory/admin/materials/",
      queryKey: "inventory-materials",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن ماده",
      createPermission: "inventory.manage_inventory_setup",
      editPermission: "inventory.manage_inventory_setup",
      columns: [
        { key: "category", header: "دسته", render: (r) => shortCode(r.category_id) },
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام ماده", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        { key: "unit", header: "واحد", render: (r) => <span className="mono small">{String(r.unit ?? "—")}</span> },
        {
          key: "min",
          header: "حداقل موجودی",
          render: (r) => <span className="mono small">{formatQty(String(r.minimum_stock_quantity ?? "0"))}</span>,
        },
        { key: "lot", header: "لات‌دار", render: (r) => yesNo(r.is_lot_tracked) },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        selectWithOptions(
          "category",
          "دسته‌بندی",
          { path: "/inventory/admin/material-categories/", labelKey: "name", hintKey: "code" },
          { required: true, span: 2 },
        ),
        fieldFrom("code", "کد ماده", "text", { required: true }),
        fieldFrom("name", "نام ماده", "text", { required: true }),
        fieldFrom("unit", "واحد شمارش", "text", { required: true, placeholder: "مثلاً sheet / kg / m2" }),
        fieldFrom("minimum_stock_quantity", "حداقل موجودی", "text", { placeholder: "مثلاً 100" }),
        checkField("is_lot_tracked", "نیازمند ثبت لات", false),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام ماده", "text", { required: true }),
        fieldFrom("unit", "واحد شمارش", "text", { required: true }),
        fieldFrom("minimum_stock_quantity", "حداقل موجودی", "text"),
        checkField("is_lot_tracked", "نیازمند ثبت لات", false),
        checkField("is_active", "فعال", true),
        fieldFrom("description", "توضیح", "textarea", { span: 2 }),
      ],
      transformCreate: withDecimals(["minimum_stock_quantity"]),
      transformUpdate: withDecimals(["minimum_stock_quantity"]),
      emptyTitle: "ماده‌ای ثبت نشده است",
    };

    const lots: ResourceConfig<Row> = {
      title: "لات‌های مواد",
      description: "ثبت لات‌ها و تاریخ انقضای مواد لات‌دار.",
      path: "/inventory/admin/lots/",
      queryKey: "inventory-lots",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن لات",
      createPermission: "inventory.manage_inventory_setup",
      editPermission: "inventory.manage_inventory_setup",
      columns: [
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "code", header: "کد لات", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "expires", header: "تاریخ انقضا", render: (r) => <span className="small">{String(r.expires_on ?? "—") || "—"}</span> },
        { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        selectWithOptions("material", "ماده", materialOptions, { required: true, span: 2 }),
        fieldFrom("code", "کد لات", "text", { required: true }),
        fieldFrom("expires_on", "تاریخ انقضا (اختیاری)", "date"),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("expires_on", "تاریخ انقضا (اختیاری)", "date"),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      emptyTitle: "لاتی ثبت نشده است",
    };

    const balances: ResourceConfig<Row> = {
      title: "موجودی لحظه‌ای انبار",
      description: "موجودی فیزیکی، رزروشده و قابل‌استفاده هر ماده در هر محل انبار؛ محاسبه‌شده از دفتر حرکات انبار (فقط خواندنی).",
      path: "/inventory/admin/balances/",
      queryKey: "inventory-balances",
      create: false,
      edit: false,
      remove: false,
      searchable: false,
      columns: [
        {
          key: "material",
          header: "ماده",
          render: (r) => (
            <div>
              <div className="strong">{String(r.material_name ?? "—")}</div>
              <div className="mono small muted">{String(r.material_code ?? "")}</div>
            </div>
          ),
        },
        {
          key: "location",
          header: "انبار / محل",
          render: (r) => (
            <span className="mono small">
              {String(r.warehouse_code ?? "—")} / {String(r.location_code ?? "—")}
            </span>
          ),
        },
        { key: "physical", header: "فیزیکی", render: (r) => <span className="mono">{formatQty(String(r.physical_quantity ?? "0"))}</span> },
        { key: "reserved", header: "رزروشده", render: (r) => <span className="mono">{formatQty(String(r.reserved_quantity ?? "0"))}</span> },
        { key: "available", header: "قابل استفاده", render: (r) => <span className="mono strong">{formatQty(String(r.available_quantity ?? "0"))}</span> },
        { key: "minimum", header: "حداقل موجودی", render: (r) => <span className="mono small">{formatQty(String(r.minimum_stock_quantity ?? "0"))}</span> },
        { key: "unit", header: "واحد", render: (r) => <span className="mono small">{String(r.unit ?? "—")}</span> },
        {
          key: "low",
          header: "کمبود موجودی",
          render: (r) => (r.low_stock ? <Badge tone="danger">کمتر از حداقل</Badge> : <Badge tone="success">کافی</Badge>),
        },
        { key: "seq", header: "آخرین ترتیب حرکت", render: (r) => <span className="mono small">{toFaDigits(String(r.last_sequence_number ?? "—"))}</span> },
      ],
      emptyTitle: "موجودی ثبت نشده است",
      emptyDescription: "پس از ثبت نخستین رسید انبار، موجودی اینجا نمایش داده می‌شود.",
    };

    const movements: ResourceConfig<Row> = {
      title: "دفتر حرکات انبار",
      description: "رسیدها، حواله‌ها، انتقال‌ها و اصلاحات ثبت‌شده؛ برای ثبت رسید یا انتقال از دکمه‌های بالا استفاده کنید.",
      path: "/inventory/admin/movements/",
      queryKey: "inventory-movements",
      create: false,
      edit: false,
      remove: false,
      extraToolbar: canMove ? (
        <>
          <button type="button" className="btn btn-sm btn-soft" onClick={() => setStockModal("receipt")}>
            <PackagePlus size={15} />
            رسید انبار
          </button>
          <button type="button" className="btn btn-sm btn-soft" onClick={() => setStockModal("transfer")}>
            <ArrowLeftRight size={15} />
            انتقال بین محل‌ها
          </button>
        </>
      ) : undefined,
      columns: [
        { key: "seq", header: "ترتیب", render: (r) => <span className="mono">{toFaDigits(String(r.sequence_number ?? "—"))}</span> },
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "location", header: "محل", render: (r) => shortCode(r.location_id) },
        { key: "lot", header: "لات", render: (r) => shortCode(r.lot_id) },
        {
          key: "type",
          header: "نوع حرکت",
          render: (r) => <StatusBadge kind="movement_type" value={String(r.movement_type ?? "")} dot={false} />,
        },
        {
          key: "delta",
          header: "تغییر مقدار",
          render: (r) => {
            const value = Number(r.quantity_delta ?? 0);
            return <span className={`mono ${value < 0 ? "text-danger" : ""}`}>{formatQty(String(r.quantity_delta ?? "0"))}</span>;
          },
        },
        { key: "balance", header: "موجودی پس از حرکت", render: (r) => <span className="mono">{formatQty(String(r.balance_after ?? "0"))}</span> },
        { key: "reason", header: "دلیل", render: (r) => <span className="small">{String(r.reason ?? "—") || "—"}</span> },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      emptyTitle: "حرکتی ثبت نشده است",
    };

    const adjustments: ResourceConfig<Row> = {
      title: "اصلاحات موجودی",
      description: "اصلاح افزایشی یا کاهشی موجودی با ثبت دلیل؛ هر اصلاح یک حرکت انبار ایجاد می‌کند.",
      path: "/inventory/admin/adjustments/",
      queryKey: "inventory-adjustments",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت اصلاح موجودی",
      createPermission: "inventory.adjust_stock",
      columns: [
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "location", header: "محل", render: (r) => shortCode(r.location_id) },
        { key: "lot", header: "لات", render: (r) => shortCode(r.lot_id) },
        {
          key: "delta",
          header: "تغییر",
          render: (r) => {
            const value = Number(r.quantity_delta ?? 0);
            return <span className={`mono ${value < 0 ? "text-danger" : ""}`}>{formatQty(String(r.quantity_delta ?? "0"))}</span>;
          },
        },
        { key: "reason", header: "دلیل", render: (r) => <span className="small">{String(r.reason ?? "—")}</span> },
        { key: "movement", header: "حرکت انبار", render: (r) => shortCode(r.stock_movement_id) },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [
        selectWithOptions("material", "ماده", materialOptions, { required: true, span: 2 }),
        selectWithOptions("location", "محل انبار", locationOptions, { required: true, span: 2 }),
        decimalField("quantity_delta", "تغییر مقدار (مثبت یا منفی)", { hint: "مثلاً 5 یا 2.5- برای کاهش" }),
        fieldFrom("reason", "دلیل اصلاح", "text", { required: true }),
        lotField(),
      ],
      transformCreate: withDecimals(["quantity_delta"]),
      emptyTitle: "اصلاحی ثبت نشده است",
    };

    const reservations: ResourceConfig<Row> = {
      title: "رزروهای موجودی",
      description: "رزرو موجودی برای سفارش‌ها و کارهای تولید؛ آزادسازی رزرو بخش باقی‌مانده را آزاد می‌کند.",
      path: "/inventory/admin/reservations/",
      queryKey: "inventory-reservations",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت رزرو",
      createPermission: "inventory.reserve_stock",
      columns: [
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "location", header: "محل", render: (r) => shortCode(r.location_id) },
        { key: "order", header: "سفارش", render: (r) => <Link className="mono small" to={`/console/orders/${String(r.order_id ?? "")}`}>{String(r.order_id ?? "—").slice(0, 8)}…</Link> },
        { key: "qty", header: "مقدار", render: (r) => <span className="mono">{formatQty(String(r.quantity ?? "0"))}</span> },
        { key: "consumed", header: "مصرف‌شده", render: (r) => <span className="mono">{formatQty(String(r.quantity_consumed ?? "0"))}</span> },
        { key: "released", header: "آزادشده", render: (r) => <span className="mono">{formatQty(String(r.quantity_released ?? "0"))}</span> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="reservation" value={String(r.status ?? "")} /> },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [
        selectWithOptions("material", "ماده", materialOptions, { required: true, span: 2 }),
        selectWithOptions("location", "محل انبار", locationOptions, { required: true, span: 2 }),
        selectWithOptions("order", "سفارش", orderOptions, { required: true, span: 2 }),
        decimalField("quantity", "مقدار رزرو"),
        fieldFrom("production_job_id", "شناسه کار تولید (اختیاری)", "text", { placeholder: "UUID کار تولید" }),
        lotField(),
      ],
      transformCreate: withDecimals(["quantity"]),
      rowActions: [
        {
          label: "آزادسازی رزرو",
          permission: "inventory.reserve_stock",
          visible: (row) => row.status === "active" || row.status === "partially_consumed",
          form: {
            title: "آزادسازی رزرو موجودی",
            fields: [fieldFrom("release_reason", "دلیل آزادسازی (اختیاری)", "textarea", { span: 2 })],
            submitLabel: "آزادسازی",
            submit: (row, body) =>
              apiFetch(`/inventory/admin/reservations/${String(row.id)}/release/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "رزرو آزاد شد.",
          run: (row) =>
            apiFetch(`/inventory/admin/reservations/${String(row.id)}/release/`, {
              method: "POST",
              body: { request_id: newKey() },
              idempotency: true,
            }),
        },
      ],
      emptyTitle: "رزروی ثبت نشده است",
    };

    const stockCounts: ResourceConfig<Row> = {
      title: "شمارش موجودی",
      description: "ثبت شمارش فیزیکی و تأیید آن برای اصلاح خودکار موجودی سیستم.",
      path: "/inventory/admin/stock-counts/",
      queryKey: "inventory-stock-counts",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت شمارش",
      createPermission: "inventory.adjust_stock",
      columns: [
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "location", header: "محل", render: (r) => shortCode(r.location_id) },
        { key: "system", header: "موجودی سیستم", render: (r) => <span className="mono">{formatQty(String(r.system_quantity ?? "0"))}</span> },
        { key: "counted", header: "موجودی شمارش‌شده", render: (r) => <span className="mono">{formatQty(String(r.counted_quantity ?? "0"))}</span> },
        {
          key: "diff",
          header: "اختلاف",
          render: (r) => {
            const value = Number(r.difference_quantity ?? 0);
            return <span className={`mono ${value < 0 ? "text-danger" : ""}`}>{formatQty(String(r.difference_quantity ?? "0"))}</span>;
          },
        },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="stock_count" value={String(r.status ?? "")} /> },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      fields: [
        selectWithOptions("material", "ماده", materialOptions, { required: true, span: 2 }),
        selectWithOptions("location", "محل انبار", locationOptions, { required: true, span: 2 }),
        decimalField("counted_quantity", "موجودی شمارش‌شده"),
        lotField(),
        fieldFrom("reason", "توضیح (اختیاری)", "textarea", { span: 2 }),
        fieldFrom("reason", "توضیح (اختیاری)", "textarea", { span: 2 }),
      ].filter((field, index, list) => list.findIndex((item) => item.name === field.name) === index),
      transformCreate: withDecimals(["counted_quantity"]),
      rowActions: [
        {
          label: "تأیید شمارش",
          permission: "inventory.adjust_stock",
          visible: (row) => row.status === "draft",
          form: {
            title: "تأیید شمارش موجودی",
            description: "با تأیید شمارش، اختلاف موجودی به‌صورت خودکار به‌عنوان اصلاح موجودی ثبت می‌شود.",
            fields: [fieldFrom("reason", "دلیل تأیید (اختیاری)", "textarea", { span: 2 })],
            submitLabel: "تأیید شمارش",
            submit: (row, body) =>
              apiFetch(`/inventory/admin/stock-counts/${String(row.id)}/confirm/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "شمارش موجودی تأیید شد.",
          run: (row) =>
            apiFetch(`/inventory/admin/stock-counts/${String(row.id)}/confirm/`, {
              method: "POST",
              body: { request_id: newKey() },
              idempotency: true,
            }),
        },
      ],
      emptyTitle: "شمارشی ثبت نشده است",
    };

    const usages: ResourceConfig<Row> = {
      title: "مصرف مواد ثبت‌شده",
      description: "مصرف‌های ثبت‌شده مواد در تولید (فقط خواندنی).",
      path: "/inventory/admin/usages/",
      queryKey: "inventory-usages",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "material", header: "ماده", render: (r) => shortCode(r.material_id) },
        { key: "location", header: "محل", render: (r) => shortCode(r.location_id) },
        { key: "lot", header: "لات", render: (r) => shortCode(r.lot_id) },
        { key: "qty", header: "مقدار", render: (r) => <span className="mono">{formatQty(String(r.quantity ?? "0"))} {String(r.unit ?? "")}</span> },
        { key: "reference", header: "مرجع", render: (r) => <span className="small">{String(r.reference_type ?? "—")} {shortCode(r.reference_id)}</span> },
        { key: "created", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.created_at as string)}</span> },
      ],
      emptyTitle: "مصرفی ثبت نشده است",
    };

    return { categories, warehouses, locations, materials, lots, balances, movements, adjustments, reservations, stockCounts, usages };
  }, [canMove]);

  const tabs = [
    { id: "balances", label: "موجودی لحظه‌ای", icon: Boxes },
    { id: "materials", label: "مواد", icon: PackagePlus },
    { id: "warehouses", label: "انبارها", icon: Warehouse },
    { id: "locations", label: "محل‌ها", icon: Warehouse },
    { id: "lots", label: "لات‌ها", icon: Boxes },
    { id: "categories", label: "دسته‌بندی", icon: Boxes },
    { id: "movements", label: "حرکات انبار", icon: ArrowLeftRight },
    { id: "adjustments", label: "اصلاحات", icon: ClipboardList },
    { id: "reservations", label: "رزروها", icon: ClipboardList },
    { id: "stock-counts", label: "شمارش موجودی", icon: ClipboardList },
    { id: "usages", label: "مصرف مواد", icon: ClipboardList },
  ];

  const stockModalTitle = stockModal === "receipt" ? "ثبت رسید انبار" : "ثبت انتقال بین محل‌ها";

  return (
    <div className="stack-lg">
      <PageHead
        title="موجودی انبار"
        subtitle="مدیریت مواد، انبارها، محل‌ها و لات‌ها؛ ثبت رسید، انتقال، اصلاح، رزرو و شمارش موجودی."
      />

      {!canSetup ? (
        <Alert tone="info">
          برای ایجاد یا ویرایش مواد، انبارها، محل‌ها، دسته‌ها و لات‌ها به مجوز{" "}
          <span className="mono">inventory.manage_inventory_setup</span> نیاز است. ثبت رسید/انتقال با{" "}
          <span className="mono">inventory.move_stock</span>، اصلاح و تأیید شمارش با{" "}
          <span className="mono">inventory.adjust_stock</span> و رزرو/آزادسازی با{" "}
          <span className="mono">inventory.reserve_stock</span> کنترل می‌شود.
        </Alert>
      ) : null}

      <Tabs tabs={tabs} active={tab} onChange={(id) => setTab(id as TabId)} />

      {tab === "categories" && <ResourceManager config={configs.categories} />}
      {tab === "warehouses" && <ResourceManager config={configs.warehouses} />}
      {tab === "locations" && <ResourceManager config={configs.locations} />}
      {tab === "materials" && <ResourceManager config={configs.materials} />}
      {tab === "lots" && <ResourceManager config={configs.lots} />}
      {tab === "balances" && <ResourceManager config={configs.balances} />}
      {tab === "movements" && <ResourceManager config={configs.movements} />}
      {tab === "adjustments" && <ResourceManager config={configs.adjustments} />}
      {tab === "reservations" && <ResourceManager config={configs.reservations} />}
      {tab === "stock-counts" && <ResourceManager config={configs.stockCounts} />}
      {tab === "usages" && <ResourceManager config={configs.usages} />}

      {stockModal ? (
        <StaffFormModal
          open
          title={stockModalTitle}
          description={
            stockModal === "receipt"
              ? "ورود مواد به انبار؛ مقدار باید عدد مثبت با حداکثر ۳ رقم اعشار باشد."
              : "انتقال مواد بین دو محل انبار؛ محل مبدأ و مقصد باید متفاوت باشند."
          }
          fields={
            stockModal === "receipt"
              ? [
                  selectWithOptions("material", "ماده", materialOptions, { required: true, span: 2 }),
                  selectWithOptions("location", "محل انبار", locationOptions, { required: true, span: 2 }),
                  decimalField("quantity", "مقدار رسید"),
                  fieldFrom("reason", "دلیل رسید", "text", { required: true }),
                  lotField(),
                  fieldFrom("reference_type", "نوع مرجع (اختیاری)", "text", { placeholder: "مثلاً purchase_order" }),
                  fieldFrom("reference_id", "شناسه مرجع (اختیاری)", "text", { placeholder: "UUID مرجع" }),
                ]
              : [
                  selectWithOptions("material", "ماده", materialOptions, { required: true, span: 2 }),
                  selectWithOptions("from_location", "محل مبدأ", locationOptions, { required: true }),
                  selectWithOptions("to_location", "محل مقصد", locationOptions, { required: true }),
                  decimalField("quantity", "مقدار انتقال"),
                  fieldFrom("reason", "دلیل انتقال", "text", { required: true }),
                  lotField(),
                ]
          }
          submitLabel={stockModal === "receipt" ? "ثبت رسید" : "ثبت انتقال"}
          transform={withDecimals(["quantity"])}
          onSubmit={async (body) => {
            const path =
              stockModal === "receipt" ? "/inventory/admin/movements/receipt/" : "/inventory/admin/movements/transfer/";
            await apiFetch(path, { method: "POST", body, idempotency: true });
            toast.success(stockModal === "receipt" ? "رسید انبار ثبت شد." : "انتقال موجودی ثبت شد.");
            await invalidateStock();
          }}
          onClose={() => setStockModal(null)}
        />
      ) : null}

      <div className="small muted">
        برای مشاهده سفارش‌های مرتبط با رزروها می‌توانید از <Link to="/console/orders" className="link">فهرست سفارش‌ها</Link> استفاده کنید.
      </div>
    </div>
  );
}
