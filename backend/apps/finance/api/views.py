"""Staff finance endpoints plus the provider server-to-server callback."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.finance import selectors, services
from apps.finance.api.common import (
    FINANCE_TAG,
    IDEMPOTENCY_KEY_PARAMETER,
    body_request_id,
    require_idempotency_key,
)
from apps.finance.api.exceptions import call_finance_service
from apps.finance.api.permissions import HasFinancePermission
from apps.finance.api.serializers import (
    AllocationCreateSerializer,
    CashAccountBalanceSerializer,
    CashAccountCreateSerializer,
    CashAccountSerializer,
    CashAccountUpdateSerializer,
    CreditLedgerCreateSerializer,
    CreditLedgerSerializer,
    CustomerReceivableSerializer,
    ExpenseCreateSerializer,
    ExpenseSerializer,
    FinancialTransactionSerializer,
    InvoiceCreateSerializer,
    InvoiceSerializer,
    PaymentAllocationSerializer,
    PaymentCreateSerializer,
    PaymentSerializer,
    ReconcileCreateSerializer,
    RefundCreateSerializer,
    RefundSerializer,
    SupplierPayableSerializer,
)
from apps.finance.api.throttling import MethodScopedRateThrottle
from apps.finance.constants import FINANCE_PERMISSIONS, PaymentMethod
from apps.finance.models import (
    CashAccount,
    CreditLedger,
    CustomerReceivable,
    Expense,
    FinancialTransaction,
    Invoice,
    Payment,
    PaymentAllocation,
    Refund,
    SupplierPayable,
)

STAFF_PERMISSIONS = [HasFinancePermission]
VIEW_PERMISSION = FINANCE_PERMISSIONS["view"]


def _request_body(request) -> dict:
    data = request.data
    return data if data is not None else {}


class FinanceReadDetailView(generics.RetrieveAPIView):
    permission_classes = STAFF_PERMISSIONS
    required_finance_permission = VIEW_PERMISSION
    throttle_scope = "finance_read"


# --- Cash accounts -----------------------------------------------------------


@extend_schema(tags=[FINANCE_TAG])
class CashAccountListCreateView(generics.ListAPIView):
    serializer_class = CashAccountSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_mutation",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["manage_cash_account"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CashAccount.objects.none()
        return selectors.cash_account_queryset(self.request.query_params)

    @extend_schema(
        request=CashAccountCreateSerializer,
        responses={201: CashAccountSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = CashAccountCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        account = call_finance_service(
            services.create_cash_account,
            actor=request.user,
            code=data["code"],
            name=data["name"],
            account_type=data["account_type"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        account = selectors.cash_account_queryset().get(pk=account.pk)
        return Response(
            CashAccountSerializer(account).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[FINANCE_TAG])
class CashAccountDetailView(generics.RetrieveAPIView):
    serializer_class = CashAccountSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "PATCH": "finance_mutation",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["manage_cash_account"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CashAccount.objects.none()
        return selectors.cash_account_queryset()

    @extend_schema(
        request=CashAccountUpdateSerializer,
        responses={200: CashAccountSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def patch(self, request, pk):
        serializer = CashAccountUpdateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        updates = {
            field: data[field]
            for field in ("name", "account_type", "is_active", "notes")
            if field in data
        }
        account = call_finance_service(
            services.update_cash_account,
            actor=request.user,
            cash_account_id=pk,
            updates=updates,
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        account = selectors.cash_account_queryset().get(pk=account.pk)
        return Response(CashAccountSerializer(account).data)


@extend_schema(tags=[FINANCE_TAG])
class CashAccountBalanceView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_finance_permission = VIEW_PERMISSION
    throttle_scope = "finance_read"

    @extend_schema(responses={200: CashAccountBalanceSerializer})
    def get(self, request, pk):
        balance = call_finance_service(
            services.cash_account_balance,
            actor=request.user,
            cash_account_id=pk,
        )
        return Response(CashAccountBalanceSerializer(balance).data)


# --- Ledger, expenses, payments ---------------------------------------------


@extend_schema(tags=[FINANCE_TAG])
class FinancialTransactionListView(generics.ListAPIView):
    serializer_class = FinancialTransactionSerializer
    permission_classes = STAFF_PERMISSIONS
    required_finance_permission = VIEW_PERMISSION
    throttle_scope = "finance_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return FinancialTransaction.objects.none()
        return selectors.transaction_queryset(self.request.query_params)


@extend_schema(tags=[FINANCE_TAG])
class FinancialTransactionDetailView(FinanceReadDetailView):
    serializer_class = FinancialTransactionSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return FinancialTransaction.objects.none()
        return selectors.transaction_queryset()


@extend_schema(tags=[FINANCE_TAG])
class ExpenseListCreateView(generics.ListAPIView):
    serializer_class = ExpenseSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_mutation",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["record_expense"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Expense.objects.none()
        return selectors.expense_queryset(self.request.query_params)

    @extend_schema(
        request=ExpenseCreateSerializer,
        responses={201: ExpenseSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = ExpenseCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        expense = call_finance_service(
            services.create_expense,
            actor=request.user,
            cash_account_id=data["cash_account"],
            category=data["category"],
            description=data["description"],
            amount_toman=data["amount_toman"],
            incurred_at=data.get("incurred_at"),
            reference_text=data.get("reference_text", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        expense = selectors.expense_queryset().get(pk=expense.pk)
        return Response(
            ExpenseSerializer(expense).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[FINANCE_TAG])
class ExpenseDetailView(FinanceReadDetailView):
    serializer_class = ExpenseSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Expense.objects.none()
        return selectors.expense_queryset()


@extend_schema(tags=[FINANCE_TAG])
class PaymentListCreateView(generics.ListAPIView):
    serializer_class = PaymentSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_payment",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["record_payment"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payment.objects.none()
        return selectors.payment_queryset(self.request.query_params)

    @extend_schema(
        request=PaymentCreateSerializer,
        responses={201: PaymentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = PaymentCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        if data["method"] == PaymentMethod.ONLINE_GATEWAY:
            payment = call_finance_service(
                services.create_online_payment,
                actor=request.user,
                customer_id=data["customer"],
                amount_toman=data["amount_toman"],
                cash_account_id=data["cash_account"],
                callback_url=data.get("callback_url", ""),
                reference_text=data.get("reference_text", ""),
                idempotency_key=key,
                request_id=body_request_id(data),
            )
        else:
            payment = call_finance_service(
                services.record_manual_payment,
                actor=request.user,
                customer_id=data["customer"],
                amount_toman=data["amount_toman"],
                method=data["method"],
                cash_account_id=data["cash_account"],
                reference_text=data.get("reference_text", ""),
                paid_at=data.get("paid_at"),
                allocations=data.get("allocations", []),
                idempotency_key=key,
                request_id=body_request_id(data),
            )
        payment = selectors.payment_queryset().get(pk=payment.pk)
        return Response(
            PaymentSerializer(payment).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[FINANCE_TAG])
class PaymentDetailView(FinanceReadDetailView):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payment.objects.none()
        return selectors.payment_queryset()


@extend_schema(tags=[FINANCE_TAG])
class PaymentAllocationListCreateView(generics.ListAPIView):
    serializer_class = PaymentAllocationSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_payment",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["allocate_payment"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PaymentAllocation.objects.none()
        params = dict(self.request.query_params)
        params["payment"] = str(self.kwargs["pk"])
        return selectors.allocation_queryset(params)

    @extend_schema(
        request=AllocationCreateSerializer,
        responses={201: PaymentAllocationSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = AllocationCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        allocation = call_finance_service(
            services.allocate_payment,
            actor=request.user,
            payment_id=pk,
            order_id=data["order"],
            amount_toman=data["amount_toman"],
            notes=data.get("notes", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        allocation = selectors.allocation_queryset().get(pk=allocation.pk)
        return Response(
            PaymentAllocationSerializer(allocation).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[FINANCE_TAG])
class PaymentReconcileView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_finance_permission = FINANCE_PERMISSIONS["reconcile_payment"]
    throttle_scope = "finance_payment"

    @extend_schema(
        request=ReconcileCreateSerializer,
        responses={200: PaymentSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request, pk):
        serializer = ReconcileCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        payment = call_finance_service(
            services.reconcile_payment,
            actor=request.user,
            payment_id=pk,
            reconciliation_note=data.get("reconciliation_note", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        payment = selectors.payment_queryset().get(pk=payment.pk)
        return Response(PaymentSerializer(payment).data)


# --- Refunds, invoices, receivables, credit ---------------------------------


@extend_schema(tags=[FINANCE_TAG])
class RefundListCreateView(generics.ListAPIView):
    serializer_class = RefundSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_refund",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["record_refund"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Refund.objects.none()
        return selectors.refund_queryset(self.request.query_params)

    @extend_schema(
        request=RefundCreateSerializer,
        responses={201: RefundSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = RefundCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        refund = call_finance_service(
            services.create_refund,
            actor=request.user,
            payment_id=data["payment"],
            amount_toman=data["amount_toman"],
            method=data["method"],
            cash_account_id=data["cash_account"],
            reason=data["reason"],
            refunded_at=data.get("refunded_at"),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        refund = selectors.refund_queryset().get(pk=refund.pk)
        return Response(
            RefundSerializer(refund).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[FINANCE_TAG])
class RefundDetailView(FinanceReadDetailView):
    serializer_class = RefundSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Refund.objects.none()
        return selectors.refund_queryset()


@extend_schema(tags=[FINANCE_TAG])
class InvoiceListCreateView(generics.ListAPIView):
    serializer_class = InvoiceSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_mutation",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["manage_invoice"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Invoice.objects.none()
        return selectors.invoice_queryset(self.request.query_params)

    @extend_schema(
        request=InvoiceCreateSerializer,
        responses={201: InvoiceSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = InvoiceCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        invoice = call_finance_service(
            services.create_invoice,
            actor=request.user,
            order_id=data["order"],
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        invoice = selectors.invoice_queryset().get(pk=invoice.pk)
        return Response(
            InvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[FINANCE_TAG])
class InvoiceDetailView(FinanceReadDetailView):
    serializer_class = InvoiceSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Invoice.objects.none()
        return selectors.invoice_queryset()


@extend_schema(tags=[FINANCE_TAG])
class CustomerReceivableListView(generics.ListAPIView):
    serializer_class = CustomerReceivableSerializer
    permission_classes = STAFF_PERMISSIONS
    required_finance_permission = VIEW_PERMISSION
    throttle_scope = "finance_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerReceivable.objects.none()
        return selectors.receivable_queryset(self.request.query_params)


@extend_schema(tags=[FINANCE_TAG])
class CustomerReceivableDetailView(FinanceReadDetailView):
    serializer_class = CustomerReceivableSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerReceivable.objects.none()
        return selectors.receivable_queryset()


@extend_schema(tags=[FINANCE_TAG])
class SupplierPayableListView(generics.ListAPIView):
    serializer_class = SupplierPayableSerializer
    permission_classes = STAFF_PERMISSIONS
    required_finance_permission = VIEW_PERMISSION
    throttle_scope = "finance_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierPayable.objects.none()
        return selectors.payable_queryset(self.request.query_params)


@extend_schema(tags=[FINANCE_TAG])
class SupplierPayableDetailView(FinanceReadDetailView):
    serializer_class = SupplierPayableSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupplierPayable.objects.none()
        return selectors.payable_queryset()


@extend_schema(tags=[FINANCE_TAG])
class CreditLedgerListCreateView(generics.ListAPIView):
    serializer_class = CreditLedgerSerializer
    permission_classes = STAFF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_read"
    method_throttle_scopes = {
        "GET": "finance_read",
        "POST": "finance_mutation",
    }

    def get_permissions(self):
        self.required_finance_permission = (
            VIEW_PERMISSION
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else FINANCE_PERMISSIONS["manage_credit"]
        )
        return [HasFinancePermission()]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CreditLedger.objects.none()
        return selectors.credit_queryset(self.request.query_params)

    @extend_schema(
        request=CreditLedgerCreateSerializer,
        responses={201: CreditLedgerSerializer},
        parameters=[IDEMPOTENCY_KEY_PARAMETER],
    )
    def post(self, request):
        serializer = CreditLedgerCreateSerializer(data=_request_body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = require_idempotency_key(request)
        entry = call_finance_service(
            services.create_credit_entry,
            actor=request.user,
            customer_id=data["customer"],
            direction=data["direction"],
            amount_toman=data["amount_toman"],
            reason=data["reason"],
            reference_text=data.get("reference_text", ""),
            idempotency_key=key,
            request_id=body_request_id(data),
        )
        entry = selectors.credit_queryset().get(pk=entry.pk)
        return Response(
            CreditLedgerSerializer(entry).data, status=status.HTTP_201_CREATED
        )


@extend_schema(tags=[FINANCE_TAG])
class CreditLedgerDetailView(FinanceReadDetailView):
    serializer_class = CreditLedgerSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CreditLedger.objects.none()
        return selectors.credit_queryset()


# --- Provider callback -------------------------------------------------------


@extend_schema(tags=[FINANCE_TAG])
class PaymentGatewayCallbackView(APIView):
    """Server-to-server provider callback; never trusts browser success alone.

    Exempt from ``Idempotency-Key`` because it is not a staff mutation; the
    configured gateway must verify the payload. The default disabled gateway
    fails closed with ``payment_gateway_unavailable`` and persists nothing.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "finance_gateway_callback"

    @extend_schema(
        request=None,
        responses={200: PaymentSerializer},
        auth=[],
    )
    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        headers = {str(k): str(v) for k, v in request.headers.items()}
        payment = call_finance_service(
            services.handle_online_payment_callback,
            payload=payload,
            headers=headers,
        )
        payment = selectors.payment_queryset().get(pk=payment.pk)
        return Response(PaymentSerializer(payment).data)
