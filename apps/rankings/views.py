from django.shortcuts import get_object_or_404, render

from apps.rankings.models import Certificate
from apps.rankings.selectors import leaderboard_entries


def leaderboard(request):
    return render(
        request,
        "public/leaderboard.html",
        {"entries": leaderboard_entries()},
    )


def verify_certificate(request, code):
    certificate = get_object_or_404(
        Certificate.objects.select_related(
            "competition_result__registration__student__user",
            "competition_result__registration__competition",
        ),
        verification_code=code,
    )
    return render(
        request,
        "public/certificate.html",
        {"certificate": certificate},
    )
