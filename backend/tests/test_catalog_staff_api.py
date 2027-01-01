import pytest
from django.db.models.deletion import ProtectedError

from apps.catalog import services
from apps.catalog.models import (
    Product,
    ProductAttribute,
    ProductAttributeValue,
    ProductCategory,
    ProductDocument,
    ProductImage,
    ProductOptionGroup,
    ProductOptionValue,
    ProductProductionMethod,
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


def test_staff_category_crud_and_in_use_delete_conflict(api_client):
    authenticate(api_client, full_catalog_staff())
    category = make_category(code="manage-cat", name="Manage Cat")
    other = make_category(code="move-cat", name="Move Cat")

    listing = api_client.get("/api/v1/catalog/admin/categories/")
    assert listing.status_code == 200
    assert listing.json()["count"] == 17

    created = api_client.post(
        "/api/v1/catalog/admin/categories/",
        {"code": "new-cat", "name": "New Cat"},
        format="json",
    )
    assert created.status_code == 201
    created_id = created.json()["id"]

    updated = api_client.patch(
        f"/api/v1/catalog/admin/categories/{created_id}/",
        {"name": "Updated Cat", "parent": str(category.id)},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Cat"
    assert updated.json()["parent"] == str(category.id)

    duplicate = api_client.post(
        "/api/v1/catalog/admin/categories/",
        {"code": "manage-cat", "name": "Duplicate"},
        format="json",
    )
    assert duplicate.status_code == 400

    in_use_product = make_product(other)
    blocked = api_client.delete(f"/api/v1/catalog/admin/categories/{other.id}/")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "category_in_use"
    assert ProductCategory.objects.filter(pk=other.pk).exists()

    Product.objects.filter(pk=in_use_product.pk).delete()
    deleted = api_client.delete(f"/api/v1/catalog/admin/categories/{other.id}/")
    assert deleted.status_code == 204
    assert not ProductCategory.objects.filter(pk=other.pk).exists()

    deleted_child = api_client.delete(
        f"/api/v1/catalog/admin/categories/{created_id}/"
    )
    assert deleted_child.status_code == 204
    assert ProductCategory.objects.filter(pk=category.pk).exists()


def test_staff_production_method_crud_and_linked_delete_conflict(api_client):
    authenticate(api_client, full_catalog_staff())
    listing = api_client.get("/api/v1/catalog/admin/production-methods/")
    assert listing.status_code == 200
    assert listing.json()["count"] == 9

    created = api_client.post(
        "/api/v1/catalog/admin/production-methods/",
        {"code": "custom-method", "name": "Custom Method"},
        format="json",
    )
    assert created.status_code == 201
    method_id = created.json()["id"]

    updated = api_client.patch(
        f"/api/v1/catalog/admin/production-methods/{method_id}/",
        {"name": "Custom Method Updated", "sort_order": 3},
        format="json",
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Custom Method Updated"

    product = make_product()
    link = api_client.post(
        "/api/v1/catalog/admin/product-production-methods/",
        {
            "product": str(product.id),
            "production_method": method_id,
            "is_available": True,
        },
        format="json",
    )
    assert link.status_code == 201
    assert ProductProductionMethod.objects.filter(
        product=product, production_method_id=method_id
    ).exists()

    duplicate_link = api_client.post(
        "/api/v1/catalog/admin/product-production-methods/",
        {"product": str(product.id), "production_method": method_id},
        format="json",
    )
    assert duplicate_link.status_code == 400

    blocked = api_client.delete(
        f"/api/v1/catalog/admin/production-methods/{method_id}/"
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "production_method_in_use"
    assert ProductionMethod.objects.filter(pk=method_id).exists()

    removed_link = api_client.delete(
        f"/api/v1/catalog/admin/product-production-methods/{link.json()['id']}/"
    )
    assert removed_link.status_code == 204
    deleted_method = api_client.delete(
        f"/api/v1/catalog/admin/production-methods/{method_id}/"
    )
    assert deleted_method.status_code == 204


def test_staff_product_crud_archive_and_supplier_validation(api_client):
    authenticate(api_client, full_catalog_staff())
    category = make_category()

    invalid_missing = api_client.post(
        "/api/v1/catalog/admin/products/",
        {
            "category": str(category.id),
            "sku": "SUP-ERR-1",
            "name": "Supplier product",
            "slug": "supplier-product-1",
            "availability_status": "supplier_sourced",
        },
        format="json",
    )
    assert invalid_missing.status_code == 400
    details = invalid_missing.json()["error"]["details"]
    assert "supplier_source" in details
    assert "supplier_lead_time_days" in details

    invalid_lead_time = api_client.post(
        "/api/v1/catalog/admin/products/",
        {
            "category": str(category.id),
            "sku": "SUP-ERR-2",
            "name": "Supplier product 2",
            "slug": "supplier-product-2",
            "availability_status": "supplier_sourced",
            "supplier_source": "Partner",
            "supplier_lead_time_days": 0,
        },
        format="json",
    )
    assert invalid_lead_time.status_code == 400

    created = api_client.post(
        "/api/v1/catalog/admin/products/",
        {
            "category": str(category.id),
            "sku": "STAFF-PROD-1",
            "name": "Staff Product",
            "slug": "staff-product-1",
            "availability_status": "supplier_sourced",
            "supplier_source": "Partner",
            "supplier_lead_time_days": 3,
            "is_active": True,
            "is_published": True,
        },
        format="json",
    )
    assert created.status_code == 201
    payload = created.json()
    assert payload["supplier_source"] == "Partner"
    assert payload["supplier_lead_time_days"] == 3
    product_id = payload["id"]

    patched = api_client.patch(
        f"/api/v1/catalog/admin/products/{product_id}/",
        {
            "availability_status": "out_of_stock",
            "name": "Staff Product Updated",
        },
        format="json",
    )
    assert patched.status_code == 200
    assert patched.json()["availability_status"] == "out_of_stock"

    missing_after_partial = api_client.patch(
        f"/api/v1/catalog/admin/products/{product_id}/",
        {
            "availability_status": "supplier_sourced",
            "supplier_source": "",
        },
        format="json",
    )
    assert missing_after_partial.status_code == 400

    duplicate = api_client.post(
        "/api/v1/catalog/admin/products/",
        {
            "category": str(category.id),
            "sku": "STAFF-PROD-1",
            "name": "Duplicate SKU",
            "slug": "staff-product-dup",
        },
        format="json",
    )
    assert duplicate.status_code == 400

    filtered = api_client.get(
        "/api/v1/catalog/admin/products/?search=Updated&is_published=true"
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1

    deleted = api_client.delete(
        f"/api/v1/catalog/admin/products/{product_id}/"
    )
    assert deleted.status_code == 204
    archived = Product.objects.get(pk=product_id)
    assert archived.is_active is False
    assert archived.is_published is False
    assert (
        api_client.get(f"/api/v1/catalog/products/{product_id}/").status_code
        == 404
    )


def test_staff_variant_crud_and_unique_combination(api_client):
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

    created = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "VAR-API-1",
            "name": "Glossy UV",
            "option_value_ids": [str(glossy.id), str(uv.id)],
        },
        format="json",
    )
    assert created.status_code == 201
    variant = created.json()
    assert len(variant["option_fingerprint"]) == 64
    assert set(variant["option_value_ids"]) == {str(glossy.id), str(uv.id)}
    assert {item["code"] for item in variant["option_values"]} == {
        "glossy",
        "uv",
    }

    reversed_order_duplicate = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "VAR-API-2",
            "name": "Duplicate combo",
            "option_value_ids": [str(uv.id), str(glossy.id)],
        },
        format="json",
    )
    assert reversed_order_duplicate.status_code == 400
    assert "option_value_ids" in reversed_order_duplicate.json()["error"]["details"]

    same_option = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "VAR-API-3",
            "name": "Two papers",
            "option_value_ids": [str(glossy.id), str(matte.id)],
        },
        format="json",
    )
    assert same_option.status_code == 400

    second = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "VAR-API-4",
            "name": "Matte UV",
            "option_value_ids": [str(matte.id), str(uv.id)],
        },
        format="json",
    )
    assert second.status_code == 201
    second_id = second.json()["id"]

    move_to_duplicate = api_client.patch(
        f"/api/v1/catalog/admin/variants/{second_id}/",
        {"option_value_ids": [str(glossy.id), str(uv.id)]},
        format="json",
    )
    assert move_to_duplicate.status_code == 400

    changed_name = api_client.patch(
        f"/api/v1/catalog/admin/variants/{second_id}/",
        {"name": "Renamed variant"},
        format="json",
    )
    assert changed_name.status_code == 200
    assert changed_name.json()["name"] == "Renamed variant"
    assert changed_name.json()["option_fingerprint"] == (
        second.json()["option_fingerprint"]
    )

    product_change = api_client.patch(
        f"/api/v1/catalog/admin/variants/{second_id}/",
        {
            "product": str(make_product().id),
            "option_value_ids": [],
        },
        format="json",
    )
    assert product_change.status_code == 400

    deleted = api_client.delete(
        f"/api/v1/catalog/admin/variants/{second_id}/"
    )
    assert deleted.status_code == 204


def test_staff_dynamic_attribute_crud_schema_and_preset_value(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()

    invalid_pattern = api_client.post(
        "/api/v1/catalog/admin/attributes/",
        {
            "product": str(product.id),
            "code": "bad-regex",
            "label": "Bad",
            "data_type": "text",
            "options": [],
            "validation_rules": {"pattern": "^[a-z]+$"},
        },
        format="json",
    )
    assert invalid_pattern.status_code == 400
    assert "validation_rules" in invalid_pattern.json()["error"]["details"]

    invalid_choice = api_client.post(
        "/api/v1/catalog/admin/attributes/",
        {
            "product": str(product.id),
            "code": "bad-choice",
            "label": "Bad choice",
            "data_type": "single_choice",
            "options": [],
        },
        format="json",
    )
    assert invalid_choice.status_code == 400

    created = api_client.post(
        "/api/v1/catalog/admin/attributes/",
        {
            "product": str(product.id),
            "code": "print-quality",
            "label": "Print quality",
            "data_type": "single_choice",
            "options": ["draft", "high"],
            "validation_rules": {},
            "is_required": True,
            "sort_order": 2,
        },
        format="json",
    )
    assert created.status_code == 201
    attribute = created.json()
    assert attribute["preset_value"] is None

    duplicate_code = api_client.post(
        "/api/v1/catalog/admin/attributes/",
        {
            "product": str(product.id),
            "code": "print-quality",
            "label": "Duplicate",
            "data_type": "text",
            "options": [],
        },
        format="json",
    )
    assert duplicate_code.status_code == 400

    preset = api_client.post(
        "/api/v1/catalog/admin/attribute-values/",
        {"attribute": attribute["id"], "value": "high"},
        format="json",
    )
    assert preset.status_code == 201
    preset_id = preset.json()["id"]

    duplicate_preset = api_client.post(
        "/api/v1/catalog/admin/attribute-values/",
        {"attribute": attribute["id"], "value": "draft"},
        format="json",
    )
    assert duplicate_preset.status_code == 400

    invalid_preset = api_client.patch(
        f"/api/v1/catalog/admin/attribute-values/{preset_id}/",
        {"value": "ultra"},
        format="json",
    )
    assert invalid_preset.status_code == 400
    assert "value" in invalid_preset.json()["error"]["details"]

    valid_preset = api_client.patch(
        f"/api/v1/catalog/admin/attribute-values/{preset_id}/",
        {"value": "draft"},
        format="json",
    )
    assert valid_preset.status_code == 200
    assert valid_preset.json()["value"] == "draft"

    attr_detail = api_client.get(
        f"/api/v1/catalog/admin/attributes/{attribute['id']}/"
    )
    assert attr_detail.status_code == 200
    assert attr_detail.json()["preset_value"] == "draft"

    move_attribute = api_client.patch(
        f"/api/v1/catalog/admin/attributes/{attribute['id']}/",
        {"product": str(make_product().id)},
        format="json",
    )
    assert move_attribute.status_code == 400

    deleted = api_client.delete(
        f"/api/v1/catalog/admin/attribute-values/{preset_id}/"
    )
    assert deleted.status_code == 204
    assert not ProductAttributeValue.objects.filter(pk=preset_id).exists()
    deleted_attr = api_client.delete(
        f"/api/v1/catalog/admin/attributes/{attribute['id']}/"
    )
    assert deleted_attr.status_code == 204


def test_staff_option_hierarchy_incompatibility_and_delete_protection(
    api_client,
):
    authenticate(api_client, full_catalog_staff())
    product = make_product()
    group_response = api_client.post(
        "/api/v1/catalog/admin/option-groups/",
        {"product": str(product.id), "code": "finish", "name": "Finish"},
        format="json",
    )
    assert group_response.status_code == 201
    group = group_response.json()

    option_response = api_client.post(
        "/api/v1/catalog/admin/options/",
        {"group": group["id"], "code": "coating", "name": "Coating"},
        format="json",
    )
    assert option_response.status_code == 201
    option = option_response.json()

    glossy_response = api_client.post(
        "/api/v1/catalog/admin/option-values/",
        {"option": option["id"], "code": "glossy", "name": "Glossy"},
        format="json",
    )
    assert glossy_response.status_code == 201
    glossy = glossy_response.json()

    matte_response = api_client.post(
        "/api/v1/catalog/admin/option-values/",
        {"option": option["id"], "code": "matte", "name": "Matte"},
        format="json",
    )
    assert matte_response.status_code == 201
    matte = matte_response.json()

    method_option = api_client.post(
        "/api/v1/catalog/admin/options/",
        {"group": group["id"], "code": "method", "name": "Method"},
        format="json",
    ).json()
    uv = api_client.post(
        "/api/v1/catalog/admin/option-values/",
        {"option": method_option["id"], "code": "uv", "name": "UV"},
        format="json",
    ).json()

    set_incompat = api_client.patch(
        f"/api/v1/catalog/admin/option-values/{glossy['id']}/",
        {"incompatible_value_ids": [uv["id"]]},
        format="json",
    )
    assert set_incompat.status_code == 200
    assert set_incompat.json()["incompatible_value_ids"] == [uv["id"]]

    symmetric = api_client.get(
        f"/api/v1/catalog/admin/option-values/{uv['id']}/"
    )
    assert symmetric.json()["incompatible_value_ids"] == [glossy["id"]]

    variant = api_client.post(
        "/api/v1/catalog/admin/variants/",
        {
            "product": str(product.id),
            "sku": "OPT-VAR-1",
            "name": "Glossy variant",
            "option_value_ids": [glossy["id"]],
        },
        format="json",
    )
    assert variant.status_code == 201

    for url in (
        f"/api/v1/catalog/admin/option-values/{glossy['id']}/",
        f"/api/v1/catalog/admin/options/{option['id']}/",
        f"/api/v1/catalog/admin/option-groups/{group['id']}/",
    ):
        blocked = api_client.delete(url)
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "catalog_item_in_use"

    assert api_client.delete(
        f"/api/v1/catalog/admin/variants/{variant.json()['id']}/"
    ).status_code == 204
    assert api_client.delete(
        f"/api/v1/catalog/admin/option-values/{glossy['id']}/"
    ).status_code == 204
    assert api_client.delete(
        f"/api/v1/catalog/admin/option-values/{matte['id']}/"
    ).status_code == 204
    assert api_client.delete(
        f"/api/v1/catalog/admin/option-values/{uv['id']}/"
    ).status_code == 204
    assert api_client.delete(
        f"/api/v1/catalog/admin/options/{option['id']}/"
    ).status_code == 204
    assert api_client.delete(
        f"/api/v1/catalog/admin/options/{method_option['id']}/"
    ).status_code == 204
    assert api_client.delete(
        f"/api/v1/catalog/admin/option-groups/{group['id']}/"
    ).status_code == 204


def test_staff_image_and_document_crud_and_url_validation(api_client):
    authenticate(api_client, full_catalog_staff())
    product = make_product()

    image = api_client.post(
        "/api/v1/catalog/admin/images/",
        {
            "product": str(product.id),
            "url": "https://cdn.example.com/image.png",
            "alt_text": "Sample",
            "sort_order": 1,
        },
        format="json",
    )
    assert image.status_code == 201
    image_id = image.json()["id"]

    for bad_url in (
        "ftp://cdn.example.com/image.png",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "/relative/path.png",
        "https://user:pass@cdn.example.com/image.png",
        "https://cdn.example.com/has space.png",
    ):
        rejected = api_client.post(
            "/api/v1/catalog/admin/images/",
            {"product": str(product.id), "url": bad_url},
            format="json",
        )
        assert rejected.status_code == 400, bad_url

    document = api_client.post(
        "/api/v1/catalog/admin/documents/",
        {
            "product": str(product.id),
            "title": "Private guide",
            "url": "http://cdn.example.com/guide.pdf",
            "is_public": False,
        },
        format="json",
    )
    assert document.status_code == 201
    assert document.json()["is_public"] is False
    document_id = document.json()["id"]

    public_doc = api_client.patch(
        f"/api/v1/catalog/admin/documents/{document_id}/",
        {"is_public": True, "title": "Public guide"},
        format="json",
    )
    assert public_doc.status_code == 200
    assert public_doc.json()["is_public"] is True

    bad_document = api_client.post(
        "/api/v1/catalog/admin/documents/",
        {
            "product": str(product.id),
            "title": "Bad",
            "url": "file:///etc/passwd",
        },
        format="json",
    )
    assert bad_document.status_code == 400

    assert (
        api_client.get("/api/v1/catalog/admin/images/").json()["count"] == 1
    )
    assert (
        api_client.get(
            "/api/v1/catalog/admin/documents/?is_public=true"
        ).json()["count"]
        == 1
    )
    assert (
        api_client.delete(
            f"/api/v1/catalog/admin/images/{image_id}/"
        ).status_code
        == 204
    )
    assert (
        api_client.delete(
            f"/api/v1/catalog/admin/documents/{document_id}/"
        ).status_code
        == 204
    )
