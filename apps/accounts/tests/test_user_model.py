import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_login_failed

from apps.accounts.models import PhoneOTP
from apps.accounts.services.otp import OTPRateLimited, request_phone_otp
from apps.audit.models import AuditEvent

User = get_user_model()


@pytest.mark.django_db
def test_user_manager_normalizes_email_and_sets_student_defaults():
    user = User.objects.create_user("Student@Example.COM", "safe-test-password")

    assert user.email == "student@example.com"
    assert user.role == User.Role.STUDENT
    assert user.status == User.Status.PENDING
    assert not user.is_staff


@pytest.mark.django_db
def test_superuser_manager_sets_superadmin_role():
    user = User.objects.create_superuser("root@example.com", "safe-test-password")

    assert user.role == User.Role.SUPERADMIN
    assert user.is_superuser
    assert user.is_staff


@pytest.mark.django_db
def test_current_user_endpoint_requires_authentication(client):
    response = client.get("/api/v1/auth/me/")

    assert response.status_code == 401


@pytest.mark.django_db
def test_phone_otp_authenticates_active_verified_user(client, monkeypatch):
    sent_codes = []

    class FakeSMSProvider:
        def send(self, phone_number, message):
            sent_codes.append(message.rsplit(" ", 1)[-1])

    monkeypatch.setattr("apps.accounts.services.otp.import_string", lambda path: FakeSMSProvider)
    phone_number = "+998901234567"
    User.objects.create_user(
        "student@example.com",
        "safe-test-password",
        phone_number=phone_number,
        status=User.Status.ACTIVE,
    )

    response = client.post(
        "/api/v1/auth/phone/otp/request/",
        {"phone_number": phone_number},
        content_type="application/json",
    )
    assert response.status_code == 202
    assert len(sent_codes) == 1
    otp = PhoneOTP.objects.get(phone_number=phone_number)
    assert sent_codes[0] not in otp.code_hash

    incorrect_code = f"{(int(sent_codes[0]) + 1) % 1_000_000:06d}"
    response = client.post(
        "/api/v1/auth/phone/otp/verify/",
        {"phone_number": phone_number, "code": incorrect_code},
        content_type="application/json",
    )
    assert response.status_code == 400
    otp.refresh_from_db()
    assert otp.attempts == 1

    response = client.post(
        "/api/v1/auth/phone/otp/verify/",
        {"phone_number": phone_number, "code": sent_codes[0]},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert set(response.json()) == {"access", "refresh"}
    assert User.objects.get(phone_number=phone_number).phone_verified_at is not None

    response = client.post(
        "/api/v1/auth/phone/otp/verify/",
        {"phone_number": phone_number, "code": sent_codes[0]},
        content_type="application/json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_phone_otp_does_not_issue_token_for_pending_account(client, monkeypatch):
    class FakeSMSProvider:
        def send(self, phone_number, message):
            self.code = message.rsplit(" ", 1)[-1]

    provider = FakeSMSProvider()
    monkeypatch.setattr("apps.accounts.services.otp.import_string", lambda path: lambda: provider)
    phone_number = "+998901234568"
    User.objects.create_user(
        "pending@example.com",
        "safe-test-password",
        phone_number=phone_number,
    )

    client.post(
        "/api/v1/auth/phone/otp/request/",
        {"phone_number": phone_number},
        content_type="application/json",
    )
    response = client.post(
        "/api/v1/auth/phone/otp/verify/",
        {"phone_number": phone_number, "code": provider.code},
        content_type="application/json",
    )

    assert response.status_code == 202
    assert "access" not in response.json()


@pytest.mark.django_db
def test_phone_otp_requests_are_limited_per_ip(monkeypatch):
    sent_messages = []

    class FakeSMSProvider:
        def send(self, phone_number, message):
            sent_messages.append((phone_number, message))

    monkeypatch.setattr("apps.accounts.services.otp.import_string", lambda path: FakeSMSProvider)
    remote_ip = "198.51.100.27"

    for suffix in range(5):
        request_phone_otp(f"+9989012345{suffix:02d}", remote_ip)

    with pytest.raises(OTPRateLimited, match="Too many code requests"):
        request_phone_otp("+998901234599", remote_ip)

    assert len(sent_messages) == 5


@pytest.mark.django_db
def test_failed_login_audit_does_not_store_password():
    password = "must-never-appear-in-audit"
    user_login_failed.send(
        sender=User,
        credentials={"email": "wrong@example.com", "password": password},
        request=None,
    )

    event = AuditEvent.objects.get(event_type=AuditEvent.EventType.LOGIN_FAILURE)
    assert event.email == "wrong@example.com"
    assert password not in str(event.__dict__)


@pytest.mark.django_db
def test_jwt_refresh_rotation_blacklists_previous_token(client):
    User.objects.create_user(
        "jwt@example.com",
        "safe-test-password",
        is_active=True,
        status=User.Status.ACTIVE,
    )
    response = client.post(
        "/api/v1/auth/token/",
        {"email": "jwt@example.com", "password": "safe-test-password"},
        content_type="application/json",
    )
    assert response.status_code == 200
    old_refresh = response.json()["refresh"]

    response = client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": old_refresh},
        content_type="application/json",
    )
    assert response.status_code == 200

    response = client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": old_refresh},
        content_type="application/json",
    )
    assert response.status_code == 401


@pytest.mark.django_db
def test_allauth_signup_creates_pending_student_with_phone(client):
    response = client.post(
        "/accounts/signup/",
        {
            "email": "new-student@example.com",
            "password1": "A-long-test-password-2026",
            "password2": "A-long-test-password-2026",
            "full_name": "New Student",
            "phone_number": "+998901234569",
            "role": User.Role.ADMIN,
        },
    )

    user = User.objects.get(email="new-student@example.com")
    assert response.status_code == 302
    assert user.role == User.Role.STUDENT
    assert user.status == User.Status.PENDING
    assert user.full_name == "New Student"
    assert user.phone_number == "+998901234569"


@pytest.mark.django_db
def test_superadmin_can_open_user_provisioning_form(client):
    superadmin = User.objects.create_superuser("root@example.com", "safe-test-password")
    client.force_login(superadmin)

    response = client.get("/admin/accounts/user/add/")

    assert response.status_code == 200


@pytest.mark.django_db
def test_admin_cannot_open_user_provisioning_form(client):
    admin = User.objects.create_user(
        "admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
        is_staff=True,
    )
    client.force_login(admin)

    response = client.get("/admin/accounts/user/add/")

    assert response.status_code != 200


@pytest.mark.django_db
def test_admin_login_page_is_available_to_anonymous_users(client):
    response = client.get("/admin/login/")

    assert response.status_code == 200


@pytest.mark.django_db
def test_allauth_login_page_uses_the_public_site_layout(client):
    response = client.get("/accounts/login/")

    assert response.status_code == 200
    assert b'class="site-header"' in response.content
    assert b'href="/static/css/app.css"' in response.content
    assert b'name="login"' in response.content
    assert b'name="password"' in response.content


@pytest.mark.django_db
def test_signup_and_password_reset_use_the_public_site_layout(client):
    signup = client.get("/accounts/signup/")
    reset = client.get("/accounts/password/reset/")

    assert signup.status_code == 200
    assert b'class="site-header"' in signup.content
    assert b'class="form-field"' in signup.content
    assert b"Hisob yaratish" in signup.content
    assert b"<strong>Menyu:</strong>" not in signup.content
    assert reset.status_code == 200
    assert b'class="site-header"' in reset.content
    assert b"Parolni tiklash" in reset.content
    assert b"<strong>Menyu:</strong>" not in reset.content


@pytest.mark.django_db
def test_login_redirects_to_the_student_dashboard_not_the_profile(client):
    user = User.objects.create_user(
        "dashboard-student@example.com",
        "safe-test-password",
        is_active=True,
        status=User.Status.ACTIVE,
    )
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=True,
    )

    response = client.post(
        "/accounts/login/",
        {"login": user.email, "password": "safe-test-password"},
    )

    assert response.status_code == 302
    assert response.url == "/students/dashboard/"
    student_dashboard = client.get(response.url)
    assert student_dashboard.status_code == 200
    assert b'class="admin-sidebar"' in student_dashboard.content
    assert b"Profil sozlamalari" in student_dashboard.content


@pytest.mark.django_db
def test_profile_has_dashboard_and_password_navigation(client):
    user = User.objects.create_user("profile-student@example.com", "safe-test-password")
    client.force_login(user)

    response = client.get("/accounts/profile/")

    assert response.status_code == 200
    assert b'class="admin-sidebar"' in response.content
    assert b"profile-layout" in response.content
    assert b'href="/students/dashboard/"' in response.content
    assert b'href="/accounts/password/change/"' in response.content
    assert b'name="csrfmiddlewaretoken"' in response.content


@pytest.mark.django_db
def test_password_reset_request_ends_on_a_styled_confirmation_page(client):
    response = client.post(
        "/accounts/password/reset/",
        {"email": "unknown-account@example.invalid"},
    )

    assert response.status_code == 302
    assert response.url == "/accounts/password/reset/done/"
    confirmation = client.get(response.url)
    assert confirmation.status_code == 200
    assert b'class="site-header"' in confirmation.content
    assert b"Emailni" in confirmation.content


@pytest.mark.django_db
def test_authenticated_account_security_pages_use_the_public_layout(client):
    user = User.objects.create_user("security-pages@example.com", "safe-test-password")
    client.force_login(user)

    for path in ("/accounts/password/change/", "/accounts/email/", "/accounts/logout/"):
        response = client.get(path)
        assert response.status_code == 200
        assert b'class="site-header"' in response.content
        assert b"<strong>Menyu:</strong>" not in response.content


@pytest.mark.django_db
def test_account_recovery_states_use_the_public_layout(client):
    paths = (
        "/accounts/password/reset/done/",
        "/accounts/password/reset/key/1-invalid/",
        "/accounts/password/reset/key/done/",
        "/accounts/confirm-email/invalid-key/",
        "/accounts/inactive/",
    )

    for path in paths:
        response = client.get(path)
        assert response.status_code == 200
        assert b'class="site-header"' in response.content
