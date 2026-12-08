from django.contrib import admin

from .models import Notification, NotificationRecipient


class NotificationRecipientInline(admin.TabularInline):
    model = NotificationRecipient
    extra = 0
    readonly_fields = ("user", "read_at")
    can_delete = False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "sender", "created_at")
    search_fields = ("title", "message", "sender__email")
    readonly_fields = ("created_at",)
    inlines = (NotificationRecipientInline,)


@admin.register(NotificationRecipient)
class NotificationRecipientAdmin(admin.ModelAdmin):
    list_display = ("notification", "user", "read_at")
    search_fields = ("notification__title", "user__email")
    list_filter = ("read_at",)
