import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { apiFetch, fieldErrors, newKey } from "../../api/client";
import { infoFor, optionsFor } from "../../api/labels";
import type { OrderSummary, Paginated, Ticket } from "../../api/types";
import { Field, Spinner } from "../../components/ui";
import { DetailTitle, ErrorNotice, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

export function CustomerSupportNewPage() {
  const navigate = useNavigate();
  const toast = useToast();

  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("general");
  const [priority, setPriority] = useState("normal");
  const [orderId, setOrderId] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});

  const ordersQuery = useQuery<Paginated<OrderSummary>>({
    queryKey: ["customer", "orders", "ticket-picker"],
    queryFn: () => apiFetch("/orders/", { query: { page: 1, ordering: "-created_at" } }),
  });

  const mutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<Ticket>("/support/tickets/", { method: "POST", body, idempotency: true }),
    onSuccess: (ticket) => {
      toast.success("تیکت پشتیبانی ثبت شد.");
      navigate(`/app/support/tickets/${ticket.id}`);
    },
    onError: (err) => {
      setError(err);
      setLocalErrors(fieldErrors(err));
    },
  });

  const submit = () => {
    const errors: Record<string, string> = {};
    if (!subject.trim()) errors.subject = "موضوع تیکت را وارد کنید.";
    if (!description.trim()) errors.description = "شرح مشکل یا درخواست را وارد کنید.";
    if (Object.keys(errors).length > 0) {
      setLocalErrors(errors);
      return;
    }
    setError(null);
    setLocalErrors({});
    mutation.mutate({
      subject: subject.trim(),
      description: description.trim(),
      category,
      priority,
      order_id: orderId || undefined,
      request_id: newKey(),
    });
  };

  return (
    <div className="stack-lg" style={{ maxWidth: 860 }}>
      <DetailTitle
        backTo="/app/support"
        backLabel="بازگشت به پشتیبانی"
        title="ثبت تیکت پشتیبانی جدید"
        subtitle="موضوع و جزئیات درخواست خود را بنویسید تا کارشناسان پشتیبانی بررسی کنند."
      />

      <Section title="اطلاعات تیکت">
        <div className="stack">
          {error ? <ErrorNotice error={error} /> : null}
          <Field label="موضوع" htmlFor="ticket-subject" required error={localErrors.subject}>
            <input
              id="ticket-subject"
              className={`input ${localErrors.subject ? "has-error" : ""}`.trim()}
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
              placeholder="خلاصه‌ای از مشکل یا درخواست"
            />
          </Field>
          <div className="form-grid">
            <Field label="دسته‌بندی" htmlFor="ticket-category" required error={localErrors.category}>
              <select id="ticket-category" className="select" value={category} onChange={(event) => setCategory(event.target.value)}>
                {optionsFor("ticket_category").map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="اولویت" htmlFor="ticket-priority" required error={localErrors.priority}>
              <select id="ticket-priority" className="select" value={priority} onChange={(event) => setPriority(event.target.value)}>
                {optionsFor("priority").map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Field
            label="سفارش مرتبط (اختیاری)"
            htmlFor="ticket-order"
            error={localErrors.order_id}
            hint="در صورت ارتباط موضوع با یک سفارش مشخص، آن را انتخاب کنید."
          >
            <select id="ticket-order" className="select" value={orderId} onChange={(event) => setOrderId(event.target.value)}>
              <option value="">بدون سفارش مرتبط</option>
              {(ordersQuery.data?.results ?? []).map((order) => (
                <option key={order.id} value={order.id}>
                  {order.order_number} — {infoFor("order", order.status).label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="شرح درخواست" htmlFor="ticket-description" required error={localErrors.description}>
            <textarea
              id="ticket-description"
              className={`textarea ${localErrors.description ? "has-error" : ""}`.trim()}
              rows={6}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="جزئیات مشکل، شماره سفارش، پیام خطا و هر نکته مرتبط را بنویسید…"
            />
          </Field>
          <div className="btn-row">
            <button type="button" className="btn btn-primary" onClick={submit} disabled={mutation.isPending}>
              {mutation.isPending ? <Spinner /> : <Send size={16} />}
              ثبت تیکت
            </button>
            <Link to="/app/support" className="btn btn-ghost">
              انصراف
            </Link>
          </div>
        </div>
      </Section>
    </div>
  );
}
