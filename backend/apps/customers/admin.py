from django.contrib import admin

from apps.audit.services import record_audit

from . import services as customer_services
from .models import (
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


class ReadOnlyCRMAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CustomerGroup)
class CustomerGroupAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name")

    def save_model(self, request, obj, form, change):
        before = {}
        if change and obj.pk:
            old = CustomerGroup.objects.filter(pk=obj.pk).first()
            if old is not None:
                before = {
                    "code": old.code,
                    "name": old.name,
                    "description": old.description,
                    "is_active": old.is_active,
                }
        super().save_model(request, obj, form, change)
        after = {
            "code": obj.code,
            "name": obj.name,
            "description": obj.description,
            "is_active": obj.is_active,
        }
        if request.user and request.user.is_authenticated and (not change or before != after):
            record_audit(
                action="customers.group.updated" if change else "customers.group.created",
                entity_type="CustomerGroup",
                entity_id=str(obj.pk),
                actor=request.user,
                before=before,
                after=after,
            )


class CustomerAddressInline(admin.TabularInline):
    model = CustomerAddress
    extra = 0
    fields = (
        "label",
        "receiver_name",
        "receiver_phone",
        "province",
        "city",
        "postal_code",
        "address_line",
        "is_default",
    )


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "customer_type",
        "company_name",
        "group",
        "created_at",
    )
    list_filter = ("customer_type", "group")
    search_fields = (
        "user__username",
        "user__phone_number",
        "company_name",
        "national_id",
        "economic_code",
    )
    inlines = [CustomerAddressInline]

    def save_model(self, request, obj, form, change):
        before = None
        if change and obj.pk:
            old = (
                Customer.objects.select_related("group")
                .filter(pk=obj.pk)
                .first()
            )
            if old is not None:
                before = {
                    "customer_type": old.customer_type,
                    "company_name": old.company_name,
                    "national_id": old.national_id,
                    "economic_code": old.economic_code,
                    "group_id": str(old.group_id) if old.group_id else None,
                    "group_code": old.group.code if old.group_id else None,
                }
        super().save_model(request, obj, form, change)
        after = {
            "customer_type": obj.customer_type,
            "company_name": obj.company_name,
            "national_id": obj.national_id,
            "economic_code": obj.economic_code,
            "group_id": str(obj.group_id) if obj.group_id else None,
            "group_code": obj.group.code if obj.group_id else None,
        }
        if (
            request.user
            and request.user.is_authenticated
            and (before is None or before != after)
        ):
            record_audit(
                action=(
                    "customers.customer.admin_updated"
                    if change
                    else "customers.customer.admin_created"
                ),
                entity_type="Customer",
                entity_id=str(obj.pk),
                actor=request.user,
                before=before or {},
                after=after,
            )
            if before is not None and before != after:
                customer_services.record_customer_activity(
                    customer=obj,
                    activity_type="profile_updated",
                    summary="Customer profile/group updated in admin.",
                    actor=request.user,
                    metadata=after,
                )


@admin.register(CustomerAddress)
class CustomerAddressAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "receiver_name",
        "city",
        "province",
        "is_default",
    )
    list_filter = ("province", "city", "is_default")
    search_fields = (
        "customer__user__phone_number",
        "receiver_name",
        "receiver_phone",
        "postal_code",
    )


@admin.register(CustomerContact)
class CustomerContactAdmin(ReadOnlyCRMAdmin):
    list_display = ("customer", "full_name", "role_title", "is_primary", "is_active")
    list_filter = ("is_primary", "is_active")
    search_fields = ("full_name", "phone", "email")


@admin.register(CustomerTag)
class CustomerTagAdmin(ReadOnlyCRMAdmin):
    list_display = ("customer", "label", "created_at")
    search_fields = ("label",)


@admin.register(CustomerNote)
class CustomerNoteAdmin(ReadOnlyCRMAdmin):
    list_display = ("customer", "author", "created_at")
    search_fields = ("customer__user__username",)


@admin.register(CustomerDiscount)
class CustomerDiscountAdmin(ReadOnlyCRMAdmin):
    list_display = (
        "customer",
        "code",
        "discount_type",
        "percentage",
        "amount_toman",
        "is_active",
        "valid_until",
    )
    list_filter = ("discount_type", "is_active")
    search_fields = ("code", "name")


@admin.register(CustomerActivity)
class CustomerActivityAdmin(ReadOnlyCRMAdmin):
    list_display = ("customer", "activity_type", "summary", "created_at")
    list_filter = ("activity_type",)
    search_fields = ("summary", "activity_type")


@admin.register(Organization)
class OrganizationAdmin(ReadOnlyCRMAdmin):
    list_display = ("name", "legal_name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "legal_name")


@admin.register(OrganizationRole)
class OrganizationRoleAdmin(ReadOnlyCRMAdmin):
    list_display = ("code", "name", "is_active")
    search_fields = ("code", "name")


@admin.register(OrganizationMember)
class OrganizationMemberAdmin(ReadOnlyCRMAdmin):
    list_display = ("organization", "customer", "role", "is_active", "created_at")
    list_filter = ("is_active", "role")
    search_fields = ("organization__name",)


@admin.register(CustomerCreditAccount)
class CustomerCreditAccountAdmin(ReadOnlyCRMAdmin):
    list_display = (
        "customer",
        "credit_limit_toman",
        "outstanding_balance_toman",
        "is_active",
    )
    list_filter = ("is_active",)
