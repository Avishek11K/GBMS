from django.urls import path

from pyapp.realtime import consumers

websocket_urlpatterns = [
    path("ws/chat/<int:conv_id>/", consumers.ChatConsumer.as_asgi()),
    path("ws/notify/", consumers.NotifyConsumer.as_asgi()),
]
