# Handover

Where the work on `eos-wrapped` stands, for the next session. Describes a
moment; where it contradicts the code, the code is right. At most 300 lines:
`/push` rewrites it and never appends.

Elsewhere: lasting rules and traps in `CLAUDE.md`, the history in
`CHANGELOG.md`, the user's lasting decisions in `docs/DECISIONS.md` - read
that one only when a task touches it (`grep -n <topic> docs/DECISIONS.md` or
one section), not at session start.

## State

- Version: `0.0.4`, 2026-12-11
- Not deployed yet: everything (`0.0.2` to `0.0.4`). Production gets the app
  only together with the views (step 6 below). Prod steps then: install,
  `migrate eos_wrapped` (0001), both beat entries from the README, configure
  the alliance in the admin, then the first run (below).
- What the app does today: stores a monthly snapshot (`Stat`) per main and
  character from corptools (ISK earned/spent, ratting, missions, daily
  goals, Ansiblex, mining, industry, contracts, skills, NPC kills) and from
  zKillboard (kills, losses, ISK, ships, weapons; once per main). There is
  no page yet.

## Open

Agreed plan, the rest in order:

1. ~~Models and migration~~ (0.0.2)
2. ~~`build_month` and task `build_snapshot`~~ (0.0.3)
3. ~~zKillboard: `zkill.py`, task `fetch_zkill`, PvP in the snapshot~~
   (0.0.4)
4. ~~Activity in the snapshot~~ (unreleased): `active_days`,
   `active_hours`, `active_slot` (item_id = weekday × 24 + hour, Monday 0,
   EVE time); rules in `docs/DECISIONS.md`. The page shows the numbers and
   the largest slot as favourite time.
5. Views (`basic_access`): own page, someone else's page only when shared
   (else 404, sums only), ranking of shared players, share toggle (POST).
   The page values mining at today's `TypePrice` and m³ (`quantity ×
   volume`), takes the skill gain as December minus the last total before
   2026 (else "since <date>").
6. Admin polish, beat entries.
7. Production rollout and the first run **before 2026-12-31**: run
   `fetch_zkill` once (all of 2026, several hours), then `build_month` for
   2025-12 and every month of 2026 - the nightly task only rebuilds the
   running and the previous month.

Not checked:

- A real zKillboard call: the code follows the current API docs
  (zkillboard.com/api/docs, read 2026-12-11: list per character with full
  ESI killmail plus `zkb.hash`/`zkb.totalValue`, 200 per page, at most 100
  pages, newest first). Try one character on dev before the rollout.
- Run time in production: about one request a second; with thousands of
  characters `fetch_zkill` (beat 01:00) may still run at the snapshot
  (04:30). The next night rebuilds the month, so it only delays kills.
- No guard against two `fetch_zkill` chains at once (only if one run takes
  over 24 hours).
- Whether corptools' `purge_old_wallet_data` is scheduled in production.
  Production still holds journal data from 2025-03, which suggests it is not.

Production figures (read-only check, 2026-12-11): 10,487 characters;
2026 character journal 11.8 M rows (9,087 characters), mining 316 k,
SkillTotalHistory 502 k, industry jobs 156 k, market orders 1.7 M,
contracts 320 k. Every source has data for every month of 2026.

## Dev instance

- Installed editable, listed in `local.py`, migration 0001 applied.
- `local.py` has both beat entries from the README; `fetch_zkill` was added
  2026-12-14, so its first night is the first real zKillboard call.
