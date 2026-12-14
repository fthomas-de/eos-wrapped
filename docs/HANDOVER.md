# Handover

Where the work on `eos-wrapped` stands, for the next session. Describes a
moment; where it contradicts the code, the code is right. At most 300 lines:
`/push` rewrites it and never appends.

Elsewhere: lasting rules and traps in `CLAUDE.md`, the history in
`CHANGELOG.md`, the user's lasting decisions in `docs/DECISIONS.md` - read
that one only when a task touches it (`grep -n <topic> docs/DECISIONS.md` or
one section), not at session start.

## State

- Version: `0.0.7`, 2026-12-14, tag `v0.0.7`
- Not deployed yet: everything (`0.0.2` to `0.0.7`). Production has never
  had the app, so the prod steps are the README's *Installation* and *First
  run*, in that order: install `v0.0.7`, `INSTALLED_APPS` and both beat
  entries in `local.py`, `migrate eos_wrapped` (0001), `collectstatic`,
  restart AA, workers and beat, alliance in the admin, permission
  `basic_access`; then the purge check, the first `fetch_zkill` by the 01:00
  beat (not by hand), and next day `python manage.py eos_wrapped_backfill
  2026`. The user runs every production command; there is no access from
  here.
- What the app does: a yearly review page per main ("Wrapped") with sums
  and top lists from monthly snapshots (`Stat`) of corptools data (ISK,
  ratting, missions, daily goals, Ansiblex, mining, industry, contracts,
  skills, NPC kills, activity) and zKillboard kills and losses; sharing per
  year and a ranking of shared players.

## Open

1. **Production rollout and the first run before 2026-12-31** (user, by the
   README). Install early enough to leave one night spare: the run times
   below are estimates.
   - zKillboard: about one request a second; with ~10k characters the
     first run takes hours (not measured). The beat at 01:00 starts it; a
     manual start on top runs a second chain in `0.0.7` - the lock against
     that is in `0.0.8` (committed, not pushed). On 2026-12-14 the user
     started the first run from the admin; zKillboard read timeouts stopped
     it after 25 minutes at 84,908 killmails.
   - `[Unreleased]`: status page, pause-and-resume after zKillboard
     failures, migration 0002 (not committed; dev migrated). The page was
     not looked at in a browser: the dev instance runs no web server.
   - The backfill reads the year's ~12 M journal rows (not measured); run
     it in `tmux`.
   - If corptools' `purge_old_wallet_data` is scheduled in production, the
     backfill must run before it reaches January 2026 (early January
     2027). Production still holds journal data from 2025-03, which
     suggests it is not.
2. After the rollout: check that the nightly snapshot and `fetch_zkill`
   keep running (`log/extensions.log`, `eos_wrapped` lines), and that the
   page looks right with production amounts.

Checked: the real zKillboard API (2026-12-14, dev, 5 characters) returns
full ESI killmails plus `zkb`, newest first, 200 per page, as `zkill.py`
expects.

Ideas for later are in `docs/DECISIONS.md`, section *Later*.

## Dev instance

- Installed editable, listed in `local.py` with both beat entries,
  migration 0001 applied. Celery beat does not run on dev (only a worker),
  so nothing fires on its own.
- Alliance "Invidia Gloriae Comes" configured, 5 characters. Snapshots for
  2025-12 to 2026-12; `ZkillKill` holds 2 rows from the zKillboard check
  (killmail 132833840, 2026-01-23), January 2026 rebuilt with them.
- Test runs log into the dev instance's `log/extensions.log` too
  (`build_snapshot` lines for 2027-01 and similar come from tests).
