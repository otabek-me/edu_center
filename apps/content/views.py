from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import F
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django_ratelimit.decorators import ratelimit

from apps.academics.models import Course, TeacherProfile
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.content.forms import ConsultationRequestForm
from apps.content.models import Post, PostCategory


def home(request):
    courses = Course.objects.filter(is_active=True, status=Course.Status.PUBLISHED).select_related(
        "category"
    )[:3]
    posts = Post.objects.filter(
        status=Post.Status.PUBLISHED, published_at__lte=timezone.now()
    ).select_related("category", "author")[:3]
    teachers = TeacherProfile.objects.filter(
        is_active=True,
        user__is_active=True,
        user__status="active",
    ).select_related("user")[:4]
    return render(
        request,
        "public/home.html",
        {"courses": courses, "posts": posts, "teachers": teachers},
    )


def course_list(request):
    courses = Course.objects.filter(is_active=True, status=Course.Status.PUBLISHED).select_related(
        "category"
    )
    return render(request, "public/courses.html", {"courses": courses})


def course_detail(request, slug):
    course = get_object_or_404(
        Course.objects.select_related("category"),
        slug=slug,
        is_active=True,
        status=Course.Status.PUBLISHED,
    )
    return render(request, "public/course_detail.html", {"course": course})


def teacher_list(request):
    teachers = TeacherProfile.objects.filter(
        is_active=True,
        user__is_active=True,
        user__status="active",
    ).select_related("user")
    return render(request, "public/teachers.html", {"teachers": teachers})


def news_list(request):
    posts = Post.objects.filter(
        status=Post.Status.PUBLISHED, published_at__lte=timezone.now()
    ).select_related("category", "author")
    query = request.GET.get("q", "").strip()[:100]
    if query:
        posts = posts.filter(title__icontains=query) | posts.filter(summary__icontains=query)
    category_slug = request.GET.get("category", "").strip()
    if category_slug:
        posts = posts.filter(category__slug=category_slug)
    page_obj = Paginator(posts.distinct(), 9).get_page(request.GET.get("page"))
    categories = PostCategory.objects.filter(
        posts__status=Post.Status.PUBLISHED,
        posts__published_at__lte=timezone.now(),
    ).distinct()
    return render(
        request,
        "public/news.html",
        {
            "page_obj": page_obj,
            "categories": categories,
            "query": query,
            "selected_category": category_slug,
        },
    )


def news_detail(request, slug):
    now = timezone.now()
    post = get_object_or_404(
        Post.objects.select_related("category", "author").prefetch_related("tags"),
        slug=slug,
        status=Post.Status.PUBLISHED,
        published_at__lte=now,
    )
    Post.objects.filter(pk=post.pk).update(view_count=F("view_count") + 1)
    post.view_count += 1
    related_posts = (
        Post.objects.filter(
            category=post.category,
            status=Post.Status.PUBLISHED,
            published_at__lte=now,
        )
        .exclude(pk=post.pk)
        .order_by("-published_at")[:3]
    )
    return render(
        request,
        "public/news_detail.html",
        {"post": post, "related_posts": related_posts},
    )


def static_page(request, page):
    if page not in {"about", "faq", "privacy", "terms"}:
        raise Http404
    return render(request, f"public/{page}.html")


@require_http_methods(["GET", "POST"])
@ratelimit(key="ip", rate="5/h", method="POST", block=True)
def contact(request):
    selected_course = Course.objects.filter(
        slug=request.GET.get("course", ""),
        is_active=True,
        status=Course.Status.PUBLISHED,
    ).first()
    initial = {}
    if selected_course and request.method == "GET":
        initial["message"] = f"{selected_course.name} kursi haqida maslahat so‘rayman."
    form = ConsultationRequestForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        consultation = form.save()
        record_event(
            AuditEvent.EventType.CONTACT_REQUEST,
            target=consultation,
            details={"status": consultation.status},
        )
        messages.success(
            request,
            "So‘rovingiz qabul qilindi. Markazimiz siz bilan bog‘lanadi.",
        )
        return redirect("public:contact")
    return render(
        request,
        "public/contact.html",
        {"form": form, "selected_course": selected_course},
    )


def robots_txt(request):
    sitemap_url = request.build_absolute_uri("/sitemap.xml")
    return HttpResponse(
        f"User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /accounts/\nSitemap: {sitemap_url}\n",
        content_type="text/plain",
    )
