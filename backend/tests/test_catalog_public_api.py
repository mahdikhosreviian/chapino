import pytest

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
    ProductionMethod,
)
from tests.catalog_helpers import (
    make_category,
    make_method,
    make_option_value,
    make_product,
)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("query", ["كارت ويزيت ١٢", "کارت ویزیت 12", "کارت ویزیت ۱۲"])
def test_public_search_normalizes_both_keyboards(api_client, query):
    product = make_product(name="كارت وی‌زیت ۱۲", is_published=True)
    make_product(name="کارت ویزیت ۱۲", is_published=False)
    response = api_client.get("/api/v1/catalog/products/", {"search": query})
    assert response.status_code == 200
    assert [row["name"] for row in response.json()["results"]] == [product.name]


def test_catalog_page_size_is_optional_and_bounded(api_client):
    from apps.catalog.api.public_views import PublicProductPagination
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory

    pagination = PublicProductPagination()
    factory = APIRequestFactory()
    for params, expected in [({}, pagination.page_size), ({"page_size": 999}, 60)]:
        assert pagination.get_page_size(Request(factory.get("/", params))) == expected
    make_product(is_published=True)
    make_product(is_published=True)
    result = api_client.get("/api/v1/catalog/products/", {"page_size": 1}).json()
    assert result["count"] == 2 and len(result["results"]) == 1 and result["next"]


def test_seeded_categories_and_methods_are_public(api_client):
    assert ProductCategory.objects.count() == 15
    assert ProductionMethod.objects.count() == 9

    categories = api_client.get("/api/v1/catalog/categories/")
    methods = api_client.get("/api/v1/catalog/production-methods/")

    assert categories.status_code == 200
    assert categories.json()["count"] == 15
    codes = {item["code"] for item in categories.json()["results"]}
    assert "paper_office" in codes
    method_codes = {item["code"] for item in methods.json()["results"]}
    assert method_codes == {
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


def test_public_catalog_hides_unpublished_and_inactive_records(api_client):
    category = make_category(code="public-cat")
    visible = make_product(
        category,
        sku="PUBLIC-1",
        slug="public-1",
        is_active=True,
        is_published=True,
    )
    draft = make_product(
        category,
        sku="DRAFT-1",
        slug="draft-1",
        is_active=True,
        is_published=False,
    )
    inactive = make_product(
        category,
        sku="INACTIVE-1",
        slug="inactive-1",
        is_active=False,
        is_published=True,
    )
    inactive_category = make_category(code="hidden-cat", is_active=False)
    hidden_category_product = make_product(
        inactive_category,
        sku="HIDDEN-CAT-1",
        slug="hidden-cat-1",
        is_active=True,
        is_published=True,
    )
    inactive_method = make_method(code="hidden-method", is_active=False)

    listing = api_client.get("/api/v1/catalog/products/")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    assert listing.json()["results"][0]["id"] == str(visible.id)
    for product in (draft, inactive, hidden_category_product):
        response = api_client.get(f"/api/v1/catalog/products/{product.id}/")
        assert response.status_code == 404

    assert (
        api_client.get(f"/api/v1/catalog/categories/{inactive_category.id}/").status_code
        == 404
    )
    category_list = api_client.get("/api/v1/catalog/categories/?search=hidden-cat")
    assert category_list.json()["count"] == 0
    assert (
        api_client.get(
            f"/api/v1/catalog/production-methods/{inactive_method.id}/"
        ).status_code
        == 404
    )

    inactive_parent = make_category(code="hidden-parent", is_active=False)
    active_child = make_category(
        code="visible-child", parent=inactive_parent, is_active=True
    )
    child_detail = api_client.get(
        f"/api/v1/catalog/categories/{active_child.id}/"
    )
    assert child_detail.status_code == 200
    assert child_detail.json()["parent"] is None
    assert str(inactive_parent.id) not in child_detail.content.decode()


def test_all_six_availability_statuses_and_out_of_stock_discovery(api_client):
    expected = {
        "available",
        "out_of_stock",
        "quote_required",
        "supplier_sourced",
        "temporarily_unavailable",
        "discontinued",
    }
    assert set(Product.AvailabilityStatus.values) == expected

    category = make_category()
    products = {}
    for status in sorted(expected):
        overrides = {
            "availability_status": status,
            "is_active": True,
            "is_published": True,
        }
        if status == "supplier_sourced":
            overrides["supplier_source"] = "Partner print shop"
            overrides["supplier_lead_time_days"] = 4
        products[status] = make_product(
            category,
            sku=f"STATUS-{status.upper()}",
            slug=f"status-{status.replace('_', '-')}",
            **overrides,
        )

    listing = api_client.get("/api/v1/catalog/products/")
    assert listing.status_code == 200
    assert listing.json()["count"] == 6
    assert {
        item["availability_status"] for item in listing.json()["results"]
    } == expected

    filtered = api_client.get(
        "/api/v1/catalog/products/?availability_status=out_of_stock"
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1
    assert (
        filtered.json()["results"][0]["id"] == str(products["out_of_stock"].id)
    )

    detail = api_client.get(
        f"/api/v1/catalog/products/{products['out_of_stock'].id}/"
    )
    assert detail.status_code == 200
    assert detail.json()["availability_status"] == "out_of_stock"


def test_public_product_detail_exposes_catalog_data_without_internal_fields(
    api_client,
):
    category = make_category()
    product = make_product(
        category,
        sku="DETAIL-1",
        slug="detail-1",
        name="Searchable Detail Product",
        description="Full public description",
        availability_status="supplier_sourced",
        supplier_source="Secret Supplier LLC",
        supplier_lead_time_days=5,
        is_active=True,
        is_published=True,
    )
    attribute = ProductAttribute.objects.create(
        product=product,
        code="paper_size",
        label="Paper size",
        data_type="single_choice",
        options=["A4", "A3"],
        is_required=True,
        validation_rules={},
    )
    ProductAttributeValue.objects.create(attribute=attribute, value="A4")

    glossy = make_option_value(
        product,
        group_code="material",
        group_name="Material",
        option_code="paper",
        option_name="Paper",
        value_code="glossy",
        value_name="Glossy",
    )
    matte = make_option_value(
        product,
        group_code="material",
        option_code="paper",
        value_code="matte",
        value_name="Matte",
    )
    uv = make_option_value(
        product,
        group_code="material",
        option_code="method",
        option_name="Method",
        value_code="uv",
        value_name="UV",
    )
    offset = make_option_value(
        product,
        group_code="material",
        option_code="method",
        value_code="offset",
        value_name="Offset",
    )
    glossy.incompatible_values.set([uv])
    variant = services.create_variant(
        {
            "product": product,
            "sku": "DETAIL-VAR-1",
            "name": "Glossy Offset",
            "option_values": [glossy, offset],
        }
    )
    ProductImage.objects.create(
        product=product,
        url="https://cdn.example.com/images/detail.jpg",
        alt_text="Main image",
    )
    public_doc = ProductDocument.objects.create(
        product=product,
        title="Public brochure",
        url="https://cdn.example.com/docs/public.pdf",
        is_public=True,
    )
    private_doc = ProductDocument.objects.create(
        product=product,
        title="Private spec sheet",
        url="https://cdn.example.com/docs/private.pdf",
        is_public=False,
    )
    active_method = make_method(code="detail-uv")
    inactive_method = make_method(code="detail-hidden", is_active=False)
    ProductProductionMethod.objects.create(
        product=product, production_method=active_method
    )
    ProductProductionMethod.objects.create(
        product=product, production_method=inactive_method
    )

    listing = api_client.get("/api/v1/catalog/products/?search=Searchable")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    list_item = listing.json()["results"][0]
    for forbidden in (
        "supplier_source",
        "supplier_lead_time_days",
        "is_active",
        "is_published",
    ):
        assert forbidden not in list_item
    assert "Secret Supplier LLC" not in listing.content.decode()
    assert list_item["primary_image"]["url"] == (
        "https://cdn.example.com/images/detail.jpg"
    )

    response = api_client.get(f"/api/v1/catalog/products/{product.id}/")
    assert response.status_code == 200
    payload = response.json()
    body = response.content.decode()
    for forbidden in (
        "supplier_source",
        "supplier_lead_time_days",
        "is_active",
        "is_published",
    ):
        assert forbidden not in payload
    assert "Secret Supplier LLC" not in body
    assert "Private spec sheet" not in body
    assert "private.pdf" not in body

    assert payload["description"] == "Full public description"
    assert payload["availability_status"] == "supplier_sourced"
    assert payload["category"]["code"] == category.code
    assert [method["code"] for method in payload["production_methods"]] == [
        active_method.code
    ]
    assert payload["attributes"][0]["code"] == "paper_size"
    assert payload["attributes"][0]["validation_rules"] == {}
    assert payload["attributes"][0]["preset_value"] == "A4"
    assert payload["attributes"][0]["is_required"] is True

    groups = payload["option_groups"]
    assert len(groups) == 1
    options = groups[0]["options"]
    assert {option["code"] for option in options} == {"paper", "method"}
    values_by_code = {
        value["code"]: value
        for option in options
        for value in option["values"]
    }
    assert set(values_by_code) == {"glossy", "matte", "uv", "offset"}
    assert str(uv.id) in values_by_code["glossy"]["incompatible_value_ids"]
    assert str(glossy.id) in values_by_code["uv"]["incompatible_value_ids"]
    assert values_by_code["matte"]["incompatible_value_ids"] == []

    assert len(payload["variants"]) == 1
    assert payload["variants"][0]["id"] == str(variant.id)
    assert {item["code"] for item in payload["variants"][0]["option_values"]} == {
        "glossy",
        "offset",
    }
    assert payload["images"][0]["url"] == (
        "https://cdn.example.com/images/detail.jpg"
    )
    assert [doc["id"] for doc in payload["documents"]] == [str(public_doc.id)]
    assert payload["documents"][0]["title"] == "Public brochure"


def test_public_detail_hides_inactive_variants_options_and_attributes(
    api_client,
):
    product = make_product(is_published=True, is_active=True)
    active_attr = ProductAttribute.objects.create(
        product=product, code="active-attr", label="Active", data_type="text"
    )
    ProductAttribute.objects.create(
        product=product,
        code="inactive-attr",
        label="Inactive",
        data_type="text",
        is_active=False,
    )
    active_value = make_option_value(product, value_code="active-value")
    inactive_value = make_option_value(
        product, value_code="inactive-value", is_active=False
    )
    inactive_group = ProductOptionGroup.objects.create(
        product=product,
        code="inactive-group",
        name="Inactive group",
        is_active=False,
    )
    hidden_option = ProductOption.objects.create(
        group=inactive_group, code="hidden-option", name="Hidden"
    )
    hidden_value = ProductOptionValue.objects.create(
        option=hidden_option, code="hidden-child", name="Hidden child"
    )
    active_variant = services.create_variant(
        {
            "product": product,
            "sku": "ACTIVE-VAR",
            "name": "Active variant",
            "option_values": [active_value],
        }
    )
    inactive_variant = services.create_variant(
        {
            "product": product,
            "sku": "INACTIVE-VAR",
            "name": "Inactive variant",
            "option_values": [inactive_value],
        }
    )
    inactive_variant.is_active = False
    inactive_variant.save(update_fields=["is_active"])

    response = api_client.get(f"/api/v1/catalog/products/{product.id}/")
    assert response.status_code == 200
    payload = response.json()
    assert [attr["code"] for attr in payload["attributes"]] == ["active-attr"]
    assert [variant["id"] for variant in payload["variants"]] == [
        str(active_variant.id)
    ]
    group_codes = {group["code"] for group in payload["option_groups"]}
    assert "inactive-group" not in group_codes
    value_codes = {
        value["code"]
        for group in payload["option_groups"]
        for option in group["options"]
        for value in option["values"]
    }
    assert value_codes == {"active-value"}
    assert str(hidden_value.id) not in response.content.decode()


def test_public_product_filters_search_and_ordering(api_client):
    cat_one = make_category(code="filter-cat-one")
    cat_two = make_category(code="filter-cat-two")
    method_a = make_method(code="filter-method-a")
    method_b = make_method(code="filter-method-b")
    product_one = make_product(
        cat_one,
        sku="FILTER-A",
        slug="filter-a",
        name="Alpha Searchable",
        availability_status="out_of_stock",
        is_published=True,
    )
    product_two = make_product(
        cat_two,
        sku="FILTER-B",
        slug="filter-b",
        name="Zulu Other",
        availability_status="available",
        is_published=True,
    )
    hidden_method = make_method(code="filter-hidden-method", is_active=False)
    ProductProductionMethod.objects.create(
        product=product_one, production_method=method_a
    )
    ProductProductionMethod.objects.create(
        product=product_one, production_method=hidden_method
    )
    ProductProductionMethod.objects.create(
        product=product_two,
        production_method=method_b,
        is_available=False,
    )

    by_category = api_client.get(
        f"/api/v1/catalog/products/?category_code={cat_one.code}"
    )
    assert by_category.json()["count"] == 1
    assert by_category.json()["results"][0]["id"] == str(product_one.id)

    by_status = api_client.get(
        "/api/v1/catalog/products/?availability_status=available"
    )
    assert by_status.json()["count"] == 1
    assert by_status.json()["results"][0]["id"] == str(product_two.id)

    by_method = api_client.get(
        f"/api/v1/catalog/products/?production_method={method_a.code}"
    )
    assert by_method.json()["count"] == 1
    assert by_method.json()["results"][0]["id"] == str(product_one.id)

    hidden_method_filter = api_client.get(
        f"/api/v1/catalog/products/?production_method={hidden_method.code}"
    )
    assert hidden_method_filter.json()["count"] == 0
    unavailable_method_filter = api_client.get(
        f"/api/v1/catalog/products/?production_method={method_b.code}"
    )
    assert unavailable_method_filter.json()["count"] == 0

    searched = api_client.get("/api/v1/catalog/products/?search=Searchable")
    assert searched.json()["count"] == 1

    ordered = api_client.get("/api/v1/catalog/products/?ordering=-name")
    names = [item["name"] for item in ordered.json()["results"]]
    assert names == ["Zulu Other", "Alpha Searchable"]
