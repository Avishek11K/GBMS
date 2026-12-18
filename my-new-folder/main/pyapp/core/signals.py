from django.db.models.signals import post_delete
from django.dispatch import receiver

from pyapp.models import Complaint, RoomImage


@receiver(post_delete, sender=RoomImage)
def _delete_room_image_file(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)


@receiver(post_delete, sender=Complaint)
def _delete_complaint_file(sender, instance, **kwargs):
    if instance.photo:
        instance.photo.delete(save=False)
