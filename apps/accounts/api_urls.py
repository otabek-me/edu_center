from django.urls import path

from apps.accounts.api import CurrentUserView, PhoneOTPRequestView, PhoneOTPVerifyView

app_name = "accounts_api"

urlpatterns = [
    path("me/", CurrentUserView.as_view(), name="current-user"),
    path("phone/otp/request/", PhoneOTPRequestView.as_view(), name="phone-otp-request"),
    path("phone/otp/verify/", PhoneOTPVerifyView.as_view(), name="phone-otp-verify"),
]
