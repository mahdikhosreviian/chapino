import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import {
  ArrowLeft,
  CreditCard,
  FileCheck2,
  Lock,
  Menu,
  ShieldCheck,
  UserRound,
  X,
} from "lucide-react";
import { useAuth } from "../../auth/AuthContext";
import { ThemeToggle } from "../ThemeToggle";

const NAV = [
  { to: "/", label: "خانه", end: true },
  { to: "/catalog", label: "کاتالوگ محصولات", end: false },
  { to: "/production-methods", label: "روش‌های تولید", end: false },
  { to: "/app/orders", label: "پیگیری سفارش", end: false },
];

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link to="/" className="brand" aria-label="چاپینو — صفحه اصلی">
      <span className="brand-mark" aria-hidden="true">
        <span className="brand-glyph">چ</span>
      </span>
      {!compact && (
        <span className="brand-copy">
          <span className="brand-name">چاپینو</span>
          <span className="brand-tag">CHAPINO · PRINT STUDIO</span>
        </span>
      )}
    </Link>
  );
}

export function PublicLayout() {
  const { session, user, isStaff, isCustomer } = useAuth();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  const panelLink = isStaff ? "/console" : isCustomer ? "/app" : null;
  const panelLabel = isStaff ? "کنسول کارکنان" : "پنل مشتری";

  return (
    <>
      <div className="ticker">
        <div className="container ticker-inner">
          <div className="ticker-list">
            <span className="ticker-item">
              <Lock size={13} />
              سفارش مهمان غیرفعال است
            </span>
            <span className="ticker-item">
              <FileCheck2 size={13} />
              قیمت‌ها فقط پس از استعلام رسمی
            </span>
            <span className="ticker-item">
              <CreditCard size={13} />
              پرداخت آنلاین در این نسخه غیرفعال است
            </span>
          </div>
          <span className="ticker-meta">API v1 · QUOTE-FIRST ORDERING</span>
        </div>
      </div>

      <header className="site-header">
        <div className="container">
          <div className="site-header-inner">
            <Brand />
            <nav className="site-nav" aria-label="ناوبری اصلی">
              {NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
            <div className="header-actions">
              <ThemeToggle />
              {session && panelLink ? (
                <>
                  <Link to={panelLink} className="btn btn-primary btn-sm desktop-only">
                    {panelLabel}
                    <ArrowLeft size={15} />
                  </Link>
                  {isStaff && isCustomer && panelLink !== "/app" && (
                    <Link to="/app" className="btn btn-ghost btn-sm desktop-only">
                      پنل مشتری
                    </Link>
                  )}
                </>
              ) : session ? (
                <Link to="/app" className="btn btn-primary btn-sm desktop-only">
                  پنل کاربری
                  <ArrowLeft size={15} />
                </Link>
              ) : (
                <Link to="/login" className="btn btn-primary btn-sm desktop-only">
                  <UserRound size={15} />
                  ورود / ثبت‌نام
                </Link>
              )}
              <button
                type="button"
                className="btn btn-ghost btn-icon mobile-toggle"
                onClick={() => setMobileOpen((value) => !value)}
                aria-label={mobileOpen ? "بستن منو" : "باز کردن منو"}
                aria-expanded={mobileOpen}
              >
                {mobileOpen ? <X size={19} /> : <Menu size={19} />}
              </button>
            </div>
          </div>
          {mobileOpen && (
            <nav className="mobile-nav" aria-label="ناوبری موبایل">
              {NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
                >
                  {item.label}
                </NavLink>
              ))}
              {session && panelLink ? (
                <Link to={panelLink} className="btn btn-primary">
                  {panelLabel}
                </Link>
              ) : (
                <Link to="/login" className="btn btn-primary">
                  ورود / ثبت‌نام
                </Link>
              )}
              {session?.user && (
                <span className="small muted" style={{ padding: "6px 12px" }}>
                  وارد شده به‌عنوان {user?.username}
                </span>
              )}
            </nav>
          )}
        </div>
      </header>

      <main className="page-shell">
        <Outlet />
      </main>

      <footer className="site-footer">
        <div className="container">
          <div className="footer-grid">
            <div className="footer-brand">
              <Brand />
              <p>
                چاپینو یک استودیوی چاپ است که فرایند سفارش را شفاف و مرحله‌به‌مرحله پیش می‌برد: از کاتالوگ و
                استعلام قیمت تا تأیید پیش‌فاکتور، بررسی فایل، تولید و تحویل.
              </p>
            </div>
            <div>
              <div className="footer-title">دسترسی سریع</div>
              <div className="footer-links">
                <Link to="/catalog">کاتالوگ محصولات</Link>
                <Link to="/production-methods">روش‌های تولید</Link>
                <Link to="/app/quote-requests/new">ثبت درخواست استعلام</Link>
                <Link to="/app/orders">پیگیری سفارش‌ها</Link>
              </div>
            </div>
            <div>
              <div className="footer-title">حساب کاربری</div>
              <div className="footer-links">
                <Link to="/login">ورود مشتری با پیامک</Link>
                <Link to="/login?mode=staff">ورود کارکنان</Link>
                <Link to="/app/support">پشتیبانی و گفت‌وگو</Link>
                <Link to="/app/reports">گزارش‌های مشتری</Link>
              </div>
            </div>
            <div>
              <div className="footer-title">شفافیت سامانه</div>
              <div className="footer-links">
                <span>سفارش مهمان: غیرفعال</span>
                <span>قیمت‌گذاری: فقط با استعلام و پیش‌فاکتور رسمی</span>
                <span>پرداخت آنلاین: غیرفعال (ثبت دستی توسط کارشناس)</span>
                <span>خروجی گزارش: فعلاً فقط CSV</span>
              </div>
            </div>
          </div>
          <div className="footer-bottom">
            <span>© {new Date().getFullYear()} چاپینو — رابط کاربری مستقل روی API چاپینو</span>
            <span className="footer-policy">
              <ShieldCheck size={14} />
              هیچ پرداخت، پیامک یا تراکنش واقعی از این رابط شبیه‌سازی نمی‌شود.
            </span>
          </div>
        </div>
      </footer>
    </>
  );
}
