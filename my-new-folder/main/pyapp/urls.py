from django.contrib.auth import views as av
from django.urls import path, reverse_lazy

from pyapp.views import (applications as ap, auth, billing, chat, complaints, dashboard, notifications as nt,
                    payments as pay, profile, rooms, tenancy)
from pyapp.views import geo as geo_views, i18n as i18n_views

urlpatterns = [
    path("", auth.landing, name="landing"),
    path("register/", auth.register_view, name="register"),
    path("language/", i18n_views.set_language, name="set_language"),
    path("login/", auth.login_view, name="login"),
    path("logout/", auth.logout_view, name="logout"),
    path("verify-email/resend/", auth.resend_verification, name="resend_verification"),
    path("verify-email/<str:token>/", auth.verify_email, name="verify_email"),
    # password reset
    path("password-reset/", av.PasswordResetView.as_view(
        template_name="auth/password_reset.html", email_template_name="auth/password_reset_email.txt",
        subject_template_name="auth/password_reset_subject.txt",
        success_url=reverse_lazy("password_reset_done")), name="password_reset"),
    path("password-reset/sent/", av.PasswordResetDoneView.as_view(template_name="auth/password_reset_done.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", av.PasswordResetConfirmView.as_view(
        template_name="auth/password_reset_confirm.html", success_url=reverse_lazy("password_reset_complete")), name="password_reset_confirm"),
    path("reset/done/", av.PasswordResetCompleteView.as_view(template_name="auth/password_reset_complete.html"), name="password_reset_complete"),

    path("dashboard/", dashboard.dashboard, name="dashboard"),
    path("profile/", profile.profile_view, name="profile"),
    path("profile/password/", profile.ChangePassword.as_view(), name="password_change"),

    # rooms
    path("rooms/", rooms.room_list, name="room_list"),
    path("rooms/mine/", rooms.my_rooms, name="my_rooms"),
    path("rooms/new/", rooms.room_create, name="room_create"),
    path("rooms/<int:pk>/", rooms.room_detail, name="room_detail"),
    path("rooms/<int:pk>/edit/", rooms.room_edit, name="room_edit"),
    path("rooms/<int:pk>/delete/", rooms.room_delete, name="room_delete"),
    path("rooms/<int:pk>/status/", rooms.room_status, name="room_status"),
    path("rooms/<int:pk>/images/<int:img_pk>/delete/", rooms.image_delete, name="image_delete"),
    path("rooms/<int:pk>/images/<int:img_pk>/cover/", rooms.image_cover, name="image_cover"),
    path("rooms/<int:pk>/favorite/", rooms.favorite_toggle, name="favorite_toggle"),
    path("saved/", rooms.saved_rooms, name="saved_rooms"),

    # applications
    path("rooms/<int:pk>/apply/", ap.apply, name="apply"),
    path("applications/", ap.my_applications, name="my_applications"),
    path("applications/<int:pk>/delete/", ap.application_delete, name="application_delete"),
    path("manage/applications/", ap.landlord_applications, name="landlord_applications"),
    path("manage/applications/<int:pk>/<str:action>/", ap.application_action, name="application_action"),

    # chat
    path("messages/", chat.inbox, name="inbox"),
    path("messages/<int:pk>/", chat.thread, name="chat_thread"),
    path("messages/room/<int:room_pk>/", chat.start_with_landlord, name="chat_start"),
    path("messages/room/<int:room_pk>/with/<int:user_pk>/", chat.start_with_renter, name="chat_start_with"),

    # tenancy
    path("tenants/", tenancy.tenants_list, name="tenants_list"),
    path("tenants/add/", tenancy.tenant_add, name="tenant_add"),
    path("tenants/<int:pk>/", tenancy.tenant_detail, name="tenant_detail"),
    path("tenants/<int:pk>/edit/", tenancy.tenant_edit, name="tenant_edit"),
    path("tenants/<int:pk>/end/", tenancy.tenant_end, name="tenant_end"),
    path("tenants/<int:pk>/charges/add/", tenancy.charge_add, name="charge_add"),
    path("tenants/<int:pk>/charges/<int:charge_pk>/delete/", tenancy.charge_delete, name="charge_delete"),
    path("tenants/<int:pk>/generate-bill/", tenancy.generate_bill, name="generate_bill"),
    path("manage/join-requests/<int:pk>/<str:action>/", tenancy.join_request_action, name="join_request_action"),
    path("my-room/", tenancy.tenant_room, name="tenant_room"),
    path("my-room/link/", tenancy.join_room, name="join_room"),

    # billing
    path("bills/", billing.bills_list, name="bills"),
    path("bills/<int:pk>/", billing.bill_detail, name="bill_detail"),
    path("bills/<int:pk>/reading/", billing.bill_reading, name="bill_reading"),
    path("bills/<int:pk>/items/add/", billing.bill_item_add, name="bill_item_add"),
    path("bills/<int:pk>/items/<int:item_pk>/delete/", billing.bill_item_delete, name="bill_item_delete"),
    path("bills/<int:pk>/payment/", billing.bill_payment, name="bill_payment"),
    path("bills/<int:pk>/claim/", billing.bill_claim, name="bill_claim"),

    # payments
    path("payments/", pay.payments_list, name="payments"),
    path("payments/settings/", pay.payment_settings, name="payment_settings"),
    path("payments/export.csv", pay.export_csv, name="export_csv"),
    path("payments/receipt/<int:pk>/", pay.receipt, name="receipt"),
    path("bills/<int:pk>/pay/", pay.pay_start, name="pay_start"),
    path("payments/<int:pk>/check/", pay.payment_check, name="payment_check"),
    path("payments/esewa/<str:ref>/success/", pay.esewa_success, name="esewa_success"),
    path("payments/esewa/<str:ref>/failure/", pay.esewa_failure, name="esewa_failure"),
    path("payments/test-gateway/<str:ref>/", pay.demo_gateway, name="demo_gateway"),
    path("payments/khalti/<str:ref>/return/", pay.khalti_return, name="khalti_return"),

    # complaints
    path("complaints/", complaints.complaint_list, name="complaints"),
    path("complaints/new/", complaints.complaint_create, name="complaint_create"),
    path("complaints/<int:pk>/", complaints.complaint_detail, name="complaint_detail"),
    path("complaints/<int:pk>/reply/", complaints.complaint_reply, name="complaint_reply"),
    path("complaints/<int:pk>/status/", complaints.complaint_status, name="complaint_status"),

    # location API (search / reverse geocode)
    path("api/geo/search/", geo_views.search, name="geo_search"),
    path("api/geo/reverse/", geo_views.reverse, name="geo_reverse"),

    # notifications
    path("notifications/", nt.notification_list, name="notifications"),
    path("notifications/read-all/", nt.notification_read_all, name="notifications_read_all"),
    path("notifications/<int:pk>/go/", nt.notification_go, name="notification_go"),
    path("api/summary/", nt.summary, name="api_summary"),
]
