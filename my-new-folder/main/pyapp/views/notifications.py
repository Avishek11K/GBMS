from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from pyapp.models import Message, Notification


@login_required
def notification_list(request):
    qs = Notification.objects.filter(user=request.user)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {"page": page})


@login_required
@require_POST
def notification_read_all(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect(request.POST.get("back") if request.POST.get("back", "").startswith("/") and not request.POST.get("back", "").startswith("//") else "notifications")


@login_required
def notification_go(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    if not n.is_read:
        n.is_read = True
        n.save(update_fields=["is_read"])
    url = n.url if n.url.startswith("/") and not n.url.startswith("//") else "/notifications/"
    return redirect(url)


@login_required
def summary(request):
    u = request.user
    chat = Message.objects.filter(read_at__isnull=True).exclude(sender=u).filter(
        conversation__renter=u).count() + Message.objects.filter(read_at__isnull=True).exclude(
        sender=u).filter(conversation__landlord=u).count()
    return JsonResponse({"notifications": Notification.objects.filter(user=u, is_read=False).count(), "chat": chat})
