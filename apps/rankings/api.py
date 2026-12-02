from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.rankings.selectors import leaderboard_entries


class GlobalLeaderboardView(APIView):
    permission_classes = (AllowAny,)

    def get(self, request):
        entries = leaderboard_entries()
        return Response(
            [
                {
                    **entry,
                    "points": f"{entry['points']:.2f}",
                }
                for entry in entries
            ]
        )
