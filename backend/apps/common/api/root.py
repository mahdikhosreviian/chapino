from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import ApiRootSerializer


class ApiRootView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(tags=["meta"], responses={200: ApiRootSerializer})
    def get(self, request):
        return Response(
            {
                "name": "Chapino API",
                "version": "v1",
                "status": "ok",
            }
        )
