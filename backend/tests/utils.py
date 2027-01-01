import re

from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.customers.models import Customer, CustomerGroup
from apps.notifications.sms.mock import MockSMSProvider


def extract_code(message_body: str) -> str:
    match = re.search(r"code:\s*(\d+)", message_body)
    assert match, f"OTP not found in message: {message_body!r}"
    return match.group(1)


def last_sms_code() -> str:
    assert MockSMSProvider.outbox, "No SMS was captured."
    return extract_code(MockSMSProvider.outbox[-1].body)


def request_customer_otp(api_client, phone_number: str = "09120000001"):
    response = api_client.post(
        "/api/v1/auth/customer/otp/request/",
        {"phone_number": phone_number},
        format="json",
    )
    return response


def customer_otp_login(api_client, phone_number: str = "09120000001"):
    challenge_response = request_customer_otp(api_client, phone_number)
    assert challenge_response.status_code == 202, challenge_response.content
    challenge_id = challenge_response.json()["challenge_id"]
    code = last_sms_code()
    return api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": challenge_id, "code": code},
        format="json",
    )


def create_customer(
    phone_number: str = "09120000001",
    *,
    username: str | None = None,
    **customer_fields,
) -> Customer:
    user = User.objects.create_user(
        username=username or f"customer_{phone_number}",
        phone_number=phone_number,
    )
    group = CustomerGroup.objects.filter(code="normal").first()
    return Customer.objects.create(
        user=user,
        group=group,
        **customer_fields,
    )


def create_staff(
    username: str = "staff-1",
    *,
    password: str = "StrongPass123!",
    phone_number: str | None = "09121000001",
    is_staff: bool = True,
    is_active: bool = True,
) -> User:
    return User.objects.create_user(
        username=username,
        password=password,
        phone_number=phone_number,
        is_staff=is_staff,
        is_active=is_active,
    )


def authenticate(api_client, user: User) -> str:
    access = str(RefreshToken.for_user(user).access_token)
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return access
