"""Bounded read-only querysets for CRM, organizations and credit."""

from __future__ import annotations

from django.db.models import Count

from apps.customers.models import (
    Customer,
    CustomerActivity,
    CustomerContact,
    CustomerDiscount,
    CustomerNote,
    CustomerTag,
    Organization,
    OrganizationMember,
    OrganizationRole,
)


def staff_customer_queryset(params=None):
    params = params or {}
    queryset = (
        Customer.objects.select_related("user", "group")
        .prefetch_related("addresses")
        .annotate(address_count=Count("addresses", distinct=True))
    )
    tag = (params.get("tag") or "").strip().lower()
    if tag:
        normalized = " ".join(tag.split())
        queryset = queryset.filter(tags__label=normalized).distinct()
    organization_id = (params.get("organization") or "").strip()
    if organization_id:
        queryset = queryset.filter(
            organization_memberships__organization_id=organization_id
        ).distinct()
    return queryset


def staff_customer_queryset_plain():
    return (
        Customer.objects.select_related("user", "group")
        .prefetch_related("addresses")
        .annotate(address_count=Count("addresses", distinct=True))
    )


def customer_contacts_queryset(customer_id):
    return CustomerContact.objects.filter(customer_id=customer_id)


def customer_notes_queryset(customer_id):
    return CustomerNote.objects.select_related("author").filter(
        customer_id=customer_id
    )


def customer_tags_queryset(customer_id):
    return CustomerTag.objects.filter(customer_id=customer_id)


def customer_discounts_queryset(customer_id):
    return CustomerDiscount.objects.select_related(
        "created_by", "updated_by"
    ).filter(customer_id=customer_id)


def customer_activities_queryset(customer_id):
    return CustomerActivity.objects.select_related("actor").filter(
        customer_id=customer_id
    )


def organization_queryset():
    return Organization.objects.select_related("created_by", "updated_by")


def organization_members_queryset(organization_id=None):
    queryset = OrganizationMember.objects.select_related(
        "organization", "customer", "customer__user", "role"
    )
    if organization_id is not None:
        queryset = queryset.filter(organization_id=organization_id)
    return queryset


def organization_roles_queryset():
    return OrganizationRole.objects.filter(is_active=True)


def self_organization_members_queryset(user):
    return (
        OrganizationMember.objects.select_related(
            "organization", "customer", "role"
        )
        .filter(
            customer__user=user,
            is_active=True,
            organization__is_active=True,
        )
    )


def self_organization_member_rows_queryset(user, organization_id):
    return (
        OrganizationMember.objects.select_related(
            "organization", "customer", "customer__user", "role"
        )
        .filter(
            organization_id=organization_id,
            organization__is_active=True,
            organization__members__customer__user=user,
            organization__members__is_active=True,
            is_active=True,
        )
        .distinct()
    )
