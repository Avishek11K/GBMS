import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.utils import timezone

from pyapp.models import Conversation, Message
from pyapp.core.permissions import conversation_open_for

MAX_LEN = 2000


class NotifyConsumer(AsyncJsonWebsocketConsumer):
    """One socket per browser tab: live notifications, chat alerts, badge updates."""

    async def connect(self):
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close(code=4401)
            return
        self.group = f"user_{user.pk}"
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        pass  # server -> client only

    async def user_event(self, event):
        await self.send_json(event["payload"])


class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]
        self.conv_id = self.scope["url_route"]["kwargs"]["conv_id"]
        if not user.is_authenticated:
            await self.close(code=4401)
            return
        self.conv = await self._get_conv(user.pk)
        if self.conv is None:  # not found OR not a participant: same answer, no info leak
            await self.close(code=4403)
            return
        self.group = f"chat_{self.conv_id}"
        self._last = 0.0
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        user = self.scope["user"]
        kind = content.get("type")
        if kind == "message":
            now = time.monotonic()
            if now - self._last < 0.3:  # basic flood control
                return
            self._last = now
            body = str(content.get("body", "")).strip()[:MAX_LEN]
            if not body:
                return
            saved = await self._save(user.pk, body)
            if saved is None:
                await self.send_json({"type": "error", "message": "This room is now fixed with another tenant. Messaging is closed."})
                return
            await self.channel_layer.group_send(self.group, {"type": "chat.message", "payload": saved})
            other_id = self.conv["landlord_id"] if user.pk == self.conv["renter_id"] else self.conv["renter_id"]
            await self.channel_layer.group_send(f"user_{other_id}", {"type": "user.event", "payload": {
                "type": "chat_alert", "conv": self.conv_id, "from": saved["sender_name"],
                "body": body[:80], "url": f"/messages/{self.conv_id}/",
            }})
        elif kind == "read":
            ids = await self._mark_read(user.pk)
            if ids:
                await self.channel_layer.group_send(self.group, {
                    "type": "chat.read", "payload": {"type": "read", "by": user.pk, "ids": ids}})
        elif kind == "typing":
            await self.channel_layer.group_send(self.group, {
                "type": "chat.typing", "payload": {"type": "typing", "by": user.pk}})

    async def chat_message(self, event):
        await self.send_json(event["payload"])

    async def chat_read(self, event):
        await self.send_json(event["payload"])

    async def chat_typing(self, event):
        await self.send_json(event["payload"])

    # ---- DB helpers ----
    @database_sync_to_async
    def _get_conv(self, user_id):
        conv = Conversation.objects.filter(pk=self.conv_id).select_related("room").first()
        if conv is None or user_id not in (conv.renter_id, conv.landlord_id):
            return None
        return {"id": conv.pk, "renter_id": conv.renter_id, "landlord_id": conv.landlord_id}

    @database_sync_to_async
    def _save(self, user_id, body):
        conv = Conversation.objects.select_related("room", "landlord", "renter").get(pk=self.conv_id)
        user = conv.renter if user_id == conv.renter_id else conv.landlord
        if not conversation_open_for(user, conv):
            return None
        msg = Message.objects.create(conversation=conv, sender=user, body=body)
        Conversation.objects.filter(pk=conv.pk).update(last_message_at=msg.created_at)
        return {
            "type": "message", "id": msg.pk, "sender": user.pk,
            "sender_name": user.get_full_name() or user.username,
            "body": msg.body, "ts": timezone.localtime(msg.created_at).strftime("%d %b, %H:%M"),
        }

    @database_sync_to_async
    def _mark_read(self, user_id):
        qs = Message.objects.filter(conversation_id=self.conv_id, read_at__isnull=True).exclude(sender_id=user_id)
        ids = list(qs.values_list("id", flat=True))
        if ids:
            Message.objects.filter(id__in=ids).update(read_at=timezone.now())
        return ids
