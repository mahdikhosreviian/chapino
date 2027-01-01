import uuid

from django.conf import settings
from django.db import models


class BaseModel(models.Model):
    """Shared UUID/timestamp base for domain models.

    Domain records use UUID primary keys internally. Human-readable reference
    codes (order number, invoice number, etc.) will be separate fields and will
    never replace the UUID in the API.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UserTrackedModel(BaseModel):
    """Abstract base for records that need actor attribution."""

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        editable=False,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        editable=False,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        abstract = True
