"use client";
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import contract from "@/lib/contract.json";
import { api } from "@/lib/api";
import { type Operation, type Row, blocked } from "@/lib/domain";
import { fa, title } from "@/lib/fa";
type Field = {
  type?: string;
  model?: string;
  format?: string;
  required?: boolean;
  enum?: string[];
  pattern?: string;
  minimum?: number;
  maximum?: number;
  maxLength?: number;
  minLength?: number;
  oneOf?: Field[];
  default?: unknown;
};
const models = contract.models as Record<string, Record<string, Field>>;
function fields(name: string) {
  return Object.entries(models[name] || {}).map(
    ([k, v]) => [k, v.oneOf?.length ? { ...v, ...v.oneOf[0] } : v] as const,
  );
}
function initialText(f: Field, value: unknown) {
  if (
    f.format === "date-time" &&
    typeof value === "string" &&
    Number.isFinite(Date.parse(value))
  ) {
    const d = new Date(value);
    return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16);
  }
  return typeof value === "object" && value !== null
    ? JSON.stringify(value)
    : String(value ?? "");
}
function Inputs({
  model,
  prefix = "",
  fixed = {},
  initial = {},
}: {
  model: string;
  prefix?: string;
  fixed?: Row;
  initial?: Row;
}) {
  return fields(model).map(([k, f]) => {
    if (k === "request_id" || fixed[k] != null) return null;
    const name = prefix + k;
    const val = initial[k] ?? f.default;
    const props = {
      name,
      required: f.required && !prefix,
      defaultValue: initialText(f, val),
    };
    const label =
      fa(k) +
      (k.endsWith("_toman") ? " (تومان)" : "") +
      (f.required ? " *" : "");
    if (f.model) {
      const nested =
        typeof initial[k] === "object" && initial[k] !== null
          ? (initial[k] as Row)
          : {};
      return (
        <fieldset key={k}>
          <legend>{label}</legend>
          <Inputs model={f.model} prefix={name + "."} initial={nested} />
        </fieldset>
      );
    }
    const options = f.enum || (f.type === "boolean" ? ["true", "false"] : null);
    return (
      <label key={k}>
        {label}
        {options ? (
          <select {...props}>
            <option value="">انتخاب کنید</option>
            {options.map((v) => (
              <option key={v} value={v}>
                {v === "true" ? "بله" : v === "false" ? "خیر" : fa(v)}
              </option>
            ))}
          </select>
        ) : f.format === "binary" ? (
          <input type="file" name={name} required={f.required} />
        ) : !f.type || ["array", "object"].includes(f.type) ? (
          <textarea
            {...props}
            dir="ltr"
            placeholder={f.type === "array" ? "JSON [ … ]" : "JSON { … }"}
          />
        ) : f.type === "string" && (f.maxLength || 0) > 500 ? (
          <textarea
            {...props}
            minLength={f.minLength}
            maxLength={f.maxLength}
          />
        ) : (
          <input
            {...props}
            type={
              f.type === "integer"
                ? "number"
                : f.format === "date-time"
                  ? "datetime-local"
                  : ["date", "email"].includes(f.format || "")
                    ? f.format
                    : "text"
            }
            min={f.minimum}
            max={f.maximum}
            maxLength={f.maxLength}
            minLength={f.minLength}
            pattern={
              f.format === "uuid"
                ? "[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
                : f.pattern
            }
            placeholder={f.format === "uuid" ? "UUID" : undefined}
            dir="auto"
          />
        )}
      </label>
    );
  });
}
function collect(model: string, data: FormData, prefix = ""): Row {
  const result: Row = {};
  for (const [k, f] of fields(model)) {
    const name = prefix + k;
    if (f.model) {
      const inner = collect(f.model, data, name + ".");
      if (Object.keys(inner).length) result[k] = inner;
      continue;
    }
    const v = data.get(name);
    if (!v || typeof v !== "string") continue;
    if (f.type === "integer" && !Number.isSafeInteger(Number(v)))
      throw Error("عدد خارج از محدوده امن است.");
    result[k] =
      f.type === "boolean"
        ? v === "true"
        : f.type === "integer"
          ? Number(v)
          : f.format === "date-time"
            ? new Date(v).toISOString()
            : !f.type || ["array", "object"].includes(f.type)
              ? JSON.parse(v)
              : v;
  }
  return result;
}
export function Action({
  op,
  path,
  fixed = {},
  initial = {},
  label,
  onSuccess,
  context,
}: {
  op: Operation;
  path: string;
  fixed?: Row;
  initial?: Row;
  label?: string;
  onSuccess?: (r: Row) => void;
  context?: React.ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null),
    intent = useRef({ body: "", key: "" });
  const [busy, set] = useState(false),
    [error, show] = useState(""),
    [toast, notify] = useState(false);
  const client = useQueryClient();
  const text =
    label ||
    (op.method === "DELETE"
      ? "حذف"
      : op.method === "PATCH"
        ? "ویرایش"
        : title(op.path));
  if (blocked(path, op.method)) return null;
  return (
    <>
      <button
        className={op.method === "DELETE" ? "danger" : "secondary"}
        onClick={() => {
          show("");
          dialog.current?.showModal();
        }}
      >
        {text}
      </button>
      {toast && (
        <div role="status" className="toast">
          عملیات با موفقیت انجام شد.
        </div>
      )}
      <dialog
        ref={dialog}
        aria-label={text}
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <form
          className="stack"
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            set(true);
            show("");
            const form = e.currentTarget;
            try {
              const data = new FormData(form),
                payload = { ...collect(op.model, data), ...fixed };
              const body = JSON.stringify(payload);
              if (!intent.current.key || intent.current.body !== body)
                intent.current = { body, key: crypto.randomUUID() };
              const key = intent.current.key;
              if (models[op.model]?.request_id) payload.request_id = key;
              const r = await api(
                path,
                op.method,
                op.model === "SupportAttachmentUploadRequest" ? data : payload,
                key,
              );
              intent.current = { body: "", key: "" };
              form.reset();
              dialog.current?.close();
              notify(true);
              setTimeout(() => notify(false), 3500);
              await client.invalidateQueries();
              onSuccess?.(r);
            } catch (err) {
              show(
                err instanceof SyntaxError
                  ? "ساختار JSON معتبر نیست."
                  : (err as Error).message,
              );
            } finally {
              set(false);
            }
          }}
        >
          <div className="between">
            <h2>{text}</h2>
            <button
              type="button"
              disabled={busy}
              className="icon"
              aria-label="بستن"
              onClick={() => dialog.current?.close()}
            >
              <X />
            </button>
          </div>
          {context}
          {op.method === "DELETE" && <p>حذف این مورد را تأیید می‌کنید؟</p>}
          {Object.entries(fixed).map(([k, v]) => (
            <small key={k}>
              {fa(k)}: <bdi>{String(v)}</bdi>
            </small>
          ))}
          <Inputs model={op.model} fixed={fixed} initial={initial} />
          {error && <p role="alert">{error}</p>}
          <button disabled={busy}>
            {busy ? "در حال ارسال…" : "تأیید و ثبت"}
          </button>
        </form>
      </dialog>
    </>
  );
}
