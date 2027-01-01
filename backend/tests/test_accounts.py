import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from apps.common.models import BaseModel, UserTrackedModel

pytestmark = pytest.mark.django_db

User = get_user_model()


def test_custom_user_uses_uuid_primary_key():
    user = User.objects.create_user(
        username="alice",
        email="alice@example.com",
        password="StrongPass123!",
    )

    assert isinstance(user.pk, uuid.UUID)
    assert user._meta.pk.name == "id"
    assert user._meta.get_field("id").primary_key is True
    assert user.phone_number is None
    assert user.date_joined is not None
    assert user.updated_at is not None


def test_phone_number_is_optional_and_unique_when_present():
    User.objects.create_user(username="user-1", password="x")
    User.objects.create_user(username="user-2", password="x")
    assert User.objects.filter(phone_number__isnull=True).count() == 2

    User.objects.create_user(
        username="user-3", phone_number="09120000001", password="x"
    )

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create_user(
                username="user-4", phone_number="09120000001", password="x"
            )


def test_blank_phone_number_is_normalised_to_null():
    user_1 = User.objects.create_user(
        username="blank-phone-1", phone_number="", password="x"
    )
    user_2 = User.objects.create_user(
        username="blank-phone-2", phone_number="   ", password="x"
    )

    assert user_1.phone_number is None
    assert user_2.phone_number is None
    assert User.objects.filter(phone_number__isnull=True).count() == 2


def test_shared_base_models_are_abstract():
    assert BaseModel._meta.abstract is True
    assert UserTrackedModel._meta.abstract is True


def test_base_model_fields_exist():
    field_names = {field.name for field in BaseModel._meta.fields}
    assert field_names == {"id", "created_at", "updated_at"}
