"""Seed demo data for the IT-centre dataset.

Usage:
    python manage.py seed_demo --dataset it_center [--dry-run] [--seed]

Idempotent and safe for a local development / test database only. This
command never overwrites real users, passwords, contacts or emails, and never
sends real SMS / email / payment webhooks. It can be re-run safely; results are
reported as created / existing / updated / skipped.
"""

import secrets
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import User
from apps.academics.models import (
    Course, CourseCategory, StudyGroup, TeacherProfile, Lesson, Attendance,
)
from apps.academics.services import enroll_student
from apps.content.models import Post, PostCategory, ConsultationRequest
from apps.competitions.models import Competition, CompetitionRegistration, CompetitionResult
from apps.notifications.models import Notification
from apps.quizzes.models import (
    Answer,
    Choice,
    Question,
    Quiz,
    QuizAttempt,
    VersionChoice,
    VersionQuestion,
    QuizVersion,
)
from apps.students.models import StudentProfile
from apps.students.services import review_application
from apps.rankings.models import PointTransaction, Badge, StudentBadge, Certificate
from apps.billing.models import Invoice, PaymentTransaction
from apps.audit.models import AuditEvent

D = timedelta


class Command(BaseCommand):
    help = "Seed demo (IT-centre) data."

    def add_arguments(self, parser):
        parser.add_argument("--dataset", default="it_center", help="dataset name")
        parser.add_argument("--dry-run", action="store_true", help="print plan, write nothing (safe)")
        parser.add_argument("--seed", action="store_true", help="perform the seed")

    # ---------------------------------------------------------------- data ---
    COURSES = [
        {"name": "Kompyuter savodxonligi", "slug": "computer-literacy", "category": "Umumiy", "cat_slug": "umumiy", "weeks": 8, "price": Decimal("450000.00"), "status": "published", "summary": "Xaridorlargar uchun zamonaviy kompyuter kursi.", "note": "2 oy"},
        {"name": "Frontend dasturlash", "slug": "frontend", "category": "Frontend", "cat_slug": "frontend", "weeks": 24, "price": Decimal("900000.00"), "status": "published", "summary": "HTML, CSS va JavaScript asoslari.", "note": "6 oy"},
        {"name": "Python Backend", "slug": "python-backend", "category": "Backend", "cat_slug": "backend", "weeks": 24, "price": Decimal("1000000.00"), "status": "published", "summary": "Django, REST, SQL va boshqa yo‘lgan manbalari.", "note": "6 oy"},
        {"name": "Full Stack dasturlash", "slug": "fullstack", "category": "Full Stack", "cat_slug": "full-stack", "weeks": 40, "price": Decimal("1300000.00"), "status": "published", "summary": "Frontend, backend, baza va muhitlar.", "note": "10 oy"},
        {"name": "UI/UX dizayn", "slug": "ux-design", "category": "Dizayn", "cat_slug": "dizayn", "weeks": 16, "price": Decimal("850000.00"), "status": "published", "summary": "Foydalanuvchi tajribasi va dizayn prototiplash.", "note": "4 oy"},
        {"name": "Flutter mobil dasturlash", "slug": "flutter", "category": "Mobile", "cat_slug": "mobile", "weeks": 24, "price": Decimal("1000000.00"), "status": "published", "summary": "Foydalanuvchi interfeysi va mobil qulaylik.", "note": "6 oy"},
        {"name": "Data Analytics", "slug": "data-analytics", "category": "Ma'lumotlar", "cat_slug": "malumotlar", "weeks": 20, "price": Decimal("1100000.00"), "status": "published", "summary": "Statistika, vizualizatsiya va tahlil.", "note": "5 oy"},
        {"name": "Bolalar uchun dasturlash", "slug": "kids-coding", "category": "Bolalar", "cat_slug": "bolalar", "weeks": 16, "price": Decimal("600000.00"), "status": "published", "summary": "Boltalar uchun o‘yinli dasturlash o‘rgatish.", "note": "4 oy"},
    ]
    TEACHERS = [
        ("Aziz Karimov", "Frontend"),
        ("Madina Rasulova", "Python Backend"),
        ("Sardor Olimov", "Full Stack"),
        ("Nilufar Ergasheva", "UI/UX"),
        ("Bekzod Tursunov", "Flutter"),
        ("Shahnoza Qodirova", "Data Analytics"),
        ("Dilshod Rahimov", "Kompyuter savodxonligi"),
        ("Mohira Ismoilova", "Bolalar uchun dasturlash"),
    ]

    GROUPS = [
        # (name, course_name, teacher_full_name, start_offset, end_offset, capacity, status)
        ("CS-01", "Kompyuter savodxonligi", "Dilshod Rahimov", 0, 56, 5, "active"),
        ("FE-01", "Frontend dasturlash", "Aziz Karimov", 0, 168, 5, "active"),
        ("FE-02", "Frontend dasturlash", "Nilufar Ergasheva", 60, 228, 5, "planned"),
        ("PY-01", "Python Backend", "Madina Rasulova", 0, 168, 5, "active"),
        ("PY-02", "Python Backend", "Madina Rasulova", 60, 228, 5, "planned"),
        ("FS-01", "Full Stack dasturlash", "Sardor Olimov", 0, 280, 5, "active"),
        ("UX-01", "UI/UX dizayn", "Nilufar Ergasheva", 0, 112, 5, "active"),
        ("FL-01", "Flutter mobil dasturlash", "Bekzod Tursunov", 0, 168, 5, "active"),
        ("DA-01", "Data Analytics", "Shahnoza Qodirova", 0, 140, 5, "active"),
        ("KD-01", "Bolalar uchun dasturlash", "Mohira Ismoilova", 0, 112, 5, "active"),
    ]

    QUIZZES = [
        ("Kompyuter savodxonligi - kirish", "Kompyuter savodxonligi", True, 900),
        ("HTML va CSS asoslari", "Frontend dasturlash", False, 900),
        ("JavaScript asoslari", "Frontend dasturlash", False, 900),
        ("Python asoslari", "Python Backend", False, 900),
        ("Django va HTTP asoslari", "Python Backend", False, 900),
        ("SQL asoslari", "Python Backend", False, 900),
        ("UI/UX asoslari", "UI/UX dizayn", False, 900),
        ("Algoritmik fikrlash", "Kompyuter savodxonligi", False, 900),
    ]

    # Student full names (Uzbek) used for demo profiles
    STUDENT_NAMES = [
        "Alijon Valiyev", "Gulnora Karimova", "Jasur Rahimov", "Madina Ismoilova",
        "Sardor Xolikov", "Nodira Yuldasheva", "Azizbek Tursunov", "Shahnoza Qodirova",
        "Dilshod Nurmatov", "Mohira Ergasheva", "Bekzod Olimov", "Nilufar Rasulova",
        "Javohir Karimov", "Sevara Sodikova", "Ruslan Aliyev", "Madina Tursunova",
        "Azizbek Xolikov", "Gulnoza Ismoilova", "Jasur Rahimov", "Madina Karimova",
        "Sardor Valiyev", "Nodira Yuldasheva", "Azizbek Tursunov", "Shahnoza Qodirova",
        "Dilshod Nurmatov", "Mohira Ergasheva", "Bekzod Olimov", "Nilufar Rasulova",
        "Javohir Karimov", "Sevara Sodikova", "Ruslan Aliyev", "Madina Tursunova",
        "Alijon Xolikov", "Gulnora Ismoilova", "Jasur Rahimov", "Madina Karimova",
        "Sardor Valiyev", "Nodira Yuldasheva", "Azizbek Tursunov", "Shahnoza Qodirova",
    ]
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.log = []
        self.dry_run = False
        self.counts = {}

    def _log(self, *parts):
        line = " ".join(str(p) for p in parts)
        self.log.append(line)
        self.stdout.write(line)

    def _now(self, days=0):
        return timezone.now() + D(days=days)

    def seed_categories(self):
        created = 0
        existing = 0
        for item in self.COURSES:
            slug = item.get("cat_slug") or slugify(item["category"], allow_unicode=True)
            obj, created_flag = CourseCategory.objects.get_or_create(
                slug=slug, defaults={"name": item["category"]}
            )
            created += int(created_flag)
            if not created_flag:
                existing += 1
        self.counts["categories"] = {"created": created, "existing": existing}
        self._log("[kategoriya]", "yaratildi=%d mavjud=%d" % (created, existing))
        return {"created": created, "existing": existing}

    def seed_teachers_and_users(self):
        created = 0
        existing = 0
        teachers = []
        for full_name, specialization in self.TEACHERS:
            email = full_name.lower().replace(" ", "") + "@educenter.uz"
            user, created_flag = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "role": User.Role.TEACHER,
                    "status": User.Status.ACTIVE,
                    "is_staff": False,
                    "is_superuser": False,
                    "password": self._user_password(),
                },
            )
            if created_flag:
                created += 1
                TeacherProfile.objects.get_or_create(user=user, defaults={"specialization": specialization})
                teachers.append(user.teacher_profile)
                self._log("[o'qituvchi] yaratildi=" + full_name)
            else:
                existing += 1
                if not user.teacher_profile:
                    TeacherProfile.objects.create(user=user, specialization=specialization)
                    self._log("[o'qituvchi] profil qo'shildi=" + full_name)
        self.counts["teachers"] = {"created": created, "existing": existing}
        return {"created": created, "existing": existing}, teachers
    def _user_password(self):
        # Demo faqat: parolni hard-qilmoqlamaymiz, lokal generatsiya qilamiz va chop etmaymiz.
        return secrets.token_urlsafe(16)

    def seed_superadmin(self):
        email = "demo-superadmin@educenter.uz"
        user, created_flag = User.objects.get_or_create(
            email=email,
            defaults={
                "full_name": "Demo Superadmin",
                "role": User.Role.SUPERADMIN,
                "status": User.Status.ACTIVE,
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
                "password": self._user_password(),
            },
        )
        if created_flag:
            self.counts["superadmin"] = {"created": 1, "existing": 0}
            self._log("[superadmin] yaratildi=" + email)
        else:
            self.counts["superadmin"] = {"created": 0, "existing": 1}
            self._log("[superadmin] mavjud=" + email)
        self.superadmin = user
        return self.counts["superadmin"]

    def seed_admins(self):
        created = 0
        existing = 0
        admins = []
        for i in (1, 2):
            email = "demo-admin-%d@educenter.uz" % i
            full_name = "Demo Admin %d" % i
            user, created_flag = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "role": User.Role.ADMIN,
                    "status": User.Status.ACTIVE,
                    "is_staff": True,
                    "is_superuser": False,
                    "is_active": True,
                    "password": self._user_password(),
                },
            )
            if created_flag:
                created += 1
                admins.append(user)
                self._log("[admin] yaratildi=" + email)
            else:
                existing += 1
                admins.append(user)
        self.counts["admins"] = {"created": created, "existing": existing}
        self.admins = admins
        return {"created": created, "existing": existing}

    def seed_students(self):
        created = 0
        existing = 0
        profiles = []
        for i in range(1, 41):
            email = "demo-student-%02d@educenter.uz" % i
            full_name = "Demo Talaba %02d" % i
            user, created_flag = User.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "role": User.Role.STUDENT,
                    "status": User.Status.PENDING,
                    "is_staff": False,
                    "is_superuser": False,
                    "is_active": True,
                    "password": self._user_password(),
                },
            )
            if created_flag:
                created += 1
            else:
                existing += 1
            profile, profile_created = StudentProfile.objects.get_or_create(
                user=user, defaults={"application_status": StudentProfile.ApplicationStatus.PENDING}
            )
            if profile_created:
                self._log("[talaba] profil yaratildi=" + email)
            if profile.application_status == StudentProfile.ApplicationStatus.PENDING:
                review_application(profile.pk, self.superadmin, approved=True, note="Demo o'quvchi qabul qilindi.")
            profiles.append(profile)
        self.counts["students"] = {"created": created, "existing": existing}
        self.student_profiles = profiles
        return {"created": created, "existing": existing}
    def seed_courses(self):
        """Create courses for each category."""
        created = 0
        existing = 0
        courses = {}
        for item in self.COURSES:
            category = CourseCategory.objects.get(slug=item["cat_slug"])
            defaults = {
                "name": item["name"],
                "description": item["summary"],
                "duration_weeks": item["weeks"],
                "price": item["price"],
                "category": category,
                "status": item["status"],
                "created_by": self.superadmin,
            }
            obj, created_flag = Course.objects.get_or_create(slug=item["slug"], defaults=defaults)
            if created_flag:
                created += 1
                courses[item["name"]] = obj
                self._log("[kurs] yaratildi=" + item["name"])
            else:
                existing += 1
                changed = False
                for field, value in defaults.items():
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        changed = True
                if changed:
                    obj.save()
                courses[item["name"]] = obj
        self.counts["courses"] = {"created": created, "existing": existing}
        self.courses = courses
        return {"created": created, "existing": existing}

    def seed_groups(self):
        created = 0
        existing = 0
        updated = 0
        groups = {}
        today = timezone.localdate()
        for name, course_name, teacher_full_name, start_off, end_off, capacity, status in self.GROUPS:
            course = Course.objects.get(name=course_name)
            teacher_email = teacher_full_name.lower().replace(" ", "") + "@educenter.uz"
            teacher_user = User.objects.get(email=teacher_email)
            teacher_profile = teacher_user.teacher_profile
            start_date = today + D(days=start_off)
            end_date = today + D(days=end_off)
            defaults = {
                "course": course,
                "teacher": teacher_profile,
                "start_date": start_date,
                "end_date": end_date,
                "capacity": capacity,
                "status": status,
                "is_active": True,
            }
            obj, created_flag = StudyGroup.objects.get_or_create(name=name, defaults=defaults)
            if created_flag:
                created += 1
                self._log("[guruh] yaratildi=" + name)
            else:
                changed = False
                for field, value in defaults.items():
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        changed = True
                if changed:
                    obj.save()
                    updated += 1
                    self._log("[guruh] yangilandi=" + name)
                else:
                    existing += 1
            groups[name] = obj
        self.counts["groups"] = {"created": created, "existing": existing, "updated": updated}
        self.groups = groups
        return {"created": created, "existing": existing, "updated": updated}

    def seed_enrollments(self):
        active_group_names = [
            "CS-01", "FE-01", "PY-01", "FS-01", "UX-01", "FL-01", "DA-01", "KD-01"
        ]
        created = 0
        existing = 0
        skipped = 0
        idx = 0
        for group_name in active_group_names:
            group = self.groups[group_name]
            for _ in range(5):
                if idx >= len(self.student_profiles):
                    break
                profile = self.student_profiles[idx]
                idx += 1
                try:
                    with transaction.atomic():
                        enroll_student(student_id=profile.pk, group_id=group.pk, actor=self.superadmin)
                    created += 1
                except Exception:
                    existing += 1
                    skipped += 1
        self.counts["enrollments"] = {"created": created, "existing": existing, "skipped": skipped}
        return {"created": created, "existing": existing, "skipped": skipped}
    def seed_quizzes(self):
        created = 0
        existing = 0
        updated = 0
        quizzes = {}
        for index, (title, course_name, published, duration) in enumerate(self.QUIZZES):
            is_published = index < 5  # 5 nashr etilgan, qolganlari qoralama (model’da "review" holati yo‘q)
            course = Course.objects.get(name=course_name)
            slug = slugify(title, allow_unicode=True)
            defaults = {
                "course": course,
                "description": course_name + " bo‘yicha demo test.",
                "duration_seconds": duration,
                "attempt_limit": 1,
                "status": Quiz.Status.PUBLISHED if is_published else Quiz.Status.DRAFT,
                "is_active": True,
                "created_by": self.superadmin,
            }
            obj, created_flag = Quiz.objects.get_or_create(slug=slug, defaults=defaults)
            if created_flag:
                created += 1
                self._log("[test] yaratildi=" + title)
            else:
                changed = False
                for field, value in defaults.items():
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        changed = True
                if changed:
                    obj.save()
                    updated += 1
                    self._log("[test] yangilandi=" + title)
                else:
                    existing += 1
            quizzes[title] = obj
        self.counts["quizzes"] = {"created": created, "existing": existing, "updated": updated}
        self.quizzes = quizzes
        return {"created": created, "existing": existing, "updated": updated}
    def seed_quiz_versions(self):
        created = 0
        existing = 0
        updated = 0
        for title, quiz in self.quizzes.items():
            defaults = {
                "instructions": quiz.title + " uchun demo versiya.",
                "duration_seconds": quiz.duration_seconds,
                "attempt_limit": quiz.attempt_limit,
                "published_at": timezone.now(),
            }
            obj, created_flag = QuizVersion.objects.get_or_create(quiz=quiz, version_number=1, defaults=defaults)
            if created_flag:
                created += 1
            else:
                # Faollashtirilgan QuizVersion ni yangilashga ruxsat yo'q (model cheklovi).
                # Agar maydonlar o'zgarmagan bo'lsa, faqat existing hisoblaymiz.
                try:
                    obj.full_clean()
                    existing += 1
                except ValidationError:
                    existing += 1
        self.counts["quiz_versions"] = {"created": created, "existing": existing, "updated": updated}
        return {"created": created, "existing": existing, "updated": updated}
    def seed_quiz_questions(self):
        created = 0
        existing = 0
        updated = 0
        for title, quiz in self.quizzes.items():
            version = quiz.versions.first()
            for pos in range(1, 11):
                prompt = "%s — %d-savol" % (quiz.title, pos)
                q_defaults = {
                    "question_type": Question.Type.SINGLE_CHOICE,
                    "prompt": prompt,
                    "explanation": "Bu savol demo ma’lumotlaridan yaratildi.",
                    "points": Decimal("10.00"),
                    "position": pos,
                }
                question, q_created = Question.objects.get_or_create(quiz=quiz, position=pos, defaults=q_defaults)
                if q_created:
                    created += 1
                else:
                    q_changed = False
                    for field, value in q_defaults.items():
                        if getattr(question, field) != value:
                            setattr(question, field, value)
                            q_changed = True
                    if q_changed:
                        question.save()
                        updated += 1
                    else:
                        existing += 1

                vq_defaults = {
                    "question_type": Question.Type.SINGLE_CHOICE,
                    "prompt": prompt,
                    "explanation": question.explanation,
                    "points": question.points,
                    "position": pos,
                }
                vq, vq_created = VersionQuestion.objects.get_or_create(version=version, position=pos, defaults=vq_defaults)
                if vq_created:
                    created += 1
                else:
                    # Published VersionQuestion ni yangilashga ruxsat yo'q.
                    existing += 1

                correct_position = (pos % 4) + 1
                for cpos in range(1, 5):
                    choice_defaults = {
                        "text": "%s variant %d" % (prompt, cpos),
                        "is_correct": cpos == correct_position,
                        "position": cpos,
                    }
                    ch, ch_created = Choice.objects.get_or_create(question=question, position=cpos, defaults=choice_defaults)
                    if ch_created:
                        created += 1
                    else:
                        ch_changed = False
                        for field, value in choice_defaults.items():
                            if getattr(ch, field) != value:
                                setattr(ch, field, value)
                                ch_changed = True
                        if ch_changed:
                            ch.save()
                            updated += 1
                        else:
                            existing += 1

                    vch_defaults = {
                        "text": ch.text,
                        "is_correct": ch.is_correct,
                        "position": cpos,
                    }
                    vch, vch_created = VersionChoice.objects.get_or_create(question=vq, position=cpos, defaults=vch_defaults)
                    if vch_created:
                        created += 1
                    else:
                        # Published VersionChoice ni yangilashga ruxsat yo'q.
                        existing += 1
        self.counts["quiz_questions"] = {"created": created, "existing": existing, "updated": updated}
        return {"created": created, "existing": existing, "updated": updated}
    def seed_quiz_attempts(self):
        created = 0
        existing = 0
        skipped = 0
        student_idx = 0

        for title, quiz in self.quizzes.items():
            version = quiz.versions.first()
            max_score = sum(vq.points for vq in version.questions.all())

            # Yakunlangan urinishlar (har bir test uchun 4 ta)
            for _ in range(4):
                if student_idx >= len(self.student_profiles):
                    break
                profile = self.student_profiles[student_idx]
                student_idx += 1
                attempt = QuizAttempt.objects.filter(version=version, student=profile).first()
                if attempt:
                    existing += 1
                    continue
                started = self._now(days=-2)
                submitted = started + D(minutes=20)
                attempt = QuizAttempt.objects.create(
                    version=version,
                    student=profile,
                    started_at=started,
                    deadline_at=started + D(hours=1),
                    submitted_at=submitted,
                    status=QuizAttempt.Status.SUBMITTED,
                    score=Decimal("0.00"),
                    max_score=max_score,
                    needs_review=False,
                )
                score = Decimal("0.00")
                for vq in version.questions.all().order_by("position"):
                    correct_choice = vq.choices.filter(is_correct=True).first()
                    wrong_choice = vq.choices.filter(is_correct=False).first()
                    is_correct = (vq.position % 3 == 0)
                    selected = correct_choice if is_correct else wrong_choice
                    answer = Answer.objects.create(
                        attempt=attempt,
                        question=vq,
                        response_text="",
                        is_correct=is_correct,
                        points_awarded=vq.points if is_correct else Decimal("0.00"),
                        answered_at=submitted,
                    )
                    if selected:
                        answer.selected_choices.add(selected)
                    score += vq.points if is_correct else Decimal("0.00")
                attempt.score = score
                attempt.save(update_fields=["score"])
                created += 1

            # Faol urinishlar (har bir test uchun 1 ta, javob yo‘q)
            if student_idx < len(self.student_profiles):
                profile = self.student_profiles[student_idx]
                student_idx += 1
                attempt = QuizAttempt.objects.filter(
                    version=version, student=profile, status=QuizAttempt.Status.IN_PROGRESS
                ).first()
                if not attempt:
                    QuizAttempt.objects.create(
                        version=version,
                        student=profile,
                        started_at=self._now(),
                        deadline_at=self._now(days=1),
                        status=QuizAttempt.Status.IN_PROGRESS,
                        score=Decimal("0.00"),
                        max_score=max_score,
                        needs_review=False,
                    )
                    created += 1
                else:
                    existing += 1

        self.counts["quiz_attempts"] = {"created": created, "existing": existing, "skipped": skipped}
        return {"created": created, "existing": existing, "skipped": skipped}
    def seed_competitions(self):
        created = 0
        existing = 0
        updated = 0
        now = timezone.now()
        specs = [
            ("Frontend Challenge", "frontend-challenge", "Frontend dasturlash bo‘yicha yakunlangan demo musobaqa.", "HTML va CSS asoslari", now - D(days=12), now - D(days=10), now - D(days=5), "archived", now - D(days=4)),
            ("Python Battle", "python-battle", "Python Backend bo‘yicha faol demo musobaqa.", "Python asoslari", now - D(days=3), now - D(days=2), now + D(days=5), "published", None),
            ("IT Bilimdon", "it-bilimdon", "Umumiy IT bo‘yicha kelajakdagi demo musobaqa.", "Algoritmik fikrlash", now + D(days=8), now + D(days=10), now + D(days=20), "published", None),
        ]
        for title, slug, description, quiz_title, reg_deadline, starts, ends, status, results_published in specs:
            quiz = self.quizzes[quiz_title]
            version = quiz.versions.first()
            max_score = sum(vq.points for vq in version.questions.all())
            defaults = {
                "description": description,
                "category": "Demo",
                "rules": "Demo musobaqa qoidalari.",
                "quiz_version": version,
                "registration_deadline": reg_deadline,
                "starts_at": starts,
                "ends_at": ends,
                "max_participants": 20,
                "entry_fee": Decimal("0.00"),
                "allow_multiple_attempts": False,
                "time_limit_seconds": 900,
                "passing_score": Decimal("50.00") if max_score >= 50 else Decimal("0.00"),
                "leaderboard_enabled": True,
                "certificates_enabled": False,
                "results_published_at": results_published,
                "status": status,
                "created_by": self.superadmin,
            }
            obj, created_flag = Competition.objects.get_or_create(slug=slug, defaults=defaults)
            if created_flag:
                created += 1
                self._log("[musobaqa] yaratildi=" + title)
            else:
                changed = False
                for field, value in defaults.items():
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        changed = True
                if changed:
                    obj.save()
                    updated += 1
                    self._log("[musobaqa] yangilandi=" + title)
                else:
                    existing += 1
        self.counts["competitions"] = {"created": created, "existing": existing, "updated": updated}
        return {"created": created, "existing": existing, "updated": updated}
    def seed_news(self):
        created = 0
        existing = 0
        updated = 0
        category, _ = PostCategory.objects.get_or_create(slug="yangiliklar", defaults={"name": "Yangiliklar"})
        now = timezone.now()
        specs = [
            ("Yangi Frontend guruhiga qabul boshlandi", "frontend-qabul", "Frontend dasturlash kursiga yangi guruhlarga qabul ochildi.", True, now - D(days=5)),
            ("Python Backend ochiq darsi", "python-opens-door", "Python Backend kursi uchun ochiq dars mavjud.", True, now - D(days=4)),
            ("O'quvchilar loyihalari taqdimoti", "projects-demo", "Talabalar yechimlarini taqdim etuvchi ochiq uitshunuv.", True, now - D(days=3)),
            ("Frontend Challenge natijalari", "frontend-results", "Frontend musobaqasi yakunlandi va reyting nashr etildi.", True, now - D(days=2)),
            ("UI/UX portfolio uchrashuvi", "ux-meetup", "UI/UX dizayn o'quvchilari portfoliolarini ulashadi.", True, now - D(days=1)),
            ("IT Bilimdon musobaqasiga taklif", "it-challenge", "Kelajakdagi IT Bilimdon musobaqasiga ro'yxatdan o'ting.", False, None),
        ]
        for title, slug, summary, published, published_at in specs:
            defaults = {
                "summary": summary,
                "content": summary + " Bu demo yangilikdir.",
                "category": category,
                "author": self.superadmin,
                "status": Post.Status.PUBLISHED if published else Post.Status.DRAFT,
                "published_at": published_at if published else None,
                "meta_title": title,
                "meta_description": summary[:160],
                "view_count": 0,
            }
            obj, created_flag = Post.objects.get_or_create(slug=slug, defaults=defaults)
            if created_flag:
                created += 1
            else:
                changed = False
                for field, value in defaults.items():
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        changed = True
                if changed:
                    obj.save()
                    updated += 1
                else:
                    existing += 1
        self.counts["news"] = {"created": created, "existing": existing, "updated": updated}
        return {"created": created, "existing": existing, "updated": updated}
    def seed_notifications(self):
        created = 0
        existing = 0
        users = [self.superadmin] + self.admins + [p.user for p in self.student_profiles[:10]]
        kinds = [c for c, _ in Notification.Kind.choices]
        for i, user in enumerate(users):
            for j in range(2):
                kind = kinds[(i + j) % len(kinds)]
                title = "Demo bildirishnoma %d" % (i + 1)
                message = "Bu %s uchun demo xabardir." % user.email
                dedupe_key = "demo_seed:%s:%d:%d" % (user.email, i, j)
                obj, created_flag = Notification.objects.get_or_create(
                    user=user, dedupe_key=dedupe_key,
                    defaults={
                        "kind": kind,
                        "title": title,
                        "message": message,
                        "target_url": "",
                        "read_at": None if (i + j) % 3 else timezone.now(),
                        "email_sent_at": None,
                    },
                )
                if created_flag:
                    created += 1
                    self._log("[bildirishnoma] yaratildi=" + user.email)
                else:
                    existing += 1
        self.counts["notifications"] = {"created": created, "existing": existing}
        return {"created": created, "existing": existing}

    def seed_competition_participants_and_results(self):
        from apps.competitions.models import CompetitionResult
        comp = Competition.objects.get(slug="frontend-challenge")
        students = self.student_profiles[:10]
        created_reg = 0
        existing_reg = 0
        created_res = 0
        existing_res = 0
        now = timezone.now()
        for index, profile in enumerate(students):
            reg, reg_created = CompetitionRegistration.objects.get_or_create(
                competition=comp, student=profile,
                defaults={"status": CompetitionRegistration.Status.REGISTERED, "registered_at": now - D(days=10)},
            )
            if reg_created:
                created_reg += 1
            else:
                existing_reg += 1
                if reg.status != CompetitionRegistration.Status.REGISTERED:
                    reg.status = CompetitionRegistration.Status.REGISTERED
                    reg.save(update_fields=["status"])
            attempt = QuizAttempt.objects.filter(competition_registration=reg).first()
            if not attempt:
                version = comp.quiz_version
                attempt = QuizAttempt.objects.create(
                    version=version,
                    student=profile,
                    competition_registration=reg,
                    started_at=now - D(days=6),
                    deadline_at=now - D(days=5),
                    submitted_at=now - D(days=5),
                    status=QuizAttempt.Status.SUBMITTED,
                    score=Decimal("75.00"),
                    max_score=Decimal("100.00"),
                    needs_review=False,
                )
            result, res_created = CompetitionResult.objects.get_or_create(
                registration=reg,
                defaults={
                    "attempt": attempt,
                    "score": Decimal("75.00"),
                    "max_score": Decimal("100.00"),
                    "elapsed_seconds": 1200,
                    "passed": True,
                    "rank": index + 1,
                },
            )
            if res_created:
                created_res += 1
            else:
                existing_res += 1
                result.score = Decimal("75.00")
                result.max_score = Decimal("100.00")
                result.passed = True
                result.rank = index + 1
                result.save(update_fields=["score", "max_score", "passed", "rank"])
            PointTransaction.objects.get_or_create(
                student=profile,
                source_type=PointTransaction.SourceType.COMPETITION_RESULT,
                competition_result=result,
                defaults={"points": result.score, "note": "Demo musobaqa balli", "created_by": self.superadmin},
            )
        self.counts["competition_registrations"] = {"created": created_reg, "existing": existing_reg}
        self.counts["competition_results"] = {"created": created_res, "existing": existing_res}
        return {"created": created_reg + created_res, "existing": existing_reg + existing_res}

    def seed_lessons(self):
        """Create lessons for active groups with realistic Uzbek topics."""
        created = 0
        existing = 0
        updated = 0
        lessons_spec = {
            "CS-01": [
                ("Operatsion tizimga kirish", 1),
                ("Fayl tizimini boshqarish", 2),
                ("Internet va brauzerlar", 3),
                ("Text editorlar bilan ishlash", 4),
                ("Elektron hisoblash jadvali (Excel)", 5),
            ],
            "FE-01": [
                ("HTML strukturasi va teglar", 1),
                ("CSS stilini qo'llash", 2),
                ("Flexbox va Grid", 3),
                ("JavaScript o'zgaruvchilar va funksiyalar", 4),
                ("DOM bilan ishlash", 5),
            ],
            "PY-01": [
                ("Python o'zgaruvchilar va ma'lumot turleri", 1),
                ("Shart operatorlari va tsikllar", 2),
                ("Funksiyalar va modullar", 3),
                ("Ob'yontli dasturlash (OOP)", 4),
                ("Fayl bilan ishlash", 5),
            ],
            "FS-01": [
                ("Full-stack arxitektura", 1),
                ("REST API asoslari", 2),
                ("Django modellar va migrations", 3),
                ("Frontend bilan bog'lash", 4),
                ("Deploy qilish", 5),
            ],
            "UX-01": [
                ("UI/UX dizayn tushunchalari", 1),
                ("Foydalanuvchi izohini ajratish", 2),
                ("Figma asoslari", 3),
                ("Prototip ishlab chiqish", 4),
                ("Usability test", 5),
            ],
            "FL-01": [
                ("Flutter o'rnatish va kunlanish", 1),
                ("Widgetlar bilan ishlash", 2),
                ("Navigation va routing", 3),
                ("State management", 4),
                ("API integration", 5),
            ],
            "DA-01": [
                ("Ma'lumotlar tahlili kirish", 1),
                ("Pandas bilan ishlash", 2),
                ("Ma'lumotlarni vizualizatsiya qilish", 3),
                ("Statistik usullarla tahlil", 4),
                ("Natijalarni taqdim etish", 5),
            ],
            "KD-01": [
                ("Dasturlashga kirish (o'yin uslubida)", 1),
                ("Scratch'da birinchi loyihalar", 2),
                ("Lo'iq tasavvurlar", 3),
                ("Oddiy o'yin yaratish", 4),
                ("Loyihalarni taqdim etish", 5),
            ],
        }
        today = timezone.localdate()
        for group_name, lessons in lessons_spec.items():
            group = self.groups[group_name]
            teacher = group.teacher
            course = group.course
            start_date = group.start_date
            for topic, lesson_number in lessons:
                starts_at = timezone.make_aware(
                    timezone.datetime.combine(start_date + D(days=(lesson_number - 1) * 7), timezone.datetime.min.time().replace(hour=9))
                )
                ends_at = starts_at + D(hours=2)
                defaults = {
                    "teacher": teacher,
                    "starts_at": starts_at,
                    "ends_at": ends_at,
                    "topic": topic,
                    "notes": "%s bo‘yicha %d-dars" % (course.name, lesson_number),
                }
                obj, created_flag = Lesson.objects.get_or_create(
                    group=group, starts_at=starts_at, defaults=defaults
                )
                if created_flag:
                    created += 1
                else:
                    changed = False
                    for field, value in defaults.items():
                        if getattr(obj, field) != value:
                            setattr(obj, field, value)
                            changed = True
                    if changed:
                        obj.save()
                        updated += 1
                    else:
                        existing += 1
        self.counts["lessons"] = {"created": created, "existing": existing, "updated": updated}
        self._log("[dars]", "yaratildi=%d mavjud=%d yangilandi=%d" % (created, existing, updated))
        return {"created": created, "existing": existing, "updated": updated}

    def seed_attendance(self):
        """Mark attendance for enrolled students in each lesson."""
        created = 0
        existing = 0
        statuses = [
            Attendance.Status.PRESENT, Attendance.Status.PRESENT, Attendance.Status.PRESENT,
            Attendance.Status.LATE, Attendance.Status.ABSENT,
        ]
        from apps.academics.models import Enrollment

        for group_name, group in self.groups.items():
            if group.status != StudyGroup.Status.ACTIVE:
                continue
            lessons = Lesson.objects.filter(group=group).order_by("starts_at")
            enrollments = Enrollment.objects.filter(group=group, status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED])
            for lesson in lessons:
                for enrollment in enrollments:
                    status = statuses[(lesson.pk + enrollment.pk) % len(statuses)]
                    defaults = {
                        "status": status,
                        "note": "Demo davomat yozuvi." if status != Attendance.Status.PRESENT else "",
                        "marked_by": self.superadmin,
                    }
                    obj, created_flag = Attendance.objects.get_or_create(
                        lesson=lesson, student=enrollment.student, defaults=defaults
                    )
                    if created_flag:
                        created += 1
                    else:
                        changed = False
                        for field, value in defaults.items():
                            if getattr(obj, field) != value:
                                setattr(obj, field, value)
                                changed = True
                        if changed:
                            obj.save()
                        existing += 1
        self.counts["attendance"] = {"created": created, "existing": existing}
        self._log("[davomat]", "yaratildi=%d mavjud=%d" % (created, existing))
        return {"created": created, "existing": existing}

    def seed_invoices_and_payments(self):
        """Create invoices and payments for enrollments."""
        created_inv = 0
        existing_inv = 0
        created_pay = 0
        existing_pay = 0
        from apps.academics.models import Enrollment

        for group_name, group in self.groups.items():
            if group.status != StudyGroup.Status.ACTIVE:
                continue
            enrollments = Enrollment.objects.filter(group=group, status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED])
            for enrollment in enrollments:
                amount = group.course.price
                defaults = {
                    "amount": amount,
                    "currency": "UZS",
                    "status": Invoice.Status.PAID,
                }
                invoice, inv_created = Invoice.objects.get_or_create(
                    enrollment=enrollment, defaults=defaults
                )
                if inv_created:
                    created_inv += 1
                else:
                    existing_inv += 1
                # Create a manual payment for paid invoices
                if invoice.status == Invoice.Status.PAID:
                    pay_defaults = {
                        "provider": PaymentTransaction.Provider.MANUAL,
                        "amount": amount,
                        "currency": "UZS",
                        "status": PaymentTransaction.Status.SUCCEEDED,
                        "manual_reference": "MANUAL-DEMO-%d" % invoice.pk,
                        "note": "Demo to'lov (naqd/kassa)",
                        "recorded_by": self.superadmin,
                    }
                    pay, pay_created = PaymentTransaction.objects.get_or_create(
                        invoice=invoice,
                        provider=PaymentTransaction.Provider.MANUAL,
                        manual_reference=pay_defaults["manual_reference"],
                        defaults=pay_defaults,
                    )
                    if pay_created:
                        created_pay += 1
                    else:
                        existing_pay += 1
        self.counts["invoices"] = {"created": created_inv, "existing": existing_inv}
        self.counts["payments"] = {"created": created_pay, "existing": existing_pay}
        self._log("[hisob-faktura]", "yaratildi=%d mavjud=%d" % (created_inv, existing_inv))
        self._log("[to'lov]", "yaratildi=%d mavjud=%d" % (created_pay, existing_pay))
        return {"created": created_inv + created_pay, "existing": existing_inv + existing_pay}

    def seed_badges_and_certificates(self):
        """Create badges, award them to students, and issue certificates for passed competitions."""
        created_badge = 0
        existing_badge = 0
        created_student_badge = 0
        existing_student_badge = 0
        created_cert = 0
        existing_cert = 0

        badge_specs = [
            ("Yengil bosqich", "beginner", "Birinchi muvaffaqiyatli urinish uchun beriladigan nishon."),
            ("O'rta darajadagi", "intermediate", "Ikkeinchi muvaffaqiyat uchun beriladigan nishon."),
            ("Professional", "professional", "Uchinchi va undan yuqori muvaffaqiyat uchun beriladigan nishon."),
            ("Musobaqa g'alibi", "competition-winner", "Musobaqada g'aliba qozongan o'quvchiga beriladigan nishon."),
            ("Faol ishtirokchi", "active-participant", "Bir necha testlarga qatnashgan o'quvchi uchun."),
        ]

        for name, slug, description in badge_specs:
            badge, created_flag = Badge.objects.get_or_create(
                slug=slug, defaults={"name": name, "description": description, "is_active": True}
            )
            if created_flag:
                created_badge += 1
            else:
                existing_badge += 1

        # Award badges to top students
        top_students = self.student_profiles[:5]
        for profile in top_students:
            badge = Badge.objects.filter(slug="beginner").first()
            if badge:
                sb, sb_created = StudentBadge.objects.get_or_create(
                    student=profile, badge=badge,
                    defaults={
                        "reason": "Demo nishon berildi.",
                        "awarded_by": self.superadmin,
                    },
                )
                if sb_created:
                    created_student_badge += 1
                else:
                    existing_student_badge += 1

        # Certificates for passed competition results
        try:
            comp = Competition.objects.get(slug="frontend-challenge")
            registrations = CompetitionRegistration.objects.filter(competition=comp)
            for reg in registrations:
                try:
                    result = CompetitionResult.objects.get(registration=reg)
                except CompetitionResult.DoesNotExist:
                    continue
                cert, cert_created = Certificate.objects.get_or_create(
                    competition_result=result,
                    defaults={"issued_at": timezone.now()},
                )
                if cert_created:
                    created_cert += 1
                else:
                    existing_cert += 1
        except Competition.DoesNotExist:
            pass

        self.counts["badges"] = {"created": created_badge, "existing": existing_badge}
        self.counts["student_badges"] = {"created": created_student_badge, "existing": existing_student_badge}
        self.counts["certificates"] = {"created": created_cert, "existing": existing_cert}
        self._log("[nishon]", "yaratildi=%d mavjud=%d" % (created_badge, existing_badge))
        self._log("[talaba_nishoni]", "yaratildi=%d mavjud=%d" % (created_student_badge, existing_student_badge))
        self._log("[sertifikat]", "yaratildi=%d mavjud=%d" % (created_cert, existing_cert))
        return {"created": created_badge + created_student_badge + created_cert, "existing": existing_badge + existing_student_badge + existing_cert}

    def seed_consultation_requests(self):
        """Create consultation requests from demo visitors."""
        created = 0
        existing = 0
        specs = [
            ("Alijon Valiyev", "ali@example.uz", "+998901234567", "Frontend kursi haqida ma'lumot olish xohlayman.", "new"),
            ("Gulnora Karimova", "gulnora@example.uz", "", "Python Backend kursi narxi va muddati haqida so'rayman.", "contacted"),
            ("Jasur Rahimov", "", "+998909876543", "UI/UX dizayn kursiga ro'yxatdan o'tish uchun yordam kerak.", "closed"),
            ("Madina Ismoilova", "madina@example.uz", "+998934567890", "Bolalar dasturlash kursi haqida batafsil ma'lumot.", "new"),
            ("Sardor Xolikov", "sardor@example.uz", "", "Flutter mobil dasturlash bo'yicha konsultatsiya kerak.", "contacted"),
        ]
        now = timezone.now()
        for full_name, email, phone, message, status in specs:
            defaults = {
                "email": email,
                "phone_number": phone,
                "message": message,
                "status": status,
            }
            obj, created_flag = ConsultationRequest.objects.get_or_create(
                full_name=full_name, defaults=defaults
            )
            if created_flag:
                created += 1
            else:
                existing += 1
        self.counts["consultation_requests"] = {"created": created, "existing": existing}
        self._log("[konsultatsiya]", "yaratildi=%d mavjud=%d" % (created, existing))
        return {"created": created, "existing": existing}

    def seed_audit_events(self):
        """Create a few demo audit events."""
        created = 0
        existing = 0
        actors = [self.superadmin] + self.admins[:1]
        events = [
            (AuditEvent.EventType.LOGIN_SUCCESS, "Kirish muvaffaqiyatli.", {}),
            (AuditEvent.EventType.POST_PUBLISHED, "Yangilik nashr etildi.", {}),
            (AuditEvent.EventType.CONTACT_REQUEST, "Konsultatsiya so'rovi yuborildi.", {}),
        ]
        today = timezone.localdate()
        for actor in actors:
            for event_type, message, details in events:
                defaults = {
                    "email": actor.email,
                    "target_type": "demo",
                    "target_id": str(actor.pk),
                    "details": details,
                }
                obj, created_flag = AuditEvent.objects.get_or_create(
                    event_type=event_type, actor=actor, created_at__date=today,
                    defaults=defaults,
                )
                if created_flag:
                    created += 1
                else:
                    existing += 1
        self.counts["audit_events"] = {"created": created, "existing": existing}
        self._log("[audit]", "yaratildi=%d mavjud=%d" % (created, existing))
        return {"created": created, "existing": existing}

    def handle(self, *args, **options):
        dataset = options["dataset"]
        if dataset != "it_center":
            raise CommandError("Faqat 'it_center' dataset qo'llab-quvvatlanadi.")

        self.dry_run = bool(options["dry_run"])
        seed = bool(options["seed"])

        if self.dry_run and seed:
            self.stdout.write(self.style.WARNING("--dry-run va --seed birgalikda kiritilganda --dry-run qo‘llaniladi."))
        if not self.dry_run and not seed:
            self.stdout.write(self.style.NOTICE("Hech qanday amal kiritilmadi. --dry-run yoki --seed kiriting."))
            return

        if self.dry_run:
            self.stdout.write(self.style.NOTICE("Quruq ish (dry-run): hech qanday yozuv saqlanmaydi."))
            self._dry_run_plan()
            return

        with transaction.atomic():
            self.seed_categories()
            self.seed_superadmin()
            self.seed_courses()
            self.seed_teachers_and_users()
            self.seed_admins()
            self.seed_students()
            self.seed_groups()
            self.seed_enrollments()
            self.seed_lessons()
            self.seed_attendance()
            self.seed_invoices_and_payments()
            self.seed_quizzes()
            self.seed_quiz_versions()
            self.seed_quiz_questions()
            self.seed_quiz_attempts()
            self.seed_competitions()
            self.seed_competition_participants_and_results()
            self.seed_news()
            self.seed_notifications()
            self.seed_badges_and_certificates()
            self.seed_consultation_requests()
            self.seed_audit_events()

        self._print_summary()
        self.stdout.write(self.style.SUCCESS("Demo ma'lumotlar yuklandi (idempotent, qayta ishga tushirilsa dublikat yaratmaydi)."))

    def _dry_run_plan(self):
        plan = {
            "kategoriya": 8,
            "kurs": 8,
            "o'qituvchi": 8,
            "superadmin": 1,
            "admin": 2,
            "talaba": 40,
            "guruh": 10,
            "qabul_qilish": 40,
            "dars": 40,
            "davomat": 200,
            "hisob_faktura": 40,
            "to'lov": 40,
            "test": 8,
            "test_versiya": 8,
            "savol/version_tanlov": 800,
            "urinish": 40,
            "musobaqa": 3,
            "musobaqa_qatnashishi": 10,
            "musobaqa_natija": 10,
            "yangilik": 6,
            "bildirishnoma": 39,
            "nishon": 5,
            "talaba_nishoni": 5,
            "sertifikat": 10,
            "konsultatsiya": 5,
            "audit": 6,
        }
        for name, count in plan.items():
            self._log("[dry-run]", "%s: %d ta yozuv keltiriladi" % (name, count))

    def _print_summary(self):
        self.stdout.write("")
        self.stdout.write(self.style.NOTICE("Demo ma'lumotlar xulosa:"))
        order = [
            "categories", "courses", "teachers", "superadmin", "admins", "students", "groups",
            "enrollments", "lessons", "attendance", "invoices", "payments",
            "quizzes", "quiz_versions", "quiz_questions", "quiz_attempts",
            "competitions", "competition_registrations", "competition_results",
            "news", "notifications", "badges", "student_badges", "certificates",
            "consultation_requests", "audit_events",
        ]
        for key in order:
            if key not in self.counts:
                continue
            c = self.counts[key]
            parts = []
            for field in ("created", "existing", "updated", "skipped"):
                if field in c:
                    parts.append("%s=%d" % (field, c[field]))
            self.stdout.write("  %-30s %s" % (key, ", ".join(parts)))
