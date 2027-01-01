"""Read-side query builders for public and staff catalog APIs."""

from django.db.models import Prefetch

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


def public_categories():
    return ProductCategory.objects.filter(is_active=True).select_related(
        "parent"
    )


def public_production_methods():
    return ProductionMethod.objects.filter(is_active=True)


def _public_method_links_prefetch():
    return Prefetch(
        "production_method_links",
        queryset=ProductProductionMethod.objects.filter(
            is_available=True,
            production_method__is_active=True,
        )
        .select_related("production_method")
        .order_by("production_method__sort_order", "production_method__name"),
    )


def _public_images_prefetch():
    return Prefetch(
        "images",
        queryset=ProductImage.objects.order_by("sort_order", "created_at"),
    )


def public_products():
    return (
        Product.objects.filter(
            is_active=True,
            is_published=True,
            category__is_active=True,
        )
        .select_related("category")
        .prefetch_related(
            _public_method_links_prefetch(),
            _public_images_prefetch(),
        )
    )


def public_product_detail():
    options_prefetch = Prefetch(
        "option_groups",
        queryset=ProductOptionGroup.objects.filter(is_active=True)
        .order_by("sort_order", "name", "code")
        .prefetch_related(
            Prefetch(
                "options",
                queryset=ProductOption.objects.filter(is_active=True)
                .order_by("sort_order", "name", "code")
                .prefetch_related(
                    Prefetch(
                        "values",
                        queryset=ProductOptionValue.objects.filter(
                            is_active=True
                        )
                        .order_by("sort_order", "name", "code")
                        .prefetch_related(
                            Prefetch(
                                "incompatible_values",
                                queryset=ProductOptionValue.objects.filter(
                                    is_active=True,
                                    option__is_active=True,
                                    option__group__is_active=True,
                                ).order_by(
                                    "option__sort_order",
                                    "option__name",
                                    "sort_order",
                                    "name",
                                    "code",
                                ),
                            )
                        ),
                    )
                ),
            )
        ),
    )
    variants_prefetch = Prefetch(
        "variants",
        queryset=ProductVariant.objects.filter(is_active=True)
        .order_by("name", "sku")
        .prefetch_related(
            Prefetch(
                "option_values",
                queryset=ProductOptionValue.objects.filter(
                    is_active=True,
                    option__is_active=True,
                    option__group__is_active=True,
                )
                .select_related("option")
                .order_by(
                    "option__sort_order",
                    "option__name",
                    "sort_order",
                    "name",
                    "code",
                ),
            )
        ),
    )
    attributes_prefetch = Prefetch(
        "attributes",
        queryset=ProductAttribute.objects.filter(is_active=True)
        .select_related("preset_value")
        .order_by("sort_order", "label", "code"),
    )
    documents_prefetch = Prefetch(
        "documents",
        queryset=ProductDocument.objects.filter(is_public=True).order_by(
            "sort_order", "title"
        ),
    )
    return (
        public_products()
        .prefetch_related(
            attributes_prefetch,
            options_prefetch,
            variants_prefetch,
            documents_prefetch,
        )
    )


# --- Staff querysets ---------------------------------------------------------


def staff_categories():
    return ProductCategory.objects.select_related("parent")


def staff_production_methods():
    return ProductionMethod.objects.all()


def staff_products():
    return Product.objects.select_related("category")


def staff_product_production_methods():
    return ProductProductionMethod.objects.select_related(
        "product", "production_method"
    )


def staff_attributes():
    return ProductAttribute.objects.select_related("product").select_related(
        "preset_value"
    )


def staff_attribute_values():
    return ProductAttributeValue.objects.select_related(
        "attribute", "attribute__product"
    )


def staff_option_groups():
    return ProductOptionGroup.objects.select_related("product")


def staff_options():
    return ProductOption.objects.select_related("group", "group__product")


def staff_option_values():
    return ProductOptionValue.objects.select_related(
        "option", "option__group", "option__group__product"
    ).prefetch_related("incompatible_values")


def staff_variants():
    return (
        ProductVariant.objects.select_related("product")
        .prefetch_related(
            Prefetch(
                "option_values",
                queryset=ProductOptionValue.objects.select_related(
                    "option", "option__group"
                ).order_by("option__sort_order", "sort_order", "name"),
            )
        )
    )


def staff_images():
    return ProductImage.objects.select_related("product")


def staff_documents():
    return ProductDocument.objects.select_related("product")
