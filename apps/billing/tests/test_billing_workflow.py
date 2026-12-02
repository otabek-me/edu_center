import base64
import hashlib
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.academics.models import (
    Course,
    CourseCategory,
    Enrollment,
    StudyGroup,
    TeacherProfile,
)
from apps.accounts.models import User
from apps.billing.models import Invoice, PaymentTransaction
from apps.billing.protocols import (
    process_click_complete,
    process_click_prepare,
    process_payme_request,
)
from apps.billing.providers import build_checkout
from apps.billing.services import (
    BillingError,
    create_course_invoice,
    create_payment_attempt,
    record_manual_payment,
)
from apps.competitions.models import Competition, CompetitionRegistration
from apps.competitions.services import CompetitionServiceError, start_competition_attempt
from apps.quizzes.models import Choice, Question, Quiz
from apps.quizzes.services import publish_quiz
from apps.students.services import review_application


@pytest.fixture
def billing_data(db):
    admin = User.objects.create_user(
        "billing-admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
    )
    teacher_user = User.objects.create_user(
        "billing-teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    teacher = TeacherProfile.objects.create(
        user=teacher_user,
        specialization="Mathematics",
    )
    category = CourseCategory.objects.create(name="Billing math", slug="billing-math")
    course = Course.objects.create(
        name="Billing algebra",
        slug="billing-algebra",
        duration_weeks=8,
        price=Decimal("1000.00"),
        category=category,
        status=Course.Status.PUBLISHED,
    )
    group = StudyGroup.objects.create(
        course=course,
        teacher=teacher,
        name="Billing group",
        start_date=timezone.localdate(),
        end_date=timezone.localdate() + timedelta(days=56),
        capacity=3,
        status=StudyGroup.Status.ACTIVE,
    )
    student = User.objects.create_user(
        "billing-student@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    review_application(student.student_profile.pk, admin, approved=True)
    return admin, student, group


def _settle_payme(payment, external_id="payme-tx-1"):
    amount = int(payment.amount * 100)
    account = {"payment_id": str(payment.public_id)}
    now_ms = int(timezone.now().timestamp() * 1000)
    created = process_payme_request(
        {
            "id": 1,
            "method": "CreateTransaction",
            "params": {
                "id": external_id,
                "time": now_ms,
                "amount": amount,
                "account": account,
            },
        }
    )
    assert created["result"]["state"] in {1, 2}
    return process_payme_request(
        {
            "id": 2,
            "method": "PerformTransaction",
            "params": {"id": external_id},
        }
    )


@pytest.mark.django_db
def test_course_invoice_uses_partial_ledger_but_grants_access_only_when_paid(billing_data):
    admin, student, group = billing_data
    invoice, created = create_course_invoice(group.pk, student)
    duplicate, duplicate_created = create_course_invoice(group.pk, student)
    enrollment = Enrollment.objects.get(student=student.student_profile, group=group)

    assert created is True
    assert duplicate_created is False
    assert duplicate.pk == invoice.pk
    assert enrollment.status == Enrollment.Status.PENDING
    assert enrollment.payment_status == Enrollment.PaymentStatus.UNPAID

    manual = record_manual_payment(invoice.pk, "400.00", "bank-ref-001", "", admin)
    assert manual.status == PaymentTransaction.Status.SUCCEEDED
    enrollment.refresh_from_db()
    invoice.refresh_from_db()
    assert invoice.status == Invoice.Status.PARTIALLY_PAID
    assert enrollment.status == Enrollment.Status.PENDING
    assert enrollment.payment_status == Enrollment.PaymentStatus.PARTIAL

    payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.PAYME,
        student,
        Decimal("600.00"),
    )
    result = _settle_payme(payment)
    assert result["result"]["state"] == 2
    assert _settle_payme(payment)["result"]["state"] == 2

    invoice.refresh_from_db()
    enrollment.refresh_from_db()
    payment.refresh_from_db()
    assert invoice.status == Invoice.Status.PAID
    assert enrollment.status == Enrollment.Status.ACTIVE
    assert enrollment.payment_status == Enrollment.PaymentStatus.PAID
    assert payment.status == PaymentTransaction.Status.SUCCEEDED
    assert (
        invoice.payments.filter(status=PaymentTransaction.Status.SUCCEEDED).aggregate(
            total=Sum("amount")
        )["total"]
        == invoice.amount
    )


@pytest.mark.django_db
def test_course_invoice_api_is_owner_scoped_and_idempotent(billing_data):
    _, student, group = billing_data
    api_client = APIClient()
    api_client.force_authenticate(student)
    groups = api_client.get(reverse("billing_api:course-groups"))
    assert groups.status_code == 200
    assert groups.data[0]["id"] == group.pk
    assert groups.data[0]["available_seats"] == group.capacity
    create_url = reverse("billing_api:course-invoices")
    response = api_client.post(create_url, {"group_id": group.pk}, format="json")

    assert response.status_code == 201
    invoice_id = response.data["invoice"]["id"]
    assert response.data["invoice"]["balance_due"] == Decimal("1000.00")
    duplicate = api_client.post(create_url, {"group_id": group.pk}, format="json")
    assert duplicate.status_code == 200
    assert duplicate.data["invoice"]["id"] == invoice_id
    assert api_client.get(reverse("billing_api:course-groups")).data[0]["available_seats"] == 2
    detail = api_client.get(
        reverse("billing_api:invoice-detail", kwargs={"invoice_id": invoice_id})
    )
    assert detail.status_code == 200
    with override_settings(
        PAYME_MERCHANT_ID="test-merchant",
        PAYME_MERCHANT_KEY="test-key",
        PAYME_CHECKOUT_URL="https://payme.example/checkout",
    ):
        payment_response = api_client.post(
            reverse("billing_api:create-payment", kwargs={"invoice_id": invoice_id}),
            {"provider": PaymentTransaction.Provider.PAYME},
            format="json",
        )
    assert payment_response.status_code == 201
    assert payment_response.data["expires_at"] > timezone.now()

    other_student = User.objects.create_user(
        "other-billing-student@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    api_client.force_authenticate(other_student)
    assert (
        api_client.get(
            reverse("billing_api:invoice-detail", kwargs={"invoice_id": invoice_id})
        ).status_code
        == 404
    )


@pytest.mark.django_db
def test_payme_checks_amount_authenticates_and_settles_idempotently(billing_data, client):
    _, student, group = billing_data
    invoice, _ = create_course_invoice(group.pk, student)
    payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.PAYME,
        student,
    )
    url = reverse("billing_api:payme-webhook")
    account = {"payment_id": str(payment.public_id)}

    with override_settings(PAYME_MERCHANT_KEY="test-payme-key"):
        unauthorized = client.post(
            url,
            data=json.dumps({"id": 1, "method": "CheckPerformTransaction", "params": {}}),
            content_type="application/json",
        )
        assert unauthorized.json()["error"]["code"] == -32504

        credentials = base64.b64encode(b"Paycom:test-payme-key").decode()
        headers = {"HTTP_AUTHORIZATION": f"Basic {credentials}"}
        wrong_amount = client.post(
            url,
            data=json.dumps(
                {
                    "id": 2,
                    "method": "CheckPerformTransaction",
                    "params": {"amount": 99999, "account": account},
                }
            ),
            content_type="application/json",
            **headers,
        )
        assert wrong_amount.json()["error"]["code"] == -31001

        allowed = client.post(
            url,
            data=json.dumps(
                {
                    "id": 3,
                    "method": "CheckPerformTransaction",
                    "params": {"amount": 100000, "account": account},
                }
            ),
            content_type="application/json",
            **headers,
        )
        assert allowed.json()["result"]["allow"] is True
        settled = _settle_payme(payment)
        assert settled["result"]["state"] == 2
        repeated = process_payme_request(
            {
                "id": 4,
                "method": "PerformTransaction",
                "params": {"id": "payme-tx-1"},
            }
        )
        assert repeated["result"]["state"] == 2


def _click_signature(fields, secret, complete=False):
    parts = [
        fields["click_trans_id"],
        fields["service_id"],
        secret,
        fields["merchant_trans_id"],
    ]
    if complete:
        parts.append(fields["merchant_prepare_id"])
    parts.extend((fields["amount"], fields["action"], fields["sign_time"]))
    return hashlib.md5("".join(parts).encode()).hexdigest()


@pytest.mark.django_db
def test_click_signed_prepare_complete_and_duplicate_callback(billing_data):
    _, student, group = billing_data
    invoice, _ = create_course_invoice(group.pk, student)
    payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.CLICK,
        student,
    )
    secret = "click-test-secret"
    base = {
        "click_trans_id": "70001",
        "service_id": "service-1",
        "click_paydoc_id": "paydoc-1",
        "merchant_trans_id": str(payment.pk),
        "amount": "1000.00",
        "error": "0",
        "error_note": "Success",
        "sign_time": "2026-11-14 10:30:00",
    }

    with override_settings(CLICK_SECRET_KEY=secret, CLICK_SERVICE_ID="service-1"):
        invalid = {**base, "action": "0", "sign_string": "invalid"}
        assert process_click_prepare(invalid)["error"] == -1
        wrong_amount = {
            **base,
            "amount": "999.00",
            "action": "0",
        }
        wrong_amount["sign_string"] = _click_signature(wrong_amount, secret)
        assert process_click_prepare(wrong_amount)["error"] == -2

        prepare = {**base, "action": "0"}
        prepare["sign_string"] = _click_signature(prepare, secret)
        prepared = process_click_prepare(prepare)
        assert prepared["error"] == 0
        assert prepared["merchant_prepare_id"] == payment.pk

        complete = {
            **base,
            "action": "1",
            "merchant_prepare_id": str(payment.pk),
        }
        complete["sign_string"] = _click_signature(complete, secret, complete=True)
        completed = process_click_complete(complete)
        assert completed["error"] == 0
        assert process_click_complete(complete)["error"] == -4

    invoice.refresh_from_db()
    payment.refresh_from_db()
    assert invoice.status == Invoice.Status.PAID
    assert payment.status == PaymentTransaction.Status.SUCCEEDED


@pytest.mark.django_db
def test_paid_competition_registration_requires_full_payment_to_start(billing_data, client):
    admin, student, _ = billing_data
    quiz = Quiz.objects.create(
        title="Paid contest quiz",
        slug="paid-contest-quiz",
        duration_seconds=120,
    )
    question = Question.objects.create(
        quiz=quiz,
        question_type=Question.Type.SINGLE_CHOICE,
        prompt="Choose the answer",
        points=Decimal("1.00"),
        position=1,
    )
    Choice.objects.create(question=question, text="Correct", is_correct=True, position=1)
    Choice.objects.create(question=question, text="Incorrect", position=2)
    version = publish_quiz(quiz.pk, admin)
    now = timezone.now()
    competition = Competition.objects.create(
        title="Paid contest",
        slug="paid-contest",
        quiz_version=version,
        starts_at=now + timedelta(hours=1),
        ends_at=now + timedelta(hours=2),
        registration_deadline=now + timedelta(minutes=30),
        entry_fee=Decimal("50.00"),
        status=Competition.Status.PUBLISHED,
    )
    api_client = APIClient()
    api_client.force_authenticate(student)
    registration_response = api_client.post(
        reverse("competitions_api:register", kwargs={"competition_id": competition.pk})
    )
    assert registration_response.status_code == 201
    invoice = Invoice.objects.get(pk=registration_response.data["invoice"]["id"])
    registration = CompetitionRegistration.objects.get(pk=invoice.competition_registration_id)
    assert registration.status == CompetitionRegistration.Status.PENDING_PAYMENT
    with pytest.raises(CompetitionServiceError, match="Register for the competition"):
        start_competition_attempt(competition.pk, student)

    client.force_login(student)
    detail_page = client.get(reverse("competitions:detail", kwargs={"slug": competition.slug}))
    assert detail_page.status_code == 200
    assert b"Payme" in detail_page.content
    assert b"Click" in detail_page.content

    competition.starts_at = now - timedelta(minutes=1)
    competition.ends_at = now + timedelta(hours=1)
    competition.registration_deadline = now - timedelta(minutes=5)
    competition.save(update_fields=("starts_at", "ends_at", "registration_deadline", "updated_at"))
    record_manual_payment(invoice.pk, "50.00", "competition-bank-001", "", admin)
    registration.refresh_from_db()
    assert registration.status == CompetitionRegistration.Status.REGISTERED
    attempt = start_competition_attempt(competition.pk, student)
    assert attempt.competition_registration_id == registration.pk


@pytest.mark.django_db
def test_provider_checkout_payloads_use_configured_credentials_and_fixed_amount(billing_data):
    admin, student, group = billing_data
    invoice, _ = create_course_invoice(group.pk, student)
    payme_payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.PAYME,
        student,
    )

    with override_settings(
        PAYME_MERCHANT_ID="payme-merchant",
        PAYME_MERCHANT_KEY="payme-secret",
        CLICK_MERCHANT_ID="click-merchant",
        CLICK_MERCHANT_USER_ID="click-user",
        CLICK_SERVICE_ID="click-service",
        CLICK_SECRET_KEY="click-secret",
        DJANGO_SITE_URL="https://edu.example",
    ):
        payme = build_checkout(payme_payment)
        encoded = payme["url"].rsplit("/", 1)[1]
        encoded += "=" * (-len(encoded) % 4)
        params = base64.urlsafe_b64decode(encoded).decode()
        assert f"ac.payment_id={payme_payment.public_id}" in params
        assert "a=100000" in params

        group2 = StudyGroup.objects.create(
            course=group.course,
            teacher=group.teacher,
            name="Second billing group",
            start_date=group.start_date,
            end_date=group.end_date,
            capacity=3,
            status=StudyGroup.Status.ACTIVE,
        )
        student2 = User.objects.create_user(
            "billing-student-two@example.com",
            "safe-test-password",
            status=User.Status.ACTIVE,
        )
        review_application(student2.student_profile.pk, admin, approved=True)
        invoice2, _ = create_course_invoice(group2.pk, student2)
        click_payment, _ = create_payment_attempt(
            invoice2.pk,
            PaymentTransaction.Provider.CLICK,
            student2,
            Decimal("250.00"),
        )
        click = build_checkout(click_payment)
        fields = click["fields"]
        assert click["method"] == "POST"
        assert fields["MERCHANT_TRANS_AMOUNT"] == "250.00"
        assert fields["MERCHANT_TRANS_ID"] == str(click_payment.pk)
        assert fields["RETURN_URL"] == "https://edu.example/students/dashboard/"
        assert fields["SIGN_STRING"] == _click_checkout_signature(fields, "click-secret")


def _click_checkout_signature(fields, secret):
    return hashlib.md5(
        (
            f"{fields['SIGN_TIME']}{secret}{fields['MERCHANT_SERVICE_ID']}"
            f"{fields['MERCHANT_TRANS_ID']}{fields['MERCHANT_TRANS_AMOUNT']}"
        ).encode()
    ).hexdigest()


@pytest.mark.django_db
def test_manual_payment_rejects_non_admin_and_amount_over_balance(billing_data):
    _, student, group = billing_data
    invoice, _ = create_course_invoice(group.pk, student)

    with pytest.raises(PermissionDenied, match="Only center administrators"):
        record_manual_payment(invoice.pk, "1.00", "student-ref", "", student)
    with pytest.raises(BillingError, match="cannot exceed"):
        record_manual_payment(invoice.pk, "1000.01", "too-much-ref", "", billing_data[0])


@pytest.mark.django_db
def test_expired_unprepared_checkout_releases_reservation(billing_data):
    _, student, group = billing_data
    invoice, _ = create_course_invoice(group.pk, student)
    expired_payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.PAYME,
        student,
    )
    expired_payment.expires_at = timezone.now() - timedelta(seconds=1)
    expired_payment.save(update_fields=("expires_at", "updated_at"))

    retry, created = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.CLICK,
        student,
    )

    expired_payment.refresh_from_db()
    assert created is True
    assert expired_payment.status == PaymentTransaction.Status.CANCELLED
    assert retry.status == PaymentTransaction.Status.INITIATED


@pytest.mark.django_db
def test_expired_unprepared_callbacks_are_rejected(billing_data):
    _, student, group = billing_data
    invoice, _ = create_course_invoice(group.pk, student)
    payme_payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.PAYME,
        student,
    )
    payme_payment.expires_at = timezone.now() - timedelta(seconds=1)
    payme_payment.save(update_fields=("expires_at", "updated_at"))
    payme_account = {"payment_id": str(payme_payment.public_id)}
    amount = int(payme_payment.amount * 100)

    check_result = process_payme_request(
        {
            "id": 1,
            "method": "CheckPerformTransaction",
            "params": {"amount": amount, "account": payme_account},
        }
    )
    assert check_result["error"]["code"] == -31008

    transaction_payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.PAYME,
        student,
    )
    transaction_payment.expires_at = timezone.now() - timedelta(seconds=1)
    transaction_payment.save(update_fields=("expires_at", "updated_at"))
    create_result = process_payme_request(
        {
            "id": 2,
            "method": "CreateTransaction",
            "params": {
                "id": "expired-payme-tx",
                "time": int(timezone.now().timestamp() * 1000),
                "amount": int(transaction_payment.amount * 100),
                "account": {"payment_id": str(transaction_payment.public_id)},
            },
        }
    )
    assert create_result["error"]["code"] == -31008

    click_payment, _ = create_payment_attempt(
        invoice.pk,
        PaymentTransaction.Provider.CLICK,
        student,
    )
    click_payment.expires_at = timezone.now() - timedelta(seconds=1)
    click_payment.save(update_fields=("expires_at", "updated_at"))
    secret = "click-test-secret"
    prepare = {
        "click_trans_id": "70003",
        "service_id": "service-1",
        "click_paydoc_id": "paydoc-3",
        "merchant_trans_id": str(click_payment.pk),
        "amount": str(click_payment.amount),
        "action": "0",
        "error": "0",
        "error_note": "Success",
        "sign_time": "2026-11-14 10:30:00",
    }
    prepare["sign_string"] = _click_signature(prepare, secret)
    with override_settings(CLICK_SECRET_KEY=secret, CLICK_SERVICE_ID="service-1"):
        result = process_click_prepare(prepare)

    assert result["error"] == -5
    payme_payment.refresh_from_db()
    transaction_payment.refresh_from_db()
    click_payment.refresh_from_db()
    assert payme_payment.status == PaymentTransaction.Status.CANCELLED
    assert transaction_payment.status == PaymentTransaction.Status.CANCELLED
    assert click_payment.status == PaymentTransaction.Status.CANCELLED
