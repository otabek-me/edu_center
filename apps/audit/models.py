from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    class EventType(models.TextChoices):
        LOGIN_SUCCESS = "login_success", "Kirish muvaffaqiyatli"
        LOGIN_FAILURE = "login_failure", "Kirish muvaffaqiyatsiz"
        LOGOUT = "logout", "Tizimdan chiqish"
        OTP_SENT = "otp_sent", "Telefon tasdiqlash kodi yuborildi"
        OTP_SUCCESS = "otp_success", "Telefon tasdiqlandi"
        OTP_FAILURE = "otp_failure", "Telefon tasdiqlash xatosi"
        STUDENT_APPROVED = "student_approved", "O‘quvchi arizasi tasdiqlandi"
        STUDENT_REJECTED = "student_rejected", "O‘quvchi arizasi rad etildi"
        STUDENT_ENROLLED = "student_enrolled", "O‘quvchi guruhga biriktirildi"
        ATTENDANCE_MARKED = "attendance_marked", "Davomat qayd etildi"
        CONTACT_REQUEST = "contact_request", "Konsultatsiya so‘rovi yuborildi"
        POST_PUBLISHED = "post_published", "Yangilik nashr etildi"
        POST_ARCHIVED = "post_archived", "Yangilik arxivlandi"
        CONSULTATION_STATUS_CHANGED = "consultation_status_changed", "Konsultatsiya holati o‘zgartirildi"
        QUIZ_PUBLISHED = "quiz_published", "Test nashr etildi"
        QUIZ_ATTEMPT_SUBMITTED = "quiz_attempt_submitted", "Test javoblari yuborildi"
        QUIZ_ANSWER_REVIEWED = "quiz_answer_reviewed", "Test javobi tekshirildi"
        COMPETITION_REGISTERED = "competition_registered", "O‘quvchi musobaqaga ro‘yxatdan o‘tdi"
        COMPETITION_RESULTS_PUBLISHED = (
            "competition_results_published",
            "Musobaqa natijalari nashr etildi",
        )
        INVOICE_CREATED = "invoice_created", "Hisob-faktura yaratildi"
        PAYMENT_RECEIVED = "payment_received", "To‘lov qabul qilindi"
        PAYMENT_REFUNDED = "payment_refunded", "To‘lov qaytarildi"

    event_type = models.CharField(max_length=32, choices=EventType.choices, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    email = models.EmailField(blank=True)
    remote_ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    target_type = models.CharField(max_length=100, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.event_type} ({self.created_at:%Y-%m-%d %H:%M:%S})"
