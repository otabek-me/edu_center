import re

from rest_framework import serializers


class PhoneOTPRequestSerializer(serializers.Serializer):
    phone_number = serializers.RegexField(
        regex=re.compile(r"^\+[1-9]\d{7,14}$"),
        error_messages={"invalid": "Use international phone format, for example +998901234567."},
    )


class PhoneOTPVerifySerializer(PhoneOTPRequestSerializer):
    code = serializers.RegexField(regex=r"^\d{6}$")
