import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { UseQueryResult } from "@tanstack/react-query";
import { AlertCircle, ChevronLeft, Inbox, Lock } from "lucide-react";
import { ApiError, apiDownload, faErrorMessage, triggerBlobDownload } from "../api/client";
import { formatDateTime, toFaDigits } from "../api/labels";
import { Alert, EmptyState, ErrorBlock, Field, LoadingBlock, Modal, Spinner } from "./ui";
import { useToast } from "./toast";

/* -------------------------------------------------------------------------- */
/* Async query wrapper                                                        */
/* -------------------------------------------------------------------------- */

export function QueryState<T>({
  query,
  children,
  loadingLabel,
}: {
  query: UseQueryResult<T, unknown>;
  children: (data: T) => ReactNode;
  loadingLabel?: string;
}) {
  if (query.isLoading) return <LoadingBlock label={loadingLabel} />;
  if (query.isError) return <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data === undefined) return <LoadingBlock label={loadingLabel} />;
  return <>{children(query.data)}</>;
}

/* -------------------------------------------------------------------------- */
/* Generic table                                                              */
/* -------------------------------------------------------------------------- */

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  className?: string;
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  emptyTitle = "موردی ثبت نشده است",
  emptyDescription = "با فیلترهای فعلی رکوردی برای نمایش وجود ندارد.",
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T, index: number) => string;
  emptyTitle?: string;
  emptyDescription?: string;
}) {
  if (rows.length === 0) {
    return <EmptyState icon={Inbox} title={emptyTitle} description={emptyDescription} />;
  }
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} className={column.className}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={rowKey(row, index)}>
              {columns.map((column) => (
                <td key={column.key} className={column.className}>
                  {column.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Dialog with a single required reason / note                                */
/* -------------------------------------------------------------------------- */

export function ReasonDialog({
  open,
  title,
  description,
  label = "دلیل",
  placeholder,
  required = true,
  confirmLabel = "ثبت",
  danger = false,
  loading = false,
  onClose,
  onSubmit,
}: {
  open: boolean;
  title: string;
  description?: ReactNode;
  label?: string;
  placeholder?: string;
  required?: boolean;
  confirmLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onClose: () => void;
  onSubmit: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setReason("");
      setError("");
    }
  }, [open]);

  const handleSubmit = () => {
    const trimmed = reason.trim();
    if (required && !trimmed) {
      setError(`${label} را وارد کنید.`);
      return;
    }
    onSubmit(trimmed);
  };

  return (
    <Modal
      open={open}
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            انصراف
          </button>
          <button
            type="button"
            className={`btn ${danger ? "btn-accent" : "btn-primary"}`}
            onClick={handleSubmit}
            disabled={loading}
          >
            {loading && <Spinner />}
            {confirmLabel}
          </button>
        </>
      }
    >
      <div className="stack">
        {description && <div style={{ fontSize: 13.5, lineHeight: 1.9 }}>{description}</div>}
        <Field label={label} htmlFor="reason-dialog-input" required={required} error={error || undefined}>
          <textarea
            id="reason-dialog-input"
            className={`textarea ${error ? "has-error" : ""}`.trim()}
            rows={3}
            value={reason}
            placeholder={placeholder}
            onChange={(event) => {
              setReason(event.target.value);
              if (error) setError("");
            }}
          />
        </Field>
      </div>
    </Modal>
  );
}

/* -------------------------------------------------------------------------- */
/* Download helpers                                                           */
/* -------------------------------------------------------------------------- */

export function useProtectedDownload() {
  const toast = useToast();
  const [busyId, setBusyId] = useState<string | null>(null);

  const download = async (path: string, filename: string, key?: string) => {
    const id = key ?? path;
    setBusyId(id);
    try {
      const blob = await apiDownload(path);
      triggerBlobDownload(blob, filename);
      toast.success("دانلود آغاز شد.");
    } catch (error) {
      toast.error(faErrorMessage(error));
    } finally {
      setBusyId((current) => (current === id ? null : current));
    }
  };

  return { download, busyId };
}

/* -------------------------------------------------------------------------- */
/* Small visual helpers                                                       */
/* -------------------------------------------------------------------------- */

export function DetailTitle({
  backTo,
  backLabel = "بازگشت به فهرست",
  title,
  subtitle,
  badges,
  actions,
}: {
  backTo: string;
  backLabel?: string;
  title: ReactNode;
  subtitle?: ReactNode;
  badges?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="stack" style={{ marginBottom: 18 }}>
      <div>
        <Link to={backTo} className="btn btn-sm btn-ghost" style={{ marginBottom: 10 }}>
          <ChevronLeft size={15} />
          {backLabel}
        </Link>
      </div>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
            {title}
            {badges}
          </h1>
          {subtitle && <p className="page-subtitle">{subtitle}</p>}
        </div>
        {actions && <div className="btn-row">{actions}</div>}
      </div>
    </div>
  );
}

export function Section({
  title,
  subtitle,
  actions,
  children,
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel panel-pad">
      {(title || actions) && (
        <div className="panel-head">
          <div>
            {title && <h2 className="panel-title">{title}</h2>}
            {subtitle && <p className="panel-sub">{subtitle}</p>}
          </div>
          {actions && <div className="btn-row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatusMeta({ children }: { children: ReactNode }) {
  return <span className="small muted">{children}</span>;
}

export function Timestamp({ value }: { value: string | null | undefined }) {
  return <span className="small muted">{formatDateTime(value)}</span>;
}

export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  const reqId = error instanceof ApiError ? error.requestId : undefined;
  return (
    <div className="alert alert-danger" role="alert">
      <AlertCircle size={18} />
      <div style={{ flex: 1 }}>
        <div>{faErrorMessage(error)}</div>
        {reqId && <div className="small mono ltr">request: {reqId}</div>}
      </div>
    </div>
  );
}

export function LockedNotice({ children }: { children: ReactNode }) {
  return (
    <Alert tone="warn" icon={<Lock size={18} />}>
      {children}
    </Alert>
  );
}

export function Counter({ value }: { value: number }) {
  return <span className="mono">{toFaDigits(value)}</span>;
}

export function useDebounced<T>(value: T, delay = 350): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

export function parseJsonSafe<T>(text: string, fallback: T): T {
  if (!text.trim()) return fallback;
  try {
    return JSON.parse(text) as T;
  } catch {
    return fallback;
  }
}
