import { describe, expect, it } from "vitest";
import { Route, Routes } from "react-router-dom";
import { screen } from "@testing-library/react";
import {
  RequireAnyPermission,
  RequireAuth,
  RequireCustomer,
  RequirePermission,
  RequireStaff,
} from "./guards";
import { installFetch, jsonResponse, LocationDisplay, makeMe, makeUser, renderWithProviders, seedSession } from "../test/utils";

describe("route guards", () => {
  it("redirects unauthenticated visitors to login with a safe next parameter", () => {
    renderWithProviders(
      <Routes>
        <Route
          path="/app"
          element={
            <RequireAuth>
              <div>protected content</div>
            </RequireAuth>
          }
        />
        <Route path="/login" element={<LocationDisplay />} />
      </Routes>,
      { route: "/app" },
    );

    expect(screen.getByTestId("location")).toHaveTextContent("/login?next=%2Fapp");
    expect(screen.queryByText("protected content")).not.toBeInTheDocument();
  });

  it("blocks staff-only accounts from the customer panel", async () => {
    const user = makeUser({ is_staff: true, customer_id: null });
    seedSession(user);
    installFetch(() => jsonResponse(makeMe(user, ["orders.view_order"])));

    renderWithProviders(
      <RequireCustomer>
        <div>customer content</div>
      </RequireCustomer>,
      { route: "/app" },
    );

    expect(await screen.findByText("این بخش مخصوص مشتریان است")).toBeInTheDocument();
    expect(screen.queryByText("customer content")).not.toBeInTheDocument();
  });

  it("blocks customer-only accounts from the staff console", async () => {
    const user = makeUser({ is_staff: false, customer_id: "cust-1" });
    seedSession(user);
    installFetch(() => jsonResponse(makeMe(user, [])));

    renderWithProviders(
      <RequireStaff>
        <div>staff content</div>
      </RequireStaff>,
      { route: "/console" },
    );

    expect(await screen.findByText("این بخش مخصوص کارکنان است")).toBeInTheDocument();
    expect(screen.queryByText("staff content")).not.toBeInTheDocument();
  });

  it("allows staff with any matching permission and denies missing permissions", async () => {
    const user = makeUser({ is_staff: true, customer_id: null });
    seedSession(user);
    installFetch(() =>
      jsonResponse(makeMe(user, ["orders.view_order"])),
    );

    const { unmount } = renderWithProviders(
      <Routes>
        <Route
          path="/allowed"
          element={
            <RequireAnyPermission permissions={["orders.view_order", "finance.view_finance"]}>
              <div>allowed content</div>
            </RequireAnyPermission>
          }
        />
      </Routes>,
      { route: "/allowed" },
    );

    expect(await screen.findByText("allowed content")).toBeInTheDocument();
    unmount();

    renderWithProviders(
      <Routes>
        <Route
          path="/denied"
          element={
            <RequirePermission permission="finance.view_finance">
              <div>secret content</div>
            </RequirePermission>
          }
        />
      </Routes>,
      { route: "/denied" },
    );

    expect(await screen.findByText("مجوز این بخش را ندارید")).toBeInTheDocument();
    expect(screen.queryByText("secret content")).not.toBeInTheDocument();
  });
});
