from django.urls import path

from apps.quizzes.views import take_quiz

app_name = "quizzes"

urlpatterns = [path("<int:quiz_id>/", take_quiz, name="take")]
