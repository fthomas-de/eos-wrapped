# eos-wrapped

A yearly review per player for [Alliance Auth](https://gitlab.com/allianceauth/allianceauth):
"this was your year" - ISK earned, ratting, mining, skills, industry, trade,
contracts, PvP and net worth, summed over all characters of a main.

The app reads the data that
[corptools](https://github.com/pvyParts/allianceauth-corp-tools) collects and
kills and losses from [zKillboard](https://zkillboard.com), and stores the
results as a snapshot per month, so a review stays the same after corptools
has purged old data.

## Requirements

| | |
|---|---|
| Alliance Auth | 5.2 or newer |
| allianceauth-corptools | 3.5 or newer, supplies wallet journals, mining, skills, industry and contracts |
| [aa-contacts](https://pypi.org/project/aa-contacts/) | optional: kills of the alliance's blues do not count. It needs the alliance added there, so that it loads the contacts |
| Python | 3.10 or newer |

Industry jobs, runs and products are only as complete as corptools' job
list, which misses most short jobs (it sees a job only while it runs at one
of its fetches); the ISK spent on industry comes from the wallet journal and
is complete.

## Installation

Commands run from the Alliance Auth directory (the one with `manage.py`),
with its virtual environment active.

1. Install a release tag:

   ```bash
   pip install git+https://github.com/fthomas-de/eos-wrapped.git@v0.0.19
   ```

2. Add `"eos_wrapped",` to `INSTALLED_APPS` in `local.py`, and both
   entries from [Scheduling](#scheduling) below.
3. Create the tables and copy the static files:

   ```bash
   python manage.py migrate eos_wrapped
   ```

   ```bash
   python manage.py collectstatic --noinput
   ```

4. Restart Alliance Auth, the Celery workers and Celery beat, so that beat
   reads the new schedule.
5. Open `https://<your auth>/eos_wrapped/settings/` as a superuser and choose
   the alliance whose members get a review and stand in the ranking.
6. Give the permission `eos_wrapped | general | Can view their own yearly
   review` to the states or groups that should see the menu entry.
7. Give `eos_wrapped | general | Can view the zKillboard and snapshot
   status` to the admins: it adds *Status* and *Settings* to the app's
   navbar. *Status* has the
   zKillboard run, the characters up to date and missing, the last errors
   and when each month was built. The same permission allows starting both
   jobs there by hand, looking at a year before it is open, and, under
   *Settings*, choosing the alliance, opening and closing years and making
   rankings public.

Nothing shows until the first run below has finished.

## Scheduling

Nothing is stored until `eos_wrapped.tasks.build_snapshot` runs. It rebuilds
the running and the previous month. `eos_wrapped.tasks.fetch_zkill` loads
kills and losses from zKillboard, about one character a second in small
batches, so give it a head start of a few hours. When zKillboard does not
answer three characters in a row, it pauses for ten minutes and goes on
from there; after six pauses in a row it stops until the next night. Only
one run goes at a time: a start while one is going does nothing. Add both
nightly in `local.py`:

```python
CELERYBEAT_SCHEDULE["eos_wrapped_fetch_zkill"] = {
    "task": "eos_wrapped.tasks.fetch_zkill",
    "schedule": crontab(minute="0", hour="1"),
}
CELERYBEAT_SCHEDULE["eos_wrapped_build_snapshot"] = {
    "task": "eos_wrapped.tasks.build_snapshot",
    "schedule": crontab(minute="30", hour="4"),
}
```

## First run

The nightly tasks only fetch new kills and rebuild the running and the
previous month. After installing, the older months have to be built once.

1. Check whether corptools purges old journal entries. If the first list
   is not empty, NPC entries such as daily goals and gate jumps disappear
   365 days after they were made: the backfill (step 4) must then run
   before the first months of the year are purged.

   ```bash
   python manage.py shell -c "from django_celery_beat.models import PeriodicTask as T; print(list(T.objects.filter(task__contains='purge').values_list('name', 'task', 'enabled'))); from corptools.models import CharacterWalletJournalEntry as J; print(J.objects.order_by('date').values_list('date', flat=True).first())"
   ```

2. Start the first zKillboard run: wait for the nightly `fetch_zkill` at
   01:00, or start it at once with *Start run* on the *Status* page. It
   fetches every
   character since 1 January, about one request a second, which takes hours
   with thousands of characters. A start while a run is still going does
   nothing.
3. Check on the *Status* page that the run has finished and how many
   characters are still missing. Without that permission, the log tells
   the same:

   ```bash
   grep "eos_wrapped" log/extensions.log | tail -20
   ```

   `zKillboard failed for <id>` for single characters is harmless, they
   are fetched again at the end of the run (at most 30), the next night, or
   at once with *Fetch missing* on the
   *Status* page (at most 30 per click). `pausing until` means zKillboard did
   not answer for a while; the run goes on by itself. `stopping` after six
   pauses means zKillboard was down for about an hour: wait for the next
   night.
4. Build the December before and every month of the year up to the
   running one: *Rebuild <year>* on the *Status* page, or in the console. It
   reads every journal row of the year, so start the command in `tmux` or
   `screen`; it prints one line per finished month. Both overwrite months
   that exist.

   ```bash
   python manage.py eos_wrapped_backfill 2026
   ```

5. Open *Wrapped* in the menu and check your own review.

A month built before its kills were fetched is not wrong for long: the
nightly `build_snapshot` rebuilds the running and the previous month.

## After an update

The *Status* page says what the stored data needs, so nothing has to be run
on suspicion:

- *Run needed* (card *zKillboard*): an older version stored kills without
  something this one shows. The nightly run completes them, *Start run* does
  it at once.
- *Rebuild needed* (card *Snapshots*): a closed month is missing or was built
  by an older version. If a run is needed too, let it finish first.
- *New kills* counts what arrived in a month after it was built. A handful is
  not worth a rebuild, thousands are.

## Opening a year

Only years active on the *Settings* page (card *Years*) can be opened; 2026 is
active from the start. A new year starts inactive, and *Wrapped* in the menu
keeps leading to the latest active one: press *Activate* when the new year
should open. *Deactivate* closes a year again without deleting anything.

## Public rankings

The ranking names only players who shared their review. A category ticked on
the *Settings* page (card *Public rankings*) names everyone, in every year; the
reviews themselves stay private. Nothing is ticked at the start.

## Sharing the link

`https://<your auth>/eos_wrapped/2026/?story=1` leads everyone to their own
review of 2026 and starts the story, after the login if needed. Without
`?story=1` the story starts only on the first visit in a browser. It needs
the permission from step 6 of the installation, data for the year, and the
year to be active. Under the same conditions a widget at the top of the
dashboard leads to the story of the latest active year.
