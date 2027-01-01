"""Customer design choices, private intake, and conversion to production files."""

from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.audit.models import DataAccessLog
from apps.files.models import FileVersion
from apps.files.storage import resolve_storage_path
from apps.orders.models import Order
from apps.pricing import services
from apps.pricing.models import PriceQuoteRequest, QuoteArtwork
from tests.files_helpers import grant_files_permissions, png_bytes
from tests.orders_helpers import api_client_for, make_order_customer
from tests.pricing_api_helpers import make_pricing_staff, make_published_catalog

pytestmark = pytest.mark.django_db
REQUESTS = "/api/v1/pricing/quote-requests/"


@pytest.fixture
def intake():
    owner = make_order_customer()
    product, _, _ = make_published_catalog()
    return api_client_for(owner.user), {"product": str(product.pk), "notes": "سازمان: نمونه"}


def upload(client, data, *, content=None, key="quote-artwork-test"):
    return client.post(
        REQUESTS,
        {**data, "design_mode": "upload", "requested_attributes": "{}",
         "design_file": SimpleUploadedFile("کارت.png", png_bytes() if content is None else content)},
        format="multipart", HTTP_IDEMPOTENCY_KEY=key,
    )


@pytest.mark.parametrize("mode", ["upload", "studio"])
def test_design_reaches_quote_and_order(intake, mode, django_capture_on_commit_callbacks):
    client, data = intake
    if mode == "upload":
        created = upload(client, data)
        expected = {"mode": mode, "filename": "کارت.png", "size_bytes": len(png_bytes()), "brief": ""}
    else:
        created = client.post(
            REQUESTS, {**data, "design_mode": mode, "design_brief": "لوگوی آبی"},
            format="json", HTTP_IDEMPOTENCY_KEY="design-request-test",
        )
        expected = {"mode": mode, "filename": "", "size_bytes": 0, "brief": "لوگوی آبی"}
    assert created.status_code == 201, created.content
    assert created.json()["notes"] == data["notes"]
    assert created.json()["artwork"] == expected
    request_id = created.json()["id"]
    assert client.get(REQUESTS).json()["results"][0]["artwork"] == expected
    other = api_client_for(make_order_customer().user)
    assert other.get(f"{REQUESTS}{request_id}/").status_code == 404
    reviewer = make_pricing_staff("change_pricequoterequest", "view_pricequoterequest", "manual_override_pricequote")
    staff = api_client_for(reviewer)
    detail = staff.get(f"/api/v1/pricing/admin/quote-requests/{request_id}/")
    assert detail.json()["artwork"] == expected
    quote = services.issue_quote_from_request(
        request_id, actor=reviewer, quantity=1, idempotency_key="artwork-issue-quote"
    )
    if mode == "studio":
        quote = services.override_quote(
            quote.pk, actor=reviewer, new_grand_total_toman=quote.grand_total_toman + 100,
            reason="Updated design estimate", expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="artwork-override", request_id="design-price-test",
        )
    response = client.post(
        f"/api/v1/pricing/quotes/{quote.pk}/accept/", {}, format="json",
        HTTP_IDEMPOTENCY_KEY="artwork-accept-quote",
    )
    assert response.status_code == 200, response.content
    assert response.json()["artwork"] == expected
    assert response.json()["order_id"] is None
    assert response.json()["items"][0]["target_name"] == quote.items.get().product.name
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            order = client.post(
                "/api/v1/orders/from-quote/", {"quote": str(quote.pk)}, format="json",
                HTTP_IDEMPOTENCY_KEY="artwork-convert-order",
            )
        assert order.status_code == 201, order.content
        assert order.json()["artwork"] == expected
    detail = client.get(f"/api/v1/pricing/quotes/{quote.pk}/")
    assert detail.json()["order_id"] == order.json()["id"]
    if mode == "upload":
        version = FileVersion.objects.get(design_file__order_id=order.json()["id"])
        assert resolve_storage_path(version.storage_key).read_bytes() == png_bytes()
        assert version.processing_jobs.get().status == "succeeded"
    else:
        assert not FileVersion.objects.exists()


def test_missing_artwork_rolls_back_checkout_and_allows_retry(intake):
    client, data = intake
    created = upload(client, data)
    quote = services.issue_quote_from_request(
        created.json()['id'], actor=make_pricing_staff('change_pricequoterequest'),
        idempotency_key='missing-file-issue',
    )
    accepted = client.post(
        f'/api/v1/pricing/quotes/{quote.pk}/accept/', {}, format='json',
        HTTP_IDEMPOTENCY_KEY='missing-file-accept',
    )
    assert accepted.status_code == 200
    path = resolve_storage_path(QuoteArtwork.objects.get().storage_key)
    original = path.read_bytes()
    path.unlink()

    def convert():
        return client.post(
            '/api/v1/orders/from-quote/', {'quote': str(quote.pk)}, format='json',
            HTTP_IDEMPOTENCY_KEY='missing-file-convert',
        )

    failed = convert()
    assert failed.status_code == 409
    assert failed.json()['error']['code'] == 'file_integrity_error'
    assert not Order.objects.exists()
    assert not FileVersion.objects.exists()
    path.write_bytes(original)
    assert convert().status_code == 201
    assert Order.objects.count() == FileVersion.objects.count() == 1


def test_upload_replay_and_admin_download(intake, settings, client):
    api, data = intake
    first = upload(api, data)
    assert first.status_code == 201, first.content
    assert upload(api, data).json()["id"] == first.json()["id"]
    assert upload(api, data, content=png_bytes(300, 100)).status_code == 409
    artwork = QuoteArtwork.objects.get()
    directory = Path(settings.PRIVATE_MEDIA_ROOT) / "quote-artwork"
    assert list(directory.iterdir()) == [resolve_storage_path(artwork.storage_key)]
    download = reverse("admin:pricing_quote_artwork", args=[artwork.quote_request_id])
    reviewer = make_pricing_staff("view_pricequoterequest")
    client.force_login(reviewer)
    assert client.get(download).status_code == 403
    grant_files_permissions(reviewer, "download_designfile")
    detail = reverse("admin:pricing_pricequoterequest_change", args=[artwork.quote_request_id])
    assert download in client.get(detail).content.decode()
    response = client.get(download)
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith("attachment")
    assert b"".join(response.streaming_content) == png_bytes()
    assert DataAccessLog.objects.filter(actor=reviewer, entity_id=artwork.pk).exists()


def test_reject_missing_mixed_invalid_and_oversized_artwork(intake, settings):
    api, data = intake
    for fields in [
        {"design_mode": "upload"}, {"design_mode": "unknown"}, {"design_brief": "متن"},
        {"design_mode": "studio", "design_file": SimpleUploadedFile("x.png", png_bytes())},
        {"design_mode": "upload", "design_file": [SimpleUploadedFile("x.png", png_bytes())] * 2},
    ]:
        response = api.post(REQUESTS, {**data, **fields}, format="multipart", HTTP_IDEMPOTENCY_KEY="invalid-design")
        assert response.status_code == 400, response.content
    assert upload(api, data, content=b"").status_code == 400
    assert upload(api, data, content=b"invalid").status_code == 415
    assert upload(api, data, content=b"%PDF-1.4").status_code == 415
    settings.FILES_MAX_UPLOAD_BYTES = 1
    assert upload(api, data).status_code == 413
    assert not PriceQuoteRequest.objects.exists()


def test_failed_intake_cleans_up_file(intake, settings, monkeypatch):
    def fail(**kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(services, "record_audit", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        upload(*intake)
    assert not PriceQuoteRequest.objects.exists()
    assert not list((Path(settings.PRIVATE_MEDIA_ROOT) / "quote-artwork").iterdir())
