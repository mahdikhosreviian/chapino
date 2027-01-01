import uuid

from django.contrib.auth.models import Group, Permission

from apps.catalog.models import (
    Product,
    ProductCategory,
    ProductOption,
    ProductOptionGroup,
    ProductOptionValue,
    ProductionMethod,
)
from tests.utils import create_staff


def unique_suffix() -> str:
    return uuid.uuid4().hex[:10]


def make_category(code: str | None = None, **overrides) -> ProductCategory:
    code = code or f"test-cat-{unique_suffix()}"
    defaults = {
        "name": overrides.pop("name", f"Category {code}"),
        "description": "",
        "is_active": True,
        "sort_order": 0,
    }
    defaults.update(overrides)
    return ProductCategory.objects.create(code=code, **defaults)


def make_method(code: str | None = None, **overrides) -> ProductionMethod:
    code = code or f"test-method-{unique_suffix()}"
    defaults = {
        "name": overrides.pop("name", f"Method {code}"),
        "description": "",
        "is_active": True,
        "sort_order": 0,
    }
    defaults.update(overrides)
    return ProductionMethod.objects.create(code=code, **defaults)


def make_product(
    category: ProductCategory | None = None,
    *,
    sku: str | None = None,
    slug: str | None = None,
    **overrides,
) -> Product:
    category = category or make_category()
    sku = sku or f"TEST-SKU-{unique_suffix()}"
    slug = slug or f"test-product-{unique_suffix()}"
    defaults = {
        "name": overrides.pop("name", f"Product {sku}"),
        "short_description": "",
        "description": "",
        "availability_status": Product.AvailabilityStatus.AVAILABLE,
        "is_active": True,
        "is_published": False,
    }
    defaults.update(overrides)
    return Product.objects.create(
        category=category, sku=sku, slug=slug, **defaults
    )


def make_option_value(
    product: Product,
    *,
    group_code: str = "material",
    group_name: str = "Material",
    option_code: str = "paper",
    option_name: str = "Paper",
    value_code: str = "glossy",
    value_name: str = "Glossy",
    **overrides,
) -> ProductOptionValue:
    group, _ = ProductOptionGroup.objects.get_or_create(
        product=product,
        code=group_code,
        defaults={"name": group_name},
    )
    option, _ = ProductOption.objects.get_or_create(
        group=group,
        code=option_code,
        defaults={"name": option_name},
    )
    defaults = {
        "name": overrides.pop("name", value_name),
        "description": "",
        "is_active": True,
        "sort_order": 0,
    }
    defaults.update(overrides)
    return ProductOptionValue.objects.create(
        option=option, code=value_code, **defaults
    )


def _catalog_permissions():
    return Permission.objects.filter(content_type__app_label="catalog")


def full_catalog_staff(username: str | None = None):
    staff = create_staff(
        username=username or f"catalog-manager-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
    )
    group = Group.objects.create(name=f"catalog-all-{unique_suffix()}")
    group.permissions.set(_catalog_permissions())
    staff.groups.add(group)
    return staff


def staff_with_catalog_perms(*codenames: str, username: str | None = None):
    staff = create_staff(
        username=username or f"catalog-staff-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
    )
    group = Group.objects.create(name=f"catalog-{unique_suffix()}")
    group.permissions.set(
        Permission.objects.filter(
            content_type__app_label="catalog",
            codename__in=codenames,
        )
    )
    staff.groups.add(group)
    return staff
