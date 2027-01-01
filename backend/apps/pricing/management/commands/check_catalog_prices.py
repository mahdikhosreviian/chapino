"""Report public catalog coverage without creating quotes or changing tariffs."""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from apps.catalog.selectors import public_products
from apps.pricing.locking import database_now
from apps.pricing.selectors import effective_versions


class Command(BaseCommand):
    help = "List public products without exactly one effective general tariff."

    def add_arguments(self, parser):
        parser.add_argument('--strict', action='store_true', help='Fail on gaps or an empty catalog.')

    def handle(self, *args, **options):
        counts = dict(
            effective_versions(database_now())
            .filter(rule__customer_group__isnull=True, rule__product__isnull=False)
            .order_by().values('rule__product_id').annotate(total=Count('pk'))
            .values_list('rule__product_id', 'total')
        )
        products = public_products().order_by('sku').values_list('pk', 'sku', 'name')
        missing = ambiguous = 0
        for pk, sku, name in products:
            count = counts.get(pk, 0)
            if count == 1:
                continue
            if count:
                ambiguous += 1
            else:
                missing += 1
            self.stdout.write(f'{"AMBIGUOUS" if count else "MISSING"}\t{sku}\t{name}')
        self.stdout.write(
            f'products={len(products)} covered={len(products) - missing - ambiguous} '
            f'missing={missing} ambiguous={ambiguous}'
        )
        if options['strict'] and (not products or missing or ambiguous):
            raise CommandError('General tariff coverage is incomplete.')
