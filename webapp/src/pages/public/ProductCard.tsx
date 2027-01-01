import { Link } from "react-router-dom";
import { ArrowLeft, Layers } from "lucide-react";
import type { PublicImage, PublicProductList } from "../../api/types";
import { formatQty, infoFor } from "../../api/labels";
import { Badge } from "../../components/ui";

const FALLBACK_TINTS = ["var(--teal-soft)", "var(--ochre-soft)", "var(--vermilion-soft)", "var(--blue-soft)", "var(--paper-deep)"];

export function tintFor(id: string): string {
  let hash = 0;
  for (let i = 0; i < id.length; i += 1) hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  return FALLBACK_TINTS[hash % FALLBACK_TINTS.length];
}

export function resolveImageUrl(url: string): string {
  return url;
}

export function methodNames(methods: Array<Record<string, unknown>> | undefined): string[] {
  if (!methods) return [];
  return methods
    .map((method) => {
      const name = method.name ?? method.label ?? method.code;
      return typeof name === "string" ? name : "";
    })
    .filter(Boolean);
}

export function ProductMedia({
  image,
  name,
  productId,
  className = "",
}: {
  image?: PublicImage | null;
  name: string;
  productId: string;
  className?: string;
}) {
  if (image?.url) {
    return (
      <img
        src={resolveImageUrl(image.url)}
        alt={image.alt_text || name}
        loading="lazy"
        className={className}
      />
    );
  }
  return (
    <div
      className={`product-media-fallback ${className}`.trim()}
      style={{ ["--mini-bg" as string]: tintFor(productId) }}
      aria-label={name}
    >
      <span aria-hidden="true">{name.trim().slice(0, 2)}</span>
    </div>
  );
}

export function ProductCard({ product }: { product: PublicProductList }) {
  const availability = infoFor("availability", product.availability_status);
  const methods = methodNames(product.production_methods);
  return (
    <article className="product-card">
      <Link to={`/catalog/products/${product.id}`} className="product-media" aria-label={product.name}>
        <ProductMedia image={product.primary_image} name={product.name} productId={product.id} />
        <span className="product-badge">
          <Badge tone={availability.tone} dot>
            {availability.label}
          </Badge>
        </span>
      </Link>
      <div className="product-body">
        <div className="product-meta">
          <span>{product.category?.name ?? "بدون دسته"}</span>
          <span aria-hidden="true">·</span>
          <span className="mono ltr small">{product.sku}</span>
        </div>
        <h3 className="product-name">
          <Link to={`/catalog/products/${product.id}`}>{product.name}</Link>
        </h3>
        {product.short_description && <p className="product-desc">{product.short_description}</p>}
        <div className="chip-row">
          {methods.slice(0, 2).map((method) => (
            <span className="chip" key={method}>
              <Layers size={12} />
              {method}
            </span>
          ))}
          {methods.length > 2 && <span className="chip">+{formatQty(methods.length - 2)}</span>}
        </div>
        <div className="product-foot">
          <span className="small muted">قیمت پس از استعلام</span>
          <Link to={`/catalog/products/${product.id}`} className="btn btn-sm btn-soft">
            جزئیات و استعلام
            <ArrowLeft size={14} />
          </Link>
        </div>
      </div>
    </article>
  );
}

export function ProductsGridSkeleton() {
  return (
    <div className="product-grid" aria-hidden="true">
      {[0, 1, 2].map((item) => (
        <div className="product-card" key={item}>
          <div className="skeleton" style={{ aspectRatio: "4 / 3", borderRadius: 0 }} />
          <div className="product-body">
            <div className="skeleton" style={{ height: 12, width: "45%" }} />
            <div className="skeleton" style={{ height: 18, width: "80%" }} />
            <div className="skeleton" style={{ height: 12, width: "100%" }} />
            <div className="skeleton" style={{ height: 12, width: "65%" }} />
          </div>
        </div>
      ))}
    </div>
  );
}
