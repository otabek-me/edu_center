from decimal import Decimal

from rest_framework import serializers

from apps.academics.models import StudyGroup
from apps.billing.models import PaymentTransaction
from apps.billing.services import invoice_amount_paid, invoice_balance


class CourseInvoiceCreateSerializer(serializers.Serializer):
    group_id = serializers.IntegerField(min_value=1)


class AvailableCourseGroupSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_price = serializers.DecimalField(
        source="course.price",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    available_seats = serializers.SerializerMethodField()

    class Meta:
        model = StudyGroup
        fields = (
            "id",
            "name",
            "course_id",
            "course_name",
            "course_price",
            "start_date",
            "end_date",
            "capacity",
            "available_seats",
        )

    def get_available_seats(self, group):
        return group.capacity - group.occupied_count


class PaymentCreateSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(
        choices=(PaymentTransaction.Provider.PAYME, PaymentTransaction.Provider.CLICK)
    )
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
    )


class InvoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    currency = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    amount_paid = serializers.SerializerMethodField()
    balance_due = serializers.SerializerMethodField()

    def get_amount_paid(self, invoice):
        return invoice_amount_paid(invoice)

    def get_balance_due(self, invoice):
        return invoice_balance(invoice)
