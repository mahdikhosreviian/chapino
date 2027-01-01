import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .phone import normalize_phone_number


class User(AbstractUser):
    """Custom user created before the first migration.

    Customers authenticate with a phone number and OTP; staff authenticate with
    username/password plus an OTP challenge. A customer password is optional in
    the MVP and is stored as an unusable password until a password feature is
    explicitly approved.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_number = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # HTML forms submit an empty string, while PostgreSQL unique indexes
        # allow multiple NULLs. Normalising both blank values and formatting
        # avoids duplicate accounts such as +98... and 0....
        if self.phone_number is not None:
            self.phone_number = (
                normalize_phone_number(self.phone_number)
                if self.phone_number.strip()
                else None
            )
        super().save(*args, **kwargs)


class VerificationPurpose(models.TextChoices):
    CUSTOMER_LOGIN = "customer_login", _("Customer login")
    STAFF_LOGIN = "staff_login", _("Staff login")


class VerificationChallenge(BaseModel):
    """Short-lived, hashed OTP challenge.

    The plaintext code exists only in the provider message and in memory. It is
    never stored, logged, or returned by the API.
    """

    phone_number = models.CharField(max_length=20, db_index=True)
    purpose = models.CharField(
        max_length=32,
        choices=VerificationPurpose.choices,
        db_index=True,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verification_challenges",
    )
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    sent_at = models.DateTimeField(null=True, blank=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    request_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["phone_number", "purpose", "created_at"],
                name="verification_phone_purpose_idx",
            ),
            models.Index(
                fields=["request_ip", "created_at"],
                name="verification_ip_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.purpose} challenge for {self.phone_number}"

    @property
    def is_expired(self) -> bool:
        return self.expires_at <= timezone.now()

    @property
    def is_active(self) -> bool:
        return (
            self.consumed_at is None
            and self.invalidated_at is None
            and not self.is_expired
        )


class EmployeeProfile(BaseModel):
    """Optional staff metadata; authorisation comes from Django permissions."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="employee_profile",
    )
    employee_code = models.CharField(
        max_length=32, unique=True, null=True, blank=True
    )
    position = models.CharField(max_length=100, blank=True)
    department = models.CharField(max_length=100, blank=True)

    def save(self, *args, **kwargs):
        if self.employee_code is not None:
            self.employee_code = self.employee_code.strip() or None
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.user.get_username()
