import json

from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import Enrollment, StudyGroup
from apps.accounts.permissions import IsApprovedStudent
from apps.billing.models import Invoice
from apps.billing.protocols import (
    _payme_error,
    process_click_complete,
    process_click_prepare,
    process_payme_request,
)
from apps.billing.providers import (
    build_checkout,
    valid_payme_authorization,
    validate_checkout_configuration,
)
from apps.billing.serializers import (
    AvailableCourseGroupSerializer,
    CourseInvoiceCreateSerializer,
    InvoiceSerializer,
    PaymentCreateSerializer,
)
from apps.billing.services import (
    BillingError,
    create_competition_invoice,
    create_course_invoice,
    create_payment_attempt,
)


def _student_invoice_queryset(user):
    return Invoice.objects.filter(
        Q(enrollment__student__user=user) | Q(competition_registration__student__user=user)
    ).select_related(
        "enrollment__student__user",
        "competition_registration__student__user",
    )


class CourseInvoiceCreateView(APIView):
    permission_classes = (IsApprovedStudent,)

    def post(self, request):
        serializer = CourseInvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            invoice, created = create_course_invoice(
                serializer.validated_data["group_id"],
                request.user,
            )
        except BillingError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(
            {"invoice": InvoiceSerializer(invoice).data, "created": created},
            status=201 if created else 200,
        )


class AvailableCourseGroupsView(APIView):
    permission_classes = (IsApprovedStudent,)

    def get(self, request):
        groups = (
            StudyGroup.objects.filter(
                is_active=True,
                status__in=(StudyGroup.Status.PLANNED, StudyGroup.Status.ACTIVE),
                course__is_active=True,
                course__status="published",
                course__price__gt=0,
            )
            .annotate(
                occupied_count=Count(
                    "enrollments",
                    filter=Q(
                        enrollments__status__in=(
                            Enrollment.Status.ACTIVE,
                            Enrollment.Status.PENDING,
                        )
                    ),
                )
            )
            .filter(occupied_count__lt=F("capacity"))
            .select_related("course")
        )
        return Response(AvailableCourseGroupSerializer(groups, many=True).data)


class CompetitionInvoiceCreateView(APIView):
    permission_classes = (IsApprovedStudent,)

    def post(self, request, competition_id):
        try:
            invoice, created = create_competition_invoice(competition_id, request.user)
        except BillingError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(
            {
                "invoice": InvoiceSerializer(invoice).data,
                "registration_id": invoice.competition_registration_id,
                "created": created,
            },
            status=201 if created else 200,
        )


class InvoiceDetailView(APIView):
    permission_classes = (IsApprovedStudent,)

    def get(self, request, invoice_id):
        invoice = get_object_or_404(_student_invoice_queryset(request.user), pk=invoice_id)
        return Response(InvoiceSerializer(invoice).data)


class PaymentCreateView(APIView):
    permission_classes = (IsApprovedStudent,)

    def post(self, request, invoice_id):
        invoice = get_object_or_404(_student_invoice_queryset(request.user), pk=invoice_id)
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider = serializer.validated_data["provider"]
        try:
            validate_checkout_configuration(provider)
            payment, created = create_payment_attempt(
                invoice.pk,
                provider,
                request.user,
                serializer.validated_data.get("amount"),
            )
            checkout = build_checkout(payment)
        except BillingError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(
            {
                "payment_id": payment.pk,
                "provider": payment.provider,
                "amount": payment.amount,
                "currency": payment.currency,
                "status": payment.status,
                "expires_at": payment.expires_at,
                "checkout": checkout,
                "created": created,
            },
            status=201 if created else 200,
        )


@csrf_exempt
@require_POST
def payme_webhook(request):
    if not valid_payme_authorization(request.headers.get("Authorization", "")):
        return JsonResponse(_payme_error(None, "AUTH"))
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(_payme_error(None, "INVALID_JSON"))
    if not isinstance(payload, dict):
        return JsonResponse(_payme_error(None, "INVALID_REQUEST"))
    return JsonResponse(process_payme_request(payload))


@csrf_exempt
@require_POST
def click_prepare_webhook(request):
    return JsonResponse(process_click_prepare(request.POST.dict()))


@csrf_exempt
@require_POST
def click_complete_webhook(request):
    return JsonResponse(process_click_complete(request.POST.dict()))
