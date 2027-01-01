"""Constants for Sprint 8 CRM and organizations."""

from __future__ import annotations

CURRENCY_TOMAN = "TOM"
MAX_CONTACT_NAME_LENGTH = 150
MAX_CONTACT_ROLE_LENGTH = 100
MAX_CONTACT_PHONE_LENGTH = 20
MAX_CONTACT_NOTES_LENGTH = 2000
MAX_TAG_LENGTH = 64
MAX_NOTE_LENGTH = 4000
MAX_DISCOUNT_CODE_LENGTH = 64
MAX_DISCOUNT_NAME_LENGTH = 200
MAX_DISCOUNT_DESCRIPTION_LENGTH = 4000
MAX_ORG_NAME_LENGTH = 200
MAX_ORG_LEGAL_NAME_LENGTH = 255
MAX_ORG_IDENTIFIER_LENGTH = 20
MAX_ORG_PHONE_LENGTH = 32
MAX_ORG_EMAIL_LENGTH = 254
MAX_ORG_ADDRESS_LENGTH = 1000
MAX_ORG_NOTES_LENGTH = 4000
MAX_REQUEST_ID_LENGTH = 64
MAX_ROLE_CODE_LENGTH = 32

ORGANIZATION_ROLES = (
    ("owner", "Owner"),
    ("orderer", "Orderer"),
    ("approver", "Approver"),
)

CUSTOMER_PERMISSIONS = {
    "view_customer": "customers.view_customer",
    "change_customer": "customers.change_customer",
    "view_contact": "customers.view_customercontact",
    "add_contact": "customers.add_customercontact",
    "change_contact": "customers.change_customercontact",
    "delete_contact": "customers.delete_customercontact",
    "view_note": "customers.view_customernote",
    "add_note": "customers.add_customernote",
    "change_note": "customers.change_customernote",
    "view_tag": "customers.view_customertag",
    "add_tag": "customers.add_customertag",
    "delete_tag": "customers.delete_customertag",
    "view_discount": "customers.view_customerdiscount",
    "add_discount": "customers.add_customerdiscount",
    "change_discount": "customers.change_customerdiscount",
    "view_activity": "customers.view_customeractivity",
    "view_organization": "customers.view_organization",
    "add_organization": "customers.add_organization",
    "change_organization": "customers.change_organization",
    "view_role": "customers.view_organizationrole",
    "view_member": "customers.view_organizationmember",
    "add_member": "customers.add_organizationmember",
    "change_member": "customers.change_organizationmember",
    "view_credit": "customers.view_customercreditaccount",
    "add_credit": "customers.add_customercreditaccount",
    "change_credit": "customers.change_customercreditaccount",
}

ACTION_CONTACT_CREATE = "customers.contact.created"
ACTION_CONTACT_UPDATE = "customers.contact.updated"
ACTION_CONTACT_DELETE = "customers.contact.deleted"
ACTION_TAG_CREATE = "customers.tag.created"
ACTION_TAG_DELETE = "customers.tag.deleted"
ACTION_NOTE_CREATE = "customers.note.created"
ACTION_NOTE_UPDATE = "customers.note.updated"
ACTION_DISCOUNT_CREATE = "customers.discount.created"
ACTION_DISCOUNT_UPDATE = "customers.discount.updated"
ACTION_CUSTOMER_UPDATE = "customers.customer.updated"
ACTION_ORG_CREATE = "customers.organization.created"
ACTION_ORG_UPDATE = "customers.organization.updated"
ACTION_MEMBER_CREATE = "customers.organization_member.created"
ACTION_MEMBER_UPDATE = "customers.organization_member.updated"
ACTION_CREDIT_CREATE = "customers.credit_account.created"
