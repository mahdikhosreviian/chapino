from django.urls import path

from .health import LiveView, ReadyView
from .root import ApiRootView

app_name = "api_v1"

urlpatterns = [
    path("", ApiRootView.as_view(), name="root"),
    path("health/live/", LiveView.as_view(), name="health-live"),
    path("health/ready/", ReadyView.as_view(), name="health-ready"),
]
