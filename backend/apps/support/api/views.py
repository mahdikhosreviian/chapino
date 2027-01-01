"""Support ticket, conversation, attachment and moderation API endpoints."""

from __future__ import annotations

import ipaddress

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import (
    HasCustomerProfile,
    HasExplicitPermissions,
)
from apps.common.api.throttling import MethodScopedRateThrottle
from apps.support import constants, selectors
from apps.support import services
from apps.support.api.exceptions import call_support_service
from apps.support.api.serializers import (
    ConversationCreateSerializer,
    ConversationMessageCreateSerializer,
    ConversationUpdateSerializer,
    CustomerConversationMessageSerializer,
    CustomerConversationSerializer,
    CustomerTicketMessageSerializer,
    CustomerTicketSerializer,
    ModerationActionCreateSerializer,
    ModerationEventSerializer,
    ModerationReportCreateSerializer,
    StaffConversationMessageSerializer,
    StaffConversationSerializer,
    StaffTicketMessageSerializer,
    StaffTicketSerializer,
    SupportAttachmentUploadSerializer,
    TicketAttachmentSerializer,
    TicketCreateSerializer,
    TicketMessageCreateSerializer,
    TicketUpdateSerializer,
)
from apps.support.models import (
    Conversation,
    ConversationMessage,
    ModerationEvent,
    SupportTicket,
    TicketMessage,
)

SELF_PERMISSIONS = [IsAuthenticated, HasCustomerProfile]
STAFF_PERMISSIONS = [HasExplicitPermissions]
PERMS = constants.SUPPORT_PERMISSIONS
TAG = "support"


def _body(serializer):
    data = dict(serializer.validated_data)
    request_id = str(data.pop("request_id", "") or "")
    return data, request_id


def _client_ip(request):
    value = request.META.get("REMOTE_ADDR")
    if not value:
        return None
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return None
    return value


def _request_id(request) -> str:
    return str(getattr(request, "request_id", "") or "")


# --- Customer tickets --------------------------------------------------------


@extend_schema(tags=[TAG])
class CustomerTicketListCreateView(generics.ListAPIView):
    serializer_class = CustomerTicketSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "POST": "support_write"}
    search_fields = ["ticket_number", "subject"]
    ordering_fields = ["created_at", "updated_at", "priority", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupportTicket.objects.none()
        return selectors.customer_tickets_queryset(
            self.request.user.customer_profile, self.request.query_params
        )

    @extend_schema(
        request=TicketCreateSerializer,
        responses={201: CustomerTicketSerializer},
    )
    def post(self, request):
        serializer = TicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        ticket = call_support_service(
            services.create_ticket,
            actor=request.user,
            data=data,
            request_id=request_id,
        )
        return Response(
            CustomerTicketSerializer(ticket).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[TAG])
class CustomerTicketDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerTicketSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "support_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupportTicket.objects.none()
        return selectors.customer_ticket_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerTicketMessageListCreateView(generics.ListAPIView):
    serializer_class = CustomerTicketMessageSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "POST": "support_write"}
    ordering = ["created_at"]
    queryset = TicketMessage.objects.none()

    def get_ticket(self):
        return get_object_or_404(
            selectors.customer_ticket_queryset(
                self.request.user.customer_profile
            ),
            pk=self.kwargs["ticket_pk"],
        )

    def list(self, request, *args, **kwargs):
        ticket = self.get_ticket()
        queryset = selectors.customer_ticket_messages_queryset(ticket)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset, many=True
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @extend_schema(
        request=TicketMessageCreateSerializer,
        responses={201: CustomerTicketMessageSerializer},
    )
    def post(self, request, *args, **kwargs):
        ticket = self.get_ticket()
        serializer = TicketMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        message = call_support_service(
            services.add_ticket_message,
            actor=request.user,
            ticket_id=ticket.id,
            body=data["body"],
            is_internal_note=data.get("is_internal_note", False),
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        return Response(
            CustomerTicketMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )


# --- Customer conversations --------------------------------------------------


@extend_schema(tags=[TAG])
class CustomerConversationListCreateView(generics.ListAPIView):
    serializer_class = CustomerConversationSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "POST": "support_write"}
    search_fields = ["conversation_number", "subject"]
    ordering_fields = ["created_at", "updated_at", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        return selectors.customer_conversations_queryset(
            self.request.user.customer_profile, self.request.query_params
        )

    @extend_schema(
        request=ConversationCreateSerializer,
        responses={201: CustomerConversationSerializer},
    )
    def post(self, request):
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        conversation = call_support_service(
            services.create_conversation,
            actor=request.user,
            data=data,
            request_id=request_id,
        )
        return Response(
            CustomerConversationSerializer(conversation).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[TAG])
class CustomerConversationDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerConversationSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_scope = "support_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        return selectors.customer_conversation_queryset(
            self.request.user.customer_profile
        )


@extend_schema(tags=[TAG])
class CustomerConversationMessageListCreateView(generics.ListAPIView):
    serializer_class = CustomerConversationMessageSerializer
    permission_classes = SELF_PERMISSIONS
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "POST": "support_write"}
    ordering = ["created_at"]
    queryset = ConversationMessage.objects.none()

    def get_conversation(self):
        return get_object_or_404(
            selectors.customer_conversation_queryset(
                self.request.user.customer_profile
            ),
            pk=self.kwargs["conversation_pk"],
        )

    def list(self, request, *args, **kwargs):
        conversation = self.get_conversation()
        queryset = selectors.customer_conversation_messages_queryset(
            conversation
        )
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset, many=True
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @extend_schema(
        request=ConversationMessageCreateSerializer,
        responses={201: CustomerConversationMessageSerializer},
    )
    def post(self, request, *args, **kwargs):
        conversation = self.get_conversation()
        serializer = ConversationMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        message = call_support_service(
            services.add_conversation_message,
            actor=request.user,
            conversation_id=conversation.id,
            body=data["body"],
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        return Response(
            CustomerConversationMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )


# --- Shared attachments ------------------------------------------------------


@extend_schema(tags=[TAG])
class SupportAttachmentUploadView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "support_upload"
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request=SupportAttachmentUploadSerializer,
        responses={201: TicketAttachmentSerializer},
    )
    def post(self, request, pk):
        serializer = SupportAttachmentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        attachment = call_support_service(
            services.add_ticket_attachment,
            actor=request.user,
            message_id=pk,
            uploaded_file=data["file"],
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        return Response(
            TicketAttachmentSerializer(attachment).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[TAG])
class SupportAttachmentDownloadView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "support_read"

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        attachment, handle = call_support_service(
            services.download_ticket_attachment,
            actor=request.user,
            attachment_id=pk,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
        )
        response = FileResponse(
            handle,
            as_attachment=True,
            filename=attachment.original_filename,
            content_type="application/octet-stream",
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "no-store"
        return response


# --- Reports / moderation (user reporting) ----------------------------------


@extend_schema(tags=[TAG])
class SupportModerationReportCreateView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "support_write"

    @extend_schema(
        request=ModerationReportCreateSerializer,
        responses={201: ModerationEventSerializer},
    )
    def post(self, request):
        serializer = ModerationReportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        event = call_support_service(
            services.report_content,
            actor=request.user,
            target_type=data["target_type"],
            target_id=data["target_id"],
            reason=data["reason"],
            request_id=request_id,
        )
        return Response(
            ModerationEventSerializer(event).data,
            status=status.HTTP_201_CREATED,
        )


# --- Staff tickets -----------------------------------------------------------


@extend_schema(tags=[TAG])
class StaffTicketListView(generics.ListAPIView):
    serializer_class = StaffTicketSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions = [PERMS["view_ticket"]]
    throttle_scope = "support_read"
    search_fields = ["ticket_number", "subject"]
    ordering_fields = ["created_at", "updated_at", "priority", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupportTicket.objects.none()
        return selectors.staff_tickets_queryset(self.request.query_params)


@extend_schema(tags=[TAG])
class StaffTicketDetailView(generics.RetrieveAPIView):
    serializer_class = StaffTicketSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_ticket"],
        "PATCH": PERMS["change_ticket"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "PATCH": "support_write"}
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupportTicket.objects.none()
        return selectors.staff_tickets_queryset()

    def retrieve(self, request, *args, **kwargs):
        ticket = self.get_object()
        call_support_service(
            services.record_staff_ticket_access,
            actor=request.user,
            ticket_id=ticket.id,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
            metadata={"view": "detail"},
        )
        return Response(self.get_serializer(ticket).data)

    @extend_schema(
        request=TicketUpdateSerializer,
        responses={200: StaffTicketSerializer},
    )
    def patch(self, request, pk):
        serializer = TicketUpdateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        ticket = call_support_service(
            services.update_ticket,
            actor=request.user,
            ticket_id=pk,
            updates=data,
            request_id=request_id,
        )
        ticket = selectors.staff_tickets_queryset().get(pk=ticket.pk)
        return Response(StaffTicketSerializer(ticket).data)


@extend_schema(tags=[TAG])
class StaffTicketMessageListCreateView(generics.ListAPIView):
    serializer_class = StaffTicketMessageSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": PERMS["view_message"],
        "POST": PERMS["add_message"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "POST": "support_write"}
    ordering = ["created_at"]
    queryset = TicketMessage.objects.none()

    def get_ticket(self):
        return get_object_or_404(
            selectors.staff_tickets_queryset(), pk=self.kwargs["ticket_pk"]
        )

    def list(self, request, *args, **kwargs):
        ticket = self.get_ticket()
        call_support_service(
            services.record_staff_ticket_access,
            actor=request.user,
            ticket_id=ticket.id,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
            metadata={"view": "messages"},
        )
        queryset = selectors.staff_ticket_messages_queryset(ticket)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset, many=True
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @extend_schema(
        request=TicketMessageCreateSerializer,
        responses={201: StaffTicketMessageSerializer},
    )
    def post(self, request, *args, **kwargs):
        ticket = self.get_ticket()
        serializer = TicketMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        message = call_support_service(
            services.add_ticket_message,
            actor=request.user,
            ticket_id=ticket.id,
            body=data["body"],
            is_internal_note=data.get("is_internal_note", False),
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        return Response(
            StaffTicketMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )


# --- Staff conversations -----------------------------------------------------


CONVERSATION_STAFF_PERMS = (
    PERMS["view_conversation"],
    PERMS["access_private_conversation"],
)


@extend_schema(tags=[TAG])
class StaffConversationListView(generics.ListAPIView):
    serializer_class = StaffConversationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions = CONVERSATION_STAFF_PERMS
    throttle_scope = "support_read"
    search_fields = ["conversation_number", "subject"]
    ordering_fields = ["created_at", "updated_at", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        return selectors.staff_conversations_queryset(
            self.request.query_params
        )


@extend_schema(tags=[TAG])
class StaffConversationDetailView(generics.RetrieveAPIView):
    serializer_class = StaffConversationSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": CONVERSATION_STAFF_PERMS,
        "PATCH": CONVERSATION_STAFF_PERMS + (PERMS["change_conversation"],),
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "PATCH": "support_write"}
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        return selectors.staff_conversations_queryset()

    def retrieve(self, request, *args, **kwargs):
        conversation = self.get_object()
        call_support_service(
            services.record_staff_conversation_access,
            actor=request.user,
            conversation_id=conversation.id,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
            metadata={"view": "detail"},
        )
        return Response(self.get_serializer(conversation).data)

    @extend_schema(
        request=ConversationUpdateSerializer,
        responses={200: StaffConversationSerializer},
    )
    def patch(self, request, pk):
        serializer = ConversationUpdateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        conversation = call_support_service(
            services.update_conversation,
            actor=request.user,
            conversation_id=pk,
            updates=data,
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        conversation = selectors.staff_conversations_queryset().get(
            pk=conversation.pk
        )
        return Response(StaffConversationSerializer(conversation).data)


@extend_schema(tags=[TAG])
class StaffConversationMessageListCreateView(generics.ListAPIView):
    serializer_class = StaffConversationMessageSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions_by_method = {
        "GET": CONVERSATION_STAFF_PERMS,
        "POST": CONVERSATION_STAFF_PERMS
        + (PERMS["add_conversation_message"],),
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "support_read"
    method_throttle_scopes = {"GET": "support_read", "POST": "support_write"}
    ordering = ["created_at"]
    queryset = ConversationMessage.objects.none()

    def get_conversation(self):
        return get_object_or_404(
            selectors.staff_conversations_queryset(),
            pk=self.kwargs["conversation_pk"],
        )

    def list(self, request, *args, **kwargs):
        conversation = self.get_conversation()
        call_support_service(
            services.record_staff_conversation_access,
            actor=request.user,
            conversation_id=conversation.id,
            request_id=_request_id(request),
            ip_address=_client_ip(request),
            metadata={"view": "messages"},
        )
        queryset = selectors.staff_conversation_messages_queryset(conversation)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset, many=True
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @extend_schema(
        request=ConversationMessageCreateSerializer,
        responses={201: StaffConversationMessageSerializer},
    )
    def post(self, request, *args, **kwargs):
        conversation = self.get_conversation()
        serializer = ConversationMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        message = call_support_service(
            services.add_conversation_message,
            actor=request.user,
            conversation_id=conversation.id,
            body=data["body"],
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        return Response(
            StaffConversationMessageSerializer(message).data,
            status=status.HTTP_201_CREATED,
        )


# --- Staff moderation --------------------------------------------------------


@extend_schema(tags=[TAG])
class StaffModerationEventListView(generics.ListAPIView):
    serializer_class = ModerationEventSerializer
    permission_classes = STAFF_PERMISSIONS
    required_permissions = [PERMS["moderate_content"]]
    throttle_scope = "support_read"
    ordering_fields = ["created_at", "action", "target_type"]
    ordering = ["-created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ModerationEvent.objects.none()
        return selectors.moderation_events_queryset(self.request.query_params)


@extend_schema(tags=[TAG])
class StaffModerationActionCreateView(APIView):
    permission_classes = STAFF_PERMISSIONS
    required_permissions = [PERMS["moderate_content"]]
    throttle_scope = "support_moderation"

    @extend_schema(
        request=ModerationActionCreateSerializer,
        responses={201: ModerationEventSerializer},
    )
    def post(self, request):
        serializer = ModerationActionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        event = call_support_service(
            services.moderate_content,
            actor=request.user,
            target_type=data["target_type"],
            target_id=data["target_id"],
            action=data["action"],
            reason=data["reason"],
            request_id=request_id,
            ip_address=_client_ip(request),
        )
        return Response(
            ModerationEventSerializer(event).data,
            status=status.HTTP_201_CREATED,
        )
