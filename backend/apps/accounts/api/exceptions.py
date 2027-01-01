from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException, PermissionDenied


class OTPCooldown(APIException):
    status_code = 429
    default_code = "otp_cooldown"

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(
            _("Please wait %(seconds)s seconds before requesting another code.")
            % {"seconds": retry_after}
        )


class OTPRateLimited(APIException):
    status_code = 429
    default_code = "otp_rate_limited"

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(
            _("Too many verification requests. Try again in %(seconds)s seconds.")
            % {"seconds": retry_after}
        )


class InvalidOTP(APIException):
    status_code = 400
    default_code = "invalid_otp"
    default_detail = _("The verification code is invalid or has expired.")


class OTPDeliveryUnavailable(APIException):
    status_code = 503
    default_code = "sms_unavailable"
    default_detail = _("Verification is temporarily unavailable.")


class OTPUnavailable(APIException):
    status_code = 400
    default_code = "otp_unavailable"
    default_detail = _("A verification code cannot be sent to this account.")


class StaffLoginRequired(PermissionDenied):
    default_code = "staff_login_required"
    default_detail = _("Staff accounts must use password plus OTP login.")


class AccountInactive(PermissionDenied):
    default_code = "account_inactive"
    default_detail = _("This account is inactive.")
