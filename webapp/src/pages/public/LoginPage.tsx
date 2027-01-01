import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  KeyRound,
  Lock,
  MessageSquareText,
  ShieldCheck,
  Smartphone,
} from "lucide-react";
import { ApiError, apiFetch, faErrorMessage, fieldErrors } from "../../api/client";
import { normalizeToLatinDigits, toFaDigits } from "../../api/labels";
import { useAuth } from "../../auth/AuthContext";
import { Alert, Field, Spinner } from "../../components/ui";
import { Brand } from "../../components/layout/PublicLayout";
import { ThemeToggle } from "../../components/ThemeToggle";
import { useToast } from "../../components/toast";
import type { AuthTokens, OTPChallenge } from "../../api/types";

type Mode = "customer" | "staff";

function sanitizeNext(raw: string | null, fallback: string): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return fallback;
  return raw;
}

export function LoginPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const { session, user, isStaff, isCustomer, loginWithTokens, logout } = useAuth();

  const initialMode: Mode = searchParams.get("mode") === "staff" ? "staff" : "customer";
  const [mode, setMode] = useState<Mode>(initialMode);
  const [step, setStep] = useState<"start" | "code">("start");

  // Customer state
  const [phone, setPhone] = useState("");
  // Staff state
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  // Shared OTP state
  const [challenge, setChallenge] = useState<OTPChallenge | null>(null);
  const [code, setCode] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [localFieldErrors, setLocalFieldErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => setCooldown((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  useEffect(() => {
    setMode(initialMode);
    setStep("start");
    setChallenge(null);
    setError(null);
    setLocalFieldErrors({});
  }, [initialMode]);

  const switchMode = (next: Mode) => {
    if (next === mode) return;
    setMode(next);
    setStep("start");
    setChallenge(null);
    setCode("");
    setError(null);
    setLocalFieldErrors({});
    setCooldown(0);
  };

  const handleRequestCustomerOtp = async () => {
    const normalizedPhone = normalizeToLatinDigits(phone.trim());
    if (!normalizedPhone) {
      setLocalFieldErrors({ phone_number: "شماره موبایل را وارد کنید." });
      return;
    }
    setError(null);
    setLocalFieldErrors({});
    setBusy(true);
    try {
      const data = await apiFetch<OTPChallenge>("/auth/customer/otp/request/", {
        method: "POST",
        auth: "none",
        body: { phone_number: normalizedPhone },
      });
      setChallenge(data);
      setStep("code");
      setCode("");
      setCooldown(data.resend_after ?? 0);
      toast.success("اگر شماره معتبر باشد، کد تأیید ارسال می‌شود.");
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && err.retryAfter) setCooldown(Math.ceil(err.retryAfter));
    } finally {
      setBusy(false);
    }
  };

  const handleStaffLogin = async () => {
    if (!username.trim() || !password) {
      setLocalFieldErrors({
        ...(username.trim() ? {} : { username: "نام کاربری را وارد کنید." }),
        ...(password ? {} : { password: "رمز عبور را وارد کنید." }),
      });
      return;
    }
    setError(null);
    setLocalFieldErrors({});
    setBusy(true);
    try {
      const data = await apiFetch<OTPChallenge>("/auth/staff/login/", {
        method: "POST",
        auth: "none",
        body: { username: username.trim(), password },
      });
      setChallenge(data);
      setStep("code");
      setCode("");
      setCooldown(data.resend_after ?? 0);
    } catch (err) {
      setError(err);
      setLocalFieldErrors(fieldErrors(err));
      if (err instanceof ApiError && err.retryAfter) setCooldown(Math.ceil(err.retryAfter));
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async () => {
    if (!challenge) return;
    const normalizedCode = normalizeToLatinDigits(code.trim());
    if (!normalizedCode) {
      setLocalFieldErrors({ code: "کد تأیید را وارد کنید." });
      return;
    }
    setError(null);
    setLocalFieldErrors({});
    setBusy(true);
    try {
      const path =
        mode === "customer" ? "/auth/customer/otp/verify/" : "/auth/staff/otp/verify/";
      const tokens = await apiFetch<AuthTokens>(path, {
        method: "POST",
        auth: "none",
        body: { challenge_id: challenge.challenge_id, code: normalizedCode },
      });
      await loginWithTokens(tokens);
      const fallback = tokens.user.is_staff ? "/console" : "/app";
      const target = sanitizeNext(searchParams.get("next"), fallback);
      toast.success("ورود با موفقیت انجام شد.");
      navigate(target, { replace: true });
    } catch (err) {
      setError(err);
      setLocalFieldErrors(fieldErrors(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    if (step === "start") {
      if (mode === "customer") void handleRequestCustomerOtp();
      else void handleStaffLogin();
    } else {
      void handleVerify();
    }
  };

  const resend = () => {
    if (cooldown > 0 || busy) return;
    if (mode === "customer") void handleRequestCustomerOtp();
    else void handleStaffLogin();
  };

  if (session && user) {
    const panel = isStaff ? "/console" : isCustomer ? "/app" : "/app";
    return (
      <div className="container" style={{ maxWidth: 620, paddingBottom: 48 }}>
        <div className="auth-topbar">
          <Brand />
          <ThemeToggle />
        </div>
        <div className="panel panel-pad" style={{ marginTop: 24 }}>
          <span className="eyebrow">حساب کاربری</span>
          <h1 className="page-title" style={{ marginTop: 8 }}>
            شما وارد شده‌اید
          </h1>
          <p className="page-subtitle" style={{ marginTop: 10 }}>
            نشست فعال برای <strong>{user.username}</strong>{" "}
            {user.phone_number ? `(${toFaDigits(user.phone_number)})` : ""}.
          </p>
          <div className="btn-row" style={{ marginTop: 22 }}>
            <Link to={panel} className="btn btn-primary">
              رفتن به {isStaff ? "کنسول کارکنان" : "پنل مشتری"}
              <ArrowLeft size={15} />
            </Link>
            {isStaff && isCustomer && (
              <Link to="/app" className="btn btn-ghost">
                پنل مشتری
              </Link>
            )}
            <button
              type="button"
              className="btn btn-ghost"
              onClick={async () => {
                await logout();
                toast.success("از حساب خارج شدید.");
              }}
            >
              خروج از حساب
            </button>
          </div>
        </div>
      </div>
    );
  }

  const fieldErrs = localFieldErrors;

  return (
    <div className="container">
      <div className="auth-topbar">
        <Brand />
        <ThemeToggle />
      </div>
      <div className="auth-wrap">
        <aside className="auth-aside">
          <div>
            <span className="eyebrow" style={{ color: "var(--ochre)" }}>
              ورود به چاپینو
            </span>
            <h2 style={{ marginTop: 14 }}>
              حساب شما،
              <br />
              مسیر سفارش‌هایتان.
            </h2>
            <p>
              مشتریان با شماره موبایل و کد یک‌بارمصرف وارد می‌شوند. کارکنان با نام کاربری، رمز عبور و عامل
              دوم وارد کنسول می‌شوند. هیچ رمز یا کدی در این صفحه ذخیره نمی‌شود.
            </p>
          </div>
          <div className="auth-points">
            <div className="auth-point">
              <ShieldCheck size={16} />
              <span>دسترسی‌ها دقیقاً بر اساس حساب و مجوزهای تعریف‌شده در سرور اعمال می‌شود.</span>
            </div>
            <div className="auth-point">
              <Lock size={16} />
              <span>سفارش مهمان غیرفعال است؛ برای ثبت استعلام و مشاهده سفارش‌ها باید وارد شوید.</span>
            </div>
            <div className="auth-point">
              <MessageSquareText size={16} />
              <span>
                اگر سرویس پیامک واقعی فعال نباشد، درخواست کد با خطای صریح ۵۰۳ متوقف می‌شود و کدی نمایش
                داده نمی‌شود.
              </span>
            </div>
          </div>
        </aside>

        <section className="panel auth-card">
          <div className="auth-mode-tabs" role="tablist" aria-label="نوع حساب">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "customer"}
              className={`auth-mode-tab ${mode === "customer" ? "active" : ""}`}
              onClick={() => switchMode("customer")}
            >
              <Smartphone size={15} />
              مشتری
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "staff"}
              className={`auth-mode-tab ${mode === "staff" ? "active" : ""}`}
              onClick={() => switchMode("staff")}
            >
              <KeyRound size={15} />
              کارکنان
            </button>
          </div>

          <h1 style={{ fontSize: 22, fontWeight: 820 }}>
            {mode === "customer" ? "ورود یا ثبت‌نام مشتری" : "ورود به کنسول کارکنان"}
          </h1>
          <p className="small muted" style={{ marginTop: 6, marginBottom: 20 }}>
            {mode === "customer"
              ? step === "start"
                ? "شماره موبایل خود را وارد کنید تا کد تأیید برایتان ارسال شود. اگر حساب مشتری نداشته باشید، پس از تأیید به‌صورت خودکار ساخته می‌شود."
                : "کد تأیید پیامک‌شده را وارد کنید."
              : step === "start"
                ? "نام کاربری و رمز عبور کارکنی خود را وارد کنید تا کد تأیید مرحله دوم صادر شود."
                : "کد تأیید مرحله دوم را وارد کنید."}
          </p>

          {error ? (
            <div style={{ marginBottom: 16 }}>
              <Alert tone="danger" title="ورود ناموفق بود">
                {faErrorMessage(error)}
              </Alert>
            </div>
          ) : null}

          <form onSubmit={handleSubmit} className="stack" noValidate>
            {step === "start" && mode === "customer" && (
              <Field
                label="شماره موبایل"
                htmlFor="login-phone"
                required
                error={fieldErrs.phone_number}
                hint="مثال: ۰۹۱۲۳۴۵۶۷۸۹ — شماره به‌صورت بین‌المللی یا محلی پذیرفته می‌شود."
              >
                <input
                  id="login-phone"
                  className={`input ltr ${fieldErrs.phone_number ? "has-error" : ""}`}
                  inputMode="tel"
                  autoComplete="tel"
                  placeholder="09123456789"
                  value={phone}
                  onChange={(event) => setPhone(event.target.value)}
                  style={{ textAlign: "right" }}
                />
              </Field>
            )}

            {step === "start" && mode === "staff" && (
              <>
                <Field label="نام کاربری" htmlFor="login-username" required error={fieldErrs.username}>
                  <input
                    id="login-username"
                    className={`input ltr ${fieldErrs.username ? "has-error" : ""}`}
                    autoComplete="username"
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    style={{ textAlign: "right" }}
                  />
                </Field>
                <Field label="رمز عبور" htmlFor="login-password" required error={fieldErrs.password}>
                  <input
                    id="login-password"
                    type="password"
                    className={`input ltr ${fieldErrs.password ? "has-error" : ""}`}
                    autoComplete="current-password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                  />
                </Field>
              </>
            )}

            {step === "code" && challenge && (
              <>
                <Alert tone="info">
                  {mode === "customer" ? (
                    <span>
                      کد تأیید برای شماره <strong className="ltr">{toFaDigits(normalizeToLatinDigits(phone.trim()))}</strong>{" "}
                      درخواست شد.
                    </span>
                  ) : (
                    <span>
                      کد تأیید مرحله دوم برای <strong>{username}</strong> صادر شد.
                    </span>
                  )}{" "}
                  اعتبار کد حدود {toFaDigits(Math.max(1, Math.round(challenge.expires_in / 60)))} دقیقه است.
                </Alert>
                <Field label="کد تأیید" htmlFor="login-code" required error={fieldErrs.code}>
                  <input
                    id="login-code"
                    className={`input otp-code-input ${fieldErrs.code ? "has-error" : ""}`}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={10}
                    placeholder="·····"
                    value={code}
                    onChange={(event) => setCode(event.target.value)}
                    autoFocus
                  />
                </Field>
                <div className="row-between">
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    onClick={() => {
                      setStep("start");
                      setChallenge(null);
                      setCode("");
                      setError(null);
                      setLocalFieldErrors({});
                      setCooldown(0);
                    }}
                    disabled={busy}
                  >
                    ویرایش اطلاعات و شروع دوباره
                  </button>
                  <button
                    type="button"
                    className="btn-link small"
                    onClick={resend}
                    disabled={cooldown > 0 || busy}
                  >
                    {cooldown > 0
                      ? `ارسال مجدد کد تا ${toFaDigits(cooldown)} ثانیه دیگر`
                      : "ارسال مجدد کد"}
                  </button>
                </div>
              </>
            )}

            <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
              {busy && <Spinner />}
              {step === "start"
                ? mode === "customer"
                  ? "دریافت کد تأیید"
                  : "ادامه و دریافت کد تأیید"
                : "تأیید و ورود"}
            </button>
          </form>

          <div className="divider" />
          <p className="small muted" style={{ lineHeight: 1.95 }}>
            {mode === "customer" ? (
              <>
                کارمند هستید؟{" "}
                <button type="button" className="btn-link small" onClick={() => switchMode("staff")}>
                  ورود از بخش کارکنان
                </button>
              </>
            ) : (
              <>
                مشتری هستید؟{" "}
                <button type="button" className="btn-link small" onClick={() => switchMode("customer")}>
                  ورود با شماره موبایل
                </button>
              </>
            )}
            {" · "}
            <Link to="/catalog" className="btn-link small">
              مشاهده کاتالوگ بدون ورود
            </Link>
          </p>
        </section>
      </div>
    </div>
  );
}
