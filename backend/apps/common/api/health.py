import logging

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import StatusSerializer

logger = logging.getLogger("chapino.health")


class LiveView(APIView):
    """Liveness: process is running. Does not touch dependencies."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(tags=["health"], responses={200: StatusSerializer})
    def get(self, request):
        return Response({"status": "ok"})


class ReadyView(APIView):
    """Readiness: required dependencies are usable.

    Database connectivity is always checked. Cache/Redis connectivity is
    checked only when HEALTH_CHECK_CACHE is enabled.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(
        tags=["health"],
        responses={
            200: StatusSerializer,
            503: StatusSerializer,
        },
    )
    def get(self, request):
        if not self._database_ok() or not self._cache_ok():
            return Response(
                {"status": "unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"status": "ok"})

    @staticmethod
    def _database_ok() -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            return True
        except DatabaseError:
            logger.error(
                "health.database_check_failed",
                extra={"event": "health.database_check_failed"},
            )
            return False

    @staticmethod
    def _cache_ok() -> bool:
        if not settings.HEALTH_CHECK_CACHE:
            return True
        try:
            cache.get("health:ready")
            return True
        except Exception:
            logger.error(
                "health.cache_check_failed",
                extra={"event": "health.cache_check_failed"},
            )
            return False
