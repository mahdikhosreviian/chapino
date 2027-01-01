import { useState } from "react";
import { Link } from "react-router-dom";
import { Search, UsersRound } from "lucide-react";
import { usePaginated } from "../../api/hooks";
import { formatDateTime, fullName, toFaDigits } from "../../api/labels";
import type { StaffCustomer } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { ErrorBlock, LoadingBlock, PageHead, Pagination, StatusBadge, Tabs } from "../../components/ui";
import { DataTable, useDebounced, type Column } from "../../components/kit";
import { ResourceManager, type ResourceConfig } from "../../components/ResourceManager";
import { checkField, fieldFrom, selectField } from "./shared";

const GROUP_OPTIONS = [
  { value: "normal", label: "عادی" },
  { value: "permanent", label: "دائمی" },
  { value: "partner", label: "همکار" },
  { value: "wholesale", label: "عمده" },
  { value: "organizational", label: "سازمانی" },
];

export function StaffCustomersPage() {
  const { hasPermission } = useAuth();
  const [tab, setTab] = useState<"customers" | "groups">("customers");
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounced(search);
  const [customerType, setCustomerType] = useState("");
  const [groupCode, setGroupCode] = useState("");

  const query = usePaginated<StaffCustomer>(
    ["staff-customers"],
    "/customers/",
    {
      page,
      search: debouncedSearch.trim() || undefined,
      customer_type: customerType || undefined,
      group__code: groupCode || undefined,
      ordering: "-created_at",
    },
    { enabled: tab === "customers" && hasPermission("customers.view_customer") },
  );
  const rows = query.data?.results ?? [];

  const canGroups = hasPermission("customers.view_customergroup");
  const canCustomers = hasPermission("customers.view_customer");

  const groupConfig: ResourceConfig<Record<string, unknown>> = {
    title: "گروه‌های مشتری",
    description: "گروه‌های مشتری مبنای سیاست‌های قیمت‌گذاری گروهی هستند.",
    path: "/customer-groups/",
    queryKey: "customer-groups",
    withRequestId: false,
    create: true,
    edit: true,
    remove: true,
    createPermission: "customers.add_customergroup",
    editPermission: "customers.change_customergroup",
    deletePermission: "customers.delete_customergroup",
    columns: [
      { key: "code", header: "کد", render: (r) => <span className="mono">{String(r.code ?? "—")}</span> },
      { key: "name", header: "نام", render: (r) => String(r.name ?? "—") },
      { key: "desc", header: "توضیح", render: (r) => String(r.description ?? "—") },
      { key: "count", header: "تعداد مشتری", render: (r) => <span className="mono">{toFaDigits(String(r.customer_count ?? 0))}</span> },
      { key: "active", header: "فعال", render: (r) => (r.is_active ? "بله" : "خیر") },
    ],
    fields: [
      selectField("code", "کد گروه", GROUP_OPTIONS, { required: true }),
      fieldFrom("name", "نام", "text", { required: true }),
      fieldFrom("description", "توضیح", "textarea"),
      checkField("is_active", "فعال", true),
    ],
  };

  const columns: Column<StaffCustomer>[] = [
    {
      key: "name",
      header: "مشتری",
      render: (row) => (
        <Link to={`/console/customers/${row.id}`} className="strong">
          {fullName(row.user)}
        </Link>
      ),
    },
    { key: "phone", header: "تلفن", render: (row) => <span className="mono ltr">{row.user.phone_number ?? row.user.username}</span> },
    { key: "type", header: "نوع", render: (row) => <StatusBadge kind="customer_type" value={row.customer_type} dot={false} /> },
    { key: "company", header: "شرکت", render: (row) => row.company_name || "—" },
    { key: "group", header: "گروه", render: (row) => (row.group ? `${row.group.name}` : "—") },
    { key: "addresses", header: "نشانی‌ها", render: (row) => <span className="mono">{toFaDigits(row.address_count)}</span> },
    { key: "created", header: "عضویت", render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span> },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="مشتریان (CRM)"
        subtitle="پرونده مشتریان، اطلاعات حقوقی، نشانی‌ها، مخاطبان، یادداشت‌ها، برچسب‌ها، تخفیف‌ها، فعالیت‌ها و حساب اعتباری."
      />

      <Tabs
        tabs={[
          ...(canCustomers ? [{ id: "customers", label: "مشتریان", icon: UsersRound }] : []),
          ...(canGroups ? [{ id: "groups", label: "گروه‌های مشتری" }] : []),
        ]}
        active={tab}
        onChange={(next) => setTab(next as "customers" | "groups")}
      />

      {tab === "customers" && canCustomers && (
        <>
          <div className="filter-bar">
            <div className="field grow">
              <label className="field-label" htmlFor="cust-search">جست‌وجو</label>
              <div style={{ position: "relative" }}>
                <Search size={15} style={{ position: "absolute", insetInlineStart: 12, top: "50%", transform: "translateY(-50%)", opacity: 0.5 }} />
                <input
                  id="cust-search"
                  className="input"
                  style={{ paddingInlineStart: 34 }}
                  placeholder="نام، تلفن، شرکت، شناسه ملی، کد اقتصادی…"
                  value={search}
                  onChange={(event) => { setSearch(event.target.value); setPage(1); }}
                />
              </div>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="cust-type">نوع مشتری</label>
              <select id="cust-type" className="select" value={customerType} onChange={(event) => { setCustomerType(event.target.value); setPage(1); }}>
                <option value="">همه</option>
                <option value="individual">حقیقی</option>
                <option value="legal">حقوقی</option>
              </select>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="cust-group">گروه</label>
              <select id="cust-group" className="select" value={groupCode} onChange={(event) => { setGroupCode(event.target.value); setPage(1); }}>
                <option value="">همه گروه‌ها</option>
                {GROUP_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
            </div>
          </div>
          {query.isLoading ? (
            <LoadingBlock />
          ) : query.isError ? (
            <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
          ) : (
            <>
              <DataTable rows={rows} columns={columns} rowKey={(row) => row.id} emptyTitle="مشتری‌ای یافت نشد" />
              <Pagination page={page} count={query.data?.count} hasNext={Boolean(query.data?.next)} hasPrevious={Boolean(query.data?.previous) || page > 1} onPage={setPage} />
            </>
          )}
        </>
      )}

      {tab === "groups" && canGroups && <ResourceManager config={groupConfig} />}
    </div>
  );
}
