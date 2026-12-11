# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [Unreleased]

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
