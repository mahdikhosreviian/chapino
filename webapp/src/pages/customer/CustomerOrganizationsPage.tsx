import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Building2, UsersRound } from "lucide-react";
import { apiFetch } from "../../api/client";
import { usePaginated } from "../../api/hooks";
import { formatDate, toFaDigits } from "../../api/labels";
import type { Paginated, SelfOrganization } from "../../api/types";
import {
  Alert,
  Badge,
  EmptyState,
  ErrorBlock,
  KeyValue,
  LoadingBlock,
  PageHead,
  Pagination,
} from "../../components/ui";
import { DataTable, Section, type Column } from "../../components/kit";

interface SelfOrganizationMember {
  id: string;
  organization_id: string;
  customer_id: string;
  customer_name: string;
  role_code: string;
  role_name: string;
  is_active: boolean;
  created_at: string;
}

export function CustomerOrganizationsPage() {
  const [selectedOrgId, setSelectedOrgId] = useState("");
  const [page, setPage] = useState(1);

  const orgsQuery = useQuery<Paginated<SelfOrganization>>({
    queryKey: ["customer", "organizations"],
    queryFn: () => apiFetch<Paginated<SelfOrganization>>("/organizations/me/", { query: { page: 1, ordering: "name" } }),
  });

  const organizations = orgsQuery.data?.results ?? [];

  useEffect(() => {
    if (!selectedOrgId && organizations.length > 0) {
      setSelectedOrgId(organizations[0].id);
    }
  }, [organizations, selectedOrgId]);

  useEffect(() => {
    setPage(1);
  }, [selectedOrgId]);

  const selectedOrg = organizations.find((org) => org.id === selectedOrgId) ?? null;

  const membersQuery = usePaginated<SelfOrganizationMember>(
    ["customer", "organization-members", selectedOrgId],
    `/organizations/me/${selectedOrgId}/members/`,
    { page, ordering: "created_at" },
    { enabled: Boolean(selectedOrgId) },
  );

  const columns: Column<SelfOrganizationMember>[] = [
    {
      key: "name",
      header: "عضو سازمان",
      render: (row) => (
        <div>
          <div className="cell-main">{row.customer_name || "—"}</div>
          <div className="cell-sub mono ltr small">{row.customer_id}</div>
        </div>
      ),
    },
    {
      key: "role",
      header: "نقش",
      render: (row) => (
        <div>
          <Badge tone="info">{row.role_name || row.role_code}</Badge>
          <div className="cell-sub mono">{row.role_code}</div>
        </div>
      ),
    },
    {
      key: "status",
      header: "وضعیت",
      render: (row) => (
        <Badge tone={row.is_active ? "success" : "neutral"} dot>
          {row.is_active ? "فعال" : "غیرفعال"}
        </Badge>
      ),
    },
    {
      key: "joined",
      header: "تاریخ عضویت",
      render: (row) => <span className="small muted">{formatDate(row.created_at)}</span>,
    },
  ];

  return (
    <div className="stack-lg">
      <PageHead
        title="سازمان‌های من"
        subtitle="سازمان‌هایی که شما عضو آن‌ها هستید و فهرست اعضای فعال هر سازمان"
      />

      <Alert tone="info" title="دسترسی فقط‌خواندنی">
        فهرست سازمان‌ها و اعضای فعال آن‌ها فقط برای مشاهده در اختیار شما قرار دارد. مدیریت اعضا، نقش‌ها و
        اطلاعات سازمان توسط کارشناسان مجاز انجام می‌شود.
      </Alert>

      {orgsQuery.isLoading ? (
        <LoadingBlock />
      ) : orgsQuery.isError ? (
        <ErrorBlock error={orgsQuery.error} onRetry={() => void orgsQuery.refetch()} />
      ) : organizations.length === 0 ? (
        <div className="panel">
          <EmptyState
            icon={Building2}
            title="عضویت در سازمانی ثبت نشده است"
            description="اگر حساب شما به یک سازمان متصل باشد، اطلاعات آن در این بخش نمایش داده می‌شود. برای اتصال با پشتیبانی تماس بگیرید."
          />
        </div>
      ) : (
        <div className="split-2">
          <Section title="سازمان‌ها" subtitle="سازمان‌های مرتبط با حساب شما">
            <div className="stack-sm">
              {organizations.map((org) => {
                const active = org.id === selectedOrgId;
                return (
                  <button
                    key={org.id}
                    type="button"
                    className="quick-link"
                    onClick={() => setSelectedOrgId(org.id)}
                    style={{
                      textAlign: "inherit",
                      borderColor: active ? "var(--ink)" : undefined,
                      boxShadow: active ? "var(--shadow-offset-sm)" : undefined,
                    }}
                  >
                    <span className="quick-link-icon" style={{ background: "var(--teal-soft)" }}>
                      <Building2 size={17} />
                    </span>
                    <span style={{ flex: 1 }}>
                      <strong>{org.name}</strong>
                      <span className="small muted" style={{ display: "block", marginTop: 3 }}>
                        {org.legal_name || "—"}
                        {org.phone ? ` · ${org.phone}` : ""}
                      </span>
                    </span>
                    <Badge tone={org.is_active ? "success" : "neutral"} dot>
                      {org.is_active ? "فعال" : "غیرفعال"}
                    </Badge>
                  </button>
                );
              })}
            </div>
          </Section>

          <Section
            title={selectedOrg ? `اعضای ${selectedOrg.name}` : "اعضای سازمان"}
            subtitle={
              selectedOrg
                ? `تعداد اعضای فعال: ${toFaDigits(membersQuery.data?.count ?? 0)}`
                : "یک سازمان را انتخاب کنید"
            }
          >
            {selectedOrg ? (
              <div className="stack">
                <KeyValue
                  columns={2}
                  items={[
                    { label: "نام سازمان", value: selectedOrg.name },
                    { label: "نام حقوقی", value: selectedOrg.legal_name || "—" },
                    { label: "تلفن", value: <span className="mono">{selectedOrg.phone || "—"}</span> },
                    { label: "ایمیل", value: <span className="ltr">{selectedOrg.email || "—"}</span> },
                    { label: "نشانی", value: selectedOrg.address || "—" },
                    { label: "تاریخ ایجاد", value: formatDate(selectedOrg.created_at) },
                  ]}
                />
                {membersQuery.isLoading ? (
                  <LoadingBlock />
                ) : membersQuery.isError ? (
                  <ErrorBlock error={membersQuery.error} onRetry={() => void membersQuery.refetch()} />
                ) : (membersQuery.data?.results ?? []).length === 0 ? (
                  <EmptyState
                    icon={UsersRound}
                    title="عضو فعالی یافت نشد"
                    description="در حال حاضر عضو فعالی برای این سازمان قابل نمایش نیست."
                  />
                ) : (
                  <>
                    <DataTable
                      rows={membersQuery.data?.results ?? []}
                      columns={columns}
                      rowKey={(row) => row.id}
                    />
                    <Pagination
                      page={page}
                      count={membersQuery.data?.count}
                      hasNext={Boolean(membersQuery.data?.next)}
                      hasPrevious={Boolean(membersQuery.data?.previous) || page > 1}
                      onPage={setPage}
                    />
                  </>
                )}
              </div>
            ) : (
              <EmptyState title="سازمانی انتخاب نشده است" />
            )}
          </Section>
        </div>
      )}
    </div>
  );
}
