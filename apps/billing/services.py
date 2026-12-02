from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.academics.models import Enrollment, StudyGroup
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.billing.models import Invoice, PaymentTransaction
from apps.competitions.models import Competition, CompetitionRegistration
from apps.students.models import StudentProfile


class BillingError(Exception):
    pass


def _approved_student(actor):
    if (
        not actor.is_authenticated
        or actor.role != User.Role.STUDENT
        or actor.status != User.Status.ACTIVE
        or not actor.is_active
    ):
        raise PermissionDenied("An active student account is required.")
    try:
        student = StudentProfile.objects.get(user=actor)
    except StudentProfile.DoesNotExist as error:
        raise PermissionDenied("A student profile is required.") from error
    if student.application_status != StudentProfile.ApplicationStatus.APPROVED:
        raise PermissionDenied("Student application must be approved.")
    return student


def _is_center_admin(actor):
    return actor.is_superuser or actor.role in {User.Role.ADMIN, User.Role.SUPERADMIN}


def _money(value):
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise BillingError("Enter a valid payment amount.") from error
    if not amount.is_finite() or amount <= 0:
        raise BillingError("Payment amount must be greater than zero.")
    return amount


def _record_invoice_created(invoice, actor):
    record_event(
        AuditEvent.EventType.INVOICE_CREATED,
        actor=actor,
        target=invoice,
        details={"amount": str(invoice.amount), "currency": invoice.currency},
    )


@transaction.atomic
def create_course_invoice(group_id, actor):
    student = _approved_student(actor)
    try:
        group = StudyGroup.objects.select_for_update().select_related("course").get(pk=group_id)
    except StudyGroup.DoesNotExist as error:
        raise BillingError("The study group was not found.") from error

    if (
        not group.is_active
        or group.status not in {StudyGroup.Status.PLANNED, StudyGroup.Status.ACTIVE}
        or not group.course.is_active
        or group.course.status != "published"
    ):
        raise BillingError("This course group is not accepting enrollments.")
    if group.course.price <= 0:
        raise BillingError("This course does not require an invoice.")

    enrollment = Enrollment.objects.filter(student=student, group=group).first()
    if enrollment:
        if enrollment.status != Enrollment.Status.PENDING:
            raise BillingError("The student already has an active or closed enrollment.")
        if hasattr(enrollment, "invoice"):
            return enrollment.invoice, False
        raise BillingError("The existing pending enrollment has no billing invoice.")

    occupied = Enrollment.objects.filter(
        group=group,
        status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.PENDING),
    ).count()
    if occupied >= group.capacity:
        raise BillingError("The group has reached its capacity.")

    enrollment = Enrollment.objects.create(
        student=student,
        course=group.course,
        group=group,
        status=Enrollment.Status.PENDING,
        payment_status=Enrollment.PaymentStatus.UNPAID,
    )
    invoice = Invoice.objects.create(enrollment=enrollment, amount=group.course.price)
    _record_invoice_created(invoice, actor)
    return invoice, True


@transaction.atomic
def create_competition_invoice(competition_id, actor):
    student = _approved_student(actor)
    try:
        competition = (
            Competition.objects.select_for_update()
            .select_related("quiz_version__quiz__course")
            .get(pk=competition_id, status=Competition.Status.PUBLISHED)
        )
    except Competition.DoesNotExist as error:
        raise BillingError("This competition is not available.") from error

    if competition.entry_fee <= 0:
        raise BillingError("This competition does not require an invoice.")
    now = timezone.now()
    if now >= competition.registration_deadline or now >= competition.starts_at:
        raise BillingError("The registration period has ended.")

    from apps.competitions.services import CompetitionServiceError, _check_quiz_eligibility

    try:
        _check_quiz_eligibility(competition, student)
    except CompetitionServiceError as error:
        raise BillingError(str(error)) from error
    registration = CompetitionRegistration.objects.filter(
        competition=competition,
        student=student,
    ).first()
    if registration:
        if registration.status == CompetitionRegistration.Status.PENDING_PAYMENT:
            if hasattr(registration, "invoice"):
                return registration.invoice, False
            raise BillingError("The pending registration has no billing invoice.")
        if registration.status == CompetitionRegistration.Status.REGISTERED:
            raise BillingError("The student is already registered for this competition.")
        raise BillingError("This registration is no longer active.")

    if competition.max_participants is not None:
        occupied = competition.registrations.filter(
            status__in=(
                CompetitionRegistration.Status.REGISTERED,
                CompetitionRegistration.Status.PENDING_PAYMENT,
            )
        ).count()
        if occupied >= competition.max_participants:
            raise BillingError("This competition has reached its participant limit.")

    registration = CompetitionRegistration.objects.create(
        competition=competition,
        student=student,
        status=CompetitionRegistration.Status.PENDING_PAYMENT,
    )
    invoice = Invoice.objects.create(
        competition_registration=registration,
        amount=competition.entry_fee,
    )
    _record_invoice_created(invoice, actor)
    return invoice, True


def invoice_amount_paid(invoice):
    return invoice.payments.filter(status=PaymentTransaction.Status.SUCCEEDED).aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0.00")


def invoice_balance(invoice):
    return max(Decimal("0.00"), invoice.amount - invoice_amount_paid(invoice))


def _active_payment(invoice):
    return (
        invoice.payments.filter(
            status__in=(PaymentTransaction.Status.INITIATED, PaymentTransaction.Status.PROCESSING)
        )
        .order_by("pk")
        .first()
    )


@transaction.atomic
def create_payment_attempt(invoice_id, provider, actor, amount=None):
    if provider not in {PaymentTransaction.Provider.PAYME, PaymentTransaction.Provider.CLICK}:
        raise BillingError("Choose a supported online payment provider.")
    _approved_student(actor)
    try:
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    except Invoice.DoesNotExist as error:
        raise BillingError("Invoice was not found.") from error

    if invoice.enrollment_id:
        owner_id = invoice.enrollment.student.user_id
    else:
        owner_id = invoice.competition_registration.student.user_id
    if owner_id != actor.pk:
        raise PermissionDenied("This invoice belongs to another student.")
    if invoice.status == Invoice.Status.CANCELLED:
        raise BillingError("This invoice has been cancelled.")

    due = invoice_balance(invoice)
    if due <= 0:
        raise BillingError("This invoice has already been paid.")
    payment_amount = due if amount is None else _money(amount)
    now = timezone.now()
    expired_attempts = (
        invoice.payments.select_for_update()
        .filter(
            provider__in=(PaymentTransaction.Provider.PAYME, PaymentTransaction.Provider.CLICK),
            status=PaymentTransaction.Status.INITIATED,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__lte=now))
    )
    for expired in expired_attempts:
        expired.status = PaymentTransaction.Status.CANCELLED
        expired.save(update_fields=("status", "updated_at"))
    active_payment = _active_payment(invoice)
    if active_payment:
        if active_payment.provider == provider and active_payment.amount == payment_amount:
            return active_payment, False
        raise BillingError("Another payment transaction is already in progress.")
    if payment_amount > due:
        raise BillingError("Payment amount cannot exceed the outstanding balance.")

    payment = PaymentTransaction.objects.create(
        invoice=invoice,
        provider=provider,
        amount=payment_amount,
        expires_at=now + timedelta(minutes=30),
    )
    return payment, True


def _refresh_invoice(invoice):
    paid = invoice_amount_paid(invoice)
    if paid >= invoice.amount:
        invoice.status = Invoice.Status.PAID
    elif paid > 0:
        invoice.status = Invoice.Status.PARTIALLY_PAID
    else:
        invoice.status = Invoice.Status.OPEN
    invoice.save(update_fields=("status", "updated_at"))

    if invoice.enrollment_id:
        enrollment = Enrollment.objects.select_for_update().get(pk=invoice.enrollment_id)
        if paid >= invoice.amount:
            enrollment.payment_status = Enrollment.PaymentStatus.PAID
            enrollment.status = Enrollment.Status.ACTIVE
        else:
            enrollment.payment_status = (
                Enrollment.PaymentStatus.PARTIAL if paid else Enrollment.PaymentStatus.UNPAID
            )
            enrollment.status = Enrollment.Status.PENDING
        enrollment.save(update_fields=("payment_status", "status", "updated_at"))
    elif invoice.competition_registration_id:
        registration = CompetitionRegistration.objects.select_for_update().get(
            pk=invoice.competition_registration_id
        )
        if (
            paid >= invoice.amount
            and registration.status == CompetitionRegistration.Status.PENDING_PAYMENT
        ):
            registration.status = CompetitionRegistration.Status.REGISTERED
            registration.registered_at = timezone.now()
            registration.save(update_fields=("status", "registered_at", "updated_at"))
            from apps.notifications.services import notify_competition_registration

            transaction.on_commit(lambda: notify_competition_registration(registration))
            record_event(
                AuditEvent.EventType.COMPETITION_REGISTERED,
                actor=None,
                target=registration,
                details={"competition_id": registration.competition_id, "invoice_id": invoice.pk},
            )
        elif (
            paid < invoice.amount
            and registration.status == CompetitionRegistration.Status.REGISTERED
        ):
            registration.status = CompetitionRegistration.Status.PENDING_PAYMENT
            registration.save(update_fields=("status", "updated_at"))


@transaction.atomic
def settle_payment(payment_id, provider_transaction_id=None, performed_at=None):
    try:
        payment = (
            PaymentTransaction.objects.select_for_update()
            .select_related("invoice")
            .get(pk=payment_id)
        )
        invoice = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
    except PaymentTransaction.DoesNotExist as error:
        raise BillingError("Payment transaction was not found.") from error

    if payment.status == PaymentTransaction.Status.SUCCEEDED:
        return payment
    if payment.status not in {
        PaymentTransaction.Status.INITIATED,
        PaymentTransaction.Status.PROCESSING,
    }:
        raise BillingError("This payment transaction cannot be settled.")
    if invoice.status == Invoice.Status.CANCELLED:
        raise BillingError("The invoice has been cancelled.")
    if provider_transaction_id:
        payment.provider_transaction_id = str(provider_transaction_id)
    payment.status = PaymentTransaction.Status.SUCCEEDED
    if performed_at is not None:
        payment.provider_performed_at = performed_at
    payment.save(
        update_fields=(
            "provider_transaction_id",
            "provider_performed_at",
            "status",
            "updated_at",
        )
    )
    _refresh_invoice(invoice)
    record_event(
        AuditEvent.EventType.PAYMENT_RECEIVED,
        actor=payment.recorded_by,
        target=payment,
        details={"invoice_id": invoice.pk, "amount": str(payment.amount)},
    )

    from apps.notifications.services import notify_payment_received

    transaction.on_commit(lambda: notify_payment_received(payment.pk))
    return payment


@transaction.atomic
def cancel_payment(payment_id, reason=None, cancelled_at=None, refunded=False):
    try:
        payment = (
            PaymentTransaction.objects.select_for_update()
            .select_related("invoice")
            .get(pk=payment_id)
        )
        invoice = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
    except PaymentTransaction.DoesNotExist as error:
        raise BillingError("Payment transaction was not found.") from error

    if payment.status in {
        PaymentTransaction.Status.CANCELLED,
        PaymentTransaction.Status.REFUNDED,
    }:
        return payment
    if payment.status == PaymentTransaction.Status.SUCCEEDED and not refunded:
        raise BillingError("A completed payment must be refunded, not cancelled.")
    if payment.status != PaymentTransaction.Status.SUCCEEDED and refunded:
        raise BillingError("Only a completed payment can be refunded.")

    payment.status = (
        PaymentTransaction.Status.REFUNDED if refunded else PaymentTransaction.Status.CANCELLED
    )
    payment.provider_cancel_reason = reason
    payment.provider_cancelled_at = cancelled_at
    payment.save(
        update_fields=(
            "status",
            "provider_cancel_reason",
            "provider_cancelled_at",
            "updated_at",
        )
    )
    if refunded:
        _refresh_invoice(invoice)
        record_event(
            AuditEvent.EventType.PAYMENT_REFUNDED,
            actor=None,
            target=payment,
            details={"invoice_id": invoice.pk, "amount": str(payment.amount)},
        )
    return payment


@transaction.atomic
def record_manual_payment(invoice_id, amount, reference, note, actor):
    if not _is_center_admin(actor):
        raise PermissionDenied("Only center administrators may record offline payments.")
    try:
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    except Invoice.DoesNotExist as error:
        raise BillingError("Invoice was not found.") from error
    if invoice.status in {Invoice.Status.PAID, Invoice.Status.CANCELLED}:
        raise BillingError("This invoice cannot accept another payment.")

    payment_amount = _money(amount)
    if payment_amount > invoice_balance(invoice):
        raise BillingError("Payment amount cannot exceed the outstanding balance.")
    active_payment = _active_payment(invoice)
    if (
        active_payment
        and payment_amount + invoice_amount_paid(invoice) + active_payment.amount > invoice.amount
    ):
        raise BillingError("An online payment is already reserved against this balance.")

    reference = (reference or "").strip()
    if not reference:
        raise BillingError("Enter the bank or receipt reference.")
    try:
        with transaction.atomic():
            payment = PaymentTransaction.objects.create(
                invoice=invoice,
                provider=PaymentTransaction.Provider.MANUAL,
                amount=payment_amount,
                status=PaymentTransaction.Status.SUCCEEDED,
                manual_reference=reference,
                note=(note or "").strip(),
                recorded_by=actor,
            )
    except IntegrityError as error:
        raise BillingError("This manual payment reference has already been recorded.") from error
    _refresh_invoice(invoice)
    record_event(
        AuditEvent.EventType.PAYMENT_RECEIVED,
        actor=actor,
        target=payment,
        details={"invoice_id": invoice.pk, "amount": str(payment.amount), "manual": True},
    )
    from apps.notifications.services import notify_payment_received

    transaction.on_commit(lambda: notify_payment_received(payment.pk))
    return payment
