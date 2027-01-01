from django.contrib import admin

from . import services
from .models import (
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


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "parent", "is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("code", "name")


@admin.register(ProductionMethod)
class ProductionMethodAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("code", "name")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "sku",
        "name",
        "category",
        "availability_status",
        "is_active",
        "is_published",
    )
    list_filter = (
        "availability_status",
        "is_active",
        "is_published",
        "category",
    )
    search_fields = ("sku", "name", "slug")


@admin.register(ProductProductionMethod)
class ProductProductionMethodAdmin(admin.ModelAdmin):
    list_display = ("product", "production_method", "is_available")
    list_filter = ("is_available", "production_method")
    search_fields = ("product__sku", "product__name", "production_method__name")


@admin.register(ProductAttribute)
class ProductAttributeAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "code",
        "label",
        "data_type",
        "is_required",
        "is_active",
    )
    list_filter = ("data_type", "is_required", "is_active")
    search_fields = ("product__sku", "code", "label")


@admin.register(ProductAttributeValue)
class ProductAttributeValueAdmin(admin.ModelAdmin):
    list_display = ("attribute", "value")


@admin.register(ProductOptionGroup)
class ProductOptionGroupAdmin(admin.ModelAdmin):
    list_display = ("product", "code", "name", "is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("product__sku", "code", "name")


@admin.register(ProductOption)
class ProductOptionAdmin(admin.ModelAdmin):
    list_display = ("group", "code", "name", "is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("group__name", "code", "name")


@admin.register(ProductOptionValue)
class ProductOptionValueAdmin(admin.ModelAdmin):
    list_display = ("option", "code", "name", "is_active", "sort_order")
    list_filter = ("is_active",)
    search_fields = ("option__name", "code", "name")
    filter_horizontal = ("incompatible_values",)


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("sku", "product", "name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("sku", "name", "product__sku")
    filter_horizontal = ("option_values",)

    def save_model(self, request, obj, form, change):
        values = list(form.cleaned_data.get("option_values") or [])
        obj.option_fingerprint = services.calculate_variant_fingerprint(
            obj.product_id, values
        )
        super().save_model(request, obj, form, change)


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "url", "alt_text", "sort_order")
    search_fields = ("product__sku", "alt_text", "url")


@admin.register(ProductDocument)
class ProductDocumentAdmin(admin.ModelAdmin):
    list_display = ("product", "title", "is_public", "sort_order")
    list_filter = ("is_public",)
    search_fields = ("product__sku", "title", "url")
