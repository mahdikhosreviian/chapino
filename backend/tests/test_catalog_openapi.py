import pytest
import yaml

pytestmark = pytest.mark.django_db


def test_openapi_schema_includes_public_and_staff_catalog_routes(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    paths = schema["paths"]

    assert any("catalog/categories/" in path for path in paths)
    assert any("catalog/products/" in path for path in paths)
    assert any("catalog/production-methods/" in path for path in paths)
    assert any("catalog/admin/products/" in path for path in paths)
    assert any("catalog/admin/variants/" in path for path in paths)
    assert any("catalog/admin/attributes/" in path for path in paths)
    assert any("catalog/admin/option-values/" in path for path in paths)
    assert any("catalog/admin/documents/" in path for path in paths)
    assert "securitySchemes" in schema.get("components", {})
