"use client";
import Link from "next/link";
import Image from "next/image";
import { useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  ArrowUpLeft,
  Search,
  Printer,
} from "lucide-react";
import { useRead } from "@/lib/api";
import { available, number, type Models } from "@/lib/domain";
import { State } from "./State";
type Page<T> = {
  results: T[];
  count: number;
  next: string | null;
  previous: string | null;
};
type Product = Models["PublicProductList"];
function useCategories() {
  return useRead<Page<Models["PublicCategory"]>>("catalog/categories/");
}
export function Media({ image }: { image?: Models["PublicImage"] }) {
  return image && /^https?:\/\//.test(image.url) ? (
    <div
      className="photo"
      role="img"
      aria-label={image.alt_text || "تصویر محصول"}
      style={{ backgroundImage: `url(${JSON.stringify(image.url)})` }}
    />
  ) : (
    <div className="photo placeholder">
      <Printer size={54} strokeWidth={1} />
    </div>
  );
}
export function Stock({ item }: { item: Product }) {
  return (
    <span
      className={
        "badge " + (!available(item.availability_status) ? "warn" : "")
      }
    >
      {item.availability_status_display}
    </span>
  );
}
function Cards({ items }: { items: Product[] }) {
  return (
    <div className="grid">
      {items.map((p) => (
        <Link className="card product" key={p.id} href={"/catalog/" + p.id}>
          <Media image={p.primary_image} />
          <div className="between">
            <h3>{p.name}</h3>
            <Stock item={p} />
          </div>
          <p>{p.short_description}</p>
        </Link>
      ))}
    </div>
  );
}
const featured = new Set(["paper_office", "book_publishing", "packaging_box", "mug_tableware"]);
const covers = new Map([
  ["paper_office", "cards"],
  ["packaging_box", "box"],
  ["mug_tableware", "mug"],
  ["book_publishing", "magazine"],
  ["wide_format_advertising", "banner"],
  ["promotional_gifts", "gifts"],
  ["textile_apparel", "apparel"],
  ["uv_uv_dtf", "stickers"],
  ["glow_reflective", "reflective"],
  ["carpet_rug", "rug"],
  ["lanyard_bracelet", "lanyard"],
  ["digital_accessories", "cases"],
  ["engraving_industrial", "engraving"],
  ["decorative_products", "decor"],
  ["design_specialized_services", "design"],
]);
export function Showcase() {
  const groups = useCategories(),
    products = useRead<Page<Product>>("catalog/products/?ordering=-created_at");
  const categories = [...(groups.data?.results ?? [])].sort(
    (a, b) => Number(featured.has(b.code)) - Number(featured.has(a.code)),
  );
  return (
    <section className="wrap services">
      <div className="between">
        <div>
          <div className="kicker">
            <i />
            کاتالوگ چاپینو
          </div>
          <h2>چی می‌خوای چاپ کنی؟</h2>
        </div>
        <Link className="textLink" href="/catalog">
          همه محصولات <ArrowLeft size={18} />
        </Link>
      </div>
      {categories.length ? (
        <div className="photoGroups">
          {categories.map(g => (
            <Link className="photoGroup" key={g.id} href={"/catalog?category=" + g.id}>
              <div>
                <Image
                  src={`/prints/${covers.get(g.code) ?? "swatches"}.jpg`}
                  width={640}
                  height={460}
                  sizes="(max-width:740px) 44vw, (max-width:1380px) 22vw, 295px"
                  alt=""
                />
              </div>
              <strong>{g.name} <ArrowUpLeft size={18} /></strong>
            </Link>
          ))}
        </div>
      ) : (
        <State query={groups} />
      )}
      {!!products.data?.results.length && (
        <>
          <h2>تازه‌ترین محصولات</h2>
          <Cards items={products.data.results.slice(0, 3)} />
        </>
      )}
    </section>
  );
}
export function Catalog() {
  const params = useSearchParams();
  const groups = useCategories(),
    methods = useRead<Page<Models["PublicProductionMethod"]>>(
      "catalog/production-methods/",
    );
  const filter = {
    category: params.get("category") || "",
    production_method: params.get("production_method") || "",
    search: params.get("search") || "",
    ordering: params.get("ordering") || "name",
  };
  const requested = Number(params.get("page"));
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
  const filtered = Boolean(filter.search || filter.category || filter.production_method);
  const change = (name: string, value: string) => {
    const next = new URLSearchParams(window.location.search);
    next.delete("page");
    if (value.trim()) next.set(name, value.trim());
    else next.delete(name);
    window.history.pushState(null, "", `/catalog?${next}`);
  };
  const go = (number: number) => {
    change("page", String(number));
    document.querySelector(".filters")?.scrollIntoView();
  };
  const result = useRead<Page<Product>>(
    "catalog/products/?" +
      new URLSearchParams({
        ...Object.fromEntries(Object.entries(filter).filter(([, v]) => v)),
        page: String(page),
      }),
  );
  return (
    <section className="wrap">
      <div className="kicker">
        <i />
        کاتالوگ چاپینو
      </div>
      <h1>محصولات چاپی</h1>
      <form
        className="filters"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          change(
            "search",
            String(new FormData(e.currentTarget).get("search") || "").trim(),
          );
        }}
      >
        <input
          type="search"
          key={filter.search}
          defaultValue={filter.search}
          name="search"
          placeholder="جستجوی نام یا کد محصول"
          aria-label="جستجوی محصول"
        />
        <select
          aria-label="دسته‌بندی"
          value={filter.category}
          onChange={(e) => change("category", e.target.value)}
        >
          <option value="">همه دسته‌ها</option>
          {groups.data?.results.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
        <select
          aria-label="روش چاپ"
          value={filter.production_method}
          onChange={(e) => change("production_method", e.target.value)}
        >
          <option value="">همه روش‌های چاپ</option>
          {methods.data?.results.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
        <select
          aria-label="مرتب‌سازی"
          value={filter.ordering}
          onChange={(e) => change("ordering", e.target.value)}
        >
          <option value="name">نام محصول</option>
          <option value="-created_at">جدیدترین</option>
          <option value="sku">کد محصول</option>
        </select>
        <button>
          <Search size={18} /> جستجو
        </button>
        {(filtered || page > 1 || filter.ordering !== "name") && (
          <button type="button" className="secondary" onClick={() => window.history.pushState(null, "", "/catalog")}>
            پاک کردن فیلترها
          </button>
        )}
      </form>
      {result.data?.results.length ? (
        <Cards items={result.data.results} />
      ) : (
        <State query={result} empty={filtered ? "محصولی برای نمایش با این فیلترها پیدا نشد." : "هنوز محصولی در کاتالوگ منتشر نشده است."} />
      )}
      {result.data && (result.data.previous || result.data.next) && (
        <div className="line pages">
          <button disabled={!result.data.previous} onClick={() => go(page - 1)}>
            قبلی
          </button>
          {number(page)}
          <button disabled={!result.data.next} onClick={() => go(page + 1)}>
            بعدی
          </button>
        </div>
      )}
    </section>
  );
}
