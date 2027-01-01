from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics
from rest_framework.filters import OrderingFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny

from apps.catalog import selectors

from .filters import CatalogSearchFilter, PublicProductFilter
from .serializers import (
    PublicCategorySerializer,
    PublicProductDetailSerializer,
    PublicProductListSerializer,
    PublicProductionMethodSerializer,
)


class CatalogListView(generics.ListAPIView):
    filter_backends = [DjangoFilterBackend, CatalogSearchFilter, OrderingFilter]


class PublicProductPagination(PageNumberPagination):
    page_size_query_param = "page_size"
    max_page_size = 60


class PublicCategoryListView(CatalogListView):
    serializer_class = PublicCategorySerializer
    permission_classes = [AllowAny]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code"]
    ordering = ["sort_order", "name", "code"]

    def get_queryset(self):
        return selectors.public_categories()


class PublicCategoryDetailView(generics.RetrieveAPIView):
    serializer_class = PublicCategorySerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        return selectors.public_categories()


class PublicProductionMethodListView(CatalogListView):
    serializer_class = PublicProductionMethodSerializer
    permission_classes = [AllowAny]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code"]
    ordering = ["sort_order", "name", "code"]

    def get_queryset(self):
        return selectors.public_production_methods()


class PublicProductionMethodDetailView(generics.RetrieveAPIView):
    serializer_class = PublicProductionMethodSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        return selectors.public_production_methods()


class PublicProductListView(CatalogListView):
    pagination_class = PublicProductPagination
    serializer_class = PublicProductListSerializer
    permission_classes = [AllowAny]
    filterset_class = PublicProductFilter
    search_fields = ["name", "sku", "short_description", "description"]
    ordering_fields = ["name", "sku", "created_at"]
    ordering = ["name", "sku"]

    def get_queryset(self):
        return selectors.public_products()


class PublicProductDetailView(generics.RetrieveAPIView):
    serializer_class = PublicProductDetailSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        return selectors.public_product_detail()
