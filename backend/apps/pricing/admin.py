"""Read-only Django Admin registrations for pricing configuration and quotes.

Writes must go through the future pricing services/APIs so publication,
override, locking and audit rules cannot be bypassed from Admin. These admin
classes deliberately disable add, change and delete for every pricing model.
"""

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html

from apps.audit.services import record_data_access
from apps.files.constants import FILE_PERMISSIONS
from apps.files.errors import FileIntegrityError
from apps.files.storage import open_stored_file

from .models import (
    DiscountRule,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItem,
    PriceQuoteItemRuleVersion,
    PriceQuoteRequest,
    PricingComponent,
    PricingCondition,
    PricingFormula,
    PricingIdempotencyRecord,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    QuoteArtwork,
    SurchargeRule,
)


class ReadOnlyPricingAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PricingServiceCode)
class PricingServiceCodeAdmin(ReadOnlyPricingAdmin):
    list_display = ("code", "label", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("code", "label")


@admin.register(PricingRule)
class PricingRuleAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "code",
        "name",
        "product",
        "service_code",
        "customer_group",
        "created_at",
    )
    list_filter = ("customer_group",)
    search_fields = ("code", "name", "product__sku", "service_code__code")


@admin.register(PricingRuleVersion)
class PricingRuleVersionAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "rule",
        "version_number",
        "status",
        "effective_from",
        "effective_to",
        "base_price_toman",
        "minimum_quantity",
        "published_at",
    )
    list_filter = ("status", "rule")
    search_fields = ("rule__code", "change_summary")


@admin.register(PricingFormula)
class PricingFormulaAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "version",
        "code",
        "label",
        "output_basis",
        "output_unit",
        "parser_version",
        "created_at",
    )
    list_filter = ("output_basis",)
    search_fields = ("code", "label", "version__rule__code")


@admin.register(PricingComponent)
class PricingComponentAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "version",
        "code",
        "label",
        "component_type",
        "pricing_basis",
        "unit",
        "is_customer_visible",
        "sort_order",
    )
    list_filter = ("component_type", "pricing_basis", "is_customer_visible")
    search_fields = ("code", "label", "version__rule__code")


@admin.register(PricingTier)
class PricingTierAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "component",
        "code",
        "min_quantity",
        "max_quantity",
        "unit_rate",
        "percentage_rate",
    )
    search_fields = ("code", "component__code", "component__version__rule__code")


@admin.register(PricingCondition)
class PricingConditionAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "version",
        "condition_type",
        "operator",
        "attribute_code",
        "component",
        "discount_rule",
        "surcharge_rule",
    )
    list_filter = ("condition_type", "operator")
    search_fields = ("attribute_code", "version__rule__code")


@admin.register(DiscountRule)
class DiscountRuleAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "version",
        "code",
        "label",
        "discount_type",
        "priority",
        "stacking_behavior",
        "is_active",
    )
    list_filter = ("discount_type", "stacking_behavior", "is_active")
    search_fields = ("code", "label", "version__rule__code")


@admin.register(SurchargeRule)
class SurchargeRuleAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "version",
        "code",
        "label",
        "surcharge_type",
        "priority",
        "stacking_behavior",
        "is_active",
    )
    list_filter = ("surcharge_type", "stacking_behavior", "is_active")
    search_fields = ("code", "label", "version__rule__code")


@admin.register(PriceQuote)
class PriceQuoteAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "quote_number",
        "customer",
        "customer_group",
        "status",
        "grand_total_toman",
        "currency",
        "valid_from",
        "valid_until",
        "created_at",
    )
    list_filter = ("status", "currency", "customer_group")
    search_fields = ("quote_number", "customer__user__phone_number")


@admin.register(PriceQuoteItem)
class PriceQuoteItemAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "quote",
        "line_number",
        "item_kind",
        "product",
        "service_code",
        "quantity",
        "line_total_toman",
    )
    list_filter = ("item_kind",)
    search_fields = ("quote__quote_number", "product__sku", "service_code__code")


@admin.register(PriceQuoteItemRuleVersion)
class PriceQuoteItemRuleVersionAdmin(ReadOnlyPricingAdmin):
    list_display = ("quote_item", "rule_version", "created_at")
    search_fields = ("quote_item__quote__quote_number", "rule_version__rule__code")


@admin.register(PriceAdjustment)
class PriceAdjustmentAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "quote",
        "sequence",
        "kind",
        "label",
        "amount_toman",
        "actor",
        "created_at",
    )
    list_filter = ("kind",)
    search_fields = ("quote__quote_number", "label", "source_reference")


@admin.register(PriceQuoteRequest)
class PriceQuoteRequestAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "pk",
        "customer",
        "product",
        "service_code",
        "design_method",
        "status",
        "reviewer",
        "created_at",
    )
    list_filter = ("status", "artwork__mode")
    list_select_related = ("customer", "product", "service_code", "reviewer", "artwork")
    readonly_fields = ("design_method", "design_details")
    search_fields = ("customer__user__phone_number", "product__sku", "service_code__code")

    @admin.display(description="آماده‌سازی طرح")
    def design_method(self, obj):
        artwork = getattr(obj, "artwork", None)
        return artwork.get_mode_display() if artwork else None

    @admin.display(description="فایل یا توضیحات طراحی")
    def design_details(self, obj):
        artwork = getattr(obj, "artwork", None)
        if not artwork or artwork.mode == QuoteArtwork.Mode.STUDIO:
            return artwork.brief if artwork else None
        url = reverse("admin:pricing_quote_artwork", args=[obj.pk])
        return format_html('<a href="{}">دانلود طرح: <bdi>{}</bdi></a>', url, artwork.filename)

    def get_urls(self):
        return [path(
            "<uuid:pk>/artwork/", self.admin_site.admin_view(self.download_artwork),
            name="pricing_quote_artwork",
        ), *super().get_urls()]

    def download_artwork(self, request, pk):
        if not self.has_view_permission(request) or not request.user.has_perm(FILE_PERMISSIONS["download"]):
            raise PermissionDenied
        artwork = get_object_or_404(QuoteArtwork, quote_request_id=pk, mode=QuoteArtwork.Mode.UPLOAD)
        record_data_access(
            access_type="quote_artwork_download", entity_type="QuoteArtwork",
            entity_id=artwork.pk, actor=request.user, metadata={"quote_request_id": str(pk)},
        )
        try:
            handle = open_stored_file(artwork.storage_key)
        except (OSError, FileIntegrityError) as exc:
            raise Http404 from exc
        response = FileResponse(
            handle, as_attachment=True, filename=artwork.filename,
            content_type="application/octet-stream",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


@admin.register(PricingIdempotencyRecord)
class PricingIdempotencyRecordAdmin(ReadOnlyPricingAdmin):
    list_display = (
        "actor_scope",
        "operation",
        "idempotency_key",
        "result_type",
        "created_at",
    )
    list_filter = ("operation", "result_type")
    search_fields = ("actor_scope", "idempotency_key", "result_id")
