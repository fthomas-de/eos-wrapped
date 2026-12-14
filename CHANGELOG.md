# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [Unreleased]

## [0.0.5] - 2026-12-14

### Added

- Snapshot category activity: active days, active hours, and active hours
  per weekday and hour (EVE time) for the favourite time. There is no login
  history, so activity is read from what only happens while playing:
  journal spending except the sales tax (charged when an order fills, also
  offline), bounties, mission rewards and daily goals, killmails, industry
  job starts, and mining (date only, so days only). An hour with two alts
  online counts once, so activity is stored on the main.

## [0.0.4] - 2026-12-11

### Added

- Kills and losses from zKillboard (`zkill.py`): one list per character,
  which carries the whole killmail, so ship, weapon, time and value need no
  ESI call per kill. A run looks back a week past the newest stored
  killmail, because killmails reach zKillboard days after the fight, and
  stores all pages at once, so a failed page leaves nothing half-done.
  About one request a second, a project User-Agent, Retry-After honoured.
- Task `fetch_zkill`: a chain of small batches (30 characters, about half a
  minute each), each queuing the next, so zKillboard never keeps more than
  one worker busy; staggered countdowns were left out because Redis holds
  ETA tasks in the worker and delivers them twice past its visibility
  timeout. A zKillboard error ends the chain until the next run. Beat entry
  in the README.
- Snapshot categories PvP: kills, losses, ISK destroyed and lost, and kills
  per ship and per weapon flown. Two alts on one killmail would count it
  twice, so PvP counts once per main via `killmail_id` and is stored on the
  main.

## [0.0.3] - 2026-12-11

### Added

- `build_month(year, month)` (`snapshot.py`) replaces one month's snapshot
  in a single transaction, so a failed run leaves the old month intact and
  other months are never touched. Included are mains with a character in
  the configured alliance now, with all their characters; no alliance
  configured means no one.
- Category ISK earned: positive character journal amounts per ref_type,
  summed in the database; `player_donation` and
  `corporation_account_withdrawal` are left out, since transfers between
  alts would count the same ISK twice.
- Categories ISK spent (negative amounts per ref_type, transfers left out),
  ratting, mission and daily goal ISK (net per character), and the counts
  of missions, daily goals and Ansiblex jumps. All journal metrics come
  from one GROUP BY per month, since the journal is by far the largest
  source (about 1 million rows a month in production).
- Categories mining (quantity per ore type; the page values it at today's
  price), industry (jobs and runs per activity, runs per product of
  manufacturing and reactions; cancelled and reverted jobs produced
  nothing) and contracts (count and ISK per type, finished only). A
  contract between two alts is on both characters, so contracts count once
  per main via `contract_id` and are stored on the main.
- Categories skills (each character's last `total_sp + unallocated_sp` in
  the month, one subquery per character) and NPC kills per type from the
  bounty messages. The year's skill gain needs the last total before the
  year, so the first run has to build December 2025 too.
- Task `build_snapshot`: rebuilds the running and the previous month only -
  ESI delivers late, and older months must keep what corptools may since
  have purged. Beat entry in the README.

## [0.0.2] - 2026-12-11

### Added

- Models and migration 0001: `Stat` (one aggregated value per month, main,
  character, metric and item; value as a whole number), `Share` (one per user
  and year), `ZkillKill` (one row per killmail and character - the main can
  change, so a main counts a killmail once via its distinct killmail ids),
  and `WrappedConfiguration` (django-solo) holding the one alliance whose
  current members are included. Permission `basic_access`. All registered in
  the admin. New dependency `django-solo`, as in eos-tax.

## [0.0.1] - 2026-12-11

### Added

- Project skeleton: package `eos_wrapped`, app config, README, licence.
