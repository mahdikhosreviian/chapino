from django.urls import path

from .views import CustomerGroupDetailView, CustomerGroupListCreateView

app_name = "customer_groups_api"

urlpatterns = [
    path("", CustomerGroupListCreateView.as_view(), name="list"),
    path(
        "<uuid:pk>/",
        CustomerGroupDetailView.as_view(),
        name="detail",
    ),
]
