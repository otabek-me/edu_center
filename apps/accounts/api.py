from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.serializers import (
    PhoneOTPRequestSerializer,
    PhoneOTPVerifySerializer,
)
from apps.accounts.services.otp import (
    InvalidOTP,
    OTPRateLimited,
    request_phone_otp,
    verify_phone_otp,
)
from apps.audit.models import AuditEvent
from apps.audit.services import record_auth_event


class CurrentUserView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        user = request.user
        return Response(
            {
                "id": user.pk,
                "email": user.email,
                "full_name": user.full_name,
                "phone_number": user.phone_number,
                "role": user.role,
                "status": user.status,
            }
        )


class PhoneOTPRequestView(APIView):
    permission_classes = ()
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "otp_request"

    def post(self, request):
        serializer = PhoneOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            request_phone_otp(
                serializer.validated_data["phone_number"],
                request.META.get("REMOTE_ADDR"),
            )
        except OTPRateLimited as error:
            raise Throttled(detail=str(error)) from error
        record_auth_event(AuditEvent.EventType.OTP_SENT, request)
        return Response(
            {"detail": "Agar raqam ro‘yxatdan o‘tgan bo‘lsa, tasdiqlash kodi yuborildi."},
            status=202,
        )


class PhoneOTPVerifyView(APIView):
    permission_classes = ()
    authentication_classes = ()
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "otp_verify"

    def post(self, request):
        serializer = PhoneOTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = verify_phone_otp(
                serializer.validated_data["phone_number"],
                serializer.validated_data["code"],
            )
        except InvalidOTP as error:
            record_auth_event(AuditEvent.EventType.OTP_FAILURE, request)
            raise ValidationError({"code": str(error)}) from error
        except OTPRateLimited as error:
            raise Throttled(detail=str(error)) from error
        if user is None:
            record_auth_event(AuditEvent.EventType.OTP_SUCCESS, request)
            return Response(
                {"detail": "Telefon tasdiqlandi; hisob faollashtirilishi kutilmoqda."},
                status=202,
            )
        record_auth_event(AuditEvent.EventType.OTP_SUCCESS, request, user=user)
        refresh = RefreshToken.for_user(user)
        return Response({"refresh": str(refresh), "access": str(refresh.access_token)})
