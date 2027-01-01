from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .validators import (
    validate_attribute_schema,
    validate_attribute_value,
    validate_metadata_url,
)


class ProductCategory(BaseModel):
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
    )
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(pk=F("parent_id")),
                name="category_not_own_parent",
            )
        ]

    def clean(self):
        super().clean()
        if not self.parent_id:
            return
        if self.pk and self.parent_id == self.pk:
            raise ValidationError(
                {"parent": _("A category cannot be its own parent.")}
            )
        visited = set()
        ancestor = self.parent
        while ancestor is not None:
            if self.pk and ancestor.pk == self.pk:
                raise ValidationError(
                    {"parent": _("Category hierarchy cannot contain a cycle.")}
                )
            if ancestor.pk in visited:
                break
            visited.add(ancestor.pk)
            ancestor = ancestor.parent

    def __str__(self) -> str:
        return self.name


class ProductionMethod(BaseModel):
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self) -> str:
        return self.name


class Product(BaseModel):
    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = "available", _("Available")
        OUT_OF_STOCK = "out_of_stock", _("Out of stock")
        QUOTE_REQUIRED = "quote_required", _("Quote required")
        SUPPLIER_SOURCED = "supplier_sourced", _("Supplier sourced")
        TEMPORARILY_UNAVAILABLE = "temporarily_unavailable", (
            _("Temporarily unavailable")
        )
        DISCONTINUED = "discontinued", _("Discontinued")

    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.PROTECT,
        related_name="products",
    )
    sku = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200)
    slug = models.CharField(max_length=200, unique=True)
    short_description = models.TextField(blank=True)
    description = models.TextField(blank=True)
    availability_status = models.CharField(
        max_length=32,
        choices=AvailabilityStatus.choices,
        default=AvailabilityStatus.AVAILABLE,
        db_index=True,
    )
    # Interim supplier metadata until the Supplier domain arrives in Sprint 7.
    # These fields are staff-only and never exposed by the public API.
    supplier_source = models.CharField(max_length=255, blank=True)
    supplier_lead_time_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    is_active = models.BooleanField(default=True, db_index=True)
    is_published = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["name", "sku"]
        indexes = [
            models.Index(
                fields=["is_active", "is_published"],
                name="product_public_visibility_idx",
            ),
            models.Index(
                fields=["category", "availability_status"],
                name="product_category_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    ~Q(availability_status="supplier_sourced")
                    | (
                        ~Q(supplier_source="")
                        & Q(supplier_lead_time_days__isnull=False)
                    )
                ),
                name="supplier_sourced_requires_source_and_lead_time",
            ),
            models.CheckConstraint(
                condition=(
                    Q(supplier_lead_time_days__isnull=True)
                    | Q(supplier_lead_time_days__gt=0)
                ),
                name="supplier_lead_time_positive",
            ),
        ]

    def clean(self):
        super().clean()
        if self.availability_status != self.AvailabilityStatus.SUPPLIER_SOURCED:
            return
        errors = {}
        if not (self.supplier_source or "").strip():
            errors["supplier_source"] = _(
                "Supplier source is required for supplier-sourced products."
            )
        if self.supplier_lead_time_days is None:
            errors["supplier_lead_time_days"] = _(
                "Supplier lead time is required for supplier-sourced products."
            )
        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"{self.sku} - {self.name}"


class ProductProductionMethod(BaseModel):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="production_method_links",
    )
    production_method = models.ForeignKey(
        ProductionMethod,
        on_delete=models.PROTECT,
        related_name="product_links",
    )
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ["product", "production_method__sort_order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "production_method"],
                name="uniq_product_production_method",
            )
        ]

    def __str__(self) -> str:
        return f"{self.product} - {self.production_method}"


class ProductAttribute(BaseModel):
    """Dynamic product attribute definition (schema), not a customer input.

    Customer-selected values for orders/quotes are deferred to the order/quote
    line snapshots of later sprints.
    """

    class DataType(models.TextChoices):
        TEXT = "text", _("Text")
        INTEGER = "integer", _("Integer")
        DECIMAL = "decimal", _("Decimal")
        SINGLE_CHOICE = "single_choice", _("Single choice")
        MULTI_CHOICE = "multi_choice", _("Multi choice")
        BOOLEAN = "boolean", _("Boolean")
        DIMENSION = "dimension", _("Dimension")
        FILE = "file", _("File")
        COLOR = "color", _("Color")

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="attributes",
    )
    code = models.CharField(max_length=64)
    label = models.CharField(max_length=150)
    data_type = models.CharField(max_length=32, choices=DataType.choices)
    unit = models.CharField(max_length=32, blank=True)
    is_required = models.BooleanField(default=False)
    options = models.JSONField(default=list, blank=True)
    validation_rules = models.JSONField(default=dict, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "label", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "code"],
                name="uniq_attribute_code_per_product",
            )
        ]

    def clean(self):
        super().clean()
        validate_attribute_schema(self.data_type, self.options, self.validation_rules)

    def __str__(self) -> str:
        return f"{self.product} - {self.label}"


class ProductAttributeValue(BaseModel):
    """Product-level preset/default value for a ProductAttribute schema.

    This is NOT a customer-submitted order or quote value. Customer-selected
    values will live in future order/quote snapshots (Sprint 3/4) so product
    schema changes never alter historical records.
    """

    attribute = models.OneToOneField(
        ProductAttribute,
        on_delete=models.CASCADE,
        related_name="preset_value",
    )
    value = models.JSONField()

    class Meta:
        ordering = ["attribute__sort_order", "created_at"]

    def clean(self):
        super().clean()
        if not self.attribute_id:
            return
        attribute = self.attribute
        validate_attribute_value(
            attribute.data_type,
            attribute.options,
            attribute.validation_rules,
            self.value,
        )

    def __str__(self) -> str:
        return f"Preset for {self.attribute}"


class ProductOptionGroup(BaseModel):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="option_groups",
    )
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "code"],
                name="uniq_option_group_code_per_product",
            )
        ]

    def __str__(self) -> str:
        return f"{self.product} - {self.name}"


class ProductOption(BaseModel):
    group = models.ForeignKey(
        ProductOptionGroup,
        on_delete=models.CASCADE,
        related_name="options",
    )
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "code"],
                name="uniq_option_code_per_group",
            )
        ]

    def __str__(self) -> str:
        return f"{self.group} - {self.name}"


class ProductOptionValue(BaseModel):
    option = models.ForeignKey(
        ProductOption,
        on_delete=models.CASCADE,
        related_name="values",
    )
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    incompatible_values = models.ManyToManyField(
        "self",
        symmetrical=True,
        blank=True,
    )

    class Meta:
        ordering = ["sort_order", "name", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["option", "code"],
                name="uniq_option_value_code_per_option",
            )
        ]

    @property
    def product_id(self):
        return self.option.group.product_id

    def __str__(self) -> str:
        return f"{self.option} - {self.name}"


class ProductVariant(BaseModel):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    sku = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    option_fingerprint = models.CharField(max_length=64, editable=False)
    option_values = models.ManyToManyField(
        ProductOptionValue,
        related_name="variants",
        blank=True,
    )

    class Meta:
        ordering = ["name", "sku"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "option_fingerprint"],
                name="uniq_variant_combination_per_product",
            )
        ]

    def __str__(self) -> str:
        return self.sku


class ProductImage(BaseModel):
    """Image URL metadata only; the backend never fetches the URL."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
    )
    url = models.URLField(
        max_length=500,
        validators=[validate_metadata_url],
    )
    alt_text = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "created_at"]

    def __str__(self) -> str:
        return self.alt_text or self.url


class ProductDocument(BaseModel):
    """Document URL metadata only; the backend never fetches the URL."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    title = models.CharField(max_length=200)
    url = models.URLField(
        max_length=500,
        validators=[validate_metadata_url],
    )
    is_public = models.BooleanField(default=False, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "title"]

    def __str__(self) -> str:
        return self.title
