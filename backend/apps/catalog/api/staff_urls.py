from django.urls import path

from .staff_views import (
    StaffAttributeDetailView,
    StaffAttributeListCreateView,
    StaffAttributeValueDetailView,
    StaffAttributeValueListCreateView,
    StaffCategoryDetailView,
    StaffCategoryListCreateView,
    StaffDocumentDetailView,
    StaffDocumentListCreateView,
    StaffImageDetailView,
    StaffImageListCreateView,
    StaffOptionDetailView,
    StaffOptionGroupDetailView,
    StaffOptionGroupListCreateView,
    StaffOptionListCreateView,
    StaffOptionValueDetailView,
    StaffOptionValueListCreateView,
    StaffProductDetailView,
    StaffProductListCreateView,
    StaffProductProductionMethodDetailView,
    StaffProductProductionMethodListCreateView,
    StaffProductionMethodDetailView,
    StaffProductionMethodListCreateView,
    StaffVariantDetailView,
    StaffVariantListCreateView,
)

app_name = "catalog_admin_api"

urlpatterns = [
    path("categories/", StaffCategoryListCreateView.as_view(), name="category-list"),
    path(
        "categories/<uuid:pk>/",
        StaffCategoryDetailView.as_view(),
        name="category-detail",
    ),
    path(
        "production-methods/",
        StaffProductionMethodListCreateView.as_view(),
        name="production-method-list",
    ),
    path(
        "production-methods/<uuid:pk>/",
        StaffProductionMethodDetailView.as_view(),
        name="production-method-detail",
    ),
    path("products/", StaffProductListCreateView.as_view(), name="product-list"),
    path(
        "products/<uuid:pk>/",
        StaffProductDetailView.as_view(),
        name="product-detail",
    ),
    path(
        "product-production-methods/",
        StaffProductProductionMethodListCreateView.as_view(),
        name="product-production-method-list",
    ),
    path(
        "product-production-methods/<uuid:pk>/",
        StaffProductProductionMethodDetailView.as_view(),
        name="product-production-method-detail",
    ),
    path("attributes/", StaffAttributeListCreateView.as_view(), name="attribute-list"),
    path(
        "attributes/<uuid:pk>/",
        StaffAttributeDetailView.as_view(),
        name="attribute-detail",
    ),
    path(
        "attribute-values/",
        StaffAttributeValueListCreateView.as_view(),
        name="attribute-value-list",
    ),
    path(
        "attribute-values/<uuid:pk>/",
        StaffAttributeValueDetailView.as_view(),
        name="attribute-value-detail",
    ),
    path(
        "option-groups/",
        StaffOptionGroupListCreateView.as_view(),
        name="option-group-list",
    ),
    path(
        "option-groups/<uuid:pk>/",
        StaffOptionGroupDetailView.as_view(),
        name="option-group-detail",
    ),
    path("options/", StaffOptionListCreateView.as_view(), name="option-list"),
    path(
        "options/<uuid:pk>/",
        StaffOptionDetailView.as_view(),
        name="option-detail",
    ),
    path(
        "option-values/",
        StaffOptionValueListCreateView.as_view(),
        name="option-value-list",
    ),
    path(
        "option-values/<uuid:pk>/",
        StaffOptionValueDetailView.as_view(),
        name="option-value-detail",
    ),
    path("variants/", StaffVariantListCreateView.as_view(), name="variant-list"),
    path(
        "variants/<uuid:pk>/",
        StaffVariantDetailView.as_view(),
        name="variant-detail",
    ),
    path("images/", StaffImageListCreateView.as_view(), name="image-list"),
    path(
        "images/<uuid:pk>/",
        StaffImageDetailView.as_view(),
        name="image-detail",
    ),
    path(
        "documents/",
        StaffDocumentListCreateView.as_view(),
        name="document-list",
    ),
    path(
        "documents/<uuid:pk>/",
        StaffDocumentDetailView.as_view(),
        name="document-detail",
    ),
]
