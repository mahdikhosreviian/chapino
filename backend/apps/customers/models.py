from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel, UserTrackedModel


class CustomerGroup(BaseModel):
    """Business grouping from the specification.

    Discount/pricing rules are deliberately not attached here; they belong to
    the pricing sprint and require owner-approved rules.
    """

    class Code(models.TextChoices):
        NORMAL = "normal", _("Normal")
        PERMANENT = "permanent", _("Permanent")
        PARTNER = "partner", _("Partner")
        WHOLESALE = "wholesale", _("Wholesale")
        ORGANIZATIONAL = "organizational", _("Organizational")

    code = models.CharField(
        max_length=32, unique=True, choices=Code.choices
    )
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.name


class Customer(BaseModel):
    class Type(models.TextChoices):
        INDIVIDUAL = "individual", _("Individual")
        LEGAL = "legal", _("Legal entity")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile",
    )
    group = models.ForeignKey(
        CustomerGroup,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="customers",
    )
    customer_type = models.CharField(
        max_length=16,
        choices=Type.choices,
        default=Type.INDIVIDUAL,
        db_index=True,
    )
    company_name = models.CharField(max_length=255, blank=True)
    national_id = models.CharField(max_length=20, blank=True)
    economic_code = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    ~models.Q(customer_type="legal")
                    | ~models.Q(company_name="")
                ),
                name="legal_customer_requires_company_name",
            )
        ]

    def clean(self):
        super().clean()
        if self.customer_type == self.Type.LEGAL and not self.company_name.strip():
            raise ValidationError(
                {"company_name": _("Company name is required for legal customers.")}
            )

    def __str__(self) -> str:
        return self.company_name or self.user.get_username()


class CustomerAddress(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="addresses",
    )
    label = models.CharField(max_length=50, blank=True)
    receiver_name = models.CharField(max_length=150)
    receiver_phone = models.CharField(max_length=20)
    province = models.CharField(max_length=100)
    city = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=10)
    address_line = models.TextField()
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        indexes = [
            models.Index(
                fields=["customer", "is_default"],
                name="address_customer_default_idx",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["customer"],
                condition=models.Q(is_default=True),
                name="unique_default_address_per_customer",
            )
        ]

    def __str__(self) -> str:
        return f"{self.receiver_name} - {self.city}"


class CustomerContact(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="contacts",
    )
    full_name = models.CharField(max_length=150)
    role_title = models.CharField(max_length=100, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(max_length=254, blank=True, default="")
    is_primary = models.BooleanField(default=False)
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-is_primary", "full_name"]
        indexes = [
            models.Index(
                fields=["customer", "is_active"],
                name="cust_contact_customer_idx",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(full_name__regex=r"\S"),
                name="customers_contact_full_name_nonblank",
            ),
            models.UniqueConstraint(
                fields=["customer"],
                condition=models.Q(is_primary=True, is_active=True),
                name="uniq_primary_contact_per_customer",
            ),
        ]

    def __str__(self) -> str:
        return self.full_name


class CustomerTag(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="tags",
    )
    label = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["label"]
        indexes = [
            models.Index(
                fields=["customer", "label"], name="cust_tag_customer_idx"
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "label"],
                name="uniq_customer_tag_label",
            ),
            models.CheckConstraint(
                condition=models.Q(label__regex=r"\S"),
                name="customers_tag_label_nonblank",
            ),
        ]

    def __str__(self) -> str:
        return self.label


class CustomerNote(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="notes",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    body = models.TextField()
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["customer", "created_at"],
                name="cust_note_customer_idx",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(body__regex=r"\S"),
                name="customers_note_body_nonblank",
            )
        ]


class CustomerDiscount(BaseModel):
    class DiscountType(models.TextChoices):
        PERCENTAGE = "percentage", _("Percentage")
        FIXED_AMOUNT = "fixed_amount", _("Fixed Toman amount")

    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="discounts",
    )
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    discount_type = models.CharField(
        max_length=16, choices=DiscountType.choices
    )
    percentage = models.DecimalField(
        max_digits=7, decimal_places=4, null=True, blank=True
    )
    amount_toman = models.BigIntegerField(null=True, blank=True)
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-is_active", "-valid_from"]
        indexes = [
            models.Index(
                fields=["customer", "is_active"],
                name="cust_discount_customer_idx",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "code"],
                name="uniq_customer_discount_code",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    discount_type__in=["percentage", "fixed_amount"]
                ),
                name="customers_discount_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(code__regex=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"),
                name="customers_discount_code_format",
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"\S"),
                name="customers_discount_name_nonblank",
            ),
            models.CheckConstraint(
                condition=models.Q(valid_until__gt=models.F("valid_from")),
                name="customers_discount_validity_window",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        discount_type="percentage",
                        percentage__isnull=False,
                        percentage__gt=0,
                        percentage__lte=100,
                        amount_toman__isnull=True,
                    )
                    | models.Q(
                        discount_type="fixed_amount",
                        amount_toman__isnull=False,
                        amount_toman__gt=0,
                        percentage__isnull=True,
                    )
                ),
                name="customers_discount_value_consistency",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({self.customer_id})"


class CustomerActivity(BaseModel):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="activities",
    )
    activity_type = models.CharField(max_length=64)
    summary = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    system_actor = models.CharField(max_length=100, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["customer", "created_at"],
                name="cust_activity_customer_idx",
            ),
            models.Index(
                fields=["activity_type", "created_at"],
                name="cust_activity_type_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(activity_type__regex=r"\S"),
                name="customers_activity_type_nonblank",
            ),
            models.CheckConstraint(
                condition=models.Q(summary__regex=r"\S"),
                name="customers_activity_summary_nonblank",
            ),
            models.CheckConstraint(
                condition=models.Q(actor__isnull=False)
                | ~models.Q(system_actor=""),
                name="customers_activity_actor_required",
            ),
        ]


class Organization(UserTrackedModel):
    name = models.CharField(max_length=200)
    legal_name = models.CharField(max_length=255, blank=True, default="")
    national_id = models.CharField(max_length=20, blank=True, default="")
    economic_code = models.CharField(max_length=20, blank=True, default="")
    phone = models.CharField(max_length=32, blank=True, default="")
    email = models.EmailField(max_length=254, blank=True, default="")
    address = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(name__regex=r"\S"),
                name="customers_org_name_nonblank",
            )
        ]

    def __str__(self) -> str:
        return self.name


class OrganizationRole(BaseModel):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(code__regex=r"^[a-z][a-z0-9_]{0,31}$"),
                name="customers_org_role_code_format",
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"\S"),
                name="customers_org_role_name_nonblank",
            ),
        ]

    def __str__(self) -> str:
        return self.code


class OrganizationMember(BaseModel):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="members",
    )
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="organization_memberships",
    )
    role = models.ForeignKey(
        OrganizationRole,
        on_delete=models.PROTECT,
        related_name="members",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    deactivated_at = models.DateTimeField(null=True, blank=True)
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["organization", "created_at"]
        indexes = [
            models.Index(
                fields=["organization", "is_active"],
                name="org_member_org_idx",
            ),
            models.Index(
                fields=["customer", "is_active"],
                name="org_member_customer_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "customer"],
                name="uniq_organization_customer_member",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_active=True, deactivated_at__isnull=True)
                    | models.Q(is_active=False, deactivated_at__isnull=False)
                ),
                name="customers_org_member_active_consistency",
            ),
        ]


class CustomerCreditAccount(BaseModel):
    customer = models.OneToOneField(
        Customer,
        on_delete=models.PROTECT,
        related_name="credit_account",
    )
    currency = models.CharField(max_length=3, default="TOM")
    credit_limit_toman = models.BigIntegerField()
    outstanding_balance_toman = models.BigIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(currency="TOM"),
                name="customers_credit_currency_toman",
            ),
            models.CheckConstraint(
                condition=models.Q(credit_limit_toman__gt=0),
                name="customers_credit_limit_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(outstanding_balance_toman__gte=0),
                name="customers_credit_outstanding_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    outstanding_balance_toman__lte=models.F(
                        "credit_limit_toman"
                    )
                ),
                name="customers_credit_outstanding_bounded",
            ),
        ]

    def __str__(self) -> str:
        return f"Credit {self.customer_id}"
