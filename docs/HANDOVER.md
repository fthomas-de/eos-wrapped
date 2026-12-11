# Handover

Where the work on `eos-wrapped` stands, for the next session. Describes a
moment; where it contradicts the code, the code is right. At most 300 lines:
`/push` rewrites it and never appends.

Elsewhere: lasting rules and traps in `CLAUDE.md`, the history in
`CHANGELOG.md`, the user's lasting decisions in `docs/DECISIONS.md` - read
that one only when a task touches it (`grep -n <topic> docs/DECISIONS.md` or
one section), not at session start.

## State

- Version: `0.0.1`, 2026-12-11 - skeleton only (package, app config, docs)
- Not deployed yet: `0.0.1` - nothing to deploy; production gets the app
  only once it has models and tasks (step 6 below)
- What the app does today: nothing yet. Goal: a yearly review 2026 per main,
  stored as a monthly snapshot, with sharing and a ranking.

## Open

Agreed plan, in order:

1. Models and migration: `Stat` (year, month, user = main at snapshot time,
   character id/name, metric, item id/name, value), `Share` (user, year,
   shared at), `ZkillKill` (killmail id, hash, character, kill or loss,
   value, ship, weapon), settings with one alliance (`EveAllianceInfo`).
2. `build_month(year, month)`: one GROUP BY query per source, `bulk_create`
   in one transaction; nightly via Celery beat, recomputes the running and
   the previous month only. Tests per category.
3. zKillboard list per character (throttled, generic User-Agent), then ESI
   killmail per kill for weapon and ship, incremental.
4. Views (`basic_access`): own page, someone else's page only when shared
   (else 404, sums only), ranking of shared players, share toggle (POST).
5. Admin, beat entry.
6. Production rollout and the first run (all of 2026) **before 2026-12-31**.

Categories and their rules: `docs/DECISIONS.md`, section Categories; mining
in m³ (`quantity × volume`) and ISK at the current `TypePrice`; skills =
last value of the year minus last value before 2026, else "since <date>";
industry by `end_date`; contracts by `date_completed`, deduplicated per main
by `contract_id`.

Not checked:

- Whether corptools' `purge_old_wallet_data` is scheduled in production.
  Production still holds journal data from 2025-03, which suggests it is not.
- zKillboard's current limits and year filters.

Production figures (read-only check, 2026-12-11): 10,487 characters;
2026 character journal 11.8 M rows (9,087 characters), mining 316 k,
SkillTotalHistory 502 k, industry jobs 156 k, market orders 1.7 M,
contracts 320 k. Every source has data for every month of 2026.

## Dev instance

- Installed editable into the venv and listed in `local.py`; no models, no
  migrations yet.
