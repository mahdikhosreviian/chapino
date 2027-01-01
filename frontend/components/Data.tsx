import { fa } from "@/lib/fa";
import { number, toman, type Row } from "@/lib/domain";
export function Value({ name, value }: { name: string; value: unknown }) {
  if (value == null || value === "") return <>—</>;
  if (typeof value === "boolean") return <>{value ? "بله" : "خیر"}</>;
  if (typeof value === "object") return <Data data={value as Row} />;
  const s = String(value);
  if (name.endsWith("_toman")) return <strong>{toman(value)}</strong>;
  if (/^\d{4}-\d\d-\d\d(T|$)/.test(s) && Number.isFinite(Date.parse(s)))
    return (
      <time dateTime={s}>
        {new Date(s).toLocaleString("fa-IR", {
          dateStyle: "medium",
          timeStyle: s.includes("T") ? "short" : undefined,
          timeZone: "Asia/Tehran",
        })}
      </time>
    );
  if (/status|availability/.test(name))
    return <span className="badge">{fa(s)}</span>;
  return <bdi>{typeof value === "number" ? number(value) : s}</bdi>;
}
export function Data({ data }: { data: Row }) {
  return (
    <dl>
      {Object.entries(data)
        .filter(
          ([k]) =>
            !/(password|access_token|refresh_token|download_url|secret)/i.test(
              k,
            ),
        )
        .map(([k, v]) =>
          v && typeof v === "object" ? (
            <div key={k} className="nested">
              <dt>{fa(k)}</dt>
              <dd>
                {Array.isArray(v) ? (
                  v.length ? (
                    v.map((x, i) => (
                      <div className="entry" key={i}>
                        <Value name={k} value={x} />
                      </div>
                    ))
                  ) : (
                    "—"
                  )
                ) : (
                  <Data data={v as Row} />
                )}
              </dd>
            </div>
          ) : (
            <div key={k}>
              <dt>{fa(k)}</dt>
              <dd>
                <Value name={k} value={v} />
              </dd>
            </div>
          ),
        )}
    </dl>
  );
}
