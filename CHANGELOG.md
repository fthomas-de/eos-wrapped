# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [Unreleased]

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
