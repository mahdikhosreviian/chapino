from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.catalog import services
from apps.catalog.models import (
    Product,
    ProductAttribute,
    ProductCategory,
    ProductOption,
    ProductOptionGroup,
    ProductOptionValue,
    ProductProductionMethod,
    ProductVariant,
)
from apps.catalog.seed_products import PRODUCTS, QUOTE_REQUIRED
from apps.catalog.validators import validate_attribute_schema
from apps.pricing.inputs import normalize_attribute_schema

EXPECTED_CATEGORIES = {
    "paper_office",
    "book_publishing",
    "wide_format_advertising",
    "packaging_box",
    "mug_tableware",
    "promotional_gifts",
    "textile_apparel",
    "uv_uv_dtf",
    "glow_reflective",
    "carpet_rug",
    "lanyard_bracelet",
    "digital_accessories",
    "engraving_industrial",
    "decorative_products",
    "design_specialized_services",
}

EXPECTED_METHODS = {
    "digital",
    "offset",
    "eco_solvent",
    "uv",
    "uv_dtf",
    "sublimation",
    "silkscreen",
    "thermal",
    "laser",
}

ALLOWED_PRODUCT_KEYS = {
    "category_code",
    "sku",
    "name",
    "slug",
    "short_description",
    "description",
    "availability_status",
    "is_active",
    "is_published",
    "production_methods",
    "attributes",
    "option_groups",
    "variants",
}


def _assert_no_internal_or_price_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            lowered = key.lower()
            assert "supplier" not in lowered
            assert "price" not in lowered
            assert "toman" not in lowered
            _assert_no_internal_or_price_keys(child)
    elif isinstance(value, list):
        for child in value:
            _assert_no_internal_or_price_keys(child)


def _catalog_counts() -> tuple[int, ...]:
    return (
        Product.objects.count(),
        ProductAttribute.objects.count(),
        ProductProductionMethod.objects.count(),
        ProductOptionGroup.objects.count(),
        ProductOption.objects.count(),
        ProductOptionValue.objects.count(),
        ProductVariant.objects.count(),
    )


def test_seed_product_definitions_are_complete_and_valid():
    assert len(PRODUCTS) == 46
    assert {item["category_code"] for item in PRODUCTS} == EXPECTED_CATEGORIES
    for category_code in EXPECTED_CATEGORIES:
        assert (
            sum(1 for item in PRODUCTS if item["category_code"] == category_code)
            >= 3
        )

    product_skus = [item["sku"] for item in PRODUCTS]
    slugs = [item["slug"] for item in PRODUCTS]
    assert len(set(product_skus)) == len(product_skus)
    assert len(set(slugs)) == len(slugs)

    used_methods: set[str] = set()
    variant_skus: list[str] = []
    for item in PRODUCTS:
        assert set(item) == ALLOWED_PRODUCT_KEYS
        assert item["availability_status"] == QUOTE_REQUIRED
        assert item["is_active"] is True
        assert item["is_published"] is True
        assert item["production_methods"]
        assert set(item["production_methods"]) <= EXPECTED_METHODS
        assert len(set(item["production_methods"])) == len(item["production_methods"])
        used_methods.update(item["production_methods"])
        assert item["attributes"]

        attribute_codes = [attribute["code"] for attribute in item["attributes"]]
        assert len(set(attribute_codes)) == len(attribute_codes)
        for attribute in item["attributes"]:
            validate_attribute_schema(
                attribute["data_type"],
                attribute["options"],
                attribute["validation_rules"],
            )
            normalize_attribute_schema(
                attribute["data_type"],
                attribute["options"],
                attribute["validation_rules"],
            )

        option_values: set[tuple[str, str]] = set()
        for group in item["option_groups"]:
            assert group["options"]
            for option in group["options"]:
                assert option["values"]
                for option_value in option["values"]:
                    key = (option["code"], option_value["code"])
                    assert key not in option_values
                    option_values.add(key)

        for variant in item["variants"]:
            variant_skus.append(variant["sku"])
            assert variant["option_values"]
            for option_code, value_code in variant["option_values"].items():
                assert (option_code, value_code) in option_values

    assert used_methods == EXPECTED_METHODS
    assert len(set(variant_skus)) == len(variant_skus)
    assert not set(product_skus) & set(variant_skus)


def test_seed_product_attribute_definitions_are_pricing_compatible():
    pricing_types = {
        "text",
        "integer",
        "decimal",
        "single_choice",
        "multi_choice",
        "boolean",
        "dimension",
        "color",
    }
    for item in PRODUCTS:
        for attribute in item["attributes"]:
            assert attribute["data_type"] in pricing_types
            assert attribute["data_type"] != "file"


@pytest.mark.django_db
def test_seed_command_creates_public_quote_required_products(api_client):
    output = StringIO()
    call_command("seed_catalog_products", stdout=output)

    assert Product.objects.count() == len(PRODUCTS)
    assert Product.objects.filter(availability_status=QUOTE_REQUIRED).count() == len(PRODUCTS)
    assert Product.objects.filter(is_active=True, is_published=True).count() == len(PRODUCTS)
    assert ProductCategory.objects.filter(products__isnull=True).count() == 0
    assert ProductProductionMethod.objects.count() == sum(
        len(item["production_methods"]) for item in PRODUCTS
    )
    assert ProductAttribute.objects.count() == sum(
        len(item["attributes"]) for item in PRODUCTS
    )
    assert ProductOptionGroup.objects.count() == sum(
        len(item["option_groups"]) for item in PRODUCTS
    )
    assert ProductVariant.objects.count() == sum(
        len(item["variants"]) for item in PRODUCTS
    )
    assert "46 created, 0 updated, 0 skipped" in output.getvalue()

    listing = api_client.get("/api/v1/catalog/products/")
    assert listing.status_code == 200
    payload = listing.json()
    assert payload["count"] == len(PRODUCTS)
    assert payload["results"]
    _assert_no_internal_or_price_keys(payload)

    by_category = api_client.get(
        "/api/v1/catalog/products/?category_code=paper_office"
    )
    assert by_category.status_code == 200
    assert by_category.json()["count"] == 4
    assert all(
        item["category"]["code"] == "paper_office"
        for item in by_category.json()["results"]
    )

    by_method = api_client.get(
        "/api/v1/catalog/products/?production_method=thermal"
    )
    assert by_method.status_code == 200
    thermal_results = by_method.json()["results"]
    assert by_method.json()["count"] >= 1
    assert all(
        any(method["code"] == "thermal" for method in item["production_methods"])
        for item in thermal_results
    )

    by_status = api_client.get(
        "/api/v1/catalog/products/?availability_status=quote_required"
    )
    assert by_status.status_code == 200
    assert by_status.json()["count"] == len(PRODUCTS)

    search = api_client.get("/api/v1/catalog/products/?search=ماگ")
    assert search.status_code == 200
    assert search.json()["count"] >= 1

    card = Product.objects.get(sku="CH-PO-01")
    detail = api_client.get(f"/api/v1/catalog/products/{card.id}/")
    assert detail.status_code == 200
    detail_payload = detail.json()
    _assert_no_internal_or_price_keys(detail_payload)
    assert detail_payload["slug"] == "business-card"
    assert detail_payload["availability_status"] == "quote_required"
    assert detail_payload["attributes"]
    assert detail_payload["option_groups"][0]["options"][0]["values"]
    assert {variant["sku"] for variant in detail_payload["variants"]} == {
        "CH-PO-01-MATTE",
        "CH-PO-01-GLOSS",
    }


@pytest.mark.django_db
def test_seed_command_is_idempotent_and_preserves_edits_by_default():
    call_command("seed_catalog_products", verbosity=0)
    product = Product.objects.get(sku="CH-PO-01")
    services.update_product(
        product, {"name": "نام ویرایش‌شده", "is_published": False}
    )
    attribute = ProductAttribute.objects.get(product=product, code="size")
    services.update_attribute(attribute, {"label": "برچسب ویرایش‌شده"})
    option_value = ProductOptionValue.objects.get(
        option__code="lamination", code="matte"
    )
    services.update_option_value(option_value, {"name": "نام ویرایش‌شده روکش"})
    variant = ProductVariant.objects.get(sku="CH-PO-01-MATTE")
    services.update_variant(variant, {"name": "نام ویرایش‌شده تنوع"})
    services.create_attribute(
        {
            "product": product,
            "code": "admin_extra",
            "label": "ویژگی مدیریت",
            "data_type": "text",
            "options": [],
            "validation_rules": {},
        }
    )

    counts_before = _catalog_counts()
    output = StringIO()
    call_command("seed_catalog_products", stdout=output)

    assert "0 created, 0 updated, 46 skipped" in output.getvalue()
    assert _catalog_counts() == counts_before
    product.refresh_from_db()
    assert product.name == "نام ویرایش‌شده"
    assert product.is_published is False
    attribute.refresh_from_db()
    assert attribute.label == "برچسب ویرایش‌شده"
    option_value.refresh_from_db()
    assert option_value.name == "نام ویرایش‌شده روکش"
    variant.refresh_from_db()
    assert variant.name == "نام ویرایش‌شده تنوع"
    assert ProductAttribute.objects.filter(
        product=product, code="admin_extra"
    ).exists()


@pytest.mark.django_db
def test_seed_command_refresh_restores_seed_metadata_and_preserves_extras():
    call_command("seed_catalog_products", verbosity=0)
    product = Product.objects.get(sku="CH-PO-01")
    services.update_product(
        product,
        {
            "name": "نام موقت",
            "slug": "temporary-slug",
            "is_active": False,
            "is_published": False,
            "supplier_source": "منبع موقت",
            "supplier_lead_time_days": 5,
        },
    )
    attribute = ProductAttribute.objects.get(product=product, code="size")
    services.update_attribute(
        attribute, {"label": "برچسب موقت", "sort_order": 99, "is_active": False}
    )
    group = ProductOptionGroup.objects.get(product=product, code="finish")
    services.update_option_group(group, {"name": "نام موقت گروه"})
    option = ProductOption.objects.get(group=group, code="lamination")
    services.update_option(option, {"name": "نام موقت گزینه"})
    option_value = ProductOptionValue.objects.get(option=option, code="matte")
    services.update_option_value(option_value, {"name": "نام موقت مقدار"})
    variant = ProductVariant.objects.get(sku="CH-PO-01-MATTE")
    services.update_variant(variant, {"name": "نام موقت تنوع"})
    link = ProductProductionMethod.objects.get(
        product=product, production_method__code="offset"
    )
    services.update_product_production_method(link, {"is_available": False})

    custom_attribute = services.create_attribute(
        {
            "product": product,
            "code": "admin_extra",
            "label": "ویژگی مدیریت",
            "data_type": "text",
            "options": [],
            "validation_rules": {},
        }
    )
    custom_group = services.create_option_group(
        {"product": product, "code": "admin_group", "name": "گروه مدیریت"}
    )
    services.create_option(
        {"group": custom_group, "code": "admin_option", "name": "گزینه مدیریت"}
    )
    counts_before = _catalog_counts()

    output = StringIO()
    call_command("seed_catalog_products", "--refresh", stdout=output)
    assert "0 created, 46 updated, 0 skipped" in output.getvalue()
    assert _catalog_counts() == counts_before

    product.refresh_from_db()
    assert product.name == "کارت ویزیت"
    assert product.slug == "business-card"
    assert product.is_active is True
    assert product.is_published is True
    assert product.availability_status == QUOTE_REQUIRED
    assert product.supplier_source == ""
    assert product.supplier_lead_time_days is None

    attribute.refresh_from_db()
    assert attribute.label == "اندازه کارت"
    assert attribute.sort_order == 2
    assert attribute.is_active is True
    group.refresh_from_db()
    assert group.name == "پایان‌بندی"
    option.refresh_from_db()
    assert option.name == "نوع روکش"
    option_value.refresh_from_db()
    assert option_value.name == "سلفون مات"
    variant.refresh_from_db()
    assert variant.name == "کارت ویزیت با روکش مات"
    link.refresh_from_db()
    assert link.is_available is True
    assert ProductAttribute.objects.filter(pk=custom_attribute.pk).exists()
    assert ProductOptionGroup.objects.filter(pk=custom_group.pk).exists()

    call_command("seed_catalog_products", "--refresh", verbosity=0)
    assert _catalog_counts() == counts_before


@pytest.mark.django_db
def test_seed_command_refresh_rolls_back_when_preset_conflicts_with_seed_schema():
    call_command("seed_catalog_products", verbosity=0)
    product = Product.objects.get(sku="CH-PO-01")
    attribute = ProductAttribute.objects.get(product=product, code="paper_type")
    services.update_attribute(attribute, {"options": ["تست"]})
    services.create_attribute_value({"attribute": attribute, "value": "تست"})
    services.update_product(product, {"name": "نام موقت"})

    with pytest.raises(CommandError):
        call_command("seed_catalog_products", "--refresh", verbosity=0)

    product.refresh_from_db()
    assert product.name == "نام موقت"
    attribute.refresh_from_db()
    assert attribute.options == ["تست"]


@pytest.mark.django_db
def test_seed_command_fails_closed_when_seed_category_is_missing():
    ProductCategory.objects.filter(code="paper_office").delete()

    with pytest.raises(CommandError) as excinfo:
        call_command("seed_catalog_products", verbosity=0)

    assert "paper_office" in str(excinfo.value)
    assert Product.objects.count() == 0
