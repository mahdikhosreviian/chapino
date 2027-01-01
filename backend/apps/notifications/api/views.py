"""Notification endpoints: own inbox/preferences and permission-gated staff admin."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.api.permissions import HasExplicitPermissions
from apps.common.api.throttling import MethodScopedRateThrottle
from apps.notifications import constants, selectors
from apps.notifications import services
from apps.notifications.api.exceptions import call_notification_service
from apps.notifications.api.serializers import (
    NotificationDeliverySerializer,
    NotificationPreferenceSerializer,
    NotificationPreferenceUpdateSerializer,
    NotificationProviderCreateSerializer,
    NotificationProviderSerializer,
    NotificationProviderUpdateSerializer,
    NotificationReadAllResponseSerializer,
    NotificationRetrySerializer,
    NotificationSerializer,
    NotificationTemplateCreateSerializer,
    NotificationTemplateSerializer,
    NotificationTemplateUpdateSerializer,
    NotificationUnreadCountSerializer,
)
from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationProvider,
    NotificationTemplate,
)

TAG = "notifications"
PERMS = constants.NOTIFICATION_PERMISSIONS


def _body(serializer):
    data = dict(serializer.validated_data)
    request_id = str(data.pop("request_id", "") or "")
    return data, request_id


class OwnNotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    throttle_scope = "notifications_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return selectors.own_notifications_queryset(
            self.request.user, self.request.query_params
        )


class OwnNotificationDetailView(generics.RetrieveAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]
    throttle_scope = "notifications_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return Notification.objects.filter(recipient=self.request.user)


class OwnNotificationReadView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "notifications_write"

    @extend_schema(
        tags=[TAG],
        request=None,
        responses={200: NotificationSerializer},
    )
    def post(self, request, pk):
        notification = call_notification_service(
            services.mark_notification_read,
            actor=request.user,
            notification_id=pk,
        )
        return Response(NotificationSerializer(notification).data)


class OwnNotificationReadAllView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "notifications_write"

    @extend_schema(
        tags=[TAG],
        request=None,
        responses={200: NotificationReadAllResponseSerializer},
    )
    def post(self, request):
        count = call_notification_service(
            services.mark_all_read, actor=request.user
        )
        return Response({"marked_read": count})


class OwnNotificationUnreadCountView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "notifications_read"

    @extend_schema(
        tags=[TAG],
        responses={200: NotificationUnreadCountSerializer},
    )
    def get(self, request):
        count = selectors.unread_notification_count(request.user)
        return Response({"unread_count": count})


class OwnPreferenceListView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "notifications_read"
    method_throttle_scopes = {
        "GET": "notifications_read",
        "POST": "notifications_write",
        "PUT": "notifications_write",
    }

    @extend_schema(
        tags=[TAG],
        responses={200: NotificationPreferenceSerializer(many=True)},
    )
    def get(self, request):
        queryset = selectors.own_preferences_queryset(request.user)
        return Response(NotificationPreferenceSerializer(queryset, many=True).data)

    def _set(self, request):
        serializer = NotificationPreferenceUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        preference = call_notification_service(
            services.set_preference,
            actor=request.user,
            channel=data["channel"],
            event_type=data.get("event_type", ""),
            is_enabled=data["is_enabled"],
            request_id=request_id,
        )
        return Response(
            NotificationPreferenceSerializer(preference).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=[TAG],
        request=NotificationPreferenceUpdateSerializer,
        responses={200: NotificationPreferenceSerializer},
    )
    def post(self, request):
        return self._set(request)

    @extend_schema(
        tags=[TAG],
        request=NotificationPreferenceUpdateSerializer,
        responses={200: NotificationPreferenceSerializer},
    )
    def put(self, request):
        return self._set(request)


# --- Staff admin -------------------------------------------------------------


@extend_schema(tags=[TAG])
class StaffTemplateListCreateView(generics.ListAPIView):
    serializer_class = NotificationTemplateSerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions_by_method = {
        "GET": PERMS["view_template"],
        "POST": PERMS["add_template"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "notifications_read"
    method_throttle_scopes = {
        "GET": "notifications_read",
        "POST": "notifications_write",
    }

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationTemplate.objects.none()
        return selectors.templates_queryset(self.request.query_params)

    @extend_schema(
        request=NotificationTemplateCreateSerializer,
        responses={201: NotificationTemplateSerializer},
    )
    def post(self, request):
        serializer = NotificationTemplateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        template = call_notification_service(
            services.create_template,
            actor=request.user,
            data=data,
            request_id=request_id,
        )
        return Response(
            NotificationTemplateSerializer(template).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[TAG])
class StaffTemplateDetailView(generics.RetrieveAPIView):
    serializer_class = NotificationTemplateSerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions_by_method = {
        "GET": PERMS["view_template"],
        "PATCH": PERMS["change_template"],
        "DELETE": PERMS["delete_template"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "notifications_read"
    method_throttle_scopes = {
        "GET": "notifications_read",
        "PATCH": "notifications_write",
        "DELETE": "notifications_write",
    }
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationTemplate.objects.none()
        return NotificationTemplate.objects.all()

    @extend_schema(
        request=NotificationTemplateUpdateSerializer,
        responses={200: NotificationTemplateSerializer},
    )
    def patch(self, request, pk):
        serializer = NotificationTemplateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        template = call_notification_service(
            services.update_template,
            actor=request.user,
            template_id=pk,
            data=data,
            request_id=request_id,
        )
        return Response(NotificationTemplateSerializer(template).data)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request, pk):
        call_notification_service(
            services.delete_template,
            actor=request.user,
            template_id=pk,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=[TAG])
class StaffProviderListCreateView(generics.ListAPIView):
    serializer_class = NotificationProviderSerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions_by_method = {
        "GET": PERMS["view_provider"],
        "POST": PERMS["manage_provider"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "notifications_read"
    method_throttle_scopes = {
        "GET": "notifications_read",
        "POST": "notifications_write",
    }

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationProvider.objects.none()
        return selectors.providers_queryset(self.request.query_params)

    @extend_schema(
        request=NotificationProviderCreateSerializer,
        responses={201: NotificationProviderSerializer},
    )
    def post(self, request):
        serializer = NotificationProviderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        provider = call_notification_service(
            services.create_provider,
            actor=request.user,
            data=data,
            request_id=request_id,
        )
        return Response(
            NotificationProviderSerializer(provider).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=[TAG])
class StaffProviderDetailView(generics.RetrieveAPIView):
    serializer_class = NotificationProviderSerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions_by_method = {
        "GET": PERMS["view_provider"],
        "PATCH": PERMS["manage_provider"],
    }
    throttle_classes = [MethodScopedRateThrottle]
    throttle_scope = "notifications_read"
    method_throttle_scopes = {
        "GET": "notifications_read",
        "PATCH": "notifications_write",
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationProvider.objects.none()
        return NotificationProvider.objects.all()

    @extend_schema(
        request=NotificationProviderUpdateSerializer,
        responses={200: NotificationProviderSerializer},
    )
    def patch(self, request, pk):
        serializer = NotificationProviderUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data, request_id = _body(serializer)
        provider = call_notification_service(
            services.update_provider,
            actor=request.user,
            provider_id=pk,
            data=data,
            request_id=request_id,
        )
        return Response(NotificationProviderSerializer(provider).data)


@extend_schema(tags=[TAG])
class StaffDeliveryListView(generics.ListAPIView):
    serializer_class = NotificationDeliverySerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["view_delivery"]]
    throttle_scope = "notifications_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationDelivery.objects.none()
        return selectors.deliveries_queryset(self.request.query_params)


@extend_schema(tags=[TAG])
class StaffDeliveryDetailView(generics.RetrieveAPIView):
    serializer_class = NotificationDeliverySerializer
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["view_delivery"]]
    throttle_scope = "notifications_read"

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationDelivery.objects.none()
        return selectors.deliveries_queryset()


@extend_schema(tags=[TAG])
class StaffDeliveryRetryView(APIView):
    permission_classes = [HasExplicitPermissions]
    required_permissions = [PERMS["retry_delivery"]]
    throttle_scope = "notifications_retry"

    @extend_schema(
        request=NotificationRetrySerializer,
        responses={200: NotificationDeliverySerializer},
    )
    def post(self, request, pk):
        serializer = NotificationRetrySerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        _data, request_id = _body(serializer)
        delivery = call_notification_service(
            services.retry_delivery,
            actor=request.user,
            delivery_id=pk,
            request_id=request_id,
        )
        return Response(
            NotificationDeliverySerializer(
                selectors.deliveries_queryset().get(pk=delivery.pk)
            ).data
        )
