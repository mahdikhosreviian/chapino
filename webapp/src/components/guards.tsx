import type { ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { LockKeyhole, ShieldAlert } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { LoadingBlock } from "./ui";

export function AccessDenied({
  title = "دسترسی لازم را ندارید",
  message,
  icon,
}: {
  title?: string;
  message: string;
  icon?: ReactNode;
}) {
  return (
    <div className="panel panel-pad" style={{ maxWidth: 620, margin: "40px auto" }}>
      <div className="empty-state">
        <div className="empty-state-icon" style={{ background: "var(--danger-soft)", color: "var(--danger)" }}>
          {icon ?? <ShieldAlert size={24} />}
        </div>
        <strong>{title}</strong>
        <p>{message}</p>
        <div className="btn-row" style={{ justifyContent: "center", marginTop: 10 }}>
          <Link to="/" className="btn btn-soft btn-sm">
            بازگشت به صفحه اصلی
          </Link>
        </div>
      </div>
    </div>
  );
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const location = useLocation();
  if (!session) {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  return <>{children}</>;
}

export function RequireCustomer({ children }: { children: ReactNode }) {
  const { session, isCustomer, meLoading, me } = useAuth();
  const location = useLocation();
  if (!session) {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  if (!isCustomer) {
    if (meLoading && !me) return <LoadingBlock label="در حال بررسی حساب…" />;
    return (
      <AccessDenied
        title="این بخش مخصوص مشتریان است"
        message="حساب شما پروفایل مشتری ندارد. اگر کارمند هستید، از کنسول کارکنان استفاده کنید."
        icon={<LockKeyhole size={24} />}
      />
    );
  }
  return <>{children}</>;
}

export function RequireStaff({ children }: { children: ReactNode }) {
  const { session, user, meLoading, me } = useAuth();
  const location = useLocation();
  if (!session) {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}&mode=staff`} replace />;
  }
  if (!user?.is_staff) {
    if (meLoading && !me) return <LoadingBlock label="در حال بررسی حساب…" />;
    return (
      <AccessDenied
        title="این بخش مخصوص کارکنان است"
        message="حساب شما دسترسی کارکنان ندارد. برای مشاهده سفارش‌ها و پیش‌فاکتورهای خود به پنل مشتری بروید."
        icon={<LockKeyhole size={24} />}
      />
    );
  }
  return <>{children}</>;
}

export function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  return <RequireAnyPermission permissions={[permission]}>{children}</RequireAnyPermission>;
}

export function RequireAnyPermission({
  permissions,
  children,
}: {
  permissions: string[];
  children: ReactNode;
}) {
  const { me, meLoading, permissions: owned, isStaff } = useAuth();
  if (meLoading && !me) return <LoadingBlock label="در حال بررسی مجوزها…" />;
  const allowed = isStaff && permissions.some((permission) => owned.has(permission));
  if (!allowed) {
    return (
      <AccessDenied
        title="مجوز این بخش را ندارید"
        message="دسترسی به این صفحه به مجوز صریح کارکنی نیاز دارد. برای دریافت دسترسی با مدیر سامانه هماهنگ کنید."
      />
    );
  }
  return <>{children}</>;
}
