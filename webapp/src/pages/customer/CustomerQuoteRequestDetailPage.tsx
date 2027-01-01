import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ReceiptText } from "lucide-react";
import { apiFetch } from "../../api/client";
import { formatDateTime, shortId } from "../../api/labels";
import type { QuoteRequest } from "../../api/types";
import { EmptyState, KeyValue, SmartDataView, StatusBadge } from "../../components/ui";
import { DetailTitle, QueryState, Section } from "../../components/kit";

export function CustomerQuoteRequestDetailPage() {
  const { id = "" } = useParams();
  const query = useQuery<QuoteRequest>({
    queryKey: ["customer", "quote-request", id],
    queryFn: () => apiFetch(`/pricing/quote-requests/${id}/`),
    enabled: Boolean(id),
  });

  return (
    <QueryState query={query} loadingLabel="در حال دریافت درخواست استعلام…">
      {(request) => (
        <div className="stack-lg" style={{ maxWidth: 960 }}>
          <DetailTitle
            backTo="/app/quote-requests"
            backLabel="بازگشت به درخواست‌های استعلام"
            title={<span className="mono">{shortId(request.id, 12)}</span>}
            badges={<StatusBadge kind="quote_request" value={request.status} />}
            subtitle={`ثبت‌شده در ${formatDateTime(request.created_at)} — آخرین به‌روزرسانی ${formatDateTime(request.updated_at)}`}
            actions={
              request.resulting_quote_id ? (
                <Link to={`/app/quotes/${request.resulting_quote_id}`} className="btn btn-primary">
                  <ReceiptText size={16} />
                  مشاهده پیش‌فاکتور صادرشده
                </Link>
              ) : undefined
            }
          />

          <div className="split-2">
            <Section title="مشخصات درخواست">
              <KeyValue
                columns={1}
                items={[
                  { label: "شناسه درخواست", value: <span className="mono ltr">{request.id}</span> },
                  { label: "وضعیت", value: <StatusBadge kind="quote_request" value={request.status} /> },
                  { label: "شناسه محصول", value: request.product_id ? <span className="mono ltr">{request.product_id}</span> : "—" },
                  { label: "شناسه کد خدمت", value: request.service_code_id ? <span className="mono ltr">{request.service_code_id}</span> : "—" },
                  { label: "زمان بررسی", value: formatDateTime(request.reviewed_at) },
                ]}
              />
            </Section>

            <Section title="پیش‌فاکتور مرتبط">
              {request.resulting_quote_id ? (
                <EmptyState
                  icon={ReceiptText}
                  title="پیش‌فاکتور صادر شده است"
                  description="برای مشاهده اقلام، مبلغ و پذیرش پیش‌فاکتور وارد صفحه آن شوید."
                  action={
                    <Link to={`/app/quotes/${request.resulting_quote_id}`} className="btn btn-sm btn-primary">
                      مشاهده پیش‌فاکتور
                    </Link>
                  }
                />
              ) : (
                <EmptyState
                  icon={ReceiptText}
                  title="هنوز پیش‌فاکتوری صادر نشده است"
                  description={
                    request.status === "rejected"
                      ? "این درخواست رد شده است. برای جزئیات با پشتیبانی تماس بگیرید."
                      : "کارشناس قیمت‌گذاری درخواست را بررسی می‌کند و پس از صدور پیش‌فاکتور، لینک آن در این بخش نمایش داده می‌شود."
                  }
                />
              )}
            </Section>
          </div>

          <Section title="ویژگی‌های درخواستی">
            {request.requested_attributes && Object.keys(request.requested_attributes).length > 0 ? (
              <SmartDataView value={request.requested_attributes} />
            ) : (
              <EmptyState title="ویژگی خاصی ثبت نشده است" description="درخواست بدون ویژگی فنی اضافه ثبت شده است." />
            )}
          </Section>

          <Section title="توضیحات">
            {request.notes ? (
              <div style={{ whiteSpace: "pre-wrap" }}>{request.notes}</div>
            ) : (
              <span className="muted">توضیحی ثبت نشده است.</span>
            )}
          </Section>
        </div>
      )}
    </QueryState>
  );
}
