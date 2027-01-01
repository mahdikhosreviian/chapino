from django.urls import path

from .views import (
    OrganizationDetailView,
    OrganizationListCreateView,
    OrganizationMemberDetailView,
    OrganizationMemberListCreateView,
    OrganizationRoleListView,
    SelfOrganizationListView,
    SelfOrganizationMemberListView,
)

app_name = "organizations_api"

urlpatterns = [
    path("", OrganizationListCreateView.as_view(), name="staff-list-create"),
    path("roles/", OrganizationRoleListView.as_view(), name="staff-roles"),
    path("me/", SelfOrganizationListView.as_view(), name="self-list"),
    path(
        "me/<uuid:organization_pk>/members/",
        SelfOrganizationMemberListView.as_view(),
        name="self-members",
    ),
    path(
        "<uuid:pk>/",
        OrganizationDetailView.as_view(),
        name="staff-detail",
    ),
    path(
        "<uuid:organization_pk>/members/",
        OrganizationMemberListCreateView.as_view(),
        name="staff-member-list-create",
    ),
    path(
        "<uuid:organization_pk>/members/<uuid:pk>/",
        OrganizationMemberDetailView.as_view(),
        name="staff-member-detail",
    ),
]
