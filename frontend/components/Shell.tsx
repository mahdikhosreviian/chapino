"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig, motion } from "framer-motion";
import { useRef, useState } from "react";
import { Menu, X, UserRound, LogOut, ArrowUpLeft } from "lucide-react";
import { api, useMe } from "@/lib/api";
export function Brand() {
  return (
    <Link href="/" className="brand" aria-label="چاپینو، خانه">
      <svg width="42" height="44" viewBox="0 0 48 48" aria-hidden>
        <path d="M2 29 24 17 46 29 24 42Z" fill="#12d9f9" />
        <path d="M2 22 24 10 46 22 24 35Z" fill="#9d67ff" />
        <path d="M2 15 24 3 46 15 24 28Z" fill="#ed419f" />
        <path d="m14 15 10-6 10 6-10 6z" fill="white" />
      </svg>
      چاپینو
    </Link>
  );
}
function Header() {
  const { data: user } = useMe();
  const drawer = useRef<HTMLDialogElement>(null);
  const [logoutError, setLogoutError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const path = usePathname();
  const panel = user?.is_staff ? "/admin" : "/account";
  const links = (
    <>
      <Link href="/" aria-current={path === "/" ? "page" : undefined}>
        خانه
      </Link>
      <Link
        href="/catalog"
        aria-current={path.startsWith("/catalog") ? "page" : undefined}
      >
        محصولات
      </Link>
      <Link href="/#process">مراحل سفارش</Link>
      <Link href="/#faq">سوالات متداول</Link>
      <Link
        href={
          panel +
          "?view=" +
          encodeURIComponent(user?.is_staff ? "orders/admin/" : "orders/")
        }
      >
        پیگیری سفارش
      </Link>
    </>
  );
  return (
    <header>
      <div className="wrap line">
        <button
          className="icon burger"
          aria-label="فهرست"
          onClick={() => drawer.current?.showModal()}
        >
          <Menu />
        </button>
        <Brand />
        <nav>{links}</nav>
        <div className="line">
          <Link className="btn ghost" href={user ? panel : "/login"}>
            <UserRound size={18} />
            {user ? (user.is_staff ? "مدیریت" : "حساب من") : "ورود | ثبت‌نام"}
          </Link>
          {user && (
            <button
              className="icon"
              aria-label="خروج"
              disabled={loggingOut}
              onClick={async () => {
                if (loggingOut) return;
                setLoggingOut(true);
                setLogoutError("");
                try {
                  await api("auth/logout/", "POST", {});
                  location.replace("/");
                } catch {
                  setLogoutError("خروج کامل تأیید نشد. دوباره تلاش کنید.");
                } finally {
                  setLoggingOut(false);
                }
              }}
            >
              <LogOut size={19} />
            </button>
          )}
        </div>
      </div>
      {logoutError && (
        <p role="alert" className="wrap headerAlert">
          {logoutError}
        </p>
      )}
      <dialog
        ref={drawer}
        className="drawer"
        aria-label="فهرست"
        onClick={() => drawer.current?.close()}
      >
        <button className="icon" aria-label="بستن">
          <X />
        </button>
        {links}
      </dialog>
    </header>
  );
}
export function Shell({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient());
  const pathname = usePathname();
  return (
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user">
        <a className="skip" href="#main">
          پرش به محتوا
        </a>
        <Header />
        <motion.main
          key={pathname}
          id="main"
          initial={{ y: 6 }}
          animate={{ y: 0 }}
        >
          {children}
        </motion.main>
        <footer>
          <div className="wrap line">
            <Brand />
            <span>استودیوی چاپ و خدمات چاپی</span>
            <a href="/studio/credits.txt" target="_blank" rel="noopener">
              سازندگان مدل‌های سه‌بعدی
            </a>
            <Link href="/login?staff=1">
              ورود کارکنان <ArrowUpLeft size={16} />
            </Link>
          </div>
        </footer>
      </MotionConfig>
    </QueryClientProvider>
  );
}
