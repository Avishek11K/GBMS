
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from pyapp.models.rooms import Room


class Conversation(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="conversations")
    renter = models.ForeignKey(User, on_delete=models.CASCADE, related_name="renter_conversations")
    landlord = models.ForeignKey(User, on_delete=models.CASCADE, related_name="landlord_conversations")
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        unique_together = ("room", "renter")
        ordering = ["-last_message_at"]

    def includes(self, user):
        return user.pk in (self.renter_id, self.landlord_id)

    def other(self, user):
        return self.landlord if user.pk == self.renter_id else self.renter

    def unread_for(self, user):
        return self.messages.filter(read_at__isnull=True).exclude(sender=user).count()


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_messages")
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
