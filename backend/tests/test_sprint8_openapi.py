"""OpenAPI contract coverage for Sprint 8 CRM, Notifications, Support, Reports and Audit."""

from __future__ import annotations

import re

import pytest
import yaml

pytestmark = pytest.mark.django_db

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
SPRINT8_PREFIXES = (
    "/api/v1/customers",
    "/api/v1/customer-groups",
    "/api/v1/organizations",
    "/api/v1/notifications",
    "/api/v1/support",
    "/api/v1/reports",
    "/api/v1/admin",
)
EXPECTED_TAGS = {
    "/api/v1/customers": "customers",
    "/api/v1/customer-groups": "customer-groups",
    "/api/v1/organizations": "organizations",
    "/api/v1/notifications": "notifications",
    "/api/v1/support": "support",
    "/api/v1/reports": "reports",
    "/api/v1/admin": "audit",
}
EXPORT_CREATE_KEY = ("post", "/api/v1/reports/admin/exports/")
ATTACHMENT_UPLOAD_KEY = (
    "post",
    "/api/v1/support/messages/{id}/attachments/",
)
BODYLESS_MUTATIONS = {
    ("post", "/api/v1/notifications/read-all/"),
    ("post", "/api/v1/notifications/{id}/read/"),
}
REQUEST_FORBIDDEN_FIELDS = {
    "id",
    "created_by",
    "created_by_id",
    "updated_by",
    "updated_by_id",
    "approved_by",
    "storage_key",
    "checksum_sha256",
    "request_hash",
    "created_at",
    "updated_at",
}
SENSITIVE_RESPONSE_FIELDS = {
    "password",
    "password_hash",
    "secret",
    "token_hash",
    "storage_key",
    "cvv",
    "card_number",
    "otp_code",
    "reset_token",
    "provider_credentials",
    "access_token",
    "refresh_token",
}
SPRINT8_PATHS = {'/api/v1/admin/audit-logs/': {'get'},
 '/api/v1/admin/audit-logs/{id}/': {'get'},
 '/api/v1/admin/data-access-logs/': {'get'},
 '/api/v1/admin/data-access-logs/{id}/': {'get'},
 '/api/v1/admin/security-events/': {'get'},
 '/api/v1/admin/security-events/{id}/': {'get'},
 '/api/v1/customer-groups/': {'get', 'post'},
 '/api/v1/customer-groups/{id}/': {'patch', 'delete', 'get'},
 '/api/v1/customers/': {'get'},
 '/api/v1/customers/me/': {'patch', 'get'},
 '/api/v1/customers/me/addresses/': {'get', 'post'},
 '/api/v1/customers/me/addresses/{id}/': {'patch', 'delete', 'get', 'put'},
 '/api/v1/customers/me/contacts/': {'get', 'post'},
 '/api/v1/customers/me/contacts/{id}/': {'patch', 'delete', 'get'},
 '/api/v1/customers/me/organizations/': {'get'},
 '/api/v1/customers/me/organizations/{organization_pk}/members/': {'get'},
 '/api/v1/customers/{customer_pk}/activities/': {'get'},
 '/api/v1/customers/{customer_pk}/contacts/': {'get', 'post'},
 '/api/v1/customers/{customer_pk}/contacts/{id}/': {'patch', 'delete', 'get'},
 '/api/v1/customers/{customer_pk}/credit-account/': {'get', 'post'},
 '/api/v1/customers/{customer_pk}/discounts/': {'get', 'post'},
 '/api/v1/customers/{customer_pk}/discounts/{id}/': {'patch', 'get'},
 '/api/v1/customers/{customer_pk}/notes/': {'get', 'post'},
 '/api/v1/customers/{customer_pk}/notes/{id}/': {'patch', 'get'},
 '/api/v1/customers/{customer_pk}/tags/': {'get', 'post'},
 '/api/v1/customers/{customer_pk}/tags/{id}/': {'delete', 'get'},
 '/api/v1/customers/{id}/': {'patch', 'get'},
 '/api/v1/notifications/': {'get'},
 '/api/v1/notifications/admin/deliveries/': {'get'},
 '/api/v1/notifications/admin/deliveries/{id}/': {'get'},
 '/api/v1/notifications/admin/deliveries/{id}/retry/': {'post'},
 '/api/v1/notifications/admin/providers/': {'get', 'post'},
 '/api/v1/notifications/admin/providers/{id}/': {'patch', 'get'},
 '/api/v1/notifications/admin/templates/': {'get', 'post'},
 '/api/v1/notifications/admin/templates/{id}/': {'patch', 'delete', 'get'},
 '/api/v1/notifications/preferences/': {'get', 'put', 'post'},
 '/api/v1/notifications/read-all/': {'post'},
 '/api/v1/notifications/unread-count/': {'get'},
 '/api/v1/notifications/{id}/': {'get'},
 '/api/v1/notifications/{id}/read/': {'post'},
 '/api/v1/organizations/': {'get', 'post'},
 '/api/v1/organizations/me/': {'get'},
 '/api/v1/organizations/me/{organization_pk}/members/': {'get'},
 '/api/v1/organizations/roles/': {'get'},
 '/api/v1/organizations/{id}/': {'patch', 'get'},
 '/api/v1/organizations/{organization_pk}/members/': {'get', 'post'},
 '/api/v1/organizations/{organization_pk}/members/{id}/': {'patch', 'get'},
 '/api/v1/reports/admin/': {'get'},
 '/api/v1/reports/admin/exports/': {'get', 'post'},
 '/api/v1/reports/admin/exports/{id}/': {'get'},
 '/api/v1/reports/admin/exports/{id}/download/': {'get'},
 '/api/v1/reports/admin/{report_code}/': {'get'},
 '/api/v1/reports/customer/deliveries/': {'get'},
 '/api/v1/reports/customer/files/': {'get'},
 '/api/v1/reports/customer/invoices/': {'get'},
 '/api/v1/reports/customer/orders/': {'get'},
 '/api/v1/reports/customer/payments/': {'get'},
 '/api/v1/reports/customer/quotes/': {'get'},
 '/api/v1/support/admin/conversations/': {'get'},
 '/api/v1/support/admin/conversations/{conversation_pk}/messages/': {'get', 'post'},
 '/api/v1/support/admin/conversations/{id}/': {'patch', 'get'},
 '/api/v1/support/admin/moderation/': {'get'},
 '/api/v1/support/admin/moderation/actions/': {'post'},
 '/api/v1/support/admin/tickets/': {'get'},
 '/api/v1/support/admin/tickets/{id}/': {'patch', 'get'},
 '/api/v1/support/admin/tickets/{ticket_pk}/messages/': {'get', 'post'},
 '/api/v1/support/attachments/{id}/download/': {'get'},
 '/api/v1/support/conversations/': {'get', 'post'},
 '/api/v1/support/conversations/{conversation_pk}/messages/': {'get', 'post'},
 '/api/v1/support/conversations/{id}/': {'get'},
 '/api/v1/support/messages/{id}/attachments/': {'post'},
 '/api/v1/support/moderation/reports/': {'post'},
 '/api/v1/support/tickets/': {'get', 'post'},
 '/api/v1/support/tickets/{id}/': {'get'},
 '/api/v1/support/tickets/{ticket_pk}/messages/': {'get', 'post'}}
PATH_PARAMETERS = {'/api/v1/admin/audit-logs/{id}/': {'id': 'uuid'},
 '/api/v1/admin/data-access-logs/{id}/': {'id': 'uuid'},
 '/api/v1/admin/security-events/{id}/': {'id': 'uuid'},
 '/api/v1/customer-groups/{id}/': {'id': 'uuid'},
 '/api/v1/customers/me/addresses/{id}/': {'id': 'uuid'},
 '/api/v1/customers/me/contacts/{id}/': {'id': 'uuid'},
 '/api/v1/customers/me/organizations/{organization_pk}/members/': {'organization_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/activities/': {'customer_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/contacts/': {'customer_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/contacts/{id}/': {'customer_pk': 'uuid',
                                                    'id': 'uuid'},
 '/api/v1/customers/{customer_pk}/credit-account/': {'customer_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/discounts/': {'customer_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/discounts/{id}/': {'customer_pk': 'uuid',
                                                     'id': 'uuid'},
 '/api/v1/customers/{customer_pk}/notes/': {'customer_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/notes/{id}/': {'customer_pk': 'uuid', 'id': 'uuid'},
 '/api/v1/customers/{customer_pk}/tags/': {'customer_pk': 'uuid'},
 '/api/v1/customers/{customer_pk}/tags/{id}/': {'customer_pk': 'uuid', 'id': 'uuid'},
 '/api/v1/customers/{id}/': {'id': 'uuid'},
 '/api/v1/notifications/admin/deliveries/{id}/': {'id': 'uuid'},
 '/api/v1/notifications/admin/deliveries/{id}/retry/': {'id': 'uuid'},
 '/api/v1/notifications/admin/providers/{id}/': {'id': 'uuid'},
 '/api/v1/notifications/admin/templates/{id}/': {'id': 'uuid'},
 '/api/v1/notifications/{id}/': {'id': 'uuid'},
 '/api/v1/notifications/{id}/read/': {'id': 'uuid'},
 '/api/v1/organizations/me/{organization_pk}/members/': {'organization_pk': 'uuid'},
 '/api/v1/organizations/{id}/': {'id': 'uuid'},
 '/api/v1/organizations/{organization_pk}/members/': {'organization_pk': 'uuid'},
 '/api/v1/organizations/{organization_pk}/members/{id}/': {'id': 'uuid',
                                                           'organization_pk': 'uuid'},
 '/api/v1/reports/admin/exports/{id}/': {'id': 'uuid'},
 '/api/v1/reports/admin/exports/{id}/download/': {'id': 'uuid'},
 '/api/v1/reports/admin/{report_code}/': {'report_code': None},
 '/api/v1/support/admin/conversations/{conversation_pk}/messages/': {'conversation_pk': 'uuid'},
 '/api/v1/support/admin/conversations/{id}/': {'id': 'uuid'},
 '/api/v1/support/admin/tickets/{id}/': {'id': 'uuid'},
 '/api/v1/support/admin/tickets/{ticket_pk}/messages/': {'ticket_pk': 'uuid'},
 '/api/v1/support/attachments/{id}/download/': {'id': 'uuid'},
 '/api/v1/support/conversations/{conversation_pk}/messages/': {'conversation_pk': 'uuid'},
 '/api/v1/support/conversations/{id}/': {'id': 'uuid'},
 '/api/v1/support/messages/{id}/attachments/': {'id': 'uuid'},
 '/api/v1/support/tickets/{id}/': {'id': 'uuid'},
 '/api/v1/support/tickets/{ticket_pk}/messages/': {'ticket_pk': 'uuid'}}
QUERY_PARAMETERS = {('get', '/api/v1/admin/audit-logs/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/admin/data-access-logs/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/admin/security-events/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customer-groups/'): ['code',
                                       'is_active',
                                       'ordering',
                                       'page',
                                       'search'],
 ('get', '/api/v1/customers/'): ['customer_type',
                                 'group__code',
                                 'ordering',
                                 'page',
                                 'search'],
 ('get', '/api/v1/customers/me/addresses/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/me/contacts/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/me/organizations/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/me/organizations/{organization_pk}/members/'): ['ordering',
                                                                            'page',
                                                                            'search'],
 ('get', '/api/v1/customers/{customer_pk}/activities/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/{customer_pk}/contacts/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/{customer_pk}/discounts/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/{customer_pk}/notes/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/customers/{customer_pk}/tags/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/notifications/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/notifications/admin/deliveries/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/notifications/admin/providers/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/notifications/admin/templates/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/organizations/'): ['is_active', 'ordering', 'page', 'search'],
 ('get', '/api/v1/organizations/me/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/organizations/me/{organization_pk}/members/'): ['ordering',
                                                                  'page',
                                                                  'search'],
 ('get', '/api/v1/organizations/roles/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/organizations/{organization_pk}/members/'): ['is_active',
                                                               'ordering',
                                                               'page',
                                                               'search'],
 ('get', '/api/v1/reports/admin/exports/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/reports/customer/deliveries/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/reports/customer/files/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/reports/customer/invoices/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/reports/customer/orders/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/reports/customer/payments/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/reports/customer/quotes/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/support/admin/conversations/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/support/admin/conversations/{conversation_pk}/messages/'): ['ordering',
                                                                              'page',
                                                                              'search'],
 ('get', '/api/v1/support/admin/moderation/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/support/admin/tickets/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/support/admin/tickets/{ticket_pk}/messages/'): ['ordering',
                                                                  'page',
                                                                  'search'],
 ('get', '/api/v1/support/conversations/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/support/conversations/{conversation_pk}/messages/'): ['ordering',
                                                                        'page',
                                                                        'search'],
 ('get', '/api/v1/support/tickets/'): ['ordering', 'page', 'search'],
 ('get', '/api/v1/support/tickets/{ticket_pk}/messages/'): ['ordering',
                                                            'page',
                                                            'search']}
MUTATION_SCHEMAS = {('post', '/api/v1/customer-groups/'): 'CustomerGroupRequest',
 ('patch', '/api/v1/customer-groups/{id}/'): 'PatchedCustomerGroupRequest',
 ('patch', '/api/v1/customers/me/'): 'PatchedCustomerProfileRequest',
 ('post', '/api/v1/customers/me/addresses/'): 'CustomerAddressRequest',
 ('patch', '/api/v1/customers/me/addresses/{id}/'): 'PatchedCustomerAddressRequest',
 ('put', '/api/v1/customers/me/addresses/{id}/'): 'CustomerAddressRequest',
 ('post', '/api/v1/customers/me/contacts/'): 'CustomerContactCreateRequest',
 ('patch', '/api/v1/customers/me/contacts/{id}/'): 'PatchedCustomerContactUpdateRequest',
 ('post', '/api/v1/customers/{customer_pk}/contacts/'): 'CustomerContactCreateRequest',
 ('patch', '/api/v1/customers/{customer_pk}/contacts/{id}/'): 'PatchedCustomerContactUpdateRequest',
 ('post', '/api/v1/customers/{customer_pk}/credit-account/'): 'CustomerCreditAccountCreateRequest',
 ('post', '/api/v1/customers/{customer_pk}/discounts/'): 'CustomerDiscountCreateRequest',
 ('patch', '/api/v1/customers/{customer_pk}/discounts/{id}/'): 'PatchedCustomerDiscountUpdateRequest',
 ('post', '/api/v1/customers/{customer_pk}/notes/'): 'CustomerNoteCreateRequest',
 ('patch', '/api/v1/customers/{customer_pk}/notes/{id}/'): 'PatchedCustomerNoteUpdateRequest',
 ('post', '/api/v1/customers/{customer_pk}/tags/'): 'CustomerTagCreateRequest',
 ('patch', '/api/v1/customers/{id}/'): 'PatchedStaffCustomerUpdateRequest',
 ('post', '/api/v1/notifications/admin/deliveries/{id}/retry/'): 'NotificationRetryRequest',
 ('post', '/api/v1/notifications/admin/providers/'): 'NotificationProviderCreateRequest',
 ('patch', '/api/v1/notifications/admin/providers/{id}/'): 'PatchedNotificationProviderUpdateRequest',
 ('post', '/api/v1/notifications/admin/templates/'): 'NotificationTemplateCreateRequest',
 ('patch', '/api/v1/notifications/admin/templates/{id}/'): 'PatchedNotificationTemplateUpdateRequest',
 ('put', '/api/v1/notifications/preferences/'): 'NotificationPreferenceUpdateRequest',
 ('post', '/api/v1/notifications/preferences/'): 'NotificationPreferenceUpdateRequest',
 ('post', '/api/v1/organizations/'): 'OrganizationCreateRequest',
 ('patch', '/api/v1/organizations/{id}/'): 'PatchedOrganizationUpdateRequest',
 ('post', '/api/v1/organizations/{organization_pk}/members/'): 'OrganizationMemberCreateRequest',
 ('patch', '/api/v1/organizations/{organization_pk}/members/{id}/'): 'PatchedOrganizationMemberUpdateRequest',
 ('post', '/api/v1/reports/admin/exports/'): 'ReportExportCreateRequest',
 ('post', '/api/v1/support/admin/conversations/{conversation_pk}/messages/'): 'ConversationMessageCreateRequest',
 ('patch', '/api/v1/support/admin/conversations/{id}/'): 'PatchedConversationUpdateRequest',
 ('post', '/api/v1/support/admin/moderation/actions/'): 'ModerationActionCreateRequest',
 ('patch', '/api/v1/support/admin/tickets/{id}/'): 'PatchedTicketUpdateRequest',
 ('post', '/api/v1/support/admin/tickets/{ticket_pk}/messages/'): 'TicketMessageCreateRequest',
 ('post', '/api/v1/support/conversations/'): 'ConversationCreateRequest',
 ('post', '/api/v1/support/conversations/{conversation_pk}/messages/'): 'ConversationMessageCreateRequest',
 ('post', '/api/v1/support/messages/{id}/attachments/'): 'SupportAttachmentUploadRequest',
 ('post', '/api/v1/support/moderation/reports/'): 'ModerationReportCreateRequest',
 ('post', '/api/v1/support/tickets/'): 'TicketCreateRequest',
 ('post', '/api/v1/support/tickets/{ticket_pk}/messages/'): 'TicketMessageCreateRequest'}
RESPONSE_REFS = {('get', '/api/v1/admin/audit-logs/'): ('200', 'PaginatedAuditLogList'),
 ('get', '/api/v1/admin/audit-logs/{id}/'): ('200', 'AuditLog'),
 ('get', '/api/v1/admin/data-access-logs/'): ('200', 'PaginatedDataAccessLogList'),
 ('get', '/api/v1/admin/data-access-logs/{id}/'): ('200', 'DataAccessLog'),
 ('get', '/api/v1/admin/security-events/'): ('200', 'PaginatedSecurityEventList'),
 ('get', '/api/v1/admin/security-events/{id}/'): ('200', 'SecurityEvent'),
 ('get', '/api/v1/customer-groups/'): ('200', 'PaginatedCustomerGroupList'),
 ('post', '/api/v1/customer-groups/'): ('201', 'CustomerGroup'),
 ('patch', '/api/v1/customer-groups/{id}/'): ('200', 'CustomerGroup'),
 ('get', '/api/v1/customer-groups/{id}/'): ('200', 'CustomerGroup'),
 ('get', '/api/v1/customers/'): ('200', 'PaginatedStaffCustomerList'),
 ('patch', '/api/v1/customers/me/'): ('200', 'CustomerProfile'),
 ('get', '/api/v1/customers/me/'): ('200', 'CustomerProfile'),
 ('get', '/api/v1/customers/me/addresses/'): ('200', 'PaginatedCustomerAddressList'),
 ('post', '/api/v1/customers/me/addresses/'): ('201', 'CustomerAddress'),
 ('patch', '/api/v1/customers/me/addresses/{id}/'): ('200', 'CustomerAddress'),
 ('get', '/api/v1/customers/me/addresses/{id}/'): ('200', 'CustomerAddress'),
 ('put', '/api/v1/customers/me/addresses/{id}/'): ('200', 'CustomerAddress'),
 ('get', '/api/v1/customers/me/contacts/'): ('200', 'PaginatedCustomerContactList'),
 ('post', '/api/v1/customers/me/contacts/'): ('201', 'CustomerContact'),
 ('patch', '/api/v1/customers/me/contacts/{id}/'): ('200', 'CustomerContact'),
 ('get', '/api/v1/customers/me/contacts/{id}/'): ('200', 'CustomerContact'),
 ('get', '/api/v1/customers/me/organizations/'): ('200',
                                                  'PaginatedSelfOrganizationList'),
 ('get', '/api/v1/customers/me/organizations/{organization_pk}/members/'): ('200',
                                                                            'PaginatedSelfOrganizationMemberList'),
 ('get', '/api/v1/customers/{customer_pk}/activities/'): ('200',
                                                          'PaginatedCustomerActivityList'),
 ('get', '/api/v1/customers/{customer_pk}/contacts/'): ('200',
                                                        'PaginatedCustomerContactList'),
 ('post', '/api/v1/customers/{customer_pk}/contacts/'): ('201', 'CustomerContact'),
 ('patch', '/api/v1/customers/{customer_pk}/contacts/{id}/'): ('200',
                                                               'CustomerContact'),
 ('get', '/api/v1/customers/{customer_pk}/contacts/{id}/'): ('200', 'CustomerContact'),
 ('get', '/api/v1/customers/{customer_pk}/credit-account/'): ('200',
                                                              'CustomerCreditAccount'),
 ('post', '/api/v1/customers/{customer_pk}/credit-account/'): ('201',
                                                               'CustomerCreditAccount'),
 ('get', '/api/v1/customers/{customer_pk}/discounts/'): ('200',
                                                         'PaginatedCustomerDiscountList'),
 ('post', '/api/v1/customers/{customer_pk}/discounts/'): ('201', 'CustomerDiscount'),
 ('patch', '/api/v1/customers/{customer_pk}/discounts/{id}/'): ('200',
                                                                'CustomerDiscount'),
 ('get', '/api/v1/customers/{customer_pk}/discounts/{id}/'): ('200',
                                                              'CustomerDiscount'),
 ('get', '/api/v1/customers/{customer_pk}/notes/'): ('200',
                                                     'PaginatedCustomerNoteList'),
 ('post', '/api/v1/customers/{customer_pk}/notes/'): ('201', 'CustomerNote'),
 ('patch', '/api/v1/customers/{customer_pk}/notes/{id}/'): ('200', 'CustomerNote'),
 ('get', '/api/v1/customers/{customer_pk}/notes/{id}/'): ('200', 'CustomerNote'),
 ('get', '/api/v1/customers/{customer_pk}/tags/'): ('200', 'PaginatedCustomerTagList'),
 ('post', '/api/v1/customers/{customer_pk}/tags/'): ('201', 'CustomerTag'),
 ('get', '/api/v1/customers/{customer_pk}/tags/{id}/'): ('200', 'CustomerTag'),
 ('patch', '/api/v1/customers/{id}/'): ('200', 'StaffCustomerUpdate'),
 ('get', '/api/v1/customers/{id}/'): ('200', 'StaffCustomerDetail'),
 ('get', '/api/v1/notifications/'): ('200', 'PaginatedNotificationList'),
 ('get', '/api/v1/notifications/admin/deliveries/'): ('200',
                                                      'PaginatedNotificationDeliveryList'),
 ('get', '/api/v1/notifications/admin/deliveries/{id}/'): ('200',
                                                           'NotificationDelivery'),
 ('post', '/api/v1/notifications/admin/deliveries/{id}/retry/'): ('200',
                                                                  'NotificationDelivery'),
 ('get', '/api/v1/notifications/admin/providers/'): ('200',
                                                     'PaginatedNotificationProviderList'),
 ('post', '/api/v1/notifications/admin/providers/'): ('201', 'NotificationProvider'),
 ('patch', '/api/v1/notifications/admin/providers/{id}/'): ('200',
                                                            'NotificationProvider'),
 ('get', '/api/v1/notifications/admin/providers/{id}/'): ('200',
                                                          'NotificationProvider'),
 ('get', '/api/v1/notifications/admin/templates/'): ('200',
                                                     'PaginatedNotificationTemplateList'),
 ('post', '/api/v1/notifications/admin/templates/'): ('201', 'NotificationTemplate'),
 ('patch', '/api/v1/notifications/admin/templates/{id}/'): ('200',
                                                            'NotificationTemplate'),
 ('get', '/api/v1/notifications/admin/templates/{id}/'): ('200',
                                                          'NotificationTemplate'),
 ('put', '/api/v1/notifications/preferences/'): ('200', 'NotificationPreference'),
 ('post', '/api/v1/notifications/preferences/'): ('200', 'NotificationPreference'),
 ('post', '/api/v1/notifications/read-all/'): ('200', 'NotificationReadAllResponse'),
 ('get', '/api/v1/notifications/unread-count/'): ('200', 'NotificationUnreadCount'),
 ('get', '/api/v1/notifications/{id}/'): ('200', 'Notification'),
 ('post', '/api/v1/notifications/{id}/read/'): ('200', 'Notification'),
 ('get', '/api/v1/organizations/'): ('200', 'PaginatedStaffOrganizationList'),
 ('post', '/api/v1/organizations/'): ('201', 'StaffOrganization'),
 ('get', '/api/v1/organizations/me/'): ('200', 'PaginatedSelfOrganizationList'),
 ('get', '/api/v1/organizations/me/{organization_pk}/members/'): ('200',
                                                                  'PaginatedSelfOrganizationMemberList'),
 ('get', '/api/v1/organizations/roles/'): ('200', 'PaginatedOrganizationRoleList'),
 ('patch', '/api/v1/organizations/{id}/'): ('200', 'StaffOrganization'),
 ('get', '/api/v1/organizations/{id}/'): ('200', 'StaffOrganization'),
 ('get', '/api/v1/organizations/{organization_pk}/members/'): ('200',
                                                               'PaginatedStaffOrganizationMemberList'),
 ('post', '/api/v1/organizations/{organization_pk}/members/'): ('201',
                                                                'StaffOrganizationMember'),
 ('patch', '/api/v1/organizations/{organization_pk}/members/{id}/'): ('200',
                                                                      'StaffOrganizationMember'),
 ('get', '/api/v1/organizations/{organization_pk}/members/{id}/'): ('200',
                                                                    'StaffOrganizationMember'),
 ('get', '/api/v1/reports/admin/exports/'): ('200', 'PaginatedReportExportJobList'),
 ('get', '/api/v1/reports/admin/exports/{id}/'): ('200', 'ReportExportJob'),
 ('get', '/api/v1/reports/customer/deliveries/'): ('200',
                                                   'PaginatedCustomerDeliveryReportList'),
 ('get', '/api/v1/reports/customer/files/'): ('200', 'PaginatedCustomerFileReportList'),
 ('get', '/api/v1/reports/customer/invoices/'): ('200',
                                                 'PaginatedCustomerInvoiceReportList'),
 ('get', '/api/v1/reports/customer/orders/'): ('200',
                                               'PaginatedCustomerOrderReportList'),
 ('get', '/api/v1/reports/customer/payments/'): ('200',
                                                 'PaginatedCustomerPaymentReportList'),
 ('get', '/api/v1/reports/customer/quotes/'): ('200',
                                               'PaginatedCustomerQuoteReportList'),
 ('get', '/api/v1/support/admin/conversations/'): ('200',
                                                   'PaginatedStaffConversationList'),
 ('get', '/api/v1/support/admin/conversations/{conversation_pk}/messages/'): ('200',
                                                                              'PaginatedStaffConversationMessageList'),
 ('post', '/api/v1/support/admin/conversations/{conversation_pk}/messages/'): ('201',
                                                                               'StaffConversationMessage'),
 ('patch', '/api/v1/support/admin/conversations/{id}/'): ('200', 'StaffConversation'),
 ('get', '/api/v1/support/admin/conversations/{id}/'): ('200', 'StaffConversation'),
 ('get', '/api/v1/support/admin/moderation/'): ('200', 'PaginatedModerationEventList'),
 ('post', '/api/v1/support/admin/moderation/actions/'): ('201', 'ModerationEvent'),
 ('get', '/api/v1/support/admin/tickets/'): ('200', 'PaginatedStaffTicketList'),
 ('patch', '/api/v1/support/admin/tickets/{id}/'): ('200', 'StaffTicket'),
 ('get', '/api/v1/support/admin/tickets/{id}/'): ('200', 'StaffTicket'),
 ('get', '/api/v1/support/admin/tickets/{ticket_pk}/messages/'): ('200',
                                                                  'PaginatedStaffTicketMessageList'),
 ('post', '/api/v1/support/admin/tickets/{ticket_pk}/messages/'): ('201',
                                                                   'StaffTicketMessage'),
 ('get', '/api/v1/support/conversations/'): ('200',
                                             'PaginatedCustomerConversationList'),
 ('post', '/api/v1/support/conversations/'): ('201', 'CustomerConversation'),
 ('get', '/api/v1/support/conversations/{conversation_pk}/messages/'): ('200',
                                                                        'PaginatedCustomerConversationMessageList'),
 ('post', '/api/v1/support/conversations/{conversation_pk}/messages/'): ('201',
                                                                         'CustomerConversationMessage'),
 ('get', '/api/v1/support/conversations/{id}/'): ('200', 'CustomerConversation'),
 ('post', '/api/v1/support/messages/{id}/attachments/'): ('201', 'TicketAttachment'),
 ('post', '/api/v1/support/moderation/reports/'): ('201', 'ModerationEvent'),
 ('get', '/api/v1/support/tickets/'): ('200', 'PaginatedCustomerTicketList'),
 ('post', '/api/v1/support/tickets/'): ('201', 'CustomerTicket'),
 ('get', '/api/v1/support/tickets/{id}/'): ('200', 'CustomerTicket'),
 ('get', '/api/v1/support/tickets/{ticket_pk}/messages/'): ('200',
                                                            'PaginatedCustomerTicketMessageList'),
 ('post', '/api/v1/support/tickets/{ticket_pk}/messages/'): ('201',
                                                             'CustomerTicketMessage')}
ARRAY_RESPONSE_REFS = {('get', '/api/v1/notifications/preferences/'): ('200', 'NotificationPreference'),
 ('get', '/api/v1/reports/admin/'): ('200', 'ReportCatalogItem')}
BINARY_RESPONSES = {('get', '/api/v1/reports/admin/exports/{id}/download/'): ('200', 'text/csv'),
 ('get', '/api/v1/support/attachments/{id}/download/'): ('200',
                                                         'application/octet-stream')}
GENERIC_OBJECT_RESPONSES = {('get', '/api/v1/reports/admin/{report_code}/')}
EXPORT_CREATE_RESPONSES = {('post', '/api/v1/reports/admin/exports/')}
DELETE_RESPONSES = {('delete', '/api/v1/customer-groups/{id}/'),
 ('delete', '/api/v1/customers/me/addresses/{id}/'),
 ('delete', '/api/v1/customers/me/contacts/{id}/'),
 ('delete', '/api/v1/customers/{customer_pk}/contacts/{id}/'),
 ('delete', '/api/v1/customers/{customer_pk}/tags/{id}/'),
 ('delete', '/api/v1/notifications/admin/templates/{id}/')}
REQUEST_FIELDS = {'ConversationCreateRequest': (('order_id', 'request_id', 'subject'), ('subject',)),
 'ConversationMessageCreateRequest': (('body', 'request_id'), ('body',)),
 'CustomerAddressRequest': (('address_line',
                             'city',
                             'is_default',
                             'label',
                             'postal_code',
                             'province',
                             'receiver_name',
                             'receiver_phone'),
                            ('address_line',
                             'city',
                             'postal_code',
                             'province',
                             'receiver_name',
                             'receiver_phone')),
 'CustomerContactCreateRequest': (('email',
                                   'full_name',
                                   'is_active',
                                   'is_primary',
                                   'notes',
                                   'phone',
                                   'request_id',
                                   'role_title'),
                                  ('full_name',)),
 'CustomerCreditAccountCreateRequest': (('credit_limit_toman', 'notes', 'request_id'),
                                        ('credit_limit_toman',)),
 'CustomerDiscountCreateRequest': (('amount_toman',
                                    'code',
                                    'description',
                                    'discount_type',
                                    'is_active',
                                    'name',
                                    'percentage',
                                    'request_id',
                                    'valid_from',
                                    'valid_until'),
                                   ('code',
                                    'discount_type',
                                    'name',
                                    'valid_from',
                                    'valid_until')),
 'CustomerGroupRequest': (('code', 'description', 'is_active', 'name'),
                          ('code', 'name')),
 'CustomerNoteCreateRequest': (('body', 'request_id'), ('body',)),
 'CustomerTagCreateRequest': (('label', 'request_id'), ('label',)),
 'ModerationActionCreateRequest': (('action',
                                    'reason',
                                    'request_id',
                                    'target_id',
                                    'target_type'),
                                   ('action', 'reason', 'target_id', 'target_type')),
 'ModerationReportCreateRequest': (('reason', 'request_id', 'target_id', 'target_type'),
                                   ('reason', 'target_id', 'target_type')),
 'NotificationPreferenceUpdateRequest': (('channel',
                                          'event_type',
                                          'is_enabled',
                                          'request_id'),
                                         ('channel', 'is_enabled')),
 'NotificationProviderCreateRequest': (('channel',
                                        'code',
                                        'is_active',
                                        'is_default',
                                        'name',
                                        'notes',
                                        'provider_kind',
                                        'request_id'),
                                       ('channel', 'code', 'name', 'provider_kind')),
 'NotificationRetryRequest': (('request_id',), ()),
 'NotificationTemplateCreateRequest': (('body_template',
                                        'channel',
                                        'code',
                                        'event_type',
                                        'is_active',
                                        'name',
                                        'request_id',
                                        'subject_template'),
                                       ('body_template',
                                        'channel',
                                        'code',
                                        'event_type',
                                        'name')),
 'OrganizationCreateRequest': (('address',
                                'economic_code',
                                'email',
                                'is_active',
                                'legal_name',
                                'name',
                                'national_id',
                                'notes',
                                'phone',
                                'request_id'),
                               ('name',)),
 'OrganizationMemberCreateRequest': (('customer', 'is_active', 'request_id', 'role'),
                                     ('customer', 'role')),
 'PatchedConversationUpdateRequest': (('assigned_to', 'request_id', 'status'), ()),
 'PatchedCustomerAddressRequest': (('address_line',
                                    'city',
                                    'is_default',
                                    'label',
                                    'postal_code',
                                    'province',
                                    'receiver_name',
                                    'receiver_phone'),
                                   ()),
 'PatchedCustomerContactUpdateRequest': (('email',
                                          'full_name',
                                          'is_active',
                                          'is_primary',
                                          'notes',
                                          'phone',
                                          'request_id',
                                          'role_title'),
                                         ()),
 'PatchedCustomerDiscountUpdateRequest': (('amount_toman',
                                           'code',
                                           'description',
                                           'discount_type',
                                           'is_active',
                                           'name',
                                           'percentage',
                                           'request_id',
                                           'valid_from',
                                           'valid_until'),
                                          ()),
 'PatchedCustomerGroupRequest': (('code', 'description', 'is_active', 'name'), ()),
 'PatchedCustomerNoteUpdateRequest': (('body', 'request_id'), ()),
 'PatchedCustomerProfileRequest': (('company_name',
                                    'customer_type',
                                    'economic_code',
                                    'email',
                                    'first_name',
                                    'last_name',
                                    'national_id'),
                                   ()),
 'PatchedNotificationProviderUpdateRequest': (('channel',
                                               'code',
                                               'is_active',
                                               'is_default',
                                               'name',
                                               'notes',
                                               'provider_kind',
                                               'request_id'),
                                              ()),
 'PatchedNotificationTemplateUpdateRequest': (('body_template',
                                               'channel',
                                               'code',
                                               'event_type',
                                               'is_active',
                                               'name',
                                               'request_id',
                                               'subject_template'),
                                              ()),
 'PatchedOrganizationMemberUpdateRequest': (('is_active', 'request_id', 'role'), ()),
 'PatchedOrganizationUpdateRequest': (('address',
                                       'economic_code',
                                       'email',
                                       'is_active',
                                       'legal_name',
                                       'name',
                                       'national_id',
                                       'notes',
                                       'phone',
                                       'request_id'),
                                      ()),
 'PatchedStaffCustomerUpdateRequest': (('company_name',
                                        'customer_type',
                                        'economic_code',
                                        'group',
                                        'national_id',
                                        'request_id'),
                                       ()),
 'PatchedTicketUpdateRequest': (('assigned_to',
                                 'category',
                                 'priority',
                                 'request_id',
                                 'resolution_summary',
                                 'status'),
                                ()),
 'ReportExportCreateRequest': (('end_date',
                                'export_format',
                                'report_code',
                                'request_id',
                                'start_date'),
                               ('report_code',)),
 'SupportAttachmentUploadRequest': (('file', 'request_id'), ('file',)),
 'TicketCreateRequest': (('category',
                          'description',
                          'order_id',
                          'priority',
                          'request_id',
                          'subject'),
                         ('description', 'subject')),
 'TicketMessageCreateRequest': (('body', 'is_internal_note', 'request_id'), ('body',))}
RESPONSE_FIELDS = {'AuditLog': ('action',
              'actor_id',
              'after_state',
              'before_state',
              'created_at',
              'entity_id',
              'entity_type',
              'id',
              'reason',
              'request_id',
              'system_actor'),
 'CustomerActivity': ('activity_type',
                      'actor_id',
                      'created_at',
                      'description',
                      'id',
                      'metadata',
                      'request_id',
                      'summary',
                      'system_actor'),
 'CustomerAddress': ('address_line',
                     'city',
                     'created_at',
                     'id',
                     'is_default',
                     'label',
                     'postal_code',
                     'province',
                     'receiver_name',
                     'receiver_phone',
                     'updated_at'),
 'CustomerAddressSummary': ('address_line',
                            'city',
                            'created_at',
                            'id',
                            'is_default',
                            'label',
                            'postal_code',
                            'province',
                            'receiver_name',
                            'receiver_phone',
                            'updated_at'),
 'CustomerContact': ('created_at',
                     'email',
                     'full_name',
                     'id',
                     'is_active',
                     'is_primary',
                     'notes',
                     'phone',
                     'role_title',
                     'updated_at'),
 'CustomerConversation': ('closed_at',
                          'conversation_number',
                          'created_at',
                          'id',
                          'order',
                          'status',
                          'subject',
                          'updated_at'),
 'CustomerConversationMessage': ('body',
                                 'conversation',
                                 'created_at',
                                 'id',
                                 'is_staff_reply'),
 'CustomerCreditAccount': ('approved_at',
                           'approved_by',
                           'created_at',
                           'credit_limit_toman',
                           'currency',
                           'customer_id',
                           'id',
                           'is_active',
                           'notes',
                           'outstanding_balance_toman',
                           'updated_at'),
 'CustomerDeliveryReport': ('cancelled_at',
                            'created_at',
                            'delivered_at',
                            'delivery_method',
                            'dispatched_at',
                            'id',
                            'order',
                            'shipment_number',
                            'status',
                            'tracking_code'),
 'CustomerDiscount': ('amount_toman',
                      'code',
                      'created_at',
                      'customer_id',
                      'description',
                      'discount_type',
                      'id',
                      'is_active',
                      'name',
                      'percentage',
                      'updated_at',
                      'valid_from',
                      'valid_until'),
 'CustomerFileReport': ('created_at',
                        'current_version_number',
                        'display_name',
                        'id',
                        'order',
                        'updated_at',
                        'versions'),
 'CustomerFileVersionReport': ('created_at',
                               'detected_format',
                               'original_filename',
                               'size_bytes',
                               'version_number'),
 'CustomerGroup': ('code',
                   'created_at',
                   'customer_count',
                   'description',
                   'id',
                   'is_active',
                   'name',
                   'updated_at'),
 'CustomerGroupSummary': ('code', 'id', 'name'),
 'CustomerInvoiceReport': ('adjustments_total_toman',
                           'currency',
                           'grand_total_toman',
                           'id',
                           'invoice_number',
                           'issued_at',
                           'order',
                           'outstanding_amount_toman',
                           'paid_amount_toman',
                           'receivable_status',
                           'subtotal_toman'),
 'CustomerNote': ('author_id',
                  'author_username',
                  'body',
                  'created_at',
                  'id',
                  'request_id',
                  'updated_at'),
 'CustomerOrderReport': ('adjustments_total_toman',
                         'cancelled_at',
                         'confirmed_at',
                         'created_at',
                         'currency',
                         'grand_total_toman',
                         'id',
                         'order_number',
                         'status',
                         'subtotal_toman'),
 'CustomerPaymentReport': ('amount_toman',
                           'confirmed_at',
                           'created_at',
                           'id',
                           'method',
                           'paid_at',
                           'payment_number',
                           'status'),
 'CustomerProfile': ('company_name',
                     'created_at',
                     'customer_type',
                     'customer_type_display',
                     'economic_code',
                     'email',
                     'first_name',
                     'group',
                     'id',
                     'last_name',
                     'national_id',
                     'phone_number',
                     'updated_at',
                     'username'),
 'CustomerQuoteReport': ('accepted_at',
                         'adjustments_total_toman',
                         'created_at',
                         'currency',
                         'grand_total_toman',
                         'id',
                         'quote_number',
                         'status',
                         'subtotal_toman',
                         'valid_from',
                         'valid_until'),
 'CustomerTag': ('created_at', 'id', 'label', 'updated_at'),
 'CustomerTicket': ('category',
                    'closed_at',
                    'created_at',
                    'description',
                    'id',
                    'order',
                    'priority',
                    'resolution_summary',
                    'status',
                    'subject',
                    'ticket_number',
                    'updated_at'),
 'CustomerTicketMessage': ('attachments',
                           'body',
                           'created_at',
                           'id',
                           'is_staff_reply',
                           'ticket'),
 'DataAccessLog': ('access_type',
                   'actor_id',
                   'created_at',
                   'entity_id',
                   'entity_type',
                   'id',
                   'ip_address',
                   'metadata',
                   'reason',
                   'request_id',
                   'system_actor'),
 'ModerationEvent': ('action',
                     'created_at',
                     'id',
                     'metadata',
                     'moderator',
                     'reason',
                     'reporter',
                     'request_id',
                     'target_id',
                     'target_type'),
 'Notification': ('body',
                  'created_at',
                  'event_type',
                  'id',
                  'payload',
                  'read_at',
                  'source_id',
                  'source_type',
                  'title'),
 'NotificationDelivery': ('attempt_count',
                          'channel',
                          'created_at',
                          'id',
                          'last_error_code',
                          'last_error_message',
                          'max_attempts',
                          'next_retry_at',
                          'notification',
                          'provider',
                          'provider_code',
                          'provider_message_id',
                          'rendered_body',
                          'rendered_subject',
                          'sent_at',
                          'status',
                          'updated_at'),
 'NotificationPreference': ('channel', 'event_type', 'id', 'is_enabled', 'updated_at'),
 'NotificationProvider': ('channel',
                          'code',
                          'created_at',
                          'id',
                          'is_active',
                          'is_default',
                          'name',
                          'notes',
                          'provider_kind',
                          'updated_at'),
 'NotificationReadAllResponse': ('marked_read',),
 'NotificationTemplate': ('body_template',
                          'channel',
                          'code',
                          'created_at',
                          'event_type',
                          'id',
                          'is_active',
                          'name',
                          'subject_template',
                          'updated_at'),
 'NotificationUnreadCount': ('unread_count',),
 'OrganizationRole': ('code', 'description', 'id', 'is_active', 'name'),
 'PaginatedAuditLogList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerActivityList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerAddressList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerContactList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerConversationList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerConversationMessageList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerDeliveryReportList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerDiscountList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerFileReportList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerGroupList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerInvoiceReportList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerNoteList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerOrderReportList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerPaymentReportList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerQuoteReportList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerTagList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerTicketList': ('count', 'next', 'previous', 'results'),
 'PaginatedCustomerTicketMessageList': ('count', 'next', 'previous', 'results'),
 'PaginatedDataAccessLogList': ('count', 'next', 'previous', 'results'),
 'PaginatedModerationEventList': ('count', 'next', 'previous', 'results'),
 'PaginatedNotificationDeliveryList': ('count', 'next', 'previous', 'results'),
 'PaginatedNotificationList': ('count', 'next', 'previous', 'results'),
 'PaginatedNotificationProviderList': ('count', 'next', 'previous', 'results'),
 'PaginatedNotificationTemplateList': ('count', 'next', 'previous', 'results'),
 'PaginatedOrganizationRoleList': ('count', 'next', 'previous', 'results'),
 'PaginatedReportExportJobList': ('count', 'next', 'previous', 'results'),
 'PaginatedSecurityEventList': ('count', 'next', 'previous', 'results'),
 'PaginatedSelfOrganizationList': ('count', 'next', 'previous', 'results'),
 'PaginatedSelfOrganizationMemberList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffConversationList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffConversationMessageList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffCustomerList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffOrganizationList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffOrganizationMemberList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffTicketList': ('count', 'next', 'previous', 'results'),
 'PaginatedStaffTicketMessageList': ('count', 'next', 'previous', 'results'),
 'ReportCatalogItem': ('code',
                       'default_range_days',
                       'description',
                       'max_range_days',
                       'required_permissions',
                       'title'),
 'ReportExportJob': ('checksum_sha256',
                     'completed_at',
                     'created_at',
                     'error_code',
                     'error_message',
                     'export_format',
                     'id',
                     'parameters',
                     'report_code',
                     'result_filename',
                     'size_bytes',
                     'started_at',
                     'status'),
 'SecurityEvent': ('actor_id',
                   'created_at',
                   'event_type',
                   'id',
                   'identifier',
                   'ip_address',
                   'metadata',
                   'outcome',
                   'path',
                   'request_id'),
 'SelfOrganization': ('address',
                      'created_at',
                      'email',
                      'id',
                      'is_active',
                      'legal_name',
                      'name',
                      'phone',
                      'updated_at'),
 'SelfOrganizationMember': ('created_at',
                            'customer_id',
                            'customer_name',
                            'id',
                            'is_active',
                            'organization_id',
                            'role_code',
                            'role_name'),
 'StaffConversation': ('assigned_to',
                       'closed_at',
                       'closed_by',
                       'conversation_number',
                       'created_at',
                       'created_by',
                       'customer',
                       'id',
                       'order',
                       'request_id',
                       'status',
                       'subject',
                       'updated_at'),
 'StaffConversationMessage': ('body',
                              'conversation',
                              'created_at',
                              'id',
                              'moderation_status',
                              'request_id',
                              'sender'),
 'StaffCustomer': ('address_count',
                   'company_name',
                   'created_at',
                   'customer_type',
                   'customer_type_display',
                   'economic_code',
                   'group',
                   'id',
                   'national_id',
                   'updated_at',
                   'user'),
 'StaffCustomerDetail': ('address_count',
                         'addresses',
                         'company_name',
                         'created_at',
                         'customer_type',
                         'customer_type_display',
                         'economic_code',
                         'group',
                         'id',
                         'national_id',
                         'updated_at',
                         'user'),
 'StaffCustomerUpdate': ('company_name',
                         'customer_type',
                         'economic_code',
                         'group',
                         'national_id',
                         'request_id'),
 'StaffOrganization': ('address',
                       'created_at',
                       'economic_code',
                       'email',
                       'id',
                       'is_active',
                       'legal_name',
                       'name',
                       'national_id',
                       'notes',
                       'phone',
                       'updated_at'),
 'StaffOrganizationMember': ('created_at',
                             'customer_id',
                             'customer_name',
                             'deactivated_at',
                             'id',
                             'is_active',
                             'organization_id',
                             'role',
                             'updated_at'),
 'StaffTicket': ('assigned_to',
                 'category',
                 'closed_at',
                 'closed_by',
                 'created_at',
                 'created_by',
                 'customer',
                 'description',
                 'id',
                 'order',
                 'priority',
                 'request_id',
                 'resolution_summary',
                 'status',
                 'subject',
                 'ticket_number',
                 'updated_at'),
 'StaffTicketMessage': ('attachments',
                        'author',
                        'body',
                        'created_at',
                        'id',
                        'is_internal_note',
                        'moderation_status',
                        'request_id',
                        'ticket'),
 'TicketAttachment': ('created_at',
                      'detected_format',
                      'id',
                      'original_filename',
                      'size_bytes'),
 'UserSummary': ('customer_id',
                 'email',
                 'first_name',
                 'id',
                 'is_staff',
                 'last_name',
                 'phone_number',
                 'username')}
ENUMS = {'CustomerDiscountTypeEnum': ('percentage', 'fixed_amount'),
 'CustomerGroupCodeEnum': ('normal',
                           'permanent',
                           'partner',
                           'wholesale',
                           'organizational'),
 'CustomerTypeEnum': ('individual', 'legal'),
 'NotificationChannelEnum': ('in_app', 'email', 'sms'),
 'NotificationDeliveryStatusEnum': ('pending',
                                    'processing',
                                    'sent',
                                    'failed',
                                    'skipped'),
 'NotificationEventTypeEnum': ('order_registered',
                               'quote_sent',
                               'payment_succeeded',
                               'payment_failed',
                               'file_revision_requested',
                               'file_approved',
                               'production_started',
                               'ready_for_delivery',
                               'shipment_dispatched',
                               'delivery_confirmed',
                               'support_request',
                               'payment_reminder',
                               'approval_reminder'),
 'NotificationProviderKindEnum': ('in_app_internal',
                                  'django_email',
                                  'configured_sms',
                                  'disabled'),
 'ReportExportFormatEnum': ('csv', 'xlsx', 'pdf'),
 'ReportExportStatusEnum': ('pending', 'processing', 'completed', 'failed'),
 'SecurityEventOutcomeEnum': ('success', 'failure', 'denied', 'rate_limited'),
 'SupportModerationActionEnum': ('reported',
                                 'hidden',
                                 'removed',
                                 'dismissed',
                                 'restored'),
 'SupportModerationStatusEnum': ('visible', 'hidden', 'removed'),
 'SupportModerationTargetTypeEnum': ('ticket_message', 'conversation_message'),
 'SupportTicketCategoryEnum': ('general',
                               'order',
                               'payment',
                               'file',
                               'delivery',
                               'product',
                               'technical',
                               'other'),
 'SupportTicketPriorityEnum': ('low', 'normal', 'high', 'urgent'),
 'SupportTicketStatusEnum': ('open', 'in_progress', 'closed')}


def _tag_for(path: str) -> str:
    if path.startswith("/api/v1/customers/me/organizations/"):
        return "organizations"
    for prefix in SPRINT8_PREFIXES:
        if path.startswith(prefix):
            return EXPECTED_TAGS[prefix]
    raise AssertionError(path)


def _load_sprint8_schema(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")
    paths = schema["paths"]
    sprint8_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(SPRINT8_PREFIXES)
    }
    return schema, sprint8_paths


def test_sprint8_openapi_paths_methods_security_and_parameters(api_client):
    schema, sprint8_paths = _load_sprint8_schema(api_client)

    assert set(sprint8_paths) == set(SPRINT8_PATHS)
    assert len(sprint8_paths) == 75
    assert not any(
        token in path
        for path in sprint8_paths
        for token in (
            "public",
            "guest",
            "signed-url",
            "storage-key",
            "password",
            "token",
        )
    )

    operation_count = 0
    mutation_count = 0
    delete_count = 0
    get_count = 0
    operation_ids: set[str] = set()
    for path, expected_methods in SPRINT8_PATHS.items():
        operations = sprint8_paths[path]
        actual_methods = {
            method for method in operations if method in HTTP_METHODS
        }
        assert actual_methods == expected_methods, path
        template_params = set(re.findall(r"{([^}]+)}", path))
        expected_path_params = PATH_PARAMETERS.get(path, {})
        assert set(expected_path_params) == template_params, path

        for method in actual_methods:
            operation = operations[method]
            key = (method, path)
            assert operation.get("tags") == [_tag_for(path)], key
            assert operation.get("security") == [
                {"jwtAuth": []},
                {"cookieAuth": []},
            ], key
            operation_id = operation.get("operationId")
            assert operation_id and operation_id not in operation_ids, key
            operation_ids.add(operation_id)

            parameters = operation.get("parameters", [])
            path_params = {
                parameter["name"]: parameter
                for parameter in parameters
                if parameter.get("in") == "path"
            }
            assert set(path_params) == template_params, key
            for name, expected_format in expected_path_params.items():
                parameter = path_params[name]
                assert parameter.get("required") is True, (key, name)
                assert parameter["schema"]["type"] == "string", (key, name)
                if expected_format is None:
                    assert "format" not in parameter["schema"], (key, name)
                else:
                    assert (
                        parameter["schema"].get("format") == expected_format
                    ), (key, name)

            query_params = [
                parameter["name"]
                for parameter in parameters
                if parameter.get("in") == "query"
            ]
            assert sorted(query_params) == QUERY_PARAMETERS.get(
                key, []
            ), key

            header_params = [
                parameter
                for parameter in parameters
                if parameter.get("in") == "header"
            ]
            if key == EXPORT_CREATE_KEY:
                assert len(header_params) == 1, key
                header = header_params[0]
                assert header["name"] == "Idempotency-Key"
                assert header.get("required") is True
                assert header["schema"] == {"type": "string"}
                assert "report export" in header.get("description", "").lower()
            else:
                assert header_params == [], key

            operation_count += 1
            if method in {"post", "put", "patch"}:
                mutation_count += 1
            elif method == "delete":
                delete_count += 1
            elif method == "get":
                get_count += 1

    assert operation_count == 117
    assert mutation_count == 42
    assert delete_count == 6
    assert get_count == 69
    assert len(operation_ids) == 117


def test_sprint8_openapi_request_and_response_schemas(api_client):
    schema, sprint8_paths = _load_sprint8_schema(api_client)

    covered_operations: set[tuple[str, str]] = set()
    mutation_keys: set[tuple[str, str]] = set()
    for path, expected_methods in SPRINT8_PATHS.items():
        for method in expected_methods:
            operation = sprint8_paths[path][method]
            key = (method, path)
            covered_operations.add(key)
            request_body = operation.get("requestBody")

            if method in {"post", "put", "patch"}:
                mutation_keys.add(key)
                if key in BODYLESS_MUTATIONS:
                    assert request_body is None, key
                else:
                    assert request_body is not None, key
                    content = request_body.get("content", {})
                    if key == ATTACHMENT_UPLOAD_KEY:
                        assert set(content) == {
                            "application/x-www-form-urlencoded",
                            "multipart/form-data",
                        }, key
                    else:
                        assert set(content) == {
                            "application/json",
                            "application/x-www-form-urlencoded",
                            "multipart/form-data",
                        }, key
                    expected_schema = MUTATION_SCHEMAS[key]
                    for content_type, body in content.items():
                        assert body["schema"] == {
                            "$ref": (
                                "#/components/schemas/"
                                f"{expected_schema}"
                            )
                        }, (key, content_type)
                    if method in {"post", "put"} and key != (
                        "post",
                        "/api/v1/notifications/admin/deliveries/{id}/retry/",
                    ):
                        assert request_body.get("required") is True, key
            else:
                assert request_body is None, key

            responses = operation["responses"]
            if key in RESPONSE_REFS:
                status_code, schema_name = RESPONSE_REFS[key]
                assert set(responses) == {status_code}, key
                assert responses[status_code]["content"] == {
                    "application/json": {
                        "schema": {
                            "$ref": f"#/components/schemas/{schema_name}"
                        }
                    }
                }, key
            elif key in ARRAY_RESPONSE_REFS:
                status_code, item_schema = ARRAY_RESPONSE_REFS[key]
                assert set(responses) == {status_code}, key
                assert responses[status_code]["content"] == {
                    "application/json": {
                        "schema": {
                            "type": "array",
                            "items": {
                                "$ref": (
                                    "#/components/schemas/"
                                    f"{item_schema}"
                                )
                            },
                        }
                    }
                }, key
            elif key in BINARY_RESPONSES:
                status_code, content_type = BINARY_RESPONSES[key]
                assert set(responses) == {status_code}, key
                assert responses[status_code]["content"] == {
                    content_type: {
                        "schema": {
                            "type": "string",
                            "format": "binary",
                        }
                    }
                }, key
            elif key in GENERIC_OBJECT_RESPONSES:
                assert set(responses) == {"200"}, key
                assert responses["200"]["content"] == {
                    "application/json": {
                        "schema": {
                            "type": "object",
                            "additionalProperties": {},
                        }
                    }
                }, key
            elif key in EXPORT_CREATE_RESPONSES:
                assert set(responses) == {"200", "201"}, key
                for status_code in ("200", "201"):
                    assert responses[status_code]["content"] == {
                        "application/json": {
                            "schema": {
                                "$ref": (
                                    "#/components/schemas/ReportExportJob"
                                )
                            }
                        }
                    }, (key, status_code)
            elif key in DELETE_RESPONSES:
                assert set(responses) == {"204"}, key
                assert "content" not in responses["204"], key
            else:
                raise AssertionError(f"Uncovered operation: {key}")

    assert covered_operations == mutation_keys | DELETE_RESPONSES | set(
        RESPONSE_REFS
    ) | set(ARRAY_RESPONSE_REFS) | set(BINARY_RESPONSES) | (
        GENERIC_OBJECT_RESPONSES | EXPORT_CREATE_RESPONSES
    )
    assert len(covered_operations) == 117
    assert len(mutation_keys) == 42

    assert BINARY_RESPONSES == {
        ("get", "/api/v1/reports/admin/exports/{id}/download/"): (
            "200",
            "text/csv",
        ),
        ("get", "/api/v1/support/attachments/{id}/download/"): (
            "200",
            "application/octet-stream",
        ),
    }
    assert ARRAY_RESPONSE_REFS == {
        ("get", "/api/v1/notifications/preferences/"): (
            "200",
            "NotificationPreference",
        ),
        ("get", "/api/v1/reports/admin/"): (
            "200",
            "ReportCatalogItem",
        ),
    }

    schemas = schema["components"]["schemas"]
    for name, (expected_fields, required_fields) in REQUEST_FIELDS.items():
        definition = schemas[name]
        properties = set(definition["properties"])
        assert properties == set(expected_fields), name
        assert set(definition.get("required", [])) == set(
            required_fields
        ), name
        assert not (REQUEST_FORBIDDEN_FIELDS & properties), name

    for name, expected_fields in RESPONSE_FIELDS.items():
        properties = set(schemas[name]["properties"])
        assert properties == set(expected_fields), name
        assert not (SENSITIVE_RESPONSE_FIELDS & properties), name

    upload = schemas["SupportAttachmentUploadRequest"]
    assert upload["properties"]["file"] == {
        "type": "string",
        "format": "binary",
    }
    assert upload["properties"]["file"]["format"] == "binary"
    assert schemas["ReportExportCreateRequest"]["properties"]["export_format"][
        "allOf"
    ] == [{"$ref": "#/components/schemas/ReportExportFormatEnum"}]
    assert schemas["ReportExportCreateRequest"]["properties"]["start_date"][
        "format"
    ] == "date"
    assert "status" not in schemas["ReportExportCreateRequest"]["properties"]
    assert set(schemas["ReportExportJob"]["properties"]) == set(
        RESPONSE_FIELDS["ReportExportJob"]
    )
    assert "Idempotency-Key" not in str(
        schemas["ReportExportCreateRequest"]
    )

    attachment = schemas["TicketAttachment"]
    assert set(attachment["properties"]) == {
        "id",
        "original_filename",
        "detected_format",
        "size_bytes",
        "created_at",
    }
    assert "storage_key" not in attachment["properties"]
    assert "checksum_sha256" not in attachment["properties"]
    assert schemas["CustomerTicketMessage"]["properties"]["attachments"][
        "items"
    ] == {"$ref": "#/components/schemas/TicketAttachment"}
    assert schemas["StaffTicketMessage"]["properties"]["attachments"][
        "items"
    ] == {"$ref": "#/components/schemas/TicketAttachment"}

    # Customer-facing serializers omit staff-only moderation/assignment data.
    assert not (
        {"assigned_to", "created_by", "closed_by", "request_id"}
        & set(schemas["CustomerTicket"]["properties"])
    )
    assert not (
        {
            "author",
            "is_internal_note",
            "moderation_status",
            "request_id",
        }
        & set(schemas["CustomerTicketMessage"]["properties"])
    )
    assert not (
        {"sender", "moderation_status", "request_id"}
        & set(schemas["CustomerConversationMessage"]["properties"])
    )
    assert not (
        {"assigned_to", "closed_by", "created_by", "request_id"}
        & set(schemas["CustomerConversation"]["properties"])
    )
    assert not (
        {"national_id", "economic_code"}
        & set(schemas["SelfOrganization"]["properties"])
    )

    for name, expected_values in ENUMS.items():
        assert set(schemas[name]["enum"]) == set(
            expected_values
        ), name

    for enum_name, expected in (
        (
            "NotificationChannelEnum",
            {"in_app", "email", "sms"},
        ),
        (
            "NotificationEventTypeEnum",
            {
                "order_registered",
                "quote_sent",
                "payment_succeeded",
                "payment_failed",
                "file_revision_requested",
                "file_approved",
                "production_started",
                "ready_for_delivery",
                "shipment_dispatched",
                "delivery_confirmed",
                "support_request",
                "payment_reminder",
                "approval_reminder",
            },
        ),
        (
            "NotificationDeliveryStatusEnum",
            {"pending", "processing", "sent", "failed", "skipped"},
        ),
        (
            "SupportTicketStatusEnum",
            {"open", "in_progress", "closed"},
        ),
        (
            "SupportTicketPriorityEnum",
            {"low", "normal", "high", "urgent"},
        ),
        (
            "SupportTicketCategoryEnum",
            {
                "general",
                "order",
                "payment",
                "file",
                "delivery",
                "product",
                "technical",
                "other",
            },
        ),
        (
            "SupportModerationStatusEnum",
            {"visible", "hidden", "removed"},
        ),
        (
            "SupportModerationActionEnum",
            {"reported", "hidden", "removed", "dismissed", "restored"},
        ),
        (
            "ReportExportFormatEnum",
            {"csv", "xlsx", "pdf"},
        ),
        (
            "ReportExportStatusEnum",
            {"pending", "processing", "completed", "failed"},
        ),
        (
            "CustomerDiscountTypeEnum",
            {"percentage", "fixed_amount"},
        ),
        (
            "SecurityEventOutcomeEnum",
            {"success", "failure", "denied", "rate_limited"},
        ),
    ):
        assert set(schemas[enum_name]["enum"]) == expected, enum_name

    # No private storage internals, secrets or credentials leak in schema.
    serialized = yaml.safe_dump(schema)
    for forbidden in (
        "storage_key",
        "password_hash",
        "token_hash",
        "PRIVATE_MEDIA_ROOT",
        "HMAC_SECRET",
        "provider_credentials",
        "gateway_api_key",
        "payment_gateway_secret",
        "sms_api_key",
        "cvv",
        "card_number",
    ):
        assert forbidden not in serialized, forbidden
