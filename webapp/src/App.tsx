import { Route, Routes } from "react-router-dom";
import { RequireAnyPermission, RequireCustomer, RequirePermission, RequireStaff } from "./components/guards";
import { PanelLayout } from "./components/layout/PanelLayout";
import { PublicLayout } from "./components/layout/PublicLayout";

import { CatalogPage } from "./pages/public/CatalogPage";
import { HomePage } from "./pages/public/HomePage";
import { LoginPage } from "./pages/public/LoginPage";
import { NotFoundPage } from "./pages/public/NotFoundPage";
import { ProductPage } from "./pages/public/ProductPage";
import { ProductionMethodsPage } from "./pages/public/ProductionMethodsPage";

import { CustomerConversationDetailPage } from "./pages/customer/CustomerConversationDetailPage";
import { CustomerDashboard } from "./pages/customer/CustomerDashboard";
import { CustomerFileDetailPage } from "./pages/customer/CustomerFileDetailPage";
import { CustomerFileUploadPage } from "./pages/customer/CustomerFileUploadPage";
import { CustomerFilesPage } from "./pages/customer/CustomerFilesPage";
import { CustomerNotificationsPage } from "./pages/customer/CustomerNotificationsPage";
import { CustomerOrderDetailPage } from "./pages/customer/CustomerOrderDetailPage";
import { CustomerOrdersPage } from "./pages/customer/CustomerOrdersPage";
import { CustomerOrganizationsPage } from "./pages/customer/CustomerOrganizationsPage";
import { CustomerProfilePage } from "./pages/customer/CustomerProfilePage";
import { CustomerQuoteDetailPage } from "./pages/customer/CustomerQuoteDetailPage";
import { CustomerQuoteRequestDetailPage } from "./pages/customer/CustomerQuoteRequestDetailPage";
import { CustomerQuoteRequestNewPage } from "./pages/customer/CustomerQuoteRequestNewPage";
import { CustomerQuoteRequestsPage } from "./pages/customer/CustomerQuoteRequestsPage";
import { CustomerQuotesPage } from "./pages/customer/CustomerQuotesPage";
import { CustomerReportsPage } from "./pages/customer/CustomerReportsPage";
import { CustomerSupportNewPage } from "./pages/customer/CustomerSupportNewPage";
import { CustomerSupportPage } from "./pages/customer/CustomerSupportPage";
import { CustomerTicketDetailPage } from "./pages/customer/CustomerTicketDetailPage";

import { StaffAuditPage } from "./pages/staff/StaffAuditPage";
import { StaffCatalogPage } from "./pages/staff/StaffCatalogPage";
import { StaffConversationDetailPage } from "./pages/staff/StaffConversationDetailPage";
import { StaffCustomerDetailPage } from "./pages/staff/StaffCustomerDetailPage";
import { StaffCustomersPage } from "./pages/staff/StaffCustomersPage";
import { StaffDashboard } from "./pages/staff/StaffDashboard";
import { StaffDeliveryPage } from "./pages/staff/StaffDeliveryPage";
import { StaffFileDetailPage } from "./pages/staff/StaffFileDetailPage";
import { StaffFilesPage } from "./pages/staff/StaffFilesPage";
import { StaffFinancePage } from "./pages/staff/StaffFinancePage";
import { StaffInventoryPage } from "./pages/staff/StaffInventoryPage";
import { StaffMachinesPage } from "./pages/staff/StaffMachinesPage";
import { StaffNotificationsPage } from "./pages/staff/StaffNotificationsPage";
import { StaffOrderDetailPage } from "./pages/staff/StaffOrderDetailPage";
import { StaffOrdersPage } from "./pages/staff/StaffOrdersPage";
import { StaffPrepressPage } from "./pages/staff/StaffPrepressPage";
import { StaffPricingPage } from "./pages/staff/StaffPricingPage";
import { StaffProductionJobDetailPage } from "./pages/staff/StaffProductionJobDetailPage";
import { StaffProductionPage } from "./pages/staff/StaffProductionPage";
import { StaffPurchasingPage } from "./pages/staff/StaffPurchasingPage";
import { StaffQuoteDetailPage } from "./pages/staff/StaffQuoteDetailPage";
import { StaffQuoteRequestDetailPage } from "./pages/staff/StaffQuoteRequestDetailPage";
import { StaffQuoteRequestsPage } from "./pages/staff/StaffQuoteRequestsPage";
import { StaffQuotesPage } from "./pages/staff/StaffQuotesPage";
import { StaffReportsPage } from "./pages/staff/StaffReportsPage";
import { StaffSupportPage } from "./pages/staff/StaffSupportPage";
import { StaffTicketDetailPage } from "./pages/staff/StaffTicketDetailPage";

export function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/catalog" element={<CatalogPage />} />
        <Route path="/catalog/products/:id" element={<ProductPage />} />
        <Route path="/production-methods" element={<ProductionMethodsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>

      <Route path="/login" element={<LoginPage />} />

      <Route
        path="/app"
        element={
          <RequireCustomer>
            <PanelLayout variant="customer" />
          </RequireCustomer>
        }
      >
        <Route index element={<CustomerDashboard />} />
        <Route path="orders" element={<CustomerOrdersPage />} />
        <Route path="orders/:id" element={<CustomerOrderDetailPage />} />
        <Route path="quotes" element={<CustomerQuotesPage />} />
        <Route path="quotes/:id" element={<CustomerQuoteDetailPage />} />
        <Route path="quote-requests" element={<CustomerQuoteRequestsPage />} />
        <Route path="quote-requests/new" element={<CustomerQuoteRequestNewPage />} />
        <Route path="quote-requests/:id" element={<CustomerQuoteRequestDetailPage />} />
        <Route path="files" element={<CustomerFilesPage />} />
        <Route path="files/upload" element={<CustomerFileUploadPage />} />
        <Route path="files/:id" element={<CustomerFileDetailPage />} />
        <Route path="support" element={<CustomerSupportPage />} />
        <Route path="support/new" element={<CustomerSupportNewPage />} />
        <Route path="support/tickets/new" element={<CustomerSupportNewPage />} />
        <Route path="support/tickets/:id" element={<CustomerTicketDetailPage />} />
        <Route path="support/conversations/:id" element={<CustomerConversationDetailPage />} />
        <Route path="notifications" element={<CustomerNotificationsPage />} />
        <Route path="reports" element={<CustomerReportsPage />} />
        <Route path="profile" element={<CustomerProfilePage />} />
        <Route path="organizations" element={<CustomerOrganizationsPage />} />
      </Route>

      <Route
        path="/console"
        element={
          <RequireStaff>
            <PanelLayout variant="staff" />
          </RequireStaff>
        }
      >
        <Route index element={<StaffDashboard />} />
        <Route
          path="orders"
          element={
            <RequirePermission permission="orders.view_order">
              <StaffOrdersPage />
            </RequirePermission>
          }
        />
        <Route
          path="orders/:id"
          element={
            <RequirePermission permission="orders.view_order">
              <StaffOrderDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="quote-requests"
          element={
            <RequirePermission permission="pricing.view_pricequoterequest">
              <StaffQuoteRequestsPage />
            </RequirePermission>
          }
        />
        <Route
          path="quote-requests/:id"
          element={
            <RequirePermission permission="pricing.view_pricequoterequest">
              <StaffQuoteRequestDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="quotes"
          element={
            <RequirePermission permission="pricing.view_pricequote">
              <StaffQuotesPage />
            </RequirePermission>
          }
        />
        <Route
          path="quotes/:id"
          element={
            <RequirePermission permission="pricing.view_pricequote">
              <StaffQuoteDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="pricing"
          element={
            <RequirePermission permission="pricing.view_pricingrule">
              <StaffPricingPage />
            </RequirePermission>
          }
        />
        <Route
          path="customers"
          element={
            <RequirePermission permission="customers.view_customer">
              <StaffCustomersPage />
            </RequirePermission>
          }
        />
        <Route
          path="customers/:id"
          element={
            <RequirePermission permission="customers.view_customer">
              <StaffCustomerDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="catalog"
          element={
            <RequirePermission permission="catalog.view_product">
              <StaffCatalogPage />
            </RequirePermission>
          }
        />
        <Route
          path="files"
          element={
            <RequirePermission permission="files.view_designfile">
              <StaffFilesPage />
            </RequirePermission>
          }
        />
        <Route
          path="files/:id"
          element={
            <RequirePermission permission="files.view_designfile">
              <StaffFileDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="prepress"
          element={
            <RequireAnyPermission permissions={["prepress.view_prepressinspection", "prepress.view_prepressprofile"]}>
              <StaffPrepressPage />
            </RequireAnyPermission>
          }
        />
        <Route
          path="production"
          element={
            <RequirePermission permission="production.view_productionjob">
              <StaffProductionPage />
            </RequirePermission>
          }
        />
        <Route
          path="production/jobs/:id"
          element={
            <RequirePermission permission="production.view_productionjob">
              <StaffProductionJobDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="machines"
          element={
            <RequirePermission permission="machines.view_machine">
              <StaffMachinesPage />
            </RequirePermission>
          }
        />
        <Route
          path="inventory"
          element={
            <RequirePermission permission="inventory.view_inventory">
              <StaffInventoryPage />
            </RequirePermission>
          }
        />
        <Route
          path="purchasing"
          element={
            <RequirePermission permission="purchasing.view_supplier">
              <StaffPurchasingPage />
            </RequirePermission>
          }
        />
        <Route
          path="finance"
          element={
            <RequirePermission permission="finance.view_finance">
              <StaffFinancePage />
            </RequirePermission>
          }
        />
        <Route
          path="delivery"
          element={
            <RequirePermission permission="delivery.view_shipment">
              <StaffDeliveryPage />
            </RequirePermission>
          }
        />
        <Route
          path="support"
          element={
            <RequireAnyPermission
              permissions={[
                "support.view_supportticket",
                "support.view_conversation",
                "support.moderate_content",
              ]}
            >
              <StaffSupportPage />
            </RequireAnyPermission>
          }
        />
        <Route
          path="support/tickets/:id"
          element={
            <RequirePermission permission="support.view_supportticket">
              <StaffTicketDetailPage />
            </RequirePermission>
          }
        />
        <Route
          path="support/conversations/:id"
          element={
            <RequirePermission permission="support.view_conversation">
              <RequirePermission permission="support.access_private_conversation">
                <StaffConversationDetailPage />
              </RequirePermission>
            </RequirePermission>
          }
        />
        <Route
          path="notifications"
          element={
            <RequireAnyPermission
              permissions={[
                "notifications.view_notificationtemplate",
                "notifications.view_notificationprovider",
                "notifications.view_notificationdelivery",
              ]}
            >
              <StaffNotificationsPage />
            </RequireAnyPermission>
          }
        />
        <Route
          path="reports"
          element={
            <RequirePermission permission="reports.view_report">
              <StaffReportsPage />
            </RequirePermission>
          }
        />
        <Route
          path="audit"
          element={
            <RequireAnyPermission
              permissions={[
                "audit.view_auditlog",
                "audit.view_securityevent",
                "audit.view_dataaccesslog",
              ]}
            >
              <StaffAuditPage />
            </RequireAnyPermission>
          }
        />
      </Route>
    </Routes>
  );
}
