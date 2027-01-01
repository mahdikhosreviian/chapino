import type { Operation, Row, User } from "./domain";
export const concrete = (template: string, values: string[]) => {
  let i = 0;
  return template.replace(/\{[^}]+\}/g, () => values[i++] || "");
};
export function related(template: string, op: Operation) {
  const part = (s: string) => s.replace(/\{[^}]+\}/g, "{}");
  const parent = part(template),
    child = part(op.path);
  if (!child.startsWith(parent)) return false;
  const tail = child.slice(parent.length);
  return /^[a-z-]+\/$/.test(tail);
}
export function actionDefaults(op: Operation, data: Row): Row {
  if (op.path.endsWith("transition/"))
    return {
      expected_status: data.status,
      target_status: data.status === "on_hold" ? "awaiting_payment" : "on_hold",
      expected_revision: data.current_revision_number,
    };
  if (op.path.endsWith("revisions/") && data.current_revision_number != null)
    return { expected_revision: data.current_revision_number };
  if (op.path.endsWith("override/"))
    return { expected_snapshot_hash: data.snapshot_hash };
  return {};
}
export function permittedAction(
  op: Operation,
  data: Row,
  user: User,
  now: number,
) {
  const path = op.path,
    action = path.split("/").at(-2)!,
    status = String(data.status);
  if (/upload-sessions|download-grants|file-approvals|from-quote/.test(path))
    return false;
  if (path === "pricing/quote-requests/") return false;
  if (action === "accept")
    return (
      status === "issued" &&
      Date.parse(String(data.valid_from)) <= now &&
      Date.parse(String(data.valid_until)) > now
    );
  if (action === "override") return status === "issued" && !!data.snapshot_hash;
  if (path.includes("quote-requests/{") && ["issue", "reject"].includes(action))
    return ["submitted", "reviewing"].includes(status);
  if (path.includes("cancellation-requests/{")) {
    if (status !== "pending" || data.order_status !== "cancellation_requested")
      return false;
    if (!user.is_staff) return action === "withdraw";
    if (!data.requester_id || !user.id) return false;
    return action === "withdraw"
      ? data.initiated_by_staff === true && data.requester_id === user.id
      : data.requester_id !== user.id;
  }
  if (["transition", "cancellation-requests", "revisions"].includes(action))
    return ["awaiting_payment", "on_hold"].includes(status);
  if (path.includes("versions/{") && path.startsWith("pricing/"))
    return status === (action === "retire" ? "published" : "draft");
  if (path.includes("/jobs/{") || path.includes("/stages/{")) {
    if (action === "start") return ["planned", "pending"].includes(status);
    if (["pause", "complete"].includes(action)) return status === "in_progress";
    if (action === "resume") return status === "paused";
  }
  if (path.includes("shipments/{")) {
    if (["dispatch", "cancel"].includes(action)) return status === "planned";
    if (action === "in-transit") return status === "dispatched";
    if (["fail", "confirm"].includes(action))
      return ["dispatched", "in_transit"].includes(status);
  }
  return true;
}
