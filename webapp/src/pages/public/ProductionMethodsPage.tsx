import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Layers } from "lucide-react";
import { apiFetch } from "../../api/client";
import { extractItems } from "../../api/hooks";
import type { Paginated, PublicProductionMethod } from "../../api/types";
import { Badge, EmptyState, ErrorBlock, LoadingBlock } from "../../components/ui";

export function ProductionMethodsPage() {
  const query = useQuery<Paginated<PublicProductionMethod> | PublicProductionMethod[]>({
    queryKey: ["public", "production-methods"],
    queryFn: () => apiFetch("/catalog/production-methods/", { auth: "none" }),
    staleTime: 120_000,
  });
  const methods = extractItems(query.data);

  return (
    <div className="container" style={{ paddingTop: "clamp(26px, 4vw, 44px)" }}>
      <div className="page-head" style={{ marginBottom: 24 }}>
        <div>
          <span className="eyebrow">کاتالوگ چاپینو</span>
          <h1 className="page-title" style={{ marginTop: 8, fontSize: "clamp(26px, 3.4vw, 38px)" }}>
            روش‌های تولید
          </h1>
          <p className="page-subtitle">
            هر روش تولید، ویژگی‌های فنی و محدودیت‌های خودش را دارد. در صفحه هر محصول می‌بینید کدام روش‌ها
            برای آن قابل انتخاب‌اند.
          </p>
        </div>
        <Link to="/catalog" className="btn btn-soft btn-sm">
          مشاهده محصولات
          <ArrowLeft size={15} />
        </Link>
      </div>

      {query.isLoading ? (
        <LoadingBlock label="در حال دریافت روش‌های تولید…" />
      ) : query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : methods.length === 0 ? (
        <div className="panel">
          <EmptyState
            icon={Layers}
            title="هنوز روش تولیدی ثبت نشده است"
            description="به‌محض انتشار روش‌های تولید در کاتالوگ، این صفحه به‌روزرسانی می‌شود."
          />
        </div>
      ) : (
        <div className="grid-3">
          {methods.map((method, index) => (
            <article className="method-card" key={method.id} data-index={String(index + 1).padStart(2, "0")}>
              <div className="row-between">
                <Badge tone="outline" className="mono ltr">
                  {method.code}
                </Badge>
                <span className="mono small faint">{String(index + 1).padStart(2, "0")}</span>
              </div>
              <h3>{method.name}</h3>
              <p>{method.description || "توضیحات تکمیلی این روش تولید هنوز ثبت نشده است."}</p>
              <Link to={`/catalog?method=${method.code}`} className="btn-link small" style={{ marginTop: "auto" }}>
                محصولات سازگار با این روش
                <ArrowLeft size={13} />
              </Link>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
