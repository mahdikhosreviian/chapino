from rest_framework import generics

from apps.accounts.api.permissions import (
    DjangoModelPermissionsWithView,
    IsStaffUser,
)
from apps.catalog import selectors, services

from .serializers import (
    StaffCategorySerializer,
    StaffDocumentSerializer,
    StaffImageSerializer,
    StaffOptionGroupSerializer,
    StaffOptionSerializer,
    StaffOptionValueSerializer,
    StaffProductAttributeSerializer,
    StaffProductAttributeValueSerializer,
    StaffProductProductionMethodSerializer,
    StaffProductSerializer,
    StaffProductionMethodSerializer,
    StaffVariantSerializer,
)

STAFF_PERMISSIONS = [IsStaffUser, DjangoModelPermissionsWithView]


class StaffCategoryListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffCategorySerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["parent", "is_active"]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code", "created_at"]
    ordering = ["sort_order", "name"]

    def get_queryset(self):
        return selectors.staff_categories()


class StaffCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffCategorySerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_categories()

    def perform_destroy(self, instance):
        services.delete_category(instance)


class StaffProductionMethodListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffProductionMethodSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["is_active"]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code", "created_at"]
    ordering = ["sort_order", "name"]

    def get_queryset(self):
        return selectors.staff_production_methods()


class StaffProductionMethodDetailView(
    generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffProductionMethodSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_production_methods()

    def perform_destroy(self, instance):
        services.delete_production_method(instance)


class StaffProductListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffProductSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = [
        "category",
        "availability_status",
        "is_active",
        "is_published",
    ]
    search_fields = ["sku", "name", "slug", "short_description"]
    ordering_fields = ["name", "sku", "created_at", "updated_at"]
    ordering = ["name", "sku"]

    def get_queryset(self):
        return selectors.staff_products()


class StaffProductDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffProductSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_products()

    def perform_destroy(self, instance):
        services.archive_product(instance)


class StaffProductProductionMethodListCreateView(
    generics.ListCreateAPIView
):
    serializer_class = StaffProductProductionMethodSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["product", "production_method", "is_available"]
    ordering_fields = ["created_at"]
    ordering = ["created_at"]

    def get_queryset(self):
        return selectors.staff_product_production_methods()


class StaffProductProductionMethodDetailView(
    generics.RetrieveUpdateDestroyAPIView
):
    serializer_class = StaffProductProductionMethodSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_product_production_methods()

    def perform_destroy(self, instance):
        services.delete_product_production_method(instance)


class StaffAttributeListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffProductAttributeSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["product", "data_type", "is_active"]
    search_fields = ["code", "label"]
    ordering_fields = ["sort_order", "label", "code", "created_at"]
    ordering = ["sort_order", "label"]

    def get_queryset(self):
        return selectors.staff_attributes()


class StaffAttributeDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffProductAttributeSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_attributes()

    def perform_destroy(self, instance):
        services.delete_attribute(instance)


class StaffAttributeValueListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffProductAttributeValueSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["attribute", "attribute__product"]
    ordering_fields = ["created_at"]
    ordering = ["created_at"]

    def get_queryset(self):
        return selectors.staff_attribute_values()


class StaffAttributeValueDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffProductAttributeValueSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_attribute_values()

    def perform_destroy(self, instance):
        services.delete_attribute_value(instance)


class StaffOptionGroupListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffOptionGroupSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["product", "is_active"]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code", "created_at"]
    ordering = ["sort_order", "name"]

    def get_queryset(self):
        return selectors.staff_option_groups()


class StaffOptionGroupDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffOptionGroupSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_option_groups()

    def perform_destroy(self, instance):
        services.delete_option_group(instance)


class StaffOptionListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffOptionSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["group", "is_active"]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code", "created_at"]
    ordering = ["sort_order", "name"]

    def get_queryset(self):
        return selectors.staff_options()


class StaffOptionDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffOptionSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_options()

    def perform_destroy(self, instance):
        services.delete_option(instance)


class StaffOptionValueListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffOptionValueSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["option", "is_active"]
    search_fields = ["code", "name"]
    ordering_fields = ["sort_order", "name", "code", "created_at"]
    ordering = ["sort_order", "name"]

    def get_queryset(self):
        return selectors.staff_option_values()


class StaffOptionValueDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffOptionValueSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_option_values()

    def perform_destroy(self, instance):
        services.delete_option_value(instance)


class StaffVariantListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffVariantSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["product", "is_active"]
    search_fields = ["sku", "name"]
    ordering_fields = ["sku", "name", "created_at"]
    ordering = ["name", "sku"]

    def get_queryset(self):
        return selectors.staff_variants()


class StaffVariantDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffVariantSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_variants()

    def perform_destroy(self, instance):
        services.delete_variant(instance)


class StaffImageListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffImageSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["product"]
    ordering_fields = ["sort_order", "created_at"]
    ordering = ["sort_order", "created_at"]

    def get_queryset(self):
        return selectors.staff_images()


class StaffImageDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffImageSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_images()

    def perform_destroy(self, instance):
        services.delete_image(instance)


class StaffDocumentListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffDocumentSerializer
    permission_classes = STAFF_PERMISSIONS
    filterset_fields = ["product", "is_public"]
    search_fields = ["title"]
    ordering_fields = ["sort_order", "title", "created_at"]
    ordering = ["sort_order", "title"]

    def get_queryset(self):
        return selectors.staff_documents()


class StaffDocumentDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = StaffDocumentSerializer
    permission_classes = STAFF_PERMISSIONS
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.staff_documents()

    def perform_destroy(self, instance):
        services.delete_document(instance)
