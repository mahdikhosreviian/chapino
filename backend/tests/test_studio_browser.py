"""Opt-in browser journey. Run against a fresh pytest database after building studio."""

import os
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.catalog.models import Product
from apps.files.models import FileVersion
from apps.orders.models import Order
from apps.pricing.models import PriceQuoteRequest
from tests.pricing_api_helpers import api_client_for, make_pricing_staff
from tests.pricing_helpers import make_published_version, make_rule


@pytest.mark.skipif(os.environ.get('RUN_STUDIO_BROWSER') != '1', reason='Requires Studio build, Node and Edge')
@pytest.mark.django_db(transaction=True)
def test_studio_browser(live_server, settings):
    assert settings.SMS_PROVIDER == 'apps.notifications.sms.mock.MockSMSProvider'
    settings.SMS_OTP_FIXED_CODE = '123456'
    studio = Path(__file__).resolve().parents[2] / 'studio'

    def visit(phase):
        subprocess.run(
            ['node', 'tools/check-journey.mjs', phase], cwd=studio, check=True, timeout=240,
            env={**os.environ, 'STUDIO_TEST_ORIGIN': live_server.url},
        )

    call_command('seed_catalog_products', verbosity=0)
    visit('catalog')
    assert PriceQuoteRequest.objects.values('product_id').distinct().order_by().count() == Product.objects.count() == 46
    request = PriceQuoteRequest.objects.get(product__slug='cardboard-box')
    assert request.requested_attributes['dimensions'] == {
        'length': '12.5', 'width': '10', 'height': '5', 'unit': 'cm',
    }
    assert request.artwork.filename == 'sample.png'
    staff = api_client_for(make_pricing_staff('change_pricequoterequest'))

    def issue(item):
        make_published_version(make_rule(product=item.product), base_price_toman=1000)
        response = staff.post(
            f'/api/v1/pricing/admin/quote-requests/{item.pk}/issue/', {}, format='json',
            HTTP_IDEMPOTENCY_KEY=f'browser-{item.pk}',
        )
        assert response.status_code == 200, (item.product.slug, response.content)
        assert Decimal(response.json()['items'][0]['quantity']) == Decimal(item.requested_attributes.get('quantity', 1))

    issue(request)
    visit('checkout')
    order = Order.objects.get()
    assert order.status == 'awaiting_payment'
    assert order.source.quote_request_id == request.pk
    assert FileVersion.objects.filter(design_file__order=order).count() == 2
    for other in PriceQuoteRequest.objects.exclude(pk=request.pk).select_related('product'):
        issue(other)
    assert PriceQuoteRequest.objects.filter(resulting_quote__isnull=False).count() == 46
