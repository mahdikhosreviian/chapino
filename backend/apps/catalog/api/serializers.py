"""Serializers for public and staff catalog APIs.

Public and staff serializers are deliberately separate so internal supplier
fields, private documents, and draft records can never leak into public output.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.catalog import services
from apps.catalog.models import (
    Product,
    ProductAttribute,
    ProductAttributeValue,
    ProductCategory,
    ProductDocument,
    ProductImage,
    ProductOption,
    ProductOptionGroup,
    ProductOptionValue,
    ProductProductionMethod,
    ProductVariant,
    ProductionMethod,
)
from apps.catalog.validators import validate_metadata_url


# --- Public serializers ------------------------------------------------------


class PublicCategorySummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = ["id", "code", "name"]
        read_only_fields = fields


class PublicCategorySerializer(serializers.ModelSerializer):
    parent = serializers.SerializerMethodField()

    class Meta:
        model = ProductCategory
        fields = [
            "id",
            "code",
            "name",
            "description",
            "parent",
            "sort_order",
        ]
        read_only_fields = fields

    @extend_schema_field(PublicCategorySummarySerializer(allow_null=True))
    def get_parent(self, obj: ProductCategory):
        parent = obj.parent
        if parent is None or not parent.is_active:
            return None
        return PublicCategorySummarySerializer(parent, context=self.context).data


class ProductionMethodSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductionMethod
        fields = ["id", "code", "name"]
        read_only_fields = fields


class PublicProductionMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductionMethod
        fields = ["id", "code", "name", "description", "sort_order"]
        read_only_fields = fields


class PublicImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "url", "alt_text", "sort_order"]
        read_only_fields = fields


class PublicDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductDocument
        fields = ["id", "title", "url", "sort_order"]
        read_only_fields = fields


class PublicAttributeSerializer(serializers.ModelSerializer):
    data_type_display = serializers.CharField(
        source="get_data_type_display", read_only=True
    )
    preset_value = serializers.SerializerMethodField()

    class Meta:
        model = ProductAttribute
        fields = [
            "id",
            "code",
            "label",
            "data_type",
            "data_type_display",
            "unit",
            "is_required",
            "options",
            "validation_rules",
            "sort_order",
            "preset_value",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.JSONField())
    def get_preset_value(self, obj: ProductAttribute):
        try:
            return obj.preset_value.value
        except ProductAttributeValue.DoesNotExist:
            return None


class PublicOptionValueSerializer(serializers.ModelSerializer):
    incompatible_value_ids = serializers.SerializerMethodField()

    class Meta:
        model = ProductOptionValue
        fields = [
            "id",
            "code",
            "name",
            "description",
            "sort_order",
            "incompatible_value_ids",
        ]
        read_only_fields = fields

    def get_incompatible_value_ids(self, obj: ProductOptionValue) -> list[str]:
        return [str(value.pk) for value in obj.incompatible_values.all()]


class PublicOptionSerializer(serializers.ModelSerializer):
    values = PublicOptionValueSerializer(many=True, read_only=True)

    class Meta:
        model = ProductOption
        fields = [
            "id",
            "code",
            "name",
            "description",
            "sort_order",
            "values",
        ]
        read_only_fields = fields


class PublicOptionGroupSerializer(serializers.ModelSerializer):
    options = PublicOptionSerializer(many=True, read_only=True)

    class Meta:
        model = ProductOptionGroup
        fields = [
            "id",
            "code",
            "name",
            "description",
            "sort_order",
            "options",
        ]
        read_only_fields = fields


class OptionValueBriefSerializer(serializers.ModelSerializer):
    option_id = serializers.UUIDField(read_only=True)
    option_code = serializers.CharField(
        source="option.code", read_only=True
    )
    option_name = serializers.CharField(
        source="option.name", read_only=True
    )

    class Meta:
        model = ProductOptionValue
        fields = [
            "id",
            "code",
            "name",
            "option_id",
            "option_code",
            "option_name",
        ]
        read_only_fields = fields


class PublicVariantSerializer(serializers.ModelSerializer):
    option_values = OptionValueBriefSerializer(many=True, read_only=True)

    class Meta:
        model = ProductVariant
        fields = ["id", "sku", "name", "option_values"]
        read_only_fields = fields


class PublicProductListSerializer(serializers.ModelSerializer):
    category = PublicCategorySummarySerializer(read_only=True)
    availability_status_display = serializers.CharField(
        source="get_availability_status_display", read_only=True
    )
    production_methods = serializers.SerializerMethodField()
    primary_image = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "slug",
            "category",
            "short_description",
            "availability_status",
            "availability_status_display",
            "production_methods",
            "primary_image",
        ]
        read_only_fields = fields

    def get_production_methods(self, obj: Product) -> list[dict]:
        return [
            ProductionMethodSummarySerializer(
                link.production_method, context=self.context
            ).data
            for link in obj.production_method_links.all()
        ]

    @extend_schema_field(PublicImageSerializer)
    def get_primary_image(self, obj: Product):
        images = list(obj.images.all())
        if not images:
            return None
        return PublicImageSerializer(images[0], context=self.context).data


class PublicProductDetailSerializer(PublicProductListSerializer):
    attributes = PublicAttributeSerializer(many=True, read_only=True)
    option_groups = PublicOptionGroupSerializer(many=True, read_only=True)
    variants = PublicVariantSerializer(many=True, read_only=True)
    images = PublicImageSerializer(many=True, read_only=True)
    documents = PublicDocumentSerializer(many=True, read_only=True)

    class Meta(PublicProductListSerializer.Meta):
        fields = [
            *PublicProductListSerializer.Meta.fields,
            "description",
            "attributes",
            "option_groups",
            "variants",
            "images",
            "documents",
        ]
        read_only_fields = fields


# --- Staff serializers -------------------------------------------------------


class ServiceWriteMixin:
    """Delegate serializer writes to catalog services."""

    service_create = None
    service_update = None

    def create(self, validated_data):
        return type(self).service_create(validated_data)

    def update(self, instance, validated_data):
        return type(self).service_update(instance, validated_data)


class StaffCategorySerializer(ServiceWriteMixin, serializers.ModelSerializer):
    service_create = services.create_category
    service_update = services.update_category

    class Meta:
        model = ProductCategory
        fields = [
            "id",
            "parent",
            "code",
            "name",
            "description",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffProductionMethodSerializer(
    ServiceWriteMixin, serializers.ModelSerializer
):
    service_create = services.create_production_method
    service_update = services.update_production_method

    class Meta:
        model = ProductionMethod
        fields = [
            "id",
            "code",
            "name",
            "description",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffProductSerializer(ServiceWriteMixin, serializers.ModelSerializer):
    service_create = services.create_product
    service_update = services.update_product
    availability_status_display = serializers.CharField(
        source="get_availability_status_display", read_only=True
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "category",
            "sku",
            "name",
            "slug",
            "short_description",
            "description",
            "availability_status",
            "availability_status_display",
            "supplier_source",
            "supplier_lead_time_days",
            "is_active",
            "is_published",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffProductProductionMethodSerializer(
    ServiceWriteMixin, serializers.ModelSerializer
):
    service_create = services.create_product_production_method
    service_update = services.update_product_production_method

    class Meta:
        model = ProductProductionMethod
        fields = [
            "id",
            "product",
            "production_method",
            "is_available",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffProductAttributeSerializer(
    ServiceWriteMixin, serializers.ModelSerializer
):
    service_create = services.create_attribute
    service_update = services.update_attribute
    data_type_display = serializers.CharField(
        source="get_data_type_display", read_only=True
    )
    preset_value = serializers.SerializerMethodField()

    class Meta:
        model = ProductAttribute
        fields = [
            "id",
            "product",
            "code",
            "label",
            "data_type",
            "data_type_display",
            "unit",
            "is_required",
            "options",
            "validation_rules",
            "sort_order",
            "is_active",
            "preset_value",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "preset_value",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(serializers.JSONField())
    def get_preset_value(self, obj: ProductAttribute):
        try:
            return obj.preset_value.value
        except ProductAttributeValue.DoesNotExist:
            return None


class StaffProductAttributeValueSerializer(
    ServiceWriteMixin, serializers.ModelSerializer
):
    service_create = services.create_attribute_value
    service_update = services.update_attribute_value

    class Meta:
        model = ProductAttributeValue
        fields = ["id", "attribute", "value", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffOptionGroupSerializer(
    ServiceWriteMixin, serializers.ModelSerializer
):
    service_create = services.create_option_group
    service_update = services.update_option_group

    class Meta:
        model = ProductOptionGroup
        fields = [
            "id",
            "product",
            "code",
            "name",
            "description",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffOptionSerializer(ServiceWriteMixin, serializers.ModelSerializer):
    service_create = services.create_option
    service_update = services.update_option

    class Meta:
        model = ProductOption
        fields = [
            "id",
            "group",
            "code",
            "name",
            "description",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffOptionValueSerializer(
    ServiceWriteMixin, serializers.ModelSerializer
):
    service_create = services.create_option_value
    service_update = services.update_option_value
    incompatible_value_ids = serializers.PrimaryKeyRelatedField(
        source="incompatible_values",
        queryset=ProductOptionValue.objects.all(),
        many=True,
        required=False,
    )

    class Meta:
        model = ProductOptionValue
        fields = [
            "id",
            "option",
            "code",
            "name",
            "description",
            "sort_order",
            "is_active",
            "incompatible_value_ids",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class StaffVariantSerializer(ServiceWriteMixin, serializers.ModelSerializer):
    service_create = services.create_variant
    service_update = services.update_variant
    option_value_ids = serializers.PrimaryKeyRelatedField(
        source="option_values",
        queryset=ProductOptionValue.objects.all(),
        many=True,
        required=False,
    )
    option_values = OptionValueBriefSerializer(many=True, read_only=True)

    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "product",
            "sku",
            "name",
            "is_active",
            "option_value_ids",
            "option_values",
            "option_fingerprint",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "option_values",
            "option_fingerprint",
            "created_at",
            "updated_at",
        ]


class StaffImageSerializer(ServiceWriteMixin, serializers.ModelSerializer):
    service_create = services.create_image
    service_update = services.update_image

    class Meta:
        model = ProductImage
        fields = [
            "id",
            "product",
            "url",
            "alt_text",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_url(self, value: str) -> str:
        try:
            validate_metadata_url(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value


class StaffDocumentSerializer(ServiceWriteMixin, serializers.ModelSerializer):
    service_create = services.create_document
    service_update = services.update_document

    class Meta:
        model = ProductDocument
        fields = [
            "id",
            "product",
            "title",
            "url",
            "is_public",
            "sort_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_url(self, value: str) -> str:
        try:
            validate_metadata_url(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value
