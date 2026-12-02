from allauth.account.adapter import DefaultAccountAdapter
from django.urls import reverse

from apps.accounts.models import User


class StudentAccountAdapter(DefaultAccountAdapter):
    def save_user(self, request, user, form, commit=True):
        user = super().save_user(request, user, form, commit=False)
        user.role = User.Role.STUDENT
        user.status = User.Status.PENDING
        if commit:
            user.save()
        return user

    def get_login_redirect_url(self, request):
        user = request.user
        if user.role == User.Role.STUDENT:
            return reverse("students:dashboard")
        if user.role in {User.Role.ADMIN, User.Role.SUPERADMIN} or user.is_superuser:
            return reverse("dashboard:home")
        if user.role == User.Role.TEACHER:
            return reverse("dashboard:home")
        return reverse("accounts:profile")

    def get_signup_redirect_url(self, request):
        return self.get_login_redirect_url(request)
