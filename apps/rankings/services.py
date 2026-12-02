from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum

from apps.competitions.models import CompetitionResult
from apps.rankings.models import Certificate, PointTransaction


@transaction.atomic
def award_quiz_attempt_points(attempt, actor=None):
    if (
        attempt.competition_registration_id is not None
        or attempt.status not in {"submitted", "expired"}
        or attempt.needs_review
    ):
        return None

    credited = PointTransaction.objects.filter(
        Q(quiz_attempt=attempt) | Q(adjustment_for_attempt=attempt)
    ).aggregate(total=Sum("points"))["total"] or Decimal("0.00")
    delta = attempt.score - credited
    if delta == 0:
        return None

    if not PointTransaction.objects.filter(quiz_attempt=attempt).exists():
        return PointTransaction.objects.create(
            student=attempt.student,
            source_type=PointTransaction.SourceType.QUIZ_ATTEMPT,
            quiz_attempt=attempt,
            points=delta,
            note="Points for a finalized regular quiz attempt.",
            created_by=actor,
        )
    return PointTransaction.objects.create(
        student=attempt.student,
        source_type=PointTransaction.SourceType.MANUAL_ADJUSTMENT,
        adjustment_for_attempt=attempt,
        points=delta,
        note="Score correction after manual answer review.",
        created_by=actor,
    )


@transaction.atomic
def award_competition_result_points(result: CompetitionResult, actor=None):
    if result.score == 0:
        return None
    transaction_entry, _ = PointTransaction.objects.get_or_create(
        competition_result=result,
        defaults={
            "student": result.registration.student,
            "source_type": PointTransaction.SourceType.COMPETITION_RESULT,
            "points": result.score,
            "note": "Points for the published best competition result.",
            "created_by": actor,
        },
    )
    return transaction_entry


@transaction.atomic
def issue_certificate(result: CompetitionResult):
    if not result.passed or not result.registration.competition.certificates_enabled:
        return None
    certificate, _ = Certificate.objects.get_or_create(competition_result=result)
    return certificate
