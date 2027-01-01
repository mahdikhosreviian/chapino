from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.api.serializers import PhoneNumberField, UserSummarySerializer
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
from apps.customers.validators import normalize_postal_code


class CustomerGroupSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerGroup
        fields = ["id", "code", "name"]
        read_only_fields = fields


class CustomerGroupSerializer(serializers.ModelSerializer):
    customer_count = serializers.SerializerMethodField()

    class Meta:
        model = CustomerGroup
        fields = [
            "id",
            "code",
            "name",
            "description",
            "is_active",
            "customer_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "customer_count", "created_at", "updated_at"]

    def get_customer_count(self, group: CustomerGroup) -> int:
        annotated = getattr(group, "customer_count", None)
        return annotated if annotated is not None else group.customers.count()

    def validate_code(self, value: str) -> str:
        if self.instance is not None and value != self.instance.code:
            raise serializers.ValidationError(
                _("The group code cannot be changed after creation.")
            )
        return value


class CustomerProfileSerializer(serializers.ModelSerializer):
    phone_number = serializers.CharField(
        source="user.phone_number", read_only=True
    )
    username = serializers.CharField(source="user.username", read_only=True)
    email = serializers.EmailField(
        source="user.email", required=False, allow_blank=True
    )
    first_name = serializers.CharField(
        source="user.first_name",
        required=False,
        allow_blank=True,
        max_length=150,
    )
    last_name = serializers.CharField(
        source="user.last_name",
        required=False,
        allow_blank=True,
        max_length=150,
    )
    group = CustomerGroupSummarySerializer(read_only=True)
    customer_type_display = serializers.CharField(
        source="get_customer_type_display", read_only=True
    )

    class Meta:
        model = Customer
        fields = [
            "id",
            "username",
            "phone_number",
            "email",
            "first_name",
            "last_name",
            "customer_type",
            "customer_type_display",
            "company_name",
            "national_id",
            "economic_code",
            "group",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "username",
            "phone_number",
            "group",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        customer_type = attrs.get(
            "customer_type",
            self.instance.customer_type if self.instance else Customer.Type.INDIVIDUAL,
        )
        company_name = attrs.get(
            "company_name",
            self.instance.company_name if self.instance else "",
        )
        if (
            customer_type == Customer.Type.LEGAL
            and not company_name.strip()
        ):
            raise serializers.ValidationError(
                {
                    "company_name": _(
                        "Company name is required for legal customers."
                    )
                }
            )
        return attrs

    def update(self, instance, validated_data):
        user_data = validated_data.pop("user", {})
        with transaction.atomic():
            if user_data:
                for field, value in user_data.items():
                    setattr(instance.user, field, value)
                instance.user.save()
            instance = super().update(instance, validated_data)
        return instance


class CustomerAddressSerializer(serializers.ModelSerializer):
    receiver_phone = PhoneNumberField(max_length=20)
    postal_code = serializers.CharField(max_length=20)

    class Meta:
        model = CustomerAddress
        fields = [
            "id",
            "label",
            "receiver_name",
            "receiver_phone",
            "province",
            "city",
            "postal_code",
            "address_line",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_postal_code(self, value: str) -> str:
        try:
            return normalize_postal_code(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

    def create(self, validated_data):
        customer = validated_data.pop("customer")
        with transaction.atomic():
            # Serialise concurrent default-address changes for this customer.
            Customer.objects.select_for_update().get(pk=customer.pk)
            has_addresses = CustomerAddress.objects.filter(
                customer=customer
            ).exists()
            make_default = bool(validated_data.get("is_default")) or not has_addresses
            if make_default:
                CustomerAddress.objects.filter(
                    customer=customer, is_default=True
                ).update(is_default=False)
            validated_data["is_default"] = make_default
            return CustomerAddress.objects.create(
                customer=customer, **validated_data
            )

    def update(self, instance, validated_data):
        with transaction.atomic():
            Customer.objects.select_for_update().get(
                pk=instance.customer_id
            )
            make_default = validated_data.get(
                "is_default", instance.is_default
            )
            if make_default:
                CustomerAddress.objects.filter(
                    customer_id=instance.customer_id,
                    is_default=True,
                ).exclude(pk=instance.pk).update(is_default=False)
            return super().update(instance, validated_data)


class CustomerAddressSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerAddress
        fields = [
            "id",
            "label",
            "receiver_name",
            "receiver_phone",
            "province",
            "city",
            "postal_code",
            "address_line",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class StaffCustomerSerializer(serializers.ModelSerializer):
    user = UserSummarySerializer(read_only=True)
    group = CustomerGroupSummarySerializer(read_only=True)
    customer_type_display = serializers.CharField(
        source="get_customer_type_display", read_only=True
    )
    address_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Customer
        fields = [
            "id",
            "user",
            "customer_type",
            "customer_type_display",
            "company_name",
            "national_id",
            "economic_code",
            "group",
            "address_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class StaffCustomerDetailSerializer(StaffCustomerSerializer):
    addresses = CustomerAddressSummarySerializer(many=True, read_only=True)

    class Meta(StaffCustomerSerializer.Meta):
        fields = [*StaffCustomerSerializer.Meta.fields, "addresses"]
        read_only_fields = fields

# --- Sprint 8 CRM, organizations and credit ---------------------------------

from apps.common.api.serializers import (  # noqa: E402
    AwareDateTimeField,
    RequestIdMixin,
    StrictSerializer,
    StrictSerializerMixin,
    TomanAmountField,
)


class StrictModelSerializer(StrictSerializerMixin, serializers.ModelSerializer):
    pass


class _NoFloatDecimalField(serializers.DecimalField):
    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Must be a decimal value.")
        return super().to_internal_value(data)


class CustomerContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerContact
        fields = [
            "id",
            "full_name",
            "role_title",
            "phone",
            "email",
            "is_primary",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerContactCreateSerializer(RequestIdMixin):
    full_name = serializers.CharField(max_length=150)
    role_title = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    phone = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(
        max_length=254, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    is_primary = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)


class CustomerContactUpdateSerializer(RequestIdMixin):
    full_name = serializers.CharField(max_length=150, required=False)
    role_title = serializers.CharField(max_length=100, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    is_primary = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)


class CustomerTagSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerTag
        fields = ["id", "label", "created_at", "updated_at"]
        read_only_fields = fields


class CustomerTagCreateSerializer(RequestIdMixin):
    label = serializers.CharField(max_length=64)


class CustomerNoteSerializer(serializers.ModelSerializer):
    author_id = serializers.UUIDField(read_only=True)
    author_username = serializers.CharField(
        source="author.username", read_only=True
    )

    class Meta:
        model = CustomerNote
        fields = [
            "id",
            "author_id",
            "author_username",
            "body",
            "request_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerNoteCreateSerializer(RequestIdMixin):
    body = serializers.CharField(max_length=4000)


class CustomerNoteUpdateSerializer(RequestIdMixin):
    body = serializers.CharField(max_length=4000)


class CustomerDiscountSerializer(serializers.ModelSerializer):
    customer_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CustomerDiscount
        fields = [
            "id",
            "customer_id",
            "code",
            "name",
            "description",
            "discount_type",
            "percentage",
            "amount_toman",
            "valid_from",
            "valid_until",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerDiscountCreateSerializer(RequestIdMixin):
    code = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=200)
    description = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default=""
    )
    discount_type = serializers.ChoiceField(
        choices=CustomerDiscount.DiscountType.choices
    )
    percentage = _NoFloatDecimalField(
        max_digits=7,
        decimal_places=4,
        required=False,
        allow_null=True,
        default=None,
    )
    amount_toman = TomanAmountField(required=False, allow_null=True, default=None)
    valid_from = AwareDateTimeField()
    valid_until = AwareDateTimeField()
    is_active = serializers.BooleanField(required=False, default=True)


class CustomerDiscountUpdateSerializer(RequestIdMixin):
    code = serializers.CharField(max_length=64, required=False)
    name = serializers.CharField(max_length=200, required=False)
    description = serializers.CharField(
        max_length=4000, required=False, allow_blank=True
    )
    discount_type = serializers.ChoiceField(
        choices=CustomerDiscount.DiscountType.choices, required=False
    )
    percentage = _NoFloatDecimalField(
        max_digits=7,
        decimal_places=4,
        required=False,
        allow_null=True,
    )
    amount_toman = TomanAmountField(required=False, allow_null=True)
    valid_from = AwareDateTimeField(required=False)
    valid_until = AwareDateTimeField(required=False)
    is_active = serializers.BooleanField(required=False)


class CustomerActivitySerializer(serializers.ModelSerializer):
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = CustomerActivity
        fields = [
            "id",
            "activity_type",
            "summary",
            "description",
            "actor_id",
            "system_actor",
            "metadata",
            "request_id",
            "created_at",
        ]
        read_only_fields = fields


class StaffCustomerUpdateSerializer(RequestIdMixin):
    customer_type = serializers.ChoiceField(
        choices=Customer.Type.choices, required=False
    )
    company_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    national_id = serializers.CharField(
        max_length=20, required=False, allow_blank=True
    )
    economic_code = serializers.CharField(
        max_length=20, required=False, allow_blank=True
    )
    group = serializers.UUIDField(required=False, allow_null=True)


class CustomerCreditAccountSerializer(serializers.ModelSerializer):
    customer_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CustomerCreditAccount
        fields = [
            "id",
            "customer_id",
            "currency",
            "credit_limit_toman",
            "outstanding_balance_toman",
            "is_active",
            "approved_by",
            "approved_at",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerCreditAccountCreateSerializer(RequestIdMixin):
    credit_limit_toman = TomanAmountField()
    notes = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default=""
    )


class OrganizationRoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationRole
        fields = ["id", "code", "name", "description", "is_active"]
        read_only_fields = fields


class StaffOrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "legal_name",
            "national_id",
            "economic_code",
            "phone",
            "email",
            "address",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SelfOrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "legal_name",
            "phone",
            "email",
            "address",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class OrganizationCreateSerializer(RequestIdMixin):
    name = serializers.CharField(max_length=200)
    legal_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    national_id = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    economic_code = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    phone = serializers.CharField(
        max_length=32, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(
        max_length=254, required=False, allow_blank=True, default=""
    )
    address = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(
        max_length=4000, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class OrganizationUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(max_length=200, required=False)
    legal_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    national_id = serializers.CharField(
        max_length=20, required=False, allow_blank=True
    )
    economic_code = serializers.CharField(
        max_length=20, required=False, allow_blank=True
    )
    phone = serializers.CharField(
        max_length=32, required=False, allow_blank=True
    )
    email = serializers.EmailField(
        max_length=254, required=False, allow_blank=True
    )
    address = serializers.CharField(
        max_length=1000, required=False, allow_blank=True
    )
    notes = serializers.CharField(
        max_length=4000, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)


class StaffOrganizationMemberSerializer(serializers.ModelSerializer):
    customer_id = serializers.UUIDField(read_only=True)
    customer_name = serializers.SerializerMethodField()
    role = OrganizationRoleSerializer(read_only=True)

    class Meta:
        model = OrganizationMember
        fields = [
            "id",
            "organization_id",
            "customer_id",
            "customer_name",
            "role",
            "is_active",
            "deactivated_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_customer_name(self, obj):
        customer = obj.customer
        if customer.company_name:
            return customer.company_name
        user = customer.user
        full_name = f"{user.first_name} {user.last_name}".strip()
        return full_name or user.username


class SelfOrganizationMemberSerializer(serializers.ModelSerializer):
    customer_id = serializers.UUIDField(read_only=True)
    customer_name = serializers.SerializerMethodField()
    role_code = serializers.CharField(source="role.code", read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)

    class Meta:
        model = OrganizationMember
        fields = [
            "id",
            "organization_id",
            "customer_id",
            "customer_name",
            "role_code",
            "role_name",
            "is_active",
            "created_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_customer_name(self, obj):
        customer = obj.customer
        if customer.company_name:
            return customer.company_name
        user = customer.user
        full_name = f"{user.first_name} {user.last_name}".strip()
        return full_name or user.username


class OrganizationMemberCreateSerializer(RequestIdMixin):
    customer = serializers.UUIDField()
    role = serializers.UUIDField()
    is_active = serializers.BooleanField(required=False, default=True)


class OrganizationMemberUpdateSerializer(RequestIdMixin):
    role = serializers.UUIDField(required=False)
    is_active = serializers.BooleanField(required=False)
