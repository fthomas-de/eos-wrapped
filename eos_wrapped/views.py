from collections import Counter

from kombu.exceptions import OperationalError

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from allianceauth.eveonline.models import EveAllianceInfo, EveCharacter

from eos_wrapped import review as reviews
from eos_wrapped.models import (
    ActiveYear,
    PublicRanking,
    Share,
    SnapshotMonth,
    Stat,
    WrappedConfiguration,
    ZkillCharacter,
    ZkillKill,
    ZkillRun,
)
from eos_wrapped.snapshot import SNAPSHOT_LOCK_KEY, alliance_contacts, data_basis, included_users, year_months
from eos_wrapped.tasks import LOCK_KEY, build_year, fetch_missing, fetch_zkill, missing_characters

# the first run lists every character as missing; a page of thousands helps nobody
MISSING_SHOWN = 200
FAILURES_SHOWN = 50


def access(view):
    return login_required(permission_required("eos_wrapped.basic_access")(view))


def check_active(request, year):
    # 404, as for a page not shared; who activates the years sees them before
    if not ActiveYear.objects.filter(year=year).exists() and not request.user.has_perm("eos_wrapped.view_status"):
        raise Http404


def latest_active():
    return ActiveYear.objects.order_by("-year").values_list("year", flat=True).first()


def known_years():
    """{year: months built} of every year that can be activated: built ones, active ones and the running one."""
    years = Counter(SnapshotMonth.objects.values_list("year", flat=True))
    years.update(dict.fromkeys([*ActiveYear.objects.values_list("year", flat=True), timezone.now().year], 0))
    return years


def picture(kind, year):
    # the year is part of the picture: a year without its own file shows none rather than the wrong one
    path = f"eos_wrapped/{kind}-{year}.webp"
    return path if finders.find(path) else None


def dashboard_story(request):
    """The widget on Alliance Auth's dashboard; empty for who has no story to play."""
    if not request.user.has_perm("eos_wrapped.basic_access"):
        return ""
    year = latest_active()
    if year is None or not Stat.objects.filter(user=request.user, year=year).exists():
        return ""
    context = {"year": year, "banner": picture("banner", year)}
    return render_to_string("eos_wrapped/dashboard.story.html", context, request=request)


@access
def index(request, year=None):
    year = year or latest_active()
    if year is None:
        messages.info(request, _("No year is active at the moment."))
        may_activate = request.user.has_perm("eos_wrapped.view_status")
        return redirect("eos_wrapped:settings" if may_activate else "authentication:dashboard")
    url = reverse("eos_wrapped:review", args=[year, request.user.pk])
    # story.js reads it on the review page: a redirect drops the query string
    return redirect(f"{url}?story=1" if request.GET.get("story") == "1" else url)


@access
def review(request, year, user_id):
    check_active(request, year)
    own = user_id == request.user.pk
    shared = Share.objects.filter(user_id=user_id, year=year).exists()
    # 404, not 403: an unshared page does not reveal that the player exists
    if not own and not shared:
        raise Http404
    user = get_object_or_404(User.objects.select_related("profile__main_character"), pk=user_id)
    main = user.profile.main_character
    page = reviews.page(user, year, own)
    context = {
        "year": year,
        "banner": picture("banner", year),
        "intro": picture("intro", year),
        "intro_portrait": picture("intro-portrait", year),
        "own": own,
        "shared": shared,
        "main": main,
        "main_name": main.character_name if main else user.username,
        **page,
        "has_empty": any(entry["empty"] for entry in page["cards"]),
    }
    return render(request, "eos_wrapped/review.html", context)


@access
def ranking(request, year):
    check_active(request, year)
    context = {"year": year, "banner": picture("banner", year), "themes": reviews.ranking(year, request.user.pk)}
    context["ranked"] = reviews.RANKED
    context["has_own"] = Stat.objects.filter(user=request.user, year=year).exists()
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
    position = characters.filter(character_id__lte=run.position).count() if running else 0
    snapshots = [(year, month, built.get((year, month))) for year, month in year_months(today.year, today)]
    # without the running and the previous month: the nightly build renews them anyway
    closed = [snapshot for _year, _month, snapshot in snapshots[:-2]]
    # as in fetch_character(): whoever has one complete killmail is not fetched from the start again
    incomplete = characters.filter(
        character_id__in=ZkillKill.objects.filter(victim_corporation_id__isnull=True).values("character_id")
    ).exclude(character_id__in=ZkillKill.objects.filter(victim_corporation_id__isnull=False).values("character_id"))
    # the December before is built for the skill total only, it is no part of the year
    basis = data_basis([snapshot.sources for year, _month, snapshot in snapshots if snapshot and year == today.year])
    labels = (
        ("mains", _("Mains")),
        ("characters", _("Characters")),
        ("killmails", _("Killmails")),
        ("kills", _("of them kills")),
        ("losses", _("of them losses")),
        ("journal_entries", _("Wallet journal entries")),
        ("journal_isk", _("ISK moved in the journal")),
        ("npc_kills", _("NPCs killed")),
        ("mining_entries", _("Mining ledger entries")),
        ("industry_jobs", _("Industry jobs")),
        ("contracts", _("Contracts")),
        ("assets", _("Assets")),
        ("blueprints", _("of them blueprints")),
        ("item_types", _("Item types in the assets")),
        ("market_orders", _("Market orders")),
        ("implants", _("Implants")),
    )
    context = {
        # the navbar's links; the jobs always work on the running year
        "year": latest_active() or today.year,
        "running_year": today.year,
        "run": run,
        "running": running,
        # fetch_missing holds the lock too, after the run has finished
        "fetching": fetching,
        "position": position,
        "percent": position * 100 // total if total else 0,
        "total": total,
        "up_to_date": total - missing_count,
        "missing_count": missing_count,
        "missing": missing.values_list("character_name", flat=True)[:MISSING_SHOWN],
        "failures": [(names.get(f.character_id, f.character_id), f) for f in failures],
        "snapshots": snapshots,
        "incomplete_count": incomplete.count(),
        "outdated_months": sum(snapshot is None or snapshot.outdated for snapshot in closed),
        "late_kills": sum(snapshot.late_kills for snapshot in closed if snapshot),
        "no_contacts": not alliance_contacts(),
        "building": cache.get(SNAPSHOT_LOCK_KEY) is not None,
        "data_basis": [(label, basis[key]) for key, label in labels],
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


@login_required
@permission_required("eos_wrapped.view_status")
def settings(request):
    active = set(ActiveYear.objects.values_list("year", flat=True))
    context = {
        # the navbar's links
        "year": latest_active() or timezone.now().year,
        "alliance_id": WrappedConfiguration.get_solo().alliance_id,
        "alliances": EveAllianceInfo.objects.order_by("alliance_name").values_list("pk", "alliance_name"),
        "years": [(year, months, year in active) for year, months in sorted(known_years().items(), reverse=True)],
        "rankings": [
            (title, [(key, reviews.LABELS[key], key in reviews.SINGLE_CHARACTER) for key in keys])
            for title, _colour, keys in reviews.THEMES
        ],
        "public_rankings": set(PublicRanking.objects.values_list("key", flat=True)),
    }
    return render(request, "eos_wrapped/settings.html", context)


@login_required
@permission_required("eos_wrapped.view_status")
@require_POST
def set_alliance(request):
    pk = request.POST.get("alliance", "")
    if not pk.isdecimal():
        raise Http404
    config = WrappedConfiguration.get_solo()
    config.alliance = get_object_or_404(EveAllianceInfo, pk=pk)
    config.save()
    messages.success(request, _("The alliance is saved."))
    return redirect("eos_wrapped:settings")


@login_required
@permission_required("eos_wrapped.view_status")
@require_POST
def toggle_year(request, year):
    if year not in known_years():
        raise Http404
    deleted, _rows = ActiveYear.objects.filter(year=year).delete()
    if deleted:
        messages.info(request, _("%(year)s is closed.") % {"year": year})
    else:
        ActiveYear.objects.create(year=year)
        messages.success(request, _("%(year)s is open to everyone with access to Wrapped.") % {"year": year})
    return redirect("eos_wrapped:settings")


@login_required
@permission_required("eos_wrapped.view_status")
@require_POST
def set_public_rankings(request):
    keys = reviews.LABELS.keys() & set(request.POST.getlist("public"))
    PublicRanking.objects.exclude(key__in=keys).delete()
    PublicRanking.objects.bulk_create([PublicRanking(key=key) for key in keys], ignore_conflicts=True)
    messages.success(request, _("The public rankings are saved."))
    return redirect("eos_wrapped:settings")


@access
@require_POST
def share(request, year):
    check_active(request, year)
    deleted, _rows = Share.objects.filter(user=request.user, year=year).delete()
    if deleted:
        messages.info(request, _("Your review is private again."))
    else:
        Share.objects.create(user=request.user, year=year)
        messages.success(request, _("Your review is shared with everyone in Auth."))
    return redirect("eos_wrapped:review", year, request.user.pk)
