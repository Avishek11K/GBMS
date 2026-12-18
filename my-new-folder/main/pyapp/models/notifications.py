
from django.utils.translation import gettext_lazy
from django.contrib.auth.models import User
from django.db import models



class Notification(models.Model):
    KINDS = [
        ("bill", gettext_lazy("Bill")), ("complaint", gettext_lazy("Complaint")), ("application", gettext_lazy("Application")),
        ("tenancy", gettext_lazy("Tenancy")), ("system", gettext_lazy("System")),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=12, choices=KINDS, default="system")
    title = models.CharField(max_length=140)
    body = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=200, blank=True)
    key = models.CharField(max_length=80, blank=True, db_index=True)  # de-duplicates scheduled reminders
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def icon(self):
        return {
            "bill": "bi-receipt", "complaint": "bi-tools", "application": "bi-file-earmark-person",
            "tenancy": "bi-key", "system": "bi-bell",
        }.get(self.kind, "bi-bell")
