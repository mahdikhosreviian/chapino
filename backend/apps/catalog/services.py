"""Write services for the catalog app.

Views and serializers stay thin and delegate all multi-step writes and
business validation to these functions.
"""

import hashlib

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import ValidationError

from .api.exceptions import (
    CatalogItemInUse,
    CategoryInUse,
    ProductionMethodInUse,
)
from .models import (
    Product,
    ProductAttribute,
    ProductAttributeValue,
    ProductCategory,
    ProductDocument,
    ProductImage,
    ProductOption,
    ProductOptionGroup,
    ProductOptionValue,
    ProductProductionMethod,
    ProductVariant,
    ProductionMethod,
)


def _translate_django_error(exc: DjangoValidationError) -> ValidationError:
    if hasattr(exc, "message_dict"):
        detail = {
            key: list(value) for key, value in exc.message_dict.items()
        }
    else:
        detail = {"non_field_errors": [str(message) for message in exc.messages]}
    return ValidationError(detail)


def _full_clean(instance) -> None:
    try:
        instance.full_clean()
    except DjangoValidationError as exc:
        raise _translate_django_error(exc) from exc


def _ensure_immutable_reference(instance, data: dict, field_name: str) -> None:
    if field_name not in data:
        return
    new_value = data[field_name]
    new_id = getattr(new_value, "pk", new_value)
    old_id = getattr(instance, f"{field_name}_id")
    if new_id != old_id:
        raise ValidationError(
            {field_name: ["This field cannot be changed after creation."]}
        )
    data.pop(field_name, None)


# --- Categories --------------------------------------------------------------


def create_category(data: dict) -> ProductCategory:
    data = dict(data)
    with transaction.atomic():
        category = ProductCategory(**data)
        _full_clean(category)
        category.save()
        return category


def update_category(category: ProductCategory, data: dict) -> ProductCategory:
    data = dict(data)
    with transaction.atomic():
        for field, value in data.items():
            setattr(category, field, value)
        _full_clean(category)
        category.save()
        return category


def delete_category(category: ProductCategory) -> None:
    try:
        with transaction.atomic():
            category.delete()
    except ProtectedError as exc:
        raise CategoryInUse() from exc


# --- Production methods ------------------------------------------------------


def create_production_method(data: dict) -> ProductionMethod:
    data = dict(data)
    with transaction.atomic():
        method = ProductionMethod(**data)
        _full_clean(method)
        method.save()
        return method


def update_production_method(
    method: ProductionMethod, data: dict
) -> ProductionMethod:
    data = dict(data)
    with transaction.atomic():
        for field, value in data.items():
            setattr(method, field, value)
        _full_clean(method)
        method.save()
        return method


def delete_production_method(method: ProductionMethod) -> None:
    try:
        with transaction.atomic():
            method.delete()
    except ProtectedError as exc:
        raise ProductionMethodInUse() from exc


# --- Products ----------------------------------------------------------------


def create_product(data: dict) -> Product:
    data = dict(data)
    with transaction.atomic():
        product = Product(**data)
        _full_clean(product)
        product.save()
        return product


def update_product(product: Product, data: dict) -> Product:
    data = dict(data)
    with transaction.atomic():
        for field, value in data.items():
            setattr(product, field, value)
        _full_clean(product)
        product.save()
        return product


def archive_product(product: Product) -> Product:
    """Archive instead of hard-deleting so catalog references stay stable."""

    with transaction.atomic():
        product.is_active = False
        product.is_published = False
        product.save(update_fields=["is_active", "is_published", "updated_at"])
        return product


def create_product_production_method(
    data: dict,
) -> ProductProductionMethod:
    data = dict(data)
    with transaction.atomic():
        link = ProductProductionMethod(**data)
        _full_clean(link)
        link.save()
        return link


def update_product_production_method(
    link: ProductProductionMethod, data: dict
) -> ProductProductionMethod:
    data = dict(data)
    with transaction.atomic():
        _ensure_immutable_reference(link, data, "product")
        for field, value in data.items():
            setattr(link, field, value)
        _full_clean(link)
        link.save()
        return link


def delete_product_production_method(link: ProductProductionMethod) -> None:
    with transaction.atomic():
        link.delete()


# --- Dynamic attributes ------------------------------------------------------


def create_attribute(data: dict) -> ProductAttribute:
    data = dict(data)
    with transaction.atomic():
        attribute = ProductAttribute(**data)
        _full_clean(attribute)
        attribute.save()
        return attribute


def update_attribute(
    attribute: ProductAttribute, data: dict
) -> ProductAttribute:
    data = dict(data)
    with transaction.atomic():
        _ensure_immutable_reference(attribute, data, "product")
        for field, value in data.items():
            setattr(attribute, field, value)
        _full_clean(attribute)
        attribute.save()
        return attribute


def delete_attribute(attribute: ProductAttribute) -> None:
    with transaction.atomic():
        attribute.delete()


def create_attribute_value(data: dict) -> ProductAttributeValue:
    data = dict(data)
    attribute = data.get("attribute")
    if ProductAttributeValue.objects.filter(attribute=attribute).exists():
        raise ValidationError(
            {"attribute": ["This attribute already has a preset value."]}
        )
    try:
        with transaction.atomic():
            value = ProductAttributeValue(**data)
            _full_clean(value)
            value.save()
            return value
    except IntegrityError as exc:
        raise ValidationError(
            {"attribute": ["This attribute already has a preset value."]}
        ) from exc


def update_attribute_value(
    value: ProductAttributeValue, data: dict
) -> ProductAttributeValue:
    data = dict(data)
    try:
        with transaction.atomic():
            _ensure_immutable_reference(value, data, "attribute")
            for field, field_value in data.items():
                setattr(value, field, field_value)
            _full_clean(value)
            value.save()
            return value
    except IntegrityError as exc:
        raise ValidationError(
            {"attribute": ["This attribute already has a preset value."]}
        ) from exc


def delete_attribute_value(value: ProductAttributeValue) -> None:
    with transaction.atomic():
        value.delete()


# --- Product options ---------------------------------------------------------


def create_option_group(data: dict) -> ProductOptionGroup:
    data = dict(data)
    with transaction.atomic():
        group = ProductOptionGroup(**data)
        _full_clean(group)
        group.save()
        return group


def update_option_group(
    group: ProductOptionGroup, data: dict
) -> ProductOptionGroup:
    data = dict(data)
    with transaction.atomic():
        _ensure_immutable_reference(group, data, "product")
        for field, value in data.items():
            setattr(group, field, value)
        _full_clean(group)
        group.save()
        return group


def delete_option_group(group: ProductOptionGroup) -> None:
    if ProductVariant.objects.filter(
        option_values__option__group=group
    ).exists():
        raise CatalogItemInUse()
    with transaction.atomic():
        group.delete()


def create_option(data: dict) -> ProductOption:
    data = dict(data)
    with transaction.atomic():
        option = ProductOption(**data)
        _full_clean(option)
        option.save()
        return option


def update_option(option: ProductOption, data: dict) -> ProductOption:
    data = dict(data)
    with transaction.atomic():
        _ensure_immutable_reference(option, data, "group")
        for field, value in data.items():
            setattr(option, field, value)
        _full_clean(option)
        option.save()
        return option


def delete_option(option: ProductOption) -> None:
    if ProductVariant.objects.filter(option_values__option=option).exists():
        raise CatalogItemInUse()
    with transaction.atomic():
        option.delete()


def _option_value_product_id(value: ProductOptionValue):
    return value.option.group.product_id


def _set_incompatible_values(
    value: ProductOptionValue, incompatible_values
) -> None:
    others = list(incompatible_values)
    seen_ids = set()
    product_id = _option_value_product_id(value)
    for other in others:
        if other.pk == value.pk:
            raise ValidationError(
                {
                    "incompatible_value_ids": [
                        "An option value cannot be incompatible with itself."
                    ]
                }
            )
        if other.pk in seen_ids:
            raise ValidationError(
                {
                    "incompatible_value_ids": [
                        "Duplicate incompatible option values are not allowed."
                    ]
                }
            )
        seen_ids.add(other.pk)
        if _option_value_product_id(other) != product_id:
            raise ValidationError(
                {
                    "incompatible_value_ids": [
                        "Incompatible option values must belong to the same product."
                    ]
                }
            )
        if other.option_id == value.option_id:
            raise ValidationError(
                {
                    "incompatible_value_ids": [
                        "Incompatible option values must belong to different options."
                    ]
                }
            )
    value.incompatible_values.set(others)


def create_option_value(data: dict) -> ProductOptionValue:
    data = dict(data)
    incompatible_values = data.pop("incompatible_values", None)
    with transaction.atomic():
        value = ProductOptionValue(**data)
        _full_clean(value)
        value.save()
        if incompatible_values:
            _set_incompatible_values(value, incompatible_values)
        return value


def update_option_value(
    value: ProductOptionValue, data: dict
) -> ProductOptionValue:
    data = dict(data)
    incompatible_provided = "incompatible_values" in data
    incompatible_values = data.pop("incompatible_values", None)
    with transaction.atomic():
        _ensure_immutable_reference(value, data, "option")
        for field, field_value in data.items():
            setattr(value, field, field_value)
        _full_clean(value)
        value.save()
        if incompatible_provided:
            _set_incompatible_values(value, incompatible_values or [])
        return value


def delete_option_value(value: ProductOptionValue) -> None:
    if value.variants.exists():
        raise CatalogItemInUse()
    with transaction.atomic():
        value.delete()


# --- Variants ----------------------------------------------------------------


def calculate_variant_fingerprint(product_id, option_values) -> str:
    """Canonical fingerprint of the selected option-value combination."""

    value_ids = sorted(str(value.pk) for value in option_values)
    payload = f"product:{product_id}|values:{','.join(value_ids)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_variant_option_values(product: Product, option_values) -> None:
    values = list(option_values)
    seen_value_ids = set()
    seen_option_ids = set()
    product_id = product.pk
    for value in values:
        if value.pk in seen_value_ids:
            raise ValidationError(
                {"option_value_ids": ["Duplicate option values are not allowed."]}
            )
        seen_value_ids.add(value.pk)
        if _option_value_product_id(value) != product_id:
            raise ValidationError(
                {
                    "option_value_ids": [
                        "All option values must belong to the variant's product."
                    ]
                }
            )
        if value.option_id in seen_option_ids:
            raise ValidationError(
                {
                    "option_value_ids": [
                        "A variant may select at most one value per option."
                    ]
                }
            )
        seen_option_ids.add(value.option_id)

    for value in values:
        if value.incompatible_values.filter(pk__in=seen_value_ids).exists():
            raise ValidationError(
                {
                    "option_value_ids": [
                        "Selected option values include incompatible choices."
                    ]
                }
            )


def _ensure_variant_combination_is_unique(
    product_id, fingerprint: str, exclude_pk=None
) -> None:
    queryset = ProductVariant.objects.filter(
        product_id=product_id, option_fingerprint=fingerprint
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise ValidationError(
            {
                "option_value_ids": [
                    "A variant with this option combination already exists."
                ]
            }
        )


def create_variant(data: dict) -> ProductVariant:
    data = dict(data)
    values = list(data.pop("option_values", []))
    product = data["product"]
    _validate_variant_option_values(product, values)
    fingerprint = calculate_variant_fingerprint(product.pk, values)
    try:
        with transaction.atomic():
            Product.objects.select_for_update().get(pk=product.pk)
            _ensure_variant_combination_is_unique(product.pk, fingerprint)
            variant = ProductVariant(**data, option_fingerprint=fingerprint)
            _full_clean(variant)
            variant.save()
            variant.option_values.set(values)
            return variant
    except IntegrityError as exc:
        raise ValidationError(
            {
                "option_value_ids": [
                    "A variant with this option combination already exists."
                ]
            }
        ) from exc


def update_variant(
    variant: ProductVariant, data: dict
) -> ProductVariant:
    data = dict(data)
    values_provided = "option_values" in data
    values = list(data.pop("option_values", []) or [])
    product_for_validation = data.get("product", variant.product)
    if values_provided:
        _validate_variant_option_values(product_for_validation, values)
    try:
        with transaction.atomic():
            _ensure_immutable_reference(variant, data, "product")
            Product.objects.select_for_update().get(pk=variant.product_id)
            if values_provided:
                fingerprint = calculate_variant_fingerprint(
                    variant.product_id, values
                )
                _ensure_variant_combination_is_unique(
                    variant.product_id, fingerprint, exclude_pk=variant.pk
                )
                variant.option_fingerprint = fingerprint
            for field, value in data.items():
                setattr(variant, field, value)
            _full_clean(variant)
            variant.save()
            if values_provided:
                variant.option_values.set(values)
            return variant
    except IntegrityError as exc:
        raise ValidationError(
            {
                "option_value_ids": [
                    "A variant with this option combination already exists."
                ]
            }
        ) from exc


def delete_variant(variant: ProductVariant) -> None:
    with transaction.atomic():
        variant.delete()


# --- Images and documents ----------------------------------------------------


def create_image(data: dict) -> ProductImage:
    data = dict(data)
    with transaction.atomic():
        image = ProductImage(**data)
        _full_clean(image)
        image.save()
        return image


def update_image(image: ProductImage, data: dict) -> ProductImage:
    data = dict(data)
    with transaction.atomic():
        _ensure_immutable_reference(image, data, "product")
        for field, value in data.items():
            setattr(image, field, value)
        _full_clean(image)
        image.save()
        return image


def delete_image(image: ProductImage) -> None:
    with transaction.atomic():
        image.delete()


def create_document(data: dict) -> ProductDocument:
    data = dict(data)
    with transaction.atomic():
        document = ProductDocument(**data)
        _full_clean(document)
        document.save()
        return document


def update_document(
    document: ProductDocument, data: dict
) -> ProductDocument:
    data = dict(data)
    with transaction.atomic():
        _ensure_immutable_reference(document, data, "product")
        for field, value in data.items():
            setattr(document, field, value)
        _full_clean(document)
        document.save()
        return document


def delete_document(document: ProductDocument) -> None:
    with transaction.atomic():
        document.delete()
