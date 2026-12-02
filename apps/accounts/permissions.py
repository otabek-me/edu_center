from rest_framework.permissions import BasePermission

from apps.accounts.models import User


class IsApprovedStudent(BasePermission):
    message = "Student account must be approved before using this feature."

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.STUDENT
            and request.user.status == User.Status.ACTIVE
            and request.user.is_active
        )


class IsCenterAdmin(BasePermission):
    message = "Only center administrators may perform this action."

    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.user.is_superuser
            or request.user.role in {User.Role.ADMIN, User.Role.SUPERADMIN}
        )
