from django.apps import AppConfig


class PyappConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pyapp"
    verbose_name = "Gharbhanda Management System"

    def ready(self):
        from pyapp.core import signals  # noqa: F401
