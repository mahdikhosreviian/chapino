import { describe, expect, it } from "vitest";
import { customerNav, EXTRA_ICONS, findNavItem, itemAllowed, staffNav, type NavItem } from "./navigation";

describe("navigation permission filtering", () => {
  it("allows items without permissions", () => {
    const item: NavItem = { to: "/x", label: "x", icon: EXTRA_ICONS.Activity };
    expect(itemAllowed(item, () => false)).toBe(true);
  });

  it("requires every permission unless anyPermission is set", () => {
    const all: NavItem = {
      to: "/x",
      label: "x",
      icon: EXTRA_ICONS.Activity,
      permissions: ["a.one", "b.two"],
    };
    expect(itemAllowed(all, (permission) => permission === "a.one")).toBe(false);
    expect(itemAllowed(all, () => true)).toBe(true);

    const any: NavItem = { ...all, anyPermission: true };
    expect(itemAllowed(any, (permission) => permission === "b.two")).toBe(true);
    expect(itemAllowed(any, () => false)).toBe(false);
  });

  it("matches nested paths to the most specific navigation item", () => {
    expect(findNavItem(staffNav, "/console")?.label).toBe("داشبورد");
    expect(findNavItem(staffNav, "/console/orders/123")?.to).toBe("/console/orders");
    expect(findNavItem(staffNav, "/console/production/jobs/abc")?.to).toBe("/console/production");
    expect(findNavItem(staffNav, "/console/unknown")).toBeNull();
    expect(findNavItem(customerNav, "/app/files/upload")?.to).toBe("/app/files/upload");
  });

  it("contains the required staff gates from the backend contract", () => {
    const allItems = staffNav.flatMap((group) => group.items);
    const byPath = new Map(allItems.map((item) => [item.to, item]));
    expect(byPath.get("/console/orders")?.permissions).toEqual(["orders.view_order"]);
    expect(byPath.get("/console/pricing")?.permissions).toEqual(["pricing.view_pricingrule"]);
    expect(byPath.get("/console/prepress")?.anyPermission).toBe(true);
    expect(byPath.get("/console/prepress")?.permissions).toEqual([
      "prepress.view_prepressinspection",
      "prepress.view_prepressprofile",
    ]);
    expect(byPath.get("/console/audit")?.permissions).toEqual([
      "audit.view_auditlog",
      "audit.view_securityevent",
      "audit.view_dataaccesslog",
    ]);
    expect(byPath.get("/console/support")?.permissions).toEqual([
      "support.view_supportticket",
      "support.view_conversation",
      "support.moderate_content",
    ]);
    expect(byPath.get("/console/notifications")?.permissions).toEqual([
      "notifications.view_notificationtemplate",
      "notifications.view_notificationprovider",
      "notifications.view_notificationdelivery",
    ]);
  });
});
