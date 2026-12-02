from django.urls import path

from apps.students.views import dashboard

app_name = "students"

urlpatterns = [path("dashboard/", dashboard, name="dashboard")]
