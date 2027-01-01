from django.urls import path

from .views import (
    OwnNotificationDetailView,
    OwnNotificationListView,
    OwnNotificationReadAllView,
    OwnNotificationReadView,
    OwnNotificationUnreadCountView,
    OwnPreferenceListView,
    StaffDeliveryDetailView,
    StaffDeliveryListView,
    StaffDeliveryRetryView,
    StaffProviderDetailView,
    StaffProviderListCreateView,
    StaffTemplateDetailView,
    StaffTemplateListCreateView,
)

app_name = "notifications_api"

urlpatterns = [
    path("", OwnNotificationListView.as_view(), name="notification-list"),
    path("read-all/", OwnNotificationReadAllView.as_view(), name="notification-read-all"),
    path(
        "unread-count/",
        OwnNotificationUnreadCountView.as_view(),
        name="notification-unread-count",
    ),
    path(
        "preferences/",
        OwnPreferenceListView.as_view(),
        name="notification-preferences",
    ),
    path(
        "<uuid:pk>/",
        OwnNotificationDetailView.as_view(),
        name="notification-detail",
    ),
    path(
        "<uuid:pk>/read/",
        OwnNotificationReadView.as_view(),
        name="notification-read",
    ),
    path(
        "admin/templates/",
        StaffTemplateListCreateView.as_view(),
        name="staff-template-list-create",
    ),
    path(
        "admin/templates/<uuid:pk>/",
        StaffTemplateDetailView.as_view(),
        name="staff-template-detail",
    ),
    path(
        "admin/providers/",
        StaffProviderListCreateView.as_view(),
        name="staff-provider-list-create",
    ),
    path(
        "admin/providers/<uuid:pk>/",
        StaffProviderDetailView.as_view(),
        name="staff-provider-detail",
    ),
    path(
        "admin/deliveries/",
        StaffDeliveryListView.as_view(),
        name="staff-delivery-list",
    ),
    path(
        "admin/deliveries/<uuid:pk>/",
        StaffDeliveryDetailView.as_view(),
        name="staff-delivery-detail",
    ),
    path(
        "admin/deliveries/<uuid:pk>/retry/",
        StaffDeliveryRetryView.as_view(),
        name="staff-delivery-retry",
    ),
]
