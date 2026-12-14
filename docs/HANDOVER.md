# Handover

Where the work on `eos-wrapped` stands, for the next session. Describes a
moment; where it contradicts the code, the code is right. At most 300 lines:
`/push` rewrites it and never appends.

Elsewhere: lasting rules and traps in `CLAUDE.md`, the history in
`CHANGELOG.md`, the user's lasting decisions in `docs/DECISIONS.md` - read
that one only when a task touches it (`grep -n <topic> docs/DECISIONS.md` or
one section), not at session start.

## State

- Version: `0.0.9`, 2026-12-14, tag `v0.0.9`
- Production runs `0.0.7` (installed 2026-12-14 by the README's
  *Installation*: settings, both beat entries, migration 0001, alliance,
  `basic_access`; beat confirmed both tasks enabled). `purge_old_wallet_data`
  is not scheduled there.
- Not deployed yet: `0.0.8` and `0.0.9`. Prod steps: install `v0.0.9`,
  `python manage.py migrate eos_wrapped` (0002), `collectstatic`, restart
  AA, workers and beat, then give `eos_wrapped | general | Can view the
  zKillboard and snapshot status` to the admins.
- What the app does: a yearly review page per main ("Wrapped") with sums
  and top lists from monthly snapshots (`Stat`) of corptools data and
  zKillboard kills and losses; sharing per year and a ranking of shared
  players. A *Status* page (permission `view_status`) shows the zKillboard
  run, characters up to date and missing, the last errors and when each
  month was built.

## Open

1. **First production run before 2026-12-31** (user, by the README's
   *First run*).
   - zKillboard: the user started the first run from the admin on
     2026-12-14 (still `0.0.7`). It fetched 84,908 killmails in 25 minutes,
     then three read timeouts in a row (zKillboard silent for ~90 s, up to
     character 2113887900) stopped it. With `0.0.9` installed, a new start
     resumes quickly (characters already fetched cost one request) and
     pauses instead of stopping on such streaks.
   - On `0.0.7` there is no lock: a start by hand must not overlap the
     01:00 beat run.
   - Then `python manage.py eos_wrapped_backfill 2026` in `tmux`; measure
     with `/usr/bin/time -v` (peak memory estimated 200-400 MB per month,
     not measured). The backfill overwrites months that exist; a later
     re-run would drop mains who left the alliance since.
2. After the rollout: watch the Status page and `log/extensions.log`
   (`eos_wrapped` lines); look at the page with production amounts. The
   Status page has never been looked at in a browser: the dev instance runs
   no web server; its content is covered by the view tests.
3. Offered, not decided: the backfill could skip months that exist unless
   `--force`, so a re-run cannot overwrite closed months.
4. Known limit: three characters zKillboard always fails on, in a row,
   stop the run at the same place every night (six pauses, then stop).
5. Tooling: `aa-test` without `EOS_TEST_DB` used `test_myauth` and
   `--fresh` dropped it; run with `EOS_TEST_DB=test_eos_wrapped` until
   `aa-test` derives the name from the repo (aa-app-skills).

Ideas for later are in `docs/DECISIONS.md`, section *Later*.

## Dev instance

- Installed editable, listed in `local.py` with both beat entries,
  migrations 0001 and 0002 applied. Celery beat does not run on dev (only a
  worker), so nothing fires on its own. No web server running.
- Alliance "Invidia Gloriae Comes" configured, 5 characters. A few
  snapshots (2026-01, -09, -10); `ZkillKill` holds 2 rows from the
  zKillboard check (killmail 132833840). No `ZkillRun`, `ZkillCharacter` or
  `SnapshotMonth` rows yet.
- Test runs log into the dev instance's `log/extensions.log` too
  (`build_snapshot` lines for 2027-01 and similar come from tests).
