from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.views import exception_handler

from apps.customers.errors import CustomerError
from apps.delivery.errors import DeliveryError
from apps.files.errors import FileError
from apps.finance.errors import FinanceError
from apps.inventory.errors import InventoryError
from apps.machines.errors import MachineError
from apps.orders.errors import OrderError
from apps.notifications.errors import NotificationError
from apps.prepress.errors import PrepressError
from apps.pricing.errors import PricingError
from apps.production.errors import ProductionError
from apps.purchasing.errors import PurchasingError
from apps.support.errors import SupportError


def _first_error_message(detail) -> str | None:
    if isinstance(detail, dict):
        if "detail" in detail:
            return str(detail["detail"])
        for value in detail.values():
            message = _first_error_message(value)
            if message:
                return message
        return None
    if isinstance(detail, (list, tuple)) and detail:
        return _first_error_message(detail[0])
    if isinstance(detail, str):
        return detail
    return None


def _message_from_detail(detail) -> str:
    return _first_error_message(detail) or str(_("Request failed."))


def api_exception_handler(exc, context):
    """Wrap DRF errors in a stable, frontend-friendly structure."""

    if isinstance(exc, Http404):
        # Keep missing and cross-owner resources indistinguishable and generic.
        exc = NotFound(_("Not found."))
    elif isinstance(exc, DjangoPermissionDenied):
        exc = PermissionDenied(*(exc.args or ()))
    elif isinstance(exc, PricingError):
        from apps.pricing.api.exceptions import map_pricing_exception

        mapped = map_pricing_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, OrderError):
        from apps.orders.api.exceptions import map_order_exception

        mapped = map_order_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, FileError):
        from apps.files.api.exceptions import map_file_exception

        mapped = map_file_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, PrepressError):
        from apps.prepress.api.exceptions import map_prepress_exception

        mapped = map_prepress_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, InventoryError):
        from apps.inventory.api.exceptions import map_inventory_exception

        mapped = map_inventory_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, MachineError):
        from apps.machines.api.exceptions import map_machine_exception

        mapped = map_machine_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, ProductionError):
        from apps.production.api.exceptions import map_production_exception

        mapped = map_production_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, PurchasingError):
        from apps.purchasing.api.exceptions import map_purchasing_exception

        mapped = map_purchasing_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, FinanceError):
        from apps.finance.api.exceptions import map_finance_exception

        mapped = map_finance_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, DeliveryError):
        from apps.delivery.api.exceptions import map_delivery_exception

        mapped = map_delivery_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, CustomerError):
        from apps.customers.api.exceptions import map_customer_exception

        mapped = map_customer_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, NotificationError):
        from apps.notifications.api.exceptions import map_notification_exception

        mapped = map_notification_exception(exc)
        if mapped is not None:
            exc = mapped
    elif isinstance(exc, SupportError):
        from apps.support.api.exceptions import map_support_exception

        mapped = map_support_exception(exc)
        if mapped is not None:
            exc = mapped
    else:
        from apps.reports.errors import ReportError

        if isinstance(exc, ReportError):
            from apps.reports.api.exceptions import map_report_exception

            mapped = map_report_exception(exc)
            if mapped is not None:
                exc = mapped

    response = exception_handler(exc, context)
    if response is None:
        return None

    request = context.get("request")
    request_id = getattr(request, "request_id", None)
    code = getattr(exc, "default_code", None) or "error"

    error = {
        "code": code,
        "message": _message_from_detail(response.data),
        "details": response.data,
    }
    if request_id:
        error["request_id"] = request_id

    retry_after = getattr(exc, "retry_after", None)
    if retry_after is not None:
        response["Retry-After"] = str(retry_after)

    response.data = {"error": error}
    return response
