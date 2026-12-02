import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.seeddev")
django.setup()

from apps.accounts.models import User
from apps.academics.models import Course, StudyGroup, Enrollment, Lesson, Attendance
from apps.content.models import Post, ConsultationRequest
from apps.competitions.models import Competition, CompetitionRegistration, CompetitionResult
from apps.quizzes.models import Quiz, QuizVersion, Question, QuizAttempt
from apps.billing.models import Invoice, PaymentTransaction
from apps.rankings.models import Badge, StudentBadge, Certificate
from apps.notifications.models import Notification
from apps.audit.models import AuditEvent

print("=== DEMO MALUMOTLAR HOLATI ===")
print("Foydalanuvchilar:", User.objects.count())
print("  Superadmin:", User.objects.filter(role="superadmin").count())
print("  Admin:", User.objects.filter(role="admin").count())
print("  O'qituvchi:", User.objects.filter(role="teacher").count())
print("  Talaba:", User.objects.filter(role="student").count())
print("Kurslar:", Course.objects.count())
print("Guruhlar:", StudyGroup.objects.count())
print("Qabul-qilishlar:", Enrollment.objects.count())
print("Darslar:", Lesson.objects.count())
print("Davomat:", Attendance.objects.count())
print("Testlar:", Quiz.objects.count())
print("Test versiyalari:", QuizVersion.objects.count())
print("Savollar:", Question.objects.count())
print("Urunishlar:", QuizAttempt.objects.count())
print("Musobaqalar:", Competition.objects.count())
print("Musobaqa ro'yxati:", CompetitionRegistration.objects.count())
print("Natijalar:", CompetitionResult.objects.count())
print("Yangiliklar:", Post.objects.count())
print("Konsultatsiya so'rovlari:", ConsultationRequest.objects.count())
print("Hisob-fakturalar:", Invoice.objects.count())
print("To'lovlar:", PaymentTransaction.objects.count())
print("Nishonlar:", Badge.objects.count())
print("Sertifikatlar:", Certificate.objects.count())
print("Bildirishnomalar:", Notification.objects.count())
print("Audit hodisalari:", AuditEvent.objects.count())
print("\n>>> Demo ma'lumotlar muvaffaqiyatli joylandi va saqlangan!")