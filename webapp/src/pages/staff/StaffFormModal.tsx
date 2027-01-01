import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { extractItems } from "../../api/hooks";
import type { Paginated } from "../../api/types";
import { Field, Modal, Spinner } from "../../components/ui";
import { ErrorNotice } from "../../components/kit";
import type { FieldOption, FormField } from "../../components/ResourceManager";
import { initialFormValues, parseFormFields, type FormInputValues } from "../../components/formUtils";
import { useToast } from "../../components/toast";

function readPath(row: Record<string, unknown>, path: string): unknown {
  if (!path.includes(".")) return row[path];
  return path.split(".").reduce<unknown>((current, key) => {
    if (current && typeof current === "object") return (current as Record<string, unknown>)[key];
    return undefined;
  }, row);
}

function OptionSelect({
  field,
  value,
  error,
  onChange,
  idPrefix,
}: {
  field: FormField;
  value: string;
  error?: string;
  onChange: (name: string, value: string) => void;
  idPrefix: string;
}) {
  const source = field.optionsFrom;
  const query = useQuery<Paginated<Record<string, unknown>> | Record<string, unknown>[]>({
    queryKey: [
      "resource-options",
      source?.path,
      source?.query,
      source?.valueKey,
      source?.labelKey,
      source?.labelKeys,
      source?.hintKey,
    ],
    queryFn: () => apiFetch(source!.path, { query: source!.query }),
    enabled: Boolean(source),
    staleTime: 60_000,
  });
  const options: FieldOption[] = useMemo(() => {
    if (!source) return field.options ?? [];
    const valueKey = source.valueKey ?? "id";
    return extractItems(query.data).map((row) => {
      const raw = readPath(row, valueKey);
      let rawLabel: unknown;
      if (source.labelKeys && source.labelKeys.length > 0) {
        rawLabel = source.labelKeys
          .map((key) => readPath(row, key))
          .filter((part) => part !== null && part !== undefined && part !== "")
          .map((part) => String(part))
          .join(" ")
          .trim();
        if (!rawLabel) rawLabel = undefined;
      }
      if (rawLabel === undefined) {
        rawLabel = readPath(row, source.labelKey ?? "name") ?? row.name ?? row.label ?? row.title ?? raw;
      }
      const hint = source.hintKey ? readPath(row, source.hintKey) : undefined;
      return {
        value: raw === null || raw === undefined ? "" : String(raw),
        label: `${String(rawLabel ?? raw)}${hint ? ` — ${String(hint)}` : ""}`,
      };
    });
  }, [source, field.options, query.data]);

  const id = `${idPrefix}-${field.name}`;
  return (
    <Field label={field.label} htmlFor={id} required={field.required} hint={field.hint} error={error} className={field.span === 2 ? "span-2" : undefined}>
      <select
        id={id}
        className={`select ${error ? "has-error" : ""}`.trim()}
        value={value}
        onChange={(event) => onChange(field.name, event.target.value)}
      >
        <option value="">
          {source && query.isLoading ? "در حال بارگذاری گزینه‌ها…" : field.required ? "انتخاب کنید…" : "— انتخاب نشده —"}
        </option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

function FieldControl({
  field,
  value,
  error,
  onChange,
  idPrefix,
}: {
  field: FormField;
  value: string | boolean;
  error?: string;
  onChange: (name: string, value: string | boolean) => void;
  idPrefix: string;
}) {
  const id = `${idPrefix}-${field.name}`;
  if (field.type === "checkbox") {
    return (
      <div className={`field ${field.span === 2 ? "span-2" : ""}`.trim()} style={{ justifyContent: "flex-end" }}>
        <label className="checkbox-row" htmlFor={id}>
          <input id={id} type="checkbox" checked={Boolean(value)} onChange={(event) => onChange(field.name, event.target.checked)} />
          <span>{field.label}</span>
        </label>
        {field.hint && <span className="field-hint">{field.hint}</span>}
        {error && <span className="field-error">{error}</span>}
      </div>
    );
  }
  if (field.type === "select") {
    return <OptionSelect field={field} value={String(value ?? "")} error={error} onChange={onChange} idPrefix={idPrefix} />;
  }
  return (
    <Field label={field.label} htmlFor={id} required={field.required} hint={field.hint} error={error} className={field.span === 2 ? "span-2" : undefined}>
      {field.type === "textarea" || field.type === "json" ? (
        <textarea
          id={id}
          className={`textarea ${error ? "has-error" : ""}`.trim()}
          rows={field.type === "json" ? 4 : 3}
          value={String(value ?? "")}
          placeholder={field.placeholder}
          onChange={(event) => onChange(field.name, event.target.value)}
          dir={field.type === "json" ? "ltr" : undefined}
          style={field.type === "json" ? { fontFamily: "var(--font-mono)", fontSize: 12 } : undefined}
        />
      ) : (
        <input
          id={id}
          className={`input ${error ? "has-error" : ""}`.trim()}
          type={
            field.type === "number"
              ? "number"
              : field.type === "date"
                ? "date"
                : field.type === "datetime"
                  ? "datetime-local"
                  : field.type === "password"
                    ? "password"
                    : "text"
          }
          value={String(value ?? "")}
          placeholder={field.placeholder}
          min={field.min}
          max={field.max}
          step={field.step}
          onChange={(event) => onChange(field.name, event.target.value)}
          dir={field.name.endsWith("_toman") || field.name === "amount_toman" ? "ltr" : undefined}
        />
      )}
    </Field>
  );
}

function initialFor(fields: FormField[], initial?: Record<string, unknown>): FormInputValues {
  return initialFormValues(fields, initial ?? null, true);
}

function parseF(
  fields: FormField[],
  values: FormInputValues,
  initial: FormInputValues | null,
  allowClear: boolean,
): { body: Record<string, unknown>; errors: Record<string, string> } {
  return parseFormFields(fields, values, { initial, allowClear });
}

export function StaffFormModal({
  open,
  title,
  description,
  fields,
  initial,
  submitLabel = "ثبت",
  withRequestId = true,
  allowClear = false,
  transform,
  onSubmit,
  onClose,
}: {
  open: boolean;
  title: string;
  description?: ReactNode;
  fields: FormField[];
  initial?: Record<string, unknown>;
  submitLabel?: string;
  withRequestId?: boolean;
  /** When true, clearing an initially filled optional field sends an explicit clear value. */
  allowClear?: boolean;
  transform?: (body: Record<string, unknown>, values: Record<string, string | boolean>) => Record<string, unknown>;
  onSubmit: (body: Record<string, unknown>, values: Record<string, string | boolean>) => Promise<unknown>;
  onClose: () => void;
}) {
  const toast = useToast();
  const [values, setValues] = useState<FormInputValues>(() => initialFor(fields, initial));
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setValues(initialFor(fields, initial));
      setLocalErrors({});
      setServerErrors({});
      setError(null);
      setBusy(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const onChange = (name: string, value: string | boolean) => {
    setValues((prev) => ({ ...prev, [name]: value }));
    if (localErrors[name]) setLocalErrors((prev) => ({ ...prev, [name]: "" }));
    if (serverErrors[name]) setServerErrors((prev) => ({ ...prev, [name]: "" }));
  };

  const handleSubmit = async () => {
    const initialValues = allowClear ? initialFor(fields, initial) : null;
    const { body: parsed, errors } = parseF(fields, values, initialValues, allowClear);
    if (Object.keys(errors).length > 0) {
      setLocalErrors(errors);
      return;
    }
    let body: Record<string, unknown> = { ...parsed };
    if (withRequestId) body = { request_id: newKey(), ...body };
    if (transform) body = transform(body, values);
    setBusy(true);
    setError(null);
    setServerErrors({});
    try {
      await onSubmit(body, values);
      onClose();
    } catch (err) {
      setError(err);
      setServerErrors(fieldErrors(err));
      toast.error(faErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title={title}
      size="lg"
      onClose={() => {
        if (!busy) onClose();
      }}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
            انصراف
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void handleSubmit()} disabled={busy}>
            {busy && <Spinner />}
            {submitLabel}
          </button>
        </>
      }
    >
      <div className="stack">
        {description ? <div className="small muted" style={{ lineHeight: 1.9 }}>{description}</div> : null}
        {error ? <ErrorNotice error={error} /> : null}
        <div className="form-grid">
          {fields.map((field) => (
            <FieldControl
              key={field.name}
              field={field}
              value={values[field.name]}
              error={localErrors[field.name] || serverErrors[field.name]}
              onChange={onChange}
              idPrefix={`staff-form-${title}`}
            />
          ))}
        </div>
      </div>
    </Modal>
  );
}
