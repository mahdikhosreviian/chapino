import pytest
import yaml

pytestmark = pytest.mark.django_db


def test_openapi_schema_is_generated(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200

    schema = yaml.safe_load(response.content)
    assert "openapi" in schema
    assert "paths" in schema
    assert any("health/live" in path for path in schema["paths"])
    assert any("health/ready" in path for path in schema["paths"])
    assert any(
        "auth/customer/otp/request" in path for path in schema["paths"]
    )
    assert any("customers/me/" in path for path in schema["paths"])
    assert any("customer-groups" in path for path in schema["paths"])
    assert "securitySchemes" in schema.get("components", {})


def test_swagger_ui_is_public(api_client):
    response = api_client.get("/api/v1/docs/")
    assert response.status_code == 200
    assert b"swagger" in response.content.lower()


def test_redoc_is_public(api_client):
    response = api_client.get("/api/v1/redoc/")
    assert response.status_code == 200
    assert b"redoc" in response.content.lower()
