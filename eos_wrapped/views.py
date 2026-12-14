from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import User
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from eos_wrapped import review as reviews
from eos_wrapped.models import Share


def access(view):
    return login_required(permission_required("eos_wrapped.basic_access")(view))


@access
def index(request):
    return redirect("eos_wrapped:review", timezone.now().year, request.user.pk)


@access
def review(request, year, user_id):
    own = user_id == request.user.pk
    shared = Share.objects.filter(user_id=user_id, year=year).exists()
    # 404, not 403: an unshared page does not reveal that the player exists
    if not own and not shared:
        raise Http404
    user = get_object_or_404(User.objects.select_related("profile__main_character"), pk=user_id)
    main = user.profile.main_character
    page = reviews.page(user, year, own)
    show_empty = request.GET.get("empty") == "1"
    context = {
        "year": year,
        "own": own,
        "shared": shared,
        "main_name": main.character_name if main else user.username,
        **page,
        "cards": [entry for entry in page["cards"] if show_empty or not entry["empty"]],
        "show_empty": show_empty,
        "empty_count": sum(entry["empty"] for entry in page["cards"]),
    }
    return render(request, "eos_wrapped/review.html", context)


@access
def ranking(request, year):
    return render(request, "eos_wrapped/ranking.html", {"year": year, "rankings": reviews.ranking(year)})


@access
@require_POST
def share(request, year):
    deleted, _rows = Share.objects.filter(user=request.user, year=year).delete()
    if deleted:
        messages.info(request, _("Your review is private again."))
    else:
        Share.objects.create(user=request.user, year=year)
        messages.success(request, _("Your review is shared with everyone in Auth."))
    return redirect("eos_wrapped:review", year, request.user.pk)
