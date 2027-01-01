from django.urls import path

from .views import (
    CustomerOTPRequestView,
    CustomerOTPVerifyView,
    LogoutAllView,
    LogoutView,
    RefreshTokenView,
    StaffLoginView,
    StaffOTPVerifyView,
)

app_name = "accounts_auth"

urlpatterns = [
    path(
        "customer/otp/request/",
        CustomerOTPRequestView.as_view(),
        name="customer-otp-request",
    ),
    path(
        "customer/otp/verify/",
        CustomerOTPVerifyView.as_view(),
        name="customer-otp-verify",
    ),
    path("staff/login/", StaffLoginView.as_view(), name="staff-login"),
    path(
        "staff/otp/verify/",
        StaffOTPVerifyView.as_view(),
        name="staff-otp-verify",
    ),
    path("token/refresh/", RefreshTokenView.as_view(), name="token-refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("logout-all/", LogoutAllView.as_view(), name="logout-all"),
]
