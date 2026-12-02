from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.academics.models import Course, CourseCategory, TeacherProfile
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.content.models import ConsultationRequest, Post, PostCategory


@pytest.fixture
def public_content():
    admin = User.objects.create_superuser("root@example.com", "safe-test-password")
    category = CourseCategory.objects.create(name="Mathematics", slug="mathematics")
    published_course = Course.objects.create(
        name="Algebra",
        slug="algebra",
        description="A practical algebra course.",
        duration_weeks=12,
        price="500000.00",
        category=category,
        status=Course.Status.PUBLISHED,
    )
    Course.objects.create(
        name="Draft geometry",
        slug="draft-geometry",
        duration_weeks=10,
        price="0.00",
        category=category,
        status=Course.Status.DRAFT,
    )
    teacher_user = User.objects.create_user(
        "teacher@example.com",
        "safe-test-password",
        full_name="Active Teacher",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    TeacherProfile.objects.create(user=teacher_user, specialization="Mathematics")
    hidden_teacher_user = User.objects.create_user(
        "hidden@example.com",
        "safe-test-password",
        full_name="Pending Teacher",
        role=User.Role.TEACHER,
    )
    TeacherProfile.objects.create(user=hidden_teacher_user, specialization="Physics")

    post_category = PostCategory.objects.create(name="Markaz yangiliklari", slug="markaz")
    post = Post.objects.create(
        title="Yangi algebra kursi",
        slug="algebra-yangilik",
        summary="Algebra kursi haqida batafsil ma’lumot.",
        content="Birinchi xatboshi.\n\nIkkinchi xatboshi.",
        category=post_category,
        author=admin,
        status=Post.Status.PUBLISHED,
        published_at=timezone.now() - timedelta(minutes=5),
        meta_title="Maxsus SEO sarlavhasi",
    )
    Post.objects.create(
        title="Draft news",
        slug="draft-news",
        summary="Draft summary.",
        content="Internal draft.",
        category=post_category,
        author=admin,
        status=Post.Status.DRAFT,
    )
    Post.objects.create(
        title="Future news",
        slug="future-news",
        summary="Not yet published.",
        content="Future article.",
        category=post_category,
        author=admin,
        status=Post.Status.PUBLISHED,
        published_at=timezone.now() + timedelta(days=1),
    )
    return published_course, post


@pytest.mark.django_db
def test_home_and_course_pages_only_show_public_active_courses(client, public_content):
    client.get("/")
    response = client.get("/courses/")

    assert response.status_code == 200
    assert b"Algebra" in response.content
    assert b"Draft geometry" not in response.content
    assert client.get("/courses/algebra/").status_code == 200
    assert client.get("/courses/draft-geometry/").status_code == 404


@pytest.mark.django_db
def test_news_hides_draft_and_future_posts_and_increments_views(client, public_content):
    _, post = public_content

    response = client.get("/news/")
    assert response.status_code == 200
    assert b"Yangi algebra kursi" in response.content
    assert b"Draft news" not in response.content
    assert b"Future news" not in response.content

    response = client.get("/news/algebra-yangilik/")
    assert response.status_code == 200
    assert b"Maxsus SEO sarlavhasi" in response.content
    assert Post.objects.get(pk=post.pk).view_count == 1
    assert client.get("/news/draft-news/").status_code == 404
    assert client.get("/news/future-news/").status_code == 404


@pytest.mark.django_db
def test_news_search_and_category_filter(client, public_content):
    response = client.get("/news/?q=algebra&category=markaz")

    assert response.status_code == 200
    assert b"Yangi algebra kursi" in response.content
    assert b"Draft news" not in response.content


@pytest.mark.django_db
def test_public_teacher_page_hides_pending_teacher(client, public_content):
    response = client.get("/teachers/")

    assert response.status_code == 200
    assert b"Active Teacher" in response.content
    assert b"Pending Teacher" not in response.content


@pytest.mark.django_db
def test_contact_form_requires_consent_and_contact_method(client):
    cache.clear()
    url = "/contact/"
    response = client.post(
        url,
        {
            "full_name": "Test Student",
            "email": "",
            "phone_number": "",
            "message": "I want course advice.",
            "privacy_consent": "on",
        },
    )
    assert response.status_code == 200
    assert ConsultationRequest.objects.count() == 0

    response = client.post(
        url,
        {
            "full_name": "Test Student",
            "email": "",
            "phone_number": "+998901234567",
            "message": "I want course advice.",
            "privacy_consent": "on",
        },
    )

    assert response.status_code == 302
    request = ConsultationRequest.objects.get()
    assert request.phone_number == "+998901234567"
    assert AuditEvent.objects.filter(
        event_type=AuditEvent.EventType.CONTACT_REQUEST,
        target_id=str(request.pk),
    ).exists()


@pytest.mark.django_db
def test_contact_form_rejects_submission_without_privacy_consent(client):
    cache.clear()
    response = client.post(
        "/contact/",
        {
            "full_name": "Test Student",
            "email": "student@example.com",
            "phone_number": "",
            "message": "Please contact me.",
        },
    )

    assert response.status_code == 200
    assert ConsultationRequest.objects.count() == 0


@pytest.mark.django_db
def test_contact_form_rate_limits_repeated_submissions(client):
    cache.clear()
    payload = {
        "full_name": "Test Student",
        "email": "student@example.com",
        "phone_number": "",
        "message": "Please contact me.",
        "privacy_consent": "on",
    }

    for _ in range(5):
        response = client.post("/contact/", payload)
        assert response.status_code == 302
    response = client.post("/contact/", payload)

    assert response.status_code == 403
    assert ConsultationRequest.objects.count() == 5


@pytest.mark.django_db
def test_sitemap_and_robots_include_search_engine_metadata(client, public_content):
    sitemap_response = client.get("/sitemap.xml")
    robots_response = client.get("/robots.txt")

    assert sitemap_response.status_code == 200
    assert b"/courses/algebra/" in sitemap_response.content
    assert b"/news/algebra-yangilik/" in sitemap_response.content
    assert b"/leaderboard/" in sitemap_response.content
    assert b"future-news" not in sitemap_response.content
    assert robots_response.status_code == 200
    assert b"Sitemap: http://" in robots_response.content


@pytest.mark.django_db
def test_admin_can_publish_post_without_manually_entering_publish_date(client):
    admin = User.objects.create_user(
        "editor@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
        is_staff=True,
    )
    category = PostCategory.objects.create(name="E’lonlar", slug="elonlar")
    client.force_login(admin)

    response = client.post(
        "/admin/content/post/add/",
        {
            "title": "New published post",
            "slug": "new-published-post",
            "summary": "A new post summary.",
            "content": "Post content.",
            "category": category.pk,
            "status": Post.Status.PUBLISHED,
            "published_at": "",
            "_save": "Save",
        },
    )

    assert response.status_code == 302, response.context["adminform"].errors
    post = Post.objects.get(slug="new-published-post")
    assert post.author == admin
    assert post.published_at is not None
