import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.accounts.phone import normalize_phone_number

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("09121234567", "09121234567"),
        ("0912 123 4567", "09121234567"),
        ("+98 912 123 4567", "09121234567"),
        ("00989121234567", "09121234567"),
        ("989121234567", "09121234567"),
        ("+1 (415) 555-2671", "+14155552671"),
    ],
)
def test_phone_numbers_are_normalized(raw, expected):
    assert normalize_phone_number(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "abc", "12345", "+++912", "0912-123", "1" * 20],
)
def test_invalid_phone_numbers_are_rejected(raw):
    with pytest.raises(ValidationError):
        normalize_phone_number(raw)


def test_user_save_normalizes_phone_number():
    user = User.objects.create_user(
        username="phone-user", phone_number="+98 912 000 0001"
    )

    user.refresh_from_db()
    assert user.phone_number == "09120000001"


def test_user_blank_phone_is_stored_as_null():
    user = User.objects.create_user(username="blank-phone", phone_number="   ")

    user.refresh_from_db()
    assert user.phone_number is None


def test_equivalent_phone_formats_conflict_in_database():
    User.objects.create_user(username="phone-a", phone_number="09120000002")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create_user(
                username="phone-b", phone_number="+989120000002"
            )
