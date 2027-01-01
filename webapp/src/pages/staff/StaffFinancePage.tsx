import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Banknote, CreditCard, ReceiptText, Wallet } from "lucide-react";
import { apiFetch } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, toFaDigits, toman } from "../../api/labels";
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
import { DataTable, ErrorNotice, type Column } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { useToast } from "../../components/toast";
import { StaffFormModal } from "./StaffFormModal";
import { checkField, fieldFrom, selectField, shortCode, yesNo } from "./shared";

type Row = Record<string, unknown>;
type TabId =
  | "cash-accounts"
  | "transactions"
  | "expenses"
  | "payments"
  | "refunds"
  | "invoices"
  | "receivables"
  | "payables"
  | "credit-ledger";

const CASH_ACCOUNT_TYPE_OPTIONS = [
  { value: "cash", label: "صندوق نقدی" },
  { value: "card_reader", label: "کارت‌خوان" },
  { value: "bank", label: "حساب بانکی" },
  { value: "online_gateway", label: "درگاه آنلاین (غیرفعال در این نسخه)" },
];

const MANUAL_PAYMENT_METHOD_OPTIONS = [
  { value: "cash", label: "نقدی" },
  { value: "card_reader", label: "کارت‌خوان" },
  { value: "bank_transfer", label: "انتقال بانکی" },
];

const REFUND_METHOD_OPTIONS = MANUAL_PAYMENT_METHOD_OPTIONS;

const CREDIT_DIRECTION_OPTIONS = [
  { value: "credit", label: "افزایش اعتبار (credit)" },
  { value: "debit", label: "کاهش اعتبار (debit)" },
];

const cashAccountOptions = { path: "/finance/admin/cash-accounts/", labelKey: "name", hintKey: "code" };
const customerOptions = {
  path: "/customers/",
  labelKeys: ["user.first_name", "user.last_name", "user.username"],
};
const orderOptions = { path: "/orders/admin/", labelKey: "order_number", hintKey: "status" };

function customerLabel(customerId: unknown): string {
  if (!customerId) return "—";
  const text = String(customerId);
  return text.length > 12 ? `${text.slice(0, 8)}…` : text;
}

interface CashAccountBalance {
  cash_account_id: string;
  code: string;
  currency: string;
  total_in_toman: number;
  total_out_toman: number;
  balance_toman: number;
  transaction_count: number;
}

export function StaffFinancePage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();

  const canAllocate = hasPermission("finance.allocate_payment");
  const canReconcile = hasPermission("finance.reconcile_payment");

  const [tab, setTab] = useState<TabId>("cash-accounts");
  const [balanceAccount, setBalanceAccount] = useState<Row | null>(null);
  const [invoiceRow, setInvoiceRow] = useState<Row | null>(null);
  const [allocPayment, setAllocPayment] = useState<Row | null>(null);
  const [allocFormOpen, setAllocFormOpen] = useState(false);
  const [allocPage, setAllocPage] = useState(1);

  const balanceQuery = useQuery<CashAccountBalance>({
    queryKey: ["cash-account-balance", balanceAccount?.id],
    queryFn: () => apiFetch<CashAccountBalance>(`/finance/admin/cash-accounts/${String(balanceAccount?.id)}/balance/`),
    enabled: Boolean(balanceAccount?.id),
  });

  const invoiceQuery = useQuery<Row>({
    queryKey: ["finance-invoice-detail", invoiceRow?.id],
    queryFn: () => apiFetch<Row>(`/finance/admin/invoices/${String(invoiceRow?.id)}/`),
    enabled: Boolean(invoiceRow?.id),
  });

  const allocationsQuery = usePaginated<Row>(
    ["payment-allocations", allocPayment?.id],
    `/finance/admin/payments/${String(allocPayment?.id ?? "")}/allocations/`,
    { page: allocPage },
    { enabled: Boolean(allocPayment?.id) },
  );

  const configs = useMemo(() => {
    const cashAccounts: ResourceConfig<Row> = {
      title: "حساب‌های صندوق و بانک",
      description: "تعریف حساب‌های نقدی، کارت‌خوان و بانکی برای ثبت دریافت‌ها و پرداخت‌ها.",
      path: "/finance/admin/cash-accounts/",
      queryKey: "finance-cash-accounts",
      create: true,
      edit: true,
      remove: false,
      createLabel: "افزودن حساب",
      createPermission: "finance.manage_cashaccount",
      editPermission: "finance.manage_cashaccount",
      columns: [
        { key: "code", header: "کد", render: (r) => <span className="mono small">{String(r.code ?? "—")}</span> },
        { key: "name", header: "نام حساب", render: (r) => <span className="strong">{String(r.name ?? "—")}</span> },
        {
          key: "type",
          header: "نوع حساب",
          render: (r) => <StatusBadge kind="cash_account_type" value={String(r.account_type ?? "")} dot={false} />,
        },
        { key: "currency", header: "ارز", render: (r) => <span className="mono small">{String(r.currency ?? "IRT")}</span> },
        {
          key: "gateway",
          header: "وضعیت درگاه",
          render: (r) =>
            r.account_type === "online_gateway" ? <Badge tone="warn">درگاه آنلاین غیرفعال</Badge> : <Badge tone="success">ثبت دستی</Badge>,
        },
        { key: "active", header: "فعال", render: (r) => yesNo(r.is_active) },
      ],
      fields: [
        fieldFrom("code", "کد حساب", "text", { required: true }),
        fieldFrom("name", "نام حساب", "text", { required: true }),
        selectField("account_type", "نوع حساب", CASH_ACCOUNT_TYPE_OPTIONS, {
          required: true,
          hint: "درگاه پرداخت آنلاین در این نسخه غیرفعال است و تراکنش آنلاین واقعی انجام نمی‌شود.",
        }),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      editFields: [
        fieldFrom("name", "نام حساب", "text", { required: true }),
        selectField("account_type", "نوع حساب", CASH_ACCOUNT_TYPE_OPTIONS, { required: true }),
        checkField("is_active", "فعال", true),
        fieldFrom("notes", "یادداشت", "textarea", { span: 2 }),
      ],
      rowActions: [
        {
          label: "موجودی",
          onSelect: (row) => setBalanceAccount(row),
          run: async () => undefined,
        },
      ],
      emptyTitle: "حسابی ثبت نشده است",
    };

    const transactions: ResourceConfig<Row> = {
      title: "تراکنش‌های مالی",
      description: "دفتر کل تراکنش‌های نقدی و بانکی؛ فقط خواندنی و غیرقابل تغییر.",
      path: "/finance/admin/financial-transactions/",
      queryKey: "finance-transactions",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "number", header: "شماره تراکنش", render: (r) => <span className="mono small">{String(r.txn_number ?? "—")}</span> },
        { key: "occurred", header: "زمان", render: (r) => <span className="small muted">{formatDateTime(r.occurred_at as string)}</span> },
        {
          key: "direction",
          header: "جهت",
          render: (r) => <StatusBadge kind="transaction_direction" value={String(r.direction ?? "")} dot={false} />,
        },
        {
          key: "category",
          header: "دسته",
          render: (r) => <StatusBadge kind="transaction_category" value={String(r.category ?? "")} dot={false} />,
        },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono strong">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "account", header: "حساب", render: (r) => shortCode(r.cash_account_id) },
        { key: "description", header: "توضیح", render: (r) => <span className="small">{String(r.description ?? "—") || "—"}</span> },
        { key: "reference", header: "مرجع", render: (r) => <span className="small">{String(r.reference_type ?? "—")} {shortCode(r.reference_id)}</span> },
      ],
      emptyTitle: "تراکنشی ثبت نشده است",
    };

    const expenses: ResourceConfig<Row> = {
      title: "هزینه‌ها",
      description: "ثبت هزینه‌های عملیاتی از حساب صندوق یا بانک.",
      path: "/finance/admin/expenses/",
      queryKey: "finance-expenses",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت هزینه",
      createPermission: "finance.record_expense",
      columns: [
        { key: "number", header: "شماره هزینه", render: (r) => <span className="mono small">{String(r.expense_number ?? "—")}</span> },
        { key: "account", header: "حساب", render: (r) => shortCode(r.cash_account_id) },
        { key: "category", header: "دسته", render: (r) => <Badge tone="neutral">{String(r.category ?? "—")}</Badge> },
        { key: "description", header: "توضیح", render: (r) => String(r.description ?? "—") },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono strong">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "incurred", header: "زمان هزینه", render: (r) => <span className="small muted">{formatDateTime(r.incurred_at as string)}</span> },
        { key: "reference", header: "مرجع", render: (r) => <span className="small">{String(r.reference_text ?? "—") || "—"}</span> },
      ],
      fields: [
        {
          ...fieldFrom("cash_account", "حساب صندوق / بانک", "select", { required: true, span: 2 }),
          optionsFrom: cashAccountOptions,
        },
        fieldFrom("category", "دسته هزینه", "text", { required: true, placeholder: "مثلاً rent / utilities" }),
        fieldFrom("amount_toman", "مبلغ (تومان)", "number", { required: true, integer: true, min: 0 }),
        fieldFrom("incurred_at", "زمان هزینه (اختیاری)", "datetime"),
        fieldFrom("reference_text", "مرجع / شماره سند (اختیاری)", "text"),
        fieldFrom("description", "توضیح", "textarea", { required: true, span: 2 }),
      ],
      emptyTitle: "هزینه‌ای ثبت نشده است",
    };

    const payments: ResourceConfig<Row> = {
      title: "پرداخت‌های مشتریان",
      description: "ثبت دستی پرداخت‌های مشتریان؛ درگاه آنلاین در این نسخه غیرفعال است و فقط روش‌های دستی ثبت می‌شوند.",
      path: "/finance/admin/payments/",
      queryKey: "finance-payments",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت پرداخت",
      createPermission: "finance.record_payment",
      columns: [
        { key: "number", header: "شماره پرداخت", render: (r) => <span className="mono small">{String(r.payment_number ?? "—")}</span> },
        { key: "customer", header: "مشتری", render: (r) => <span className="mono small">{customerLabel(r.customer_id)}</span> },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono strong">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "method", header: "روش", render: (r) => <StatusBadge kind="payment_method" value={String(r.method ?? "")} dot={false} /> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="payment" value={String(r.status ?? "")} /> },
        { key: "account", header: "حساب", render: (r) => shortCode(r.cash_account_id) },
        { key: "reference", header: "مرجع", render: (r) => <span className="mono small">{String(r.reference_text ?? "—") || "—"}</span> },
        { key: "paid", header: "زمان پرداخت", render: (r) => <span className="small muted">{formatDateTime(r.paid_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("customer", "مشتری", "select", { required: true, span: 2 }),
          optionsFrom: customerOptions,
        },
        fieldFrom("amount_toman", "مبلغ (تومان)", "number", { required: true, integer: true, min: 0 }),
        selectField("method", "روش پرداخت", MANUAL_PAYMENT_METHOD_OPTIONS, {
          required: true,
          hint: "پرداخت آنلاین (درگاه) در این نسخه غیرفعال است؛ فقط روش‌های دستی قابل ثبت هستند.",
        }),
        {
          ...fieldFrom("cash_account", "حساب صندوق / بانک", "select", { required: true, span: 2 }),
          optionsFrom: cashAccountOptions,
        },
        fieldFrom("reference_text", "شماره پیگیری / مرجع", "text"),
        fieldFrom("paid_at", "زمان پرداخت (اختیاری)", "datetime"),
      ],
      rowActions: [
        {
          label: "تخصیص‌ها",
          onSelect: (row) => {
            setAllocPage(1);
            setAllocPayment(row);
          },
          run: async () => undefined,
        },
        {
          label: "تطبیق",
          permission: "finance.reconcile_payment",
          form: {
            title: "تطبیق پرداخت",
            fields: [fieldFrom("reconciliation_note", "یادداشت تطبیق (اختیاری)", "textarea", { span: 2 })],
            submitLabel: "ثبت تطبیق",
            submit: (row, body) =>
              apiFetch(`/finance/admin/payments/${String(row.id)}/reconcile/`, {
                method: "POST",
                body,
                idempotency: true,
              }),
          },
          successMessage: "پرداخت تطبیق شد.",
          run: (row) => Promise.resolve(row),
        },
      ],
      emptyTitle: "پرداختی ثبت نشده است",
    };

    const refunds: ResourceConfig<Row> = {
      title: "بازپرداخت‌ها",
      description: "ثبت بازپرداخت وجه به مشتری از روش‌های دستی؛ وضعیت بازپرداخت ثبت‌شده (recorded) است.",
      path: "/finance/admin/refunds/",
      queryKey: "finance-refunds",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت بازپرداخت",
      createPermission: "finance.record_refund",
      columns: [
        { key: "number", header: "شماره بازپرداخت", render: (r) => <span className="mono small">{String(r.refund_number ?? "—")}</span> },
        { key: "payment", header: "پرداخت", render: (r) => shortCode(r.payment_id) },
        { key: "customer", header: "مشتری", render: (r) => <span className="mono small">{customerLabel(r.customer_id)}</span> },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono strong">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "method", header: "روش", render: (r) => <StatusBadge kind="payment_method" value={String(r.method ?? "")} dot={false} /> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="refund" value={String(r.status ?? "")} /> },
        { key: "reason", header: "دلیل", render: (r) => <span className="small">{String(r.reason ?? "—")}</span> },
        { key: "refunded", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.refunded_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("payment", "پرداخت مبنا", "select", { required: true, span: 2 }),
          optionsFrom: { path: "/finance/admin/payments/", labelKey: "payment_number" },
        },
        fieldFrom("amount_toman", "مبلغ بازپرداخت (تومان)", "number", { required: true, integer: true, min: 0 }),
        selectField("method", "روش بازپرداخت", REFUND_METHOD_OPTIONS, { required: true }),
        {
          ...fieldFrom("cash_account", "حساب صندوق / بانک", "select", { required: true }),
          optionsFrom: cashAccountOptions,
        },
        fieldFrom("refunded_at", "زمان بازپرداخت (اختیاری)", "datetime"),
        fieldFrom("reason", "دلیل بازپرداخت", "textarea", { required: true, span: 2 }),
      ],
      emptyTitle: "بازپرداختی ثبت نشده است",
    };

    const invoices: ResourceConfig<Row> = {
      title: "فاکتورهای فروش",
      description: "صدور فاکتور برای سفارش‌های مشتری؛ مبالغ بر اساس snapshot مالی سفارش محاسبه می‌شود.",
      path: "/finance/admin/invoices/",
      queryKey: "finance-invoices",
      create: true,
      edit: false,
      remove: false,
      createLabel: "صدور فاکتور",
      createPermission: "finance.manage_invoice",
      columns: [
        { key: "number", header: "شماره فاکتور", render: (r) => <span className="mono small">{String(r.invoice_number ?? "—")}</span> },
        { key: "order", header: "سفارش", render: (r) => (r.order_id ? <Link className="mono small" to={`/console/orders/${String(r.order_id)}`}>{String(r.order_id).slice(0, 8)}…</Link> : "—") },
        { key: "customer", header: "مشتری", render: (r) => <span className="mono small">{customerLabel(r.customer_id)}</span> },
        { key: "subtotal", header: "جمع جزء", render: (r) => <span className="mono small">{toman(Number(r.subtotal_toman ?? 0))}</span> },
        { key: "adjustments", header: "تعدیلات", render: (r) => <span className="mono small">{toman(Number(r.adjustments_total_toman ?? 0))}</span> },
        { key: "grand", header: "مبلغ نهایی", render: (r) => <span className="mono strong">{toman(Number(r.grand_total_toman ?? 0))}</span> },
        { key: "issued", header: "زمان صدور", render: (r) => <span className="small muted">{formatDateTime(r.issued_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("order", "سفارش", "select", { required: true, span: 2 }),
          optionsFrom: orderOptions,
        },
      ],
      rowActions: [
        {
          label: "مشاهده اقلام",
          onSelect: (row) => setInvoiceRow(row),
          run: async () => undefined,
        },
      ],
      emptyTitle: "فاکتوری صادر نشده است",
    };

    const receivables: ResourceConfig<Row> = {
      title: "مطالبات مشتریان",
      description: "وضعیت تسویه فاکتورهای فروش؛ فقط خواندنی.",
      path: "/finance/admin/customer-receivables/",
      queryKey: "finance-receivables",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "invoice", header: "فاکتور", render: (r) => shortCode(r.invoice_id) },
        { key: "order", header: "سفارش", render: (r) => shortCode(r.order_id) },
        { key: "customer", header: "مشتری", render: (r) => <span className="mono small">{customerLabel(r.customer_id)}</span> },
        { key: "original", header: "مبلغ اصلی", render: (r) => <span className="mono small">{toman(Number(r.original_amount_toman ?? 0))}</span> },
        { key: "paid", header: "پرداخت‌شده", render: (r) => <span className="mono small">{toman(Number(r.paid_amount_toman ?? 0))}</span> },
        { key: "outstanding", header: "مانده", render: (r) => <span className="mono strong">{toman(Number(r.outstanding_amount_toman ?? 0))}</span> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="receivable" value={String(r.status ?? "")} /> },
      ],
      emptyTitle: "مطالبه‌ای ثبت نشده است",
    };

    const payables: ResourceConfig<Row> = {
      title: "بدهی به تأمین‌کنندگان",
      description: "وضعیت تسویه فاکتورهای خرید؛ فقط خواندنی.",
      path: "/finance/admin/supplier-payables/",
      queryKey: "finance-payables",
      create: false,
      edit: false,
      remove: false,
      columns: [
        { key: "supplier", header: "تأمین‌کننده", render: (r) => <span className="strong">{String(r.supplier_name ?? "—")}</span> },
        { key: "invoice", header: "شماره فاکتور", render: (r) => <span className="mono small">{String(r.supplier_invoice_number ?? "—")}</span> },
        { key: "original", header: "مبلغ اصلی", render: (r) => <span className="mono small">{toman(Number(r.original_amount_toman ?? 0))}</span> },
        { key: "paid", header: "پرداخت‌شده", render: (r) => <span className="mono small">{toman(Number(r.paid_amount_toman ?? 0))}</span> },
        { key: "outstanding", header: "مانده", render: (r) => <span className="mono strong">{toman(Number(r.outstanding_amount_toman ?? 0))}</span> },
        { key: "status", header: "وضعیت", render: (r) => <StatusBadge kind="payable" value={String(r.status ?? "")} /> },
      ],
      emptyTitle: "بدهی ثبت نشده است",
    };

    const creditLedger: ResourceConfig<Row> = {
      title: "دفتر اعتبار مشتریان",
      description: "ثبت افزایش یا کاهش اعتبار مشتری. فعال‌سازی استفاده از اعتبار در سفارش‌ها تابع سیاست رسمی و fail-closed است.",
      path: "/finance/admin/credit-ledger/",
      queryKey: "finance-credit-ledger",
      create: true,
      edit: false,
      remove: false,
      createLabel: "ثبت سند اعتبار",
      createPermission: "finance.manage_credit",
      columns: [
        { key: "customer", header: "مشتری", render: (r) => <span className="mono small">{customerLabel(r.customer_id)}</span> },
        {
          key: "direction",
          header: "جهت",
          render: (r) => <StatusBadge kind="credit_direction" value={String(r.direction ?? "")} dot={false} />,
        },
        { key: "amount", header: "مبلغ", render: (r) => <span className="mono strong">{toman(Number(r.amount_toman ?? 0))}</span> },
        { key: "reason", header: "دلیل", render: (r) => String(r.reason ?? "—") },
        { key: "reference", header: "مرجع", render: (r) => <span className="small">{String(r.reference_text ?? "—") || "—"}</span> },
        { key: "recorded", header: "زمان ثبت", render: (r) => <span className="small muted">{formatDateTime(r.recorded_at as string)}</span> },
      ],
      fields: [
        {
          ...fieldFrom("customer", "مشتری", "select", { required: true, span: 2 }),
          optionsFrom: customerOptions,
        },
        selectField("direction", "جهت سند", CREDIT_DIRECTION_OPTIONS, { required: true }),
        fieldFrom("amount_toman", "مبلغ (تومان)", "number", { required: true, integer: true, min: 0 }),
        fieldFrom("reason", "دلیل", "text", { required: true, span: 2 }),
        fieldFrom("reference_text", "مرجع / توضیح تکمیلی (اختیاری)", "text", { span: 2 }),
      ],
      emptyTitle: "سند اعتباری ثبت نشده است",
    };

    return { cashAccounts, transactions, expenses, payments, refunds, invoices, receivables, payables, creditLedger };
  }, [canAllocate, canReconcile]);

  const tabs = [
    { id: "cash-accounts", label: "حساب‌های نقدی و بانکی", icon: Wallet },
    { id: "transactions", label: "تراکنش‌ها", icon: Banknote },
    { id: "expenses", label: "هزینه‌ها", icon: ReceiptText },
    { id: "payments", label: "پرداخت‌های مشتریان", icon: CreditCard },
    { id: "refunds", label: "بازپرداخت‌ها", icon: CreditCard },
    { id: "invoices", label: "فاکتورها", icon: ReceiptText },
    { id: "receivables", label: "مطالبات مشتریان", icon: ReceiptText },
    { id: "payables", label: "بدهی تأمین‌کنندگان", icon: ReceiptText },
    { id: "credit-ledger", label: "دفتر اعتبار", icon: Wallet },
  ];

  const allocationColumns: Column<Row>[] = [
    { key: "order", header: "سفارش", render: (r) => shortCode(r.order_id) },
    { key: "amount", header: "مبلغ", render: (r) => <span className="mono">{toman(Number(r.amount_toman ?? 0))}</span> },
    { key: "notes", header: "یادداشت", render: (r) => <span className="small">{String(r.notes ?? "—") || "—"}</span> },
    { key: "allocated", header: "زمان تخصیص", render: (r) => <span className="small muted">{formatDateTime(r.allocated_at as string)}</span> },
  ];

  const invoiceItems = invoiceQuery.data && Array.isArray(invoiceQuery.data.items) ? (invoiceQuery.data.items as Row[]) : [];

  return (
    <div className="stack-lg">
      <PageHead
        title="مالی و پرداخت‌ها"
        subtitle="مدیریت حساب‌های نقدی و بانکی، تراکنش‌ها، هزینه‌ها، پرداخت‌ها، بازپرداخت‌ها، فاکتورها، مطالبات و اعتبار."
      />

      <Alert tone="warn" title="درگاه پرداخت آنلاین غیرفعال است (fail-closed)">
        در این نسخه هیچ تراکنش آنلاین واقعی انجام نمی‌شود. پرداخت و بازپرداخت فقط به‌صورت دستی توسط کارشناس ثبت می‌شود و استفاده از
        اعتبار مشتری در سفارش‌ها تا فعال‌سازی رسمی سیاست اعتبار مسدود است.
      </Alert>

      <Tabs tabs={tabs} active={tab} onChange={(id) => setTab(id as TabId)} />

      {tab === "cash-accounts" && <ResourceManager config={configs.cashAccounts} />}
      {tab === "transactions" && <ResourceManager config={configs.transactions} />}
      {tab === "expenses" && <ResourceManager config={configs.expenses} />}
      {tab === "payments" && <ResourceManager config={configs.payments} />}
      {tab === "refunds" && <ResourceManager config={configs.refunds} />}
      {tab === "invoices" && <ResourceManager config={configs.invoices} />}
      {tab === "receivables" && <ResourceManager config={configs.receivables} />}
      {tab === "payables" && <ResourceManager config={configs.payables} />}
      {tab === "credit-ledger" && <ResourceManager config={configs.creditLedger} />}

      <Modal
        open={Boolean(balanceAccount)}
        title={`موجودی حساب${balanceAccount ? ` — ${String(balanceAccount.name ?? "")}` : ""}`}
        onClose={() => setBalanceAccount(null)}
        footer={
          <button type="button" className="btn btn-ghost" onClick={() => setBalanceAccount(null)}>
            بستن
          </button>
        }
      >
        {balanceQuery.isLoading ? (
          <LoadingBlock />
        ) : balanceQuery.isError ? (
          <ErrorNotice error={balanceQuery.error} />
        ) : balanceQuery.data ? (
          <div className="stack">
            <KeyValue
              columns={2}
              items={[
                { label: "کد حساب", value: <span className="mono">{balanceQuery.data.code}</span> },
                { label: "ارز", value: <span className="mono">{balanceQuery.data.currency}</span> },
                { label: "مجموع ورودی", value: <span className="mono">{toman(balanceQuery.data.total_in_toman)}</span> },
                { label: "مجموع خروجی", value: <span className="mono">{toman(balanceQuery.data.total_out_toman)}</span> },
                { label: "موجودی فعلی", value: <strong className="mono">{toman(balanceQuery.data.balance_toman)}</strong> },
                { label: "تعداد تراکنش", value: <span className="mono">{toFaDigits(balanceQuery.data.transaction_count)}</span> },
              ]}
            />
            <JsonDetails value={balanceQuery.data} summary="نمایش پاسخ کامل موجودی" />
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(invoiceRow)}
        title={`اقلام فاکتور${invoiceRow ? ` — ${String(invoiceRow.invoice_number ?? "")}` : ""}`}
        onClose={() => setInvoiceRow(null)}
        size="lg"
        footer={
          <button type="button" className="btn btn-ghost" onClick={() => setInvoiceRow(null)}>
            بستن
          </button>
        }
      >
        {invoiceQuery.isLoading ? (
          <LoadingBlock />
        ) : invoiceQuery.isError ? (
          <ErrorNotice error={invoiceQuery.error} />
        ) : invoiceQuery.data ? (
          <div className="stack">
            <KeyValue
              columns={2}
              items={[
                { label: "شماره فاکتور", value: <span className="mono">{String(invoiceQuery.data.invoice_number ?? "—")}</span> },
                { label: "سفارش", value: shortCode(invoiceQuery.data.order_id) },
                { label: "جمع جزء", value: <span className="mono">{toman(Number(invoiceQuery.data.subtotal_toman ?? 0))}</span> },
                { label: "تعدیلات", value: <span className="mono">{toman(Number(invoiceQuery.data.adjustments_total_toman ?? 0))}</span> },
                { label: "مبلغ نهایی", value: <strong className="mono">{toman(Number(invoiceQuery.data.grand_total_toman ?? 0))}</strong> },
                { label: "زمان صدور", value: formatDateTime(invoiceQuery.data.issued_at as string) },
              ]}
            />
            {invoiceItems.length > 0 ? (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>ردیف</th>
                      <th>توضیح</th>
                      <th>تعداد</th>
                      <th>مبلغ ردیف</th>
                    </tr>
                  </thead>
                  <tbody>
                    {invoiceItems.map((item) => (
                      <tr key={String(item.id)}>
                        <td className="mono">{toFaDigits(String(item.line_number ?? "—"))}</td>
                        <td>{String(item.description ?? "—")}</td>
                        <td className="mono">{String(item.quantity ?? "—")}</td>
                        <td className="mono">{toman(Number(item.line_total_toman ?? 0))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <Alert tone="info">ردیفی برای این فاکتور ثبت نشده است.</Alert>
            )}
            <JsonDetails value={invoiceQuery.data} summary="نمایش پاسخ کامل فاکتور" />
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(allocPayment)}
        title={`تخصیص‌های پرداخت${allocPayment ? ` — ${String(allocPayment.payment_number ?? "")}` : ""}`}
        onClose={() => {
          setAllocPayment(null);
          setAllocFormOpen(false);
        }}
        size="lg"
        footer={
          <>
            {canAllocate && (
              <button type="button" className="btn btn-primary" onClick={() => setAllocFormOpen(true)}>
                تخصیص جدید
              </button>
            )}
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setAllocPayment(null);
                setAllocFormOpen(false);
              }}
            >
              بستن
            </button>
          </>
        }
      >
        <div className="stack">
          <Alert tone="info">
            تخصیص پرداخت، مبلغ پرداخت‌شده را به سفارش‌های مشتری نسبت می‌دهد و در صورت داشتن مجوز{" "}
            <span className="mono">finance.allocate_payment</span> امکان ثبت تخصیص جدید وجود دارد.
          </Alert>
          {allocationsQuery.isLoading ? (
            <LoadingBlock />
          ) : allocationsQuery.isError ? (
            <ErrorBlock error={allocationsQuery.error} onRetry={() => void allocationsQuery.refetch()} />
          ) : (
            <>
              <DataTable
                rows={allocationsQuery.data?.results ?? []}
                columns={allocationColumns}
                rowKey={(row) => String(row.id)}
                emptyTitle="تخصیصی ثبت نشده است"
              />
              <div className="btn-row">
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  disabled={allocPage <= 1}
                  onClick={() => setAllocPage((p) => Math.max(1, p - 1))}
                >
                  قبلی
                </button>
                <span className="small muted">صفحه {toFaDigits(allocPage)}</span>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost"
                  disabled={!allocationsQuery.data?.next}
                  onClick={() => setAllocPage((p) => p + 1)}
                >
                  بعدی
                </button>
              </div>
            </>
          )}
        </div>
      </Modal>

      {allocFormOpen && allocPayment ? (
        <StaffFormModal
          open
          title="تخصیص جدید پرداخت به سفارش"
          fields={[
            {
              ...fieldFrom("order", "سفارش", "select", { required: true, span: 2 }),
              optionsFrom: orderOptions,
            },
            fieldFrom("amount_toman", "مبلغ تخصیص (تومان)", "number", { required: true, integer: true, min: 0 }),
            fieldFrom("notes", "یادداشت (اختیاری)", "textarea", { span: 2 }),
          ]}
          submitLabel="ثبت تخصیص"
          onSubmit={async (body) => {
            await apiFetch(`/finance/admin/payments/${String(allocPayment.id)}/allocations/`, {
              method: "POST",
              body,
              idempotency: true,
            });
            toast.success("تخصیص پرداخت ثبت شد.");
            setAllocFormOpen(false);
            setAllocPage(1);
            await allocationsQuery.refetch();
            await queryClient.invalidateQueries({ queryKey: ["resource", "finance-payments"] });
          }}
          onClose={() => setAllocFormOpen(false)}
        />
      ) : null}
    </div>
  );
}
