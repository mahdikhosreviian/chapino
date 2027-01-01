"use client";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { useRef, useState } from "react";
import { api, useMe, useRead } from "@/lib/api";
import { available, type Models } from "@/lib/domain";
import { attributes, type Attribute, type Rules } from "@/lib/attributes";
import { State } from "@/components/State";
import { Media, Stock } from "@/components/Catalog";
function FieldInput({ a }: { a: Attribute }) {
  const r = (a.validation_rules || {}) as Rules;
  const p = a.preset_value;
  const props = {
    name: a.code,
    required: a.is_required,
    defaultValue: p == null ? "" : String(p),
  };
  const type = a.data_type;
  if (type === "dimension")
    return (
      <fieldset>
        <legend>{a.label}</legend>
        <div className="filters">
          {["طول", "عرض", "ارتفاع"].map((t, i) => {
            const k = ["length", "width", "height"][i];
            return (
              <label key={k}>
                {t}
                <input
                  name={a.code + "." + k}
                  defaultValue={(p as Record<string, string>)?.[k]}
                  type="number"
                  step="any"
                  min="0"
                  required={a.is_required && i !== 2}
                />
              </label>
            );
          })}
          <label>
            واحد
            <select
              name={a.code + ".unit"}
              defaultValue={(p as Record<string, string>)?.unit || a.unit}
            >
              {["mm", "cm", "m"].map((u) => (
                <option key={u}>{u}</option>
              ))}
            </select>
          </label>
        </div>
      </fieldset>
    );
  return (
    <label>
      {a.label} {a.unit} {a.is_required ? " *" : ""}
      {type === "file" ? (
        <small>پیوست در استعلام پشتیبانی نمی‌شود.</small>
      ) : type === "boolean" ? (
        <select {...props}>
          <option value="">انتخاب</option>
          <option value="true">بله</option>
          <option value="false">خیر</option>
        </select>
      ) : type.endsWith("choice") ? (
        <select
          {...props}
          multiple={type === "multi_choice"}
          defaultValue={
            type === "multi_choice"
              ? Array.isArray(p)
                ? p
                : []
              : props.defaultValue
          }
        >
          {type === "single_choice" && <option value="">انتخاب</option>}
          {(a.options as string[]).map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      ) : (
        <input
          {...props}
          type={["integer", "decimal"].includes(type) ? "number" : "text"}
          placeholder={type === "color" ? "#RRGGBB" : ""}
          step={type === "integer" ? 1 : "any"}
          min={r.min_value}
          max={r.max_value}
          minLength={r.min_length}
          maxLength={r.max_length}
        />
      )}
    </label>
  );
}
export default function Page() {
  const { id } = useParams<{ id: string }>();
  const result = useRead<Models["PublicProductDetail"]>(
      `catalog/products/${id}/`,
    ),
    me = useMe(),
    p = result.data;
  const [busy, wait] = useState(false),
    [error, show] = useState("");
  const intent = useRef({ payload: "", key: "" });
  const router = useRouter();
  if (!p) return <State query={result} />;
  return (
    <section className="wrap split">
      <div>
        <Link href="/catalog">محصولات / {p.category.name}</Link>
        <h1>{p.name}</h1>
        <Stock item={p} />
        <p>{p.description}</p>
        <div className="tiles">
          {p.images.map((image) => (
            <Media key={image.id} image={image} />
          ))}
        </div>
        <p>{p.production_methods.map((m) => String(m.name)).join("، ")}</p>
        {p.variants.map((v) => (
          <p key={v.id}>
            {v.name} · {v.sku}
          </p>
        ))}
        {p.option_groups.map((g) => (
          <details key={g.id}>
            <summary>{g.name}</summary>
            {g.options.map((o) => (
              <p key={o.id}>
                {o.name}: {o.values.map((v) => v.name).join("، ")}
              </p>
            ))}
          </details>
        ))}
      </div>
      <form
        className="card stack"
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy) return;
          wait(true);
          show("");
          try {
            const form = new FormData(e.currentTarget);
            const payload = {
              product: p.id,
              requested_attributes: attributes(p.attributes, form),
              notes: form.get("notes"),
            };
            const body = JSON.stringify(payload);
            if (intent.current.payload !== body)
              intent.current = { payload: body, key: crypto.randomUUID() };
            const fresh = await api<Models["PublicProductDetail"]>(
              `catalog/products/${id}/`,
            );
            if (!available(fresh.availability_status))
              throw Error("محصول در دسترس نیست.");
            const r = await api(
              "pricing/quote-requests/",
              "POST",
              payload,
              intent.current.key,
            );
            router.push(
              "/account?view=pricing/quote-requests/" +
                (r.id ? r.id + "/" : ""),
            );
          } catch (err) {
            show((err as Error).message);
            wait(false);
          }
        }}
      >
        <h2>مشخصات چاپ</h2>
        {p.attributes.map((a) => (
          <FieldInput key={a.id} a={a} />
        ))}
        <label>
          توضیحات برای کارشناس
          <textarea name="notes" maxLength={2000} />
        </label>
        <small>قیمت و تیراژ نهایی پس از بررسی کارشناس اعلام می‌شود.</small>
        {error && <p role="alert">{error}</p>}
        {!available(p.availability_status) ||
        p.attributes.some((a) => a.data_type === "file" && a.is_required) ? (
          <button disabled>ثبت درخواست ممکن نیست</button>
        ) : me.data ? (
          <button disabled={busy || me.data.is_staff}>
            ارسال درخواست قیمت
          </button>
        ) : (
          <Link className="btn" href={"/login?product=" + p.id}>
            ورود برای استعلام قیمت
          </Link>
        )}
      </form>
    </section>
  );
}
