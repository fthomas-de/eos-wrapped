# eos-wrapped

A yearly review per player for [Alliance Auth](https://gitlab.com/allianceauth/allianceauth):
"this was your year" - ISK earned, ratting, mining, skills, industry, trade,
contracts and PvP, summed over all characters of a main.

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
| Python | 3.10 or newer |

## Installation

Commands run from the Alliance Auth directory (the one with `manage.py`),
with its virtual environment active.

1. Install a release tag:

   ```bash
   pip install git+https://github.com/fthomas-de/eos-wrapped.git@v0.0.7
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
5. In the admin, section `eos_wrapped` > *Wrapped configuration*, choose the
   alliance whose members get a review.
6. Give the permission `eos_wrapped | general | Can view their own yearly
   review` to the states or groups that should see the menu entry.

Nothing shows until the first run below has finished.

## Scheduling

Nothing is stored until `eos_wrapped.tasks.build_snapshot` runs. It rebuilds
the running and the previous month. `eos_wrapped.tasks.fetch_zkill` loads
kills and losses from zKillboard, about one character a second in small
batches, so give it a head start of a few hours. Add both nightly in
`local.py`:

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
   01:00, or start it at once in the admin (*Periodic tasks*, select
   `eos_wrapped_fetch_zkill`, action *Run selected tasks*). It fetches every
   character since 1 January, about one request a second, which takes hours
   with thousands of characters. A start while a run is still going does
   nothing.
3. Next morning, check that it has finished: the number of killmails stops
   growing, and the log shows no repeated failures.

   ```bash
   python manage.py shell -c "from eos_wrapped.models import ZkillKill; print(ZkillKill.objects.count())"
   ```

   ```bash
   grep "eos_wrapped" log/extensions.log | tail -20
   ```

   `zKillboard failed for <id>` for single characters is harmless, they
   are fetched again the next night. `failed 3 times in a row, stopping`
   means zKillboard was down and the run stopped early: wait for the next
   night.
4. Build the December before and every month of the year up to the
   running one. It reads every journal row of the year, so start it in
   `tmux` or `screen`; it prints one line per finished month.

   ```bash
   python manage.py eos_wrapped_backfill 2026
   ```

5. Open *Wrapped* in the menu and check your own review.

A month built before its kills were fetched is not wrong for long: the
nightly `build_snapshot` rebuilds the running and the previous month.
