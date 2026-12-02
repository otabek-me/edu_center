from django.contrib.sitemaps.views import sitemap
from django.urls import path

from apps.content import views
from apps.content.sitemaps import (
    CompetitionSitemap,
    CourseSitemap,
    PostSitemap,
    StaticSitemap,
)

app_name = "public"

sitemaps = {
    "static": StaticSitemap,
    "courses": CourseSitemap,
    "news": PostSitemap,
    "competitions": CompetitionSitemap,
}

urlpatterns = [
    path("", views.home, name="home"),
    path("courses/", views.course_list, name="courses"),
    path("courses/<slug:slug>/", views.course_detail, name="course-detail"),
    path("teachers/", views.teacher_list, name="teachers"),
    path("news/", views.news_list, name="news"),
    path("news/<slug:slug>/", views.news_detail, name="news-detail"),
    path("about/", views.static_page, {"page": "about"}, name="about"),
    path("contact/", views.contact, name="contact"),
    path("faq/", views.static_page, {"page": "faq"}, name="faq"),
    path("privacy/", views.static_page, {"page": "privacy"}, name="privacy"),
    path("terms/", views.static_page, {"page": "terms"}, name="terms"),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="sitemap"),
    path("robots.txt", views.robots_txt, name="robots"),
]
