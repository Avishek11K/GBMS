from django.contrib import admin

from pyapp import models as m


class ImageInline(admin.TabularInline):
    model = m.RoomImage
    extra = 0


@admin.register(m.Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "phone", "created_at")
    list_filter = ("role",)
    search_fields = ("user__username", "user__email", "phone")


@admin.register(m.Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("title", "code", "landlord", "price", "status", "created_at")
    list_filter = ("status", "room_type")
    search_fields = ("title", "address", "code")
    inlines = [ImageInline]


@admin.register(m.Tenancy)
class TenancyAdmin(admin.ModelAdmin):
    list_display = ("tenant", "room", "monthly_rent", "is_active", "start_date")
    list_filter = ("is_active",)


@admin.register(m.Bill)
class BillAdmin(admin.ModelAdmin):
    list_display = ("tenancy", "month", "total", "paid_amount", "status", "due_date")
    list_filter = ("status",)


@admin.register(m.Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("category", "tenancy", "status", "urgent", "created_at")
    list_filter = ("status", "category", "urgent")


for model in (m.Application, m.Conversation, m.Message, m.Notification, m.Payment, m.TenancyRequest, m.Favorite):
    admin.site.register(model)
