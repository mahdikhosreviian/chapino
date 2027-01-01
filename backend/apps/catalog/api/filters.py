import django_filters
from django.db.models import Func, TextField, Value
from rest_framework.filters import SearchFilter

from apps.catalog.models import Product


class CatalogSearchFilter(SearchFilter):
    """Normalize common keyboard variants on both sides without changing stored text."""

    source = "كيى٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹\u200c"
    target = "کیی01234567890123456789"

    def get_search_terms(self, request):
        terms = super().get_search_terms(request)
        mapping = str.maketrans(self.source[:-1], self.target, self.source[-1])
        return [normalized for term in terms if (normalized := term.translate(mapping))]

    def get_search_fields(self, view, request):
        return [f"normalized_{field}" for field in view.search_fields]

    def filter_queryset(self, request, queryset, view):
        if not request.query_params.get(self.search_param):
            return queryset
        # PostgreSQL translate drops trailing source characters without a target.
        aliases = {
            f"normalized_{field}": Func(
                field, Value(self.source), Value(self.target),
                function="TRANSLATE", output_field=TextField(),
            )
            for field in view.search_fields
        }
        return super().filter_queryset(request, queryset.alias(**aliases), view)


class PublicProductFilter(django_filters.FilterSet):
    category = django_filters.UUIDFilter(field_name="category_id")
    category_code = django_filters.CharFilter(field_name="category__code")
    availability_status = django_filters.ChoiceFilter(
        choices=Product.AvailabilityStatus.choices
    )
    production_method = django_filters.CharFilter(
        method="filter_production_method"
    )

    class Meta:
        model = Product
        fields = [
            "category",
            "category_code",
            "availability_status",
            "production_method",
        ]

    def filter_production_method(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            production_method_links__production_method__code=value,
            production_method_links__production_method__is_active=True,
            production_method_links__is_available=True,
        )
