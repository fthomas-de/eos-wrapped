from kombu.exceptions import OperationalError

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from allianceauth.eveonline.models import EveCharacter

from eos_wrapped import review as reviews
from eos_wrapped.models import Share, SnapshotMonth, ZkillCharacter, ZkillRun
from eos_wrapped.snapshot import SNAPSHOT_LOCK_KEY, included_users, year_months
from eos_wrapped.tasks import LOCK_KEY, build_year, fetch_missing, fetch_zkill, missing_characters

# the first run lists every character as missing; a page of thousands helps nobody
MISSING_SHOWN = 200
FAILURES_SHOWN = 50


def access(view):
    return login_required(permission_required("eos_wrapped.basic_access")(view))


def banner(year):
    # the year is part of the picture: a year without its own file shows none rather than the wrong one
    path = f"eos_wrapped/banner-{year}.webp"
    return path if finders.find(path) else None


@access
def index(request, year=None):
    url = reverse("eos_wrapped:review", args=[year or timezone.now().year, request.user.pk])
    # story.js reads it on the review page: a redirect drops the query string
    return redirect(f"{url}?story=1" if request.GET.get("story") == "1" else url)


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
        "banner": banner(year),
        "own": own,
        "shared": shared,
        "main": main,
        "main_name": main.character_name if main else user.username,
        **page,
        "cards": [entry for entry in page["cards"] if show_empty or not entry["empty"]],
        "show_empty": show_empty,
        "empty_count": sum(entry["empty"] for entry in page["cards"]),
    }
    return render(request, "eos_wrapped/review.html", context)


@access
def ranking(request, year):
    records, sums = reviews.ranking(year, request.user.pk)
    sections = [
        (_("Highlights"), _("All players count. Names are shown only for players who shared their review."), records),
        (_("Year totals"), _("Only players who shared their review are listed."), sums),
    ]
    context = {"year": year, "banner": banner(year), "sections": sections}
    return render(request, "eos_wrapped/ranking.html", context)


@login_required
@permission_required("eos_wrapped.view_status")
def status(request):
    today = timezone.now().date()
    characters = EveCharacter.objects.filter(character_ownership__user__in=included_users())
    run = ZkillRun.objects.order_by("-pk").first()
    missing = missing_characters(run).order_by("character_name")
    total = characters.count()
    missing_count = missing.count()
    # the lock, not finished_at, says whether a chain is alive: a worker restart kills one unfinished
    fetching = cache.get(LOCK_KEY) is not None
    running = run is not None and run.finished_at is None and fetching
    failures = list(ZkillCharacter.objects.filter(failed_at__isnull=False).order_by("-failed_at")[:FAILURES_SHOWN])
    names = dict(
        EveCharacter.objects.filter(character_id__in=[f.character_id for f in failures]).values_list(
            "character_id", "character_name"
        )
    )
    built = {(m.year, m.month): m for m in SnapshotMonth.objects.filter(year__gte=today.year - 1)}
    context = {
        "year": today.year,
        "run": run,
        "running": running,
        # fetch_missing holds the lock too, after the run has finished
        "fetching": fetching,
        "position": characters.filter(character_id__lte=run.position).count() if running else 0,
        "total": total,
        "up_to_date": total - missing_count,
        "missing_count": missing_count,
        "missing": missing.values_list("character_name", flat=True)[:MISSING_SHOWN],
        "failures": [(names.get(f.character_id, f.character_id), f) for f in failures],
        "snapshots": [(year, month, built.get((year, month))) for year, month in year_months(today.year, today)],
        "building": cache.get(SNAPSHOT_LOCK_KEY) is not None,
    }
    return render(request, "eos_wrapped/status.html", context)


@login_required
@permission_required("eos_wrapped.view_status")
@require_POST
def start_job(request, job):
    jobs = {
        "zkill": (fetch_zkill, LOCK_KEY),
        "missing": (fetch_missing, LOCK_KEY),
        "snapshot": (build_year, SNAPSHOT_LOCK_KEY),
    }
    if job not in jobs:
        raise Http404
    task, lock = jobs[job]
    # only for the message: the task itself takes the lock
    if cache.get(lock) is not None:
        messages.warning(request, _("This job is already running."))
        return redirect("eos_wrapped:status")
    try:
        task.delay()
    except OperationalError:
        messages.error(request, _("The job could not be started: the task queue does not answer."))
    else:
        messages.success(request, _("The job is queued. Reload this page to follow it."))
    return redirect("eos_wrapped:status")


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
