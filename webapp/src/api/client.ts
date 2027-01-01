import type { RefreshResponse, Session, UserSummary } from "./types";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(/\/+$/, "");
const SESSION_KEY = "chapino.webapp.session.v1";

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  requestId?: string;
  retryAfter?: number;

  constructor(args: {
    status: number;
    code: string;
    message: string;
    details?: unknown;
    requestId?: string;
    retryAfter?: number;
  }) {
    super(args.message);
    this.name = "ApiError";
    this.status = args.status;
    this.code = args.code;
    this.details = args.details ?? null;
    this.requestId = args.requestId;
    this.retryAfter = args.retryAfter;
  }
}

export class NetworkError extends Error {
  constructor(cause?: unknown) {
    super("network_error");
    this.name = "NetworkError";
    this.cause = cause;
  }
}

/* -------------------------------------------------------------------------- */
/* Session storage & subscription                                             */
/* -------------------------------------------------------------------------- */

type SessionListener = (session: Session | null) => void;
const listeners = new Set<SessionListener>();

export function getSession(): Session | null {
  try {
    const raw = window.localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Session;
    if (!parsed || typeof parsed.access !== "string" || typeof parsed.refresh !== "string" || !parsed.user) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function saveSession(session: Session): void {
  try {
    window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    /* storage might be unavailable (private mode); keep in-memory via listeners */
  }
  listeners.forEach((listener) => listener(session));
}

export function clearSession(): void {
  try {
    window.localStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
  listeners.forEach((listener) => listener(null));
}

export function subscribeSession(listener: SessionListener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function buildSession(tokens: {
  access: string;
  refresh: string;
  user: UserSummary;
}): Session {
  return { access: tokens.access, refresh: tokens.refresh, user: tokens.user };
}

/* -------------------------------------------------------------------------- */
/* Helpers                                                                    */
/* -------------------------------------------------------------------------- */

export function newKey(): string {
  try {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
  } catch {
    /* fall through */
  }
  const bytes = new Uint8Array(16);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0"));
  return `${hex.slice(0, 4).join("")}-${hex.slice(4, 6).join("")}-${hex.slice(6, 8).join("")}-${hex
    .slice(8, 10)
    .join("")}-${hex.slice(10, 16).join("")}`;
}

export const requestId = newKey;
export const idempotencyKey = newKey;

type QueryValue = string | number | boolean | null | undefined;
export type QueryParams = Record<string, QueryValue>;

export function buildUrl(
  path: string,
  query?: QueryParams,
  base: string = API_BASE,
  absolute = false,
): string {
  let url: string;
  if (/^https?:\/\//i.test(path)) {
    url = path;
  } else {
    let root: string;
    if (absolute) {
      root = base;
    } else if (path.startsWith("/api/")) {
      // Backend-provided links (e.g. download_url) already include the /api prefix.
      root = "";
    } else {
      root = base;
    }
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    url = `${root}${normalizedPath}`;
  }
  if (!query) return url;
  const params = new URLSearchParams();
  Object.entries(query).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") return;
    params.set(key, String(value));
  });
  const qs = params.toString();
  return qs ? `${url}${url.includes("?") ? "&" : "?"}${qs}` : url;
}

/** Resolve a backend-provided link (download_url, pagination next, ...) for the browser. */
export function resolveBackendUrl(raw: string): string {
  if (/^https?:\/\//i.test(raw)) return raw;
  if (raw.startsWith("/api/")) {
    // When API_BASE points at another origin, backend-relative /api links must follow it.
    if (/^https?:\/\//i.test(API_BASE)) {
      try {
        return `${new URL(API_BASE).origin}${raw}`;
      } catch {
        return raw;
      }
    }
    return raw;
  }
  if (raw.startsWith("/")) {
    // Relative to origin; API_BASE normally mirrors /api/v1 through the proxy.
    return raw;
  }
  return `${API_BASE}/${raw}`;
}

export function toQueryParams(obj: Record<string, QueryValue | undefined>): QueryParams {
  return obj;
}

/* -------------------------------------------------------------------------- */
/* Error parsing                                                              */
/* -------------------------------------------------------------------------- */

function numberHeader(value: string | null): number | undefined {
  if (!value) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

async function errorFromResponse(response: Response): Promise<ApiError> {
  let payload: unknown = null;
  const text = await response.text().catch(() => "");
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  const retryAfter = numberHeader(response.headers.get("Retry-After"));
  const envelope =
    payload && typeof payload === "object" && "error" in payload
      ? (payload as { error: Record<string, unknown> }).error
      : null;

  if (envelope && typeof envelope === "object") {
    const code = typeof envelope.code === "string" ? envelope.code : `http_${response.status}`;
    const message = typeof envelope.message === "string" ? envelope.message : code;
    const details = envelope.details ?? null;
    const reqId = typeof envelope.request_id === "string" ? envelope.request_id : undefined;
    return new ApiError({
      status: response.status,
      code,
      message,
      details,
      requestId: reqId,
      retryAfter: retryAfter ?? numberFromDetails(details, "retry_after"),
    });
  }

  if (payload && typeof payload === "object" && "detail" in payload) {
    const record = payload as Record<string, unknown>;
    const code = typeof record.code === "string" ? record.code : `http_${response.status}`;
    const msg = typeof record.detail === "string" ? record.detail : code;
    return new ApiError({ status: response.status, code, message: msg, retryAfter });
  }

  return new ApiError({
    status: response.status || 0,
    code: response.status ? `http_${response.status}` : "network_error",
    message: response.statusText || "Request failed",
    retryAfter,
  });
}

function numberFromDetails(details: unknown, key: string): number | undefined {
  if (details && typeof details === "object" && key in details) {
    const value = (details as Record<string, unknown>)[key];
    if (typeof value === "number") return value;
    if (typeof value === "string" && Number.isFinite(Number(value))) return Number(value);
  }
  return undefined;
}

/* -------------------------------------------------------------------------- */
/* Refresh single-flight                                                      */
/* -------------------------------------------------------------------------- */

let refreshPromise: Promise<string> | null = null;

async function performRefresh(): Promise<string> {
  const session = getSession();
  if (!session?.refresh) {
    throw new ApiError({ status: 401, code: "session_expired", message: "No refresh token." });
  }
  let response: Response;
  try {
    response = await fetch(buildUrl("/auth/token/refresh/"), {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ refresh: session.refresh }),
    });
  } catch (cause) {
    throw new NetworkError(cause);
  }
  if (!response.ok) {
    const error = await errorFromResponse(response);
    if (response.status === 401 || response.status === 403) clearSession();
    throw error;
  }
  const data = (await response.json()) as RefreshResponse;
  const current = getSession() ?? session;
  const updated: Session = {
    access: data.access,
    refresh: data.refresh || current.refresh,
    user: current.user,
  };
  saveSession(updated);
  return updated.access;
}

/** Single-flight refresh shared by every concurrent 401 handler. */
export function refreshAccessToken(): Promise<string> {
  if (!refreshPromise) {
    refreshPromise = performRefresh().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

/* -------------------------------------------------------------------------- */
/* Core request                                                               */
/* -------------------------------------------------------------------------- */

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  formData?: FormData;
  query?: QueryParams;
  /** "none" skips Authorization entirely (public/auth endpoints). Defaults to "session". */
  auth?: "session" | "none";
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Adds an Idempotency-Key header. Pass true to generate one automatically. */
  idempotency?: boolean | string;
}

async function doFetch(path: string, options: RequestOptions, access?: string): Promise<Response> {
  const { method = "GET", body, formData, query, headers = {}, signal } = options;
  const finalHeaders: Record<string, string> = { Accept: "application/json", ...headers };
  if (access) finalHeaders.Authorization = `Bearer ${access}`;
  if (typeof options.idempotency === "string" && options.idempotency) {
    finalHeaders["Idempotency-Key"] = options.idempotency;
  } else if (options.idempotency) {
    finalHeaders["Idempotency-Key"] = newKey();
  }

  let payload: BodyInit | undefined;
  if (formData) {
    payload = formData;
  } else if (body !== undefined) {
    finalHeaders["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  try {
    return await fetch(buildUrl(path, query), {
      method,
      headers: finalHeaders,
      body: payload,
      signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new NetworkError(cause);
  }
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const useAuth = (options.auth ?? "session") === "session";
  const session = useAuth ? getSession() : null;
  // Resolve a generated idempotency key once so a 401 refresh retry reuses the same key.
  const requestOptions: RequestOptions =
    options.idempotency === true ? { ...options, idempotency: newKey() } : options;
  let response = await doFetch(path, requestOptions, session?.access);

  if (response.status === 401 && useAuth && session?.refresh) {
    try {
      const access = await refreshAccessToken();
      response = await doFetch(path, requestOptions, access);
    } catch (error) {
      if (error instanceof ApiError || error instanceof NetworkError) throw error;
      throw await errorFromResponse(response);
    }
  }

  if (!response.ok) {
    throw await errorFromResponse(response);
  }

  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }
  const text = await response.text();
  return (text ? text : undefined) as T;
}

/** Upload a raw chunk using multipart/form-data (field name: chunk). */
export async function uploadChunk(
  uploadPath: string,
  index: number,
  chunk: Blob,
  filename: string,
): Promise<unknown> {
  const form = new FormData();
  form.append("chunk", chunk, filename);
  return apiFetch<unknown>(`${uploadPath}${index}/`, { method: "PUT", formData: form });
}

/** Fetch a Protected download (report export, support attachment) as a Blob. */
export async function apiDownload(path: string): Promise<Blob> {
  const session = getSession();
  let response = await doFetch(path, { method: "GET", headers: { Accept: "*/*" } }, session?.access);
  if (response.status === 401 && session?.refresh) {
    const access = await refreshAccessToken();
    response = await doFetch(path, { method: "GET", headers: { Accept: "*/*" } }, access);
  }
  if (!response.ok) throw await errorFromResponse(response);
  return response.blob();
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename || "download";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

/* -------------------------------------------------------------------------- */
/* Persian error messages & field errors                                      */
/* -------------------------------------------------------------------------- */

const ERROR_MESSAGES: Record<string, string> = {
  validation_error: "برخی از ورودی‌ها معتبر نیستند. موارد مشخص‌شده را بررسی کنید.",
  invalid: "مقدار واردشده معتبر نیست.",
  unauthorized: "برای ادامه باید وارد حساب خود شوید.",
  not_authenticated: "برای ادامه باید وارد حساب خود شوید.",
  authentication_failed: "نام کاربری، رمز عبور یا کد تأیید نادرست است.",
  token_not_valid: "نشست شما منقضی شده است؛ لطفاً دوباره وارد شوید.",
  session_expired: "نشست شما منقضی شده است؛ لطفاً دوباره وارد شوید.",
  permission_denied: "شما مجوز دسترسی به این عملیات را ندارید.",
  forbidden: "شما مجوز دسترسی به این عملیات را ندارید.",
  not_found: "مورد درخواستی پیدا نشد یا به آن دسترسی ندارید.",
  method_not_allowed: "این عملیات برای این آدرس مجاز نیست.",
  throttled: "تعداد درخواست‌ها زیاد بود؛ کمی بعد دوباره تلاش کنید.",
  rate_limited: "تعداد درخواست‌ها زیاد بود؛ کمی بعد دوباره تلاش کنید.",
  otp_cooldown: "درخواست کد تأیید زودهنگام است؛ لطفاً کمی صبر کنید.",
  otp_rate_limited: "تعداد تلاش‌های تأیید زیاد بود؛ لطفاً کمی بعد دوباره تلاش کنید.",
  invalid_otp: "کد تأیید نادرست یا منقضی شده است.",
  otp_unavailable: "کد تأیید معتبر نیست یا منقضی شده است؛ دوباره درخواست دهید.",
  sms_unavailable:
    "ارسال پیامک تأیید در این محیط غیرفعال است؛ ورود مشتری بدون سرویس پیامک واقعی ممکن نیست.",
  otp_delivery_unavailable:
    "ارسال پیامک تأیید در این محیط غیرفعال است؛ ورود مشتری بدون سرویس پیامک واقعی ممکن نیست.",
  account_inactive: "این حساب غیرفعال است.",
  account_locked: "این حساب موقتاً قفل شده است.",
  credit_unavailable:
    "اعتبار مشتری در تنظیمات فعلی غیرفعال است (fail-closed). تا فعال‌سازی رسمی سیاست اعتبار، امکان استفاده وجود ندارد.",
  payment_gateway_unavailable:
    "درگاه پرداخت آنلاین در این نسخه غیرفعال است؛ پرداخت‌ها فقط به‌صورت ثبت دستی توسط کارشناس پشتیبانی می‌شود.",
  guest_order_disabled: "ثبت سفارش مهمان غیرفعال است؛ لطفاً ابتدا وارد شوید.",
  guest_ordering_disabled: "ثبت سفارش مهمان غیرفعال است؛ لطفاً ابتدا وارد شوید.",
  export_format_unavailable:
    "خروجی XLSX/PDF هنوز فعال نیست؛ در حال حاضر فقط خروجی CSV در دسترس است.",
  idempotency_key_required: "کلید یکتای درخواست الزامی است.",
  idempotency_key_invalid: "کلید یکتای درخواست معتبر نیست.",
  idempotency_conflict: "این درخواست قبلاً با داده‌های متفاوتی ثبت شده است؛ صفحه را تازه کنید.",
  state_conflict: "وضعیت فعلی اجازه این عملیات را نمی‌دهد؛ صفحه را تازه کنید.",
  conflict: "این عملیات با وضعیت فعلی رکورد سازگار نیست؛ صفحه را تازه کنید.",
  invalid_transition: "تغییر وضعیت انتخاب‌شده از وضعیت فعلی مجاز نیست.",
  quote_expired: "اعتبار این پیش‌فاکتور به پایان رسیده است.",
  quote_not_acceptable: "این پیش‌فاکتور در وضعیت قابل پذیرش نیست.",
  upload_session_expired: "نشست بارگذاری منقضی شده است؛ دوباره شروع کنید.",
  upload_incomplete: "هنوز همه بخش‌های فایل بارگذاری نشده‌اند.",
  checksum_mismatch: "چکسام فایل با مقدار مورد انتظار مطابقت ندارد.",
};

function faNumber(value: number): string {
  try {
    return new Intl.NumberFormat("fa-IR").format(value);
  } catch {
    return String(value);
  }
}

export function faErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const known = ERROR_MESSAGES[error.code];
    if (known) {
      if ((error.code === "otp_cooldown" || error.code === "otp_rate_limited" || error.code === "throttled" || error.code === "rate_limited") && error.retryAfter) {
        const seconds = faNumber(Math.ceil(error.retryAfter));
        return `${known} (${seconds} ثانیه)`;
      }
      return known;
    }
    if (error.status === 401) return ERROR_MESSAGES.unauthorized;
    if (error.status === 403) return ERROR_MESSAGES.permission_denied;
    if (error.status === 404) return ERROR_MESSAGES.not_found;
    if (error.status === 429) {
      return error.retryAfter
        ? `تعداد درخواست‌ها زیاد بود؛ ${faNumber(Math.ceil(error.retryAfter))} ثانیه دیگر تلاش کنید.`
        : ERROR_MESSAGES.throttled;
    }
    if (error.status >= 500) return "خطای داخلی سرور رخ داد؛ کمی بعد دوباره تلاش کنید.";
    if (error.message) return error.message;
    return "درخواست ناموفق بود.";
  }
  if (error instanceof NetworkError) {
    return "ارتباط با سرور برقرار نشد. اتصال شبکه یا سرویس API را بررسی کنید.";
  }
  if (error instanceof Error && error.message) return error.message;
  return "خطای ناشناخته رخ داد.";
}

/** Extract field-level error messages from a validation error envelope. */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError)) return {};
  const details = error.details;
  if (!details || typeof details !== "object") return {};
  const source =
    "fields" in details && details.fields && typeof details.fields === "object"
      ? (details.fields as Record<string, unknown>)
      : (details as Record<string, unknown>);
  const result: Record<string, string> = {};
  Object.entries(source).forEach(([key, value]) => {
    if (key === "retry_after" || key === "request_id") return;
    if (typeof value === "string") result[key] = value;
    else if (Array.isArray(value) && value.length > 0) result[key] = String(value[0]);
    else if (value && typeof value === "object") {
      const first = Object.values(value as Record<string, unknown>)[0];
      if (first) result[key] = String(first);
    }
  });
  return result;
}

export function isApiError(error: unknown, code?: string): error is ApiError {
  return error instanceof ApiError && (code === undefined || error.code === code);
}
