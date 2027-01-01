"""Seed curated quote-required products into the catalog.

Existing products matched by SKU are left untouched by default so operator
edits are never overwritten. Pass ``--refresh`` to restore seed-managed
metadata and child schemas for those products; admin-added extra child rows
are preserved rather than deleted.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.catalog import services
from apps.catalog.models import (
    Product,
    ProductAttribute,
    ProductAttributeValue,
    ProductCategory,
    ProductOption,
    ProductOptionGroup,
    ProductOptionValue,
    ProductProductionMethod,
    ProductVariant,
    ProductionMethod,
)
from apps.catalog.seed_products import PRODUCTS, QUOTE_REQUIRED
from apps.catalog.validators import validate_attribute_schema


class Command(BaseCommand):
    help = (
        "Create curated quote-required catalog products and their metadata "
        "idempotently. Existing seeded products are left untouched unless "
        "--refresh is supplied."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--refresh",
            action="store_true",
            help=(
                "Update existing products matched by seed SKU and restore their "
                "seed-defined methods, attributes, option hierarchy, and variants. "
                "Extra admin-added child records are preserved."
            ),
        )

    def handle(self, *args, **options):
        refresh = bool(options["refresh"])
        counts = {
            "created": 0,
            "updated": 0,
            "skipped": 0,
            "attributes": 0,
            "method_links": 0,
            "option_groups": 0,
            "options": 0,
            "option_values": 0,
            "variants": 0,
        }

        with transaction.atomic():
            categories = {
                category.code: category for category in ProductCategory.objects.all()
            }
            methods = {
                method.code: method for method in ProductionMethod.objects.all()
            }
            self._validate_definitions(PRODUCTS, categories, methods)

            for definition in PRODUCTS:
                product = Product.objects.filter(sku=definition["sku"]).first()
                if product is not None and not refresh:
                    counts["skipped"] += 1
                    continue
                try:
                    if product is None:
                        product = services.create_product(
                            self._product_data(definition, categories)
                        )
                        counts["created"] += 1
                    else:
                        product = services.update_product(
                            product, self._product_data(definition, categories)
                        )
                        counts["updated"] += 1
                    self._sync_children(product, definition, methods, counts)
                except (DRFValidationError, DjangoValidationError) as exc:
                    raise CommandError(
                        f"Failed to seed product {definition['sku']}: {exc}"
                    ) from exc

        self.stdout.write(
            self.style.SUCCESS(
                "Catalog products ready: "
                f"{counts['created']} created, {counts['updated']} updated, "
                f"{counts['skipped']} skipped; "
                f"{counts['attributes']} attributes, "
                f"{counts['method_links']} method links, "
                f"{counts['option_groups']} option groups, "
                f"{counts['options']} options, "
                f"{counts['option_values']} option values, "
                f"{counts['variants']} variants processed."
            )
        )

    def _validate_definitions(self, definitions, categories, methods):
        errors: list[str] = []
        product_skus: set[str] = set()
        product_slugs: set[str] = set()
        variant_skus: set[str] = set()

        for definition in definitions:
            sku = definition["sku"]
            if sku in product_skus:
                errors.append(f"Duplicate product SKU: {sku}")
            product_skus.add(sku)

            slug = definition["slug"]
            if slug in product_slugs:
                errors.append(f"Duplicate product slug: {slug}")
            product_slugs.add(slug)

            if definition.get("availability_status") != QUOTE_REQUIRED:
                errors.append(f"{sku}: seeded products must be quote_required.")
            if not definition.get("is_active") or not definition.get("is_published"):
                errors.append(f"{sku}: seeded products must be active and published.")

            category_code = definition["category_code"]
            if category_code not in categories:
                errors.append(f"{sku}: unknown category code {category_code!r}.")

            method_codes = definition["production_methods"]
            if not method_codes:
                errors.append(f"{sku}: at least one production method is required.")
            seen_methods: set[str] = set()
            for method_code in method_codes:
                if method_code in seen_methods:
                    errors.append(f"{sku}: duplicate production method {method_code!r}.")
                seen_methods.add(method_code)
                if method_code not in methods:
                    errors.append(
                        f"{sku}: unknown production method code {method_code!r}."
                    )

            attributes = definition["attributes"]
            if not attributes:
                errors.append(f"{sku}: at least one attribute is required.")
            seen_attributes: set[str] = set()
            for attribute in attributes:
                code = attribute["code"]
                if code in seen_attributes:
                    errors.append(f"{sku}: duplicate attribute code {code!r}.")
                seen_attributes.add(code)
                try:
                    validate_attribute_schema(
                        attribute["data_type"],
                        attribute["options"],
                        attribute["validation_rules"],
                    )
                except DjangoValidationError as exc:
                    errors.append(
                        f"{sku} attribute {code!r}: {'; '.join(exc.messages)}"
                    )

            group_codes: set[str] = set()
            option_codes: set[str] = set()
            valid_option_values: set[tuple[str, str]] = set()
            for group_def in definition["option_groups"]:
                group_code = group_def["code"]
                if group_code in group_codes:
                    errors.append(f"{sku}: duplicate option group code {group_code!r}.")
                group_codes.add(group_code)
                if not group_def["options"]:
                    errors.append(f"{sku}: option group {group_code!r} has no options.")
                for option_def in group_def["options"]:
                    option_code = option_def["code"]
                    if option_code in option_codes:
                        errors.append(
                            f"{sku}: option code {option_code!r} must be unique "
                            "within the product seed."
                        )
                    option_codes.add(option_code)
                    if not option_def["values"]:
                        errors.append(
                            f"{sku}: option {option_code!r} has no values."
                        )
                    value_codes: set[str] = set()
                    for value_def in option_def["values"]:
                        value_code = value_def["code"]
                        if value_code in value_codes:
                            errors.append(
                                f"{sku}: duplicate value code {value_code!r} "
                                f"for option {option_code!r}."
                            )
                        value_codes.add(value_code)
                        valid_option_values.add((option_code, value_code))

            for variant_def in definition["variants"]:
                variant_sku = variant_def["sku"]
                if variant_sku in variant_skus:
                    errors.append(f"Duplicate variant SKU: {variant_sku}")
                variant_skus.add(variant_sku)
                for option_code, value_code in variant_def[
                    "option_values"
                ].items():
                    if (option_code, value_code) not in valid_option_values:
                        errors.append(
                            f"{variant_sku}: unknown option/value reference "
                            f"{option_code!r}/{value_code!r}."
                        )

        overlap = sorted(product_skus & variant_skus)
        if overlap:
            errors.append(
                "Variant SKUs must not collide with product SKUs: "
                + ", ".join(overlap)
            )
        if errors:
            raise CommandError(
                "Invalid catalog product seed definitions:\n- "
                + "\n- ".join(errors)
            )

    def _product_data(self, definition, categories) -> dict:
        return {
            "category": categories[definition["category_code"]],
            "sku": definition["sku"],
            "name": definition["name"],
            "slug": definition["slug"],
            "short_description": definition["short_description"],
            "description": definition["description"],
            "availability_status": definition["availability_status"],
            "supplier_source": "",
            "supplier_lead_time_days": None,
            "is_active": True,
            "is_published": True,
        }

    def _sync_children(self, product, definition, methods, counts) -> None:
        for method_code in definition["production_methods"]:
            method = methods[method_code]
            link = ProductProductionMethod.objects.filter(
                product=product, production_method=method
            ).first()
            if link is None:
                services.create_product_production_method(
                    {
                        "product": product,
                        "production_method": method,
                        "is_available": True,
                    }
                )
            elif not link.is_available:
                services.update_product_production_method(
                    link, {"is_available": True}
                )
            counts["method_links"] += 1

        for sort_order, attribute_def in enumerate(
            definition["attributes"], start=1
        ):
            data = {
                "label": attribute_def["label"],
                "data_type": attribute_def["data_type"],
                "unit": attribute_def["unit"],
                "is_required": attribute_def["is_required"],
                "options": attribute_def["options"],
                "validation_rules": attribute_def["validation_rules"],
                "sort_order": sort_order,
                "is_active": True,
            }
            attribute = ProductAttribute.objects.filter(
                product=product, code=attribute_def["code"]
            ).first()
            if attribute is None:
                services.create_attribute(
                    {
                        "product": product,
                        "code": attribute_def["code"],
                        **data,
                    }
                )
            else:
                attribute = services.update_attribute(attribute, data)
                try:
                    preset = attribute.preset_value
                except ProductAttributeValue.DoesNotExist:
                    preset = None
                if preset is not None:
                    # Fail closed (and roll back) if restoring the seed schema
                    # would invalidate an operator-defined preset value.
                    preset.full_clean()
            counts["attributes"] += 1

        values_map = {}
        for group_order, group_def in enumerate(
            definition["option_groups"], start=1
        ):
            group_data = {
                "name": group_def["name"],
                "description": group_def.get("description", ""),
                "sort_order": group_order,
                "is_active": True,
            }
            group_obj = ProductOptionGroup.objects.filter(
                product=product, code=group_def["code"]
            ).first()
            if group_obj is None:
                group_obj = services.create_option_group(
                    {
                        "product": product,
                        "code": group_def["code"],
                        **group_data,
                    }
                )
            else:
                group_obj = services.update_option_group(group_obj, group_data)
            counts["option_groups"] += 1

            for option_order, option_def in enumerate(
                group_def["options"], start=1
            ):
                option_data = {
                    "name": option_def["name"],
                    "description": option_def.get("description", ""),
                    "sort_order": option_order,
                    "is_active": True,
                }
                option_obj = ProductOption.objects.filter(
                    group=group_obj, code=option_def["code"]
                ).first()
                if option_obj is None:
                    option_obj = services.create_option(
                        {
                            "group": group_obj,
                            "code": option_def["code"],
                            **option_data,
                        }
                    )
                else:
                    option_obj = services.update_option(option_obj, option_data)
                counts["options"] += 1

                for value_order, value_def in enumerate(
                    option_def["values"], start=1
                ):
                    value_data = {
                        "name": value_def["name"],
                        "description": value_def.get("description", ""),
                        "sort_order": value_order,
                        "is_active": True,
                    }
                    value_obj = ProductOptionValue.objects.filter(
                        option=option_obj, code=value_def["code"]
                    ).first()
                    if value_obj is None:
                        value_obj = services.create_option_value(
                            {
                                "option": option_obj,
                                "code": value_def["code"],
                                **value_data,
                            }
                        )
                    else:
                        value_obj = services.update_option_value(
                            value_obj, value_data
                        )
                    counts["option_values"] += 1
                    values_map[(option_def["code"], value_def["code"])] = (
                        value_obj
                    )

        for variant_def in definition["variants"]:
            try:
                option_values = [
                    values_map[(option_code, value_code)]
                    for option_code, value_code in variant_def[
                        "option_values"
                    ].items()
                ]
            except KeyError as exc:
                raise CommandError(
                    f"{variant_def['sku']}: unresolved option value {exc}."
                ) from exc
            variant_obj = ProductVariant.objects.filter(
                sku=variant_def["sku"]
            ).first()
            variant_data = {
                "name": variant_def.get("name", ""),
                "is_active": True,
            }
            if variant_obj is None:
                services.create_variant(
                    {
                        "product": product,
                        "sku": variant_def["sku"],
                        "option_values": option_values,
                        **variant_data,
                    }
                )
            else:
                if variant_obj.product_id != product.pk:
                    raise CommandError(
                        f"Variant SKU {variant_def['sku']} belongs to another product."
                    )
                services.update_variant(
                    variant_obj,
                    {
                        **variant_data,
                        "option_values": option_values,
                    },
                )
            counts["variants"] += 1
