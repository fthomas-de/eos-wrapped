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

Work in progress - not ready for installation yet.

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
