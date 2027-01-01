from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework.permissions import AllowAny


class PublicSpectacularAPIView(SpectacularAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []


class PublicSpectacularSwaggerView(SpectacularSwaggerView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []


class PublicSpectacularRedocView(SpectacularRedocView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []


urlpatterns = [
    path("", include("apps.common.api.urls")),
    path("auth/", include("apps.accounts.api.auth_urls")),
    path("users/", include("apps.accounts.api.user_urls")),
    path("customers/", include("apps.customers.api.urls")),
    path("customer-groups/", include("apps.customers.api.group_urls")),
    path("organizations/", include("apps.customers.api.organization_urls")),
    path("notifications/", include("apps.notifications.api.urls")),
    path("support/", include("apps.support.api.urls")),
    path("reports/", include("apps.reports.api.urls")),
    path("catalog/admin/", include("apps.catalog.api.staff_urls")),
    path("catalog/", include("apps.catalog.api.public_urls")),
    path("pricing/", include("apps.pricing.api.urls")),
    path("orders/", include("apps.orders.api.urls")),
    path("files/", include("apps.files.api.urls")),
    path("prepress/", include("apps.prepress.api.urls")),
    path("inventory/", include("apps.inventory.api.urls")),
    path("machines/", include("apps.machines.api.urls")),
    path("production/", include("apps.production.api.urls")),
    path("purchasing/", include("apps.purchasing.api.urls")),
    path("finance/", include("apps.finance.api.urls")),
    path("delivery/", include("apps.delivery.api.urls")),
    path("admin/", include("apps.audit.api.urls")),
    path("schema/", PublicSpectacularAPIView.as_view(), name="schema"),
    path("docs/", PublicSpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("redoc/", PublicSpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
