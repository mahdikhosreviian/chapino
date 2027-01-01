import { CloudOff, PackageOpen } from "lucide-react";
export function State({
  query,
  empty = "هنوز موردی ثبت نشده است.",
}: {
  query: { isPending: boolean; error: Error | null; refetch: () => unknown };
  empty?: string;
}) {
  return query.isPending ? (
    <div className="skeleton" aria-label="در حال دریافت" role="status" />
  ) : (
    <div className="empty" role="status">
      {query.error ? (
        <>
          <CloudOff />
          {query.error.message}
          <button onClick={() => query.refetch()}>تلاش دوباره</button>
        </>
      ) : (
        <>
          <PackageOpen />
          {empty}
        </>
      )}
    </div>
  );
}
