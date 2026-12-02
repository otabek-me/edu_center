from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsApprovedStudent
from apps.billing.serializers import InvoiceSerializer
from apps.billing.services import BillingError, create_competition_invoice
from apps.competitions.models import Competition, CompetitionRegistration, CompetitionResult
from apps.competitions.serializers import (
    CompetitionAttemptStateSerializer,
    CompetitionDetailSerializer,
    CompetitionListSerializer,
    CompetitionQuizSerializer,
    CompetitionRegistrationSerializer,
    CompetitionResultSerializer,
)
from apps.competitions.services import (
    CompetitionServiceError,
    competition_attempt_state,
    competition_quiz_version,
    register_student,
    start_competition_attempt,
)


def published_competitions():
    return (
        Competition.objects.filter(status=Competition.Status.PUBLISHED)
        .annotate(
            registered_count=Count(
                "registrations",
                filter=Q(registrations__status=CompetitionRegistration.Status.REGISTERED),
            )
        )
        .select_related("quiz_version__quiz__course")
    )


class CompetitionListView(ListAPIView):
    permission_classes = (AllowAny,)
    serializer_class = CompetitionListSerializer
    queryset = published_competitions()


class CompetitionDetailView(RetrieveAPIView):
    permission_classes = (AllowAny,)
    serializer_class = CompetitionDetailSerializer
    queryset = published_competitions()
    lookup_field = "slug"


class CompetitionRegistrationView(APIView):
    permission_classes = (IsApprovedStudent,)

    def post(self, request, competition_id):
        if Competition.objects.filter(pk=competition_id, entry_fee__gt=0).exists():
            try:
                invoice, created = create_competition_invoice(competition_id, request.user)
            except BillingError as error:
                raise ValidationError({"detail": str(error)}) from error
            return Response(
                {
                    "registration": CompetitionRegistrationSerializer(
                        invoice.competition_registration
                    ).data,
                    "invoice": InvoiceSerializer(invoice).data,
                },
                status=201 if created else 200,
            )
        try:
            registration, created = register_student(competition_id, request.user)
        except CompetitionServiceError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(
            CompetitionRegistrationSerializer(registration).data,
            status=201 if created else 200,
        )


class CompetitionAttemptStartView(APIView):
    permission_classes = (IsApprovedStudent,)

    def post(self, request, competition_id):
        try:
            attempt = start_competition_attempt(competition_id, request.user)
        except CompetitionServiceError as error:
            raise ValidationError({"detail": str(error)}) from error
        from apps.quizzes.serializers import QuizAttemptSerializer

        return Response(QuizAttemptSerializer(attempt).data, status=201)


class CompetitionAttemptStateView(APIView):
    permission_classes = (IsApprovedStudent,)

    def get(self, request, competition_id):
        try:
            state = competition_attempt_state(competition_id, request.user)
        except CompetitionServiceError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(CompetitionAttemptStateSerializer(state).data)


class CompetitionQuizView(RetrieveAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = CompetitionQuizSerializer

    def get_object(self):
        try:
            return competition_quiz_version(self.kwargs["competition_id"], self.request.user)
        except CompetitionServiceError as error:
            raise ValidationError({"detail": str(error)}) from error


class CompetitionLeaderboardView(ListAPIView):
    permission_classes = (AllowAny,)
    serializer_class = CompetitionResultSerializer

    def get_queryset(self):
        return CompetitionResult.objects.filter(
            registration__competition__slug=self.kwargs["slug"],
            registration__competition__status=Competition.Status.PUBLISHED,
            registration__competition__leaderboard_enabled=True,
            registration__competition__results_published_at__isnull=False,
            registration__status=CompetitionRegistration.Status.REGISTERED,
        ).select_related("registration__student__user")

    def list(self, request, *args, **kwargs):
        if not self.get_queryset().exists():
            competition = get_object_or_404(
                Competition.objects.filter(
                    slug=self.kwargs["slug"],
                    status=Competition.Status.PUBLISHED,
                    leaderboard_enabled=True,
                )
            )
            if not competition.results_published_at:
                raise ValidationError({"detail": "The leaderboard has not been published."})
        return super().list(request, *args, **kwargs)
