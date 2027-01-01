"""Transactional CRM, organization and credit services."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from decimal import InvalidOperation as DecimalInvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone as django_timezone

from apps.audit.errors import InvalidAuditPayload
from apps.audit.services import record_audit, sanitize_payload
from apps.common.domain import (
    BIGINT_MAX,
    clean_request_id,
    clean_text,
    require_active_actor,
)
from apps.customers import constants
from apps.customers.errors import (
    CreditUnavailable,
    CustomerConflict,
    CustomerIntegrityError,
    CustomerNotFound,
    CustomerPermissionDenied,
    InvalidCustomerInput,
)
from apps.customers.models import (
    Customer,
    CustomerActivity,
    CustomerContact,
    CustomerCreditAccount,
    CustomerDiscount,
    CustomerGroup,
    CustomerNote,
    CustomerTag,
    Organization,
    OrganizationMember,
    OrganizationRole,
)


def _require_staff_perm(actor, permission: str):
    require_active_actor(actor, CustomerPermissionDenied)
    if not getattr(actor, "is_staff", False) or not actor.has_perm(permission):
        raise CustomerPermissionDenied(
            "You do not have permission for this customer operation."
        )
    return actor


def _require_actor(actor):
    return require_active_actor(actor, CustomerPermissionDenied)


def _get_customer(customer_id, *, lock: bool = False) -> Customer:
    queryset = (
        Customer.objects.select_for_update()
        if lock
        else Customer.objects.select_related("user", "group")
    )
    try:
        return queryset.get(pk=customer_id)
    except (
        Customer.DoesNotExist,
        DjangoValidationError,
        ValueError,
        TypeError,
    ) as exc:
        raise CustomerNotFound() from exc


def _get_organization(organization_id, *, lock: bool = False) -> Organization:
    queryset = Organization.objects.all()
    if lock:
        queryset = queryset.select_for_update()
    try:
        return queryset.get(pk=organization_id)
    except (
        Organization.DoesNotExist,
        DjangoValidationError,
        ValueError,
        TypeError,
    ) as exc:
        raise CustomerNotFound("The requested organization does not exist.") from exc


def _get_role(role_id_or_code) -> OrganizationRole:
    try:
        if isinstance(role_id_or_code, OrganizationRole):
            return role_id_or_code
        return OrganizationRole.objects.get(pk=role_id_or_code)
    except (
        OrganizationRole.DoesNotExist,
        DjangoValidationError,
        ValueError,
        TypeError,
    ) as exc:
        raise InvalidCustomerInput("Role is invalid.", field="role") from exc


def _safe_metadata(value) -> dict:
    try:
        sanitized = sanitize_payload({} if value is None else value)
    except InvalidAuditPayload as exc:
        raise InvalidCustomerInput(
            "Activity metadata is invalid.", field="metadata"
        ) from exc
    if not isinstance(sanitized, dict):
        raise InvalidCustomerInput("Activity metadata must be an object.", field="metadata")
    return sanitized


def record_customer_activity(
    *,
    customer,
    activity_type: str,
    summary: str,
    actor=None,
    system_actor: str = "",
    description: str = "",
    metadata=None,
    request_id: str = "",
) -> CustomerActivity:
    activity_type = clean_text(
        activity_type,
        "activity_type",
        max_length=64,
        error_cls=InvalidCustomerInput,
    )
    summary = clean_text(
        summary,
        "summary",
        max_length=255,
        error_cls=InvalidCustomerInput,
    )
    description = clean_text(
        description or "",
        "description",
        max_length=4000,
        required=False,
        error_cls=InvalidCustomerInput,
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    actor = actor if getattr(actor, "pk", None) else None
    if actor is None and not system_actor.strip():
        system_actor = "system"
    return CustomerActivity.objects.create(
        customer=customer,
        activity_type=activity_type,
        summary=summary,
        description=description,
        actor=actor,
        system_actor=system_actor[:100],
        metadata=_safe_metadata(metadata),
        request_id=request_id,
    )


def _clean_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidCustomerInput(f"{field} must be a boolean.", field=field)
    return value


def _clean_optional_text(value, field: str, max_length: int) -> str:
    return clean_text(
        value or "",
        field,
        max_length=max_length,
        required=False,
        error_cls=InvalidCustomerInput,
    )


def _clean_email(value, field: str = "email") -> str:
    text = _clean_optional_text(value or "", field, 254)
    if text:
        try:
            validate_email(text)
        except DjangoValidationError as exc:
            raise InvalidCustomerInput("email is invalid.", field=field) from exc
    return text


def _require_contact_actor(actor, customer: Customer, permission: str):
    """Allow staff with the explicit permission or the owning customer."""

    actor = _require_actor(actor)
    if getattr(actor, "is_staff", False) and actor.has_perm(permission):
        return actor
    profile = getattr(actor, "customer_profile", None)
    if profile is not None and profile.pk == customer.pk:
        return actor
    raise CustomerPermissionDenied(
        "You do not have permission for this customer operation."
    )


def _customer_snapshot(customer: Customer) -> dict:
    return {
        "customer_type": customer.customer_type,
        "company_name": customer.company_name,
        "national_id": customer.national_id,
        "economic_code": customer.economic_code,
        "group_id": str(customer.group_id) if customer.group_id else None,
        "group_code": customer.group.code if customer.group_id else None,
    }


def _discount_snapshot(discount: CustomerDiscount) -> dict:
    return {
        "customer_id": str(discount.customer_id),
        "code": discount.code,
        "name": discount.name,
        "description": discount.description,
        "discount_type": discount.discount_type,
        "percentage": discount.percentage,
        "amount_toman": discount.amount_toman,
        "valid_from": discount.valid_from.isoformat() if discount.valid_from else None,
        "valid_until": discount.valid_until.isoformat() if discount.valid_until else None,
        "is_active": discount.is_active,
    }


def _org_snapshot(org: Organization) -> dict:
    return {
        "name": org.name,
        "legal_name": org.legal_name,
        "national_id": org.national_id,
        "economic_code": org.economic_code,
        "phone": org.phone,
        "email": org.email,
        "address": org.address,
        "notes": org.notes,
        "is_active": org.is_active,
    }


def _member_snapshot(member: OrganizationMember) -> dict:
    return {
        "organization_id": str(member.organization_id),
        "customer_id": str(member.customer_id),
        "role_id": str(member.role_id),
        "role_code": member.role.code,
        "is_active": member.is_active,
        "deactivated_at": (
            member.deactivated_at.isoformat() if member.deactivated_at else None
        ),
    }


# --- Contacts ----------------------------------------------------------------


def create_contact(*, actor, customer_id, data: dict, request_id: str = ""):
    actor = _require_actor(actor)
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    full_name = clean_text(
        data.get("full_name"),
        "full_name",
        max_length=constants.MAX_CONTACT_NAME_LENGTH,
        error_cls=InvalidCustomerInput,
    )
    role_title = _clean_optional_text(
        data.get("role_title", ""), "role_title", constants.MAX_CONTACT_ROLE_LENGTH
    )
    phone = _clean_optional_text(
        data.get("phone", ""), "phone", constants.MAX_CONTACT_PHONE_LENGTH
    )
    email = _clean_email(data.get("email", ""))
    notes = _clean_optional_text(
        data.get("notes", ""), "notes", constants.MAX_CONTACT_NOTES_LENGTH
    )
    is_primary = _clean_bool(data.get("is_primary", False), "is_primary")
    is_active = _clean_bool(data.get("is_active", True), "is_active")
    if not is_active and is_primary:
        raise InvalidCustomerInput(
            "An inactive contact cannot be primary.", field="is_primary"
        )
    with transaction.atomic():
        customer = _get_customer(customer_id, lock=True)
        _require_contact_actor(actor, customer, constants.CUSTOMER_PERMISSIONS["add_contact"])
        if is_primary:
            CustomerContact.objects.filter(
                customer=customer, is_primary=True, is_active=True
            ).update(is_primary=False)
        contact = CustomerContact.objects.create(
            customer=customer,
            full_name=full_name,
            role_title=role_title,
            phone=phone,
            email=email,
            notes=notes,
            is_primary=is_primary,
            is_active=is_active,
        )
        after = {
            "contact_id": str(contact.id),
            "full_name": contact.full_name,
            "is_primary": contact.is_primary,
            "is_active": contact.is_active,
        }
        record_audit(
            action=constants.ACTION_CONTACT_CREATE,
            entity_type="CustomerContact",
            entity_id=str(contact.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=after,
        )
        record_customer_activity(
            customer=customer,
            activity_type="contact_created",
            summary="Customer contact created.",
            actor=actor,
            metadata=after,
            request_id=request_id,
        )
        return contact


def update_contact(*, actor, customer_id, contact_id, data: dict, request_id: str = ""):
    actor = _require_actor(actor)
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        customer = _get_customer(customer_id, lock=True)
        _require_contact_actor(
            actor, customer, constants.CUSTOMER_PERMISSIONS["change_contact"]
        )
        try:
            contact = CustomerContact.objects.select_for_update().get(
                pk=contact_id, customer=customer
            )
        except (
            CustomerContact.DoesNotExist,
            DjangoValidationError,
            ValueError,
            TypeError,
        ) as exc:
            raise CustomerNotFound("The requested contact does not exist.") from exc
        before = {
            "contact_id": str(contact.id),
            "full_name": contact.full_name,
            "role_title": contact.role_title,
            "phone": contact.phone,
            "email": contact.email,
            "notes": contact.notes,
            "is_primary": contact.is_primary,
            "is_active": contact.is_active,
        }
        if "full_name" in data:
            contact.full_name = clean_text(
                data["full_name"],
                "full_name",
                max_length=constants.MAX_CONTACT_NAME_LENGTH,
                error_cls=InvalidCustomerInput,
            )
        if "role_title" in data:
            contact.role_title = _clean_optional_text(
                data["role_title"],
                "role_title",
                constants.MAX_CONTACT_ROLE_LENGTH,
            )
        if "phone" in data:
            contact.phone = _clean_optional_text(
                data["phone"], "phone", constants.MAX_CONTACT_PHONE_LENGTH
            )
        if "email" in data:
            contact.email = _clean_email(data["email"])
        if "notes" in data:
            contact.notes = _clean_optional_text(
                data["notes"], "notes", constants.MAX_CONTACT_NOTES_LENGTH
            )
        if "is_active" in data:
            contact.is_active = _clean_bool(data["is_active"], "is_active")
        if "is_primary" in data:
            contact.is_primary = _clean_bool(data["is_primary"], "is_primary")
        if not contact.is_active:
            if "is_primary" in data and data["is_primary"]:
                raise InvalidCustomerInput(
                    "An inactive contact cannot be primary.", field="is_primary"
                )
            contact.is_primary = False
        if contact.is_primary:
            CustomerContact.objects.filter(
                customer=customer, is_primary=True, is_active=True
            ).exclude(pk=contact.pk).update(is_primary=False)
        contact.save()
        after = {**before,
            "full_name": contact.full_name,
            "role_title": contact.role_title,
            "phone": contact.phone,
            "email": contact.email,
            "notes": contact.notes,
            "is_primary": contact.is_primary,
            "is_active": contact.is_active,
        }
        if before != after:
            record_audit(
                action=constants.ACTION_CONTACT_UPDATE,
                entity_type="CustomerContact",
                entity_id=str(contact.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
            record_customer_activity(
                customer=customer,
                activity_type="contact_updated",
                summary="Customer contact updated.",
                actor=actor,
                metadata={"contact_id": str(contact.id)},
                request_id=request_id,
            )
        return contact


def delete_contact(*, actor, customer_id, contact_id, request_id: str = ""):
    actor = _require_actor(actor)
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        customer = _get_customer(customer_id, lock=True)
        _require_contact_actor(
            actor, customer, constants.CUSTOMER_PERMISSIONS["delete_contact"]
        )
        try:
            contact = CustomerContact.objects.select_for_update().get(
                pk=contact_id, customer=customer
            )
        except (
            CustomerContact.DoesNotExist,
            DjangoValidationError,
            ValueError,
            TypeError,
        ) as exc:
            raise CustomerNotFound("The requested contact does not exist.") from exc
        before = {
            "contact_id": str(contact.id),
            "full_name": contact.full_name,
            "is_primary": contact.is_primary,
        }
        contact.delete()
        record_audit(
            action=constants.ACTION_CONTACT_DELETE,
            entity_type="CustomerContact",
            entity_id=before["contact_id"],
            actor=actor,
            request_id=request_id,
            before=before,
            after={},
        )
        record_customer_activity(
            customer=customer,
            activity_type="contact_deleted",
            summary="Customer contact deleted.",
            actor=actor,
            metadata={"contact_id": before["contact_id"]},
            request_id=request_id,
        )


# --- Tags --------------------------------------------------------------------


def normalize_tag_label(raw) -> str:
    value = clean_text(
        raw,
        "label",
        max_length=constants.MAX_TAG_LENGTH,
        error_cls=InvalidCustomerInput,
    )
    return " ".join(value.split()).lower()


def add_tag(*, actor, customer_id, label, request_id: str = ""):
    actor = _require_staff_perm(actor, constants.CUSTOMER_PERMISSIONS["add_tag"])
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    label = normalize_tag_label(label)
    with transaction.atomic():
        customer = _get_customer(customer_id)
        if CustomerTag.objects.filter(customer=customer, label=label).exists():
            raise CustomerConflict("This tag already exists for the customer.")
        tag = CustomerTag.objects.create(
            customer=customer, label=label, created_by=actor
        )
        record_audit(
            action=constants.ACTION_TAG_CREATE,
            entity_type="CustomerTag",
            entity_id=str(tag.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={"customer_id": str(customer.id), "label": label},
        )
        record_customer_activity(
            customer=customer,
            activity_type="tag_added",
            summary="Customer tag added.",
            actor=actor,
            metadata={"label": label},
            request_id=request_id,
        )
        return tag


def delete_tag(*, actor, customer_id, tag_id, request_id: str = ""):
    actor = _require_staff_perm(actor, constants.CUSTOMER_PERMISSIONS["delete_tag"])
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        customer = _get_customer(customer_id, lock=True)
        try:
            tag = CustomerTag.objects.select_for_update().get(
                pk=tag_id, customer=customer
            )
        except (
            CustomerTag.DoesNotExist,
            DjangoValidationError,
            ValueError,
            TypeError,
        ) as exc:
            raise CustomerNotFound("The requested tag does not exist.") from exc
        before = {"label": tag.label, "tag_id": str(tag.id)}
        tag.delete()
        record_audit(
            action=constants.ACTION_TAG_DELETE,
            entity_type="CustomerTag",
            entity_id=before["tag_id"],
            actor=actor,
            request_id=request_id,
            before=before,
            after={},
        )
        record_customer_activity(
            customer=customer,
            activity_type="tag_removed",
            summary="Customer tag removed.",
            actor=actor,
            metadata={"label": before["label"]},
            request_id=request_id,
        )


# --- Notes -------------------------------------------------------------------


def create_note(*, actor, customer_id, body, request_id: str = ""):
    actor = _require_staff_perm(actor, constants.CUSTOMER_PERMISSIONS["add_note"])
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    body = clean_text(
        body,
        "body",
        max_length=constants.MAX_NOTE_LENGTH,
        error_cls=InvalidCustomerInput,
    )
    with transaction.atomic():
        customer = _get_customer(customer_id)
        note = CustomerNote.objects.create(
            customer=customer, author=actor, body=body, request_id=request_id
        )
        record_audit(
            action=constants.ACTION_NOTE_CREATE,
            entity_type="CustomerNote",
            entity_id=str(note.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={"customer_id": str(customer.id), "body_length": len(body)},
        )
        record_customer_activity(
            customer=customer,
            activity_type="note_created",
            summary="Internal customer note created.",
            actor=actor,
            metadata={"note_id": str(note.id)},
            request_id=request_id,
        )
        return note


def update_note(*, actor, customer_id, note_id, body, request_id: str = ""):
    actor = _require_staff_perm(actor, constants.CUSTOMER_PERMISSIONS["change_note"])
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    body = clean_text(
        body,
        "body",
        max_length=constants.MAX_NOTE_LENGTH,
        error_cls=InvalidCustomerInput,
    )
    with transaction.atomic():
        customer = _get_customer(customer_id)
        try:
            note = CustomerNote.objects.select_for_update().get(
                pk=note_id, customer=customer
            )
        except (
            CustomerNote.DoesNotExist,
            DjangoValidationError,
            ValueError,
            TypeError,
        ) as exc:
            raise CustomerNotFound("The requested note does not exist.") from exc
        record_audit(
            action=constants.ACTION_NOTE_UPDATE,
            entity_type="CustomerNote",
            entity_id=str(note.id),
            actor=actor,
            request_id=request_id,
            before={"body_length": len(note.body)},
            after={"body_length": len(body)},
        )
        note.body = body
        note.request_id = request_id
        note.save(update_fields=["body", "request_id", "updated_at"])
        record_customer_activity(
            customer=customer,
            activity_type="note_updated",
            summary="Internal customer note updated.",
            actor=actor,
            metadata={"note_id": str(note.id)},
            request_id=request_id,
        )
        return note


# --- Discounts ---------------------------------------------------------------


def _clean_discount_values(data: dict, *, instance=None) -> dict:
    discount_type = data.get(
        "discount_type",
        instance.discount_type if instance else None,
    )
    if discount_type not in {"percentage", "fixed_amount"}:
        raise InvalidCustomerInput(
            "discount_type must be percentage or fixed_amount.",
            field="discount_type",
        )
    percentage = data.get("percentage", instance.percentage if instance else None)
    amount_toman = data.get(
        "amount_toman", instance.amount_toman if instance else None
    )
    if discount_type == "percentage":
        if percentage is None or isinstance(percentage, (bool, float)):
            raise InvalidCustomerInput(
                "percentage must be a decimal value.", field="percentage"
            )
        try:
            percentage = Decimal(str(percentage))
        except (DecimalInvalidOperation, ValueError) as exc:
            raise InvalidCustomerInput(
                "percentage must be a decimal value.", field="percentage"
            ) from exc
        if not percentage.is_finite() or percentage <= 0 or percentage > 100:
            raise InvalidCustomerInput(
                "percentage must be greater than 0 and at most 100.",
                field="percentage",
            )
        try:
            quantized = percentage.quantize(Decimal("0.0001"))
        except DecimalInvalidOperation as exc:
            raise InvalidCustomerInput(
                "percentage supports at most 4 decimal places.",
                field="percentage",
            ) from exc
        if quantized != percentage:
            raise InvalidCustomerInput(
                "percentage supports at most 4 decimal places.",
                field="percentage",
            )
        amount_toman = None
    else:
        if isinstance(amount_toman, bool) or isinstance(amount_toman, float):
            raise InvalidCustomerInput(
                "amount_toman must be an integer.", field="amount_toman"
            )
        if amount_toman is None or amount_toman == "":
            raise InvalidCustomerInput(
                "amount_toman is required.", field="amount_toman"
            )
        try:
            amount_toman = int(amount_toman)
        except (TypeError, ValueError) as exc:
            raise InvalidCustomerInput(
                "amount_toman must be an integer.", field="amount_toman"
            ) from exc
        if amount_toman <= 0 or amount_toman > BIGINT_MAX:
            raise InvalidCustomerInput(
                "amount_toman must be a positive integer Toman amount.",
                field="amount_toman",
            )
        percentage = None

    valid_from = data.get("valid_from", instance.valid_from if instance else None)
    valid_until = data.get("valid_until", instance.valid_until if instance else None)
    if valid_from is None or valid_until is None:
        raise InvalidCustomerInput("Validity datetimes are required.")
    if not isinstance(valid_from, datetime) or not isinstance(
        valid_until, datetime
    ):
        raise InvalidCustomerInput(
            "Validity datetimes must be datetime values.", field="valid_from"
        )
    if django_timezone.is_naive(valid_from):
        raise InvalidCustomerInput(
            "Validity datetimes must include a timezone offset.",
            field="valid_from",
        )
    if django_timezone.is_naive(valid_until):
        raise InvalidCustomerInput(
            "Validity datetimes must include a timezone offset.",
            field="valid_until",
        )
    if valid_until <= valid_from:
        raise InvalidCustomerInput(
            "valid_until must be after valid_from.", field="valid_until"
        )
    return {
        "code": clean_text(
            data.get("code", instance.code if instance else None),
            "code",
            max_length=constants.MAX_DISCOUNT_CODE_LENGTH,
            error_cls=InvalidCustomerInput,
        ),
        "name": clean_text(
            data.get("name", instance.name if instance else None),
            "name",
            max_length=constants.MAX_DISCOUNT_NAME_LENGTH,
            error_cls=InvalidCustomerInput,
        ),
        "description": _clean_optional_text(
            data.get("description", instance.description if instance else ""),
            "description",
            constants.MAX_DISCOUNT_DESCRIPTION_LENGTH,
        ),
        "discount_type": discount_type,
        "percentage": percentage,
        "amount_toman": amount_toman,
        "valid_from": valid_from,
        "valid_until": valid_until,
        "is_active": _clean_bool(
            data.get("is_active", instance.is_active if instance else True),
            "is_active",
        ),
    }


def _validate_discount_code(code: str):
    import re

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", code):
        raise InvalidCustomerInput(
            "code must be 1-64 letters, digits, '.', '_' or '-'.",
            field="code",
        )


def create_discount(*, actor, customer_id, data: dict, request_id: str = ""):
    actor = _require_staff_perm(actor, constants.CUSTOMER_PERMISSIONS["add_discount"])
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    values = _clean_discount_values(data)
    _validate_discount_code(values["code"])
    with transaction.atomic():
        customer = _get_customer(customer_id)
        if CustomerDiscount.objects.filter(
            customer=customer, code=values["code"]
        ).exists():
            raise CustomerConflict("This discount code already exists for the customer.")
        discount = CustomerDiscount.objects.create(
            customer=customer,
            created_by=actor,
            updated_by=actor,
            request_id=request_id,
            **values,
        )
        after = _discount_snapshot(discount)
        record_audit(
            action=constants.ACTION_DISCOUNT_CREATE,
            entity_type="CustomerDiscount",
            entity_id=str(discount.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=after,
        )
        record_customer_activity(
            customer=customer,
            activity_type="discount_created",
            summary="Customer discount created.",
            actor=actor,
            metadata={"discount_id": str(discount.id), "code": discount.code},
            request_id=request_id,
        )
        return discount


def update_discount(
    *, actor, customer_id, discount_id, data: dict, request_id: str = ""
):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["change_discount"]
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        customer = _get_customer(customer_id)
        try:
            discount = CustomerDiscount.objects.select_for_update().get(
                pk=discount_id, customer=customer
            )
        except (
            CustomerDiscount.DoesNotExist,
            DjangoValidationError,
            ValueError,
            TypeError,
        ) as exc:
            raise CustomerNotFound("The requested discount does not exist.") from exc
        before = _discount_snapshot(discount)
        values = _clean_discount_values(data, instance=discount)
        _validate_discount_code(values["code"])
        if (
            values["code"] != discount.code
            and CustomerDiscount.objects.filter(
                customer=customer, code=values["code"]
            )
            .exclude(pk=discount.pk)
            .exists()
        ):
            raise CustomerConflict("This discount code already exists for the customer.")
        for field, value in values.items():
            setattr(discount, field, value)
        discount.updated_by = actor
        discount.request_id = request_id
        discount.save()
        after = _discount_snapshot(discount)
        if before != after:
            record_audit(
                action=constants.ACTION_DISCOUNT_UPDATE,
                entity_type="CustomerDiscount",
                entity_id=str(discount.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
            record_customer_activity(
                customer=customer,
                activity_type="discount_updated",
                summary="Customer discount updated.",
                actor=actor,
                metadata={"discount_id": str(discount.id), "code": discount.code},
                request_id=request_id,
            )
        return discount


# --- Staff customer profile update ------------------------------------------


def update_customer_profile(
    *, actor, customer_id, data: dict, request_id: str = ""
):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["change_customer"]
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        customer = _get_customer(customer_id, lock=True)
        before = _customer_snapshot(customer)
        if "customer_type" in data:
            value = data["customer_type"]
            if value not in {c.value for c in Customer.Type}:
                raise InvalidCustomerInput(
                    "customer_type is invalid.", field="customer_type"
                )
            customer.customer_type = value
        if "company_name" in data:
            customer.company_name = clean_text(
                data["company_name"] or "",
                "company_name",
                max_length=255,
                required=False,
                error_cls=InvalidCustomerInput,
            )
        if "national_id" in data:
            customer.national_id = clean_text(
                data["national_id"] or "",
                "national_id",
                max_length=20,
                required=False,
                error_cls=InvalidCustomerInput,
            )
        if "economic_code" in data:
            customer.economic_code = clean_text(
                data["economic_code"] or "",
                "economic_code",
                max_length=20,
                required=False,
                error_cls=InvalidCustomerInput,
            )
        if "group" in data:
            group = data["group"]
            if group is None:
                customer.group = None
            else:
                group_id = getattr(group, "pk", group)
                try:
                    customer.group = CustomerGroup.objects.get(pk=group_id)
                except (
                    CustomerGroup.DoesNotExist,
                    DjangoValidationError,
                    ValueError,
                    TypeError,
                ) as exc:
                    raise InvalidCustomerInput(
                        "Customer group is invalid.", field="group"
                    ) from exc
        if (
            customer.customer_type == Customer.Type.LEGAL
            and not customer.company_name.strip()
        ):
            raise InvalidCustomerInput(
                "Company name is required for legal customers.",
                field="company_name",
            )
        customer.save()
        after = _customer_snapshot(customer)
        if before != after:
            record_audit(
                action=constants.ACTION_CUSTOMER_UPDATE,
                entity_type="Customer",
                entity_id=str(customer.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
            record_customer_activity(
                customer=customer,
                activity_type="profile_updated",
                summary="Customer profile/group updated.",
                actor=actor,
                metadata=after,
                request_id=request_id,
            )
        return customer


# --- Organizations ----------------------------------------------------------


def _clean_org_values(data: dict, *, instance=None) -> dict:
    values = {}
    if instance is None or "name" in data:
        values["name"] = clean_text(
            data.get("name", instance.name if instance else None),
            "name",
            max_length=constants.MAX_ORG_NAME_LENGTH,
            error_cls=InvalidCustomerInput,
        )
    optional = {
        "legal_name": constants.MAX_ORG_LEGAL_NAME_LENGTH,
        "national_id": constants.MAX_ORG_IDENTIFIER_LENGTH,
        "economic_code": constants.MAX_ORG_IDENTIFIER_LENGTH,
        "phone": constants.MAX_ORG_PHONE_LENGTH,
        "email": constants.MAX_ORG_EMAIL_LENGTH,
        "address": constants.MAX_ORG_ADDRESS_LENGTH,
        "notes": constants.MAX_ORG_NOTES_LENGTH,
    }
    for field, max_length in optional.items():
        if field in data:
            values[field] = _clean_optional_text(data[field] or "", field, max_length)
        elif instance is None:
            values[field] = ""
    if "is_active" in data:
        values["is_active"] = _clean_bool(data["is_active"], "is_active")
    elif instance is None:
        values["is_active"] = True
    return values


def create_organization(*, actor, data: dict, request_id: str = ""):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["add_organization"]
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    values = _clean_org_values(data)
    with transaction.atomic():
        org = Organization.objects.create(
            created_by=actor, updated_by=actor, **values
        )
        record_audit(
            action=constants.ACTION_ORG_CREATE,
            entity_type="Organization",
            entity_id=str(org.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=_org_snapshot(org),
        )
        return org


def update_organization(
    *, actor, organization_id, data: dict, request_id: str = ""
):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["change_organization"]
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        org = _get_organization(organization_id, lock=True)
        before = _org_snapshot(org)
        values = _clean_org_values(data, instance=org)
        for field, value in values.items():
            setattr(org, field, value)
        org.updated_by = actor
        org.save()
        after = _org_snapshot(org)
        if before != after:
            record_audit(
                action=constants.ACTION_ORG_UPDATE,
                entity_type="Organization",
                entity_id=str(org.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
        return org


def add_organization_member(
    *, actor, organization_id, data: dict, request_id: str = ""
):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["add_member"]
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    role = _get_role(data.get("role") or data.get("role_id"))
    if not role.is_active:
        raise InvalidCustomerInput("Role is inactive.", field="role")
    is_active = _clean_bool(data.get("is_active", True), "is_active")
    with transaction.atomic():
        org = _get_organization(organization_id, lock=True)
        try:
            customer = _get_customer(data.get("customer") or data.get("customer_id"))
        except CustomerNotFound as exc:
            raise InvalidCustomerInput(
                "Customer is invalid.", field="customer"
            ) from exc
        if OrganizationMember.objects.filter(
            organization=org, customer=customer
        ).exists():
            raise CustomerConflict("The customer is already an organization member.")
        member = OrganizationMember.objects.create(
            organization=org,
            customer=customer,
            role=role,
            is_active=is_active,
            added_by=actor,
            deactivated_at=None if is_active else django_timezone.now(),
            request_id=request_id,
        )
        after = _member_snapshot(member)
        record_audit(
            action=constants.ACTION_MEMBER_CREATE,
            entity_type="OrganizationMember",
            entity_id=str(member.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=after,
        )
        record_customer_activity(
            customer=customer,
            activity_type="organization_membership_added",
            summary="Organization membership added.",
            actor=actor,
            metadata={
                "organization_id": str(org.id),
                "member_id": str(member.id),
                "role_code": role.code,
            },
            request_id=request_id,
        )
        return member


def update_organization_member(
    *, actor, organization_id, member_id, data: dict, request_id: str = ""
):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["change_member"]
    )
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    with transaction.atomic():
        org = _get_organization(organization_id, lock=True)
        try:
            member = (
                OrganizationMember.objects.select_for_update()
                .select_related("role", "customer")
                .get(pk=member_id, organization=org)
            )
        except (
            OrganizationMember.DoesNotExist,
            DjangoValidationError,
            ValueError,
            TypeError,
        ) as exc:
            raise CustomerNotFound(
                "The requested organization member does not exist."
            ) from exc
        before = _member_snapshot(member)
        new_role = member.role
        if "role" in data or "role_id" in data:
            new_role = _get_role(data.get("role") or data.get("role_id"))
            if not new_role.is_active:
                raise InvalidCustomerInput("Role is inactive.", field="role")
        new_active = member.is_active
        if "is_active" in data:
            new_active = _clean_bool(data["is_active"], "is_active")
        if (
            member.is_active
            and member.role.code == "owner"
            and (
                not new_active
                or new_role.code != "owner"
            )
        ):
            remaining = list(
                OrganizationMember.objects.select_for_update()
                .filter(
                    organization=org,
                    is_active=True,
                    role__code="owner",
                )
                .exclude(pk=member.pk)
                .values_list("pk", flat=True)
            )
            if not remaining:
                raise CustomerConflict(
                    "The organization must retain at least one active owner."
                )
        member.role = new_role
        if new_active != member.is_active:
            member.is_active = new_active
            member.deactivated_at = None if new_active else django_timezone.now()
        member.save()
        after = _member_snapshot(member)
        if before != after:
            record_audit(
                action=constants.ACTION_MEMBER_UPDATE,
                entity_type="OrganizationMember",
                entity_id=str(member.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
            record_customer_activity(
                customer=member.customer,
                activity_type="organization_membership_updated",
                summary="Organization membership updated.",
                actor=actor,
                metadata={
                    "organization_id": str(org.id),
                    "member_id": str(member.id),
                    "role_code": member.role.code,
                    "is_active": member.is_active,
                },
                request_id=request_id,
            )
        return member


# --- Credit ------------------------------------------------------------------


def create_credit_account(
    *, actor, customer_id, data: dict, request_id: str = ""
):
    actor = _require_staff_perm(
        actor, constants.CUSTOMER_PERMISSIONS["add_credit"]
    )
    if not settings.CUSTOMER_CREDIT_ENABLED:
        raise CreditUnavailable()
    request_id = clean_request_id(request_id, InvalidCustomerInput)
    raw_limit = data.get("credit_limit_toman")
    if isinstance(raw_limit, (bool, float)) or raw_limit is None or raw_limit == "":
        raise InvalidCustomerInput(
            "credit_limit_toman must be an integer Toman amount.",
            field="credit_limit_toman",
        )
    try:
        credit_limit = int(raw_limit)
    except (TypeError, ValueError) as exc:
        raise InvalidCustomerInput(
            "credit_limit_toman must be an integer Toman amount.",
            field="credit_limit_toman",
        ) from exc
    if credit_limit <= 0 or credit_limit > BIGINT_MAX:
        raise InvalidCustomerInput(
            "credit_limit_toman must be positive.", field="credit_limit_toman"
        )
    notes = _clean_optional_text(
        data.get("notes", ""), "notes", constants.MAX_ORG_NOTES_LENGTH
    )
    with transaction.atomic():
        customer = _get_customer(customer_id, lock=True)
        if CustomerCreditAccount.objects.filter(customer=customer).exists():
            raise CustomerConflict(
                "A credit account already exists for this customer."
            )
        account = CustomerCreditAccount.objects.create(
            customer=customer,
            credit_limit_toman=credit_limit,
            outstanding_balance_toman=0,
            is_active=True,
            approved_by=actor,
            approved_at=django_timezone.now(),
            notes=notes,
        )
        record_audit(
            action=constants.ACTION_CREDIT_CREATE,
            entity_type="CustomerCreditAccount",
            entity_id=str(account.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "customer_id": str(customer.id),
                "credit_limit_toman": credit_limit,
                "outstanding_balance_toman": 0,
                "is_active": True,
            },
        )
        record_customer_activity(
            customer=customer,
            activity_type="credit_account_created",
            summary="Customer credit account created.",
            actor=actor,
            metadata={"credit_account_id": str(account.id)},
            request_id=request_id,
        )
        return account
