from django.contrib import admin, messages
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.content.models import ConsultationRequest, Post, PostCategory, Tag


class CenterAdminModel(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
        }

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)


@admin.register(PostCategory)
class PostCategoryAdmin(CenterAdminModel):
    list_display = ("name", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Tag)
class TagAdmin(CenterAdminModel):
    list_display = ("name", "slug")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Post)
class PostAdmin(CenterAdminModel):
    list_display = ("title", "category", "status", "author", "published_at", "view_count")
    list_filter = ("status", "category", "published_at")
    search_fields = ("title", "summary", "content")
    prepopulated_fields = {"slug": ("title",)}
    autocomplete_fields = ("category", "tags")
    exclude = ("author",)
    readonly_fields = ("view_count", "created_at", "updated_at")
    actions = ("publish_posts", "archive_posts")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("author", "category")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.author = request.user
        if obj.status == Post.Status.PUBLISHED and not obj.published_at:
            obj.published_at = timezone.now()
        super().save_model(request, obj, form, change)

    @admin.action(description="Publish selected posts")
    def publish_posts(self, request, queryset):
        count = 0
        for post in queryset.exclude(status=Post.Status.PUBLISHED):
            post.status = Post.Status.PUBLISHED
            post.published_at = post.published_at or timezone.now()
            post.save(update_fields=["status", "published_at", "updated_at"])
            record_event(
                AuditEvent.EventType.POST_PUBLISHED,
                actor=request.user,
                target=post,
            )
            count += 1
        self.message_user(request, f"{count} post(s) published.", level=messages.SUCCESS)

    @admin.action(description="Archive selected posts")
    def archive_posts(self, request, queryset):
        count = 0
        for post in queryset.exclude(status=Post.Status.ARCHIVED):
            post.status = Post.Status.ARCHIVED
            post.save(update_fields=["status", "updated_at"])
            record_event(
                AuditEvent.EventType.POST_ARCHIVED,
                actor=request.user,
                target=post,
            )
            count += 1
        self.message_user(request, f"{count} post(s) archived.", level=messages.SUCCESS)


@admin.register(ConsultationRequest)
class ConsultationRequestAdmin(CenterAdminModel):
    list_display = ("full_name", "email", "phone_number", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("full_name", "email", "phone_number", "message")
    readonly_fields = (
        "full_name",
        "email",
        "phone_number",
        "message",
        "created_at",
        "updated_at",
    )
    actions = ("mark_contacted", "close_requests")

    def has_add_permission(self, request):
        return False

    @admin.action(description="Mark selected requests as contacted")
    def mark_contacted(self, request, queryset):
        count = self._update_request_status(request, queryset, ConsultationRequest.Status.CONTACTED)
        self.message_user(request, f"{count} request(s) updated.", level=messages.SUCCESS)

    @admin.action(description="Close selected requests")
    def close_requests(self, request, queryset):
        count = self._update_request_status(request, queryset, ConsultationRequest.Status.CLOSED)
        self.message_user(request, f"{count} request(s) closed.", level=messages.SUCCESS)

    def _update_request_status(self, request, queryset, status):
        count = 0
        for consultation in queryset.exclude(status=status):
            consultation.status = status
            consultation.save(update_fields=["status", "updated_at"])
            record_event(
                AuditEvent.EventType.CONSULTATION_STATUS_CHANGED,
                actor=request.user,
                target=consultation,
                details={"status": status},
            )
            count += 1
        return count
