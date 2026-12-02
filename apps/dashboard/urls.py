from django.urls import path

from apps.dashboard.views import (
    AdminListView,
    AdminCreateView,
    AdminDetailView,
    AuditListView,
    CourseCategoryCreateView,
    CourseCreateView,
    CourseDetailView,
    CourseListView,
    CourseUpdateView,
    GroupCreateView,
    GroupDetailView,
    GroupListView,
    GroupUpdateView,
    StudentCreateView,
    StudentDetailView,
    StudentListView,
    TeacherCreateView,
    TeacherListView,
    dashboard_home,
)

app_name = "dashboard"

urlpatterns = [
    path("", dashboard_home, name="home"),
    path("courses/", CourseListView.as_view(), name="courses"),
    path("courses/create/", CourseCreateView.as_view(), name="course-create"),
    path("categories/create/", CourseCategoryCreateView.as_view(), name="category-create"),
    path("courses/<int:pk>/", CourseDetailView.as_view(), name="course-detail"),
    path("courses/<int:pk>/edit/", CourseUpdateView.as_view(), name="course-edit"),
    path("groups/", GroupListView.as_view(), name="groups"),
    path("groups/create/", GroupCreateView.as_view(), name="group-create"),
    path("groups/<int:pk>/", GroupDetailView.as_view(), name="group-detail"),
    path("groups/<int:pk>/edit/", GroupUpdateView.as_view(), name="group-edit"),
    path("students/", StudentListView.as_view(), name="students"),
    path("students/create/", StudentCreateView.as_view(), name="student-create"),
    path("students/<int:pk>/", StudentDetailView.as_view(), name="student-detail"),
    path("teachers/", TeacherListView.as_view(), name="teachers"),
    path("teachers/create/", TeacherCreateView.as_view(), name="teacher-create"),
    path("admins/", AdminListView.as_view(), name="admins"),
    path("admins/create/", AdminCreateView.as_view(), name="admin-create"),
    path("admins/<int:pk>/", AdminDetailView.as_view(), name="admin-detail"),
    path("audit/", AuditListView.as_view(), name="audit"),
]
