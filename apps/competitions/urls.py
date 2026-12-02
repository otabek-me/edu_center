from django.urls import path

from apps.competitions.views import competition_detail, competition_list, take_competition

app_name = "competitions"

urlpatterns = [
    path("", competition_list, name="list"),
    path("<slug:slug>/", competition_detail, name="detail"),
    path("<int:competition_id>/take/", take_competition, name="take"),
]
