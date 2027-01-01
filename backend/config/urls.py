from django.contrib import admin
from django.urls import include, path

handler400 = "config.views.api_bad_request"
handler403 = "config.views.api_forbidden"
handler404 = "config.views.api_not_found"
handler500 = "config.views.api_server_error"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("config.api_urls")),
]
