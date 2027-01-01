import {
  Activity,
  Archive,
  BadgePercent,
  BarChart3,
  Bell,
  BookOpen,
  Boxes,
  Building2,
  ClipboardCheck,
  ClipboardList,
  CreditCard,
  Factory,
  FileQuestion,
  FileText,
  Files,
  FolderOpen,
  Gauge,
  HandCoins,
  LayoutDashboard,
  LifeBuoy,
  ListChecks,
  MessagesSquare,
  Package,
  Printer,
  ReceiptText,
  ScanSearch,
  Settings2,
  ShieldCheck,
  ShoppingCart,
  Tags,
  Truck,
  UploadCloud,
  UserRound,
  Users,
  Wallet,
  Warehouse,
  Wrench,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
  /** All listed permissions are required (when provided). */
  permissions?: string[];
  /** With permissions: require at least one instead of all. */
  anyPermission?: boolean;
}

export interface NavGroup {
  title: string;
  items: NavItem[];
}

export const customerNav: NavGroup[] = [
  {
    title: "فضای کاری",
    items: [
      { to: "/app", label: "داشبورد", icon: LayoutDashboard, end: true },
      { to: "/app/orders", label: "سفارش‌ها", icon: Package },
      { to: "/app/quotes", label: "پیش‌فاکتورها", icon: ReceiptText },
      { to: "/app/quote-requests", label: "درخواست‌های استعلام", icon: FileQuestion },
    ],
  },
  {
    title: "فایل و پیش از چاپ",
    items: [
      { to: "/app/files", label: "فایل‌های طراحی", icon: FolderOpen },
      { to: "/app/files/upload", label: "بارگذاری فایل جدید", icon: UploadCloud },
    ],
  },
  {
    title: "ارتباط و گزارش",
    items: [
      { to: "/app/support", label: "پشتیبانی", icon: MessagesSquare },
      { to: "/app/notifications", label: "اعلان‌ها", icon: Bell },
      { to: "/app/reports", label: "گزارش‌های من", icon: BarChart3 },
    ],
  },
  {
    title: "حساب کاربری",
    items: [
      { to: "/app/profile", label: "پروفایل و نشانی‌ها", icon: UserRound },
      { to: "/app/organizations", label: "سازمان‌های من", icon: Building2 },
    ],
  },
];

export const staffNav: NavGroup[] = [
  {
    title: "نمای کلی",
    items: [{ to: "/console", label: "داشبورد", icon: LayoutDashboard, end: true }],
  },
  {
    title: "فروش و قیمت‌گذاری",
    items: [
      { to: "/console/orders", label: "سفارش‌ها", icon: Package, permissions: ["orders.view_order"] },
      {
        to: "/console/quote-requests",
        label: "درخواست‌های استعلام",
        icon: ClipboardList,
        permissions: ["pricing.view_pricequoterequest"],
      },
      { to: "/console/quotes", label: "پیش‌فاکتورها", icon: ReceiptText, permissions: ["pricing.view_pricequote"] },
      { to: "/console/pricing", label: "تعاریف قیمت‌گذاری", icon: Settings2, permissions: ["pricing.view_pricingrule"] },
      { to: "/console/customers", label: "مشتریان (CRM)", icon: Users, permissions: ["customers.view_customer"] },
    ],
  },
  {
    title: "کاتالوگ و تولید",
    items: [
      { to: "/console/catalog", label: "کاتالوگ محصولات", icon: BookOpen, permissions: ["catalog.view_product"] },
      { to: "/console/files", label: "فایل‌های طراحی", icon: Files, permissions: ["files.view_designfile"] },
      {
        to: "/console/prepress",
        label: "پیش از چاپ",
        icon: ScanSearch,
        permissions: ["prepress.view_prepressinspection", "prepress.view_prepressprofile"],
        anyPermission: true,
      },
      {
        to: "/console/production",
        label: "تولید و مراحل",
        icon: Factory,
        permissions: ["production.view_productionjob"],
      },
      { to: "/console/machines", label: "ماشین‌ها", icon: Printer, permissions: ["machines.view_machine"] },
      { to: "/console/inventory", label: "موجودی انبار", icon: Warehouse, permissions: ["inventory.view_inventory"] },
    ],
  },
  {
    title: "زنجیره تأمین و مالی",
    items: [
      { to: "/console/purchasing", label: "خرید و تأمین‌کنندگان", icon: ShoppingCart, permissions: ["purchasing.view_supplier"] },
      { to: "/console/finance", label: "مالی و پرداخت‌ها", icon: Wallet, permissions: ["finance.view_finance"] },
      { to: "/console/delivery", label: "ارسال و تحویل", icon: Truck, permissions: ["delivery.view_shipment"] },
    ],
  },
  {
    title: "پشتیبانی، اعلان و گزارش",
    items: [
      {
        to: "/console/support",
        label: "میز پشتیبانی",
        icon: LifeBuoy,
        permissions: ["support.view_supportticket", "support.view_conversation", "support.moderate_content"],
        anyPermission: true,
      },
      {
        to: "/console/notifications",
        label: "اعلان‌ها و قالب‌ها",
        icon: Bell,
        permissions: [
          "notifications.view_notificationtemplate",
          "notifications.view_notificationprovider",
          "notifications.view_notificationdelivery",
        ],
        anyPermission: true,
      },
      { to: "/console/reports", label: "گزارش‌های مدیریتی", icon: BarChart3, permissions: ["reports.view_report"] },
      {
        to: "/console/audit",
        label: "حسابرسی و امنیت",
        icon: ShieldCheck,
        permissions: ["audit.view_auditlog", "audit.view_securityevent", "audit.view_dataaccesslog"],
        anyPermission: true,
      },
    ],
  },
];

/** Additional icon exports used by dashboards and quick links. */
export const EXTRA_ICONS = {
  Activity,
  Archive,
  BadgePercent,
  Boxes,
  ClipboardCheck,
  CreditCard,
  FileText,
  Gauge,
  HandCoins,
  ListChecks,
  Tags,
  Wrench,
};

export function findNavItem(groups: NavGroup[], pathname: string): NavItem | null {
  let best: NavItem | null = null;
  groups.forEach((group) => {
    group.items.forEach((item) => {
      const matches = item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(`${item.to}/`);
      if (matches && (!best || item.to.length > best.to.length)) best = item;
    });
  });
  return best;
}

export function itemAllowed(item: NavItem, can: (permission: string) => boolean): boolean {
  if (!item.permissions || item.permissions.length === 0) return true;
  if (item.anyPermission) return item.permissions.some((permission) => can(permission));
  return item.permissions.every((permission) => can(permission));
}
