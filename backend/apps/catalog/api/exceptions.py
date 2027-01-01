from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException


class CategoryInUse(APIException):
    status_code = 409
    default_code = "category_in_use"
    default_detail = _(
        "This category has child categories or products and cannot be deleted."
    )


class ProductionMethodInUse(APIException):
    status_code = 409
    default_code = "production_method_in_use"
    default_detail = _(
        "This production method is linked to products and cannot be deleted."
    )


class CatalogItemInUse(APIException):
    status_code = 409
    default_code = "catalog_item_in_use"
    default_detail = _(
        "This catalog item is referenced by variants and cannot be deleted."
    )
