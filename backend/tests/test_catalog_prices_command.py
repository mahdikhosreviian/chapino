from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command, CommandError

from apps.pricing.locking import database_now
from tests.catalog_helpers import make_product
from tests.pricing_helpers import make_published_version, make_rule


@pytest.mark.django_db
def test_general_tariff_report_excludes_hidden_and_draft_products():
    hidden = make_product(is_published=False)
    with pytest.raises(CommandError):
        call_command('check_catalog_prices', strict=True, stdout=StringIO())
    product = make_product(is_published=True)
    now = database_now()
    rule = make_rule(product=product)
    make_published_version(rule, effective_from=now + timedelta(days=1))
    out = StringIO()
    with pytest.raises(CommandError):
        call_command('check_catalog_prices', strict=True, stdout=out)
    assert product.sku in out.getvalue() and hidden.sku not in out.getvalue()
    assert 'products=1 covered=0 missing=1 ambiguous=0' in out.getvalue()
    make_published_version(rule, effective_from=now, effective_to=now + timedelta(days=1))
    out = StringIO()
    call_command('check_catalog_prices', strict=True, stdout=out)
    assert 'products=1 covered=1 missing=0 ambiguous=0' in out.getvalue()
