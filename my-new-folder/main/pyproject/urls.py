from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Gharbhanda Admin"
admin.site.site_title = "GBMS Admin"
admin.site.index_title = "Gharbhanda Management System"

handler403 = "pyapp.views.errors.error_403"
handler404 = "pyapp.views.errors.error_404"
handler500 = "pyapp.views.errors.error_500"

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("", include("pyapp.urls")),
]
# Uploaded media. In production serve /media/ via nginx or object storage.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
