from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Course
from apps.competitions.models import Competition
from apps.content.models import Post


class StaticSitemap(Sitemap):
    priority = 0.7
    changefreq = "weekly"

    def items(self):
        return [
            "public:home",
            "public:courses",
            "public:teachers",
            "public:news",
            "competitions:list",
            "rankings:leaderboard",
            "public:about",
            "public:contact",
            "public:faq",
            "public:privacy",
            "public:terms",
        ]

    def location(self, item):
        return reverse(item)


class CourseSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.8

    def items(self):
        return Course.objects.filter(is_active=True, status=Course.Status.PUBLISHED)

    def lastmod(self, item):
        return item.updated_at

    def location(self, item):
        return reverse("public:course-detail", kwargs={"slug": item.slug})


class PostSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return Post.objects.filter(status=Post.Status.PUBLISHED, published_at__lte=timezone.now())

    def lastmod(self, item):
        return item.updated_at

    def location(self, item):
        return reverse("public:news-detail", kwargs={"slug": item.slug})


class CompetitionSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.6

    def items(self):
        return Competition.objects.filter(status=Competition.Status.PUBLISHED)

    def lastmod(self, item):
        return item.updated_at

    def location(self, item):
        return reverse("competitions:detail", kwargs={"slug": item.slug})
