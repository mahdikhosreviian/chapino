import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { FileSearch, Info } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey } from "../../api/client";
import { useDebouncedValue } from "../../api/hooks";
import type { Paginated, PublicProductList, QuoteRequest } from "../../api/types";
import { Alert, ErrorBlock, Field, LoadingBlock, Spinner } from "../../components/ui";
import { DetailTitle, ErrorNotice, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

type Mode = "product" | "service_code";

export function CustomerQuoteRequestNewPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const toast = useToast();

  const initialProduct = searchParams.get("product") ?? "";
  const [mode, setMode] = useState<Mode>(initialProduct ? "product" : "product");
  const [productId, setProductId] = useState(initialProduct);
  const [productSearch, setProductSearch] = useState("");
  const debouncedProductSearch = useDebouncedValue(productSearch, 350);
  const [serviceCode, setServiceCode] = useState("");
  const [attributesText, setAttributesText] = useState("{}");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});

  const productsQuery = useQuery<Paginated<PublicProductList>>({
    queryKey: ["public", "products", "quote-request-picker", debouncedProductSearch],
    queryFn: () =>
      apiFetch<Paginated<PublicProductList>>("/catalog/products/", {
        auth: "none",
        query: { search: debouncedProductSearch.trim() || undefined, page: 1, ordering: "name" },
      }),
    staleTime: 30_000,
  });

  const selectedProductQuery = useQuery<PublicProductList>({
    queryKey: ["public", "product", productId, "quote-request"],
    queryFn: () => apiFetch<PublicProductList>(`/catalog/products/${productId}/`, { auth: "none" }),
    enabled: Boolean(productId) && !(productsQuery.data?.results ?? []).some((p) => p.id === productId),
    staleTime: 60_000,
  });

  useEffect(() => {
    if (!initialProduct) return;
    setProductId(initialProduct);
    setMode("product");
  }, [initialProduct]);

  const mutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<QuoteRequest>("/pricing/quote-requests/", {
        method: "POST",
        body,
        idempotency: true,
      }),
    onSuccess: (data) => {
      toast.success("درخواست استعلام قیمت ثبت شد.");
      navigate(`/app/quote-requests/${data.id}`);
    },
    onError: (err) => {
      setError(err);
      setLocalErrors(fieldErrors(err));
    },
  });

  const submit = () => {
    setError(null);
    const errors: Record<string, string> = {};
    let parsedAttributes: Record<string, unknown> | undefined;

    if (mode === "product" && !productId) {
      errors.product = "یک محصول از کاتالوگ انتخاب کنید.";
    }
    if (mode === "service_code" && !serviceCode.trim()) {
      errors.service_code = "شناسه کد خدمت را وارد کنید.";
    }
    if (attributesText.trim()) {
      try {
        const parsed = JSON.parse(attributesText) as unknown;
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          errors.requested_attributes = "ویژگی‌های درخواستی باید یک شیء JSON باشد.";
        } else {
          parsedAttributes = parsed as Record<string, unknown>;
        }
      } catch {
        errors.requested_attributes = "ویژگی‌های درخواستی باید JSON معتبر باشد.";
      }
    }
    if (Object.keys(errors).length > 0) {
      setLocalErrors(errors);
      return;
    }
    setLocalErrors({});
    const body: Record<string, unknown> = {
      request_id: newKey(),
      notes: notes.trim(),
      requested_attributes: parsedAttributes ?? {},
    };
    if (mode === "product") body.product = productId;
    else body.service_code = serviceCode.trim();
    mutation.mutate(body);
  };

  const products = productsQuery.data?.results ?? [];
  const selectedMissing =
    productId && !products.some((p) => p.id === productId) ? selectedProductQuery.data : null;

  return (
    <div className="stack-lg" style={{ maxWidth: 900 }}>
      <DetailTitle
        backTo="/app/quote-requests"
        backLabel="بازگشت به درخواست‌های استعلام"
        title="ثبت درخواست استعلام قیمت"
        subtitle="محصول یا خدمت مورد نظر را مشخص کنید تا کارشناس قیمت‌گذاری پیش‌فاکتور رسمی صادر کند."
      />

      <Alert tone="info" icon={<Info size={18} />} title="قیمت‌ها فقط توسط کارشناس و در پیش‌فاکتور رسمی تعیین می‌شوند">
        در این فرم هیچ قیمتی محاسبه یا نمایش داده نمی‌شود. مشخصات فنی و توضیحات خود را وارد کنید؛ در صورت نیاز
        کارشناس برای تکمیل اطلاعات با شما تماس می‌گیرد.
      </Alert>

      <Section title="مشخصات درخواست">
        <div className="stack">
          {error ? <ErrorNotice error={error} /> : null}

          <div className="tabs" role="tablist" aria-label="نوع درخواست">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "product"}
              className={`tab ${mode === "product" ? "active" : ""}`}
              onClick={() => setMode("product")}
            >
              محصول کاتالوگ
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "service_code"}
              className={`tab ${mode === "service_code" ? "active" : ""}`}
              onClick={() => setMode("service_code")}
            >
              کد خدمت چاپ
            </button>
          </div>

          {mode === "product" ? (
            <div className="stack-sm">
              <Field
                label="جست‌وجوی محصول"
                htmlFor="qr-product-search"
                hint="نام یا کد محصول را بنویسید تا گزینه‌ها محدود شوند."
              >
                <input
                  id="qr-product-search"
                  className="input"
                  placeholder="مثلاً کارت ویزیت یا بروشور…"
                  value={productSearch}
                  onChange={(event) => setProductSearch(event.target.value)}
                />
              </Field>
              <Field
                label="محصول"
                htmlFor="qr-product"
                required
                error={localErrors.product}
                hint="فهرست از کاتالوگ عمومی چاپینو خوانده می‌شود."
              >
                <select
                  id="qr-product"
                  className={`select ${localErrors.product ? "has-error" : ""}`.trim()}
                  value={productId}
                  onChange={(event) => setProductId(event.target.value)}
                >
                  <option value="">
                    {productsQuery.isLoading ? "در حال بارگذاری محصولات…" : "انتخاب محصول…"}
                  </option>
                  {products.map((product) => (
                    <option key={product.id} value={product.id}>
                      {product.name} ({product.sku}) — {product.category?.name ?? ""}
                    </option>
                  ))}
                </select>
              </Field>
              {productsQuery.isError && (
                <ErrorBlock error={productsQuery.error} onRetry={() => void productsQuery.refetch()} />
              )}
              {selectedMissing && (
                <Alert tone="success" title="محصول انتخاب‌شده">
                  {selectedMissing.name} ({selectedMissing.sku})
                </Alert>
              )}
              {productId && !selectedMissing && !products.some((p) => p.id === productId) && selectedProductQuery.isLoading && (
                <LoadingBlock label="در حال دریافت محصول انتخاب‌شده…" />
              )}
            </div>
          ) : (
            <Field
              label="شناسه کد خدمت"
              htmlFor="qr-service-code"
              required
              error={localErrors.service_code}
              hint="فهرست عمومی کدهای خدمت در API موجود نیست؛ شناسه کد خدمت را از پشتیبانی یا پیش‌فاکتور قبلی دریافت کنید. در صورت نداشتن کد خدمت، محصول کاتالوگ را انتخاب کنید."
            >
              <input
                id="qr-service-code"
                className={`input ltr ${localErrors.service_code ? "has-error" : ""}`.trim()}
                dir="ltr"
                placeholder="UUID کد خدمت"
                value={serviceCode}
                onChange={(event) => setServiceCode(event.target.value)}
              />
            </Field>
          )}

          <Field
            label="مشخصات و ویژگی‌های درخواستی (JSON)"
            htmlFor="qr-attributes"
            error={localErrors.requested_attributes}
            hint="اختیاری؛ مثلاً ابعاد، تیراژ، جنس کاغذ یا نکات فنی. ساختار باید یک شیء JSON معتبر باشد."
          >
            <textarea
              id="qr-attributes"
              className={`textarea ${localErrors.requested_attributes ? "has-error" : ""}`.trim()}
              rows={5}
              dir="ltr"
              style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}
              value={attributesText}
              onChange={(event) => setAttributesText(event.target.value)}
            />
          </Field>

          <Field label="توضیحات" htmlFor="qr-notes" error={localErrors.notes}>
            <textarea
              id="qr-notes"
              className="textarea"
              rows={4}
              placeholder="هر توضیح دیگری که برای صدور پیش‌فاکتور لازم است…"
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
            />
          </Field>

          <div className="btn-row">
            <button type="button" className="btn btn-primary" onClick={submit} disabled={mutation.isPending}>
              {mutation.isPending ? <Spinner /> : <FileSearch size={16} />}
              ثبت درخواست استعلام
            </button>
            <Link to="/app/quote-requests" className="btn btn-ghost">
              انصراف
            </Link>
          </div>
          {mutation.isError && !Object.keys(localErrors).length && (
            <div className="small" style={{ color: "var(--danger)" }}>
              {faErrorMessage(mutation.error)}
            </div>
          )}
        </div>
      </Section>
    </div>
  );
}
