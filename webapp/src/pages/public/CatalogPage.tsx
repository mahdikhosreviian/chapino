import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { PackageSearch, RotateCcw, Search, SlidersHorizontal } from "lucide-react";
import { apiFetch } from "../../api/client";
import { extractItems, useDebouncedValue } from "../../api/hooks";
import { optionsFor } from "../../api/labels";
import type {
  Paginated,
  PublicCategory,
  PublicProductList,
  PublicProductionMethod,
} from "../../api/types";
import {
  Alert,
  EmptyState,
  ErrorBlock,
  Field,
  Pagination,
} from "../../components/ui";
import { ProductCard, ProductsGridSkeleton } from "./ProductCard";

const ORDERING_OPTIONS = [
  { value: "-created_at", label: "جدیدترین" },
  { value: "name", label: "نام (الف تا ی)" },
  { value: "-name", label: "نام (ی تا الف)" },
  { value: "sku", label: "کد کالا" },
];

export function CatalogPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search, 350);
  const [category, setCategory] = useState(searchParams.get("category") ?? "");
  const [method, setMethod] = useState(searchParams.get("method") ?? "");
  const [availability, setAvailability] = useState("");
  const [ordering, setOrdering] = useState("-created_at");
  const [page, setPage] = useState(1);

  // Keep deep links (/catalog?category=...&method=...) in sync on navigation changes.
  useEffect(() => {
    const qCategory = searchParams.get("category") ?? "";
    const qMethod = searchParams.get("method") ?? "";
    setCategory(qCategory);
    setMethod(qMethod);
    setPage(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams.get("category"), searchParams.get("method")]);

  useEffect(() => {
    setPage(1);
  }, [debouncedSearch, category, method, availability, ordering]);

  const categoriesQuery = useQuery<Paginated<PublicCategory> | PublicCategory[]>({
    queryKey: ["public", "categories"],
    queryFn: () => apiFetch("/catalog/categories/", { auth: "none" }),
    staleTime: 120_000,
  });
  const methodsQuery = useQuery<Paginated<PublicProductionMethod> | PublicProductionMethod[]>({
    queryKey: ["public", "production-methods"],
    queryFn: () => apiFetch("/catalog/production-methods/", { auth: "none" }),
    staleTime: 120_000,
  });

  const categories = useMemo(() => extractItems(categoriesQuery.data), [categoriesQuery.data]);
  const methods = useMemo(() => extractItems(methodsQuery.data), [methodsQuery.data]);

  const params = {
    search: debouncedSearch.trim() || undefined,
    category: category || undefined,
    production_method: method || undefined,
    availability_status: availability || undefined,
    ordering: ordering || undefined,
    page,
  };

  const productsQuery = useQuery<Paginated<PublicProductList>>({
    queryKey: ["public", "products", params],
    queryFn: () => apiFetch("/catalog/products/", { auth: "none", query: params }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const products = productsQuery.data?.results ?? [];
  const hasFilters = Boolean(debouncedSearch || category || method || availability);

  const clearFilters = () => {
    setSearch("");
    setCategory("");
    setMethod("");
    setAvailability("");
    setOrdering("-created_at");
    setPage(1);
    if (searchParams.toString()) setSearchParams({}, { replace: true });
  };

  return (
    <div className="container" style={{ paddingTop: "clamp(26px, 4vw, 44px)", paddingBottom: 20 }}>
      <div className="page-head" style={{ marginBottom: 22 }}>
        <div>
          <span className="eyebrow">کاتالوگ چاپینو</span>
          <h1 className="page-title" style={{ marginTop: 8, fontSize: "clamp(26px, 3.4vw, 38px)" }}>
            محصولات چاپی را مرور کنید
          </h1>
          <p className="page-subtitle">
            جست‌وجو کنید، با دسته‌بندی و روش تولید فیلتر بزنید و برای دریافت قیمت رسمی، درخواست استعلام
            ثبت کنید. هیچ قیمتی به‌صورت حدسی نمایش داده نمی‌شود.
          </p>
        </div>
        <Link to="/app/quote-requests/new" className="btn btn-primary btn-sm">
          استعلام قیمت سفارشی
        </Link>
      </div>

      <div className="filter-bar" role="search" aria-label="فیلتر محصولات">
        <Field label="جست‌وجو" htmlFor="catalog-search" className="grow">
          <div className="search-input-wrap">
            <Search size={16} />
            <input
              id="catalog-search"
              className="input"
              placeholder="نام محصول، کد کالا یا توضیحات…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
        </Field>
        <Field label="دسته‌بندی" htmlFor="catalog-category">
          <select
            id="catalog-category"
            className="select"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          >
            <option value="">همه دسته‌ها</option>
            {categories.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="روش تولید" htmlFor="catalog-method">
          <select
            id="catalog-method"
            className="select"
            value={method}
            onChange={(event) => setMethod(event.target.value)}
          >
            <option value="">همه روش‌ها</option>
            {methods.map((item) => (
              <option key={item.id} value={item.code}>
                {item.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="وضعیت موجودی" htmlFor="catalog-availability">
          <select
            id="catalog-availability"
            className="select"
            value={availability}
            onChange={(event) => setAvailability(event.target.value)}
          >
            <option value="">همه وضعیت‌ها</option>
            {optionsFor("availability").map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="چیدمان" htmlFor="catalog-ordering" className="narrow">
          <select
            id="catalog-ordering"
            className="select"
            value={ordering}
            onChange={(event) => setOrdering(event.target.value)}
          >
            {ORDERING_OPTIONS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </Field>
        {hasFilters && (
          <button type="button" className="btn btn-sm btn-ghost" onClick={clearFilters}>
            <RotateCcw size={14} />
            پاک کردن فیلترها
          </button>
        )}
      </div>

      <div className="row-between" style={{ margin: "20px 0 14px" }}>
        <div className="row small muted" style={{ gap: 8 }}>
          <SlidersHorizontal size={15} />
          {productsQuery.data ? (
            <span>
              <span className="mono">{new Intl.NumberFormat("fa-IR").format(productsQuery.data.count)}</span>{" "}
              محصول یافت شد
            </span>
          ) : (
            <span>در حال دریافت محصولات…</span>
          )}
        </div>
        {productsQuery.isFetching && !productsQuery.isLoading && (
          <span className="small muted row" style={{ gap: 6 }}>
            <span className="loading-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            به‌روزرسانی…
          </span>
        )}
      </div>

      {productsQuery.isError ? (
        <ErrorBlock error={productsQuery.error} onRetry={() => void productsQuery.refetch()} />
      ) : productsQuery.isLoading ? (
        <ProductsGridSkeleton />
      ) : products.length === 0 ? (
        <div className="panel">
          <EmptyState
            icon={PackageSearch}
            title={hasFilters ? "محصولی با این فیلترها پیدا نشد" : "هنوز محصولی در کاتالوگ نیست"}
            description={
              hasFilters
                ? "عبارت جست‌وجو یا فیلترها را تغییر دهید. می‌توانید فیلترها را پاک کنید و دوباره ببینید."
                : "کاتالوگ فعلاً خالی است. می‌توانید درخواست استعلام قیمت سفارشی ثبت کنید."
            }
            action={
              hasFilters ? (
                <button type="button" className="btn btn-sm btn-primary" onClick={clearFilters}>
                  پاک کردن فیلترها
                </button>
              ) : (
                <Link to="/app/quote-requests/new" className="btn btn-sm btn-primary">
                  ثبت درخواست استعلام
                </Link>
              )
            }
          />
        </div>
      ) : (
        <>
          <div className="product-grid">
            {products.map((product) => (
              <ProductCard key={product.id} product={product} />
            ))}
          </div>
          <Pagination
            page={page}
            count={productsQuery.data?.count}
            hasNext={Boolean(productsQuery.data?.next)}
            hasPrevious={Boolean(productsQuery.data?.previous)}
            onPage={(nextPage) => {
              setPage(Math.max(1, nextPage));
              window.scrollTo({ top: 0, behavior: "smooth" });
            }}
          />
        </>
      )}

      {categoriesQuery.isError && (
        <div style={{ marginTop: 16 }}>
          <Alert tone="warn">دریافت فهرست دسته‌بندی‌ها برای فیلتر ممکن نشد؛ سایر فیلترها در دسترس‌اند.</Alert>
        </div>
      )}
    </div>
  );
}
