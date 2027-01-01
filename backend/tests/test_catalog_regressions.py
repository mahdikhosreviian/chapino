import uuid
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.catalog import services
from apps.catalog.models import (
    Product,
    ProductAttribute,
    ProductAttributeValue,
    ProductCategory,
    ProductImage,
    ProductOptionValue,
    ProductProductionMethod,
    ProductVariant,
    ProductionMethod,
)
from tests.catalog_helpers import (
    full_catalog_staff,
    make_category,
    make_method,
    make_option_value,
    make_product,
)
from tests.utils import authenticate

pytestmark = pytest.mark.django_db


def test_category_cycle_prevention_api_service_and_database(api_client):
    authenticate(api_client, full_catalog_staff())
    root = make_category(code="cycle-root")
    child = make_category(code="cycle-child", parent=root)
    grandchild = make_category(code="cycle-grandchild", parent=child)

    for attempted_parent in (child, grandchild, root):
        response = api_client.patch(
            f"/api/v1/catalog/admin/categories/{root.id}/",
            {"parent": str(attempted_parent.id)},
            format="json",
        )
        assert response.status_code == 400
        assert "parent" in response.json()["error"]["details"]
        root.refresh_from_db()
        assert root.parent_id is None

    descendant_update = api_client.patch(
        f"/api/v1/catalog/admin/categories/{child.id}/",
        {"parent": str(grandchild.id)},
        format="json",
    )
    assert descendant_update.status_code == 400
    child.refresh_from_db()
    assert child.parent_id == root.id

    with pytest.raises(DRFValidationError):
        services.update_category(root, {"parent": child})

    root.parent = child
    with pytest.raises(DjangoValidationError):
        root.full_clean()
    root.refresh_from_db()

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            ProductCategory.objects.filter(pk=root.pk).update(parent_id=root.pk)

    blocked_parent_delete = api_client.delete(
        f"/api/v1/catalog/admin/categories/{root.id}/"
    )
    assert blocked_parent_delete.status_code == 409
    assert blocked_parent_delete.json()["error"]["code"] == "category_in_use"


def test_cross_product_reference_validation(api_client):
    authenticate(api_client, full_catalog_staff())
    product_a = make_product(sku="CROSS-A", slug="cross-a")
    product_b = make_product(sku="CROSS-B", slug="cross-b")
    value_a = make_option_value(
        product_a, option_code="paper", value_code="glossy"
    )
    value_b = make_option_value(
        product_b, option_code="paper", value_code="glossy"
    )
    value_a_same_option = make_option_value(
        product_a, option_code="paper", value_code="matte"
    )
    option_b = make_option_value(
        product_b, option_code="method", value_code="uv"
    ).option

    variant_with_foreign_value = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product_a.id),
            "sku": "CROSS-VAR",
            "name": "Foreign value",
            "option_value_ids": [str(value_b.id)],
        },
        format="json",
    )
    assert variant_with_foreign_value.status_code == 400
    details = variant_with_foreign_value.json()["error"]["details"]
    assert "option_value_ids" in details
    assert not ProductVariant.objects.filter(sku="CROSS-VAR").exists()

    cross_product_incompat = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{value_a.id}/",
        {"incompatible_value_ids": [str(value_b.id)]},
        format="json",
    )
    assert cross_product_incompat.status_code == 400
    assert "incompatible_value_ids" in cross_product_incompat.json()["error"]["details"]
    assert not value_a.incompatible_values.exists()

    self_incompat = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{value_a.id}/",
        {"incompatible_value_ids": [str(value_a.id)]},
        format="json",
    )
    assert self_incompat.status_code == 400

    same_option_incompat = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{value_a.id}/",
        {"incompatible_value_ids": [str(value_a_same_option.id)]},
        format="json",
    )
    assert same_option_incompat.status_code == 400
    assert "incompatible_value_ids" in same_option_incompat.json()["error"]["details"]

    group_a = value_a.option.group
    move_group = api_client.patch(
        f"/api/v1/catalog/admin/option-groups/{group_a.id}/",
        {"product": str(product_b.id)},
        format="json",
    )
    assert move_group.status_code == 400

    move_option_value = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{value_a.id}/",
        {"option": str(option_b.id)},
        format="json",
    )
    assert move_option_value.status_code == 400

    attribute = ProductAttribute.objects.create(
        product=product_a, code="cross-attr", label="Attr", data_type="text"
    )
    move_attribute = api_client.patch(
        f"/api/v1/catalog/admin/attributes/{attribute.id}/",
        {"product": str(product_b.id)},
        format="json",
    )
    assert move_attribute.status_code == 400

    image = ProductImage.objects.create(
        product=product_a, url="https://cdn.example.com/cross.png"
    )
    move_image = api_client.patch(
        f"/api/v1/catalog/admin/images/{image.id}/",
        {"product": str(product_b.id)},
        format="json",
    )
    assert move_image.status_code == 400

    method = make_method()
    link = ProductProductionMethod.objects.create(
        product=product_a, production_method=method
    )
    move_link = api_client.patch(
        f"/api/v1/catalog/admin/product-production-methods/{link.id}/",
        {"product": str(product_b.id)},
        format="json",
    )
    assert move_link.status_code == 400


def test_option_incompatibility_validation_and_symmetric_storage(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()
    glossy = make_option_value(
        product, option_code="paper", value_code="glossy"
    )
    matte = make_option_value(product, option_code="paper", value_code="matte")
    uv = make_option_value(
        product,
        option_code="method",
        option_name="Method",
        value_code="uv",
        value_name="UV",
    )
    offset = make_option_value(
        product,
        option_code="method",
        option_name="Method",
        value_code="offset",
        value_name="Offset",
    )

    set_uv = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{glossy.id}/",
        {"incompatible_value_ids": [str(uv.id)]},
        format="json",
    )
    assert set_uv.status_code == 200
    assert set_uv.json()["incompatible_value_ids"] == [str(uv.id)]
    assert api_client.get(
        f"/api/v1/catalog/admin/option-values/{uv.id}/"
    ).json()["incompatible_value_ids"] == [str(glossy.id)]

    replace_with_offset = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{glossy.id}/",
        {"incompatible_value_ids": [str(offset.id)]},
        format="json",
    )
    assert replace_with_offset.status_code == 200
    assert replace_with_offset.json()["incompatible_value_ids"] == [str(offset.id)]
    assert api_client.get(
        f"/api/v1/catalog/admin/option-values/{uv.id}/"
    ).json()["incompatible_value_ids"] == []
    assert api_client.get(
        f"/api/v1/catalog/admin/option-values/{offset.id}/"
    ).json()["incompatible_value_ids"] == [str(glossy.id)]

    clear_offset = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{offset.id}/",
        {"incompatible_value_ids": []},
        format="json",
    )
    assert clear_offset.status_code == 200
    assert api_client.get(
        f"/api/v1/catalog/admin/option-values/{glossy.id}/"
    ).json()["incompatible_value_ids"] == []

    # Re-add glossy -> UV and try to build an incompatible variant.
    assert api_client.patch(
        f"/api/v1/catalog/admin/option-values/{glossy.id}/",
        {"incompatible_value_ids": [str(uv.id)]},
        format="json",
    ).status_code == 200

    incompatible = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "INCOMPAT-VAR",
            "name": "Incompatible",
            "option_value_ids": [str(glossy.id), str(uv.id)],
        },
        format="json",
    )
    assert incompatible.status_code == 400
    assert "option_value_ids" in incompatible.json()["error"]["details"]
    assert not ProductVariant.objects.filter(sku="INCOMPAT-VAR").exists()

    compatible = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "COMPAT-VAR",
            "name": "Compatible",
            "option_value_ids": [str(glossy.id), str(offset.id)],
        },
        format="json",
    )
    assert compatible.status_code == 201

    incompatible_update = api_client.patch(
        f"/api/v1/catalog/admin/variants/{compatible.json()['id']}/",
        {"option_value_ids": [str(glossy.id), str(uv.id)]},
        format="json",
    )
    assert incompatible_update.status_code == 400
    assert api_client.get(
        f"/api/v1/catalog/admin/variants/{compatible.json()['id']}/"
    ).json()["option_fingerprint"] == compatible.json()["option_fingerprint"]

    # Incompatibility is successfully validated with compatible alternative.
    assert api_client.patch(
        f"/api/v1/catalog/admin/option-values/{glossy.id}/",
        {"incompatible_value_ids": [str(uv.id)]},
        format="json",
    ).status_code == 200
    invalid_matte_variant = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "MATTE-VAR",
            "name": "Matte",
            "option_value_ids": [str(matte.id), str(offset.id)],
        },
        format="json",
    )
    assert invalid_matte_variant.status_code == 201


def test_variant_validation_unique_combination_and_db_constraint(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()
    glossy = make_option_value(
        product, option_code="paper", value_code="glossy"
    )
    matte = make_option_value(product, option_code="paper", value_code="matte")
    uv = make_option_value(
        product,
        option_code="method",
        option_name="Method",
        value_code="uv",
        value_name="UV",
    )
    offset = make_option_value(
        product,
        option_code="method",
        value_code="offset",
        value_name="Offset",
    )

    first = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "UNIQUE-VAR-1",
            "name": "Glossy Offset",
            "option_value_ids": [str(glossy.id), str(offset.id)],
        },
        format="json",
    )
    assert first.status_code == 201
    first_fp = first.json()["option_fingerprint"]

    duplicate_reversed = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "UNIQUE-VAR-2",
            "name": "Duplicate",
            "option_value_ids": [str(offset.id), str(glossy.id)],
        },
        format="json",
    )
    assert duplicate_reversed.status_code == 400
    assert "option_value_ids" in duplicate_reversed.json()["error"]["details"]

    same_option = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "UNIQUE-VAR-3",
            "name": "Same option",
            "option_value_ids": [str(glossy.id), str(matte.id)],
        },
        format="json",
    )
    assert same_option.status_code == 400

    repeated_value = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "UNIQUE-VAR-4",
            "name": "Repeated value",
            "option_value_ids": [str(uv.id), str(uv.id)],
        },
        format="json",
    )
    assert repeated_value.status_code == 400

    second = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "UNIQUE-VAR-5",
            "name": "Matte UV",
            "option_value_ids": [str(matte.id), str(uv.id)],
        },
        format="json",
    )
    assert second.status_code == 201
    second_id = second.json()["id"]
    second_fp = second.json()["option_fingerprint"]
    assert second_fp != first_fp

    conflict_update = api_client.patch(
        f"/api/v1/catalog/admin/variants/{second_id}/",
        {
            "option_value_ids": [str(glossy.id), str(offset.id)],
        },
        format="json",
    )
    assert conflict_update.status_code == 400
    assert api_client.get(
        f"/api/v1/catalog/admin/variants/{second_id}/"
    ).json()["option_fingerprint"] == second_fp

    move_first = api_client.patch(
        f"/api/v1/catalog/admin/variants/{first.json()['id']}/",
        {"option_value_ids": [str(glossy.id), str(uv.id)]},
        format="json",
    )
    assert move_first.status_code == 200
    new_first_fp = move_first.json()["option_fingerprint"]
    assert new_first_fp not in {first_fp, second_fp}

    reuse_old_combination = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "UNIQUE-VAR-6",
            "name": "Reused old combo",
            "option_value_ids": [str(glossy.id), str(offset.id)],
        },
        format="json",
    )
    assert reuse_old_combination.status_code == 201

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            ProductVariant.objects.create(
                product=product,
                sku="RAW-DUPLICATE",
                option_fingerprint=reuse_old_combination.json()[
                    "option_fingerprint"
                ],
            )

    empty_first = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {"product": str(product.id), "sku": "EMPTY-VAR-1"},
        format="json",
    )
    empty_second = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {"product": str(product.id), "sku": "EMPTY-VAR-2"},
        format="json",
    )
    assert empty_first.status_code == 201
    assert empty_second.status_code == 400


def test_dynamic_attribute_schema_value_types_and_safe_rules(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()
    definitions = [
        (
            "text_attr",
            "text",
            [],
            {"min_length": 1, "max_length": 20},
            "hello",
            "",
        ),
        (
            "integer_attr",
            "integer",
            [],
            {"min_value": 1, "max_value": 10},
            5,
            11,
        ),
        (
            "decimal_attr",
            "decimal",
            [],
            {"min_value": 0.5, "max_value": 9.5},
            2.5,
            True,
        ),
        (
            "single_attr",
            "single_choice",
            ["a", "b"],
            {},
            "a",
            "z",
        ),
        (
            "multi_attr",
            "multi_choice",
            ["a", "b"],
            {"min_items": 1, "max_items": 2},
            ["a", "b"],
            ["a", "a"],
        ),
        ("boolean_attr", "boolean", [], {}, True, "true"),
        (
            "dimension_attr",
            "dimension",
            [],
            {},
            {"length": 10, "width": 20.5, "unit": "cm"},
            {"length": 0, "width": 1},
        ),
        (
            "file_attr",
            "file",
            [],
            {"allowed_extensions": ["pdf", "jpg"], "max_size_bytes": 1000},
            {
                "name": "spec.pdf",
                "url": "https://cdn.example.com/spec.pdf",
                "size_bytes": 500,
            },
            {"name": "spec.exe"},
        ),
        ("color_attr", "color", [], {}, "#A1b2C3", "red"),
    ]

    preset_ids = {}
    for code, data_type, options, rules, valid_value, invalid_value in definitions:
        created = api_client.post(
            "/api/v1/catalog/admin/attributes/",
            {
                "product": str(product.id),
                "code": code,
                "label": code.title(),
                "data_type": data_type,
                "options": options,
                "validation_rules": rules,
            },
            format="json",
        )
        assert created.status_code == 201, (code, created.content)
        attr_id = created.json()["id"]

        preset = api_client.post(
            "/api/v1/catalog/admin/attribute-values/",
            {"attribute": attr_id, "value": valid_value},
            format="json",
        )
        assert preset.status_code == 201, (code, preset.content)
        preset_id = preset.json()["id"]
        preset_ids[code] = preset_id

        invalid_preset = api_client.patch(
            f"/api/v1/catalog/admin/attribute-values/{preset_id}/",
            {"value": invalid_value},
            format="json",
        )
        assert invalid_preset.status_code == 400, (code, invalid_preset.content)
        assert "value" in invalid_preset.json()["error"]["details"]

    assert ProductAttribute.objects.filter(product=product).count() == 9
    assert ProductAttributeValue.objects.filter(
        attribute__product=product
    ).count() == 9

    invalid_schemas = [
        {
            "code": "bad-text-options",
            "data_type": "text",
            "options": ["not-allowed"],
            "validation_rules": {},
        },
        {
            "code": "bad-bounds",
            "data_type": "integer",
            "options": [],
            "validation_rules": {"min_value": 10, "max_value": 1},
        },
        {
            "code": "bad-pattern",
            "data_type": "text",
            "options": [],
            "validation_rules": {"pattern": ".*"},
        },
        {
            "code": "bad-eval",
            "data_type": "text",
            "options": [],
            "validation_rules": {"eval": "__import__('os')"},
        },
        {
            "code": "bad-extension",
            "data_type": "file",
            "options": [],
            "validation_rules": {"allowed_extensions": [".pdf"]},
        },
        {
            "code": "bad-size",
            "data_type": "file",
            "options": [],
            "validation_rules": {"max_size_bytes": 0},
        },
        {
            "code": "bad-neg-length",
            "data_type": "text",
            "options": [],
            "validation_rules": {"max_length": -1},
        },
        {
            "code": "bad-multi-max",
            "data_type": "multi_choice",
            "options": ["a"],
            "validation_rules": {"max_items": 2},
        },
    ]
    for schema in invalid_schemas:
        response = api_client.post(
            "/api/v1/catalog/admin/attributes/",
            {
                "product": str(product.id),
                "label": "Invalid schema",
                **schema,
            },
            format="json",
        )
        assert response.status_code == 400, schema["code"]


def test_file_attribute_metadata_rejects_non_http_url_and_extension(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()
    attribute = ProductAttribute.objects.create(
        product=product,
        code="file-default",
        label="File default",
        data_type="file",
        validation_rules={"allowed_extensions": ["pdf"], "max_size_bytes": 100},
    )
    bad_url = api_client.post(
        "/api/v1/catalog/admin/attribute-values/",
        {
            "attribute": str(attribute.id),
            "value": {"name": "spec.pdf", "url": "file:///etc/passwd"},
        },
        format="json",
    )
    assert bad_url.status_code == 400
    bad_size = api_client.post(
        "/api/v1/catalog/admin/attribute-values/",
        {
            "attribute": str(attribute.id),
            "value": {"name": "spec.pdf", "size_bytes": 101},
        },
        format="json",
    )
    assert bad_size.status_code == 400


def test_product_supplier_sourced_database_constraints(api_client):
    category = make_category()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Product.objects.create(
                category=category,
                sku="DB-SUP-1",
                name="Supplier",
                slug="db-sup-1",
                availability_status="supplier_sourced",
            )

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Product.objects.create(
                category=category,
                sku="DB-SUP-2",
                name="Supplier",
                slug="db-sup-2",
                availability_status="supplier_sourced",
                supplier_source="Partner",
                supplier_lead_time_days=0,
            )

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Product.objects.create(
                category=category,
                sku="DB-SUP-3",
                name="Bad lead time",
                slug="db-sup-3",
                availability_status="available",
                supplier_lead_time_days=0,
            )

    valid = Product.objects.create(
        category=category,
        sku="DB-SUP-4",
        name="Valid supplier",
        slug="db-sup-4",
        availability_status="supplier_sourced",
        supplier_source="Partner",
        supplier_lead_time_days=2,
    )
    assert valid.supplier_lead_time_days == 2

    with pytest.raises(DRFValidationError):
        services.create_product(
            {
                "category": category,
                "sku": "SVC-SUP-1",
                "name": "Service supplier",
                "slug": "svc-sup-1",
                "availability_status": "supplier_sourced",
            }
        )


def test_metadata_urls_are_not_fetched_during_write(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()
    with patch("urllib.request.urlopen") as urlopen, patch(
        "http.client.HTTPConnection.request"
    ) as http_request:
        image = api_client.post(
            "/api/v1/catalog/admin/images/",
            {
                "product": str(product.id),
                "url": "https://cdn.example.com/images/no-fetch.png",
            },
            format="json",
        )
        document = api_client.post(
            "/api/v1/catalog/admin/documents/",
            {
                "product": str(product.id),
                "title": "No fetch",
                "url": "http://cdn.example.com/docs/no-fetch.pdf",
            },
            format="json",
        )
    assert image.status_code == 201
    assert document.status_code == 201
    urlopen.assert_not_called()
    http_request.assert_not_called()
    assert ProductImage.objects.filter(product=product).count() == 1


def test_seeded_catalog_defaults_are_editable_and_deactivatable(api_client):
    authenticate(api_client, full_catalog_staff())
    category = ProductCategory.objects.get(code="paper_office")
    method = ProductionMethod.objects.get(code="uv")

    cat_update = api_client.patch(
        f"/api/v1/catalog/admin/categories/{category.id}/",
        {"name": "Edited paper category", "is_active": False},
        format="json",
    )
    assert cat_update.status_code == 200
    assert cat_update.json()["name"] == "Edited paper category"
    assert api_client.get(
        f"/api/v1/catalog/categories/{category.id}/"
    ).status_code == 404

    method_update = api_client.patch(
        f"/api/v1/catalog/admin/production-methods/{method.id}/",
        {"is_active": False},
        format="json",
    )
    assert method_update.status_code == 200
    assert method_update.json()["is_active"] is False
    methods = api_client.get("/api/v1/catalog/production-methods/").json()
    assert methods["count"] == 8
    assert "uv" not in {item["code"] for item in methods["results"]}
