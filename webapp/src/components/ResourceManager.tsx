import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Plus, RefreshCw, Search } from "lucide-react";
import {
  apiFetch,
  faErrorMessage,
  fieldErrors,
  newKey,
  type QueryParams,
} from "../api/client";
import { extractItems, totalCount, useListResult } from "../api/hooks";
import { toFaDigits } from "../api/labels";
import { useAuth } from "../auth/AuthContext";
import { Alert, ConfirmDialog, EmptyState, ErrorBlock, Field, IconTextButton, LoadingBlock, Modal, Pagination, Spinner } from "./ui";
import { DataTable, ErrorNotice, ReasonDialog, useDebounced, type Column } from "./kit";
import { initialFormValues, parseFormFields, type FormInputValues } from "./formUtils";
import { useToast } from "./toast";
import type { Paginated } from "../api/types";

/* -------------------------------------------------------------------------- */
/* Configuration types                                                        */
/* -------------------------------------------------------------------------- */

export interface FieldOption {
  value: string;
  label: string;
}

export interface FieldOptionsSource {
  path: string;
  valueKey?: string;
  /** Dot paths are supported, e.g. "user.username". */
  labelKey?: string;
  /** Join several dot-path labels with spaces, e.g. first and last name. */
  labelKeys?: string[];
  /** Optional secondary label, e.g. code. */
  hintKey?: string;
  query?: QueryParams;
}

export interface FormField {
  name: string;
  label: string;
  type?: "text" | "textarea" | "number" | "checkbox" | "select" | "date" | "datetime" | "json" | "password";
  required?: boolean;
  options?: FieldOption[];
  optionsFrom?: FieldOptionsSource;
  placeholder?: string;
  hint?: string;
  span?: 1 | 2;
  min?: number;
  max?: number;
  step?: number;
  defaultValue?: unknown;
  createOnly?: boolean;
  editOnly?: boolean;
  integer?: boolean;
}

export interface ResourceActionForm<T> {
  title: string;
  description?: string | ((row: T) => string);
  fields: FormField[];
  submitLabel?: string;
  /** Auto-inject `request_id: newKey()` (default true). */
  withRequestId?: boolean;
  submit: (
    row: T,
    body: Record<string, unknown>,
    values: Record<string, string | boolean>,
  ) => Promise<unknown>;
}

export interface ResourceAction<T> {
  label: string;
  tone?: "soft" | "danger" | "ghost";
  permission?: string;
  visible?: (row: T) => boolean;
  confirm?: {
    title: string;
    message: string | ((row: T) => string);
    confirmLabel?: string;
    danger?: boolean;
    withReason?: boolean;
    reasonLabel?: string;
    reasonRequired?: boolean;
  };
  /** Open a multi-field modal for this row action instead of a confirm dialog. */
  form?: ResourceActionForm<T>;
  /** Custom synchronous handler (e.g. opening a bespoke dialog). Skips the default run/toast flow. */
  onSelect?: (row: T) => void;
  run: (row: T, ctx: { reason?: string }) => Promise<unknown>;
  successMessage?: string;
}

export interface ResourceConfig<T> {
  title: string;
  description?: string;
  /** Collection endpoint ending with a slash, e.g. "/pricing/admin/service-codes/". */
  path: string;
  queryKey: string;
  columns: Column<T>[];
  fields?: FormField[];
  editFields?: FormField[];
  create?: boolean;
  edit?: boolean;
  remove?: boolean;
  createLabel?: string;
  searchable?: boolean;
  searchPlaceholder?: string;
  createPermission?: string;
  editPermission?: string;
  deletePermission?: string;
  rowActions?: ResourceAction<T>[];
  detailPath?: (row: T) => string;
  detailLabel?: string;
  idKey?: string;
  withRequestId?: boolean;
  transformCreate?: (body: Record<string, unknown>, values: Record<string, unknown>) => Record<string, unknown>;
  transformUpdate?: (body: Record<string, unknown>, values: Record<string, unknown>) => Record<string, unknown>;
  emptyTitle?: string;
  emptyDescription?: string;
  extraToolbar?: ReactNode;
  onChanged?: () => void;
  defaultParams?: Record<string, string | number | null | undefined>;
}

/* -------------------------------------------------------------------------- */
/* Form helpers                                                               */
/* -------------------------------------------------------------------------- */

function initialValues(fields: FormField[], record: Record<string, unknown> | null): FormInputValues {
  return initialFormValues(fields, record);
}

function parseFields(
  fields: FormField[],
  values: FormInputValues,
  options: { initial?: FormInputValues | null; allowClear?: boolean } = {},
): { body: Record<string, unknown>; errors: Record<string, string> } {
  return parseFormFields(fields, values, options);
}

function readPath(row: Record<string, unknown>, path: string): unknown {
  if (!path.includes(".")) return row[path];
  return path.split(".").reduce<unknown>((current, key) => {
    if (current && typeof current === "object") return (current as Record<string, unknown>)[key];
    return undefined;
  }, row);
}

function parseOptions(
  data: Paginated<Record<string, unknown>> | Record<string, unknown>[] | undefined,
  source: FieldOptionsSource,
): FieldOption[] {
  const valueKey = source.valueKey ?? "id";
  return extractItems(data).map((row) => {
    const value = readPath(row, valueKey);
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
      rawLabel = readPath(row, source.labelKey ?? "name") ?? row.name ?? row.label ?? row.title ?? value;
    }
    const hint = source.hintKey ? readPath(row, source.hintKey) : undefined;
    return {
      value: value === null || value === undefined ? "" : String(value),
      label: `${String(rawLabel ?? value)}${hint ? ` — ${String(hint)}` : ""}`,
    };
  });
}

function DynamicField({
  field,
  value,
  error,
  onChange,
  idPrefix,
}: {
  field: FormField;
  value: string | boolean | undefined;
  error?: string;
  onChange: (name: string, value: string | boolean) => void;
  idPrefix: string;
}) {
  const id = `${idPrefix}-${field.name}`;

  const optionsQuery = useQuery<Paginated<Record<string, unknown>> | Record<string, unknown>[]>({
    queryKey: [
      "resource-options",
      field.optionsFrom?.path,
      field.optionsFrom?.query,
      field.optionsFrom?.valueKey,
      field.optionsFrom?.labelKey,
      field.optionsFrom?.labelKeys,
      field.optionsFrom?.hintKey,
    ],
    queryFn: () =>
      apiFetch<Paginated<Record<string, unknown>> | Record<string, unknown>[]>(field.optionsFrom!.path, {
        query: field.optionsFrom!.query,
      }),
    enabled: Boolean(field.optionsFrom),
    staleTime: 60_000,
  });

  const options: FieldOption[] = field.optionsFrom
    ? parseOptions(optionsQuery.data, field.optionsFrom)
    : field.options ?? [];

  const wrapperClass = field.span === 2 && field.type !== "checkbox" ? "span-2" : "";

  if (field.type === "checkbox") {
    return (
      <div className={`field ${wrapperClass}`.trim()} style={{ justifyContent: "flex-end" }}>
        <label className="checkbox-row" htmlFor={id}>
          <input
            id={id}
            type="checkbox"
            checked={Boolean(value)}
            onChange={(event) => onChange(field.name, event.target.checked)}
          />
          <span>{field.label}</span>
        </label>
        {field.hint && <span className="field-hint">{field.hint}</span>}
        {error && <span className="field-error">{error}</span>}
      </div>
    );
  }

  return (
    <Field label={field.label} htmlFor={id} required={field.required} hint={field.hint} error={error} className={wrapperClass}>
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
      ) : field.type === "select" ? (
        <select
          id={id}
          className={`select ${error ? "has-error" : ""}`.trim()}
          value={String(value ?? "")}
          onChange={(event) => onChange(field.name, event.target.value)}
        >
          <option value="">
            {field.optionsFrom && optionsQuery.isLoading
              ? "در حال بارگذاری گزینه‌ها…"
              : field.required
                ? "انتخاب کنید…"
                : "— انتخاب نشده —"}
          </option>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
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

function ResourceFormModal({
  open,
  title,
  fields,
  initial,
  allowClear = false,
  submitLabel,
  loading,
  error,
  fieldErrors: serverErrors,
  onClose,
  onSubmit,
}: {
  open: boolean;
  title: string;
  fields: FormField[];
  initial: FormInputValues;
  allowClear?: boolean;
  submitLabel: string;
  loading: boolean;
  error: unknown;
  fieldErrors: Record<string, string>;
  onClose: () => void;
  onSubmit: (values: FormInputValues) => void;
}) {
  const [values, setValues] = useState<FormInputValues>(initial);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (open) {
      setValues(initial);
      setLocalErrors({});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const handleChange = (name: string, value: string | boolean) => {
    setValues((prev) => ({ ...prev, [name]: value }));
    if (localErrors[name]) setLocalErrors((prev) => ({ ...prev, [name]: "" }));
  };

  const handleSubmit = () => {
    const { errors } = parseFields(fields, values, { initial, allowClear });
    if (Object.keys(errors).length > 0) {
      setLocalErrors(errors);
      return;
    }
    onSubmit(values);
  };

  return (
    <Modal
      open={open}
      title={title}
      onClose={onClose}
      size="lg"
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={loading}>
            انصراف
          </button>
          <button type="button" className="btn btn-primary" onClick={handleSubmit} disabled={loading}>
            {loading && <Spinner />}
            {submitLabel}
          </button>
        </>
      }
    >
      <div className="stack">
        {error ? <ErrorNotice error={error} /> : null}
        <div className="form-grid">
          {fields.map((field) => (
            <DynamicField
              key={field.name}
              field={field}
              value={values[field.name]}
              error={localErrors[field.name] || serverErrors[field.name]}
              onChange={handleChange}
              idPrefix="resource-form"
            />
          ))}
        </div>
      </div>
    </Modal>
  );
}

/* -------------------------------------------------------------------------- */
/* ResourceManager                                                            */
/* -------------------------------------------------------------------------- */

export function ResourceManager<T extends Record<string, unknown>>({
  config,
  params: extraParams,
}: {
  config: ResourceConfig<T>;
  params?: Record<string, string | number | null | undefined>;
}) {
  const { hasPermission } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounced(search);
  const [createOpen, setCreateOpen] = useState(false);
  const [editRow, setEditRow] = useState<T | null>(null);
  const [deleteRow, setDeleteRow] = useState<T | null>(null);
  const [pendingAction, setPendingAction] = useState<{ action: ResourceAction<T>; row: T } | null>(null);
  const [pendingFormAction, setPendingFormAction] = useState<{ action: ResourceAction<T>; row: T } | null>(null);
  const [actionFormError, setActionFormError] = useState<unknown>(null);
  const [actionFieldErrors, setActionFieldErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  const [formError, setFormError] = useState<unknown>(null);
  const [formFieldErrors, setFormFieldErrors] = useState<Record<string, string>>({});
  const [formBusy, setFormBusy] = useState(false);

  const idKey = config.idKey ?? "id";

  useEffect(() => {
    setPage(1);
  }, [debouncedSearch, config.queryKey]);

  const query = useListResult<T>(
    ["resource", config.queryKey],
    config.path,
    {
      ...(config.defaultParams ?? {}),
      ...(extraParams ?? {}),
      search: debouncedSearch.trim() || undefined,
      page,
    },
    { enabled: config.searchable !== false || true },
  );

  const rows = useMemo(() => extractItems<T>(query.data), [query.data]);
  const count = totalCount<T>(query.data);
  const hasNext = Boolean(query.data && !Array.isArray(query.data) && query.data.next);
  const hasPrevious = Boolean(query.data && !Array.isArray(query.data) && query.data.previous) || page > 1;

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["resource", config.queryKey] });
    config.onChanged?.();
  };

  const createFields = (config.fields ?? []).filter((field) => !field.editOnly);
  const editFields = (config.editFields ?? config.fields ?? []).filter((field) => !field.createOnly);

  const canCreate =
    Boolean(config.create && createFields.length > 0) &&
    (!config.createPermission || hasPermission(config.createPermission));
  const canEdit =
    Boolean(config.edit && editFields.length > 0) &&
    (!config.editPermission || hasPermission(config.editPermission));
  const canDelete =
    Boolean(config.remove) && (!config.deletePermission || hasPermission(config.deletePermission));

  const visibleActions = (row: T) =>
    (config.rowActions ?? []).filter(
      (action) => (!action.permission || hasPermission(action.permission)) && (!action.visible || action.visible(row)),
    );

  const hasAnyRowControls = canEdit || canDelete || (config.rowActions ?? []).length > 0 || Boolean(config.detailPath);
  const columns = useMemo<Column<T>[]>(() => {
    if (!hasAnyRowControls) return config.columns;
    return [
      ...config.columns,
      {
        key: "__actions",
        header: "عملیات",
        render: (row) => (
          <div className="btn-row" style={{ flexWrap: "wrap", gap: 6 }}>
            {config.detailPath && (
              <Link to={config.detailPath(row)} className="btn btn-sm btn-soft">
                {config.detailLabel ?? "مشاهده"}
              </Link>
            )}
            {visibleActions(row).map((action) => (
              <button
                key={action.label}
                type="button"
                className={`btn btn-sm ${action.tone === "danger" ? "btn-ghost" : action.tone === "ghost" ? "btn-ghost" : "btn-soft"}`}
                onClick={() => {
                  if (action.onSelect) {
                    action.onSelect(row);
                  } else if (action.form) {
                    setActionFormError(null);
                    setActionFieldErrors({});
                    setPendingFormAction({ action, row });
                  } else if (action.confirm) setPendingAction({ action, row });
                  else void executeAction(action, row);
                }}
                disabled={busy === `${action.label}-${String(row[idKey])}`}
              >
                {action.label}
              </button>
            ))}
            {canEdit && (
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                onClick={() => {
                  setFormError(null);
                  setFormFieldErrors({});
                  setEditRow(row);
                }}
              >
                ویرایش
              </button>
            )}
            {canDelete && (
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setDeleteRow(row)}>
                حذف
              </button>
            )}
          </div>
        ),
      },
    ];
  }, [config, canEdit, canDelete, hasAnyRowControls, busy, idKey, hasPermission]);

  const executeAction = async (action: ResourceAction<T>, row: T, reason?: string) => {
    const key = `${action.label}-${String(row[idKey])}`;
    setBusy(key);
    try {
      await action.run(row, { reason });
      toast.success(action.successMessage ?? "عملیات با موفقیت انجام شد.");
      setPendingAction(null);
      await refresh();
    } catch (error) {
      toast.error(faErrorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  const submitFormAction = async (
    action: ResourceAction<T>,
    row: T,
    values: Record<string, string | boolean>,
  ) => {
    if (!action.form) return;
    const { body: parsed } = parseFields(action.form.fields, values);
    let body: Record<string, unknown> = parsed;
    if (action.form.withRequestId !== false) body = { request_id: newKey(), ...body };
    const key = `${action.label}-${String(row[idKey])}`;
    setBusy(key);
    setActionFormError(null);
    setActionFieldErrors({});
    try {
      await action.form.submit(row, body, values);
      toast.success(action.successMessage ?? "عملیات با موفقیت انجام شد.");
      setPendingFormAction(null);
      await refresh();
    } catch (error) {
      setActionFormError(error);
      setActionFieldErrors(fieldErrors(error));
      toast.error(faErrorMessage(error));
    } finally {
      setBusy(null);
    }
  };

  const createValues = initialValues(createFields, null);
  const editRecord = editRow ? initialValues(editFields, editRow) : {};

  const submitCreate = async (values: FormInputValues) => {
    const { body: parsed } = parseFields(createFields, values);
    let body: Record<string, unknown> = parsed;
    if (config.withRequestId !== false) body = { request_id: newKey(), ...body };
    if (config.transformCreate) body = config.transformCreate(body, values);
    setFormBusy(true);
    setFormError(null);
    setFormFieldErrors({});
    try {
      await apiFetch(config.path, { method: "POST", body, idempotency: true });
      toast.success("با موفقیت ثبت شد.");
      setCreateOpen(false);
      await refresh();
    } catch (error) {
      setFormError(error);
      setFormFieldErrors(fieldErrors(error));
    } finally {
      setFormBusy(false);
    }
  };

  const submitEdit = async (values: FormInputValues) => {
    if (!editRow) return;
    const { body: parsed } = parseFields(editFields, values, { initial: editRecord, allowClear: true });
    let body: Record<string, unknown> = parsed;
    if (config.withRequestId !== false) body = { request_id: newKey(), ...body };
    if (config.transformUpdate) body = config.transformUpdate(body, values);
    setFormBusy(true);
    setFormError(null);
    setFormFieldErrors({});
    try {
      await apiFetch(`${config.path}${String(editRow[idKey])}/`, { method: "PATCH", body, idempotency: true });
      toast.success("تغییرات ذخیره شد.");
      setEditRow(null);
      await refresh();
    } catch (error) {
      setFormError(error);
      setFormFieldErrors(fieldErrors(error));
    } finally {
      setFormBusy(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteRow) return;
    setFormBusy(true);
    try {
      await apiFetch(`${config.path}${String(deleteRow[idKey])}/`, { method: "DELETE" });
      toast.success("رکورد حذف شد.");
      setDeleteRow(null);
      await refresh();
    } catch (error) {
      toast.error(faErrorMessage(error));
    } finally {
      setFormBusy(false);
    }
  };

  return (
    <div className="stack">
      {(config.title || config.description) && (
        <div className="row-between" style={{ alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
          <div>
            {config.title && <h2 className="panel-title">{config.title}</h2>}
            {config.description && <p className="panel-sub" style={{ marginTop: 4 }}>{config.description}</p>}
          </div>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-sm btn-ghost btn-icon"
              onClick={() => void refresh()}
              aria-label="تازه‌سازی"
              title="تازه‌سازی"
            >
              <RefreshCw size={15} />
            </button>
            {config.extraToolbar}
            {canCreate && (
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => {
                  setFormError(null);
                  setFormFieldErrors({});
                  setCreateOpen(true);
                }}
              >
                <Plus size={15} />
                {config.createLabel ?? "افزودن"}
              </button>
            )}
          </div>
        </div>
      )}

      {config.searchable !== false && (
        <div className="filter-bar">
          <div className="field grow">
            <label className="field-label" htmlFor={`rm-search-${config.queryKey}`}>
              جست‌وجو
            </label>
            <div className="search-input-wrap" style={{ position: "relative" }}>
              <Search
                size={15}
                style={{ position: "absolute", insetInlineStart: 12, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }}
              />
              <input
                id={`rm-search-${config.queryKey}`}
                className="input"
                style={{ paddingInlineStart: 34 }}
                placeholder={config.searchPlaceholder ?? "جست‌وجو…"}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
          </div>
        </div>
      )}

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState
          title={config.emptyTitle ?? "رکوردی ثبت نشده است"}
          description={config.emptyDescription ?? "با فیلترهای فعلی موردی برای نمایش وجود ندارد."}
          action={
            canCreate ? (
              <IconTextButton className="btn-primary btn-sm" onClick={() => setCreateOpen(true)}>
                <Plus size={15} />
                {config.createLabel ?? "افزودن"}
              </IconTextButton>
            ) : undefined
          }
        />
      ) : (
        <>
          <DataTable rows={rows} columns={columns} rowKey={(row, index) => String(row[idKey] ?? index)} />
          <Pagination
            page={page}
            count={count}
            hasNext={hasNext}
            hasPrevious={hasPrevious}
            onPage={setPage}
          />
        </>
      )}

      {createOpen && (
        <ResourceFormModal
          open={createOpen}
          title={config.createLabel ?? `افزودن — ${config.title}`}
          fields={createFields}
          initial={createValues}
          submitLabel="ثبت"
          loading={formBusy}
          error={formError}
          fieldErrors={formFieldErrors}
          onClose={() => setCreateOpen(false)}
          onSubmit={(values) => void submitCreate(values)}
        />
      )}

      {editRow && (
        <ResourceFormModal
          open={Boolean(editRow)}
          title={`ویرایش — ${config.title}`}
          fields={editFields}
          initial={editRecord}
          allowClear
          submitLabel="ذخیره تغییرات"
          loading={formBusy}
          error={formError}
          fieldErrors={formFieldErrors}
          onClose={() => setEditRow(null)}
          onSubmit={(values) => void submitEdit(values)}
        />
      )}

      <ConfirmDialog
        open={Boolean(deleteRow)}
        title="حذف رکورد"
        message="آیا از حذف این رکورد مطمئن هستید؟ این عملیات قابل بازگشت نیست و ممکن است به دلیل ارجاع‌های موجود توسط سرور رد شود."
        confirmLabel="حذف"
        danger
        loading={formBusy}
        onConfirm={() => void confirmDelete()}
        onClose={() => setDeleteRow(null)}
      />

      {pendingAction && pendingAction.action.confirm?.withReason ? (
        <ReasonDialog
          open
          title={pendingAction.action.confirm.title}
          description={
            typeof pendingAction.action.confirm.message === "function"
              ? pendingAction.action.confirm.message(pendingAction.row)
              : pendingAction.action.confirm.message
          }
          label={pendingAction.action.confirm.reasonLabel ?? "دلیل"}
          required={pendingAction.action.confirm.reasonRequired !== false}
          confirmLabel={pendingAction.action.confirm.confirmLabel ?? pendingAction.action.label}
          danger={pendingAction.action.confirm.danger}
          loading={busy === `${pendingAction.action.label}-${String(pendingAction.row[idKey])}`}
          onClose={() => setPendingAction(null)}
          onSubmit={(reason) => void executeAction(pendingAction.action, pendingAction.row, reason)}
        />
      ) : (
        <ConfirmDialog
          open={Boolean(pendingAction && pendingAction.action.confirm)}
          title={pendingAction?.action.confirm?.title ?? ""}
          message={
            pendingAction
              ? typeof pendingAction.action.confirm?.message === "function"
                ? pendingAction.action.confirm.message(pendingAction.row)
                : pendingAction.action.confirm?.message ?? ""
              : ""
          }
          confirmLabel={pendingAction?.action.confirm?.confirmLabel ?? pendingAction?.action.label}
          danger={pendingAction?.action.confirm?.danger}
          loading={Boolean(pendingAction && busy === `${pendingAction.action.label}-${String(pendingAction.row[idKey])}`)}
          onConfirm={() => {
            if (pendingAction) void executeAction(pendingAction.action, pendingAction.row);
          }}
          onClose={() => setPendingAction(null)}
        />
      )}

      {pendingFormAction && pendingFormAction.action.form && (
        <ResourceFormModal
          key={`${pendingFormAction.action.label}-${String(pendingFormAction.row[idKey])}`}
          open
          title={pendingFormAction.action.form.title}
          fields={pendingFormAction.action.form.fields}
          initial={initialValues(pendingFormAction.action.form.fields, null)}
          submitLabel={pendingFormAction.action.form.submitLabel ?? pendingFormAction.action.label}
          loading={busy === `${pendingFormAction.action.label}-${String(pendingFormAction.row[idKey])}`}
          error={actionFormError}
          fieldErrors={actionFieldErrors}
          onClose={() => setPendingFormAction(null)}
          onSubmit={(values) => void submitFormAction(pendingFormAction.action, pendingFormAction.row, values)}
        />
      )}
    </div>
  );
}

/** A simple alert used on list pages to describe API behavior honestly. */
export function ListNotice({ children }: { children: ReactNode }) {
  return <Alert tone="info">{children}</Alert>;
}

/** Helper to render an entity id compactly with Persian digits. */
export function IdChip({ value }: { value: string | number | null | undefined }) {
  if (value === null || value === undefined || value === "") return <span className="muted">—</span>;
  const text = String(value);
  const short = text.length > 12 ? `${text.slice(0, 8)}…` : text;
  return (
    <span className="mono small" title={text}>
      {toFaDigits(short)}
    </span>
  );
}
