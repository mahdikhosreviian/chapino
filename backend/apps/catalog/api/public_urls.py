from django.urls import path

from .public_views import (
    PublicCategoryDetailView,
    PublicCategoryListView,
    PublicProductDetailView,
    PublicProductListView,
    PublicProductionMethodDetailView,
    PublicProductionMethodListView,
)

app_name = "catalog_public_api"

urlpatterns = [
    path("categories/", PublicCategoryListView.as_view(), name="category-list"),
    path(
        "categories/<uuid:pk>/",
        PublicCategoryDetailView.as_view(),
        name="category-detail",
    ),
    path(
        "production-methods/",
        PublicProductionMethodListView.as_view(),
        name="production-method-list",
    ),
    path(
        "production-methods/<uuid:pk>/",
        PublicProductionMethodDetailView.as_view(),
        name="production-method-detail",
    ),
    path("products/", PublicProductListView.as_view(), name="product-list"),
    path(
        "products/<uuid:pk>/",
        PublicProductDetailView.as_view(),
        name="product-detail",
    ),
]
