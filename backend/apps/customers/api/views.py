"""Customer, CRM, organization and credit API endpoints."""

from __future__ import annotations

from django.db.models import Count
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import (
    DjangoModelPermissionsWithView,
    HasCustomerProfile,
    HasExplicitPermissions,
    IsStaffUser,
)
from apps.common.api.throttling import MethodScopedRateThrottle
from apps.customers import constants, selectors
from apps.customers import services as crm_services
from apps.customers.api.exceptions import GroupInUse, call_customer_service
from apps.customers.api.serializers import (
    CustomerActivitySerializer,
    CustomerAddressSerializer,
    CustomerContactCreateSerializer,
    CustomerContactSerializer,
    CustomerContactUpdateSerializer,
    CustomerCreditAccountCreateSerializer,
    CustomerCreditAccountSerializer,
    CustomerDiscountCreateSerializer,
    CustomerDiscountSerializer,
    CustomerDiscountUpdateSerializer,
    CustomerGroupSerializer,
    CustomerNoteCreateSerializer,
    CustomerNoteSerializer,
    CustomerNoteUpdateSerializer,
    CustomerProfileSerializer,
    CustomerTagCreateSerializer,
    CustomerTagSerializer,
    OrganizationCreateSerializer,
    OrganizationMemberCreateSerializer,
    OrganizationMemberUpdateSerializer,
    OrganizationRoleSerializer,
    OrganizationUpdateSerializer,
    SelfOrganizationMemberSerializer,
    SelfOrganizationSerializer,
    StaffCustomerDetailSerializer,
    StaffCustomerSerializer,
    StaffCustomerUpdateSerializer,
    StaffOrganizationMemberSerializer,
    StaffOrganizationSerializer,
)
from apps.customers.models import (
    Customer,
    CustomerActivity,
    CustomerAddress,
    CustomerContact,
    CustomerCreditAccount,
    CustomerDiscount,
    CustomerGroup,
    CustomerNote,
    CustomerTag,
    Organization,
    OrganizationMember,
    OrganizationRole,
)

SELF_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]
STAFF_PERMISSIONS = [HasExplicitPermissions]
PERMS = constants.CUSTOMER_PERMISSIONS


def _body_and_request_id(serializer):
    data = dict(serializer.validated_data)
    request_id = str(data.pop("request_id", "") or "")
    return data, request_id


def _fake(request) -> bool:
    return getattr(request, "swagger_fake_view", False)


# --- Existing customer self-service profile and addresses -------------------


class CustomerMeView(generics.RetrieveUpdateAPIView):
    serializer_class = CustomerProfileSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "customers_read"
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return Customer.objects.select_related("user", "group")

    def get_object(self):
        return get_object_or_404(self.get_queryset(), user=self.request.user)


class CustomerAddressListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerAddressSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "customers_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerAddress.objects.none()
        return CustomerAddress.objects.filter(customer__user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(customer=self.request.user.customer_profile)


class CustomerAddressDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CustomerAddressSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "customers_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerAddress.objects.none()
        return CustomerAddress.objects.filter(customer__user=self.request.user)


# --- Staff customer profile, list and CRM ----------------------------------


def _staff_customer_queryset(params=None):
    return selectors.staff_customer_queryset(params).prefetch_related(
        "addresses"
    )


class StaffCustomerListView(generics.ListAPIView):
    serializer_class = StaffCustomerSerializer
    permission_classes = [IsStaffUser, DjangoModelPermissionsWithView]
    throttle_scope = "customers_read"
    filterset_fields = ["customer_type", "group__code"]
    search_fields = [
        "user__phone_number",
        "user__first_name",
        "user__last_name",
        "company_name",
        "national_id",
        "economic_code",
    ]
    ordering_fields = ["created_at", "updated_at", "company_name"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Customer.objects.none()
        return selectors.staff_customer_queryset(self.request.query_params)


class StaffCustomerDetailView(generics.RetrieveUpdateAPIView):
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_customer"],
        "PATCH": PERMS["change_customer"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "PATCH": "customers_write"}
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return StaffCustomerUpdateSerializer
        return StaffCustomerDetailSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Customer.objects.none()
        return selectors.staff_customer_queryset_plain()

    def patch(self, request, *args, **kwargs):
        customer = self.get_object()
        serializer = StaffCustomerUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        customer = call_customer_service(
            crm_services.update_customer_profile,
            actor=request.user,
            customer_id=customer.pk,
            data=data,
            request_id=request_id,
        )
        refreshed = selectors.staff_customer_queryset_plain().get(pk=customer.pk)
        return Response(StaffCustomerDetailSerializer(refreshed).data)


class CustomerGroupListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerGroupSerializer
    permission_classes = [IsStaffUser, DjangoModelPermissionsWithView]
    filterset_fields = ["is_active", "code"]
    search_fields = ["code", "name"]
    ordering_fields = ["code", "name", "created_at"]
    ordering = ["code"]

    def get_queryset(self):
        return CustomerGroup.objects.annotate(customer_count=Count("customers"))


class CustomerGroupDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CustomerGroupSerializer
    permission_classes = [IsStaffUser, DjangoModelPermissionsWithView]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return CustomerGroup.objects.annotate(customer_count=Count("customers"))

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as exc:
            raise GroupInUse() from exc


# --- Customer self contacts -------------------------------------------------


class CustomerSelfContactListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerContactSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "POST": "customers_write"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerContact.objects.none()
        return selectors.customer_contacts_queryset(
            self.request.user.customer_profile.pk
        )

    @extend_schema(
        request=CustomerContactCreateSerializer,
        responses={201: CustomerContactSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = CustomerContactCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        contact = call_customer_service(
            crm_services.create_contact,
            actor=request.user,
            customer_id=request.user.customer_profile.pk,
            data=data,
            request_id=request_id,
        )
        return Response(
            CustomerContactSerializer(contact).data,
            status=status.HTTP_201_CREATED,
        )


class CustomerSelfContactDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CustomerContactSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {
        "GET": "customers_read",
        "PATCH": "customers_write",
        "DELETE": "customers_write",
    }
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerContact.objects.none()
        return selectors.customer_contacts_queryset(
            self.request.user.customer_profile.pk
        )

    @extend_schema(
        request=CustomerContactUpdateSerializer,
        responses={200: CustomerContactSerializer},
    )
    def patch(self, request, *args, **kwargs):
        contact = self.get_object()
        serializer = CustomerContactUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        if not data:
            return Response(CustomerContactSerializer(contact).data)
        contact = call_customer_service(
            crm_services.update_contact,
            actor=request.user,
            customer_id=self.request.user.customer_profile.pk,
            contact_id=contact.pk,
            data=data,
            request_id=request_id,
        )
        return Response(CustomerContactSerializer(contact).data)

    def delete(self, request, *args, **kwargs):
        contact = self.get_object()
        call_customer_service(
            crm_services.delete_contact,
            actor=request.user,
            customer_id=self.request.user.customer_profile.pk,
            contact_id=contact.pk,
            request_id="",
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Staff CRM contacts -----------------------------------------------------


def _staff_customer_context(request, customer_pk):
    return get_object_or_404(Customer, pk=customer_pk)


class StaffContactListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerContactSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_contact"],
        "POST": PERMS["add_contact"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "POST": "customers_write"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerContact.objects.none()
        _staff_customer_context(self.request, self.kwargs["customer_pk"])
        return selectors.customer_contacts_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerContactCreateSerializer,
        responses={201: CustomerContactSerializer},
    )
    def post(self, request, *args, **kwargs):
        _staff_customer_context(request, self.kwargs["customer_pk"])
        serializer = CustomerContactCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        contact = call_customer_service(
            crm_services.create_contact,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            data=data,
            request_id=request_id,
        )
        return Response(
            CustomerContactSerializer(contact).data,
            status=status.HTTP_201_CREATED,
        )


class StaffContactDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = CustomerContactSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_contact"],
        "PATCH": PERMS["change_contact"],
        "DELETE": PERMS["delete_contact"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {
        "GET": "customers_read",
        "PATCH": "customers_write",
        "DELETE": "customers_write",
    }
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerContact.objects.none()
        return selectors.customer_contacts_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerContactUpdateSerializer,
        responses={200: CustomerContactSerializer},
    )
    def patch(self, request, *args, **kwargs):
        contact = self.get_object()
        serializer = CustomerContactUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        if not data:
            return Response(CustomerContactSerializer(contact).data)
        contact = call_customer_service(
            crm_services.update_contact,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            contact_id=contact.pk,
            data=data,
            request_id=request_id,
        )
        return Response(CustomerContactSerializer(contact).data)

    def delete(self, request, *args, **kwargs):
        contact = self.get_object()
        call_customer_service(
            crm_services.delete_contact,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            contact_id=contact.pk,
            request_id="",
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Staff CRM notes --------------------------------------------------------


class StaffNoteListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerNoteSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_note"],
        "POST": PERMS["add_note"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "POST": "customers_write"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerNote.objects.none()
        _staff_customer_context(self.request, self.kwargs["customer_pk"])
        return selectors.customer_notes_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerNoteCreateSerializer,
        responses={201: CustomerNoteSerializer},
    )
    def post(self, request, *args, **kwargs):
        _staff_customer_context(request, self.kwargs["customer_pk"])
        serializer = CustomerNoteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        note = call_customer_service(
            crm_services.create_note,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            body=data["body"],
            request_id=request_id,
        )
        note = selectors.customer_notes_queryset(note.customer_id).get(pk=note.pk)
        return Response(
            CustomerNoteSerializer(note).data, status=status.HTTP_201_CREATED
        )


class StaffNoteDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = CustomerNoteSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_note"],
        "PATCH": PERMS["change_note"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "PATCH": "customers_write"}
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerNote.objects.none()
        return selectors.customer_notes_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerNoteUpdateSerializer,
        responses={200: CustomerNoteSerializer},
    )
    def patch(self, request, *args, **kwargs):
        note = self.get_object()
        serializer = CustomerNoteUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        note = call_customer_service(
            crm_services.update_note,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            note_id=note.pk,
            body=data["body"],
            request_id=request_id,
        )
        note = selectors.customer_notes_queryset(note.customer_id).get(pk=note.pk)
        return Response(CustomerNoteSerializer(note).data)


# --- Staff CRM tags ---------------------------------------------------------


class StaffTagListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerTagSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_tag"],
        "POST": PERMS["add_tag"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "POST": "customers_write"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerTag.objects.none()
        _staff_customer_context(self.request, self.kwargs["customer_pk"])
        return selectors.customer_tags_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerTagCreateSerializer,
        responses={201: CustomerTagSerializer},
    )
    def post(self, request, *args, **kwargs):
        _staff_customer_context(request, self.kwargs["customer_pk"])
        serializer = CustomerTagCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        tag = call_customer_service(
            crm_services.add_tag,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            label=data["label"],
            request_id=request_id,
        )
        return Response(
            CustomerTagSerializer(tag).data, status=status.HTTP_201_CREATED
        )


class StaffTagDetailView(generics.RetrieveDestroyAPIView):
    serializer_class = CustomerTagSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_tag"],
        "DELETE": PERMS["delete_tag"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {
        "GET": "customers_read",
        "DELETE": "customers_write",
    }
    http_method_names = ["get", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerTag.objects.none()
        return selectors.customer_tags_queryset(self.kwargs["customer_pk"])

    def delete(self, request, *args, **kwargs):
        tag = self.get_object()
        call_customer_service(
            crm_services.delete_tag,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            tag_id=tag.pk,
            request_id="",
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Staff CRM discounts ----------------------------------------------------


class StaffDiscountListCreateView(generics.ListCreateAPIView):
    serializer_class = CustomerDiscountSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_discount"],
        "POST": PERMS["add_discount"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "POST": "customers_write"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerDiscount.objects.none()
        _staff_customer_context(self.request, self.kwargs["customer_pk"])
        return selectors.customer_discounts_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerDiscountCreateSerializer,
        responses={201: CustomerDiscountSerializer},
    )
    def post(self, request, *args, **kwargs):
        _staff_customer_context(request, self.kwargs["customer_pk"])
        serializer = CustomerDiscountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        discount = call_customer_service(
            crm_services.create_discount,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            data=data,
            request_id=request_id,
        )
        discount = selectors.customer_discounts_queryset(discount.customer_id).get(
            pk=discount.pk
        )
        return Response(
            CustomerDiscountSerializer(discount).data,
            status=status.HTTP_201_CREATED,
        )


class StaffDiscountDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = CustomerDiscountSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_discount"],
        "PATCH": PERMS["change_discount"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "PATCH": "customers_write"}
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerDiscount.objects.none()
        return selectors.customer_discounts_queryset(self.kwargs["customer_pk"])

    @extend_schema(
        request=CustomerDiscountUpdateSerializer,
        responses={200: CustomerDiscountSerializer},
    )
    def patch(self, request, *args, **kwargs):
        discount = self.get_object()
        serializer = CustomerDiscountUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        if not data:
            return Response(CustomerDiscountSerializer(discount).data)
        discount = call_customer_service(
            crm_services.update_discount,
            actor=request.user,
            customer_id=self.kwargs["customer_pk"],
            discount_id=discount.pk,
            data=data,
            request_id=request_id,
        )
        discount = selectors.customer_discounts_queryset(discount.customer_id).get(
            pk=discount.pk
        )
        return Response(CustomerDiscountSerializer(discount).data)


class StaffActivityListView(generics.ListAPIView):
    serializer_class = CustomerActivitySerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions = PERMS["view_activity"]
    throttle_scope = "customers_read"
    ordering_fields = ["created_at", "activity_type"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return CustomerActivity.objects.none()
        _staff_customer_context(self.request, self.kwargs["customer_pk"])
        return selectors.customer_activities_queryset(self.kwargs["customer_pk"])


class StaffCreditAccountView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_credit"],
        "POST": PERMS["add_credit"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "customers_read"
    method_throttle_scopes = {"GET": "customers_read", "POST": "customers_write"}

    @extend_schema(responses={200: CustomerCreditAccountSerializer})
    def get(self, request, customer_pk):
        get_object_or_404(Customer, pk=customer_pk)
        try:
            account = CustomerCreditAccount.objects.get(customer_id=customer_pk)
        except CustomerCreditAccount.DoesNotExist as exc:
            raise Http404 from exc
        return Response(CustomerCreditAccountSerializer(account).data)

    @extend_schema(
        request=CustomerCreditAccountCreateSerializer,
        responses={201: CustomerCreditAccountSerializer},
    )
    def post(self, request, customer_pk):
        serializer = CustomerCreditAccountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        account = call_customer_service(
            crm_services.create_credit_account,
            actor=request.user,
            customer_id=customer_pk,
            data=data,
            request_id=request_id,
        )
        return Response(
            CustomerCreditAccountSerializer(account).data,
            status=status.HTTP_201_CREATED,
        )


# --- Organizations staff admin ---------------------------------------------


@extend_schema(tags=["organizations"])
class OrganizationListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffOrganizationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_organization"],
        "POST": PERMS["add_organization"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "organizations_read"
    method_throttle_scopes = {
        "GET": "organizations_read",
        "POST": "organizations_write",
    }
    filterset_fields = ["is_active"]
    search_fields = ["name", "legal_name"]
    ordering_fields = ["name", "created_at"]
    ordering = ["name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Organization.objects.none()
        return selectors.organization_queryset()

    @extend_schema(
        request=OrganizationCreateSerializer,
        responses={201: StaffOrganizationSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = OrganizationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        org = call_customer_service(
            crm_services.create_organization,
            actor=request.user,
            data=data,
            request_id=request_id,
        )
        return Response(
            StaffOrganizationSerializer(org).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["organizations"])
class OrganizationDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = StaffOrganizationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_organization"],
        "PATCH": PERMS["change_organization"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "organizations_read"
    method_throttle_scopes = {
        "GET": "organizations_read",
        "PATCH": "organizations_write",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Organization.objects.none()
        return selectors.organization_queryset()

    @extend_schema(
        request=OrganizationUpdateSerializer,
        responses={200: StaffOrganizationSerializer},
    )
    def patch(self, request, *args, **kwargs):
        org = self.get_object()
        serializer = OrganizationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        if not data:
            return Response(StaffOrganizationSerializer(org).data)
        org = call_customer_service(
            crm_services.update_organization,
            actor=request.user,
            organization_id=org.pk,
            data=data,
            request_id=request_id,
        )
        org = selectors.organization_queryset().get(pk=org.pk)
        return Response(StaffOrganizationSerializer(org).data)


@extend_schema(tags=["organizations"])
class OrganizationMemberListCreateView(generics.ListCreateAPIView):
    serializer_class = StaffOrganizationMemberSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_member"],
        "POST": PERMS["add_member"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "organizations_read"
    method_throttle_scopes = {
        "GET": "organizations_read",
        "POST": "organizations_write",
    }
    filterset_fields = ["is_active"]
    ordering_fields = ["created_at"]
    ordering = ["created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OrganizationMember.objects.none()
        get_object_or_404(Organization, pk=self.kwargs["organization_pk"])
        return selectors.organization_members_queryset(
            self.kwargs["organization_pk"]
        )

    @extend_schema(
        request=OrganizationMemberCreateSerializer,
        responses={201: StaffOrganizationMemberSerializer},
    )
    def post(self, request, *args, **kwargs):
        get_object_or_404(Organization, pk=self.kwargs["organization_pk"])
        serializer = OrganizationMemberCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        member = call_customer_service(
            crm_services.add_organization_member,
            actor=request.user,
            organization_id=self.kwargs["organization_pk"],
            data=data,
            request_id=request_id,
        )
        member = selectors.organization_members_queryset(
            self.kwargs["organization_pk"]
        ).get(pk=member.pk)
        return Response(
            StaffOrganizationMemberSerializer(member).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["organizations"])
class OrganizationMemberDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = StaffOrganizationMemberSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_member"],
        "PATCH": PERMS["change_member"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "organizations_read"
    method_throttle_scopes = {
        "GET": "organizations_read",
        "PATCH": "organizations_write",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OrganizationMember.objects.none()
        return selectors.organization_members_queryset(
            self.kwargs["organization_pk"]
        )

    @extend_schema(
        request=OrganizationMemberUpdateSerializer,
        responses={200: StaffOrganizationMemberSerializer},
    )
    def patch(self, request, *args, **kwargs):
        member = self.get_object()
        serializer = OrganizationMemberUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body_and_request_id(serializer)
        if not data:
            return Response(StaffOrganizationMemberSerializer(member).data)
        member = call_customer_service(
            crm_services.update_organization_member,
            actor=request.user,
            organization_id=self.kwargs["organization_pk"],
            member_id=member.pk,
            data=data,
            request_id=request_id,
        )
        member = selectors.organization_members_queryset(
            self.kwargs["organization_pk"]
        ).get(pk=member.pk)
        return Response(StaffOrganizationMemberSerializer(member).data)


@extend_schema(tags=["organizations"])
class OrganizationRoleListView(generics.ListAPIView):
    serializer_class = OrganizationRoleSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions = PERMS["view_role"]
    throttle_scope = "organizations_read"
    ordering = ["code"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OrganizationRole.objects.none()
        return selectors.organization_roles_queryset()


# --- Organization self-service (read-only) ---------------------------------


def _self_organizations_queryset(user):
    return (
        Organization.objects.filter(
            members__customer__user=user,
            members__is_active=True,
            is_active=True,
        )
        .distinct()
        .select_related("created_by", "updated_by")
    )


@extend_schema(tags=["organizations"])
class SelfOrganizationListView(generics.ListAPIView):
    serializer_class = SelfOrganizationSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "organizations_read"
    ordering = ["name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Organization.objects.none()
        return _self_organizations_queryset(self.request.user)


@extend_schema(tags=["organizations"])
class SelfOrganizationMemberListView(generics.ListAPIView):
    serializer_class = SelfOrganizationMemberSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "organizations_read"
    ordering = ["created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OrganizationMember.objects.none()
        org = get_object_or_404(
            _self_organizations_queryset(self.request.user),
            pk=self.kwargs["organization_pk"],
        )
        return (
            selectors.organization_members_queryset(org.pk)
            .filter(is_active=True, role__is_active=True)
            .order_by("created_at")
        )
