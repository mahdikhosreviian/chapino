import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  FileText,
  Layers,
  ListTree,
  MessageSquareText,
  ShieldCheck,
} from "lucide-react";
import { apiFetch } from "../../api/client";
import { infoFor } from "../../api/labels";
import type { PublicProductDetail } from "../../api/types";
import {
  Alert,
  Badge,
  ErrorBlock,
  JsonDetails,
  LoadingBlock,
} from "../../components/ui";
import { ProductMedia, resolveImageUrl, tintFor } from "./ProductCard";

export function ProductPage() {
  const { id } = useParams<{ id: string }>();
  const [activeImage, setActiveImage] = useState(0);

  const productQuery = useQuery<PublicProductDetail>({
    queryKey: ["public", "product", id],
    queryFn: () => apiFetch(`/catalog/products/${id}/`, { auth: "none" }),
    enabled: Boolean(id),
  });

  if (productQuery.isLoading) {
    return (
      <div className="container" style={{ paddingBlock: 40 }}>
        <LoadingBlock label="در حال دریافت جزئیات محصول…" />
      </div>
    );
  }

  if (productQuery.isError || !productQuery.data) {
    return (
      <div className="container" style={{ paddingBlock: 40, maxWidth: 760 }}>
        <ErrorBlock error={productQuery.error} onRetry={() => void productQuery.refetch()} />
        <div style={{ marginTop: 16 }}>
          <Link to="/catalog" className="btn btn-soft btn-sm">
            <ArrowRight size={15} />
            بازگشت به کاتالوگ
          </Link>
        </div>
      </div>
    );
  }

  const product = productQuery.data;
  const availability = infoFor("availability", product.availability_status);
  const images = product.images ?? [];
  const shownImage = images[activeImage] ?? product.primary_image ?? null;
  const methodItems = product.production_methods ?? [];
  const optionGroups = product.option_groups ?? [];
  const variants = product.variants ?? [];
  const documents = product.documents ?? [];
  const attributes = product.attributes ?? [];

  return (
    <div className="container" style={{ paddingTop: "clamp(22px, 3vw, 36px)" }}>
      <nav className="small muted row" style={{ gap: 6, marginBottom: 18 }} aria-label="مسیر صفحه">
        <Link to="/">خانه</Link>
        <span aria-hidden="true">/</span>
        <Link to="/catalog">کاتالوگ</Link>
        <span aria-hidden="true">/</span>
        <span>{product.name}</span>
      </nav>

      <div className="pd-grid">
        <div>
          <div className="pd-gallery-main">
            <ProductMedia image={shownImage} name={product.name} productId={product.id} />
          </div>
          {images.length > 1 && (
            <div className="pd-thumbs" role="tablist" aria-label="تصاویر محصول">
              {images.map((image, index) => (
                <button
                  key={image.id}
                  type="button"
                  className={`pd-thumb ${index === activeImage ? "active" : ""}`}
                  onClick={() => setActiveImage(index)}
                  aria-label={`تصویر ${index + 1}`}
                  aria-pressed={index === activeImage}
                >
                  <img src={resolveImageUrl(image.url)} alt={image.alt_text || `${product.name} ${index + 1}`} />
                </button>
              ))}
            </div>
          )}
          <div
            className="panel panel-pad"
            style={{
              marginTop: 16,
              background: tintFor(product.id),
              borderColor: "transparent",
            }}
          >
            <div className="row" style={{ gap: 8 }}>
              <ShieldCheck size={17} />
              <span className="small">
                <strong>ثبت سفارش مستقیم فعال نیست.</strong> قیمت هر سفارش بر اساس مشخصات و روش تولید، با
                پیش‌فاکتور رسمی اعلام می‌شود.
              </span>
            </div>
          </div>
        </div>

        <div className="stack">
          <div>
            <div className="row" style={{ gap: 8 }}>
              <Badge tone={availability.tone} dot>
                {availability.label}
              </Badge>
              <Badge tone="outline">{product.category?.name ?? "بدون دسته"}</Badge>
              <span className="small muted mono ltr">{product.sku}</span>
            </div>
            <h1 className="pd-title">{product.name}</h1>
            {product.short_description && (
              <p className="hero-lead" style={{ marginTop: 12, fontSize: 15 }}>
                {product.short_description}
              </p>
            )}
          </div>

          {methodItems.length > 0 && (
            <div>
              <div className="pd-section-title">
                <Layers size={16} />
                روش‌های تولید قابل استفاده
              </div>
              <div className="chip-row">
                {methodItems.map((method, index) => (
                  <span className="chip" key={String(method.id ?? index)}>
                    {String(method.name ?? method.label ?? method.code ?? "روش تولید")}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="btn-row">
            <Link to={`/app/quote-requests/new?product=${product.id}`} className="btn btn-accent btn-lg">
              ثبت درخواست استعلام قیمت
            </Link>
            <Link to="/app/support/new" className="btn btn-ghost">
              <MessageSquareText size={16} />
              پرسش از پشتیبانی
            </Link>
          </div>
          <p className="small muted">
            برای ثبت درخواست باید وارد حساب مشتری شوید. پس از ثبت، کارشناس قیمت‌گذاری درخواست را بررسی
            و پیش‌فاکتور رسمی صادر می‌کند.
          </p>

          {product.description && (
            <div className="panel panel-pad">
              <div className="pd-section-title">درباره این محصول</div>
              <p style={{ fontSize: 13.5, lineHeight: 2.05, color: "var(--ink-soft)", whiteSpace: "pre-line" }}>
                {product.description}
              </p>
            </div>
          )}

          {attributes.length > 0 && (
            <div className="panel panel-pad">
              <div className="pd-section-title">ویژگی‌های قابل انتخاب در استعلام</div>
              <table className="attr-table">
                <tbody>
                  {attributes.map((attribute) => (
                    <tr key={attribute.id}>
                      <td>
                        {attribute.label}
                        {attribute.is_required && (
                          <span style={{ color: "var(--vermilion)" }} aria-label="الزامی">
                            {" "}
                            *
                          </span>
                        )}
                        <div className="small faint ltr mono">{attribute.code}</div>
                      </td>
                      <td>
                        {attribute.data_type_display || attribute.data_type}
                        {attribute.unit ? ` · ${attribute.unit}` : ""}
                        {attribute.is_required && <Badge tone="warn" className="small">الزامی</Badge>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="small muted" style={{ marginTop: 10 }}>
                مقادیر دقیق ویژگی‌ها را هنگام ثبت درخواست استعلام وارد کنید تا کارشناس بتواند قیمت را
                دقیق محاسبه کند.
              </p>
            </div>
          )}

          {optionGroups.length > 0 && (
            <div className="panel panel-pad">
              <div className="pd-section-title">
                <ListTree size={16} />
                گزینه‌های سفارشی‌سازی
              </div>
              <div className="stack-sm">
                {optionGroups.map((group) => (
                  <details key={group.id} open={optionGroups.length === 1}>
                    <summary style={{ cursor: "pointer", fontWeight: 650, fontSize: 13.5 }}>
                      {group.name}
                    </summary>
                    <div className="stack-sm" style={{ marginTop: 10 }}>
                      {group.options.map((option) => (
                        <div key={option.id} className="note-card">
                          <div className="strong small">{option.name}</div>
                          <div className="chip-row" style={{ marginTop: 6 }}>
                            {option.values.map((value) => (
                              <span className="chip" key={value.id}>
                                {value.name}
                              </span>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  </details>
                ))}
              </div>
            </div>
          )}

          {variants.length > 0 && (
            <div className="panel panel-pad">
              <div className="pd-section-title">تنوع‌ها</div>
              <div className="table-wrap flush">
                <table className="table" style={{ minWidth: 320 }}>
                  <thead>
                    <tr>
                      <th>نام</th>
                      <th>کد کالا</th>
                      <th>مقادیر</th>
                    </tr>
                  </thead>
                  <tbody>
                    {variants.map((variant) => (
                      <tr key={variant.id}>
                        <td className="cell-main">{variant.name}</td>
                        <td className="mono ltr">{variant.sku}</td>
                        <td>
                          {(variant.option_values ?? [])
                            .map((item) => item.name ?? item.code ?? "")
                            .filter(Boolean)
                            .join("، ") || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {documents.length > 0 && (
            <div className="panel panel-pad">
              <div className="pd-section-title">
                <FileText size={16} />
                اسناد و راهنماها
              </div>
              <div className="stack-sm">
                {documents.map((doc) => (
                  <a
                    key={doc.id}
                    href={doc.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="category-tile"
                  >
                    <span>{doc.title}</span>
                    <span className="small muted">مشاهده فایل</span>
                  </a>
                ))}
              </div>
            </div>
          )}

          {product.availability_status !== "available" && (
            <Alert tone="warn" title="وضعیت موجودی را در نظر بگیرید">
              وضعیت فعلی این محصول «{availability.label}» است. ثبت درخواست استعلام به معنی تأیید موجودی
              یا قیمت نیست؛ کارشناس پس از بررسی پاسخ می‌دهد.
            </Alert>
          )}

          <JsonDetails value={{ id: product.id, sku: product.sku, category: product.category }} summary="نمایش شناسه فنی محصول" />
        </div>
      </div>
    </div>
  );
}
