import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowUpRight,
  BadgeCheck,
  Building2,
  CreditCard,
  FileCheck2,
  FileSearch,
  Layers,
  Lock,
  MessageSquareText,
  PackageCheck,
  ShieldCheck,
  Sparkles,
  Truck,
  UploadCloud,
} from "lucide-react";
import { apiFetch } from "../../api/client";
import { extractItems } from "../../api/hooks";
import type {
  Paginated,
  PublicCategory,
  PublicProductList,
  PublicProductionMethod,
} from "../../api/types";
import { Alert, Badge, EmptyState, LoadingBlock } from "../../components/ui";
import { ProductsGridSkeleton, ProductCard } from "./ProductCard";

const PROCESS_STEPS = [
  {
    n: "۰۱",
    title: "انتخاب محصول یا ثبت درخواست",
    text: "کاتالوگ و روش‌های تولید را ببینید و استعلام قیمت را با جزئیات مورد نیاز ثبت کنید.",
  },
  {
    n: "۰۲",
    title: "بررسی کارشناس و صدور پیش‌فاکتور",
    text: "کارشناس قیمت‌گذاری درخواست را بررسی می‌کند و پیش‌فاکتور رسمی با ریز اقلام صادر می‌شود.",
  },
  {
    n: "۰۳",
    title: "تأیید پیش‌فاکتور و بارگذاری فایل",
    text: "پس از پذیرش پیش‌فاکتور، سفارش ساخته می‌شود و فایل طراحی را به‌صورت بخش‌بخش و امن بارگذاری می‌کنید.",
  },
  {
    n: "۰۴",
    title: "پیش از چاپ، تولید و تحویل",
    text: "فایل بررسی و تأیید می‌شود، سپس مراحل تولید، کنترل کیفیت و تحویل را در پنل پیگیری می‌کنید.",
  },
];

export function HomePage() {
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
  const productsQuery = useQuery<Paginated<PublicProductList>>({
    queryKey: ["public", "products", "featured"],
    queryFn: () => apiFetch("/catalog/products/", { auth: "none", query: { page: 1 } }),
    staleTime: 120_000,
  });

  const categories = extractItems(categoriesQuery.data).slice(0, 8);
  const methods = extractItems(methodsQuery.data);
  const products = productsQuery.data?.results ?? [];

  return (
    <>
      <section className="hero">
        <div className="container hero-grid">
          <div>
            <span className="eyebrow">استودیوی چاپ و تولید · چاپینو</span>
            <h1 className="hero-title">
              از طرح تا چاپ،
              <br />
              با <span className="ink-mark">حسابِ دقیق</span> و مسیر شفاف.
            </h1>
            <p className="hero-lead">
              چاپینو سفارش‌های چاپ را استعلام‌محور پیش می‌برد: محصول را انتخاب می‌کنید، درخواست قیمت
              ثبت می‌کنید، پیش‌فاکتور رسمی دریافت می‌کنید و بعد مسیر فایل، پیش از چاپ، تولید و تحویل را
              قدم‌به‌قدم در پنل خودتان دنبال می‌کنید.
            </p>
            <div className="hero-cta">
              <Link to="/catalog" className="btn btn-primary btn-lg">
                دیدن کاتالوگ محصولات
                <ArrowLeft size={17} />
              </Link>
              <Link to="/app/quote-requests/new" className="btn btn-lg btn-ghost">
                <FileSearch size={17} />
                ثبت درخواست استعلام قیمت
              </Link>
            </div>
            <div className="hero-facts">
              <span className="fact-chip">
                <Truck size={14} color="var(--ochre)" />
                ارسال رایگان در کرمان
              </span>
              <span className="fact-chip">
                <BadgeCheck size={14} color="var(--teal)" />
                قیمت‌گذاری فقط با پیش‌فاکتور رسمی
              </span>
              <span className="fact-chip">
                <ShieldCheck size={14} color="var(--teal)" />
                پیگیری کامل سفارش و فایل
              </span>
              <span className="fact-chip">
                <Lock size={14} color="var(--vermilion)" />
                سفارش مهمان غیرفعال است
              </span>
            </div>
          </div>

          <div className="hero-art" aria-hidden="true">
            <div className="press-sheet-back" />
            <div className="press-sheet">
              <div className="sheet-head">
                <span>CHAPINO PRESS PROOF</span>
                <span>NO. ۰۱ / ۱۴۰۵</span>
              </div>
              <div className="registration-mark reg-1">
                <span />
              </div>
              <div className="registration-mark reg-2">
                <span />
              </div>
              <div className="sheet-poster">
                <div className="sheet-poster-title">
                  چاپِ
                  <br />
                  خوب، از
                  <br />
                  فایلِ خوب.
                </div>
                <div className="sheet-poster-sub">PREPRESS · PRINT · FINISHING</div>
              </div>
              <div className="sheet-foot">
                <div className="color-bars">
                  <span style={{ background: "#d3462c" }} />
                  <span style={{ background: "#d39422" }} />
                  <span style={{ background: "#0d6a60" }} />
                  <span style={{ background: "#141f1c" }} />
                </div>
                <div className="sheet-barcode" />
              </div>
            </div>
            <div className="proof-ticket proof-ticket-1">
              <FileCheck2 size={20} />
              <div>
                <div className="proof-ticket-title">پیش‌فاکتور رسمی</div>
                <div className="proof-ticket-sub">با ریز اقلام و مبلغ نهایی</div>
              </div>
            </div>
            <div className="proof-ticket proof-ticket-2">
              <PackageCheck size={20} />
              <div>
                <div className="proof-ticket-title">پیگیری تا تحویل</div>
                <div className="proof-ticket-sub">پیش از چاپ، تولید، ارسال</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="shipping-section" aria-labelledby="kerman-free-shipping-title">
        <div className="container">
          <div className="shipping-banner">
            <div className="shipping-banner-icon" aria-hidden="true">
              <Truck size={26} />
            </div>
            <div className="shipping-banner-copy">
              <span className="eyebrow">اطلاعیه ارسال</span>
              <h2 id="kerman-free-shipping-title">ارسال تمامی سفارش‌ها در کرمان رایگان است</h2>
              <p>هزینه ارسال سفارش‌هایی که مقصدشان کرمان است از مشتری دریافت نمی‌شود.</p>
            </div>
            <div className="shipping-banner-stamp" aria-hidden="true">
              <span>KERMAN</span>
              <strong>ارسال رایگان</strong>
              <span>FREE SHIPPING</span>
            </div>
          </div>
        </div>
      </section>

      {(categories.length > 0 || categoriesQuery.isLoading || categoriesQuery.isError) && (
        <section className="section" style={{ paddingTop: 0 }}>
          <div className="container">
            <div className="section-head">
              <div>
                <span className="eyebrow">دسته‌بندی‌ها</span>
                <h2 className="section-title">از کجا شروع می‌کنید؟</h2>
              </div>
              <Link to="/catalog" className="btn btn-ghost btn-sm">
                همه محصولات
                <ArrowLeft size={15} />
              </Link>
            </div>
            {categoriesQuery.isLoading ? (
              <LoadingBlock label="در حال دریافت دسته‌بندی‌ها…" />
            ) : categoriesQuery.isError ? (
              <Alert tone="warn" title="دریافت دسته‌بندی‌ها ممکن نشد">
                در حال حاضر اتصال به کاتالوگ برقرار نشد. می‌توانید بعداً دوباره تلاش کنید یا مستقیم درخواست
                استعلام ثبت کنید.
              </Alert>
            ) : (
              <div className="grid-4">
                {categories.map((category) => (
                  <Link
                    key={category.id}
                    to={`/catalog?category=${category.id}`}
                    className="category-tile"
                  >
                    <div>
                      <span className="category-tile-name">{category.name}</span>
                      <span className="category-tile-code">{category.code}</span>
                    </div>
                    <span className="tile-arrow">
                      <ArrowLeft size={15} />
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      <section className="section" style={{ paddingTop: 12 }}>
        <div className="container">
          <div className="section-head">
            <div>
              <span className="eyebrow">۰۱ — کاتالوگ</span>
              <h2 className="section-title">محصولات منتخب چاپینو</h2>
              <p className="section-sub">
                هر محصول ویژگی‌ها، روش‌های تولید و گزینه‌های قابل انتخاب خودش را دارد. قیمت‌ها وابسته به
                مشخصات سفارش، پس از بررسی کارشناس اعلام می‌شود.
              </p>
            </div>
            <Link to="/catalog" className="btn btn-soft btn-sm">
              مشاهده کل کاتالوگ
              <ArrowLeft size={15} />
            </Link>
          </div>
          {productsQuery.isLoading ? (
            <ProductsGridSkeleton />
          ) : productsQuery.isError ? (
            <Alert tone="warn" title="کاتالوگ در دسترس نیست">
              دریافت محصولات از سرور ممکن نشد. لطفاً از اجرای سرویس API مطمئن شوید و دوباره تلاش کنید.
            </Alert>
          ) : products.length === 0 ? (
            <div className="panel">
              <EmptyState
                icon={Sparkles}
                title="هنوز محصول منتشرشده‌ای وجود ندارد"
                description="کاتالوگ فعلاً خالی است. می‌توانید درخواست استعلام قیمت سفارشی ثبت کنید تا کارشناس با شما هماهنگ کند."
                action={
                  <Link to="/app/quote-requests/new" className="btn btn-primary btn-sm">
                    ثبت درخواست استعلام
                  </Link>
                }
              />
            </div>
          ) : (
            <div className="product-grid">
              {products.slice(0, 6).map((product) => (
                <ProductCard key={product.id} product={product} />
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="section">
        <div className="container">
          <div className="section-head">
            <div>
              <span className="eyebrow">۰۲ — روش‌های تولید</span>
              <h2 className="section-title">هر طرح، روش چاپ مناسب خودش را دارد</h2>
              <p className="section-sub">
                روش‌های تولید فعال چاپینو از کاتالوگ رسمی خوانده می‌شوند و در انتخاب ویژگی‌های هر محصول
                نقش دارند.
              </p>
            </div>
            <Link to="/production-methods" className="btn btn-ghost btn-sm">
              جزئیات روش‌های تولید
              <ArrowLeft size={15} />
            </Link>
          </div>
          {methodsQuery.isLoading ? (
            <LoadingBlock label="در حال دریافت روش‌های تولید…" />
          ) : methods.length === 0 ? (
            <Alert tone="info" title="روش تولیدی ثبت نشده است">
              هنوز روش تولید فعالی در کاتالوگ وجود ندارد.
            </Alert>
          ) : (
            <div className="grid-3">
              {methods.slice(0, 3).map((method, index) => (
                <article className="method-card" key={method.id} data-index={String(index + 1).padStart(2, "0")}>
                  <Badge tone="outline" className="mono ltr" dot={false}>
                    {method.code}
                  </Badge>
                  <h3>{method.name}</h3>
                  <p>{method.description || "توضیحات این روش تولید به‌زودی تکمیل می‌شود."}</p>
                  <Link
                    to={`/catalog?method=${method.code}`}
                    className="btn-link small"
                    style={{ marginTop: "auto" }}
                  >
                    محصولات با این روش
                    <ArrowLeft size={13} />
                  </Link>
                </article>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="section" style={{ paddingTop: 20 }}>
        <div className="container">
          <div className="section-head">
            <div>
              <span className="eyebrow">۰۳ — مسیر سفارش</span>
              <h2 className="section-title">چهار قدم روشن تا تحویل سفارش</h2>
            </div>
          </div>
          <div className="process-grid">
            {PROCESS_STEPS.map((step) => (
              <div className="process-step" key={step.n}>
                <div className="process-num">{step.n}</div>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 24 }}>
        <div className="container">
          <div className="transparency">
            <span className="eyebrow" style={{ color: "var(--ochre)" }}>
              شفافیت سامانه
            </span>
            <h2 style={{ marginTop: 10 }}>هر قابلیتی که فعال نیست، صریح گفته می‌شود.</h2>
            <p className="transparency-lead">
              این رابط کاربری فقط رفتار واقعی API چاپینو را نمایش می‌دهد؛ هیچ پرداخت، پیامک، ایمیل یا
              تراکنش واقعی شبیه‌سازی نمی‌شود و قابلیت‌های وابسته به سیاست‌های تأییدنشده بسته می‌مانند.
            </p>
            <div className="transparency-grid">
              <div className="transparency-item">
                <Lock size={19} />
                <strong>سفارش مهمان غیرفعال است</strong>
                <span>برای ثبت استعلام و سفارش باید با شماره موبایل خود وارد شوید.</span>
              </div>
              <div className="transparency-item">
                <FileCheck2 size={19} />
                <strong>قیمت فقط با پیش‌فاکتور</strong>
                <span>هیچ قیمتی حدس زده نمی‌شود؛ اعداد فقط از پیش‌فاکتور صادرشده می‌آیند.</span>
              </div>
              <div className="transparency-item">
                <CreditCard size={19} />
                <strong>پرداخت آنلاین فعال نیست</strong>
                <span>درگاه پرداخت واقعی متصل نشده؛ ثبت پرداخت فقط دستی و توسط کارکنان مجاز است.</span>
              </div>
              <div className="transparency-item">
                <MessageSquareText size={19} />
                <strong>پیامک و ایمیل غیرفعال‌اند</strong>
                <span>اعلان‌های درون‌برنامه‌ای فعال‌اند؛ تحویل پیامک/ایمیل تا اتصال سرویس واقعی انجام نمی‌شود.</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 16 }}>
        <div className="container">
          <div className="hard-card panel-pad" style={{ display: "grid", gap: 18 }}>
            <div className="row-between">
              <div>
                <span className="eyebrow">شروع سریع</span>
                <h2 className="section-title" style={{ fontSize: "clamp(22px, 2.6vw, 30px)" }}>
                  آماده‌اید سفارش چاپی خود را دقیق‌تر شروع کنید؟
                </h2>
                <p className="section-sub">
                  اگر محصول مشخصی در کاتالوگ پیدا نکردید، درخواست استعلام سفارشی ثبت کنید؛ کارشناس
                  چاپینو درخواست را بررسی می‌کند.
                </p>
              </div>
              <div className="btn-row">
                <Link to="/catalog" className="btn btn-primary">
                  انتخاب از کاتالوگ
                  <ArrowLeft size={16} />
                </Link>
                <Link to="/app/support/new" className="btn btn-ghost">
                  <Building2 size={16} />
                  گفت‌وگو با پشتیبانی
                </Link>
              </div>
            </div>
            <div className="row small muted" style={{ gap: 18 }}>
              <span className="row" style={{ gap: 6 }}>
                <UploadCloud size={15} />
                بارگذاری امن فایل به‌صورت بخش‌بخش
              </span>
              <span className="row" style={{ gap: 6 }}>
                <Layers size={15} />
                تأیید فایل قبل از تولید
              </span>
              <span className="row" style={{ gap: 6 }}>
                <ArrowUpRight size={15} />
                پیگیری کامل وضعیت سفارش
              </span>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
