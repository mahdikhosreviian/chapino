"""Staff-only purchasing endpoints gated by exact permission codenames."""

from __future__ import annotations

import uuid

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.purchasing import selectors, services
from apps.purchasing.api.common import (
    IDEMPOTENCY_KEY_PARAMETER,
    PURCHASING_TAG,
    body_request_id,
    require_idempotency_key,
)
from apps.purchasing.api.exceptions import (
    call_purchasing_service,
    raise_purchasing_exception,
)
from apps.purchasing.api.permissions import HasPurchasingPermission
from apps.purchasing.api.serializers import (
    CancelPurchaseOrderSerializer,
    ClosePriceInquirySerializer,
    GoodsReceiptCreateSerializer,
    GoodsReceiptSerializer,
    PriceInquiryCreateSerializer,
    PurchaseOrderCreateSerializer,
    PurchaseOrderSerializer,
    RespondPriceInquirySerializer,
    SourcingComparisonSerializer,
    SupplierContactCreateSerializer,
    SupplierContactSerializer,
    SupplierContactUpdateSerializer,
    SupplierCreateSerializer,
    SupplierInvoiceCreateSerializer,
    SupplierInvoiceSerializer,
    SupplierPaymentCreateSerializer,
    SupplierPaymentSerializer,
    SupplierPerformanceSerializer,
    SupplierPriceInquirySerializer,
    SupplierProductCreateSerializer,
    SupplierProductSerializer,
    SupplierProductUpdateSerializer,
    SupplierSerializer,
    SupplierUpdateSerializer,
)
from apps.purchasing.api.throttling import MethodScopedRateThrottle
from apps.purchasing.constants import PURCHASING_PERMISSIONS
from apps.purchasing.errors import InvalidPurchasingInput
from apps.purchasing.models import (
    GoodsReceipt,
    PurchaseOrder,
    Supplier,
    SupplierContact,
    SupplierInvoice,
    SupplierPayment,
    SupplierPriceInquiry,
    SupplierProduct,
)

STAFF_PERMISSIONS = [HasPurchasingPermission]
VIEW_PERMISSION = PURCHASING_PERMISSIONS["view"]


def _request_body(request) -> dict:
    data = request.data
    return data if data is not None else {}


def _extract(validated_data, fields):
    return {field: validated_data[field] for field in fields if field in validated_data}


class PurchasingReadDetailView(generics.RetrieveAPIView):
    permission_classes = STAFF_PERMISSIONS
    required_purchasing_permission = VIEW_PERMISSION
    throttle_scope = "purchasing_read"


# --- Supplier setup ----------------------------------------------------------


@extend_schema(tags=[PURCHASING_TAG])
class SupplierListCreateView(generics.ListAPIView):
    serializer_class = SupplierSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_mutation",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_setup"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Supplier.objects.none()
        return selectors.supplier_queryset(self.request.query_params)

    @extend_schema(
        request=SupplierCreateSerializer,
        responses={201: SupplierSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = SupplierCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        supplier = call_purchasing_service(
            services.create_supplier,
            actor=request.user,
            code=data["code"],
            name=data["name"],
            legal_name=data.get("legal_name", ""),
            phone=data.get("phone", ""),
            email=data.get("email", ""),
            address=data.get("address", ""),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        supplier = selectors.supplier_queryset().get(pk=supplier.pk)
        return Response(
            SupplierSerializer(supplier).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[PURCHASING_TAG])
class SupplierDetailView(generics.RetrieveAPIView):
    serializer_class = SupplierSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "PATCH": "purchasing_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_setup"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Supplier.objects.none()
        return selectors.supplier_queryset()

    @extend_schema(
        request=SupplierUpdateSerializer,
        responses={200: SupplierSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = SupplierUpdateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = _extract(
            data,
            ("name", "legal_name", "phone", "email", "address", "notes", "is_active"),
        )
        supplier = call_purchasing_service(
            services.update_supplier,
            actor=request.user,
            supplier_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        supplier = selectors.supplier_queryset().get(pk=supplier.pk)
        return Response(SupplierSerializer(supplier).data)


@extend_schema(tags=[PURCHASING_TAG])
class SupplierPerformanceView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_purchasing_permission = VIEW_PERMISSION
    throttle_scope = "purchasing_read"

    @extend_schema(responses={200: SupplierPerformanceSerializer})
    def get(self, request, pk):
        performance = call_purchasing_service(
            services.supplier_performance,
            actor=request.user,
            supplier_id=pk,
        )
        return Response(SupplierPerformanceSerializer(performance).data)


@extend_schema(tags=[PURCHASING_TAG])
class SupplierContactListCreateView(generics.ListAPIView):
    serializer_class = SupplierContactSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_mutation",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_setup"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierContact.objects.none()
        return selectors.contact_queryset(self.request.query_params)

    @extend_schema(
        request=SupplierContactCreateSerializer,
        responses={201: SupplierContactSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = SupplierContactCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        contact = call_purchasing_service(
            services.create_supplier_contact,
            actor=request.user,
            supplier_id=data["supplier"],
            name=data["name"],
            role=data.get("role", ""),
            phone=data.get("phone", ""),
            email=data.get("email", ""),
            is_primary=data.get("is_primary", False),
            notes=data.get("notes", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        contact = selectors.contact_queryset().get(pk=contact.pk)
        return Response(
            SupplierContactSerializer(contact).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class SupplierContactDetailView(generics.RetrieveAPIView):
    serializer_class = SupplierContactSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "PATCH": "purchasing_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_setup"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierContact.objects.none()
        return selectors.contact_queryset()

    @extend_schema(
        request=SupplierContactUpdateSerializer,
        responses={200: SupplierContactSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = SupplierContactUpdateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = _extract(
            data,
            ("name", "role", "phone", "email", "is_primary", "notes", "is_active"),
        )
        contact = call_purchasing_service(
            services.update_supplier_contact,
            actor=request.user,
            contact_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        contact = selectors.contact_queryset().get(pk=contact.pk)
        return Response(SupplierContactSerializer(contact).data)


@extend_schema(tags=[PURCHASING_TAG])
class SupplierProductListCreateView(generics.ListAPIView):
    serializer_class = SupplierProductSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_mutation",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_setup"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierProduct.objects.none()
        return selectors.product_queryset(self.request.query_params)

    @extend_schema(
        request=SupplierProductCreateSerializer,
        responses={201: SupplierProductSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = SupplierProductCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        product = call_purchasing_service(
            services.create_supplier_product,
            actor=request.user,
            supplier_id=data["supplier"],
            material_id=data.get("material"),
            product_id=data.get("product"),
            supplier_sku=data.get("supplier_sku", ""),
            description=data.get("description", ""),
            unit=data.get("unit", ""),
            unit_price_toman=data.get("unit_price_toman"),
            lead_time_days=data.get("lead_time_days"),
            minimum_order_quantity=data.get("minimum_order_quantity"),
            notes=data.get("notes", ""),
            is_active=data.get("is_active", True),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        product = selectors.product_queryset().get(pk=product.pk)
        return Response(
            SupplierProductSerializer(product).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class SupplierProductDetailView(generics.RetrieveAPIView):
    serializer_class = SupplierProductSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "PATCH": "purchasing_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_setup"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierProduct.objects.none()
        return selectors.product_queryset()

    @extend_schema(
        request=SupplierProductUpdateSerializer,
        responses={200: SupplierProductSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = SupplierProductUpdateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {}
        if "material" in data:
            updates["material_id"] = data["material"]
        if "product" in data:
            updates["product_id"] = data["product"]
        updates.update(
            _extract(
                data,
                (
                    "supplier_sku",
                    "description",
                    "unit",
                    "unit_price_toman",
                    "lead_time_days",
                    "minimum_order_quantity",
                    "notes",
                    "is_active",
                ),
            )
        )
        product = call_purchasing_service(
            services.update_supplier_product,
            actor=request.user,
            product_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        product = selectors.product_queryset().get(pk=product.pk)
        return Response(SupplierProductSerializer(product).data)


# --- Price inquiries ---------------------------------------------------------


@extend_schema(tags=[PURCHASING_TAG])
class PriceInquiryListCreateView(generics.ListAPIView):
    serializer_class = SupplierPriceInquirySerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_mutation",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_inquiry"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierPriceInquiry.objects.none()
        return selectors.inquiry_queryset(self.request.query_params)

    @extend_schema(
        request=PriceInquiryCreateSerializer,
        responses={201: SupplierPriceInquirySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = PriceInquiryCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        inquiry = call_purchasing_service(
            services.create_price_inquiry,
            actor=request.user,
            supplier_id=data["supplier"],
            material_id=data.get("material"),
            product_id=data.get("product"),
            description=data["description"],
            quantity=data["quantity"],
            unit=data["unit"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        inquiry = selectors.inquiry_queryset().get(pk=inquiry.pk)
        return Response(
            SupplierPriceInquirySerializer(inquiry).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class PriceInquiryDetailView(PurchasingReadDetailView):
    serializer_class = SupplierPriceInquirySerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierPriceInquiry.objects.none()
        return selectors.inquiry_queryset()


@extend_schema(tags=[PURCHASING_TAG])
class PriceInquiryRespondView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_purchasing_permission = PURCHASING_PERMISSIONS["manage_inquiry"]
    throttle_scope = "purchasing_mutation"

    @extend_schema(
        request=RespondPriceInquirySerializer,
        responses={200: SupplierPriceInquirySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = RespondPriceInquirySerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        inquiry = call_purchasing_service(
            services.respond_price_inquiry,
            actor=request.user,
            inquiry_id=pk,
            quoted_unit_price_toman=data["quoted_unit_price_toman"],
            quoted_lead_time_days=data.get("quoted_lead_time_days"),
            valid_until=data.get("valid_until"),
            response_notes=data.get("response_notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        inquiry = selectors.inquiry_queryset().get(pk=inquiry.pk)
        return Response(SupplierPriceInquirySerializer(inquiry).data)


@extend_schema(tags=[PURCHASING_TAG])
class PriceInquiryCloseView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_purchasing_permission = PURCHASING_PERMISSIONS["manage_inquiry"]
    throttle_scope = "purchasing_mutation"

    @extend_schema(
        request=ClosePriceInquirySerializer,
        responses={200: SupplierPriceInquirySerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ClosePriceInquirySerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        inquiry = call_purchasing_service(
            services.close_price_inquiry,
            actor=request.user,
            inquiry_id=pk,
            close_reason=data["close_reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        inquiry = selectors.inquiry_queryset().get(pk=inquiry.pk)
        return Response(SupplierPriceInquirySerializer(inquiry).data)


# --- Purchase orders and receipts -------------------------------------------


@extend_schema(tags=[PURCHASING_TAG])
class PurchaseOrderListCreateView(generics.ListAPIView):
    serializer_class = PurchaseOrderSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_mutation",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_order"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PurchaseOrder.objects.none()
        return selectors.purchase_order_queryset(self.request.query_params)

    @extend_schema(
        request=PurchaseOrderCreateSerializer,
        responses={201: PurchaseOrderSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = PurchaseOrderCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        items = [
            {
                "material_id": entry.get("material"),
                "supplier_product_id": entry.get("supplier_product"),
                "description": entry["description"],
                "quantity": entry["quantity"],
                "unit": entry["unit"],
                "unit_price_toman": entry["unit_price_toman"],
            }
            for entry in data["items"]
        ]
        purchase_order = call_purchasing_service(
            services.create_purchase_order,
            actor=request.user,
            supplier_id=data["supplier"],
            order_id=data.get("order"),
            expected_delivery_date=data.get("expected_delivery_date"),
            notes=data.get("notes", ""),
            items=items,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        purchase_order = selectors.purchase_order_queryset().get(
            pk=purchase_order.pk
        )
        return Response(
            PurchaseOrderSerializer(purchase_order).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class PurchaseOrderDetailView(PurchasingReadDetailView):
    serializer_class = PurchaseOrderSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PurchaseOrder.objects.none()
        return selectors.purchase_order_queryset()


@extend_schema(tags=[PURCHASING_TAG])
class PurchaseOrderCancelView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_purchasing_permission = PURCHASING_PERMISSIONS["manage_order"]
    throttle_scope = "purchasing_mutation"

    @extend_schema(
        request=CancelPurchaseOrderSerializer,
        responses={200: PurchaseOrderSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = CancelPurchaseOrderSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        purchase_order = call_purchasing_service(
            services.cancel_purchase_order,
            actor=request.user,
            purchase_order_id=pk,
            reason=data["reason"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        purchase_order = selectors.purchase_order_queryset().get(
            pk=purchase_order.pk
        )
        return Response(PurchaseOrderSerializer(purchase_order).data)


@extend_schema(tags=[PURCHASING_TAG])
class GoodsReceiptListCreateView(generics.ListAPIView):
    serializer_class = GoodsReceiptSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_receipt",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["receive_goods"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return GoodsReceipt.objects.none()
        return selectors.goods_receipt_queryset(self.request.query_params)

    @extend_schema(
        request=GoodsReceiptCreateSerializer,
        responses={201: GoodsReceiptSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = GoodsReceiptCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        receipt = call_purchasing_service(
            services.create_goods_receipt,
            actor=request.user,
            purchase_order_id=data["purchase_order"],
            item_id=data["item"],
            received_quantity=data["received_quantity"],
            accepted_quantity=data["accepted_quantity"],
            location_id=data.get("location"),
            lot_id=data.get("lot"),
            discrepancy_reason=data.get("discrepancy_reason", ""),
            quality_rating=data.get("quality_rating"),
            quality_notes=data.get("quality_notes", ""),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        receipt = selectors.goods_receipt_queryset().get(pk=receipt.pk)
        return Response(
            GoodsReceiptSerializer(receipt).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class GoodsReceiptDetailView(PurchasingReadDetailView):
    serializer_class = GoodsReceiptSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return GoodsReceipt.objects.none()
        return selectors.goods_receipt_queryset()


# --- Supplier invoices and payments -----------------------------------------


@extend_schema(tags=[PURCHASING_TAG])
class SupplierInvoiceListCreateView(generics.ListAPIView):
    serializer_class = SupplierInvoiceSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_mutation",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["manage_supplier_invoice"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierInvoice.objects.none()
        return selectors.supplier_invoice_queryset(self.request.query_params)

    @extend_schema(
        request=SupplierInvoiceCreateSerializer,
        responses={201: SupplierInvoiceSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = SupplierInvoiceCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        invoice = call_purchasing_service(
            services.create_supplier_invoice,
            actor=request.user,
            supplier_id=data["supplier"],
            purchase_order_id=data["purchase_order"],
            supplier_invoice_number=data["supplier_invoice_number"],
            amount_toman=data["amount_toman"],
            issue_date=data["issue_date"],
            due_date=data.get("due_date"),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        invoice = selectors.supplier_invoice_queryset().get(pk=invoice.pk)
        return Response(
            SupplierInvoiceSerializer(invoice).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class SupplierInvoiceDetailView(PurchasingReadDetailView):
    serializer_class = SupplierInvoiceSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierInvoice.objects.none()
        return selectors.supplier_invoice_queryset()


@extend_schema(tags=[PURCHASING_TAG])
class SupplierPaymentListCreateView(generics.ListAPIView):
    serializer_class = SupplierPaymentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "purchasing_read"
    method_throttle_scopes = {
        "GET": "purchasing_read",
        "POST": "purchasing_payment",
    }

    def get_permissions(self):
        self.required_purchasing_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else PURCHASING_PERMISSIONS["record_supplier_payment"]
        )
        return [HasPurchasingPermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierPayment.objects.none()
        return selectors.supplier_payment_queryset(self.request.query_params)

    @extend_schema(
        request=SupplierPaymentCreateSerializer,
        responses={201: SupplierPaymentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = SupplierPaymentCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        payment = call_purchasing_service(
            services.record_supplier_payment,
            actor=request.user,
            supplier_invoice_id=data["supplier_invoice"],
            amount_toman=data["amount_toman"],
            method=data["method"],
            cash_account_id=data["cash_account"],
            reference_text=data.get("reference_text", ""),
            paid_at=data.get("paid_at"),
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        payment = selectors.supplier_payment_queryset().get(pk=payment.pk)
        return Response(
            SupplierPaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[PURCHASING_TAG])
class SupplierPaymentDetailView(PurchasingReadDetailView):
    serializer_class = SupplierPaymentSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierPayment.objects.none()
        return selectors.supplier_payment_queryset()


# --- Sourcing comparison -----------------------------------------------------


@extend_schema(tags=[PURCHASING_TAG])
class SourcingComparisonView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_purchasing_permission = VIEW_PERMISSION
    throttle_scope = "purchasing_read"

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="order",
                type=str,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Order id to compare recorded sourcing data for.",
            )
        ],
        responses={200: SourcingComparisonSerializer},
    )
    def get(self, request):
        order_id = request.query_params.get("order")
        if not order_id:
            raise_purchasing_exception(
                InvalidPurchasingInput(
                    "The order query parameter is required.", field="order"
                )
            )
        try:
            order_uuid = uuid.UUID(str(order_id))
        except (ValueError, TypeError, AttributeError):
            raise_purchasing_exception(
                InvalidPurchasingInput(
                    "order must be a valid UUID.", field="order"
                )
            )
        comparison = call_purchasing_service(
            services.sourcing_comparison,
            actor=request.user,
            order_id=order_uuid,
        )
        return Response(SourcingComparisonSerializer(comparison).data)
