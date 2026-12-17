# Working on eos-wrapped

A yearly review per player ("this was your year") for Alliance Auth 5.2+,
read from corptools and zKillboard and stored as a monthly snapshot.
`README.md` says what the app does; this file says how to work on it;
`docs/HANDOVER.md` says where the work currently stands.

## Where things are

| | |
|---|---|
| This app | `eos_wrapped/` in this repo |
| Tests | `eos_wrapped/tests/` |
| Translations | `eos_wrapped/locale/` |
| AA instance, Python, database | see `## AA environment` (machine-specific, usually in `~/.claude/CLAUDE.md`) |

Everything runs from the Alliance Auth instance, not from the app directory.

## Commands

A bare `python` below means the Python from `## AA environment`.

```bash
aa-test eos_wrapped                         # whole suite, quiet
aa-test eos_wrapped.tests.<module>          # one module
aa-test eos_wrapped --fresh                 # rebuild the test database first
python manage.py makemigrations eos_wrapped
python manage.py collectstatic --noinput
```

`aa-test` wraps `manage.py test` and drops the DEBUG/INFO lines Alliance
Auth's console logging adds, nothing else - a real traceback, `WARNING` or
`ERROR` still comes through. It uses a test database of its own per project (`test_<repo name>`, via
`EOS_TEST_DB`; set it yourself for a second session in the same project) and
keeps it (`--keepdb`);
`--fresh` rebuilds it, and the suite at `/commit` always runs fresh. No
`--parallel`: with `--keepdb` it saves little, does not migrate its clone
databases and hangs on a failing subtest.

## Release

Read by the skills `/commit` and `/push`; the same shape in every app.
Commands run from the AA instance. Translation tests carry
`@tag("translations")`: between commits the catalogues describe the last
commit, so the suite leaves them out.

- App: `eos_wrapped`
- Version file: `eos_wrapped/__init__.py`
- Changelog section: `[Unreleased]`
- Tests while working: `aa-test eos_wrapped.tests.<module>`
- Suite without translation tests: `aa-test eos_wrapped --fresh --exclude-tag translations`
- Checks: `python manage.py makemigrations eos_wrapped --check --dry-run`
- Translations: as in `## Translations` - makemessages, fill every `.po`,
  `msgfmt --check`, compilemessages, `.mo` newer than `.po`
- Translation tests: `aa-test eos_wrapped --tag translations`

## The dev database

`aa_dev` is irreplaceable: it holds ESI data that cannot be fetched again.
It has only a handful of characters - for amounts and run times, production
is the reference, not the dev database.

- Never delete with a range filter on a model other apps hang off - a
  cascade on `EveCorporationInfo` takes corptools' wallet journal with it.
- Address rows by explicit id lists, and write the previous values out first.
- Foreign apps (Alliance Auth, corptools, ...): read their models, never
  change their schema or their rows beyond what a seed of our own created.
  The app's code never writes to their tables at all, not through their
  tasks either: data missing there gets a model of our own.

## Data

- Aggregate in the database (`values()` + `annotate()`, i.e. GROUP BY),
  never by looping over journal rows in Python: production has about 12
  million character journal rows a year.
- corptools' `purge_old_wallet_data` deletes "NPC" journal entries after
  `wallet_journal_retention_days` (default 365), among them
  `daily_goal_payouts` and `structure_gate_jump` (`WALLET_NPC_TYPES` in
  `corptools/task_helpers/housekeeping_tasks.py`). That is why snapshots are
  stored per month and a closed month is never recomputed on its own, only
  by hand (`build_year`, `eos_wrapped_backfill`).
- A change to what `build_month()` stores adds one to `SNAPSHOT_FORMAT`
  (`models.py`): the Status page then asks for a rebuild. Without it nobody
  learns that the closed months lack the new value. A new column of
  `ZkillKill` starts null and takes the place of `victim_corporation_id` in the
  checks for complete rows in `fetch_character()` and on the Status page.

## Code

Comments say **why**, not what. A comment that restates the line is noise; a
comment that names the fault the line prevents keeps it from coming back.

English everywhere in the code, including comments and docstrings.

Templates use the Alliance Auth standard style unchanged: its Bootstrap 5
classes, its bundles, `{% load sri %}` with `{% sri_static %}` for our own
scripts. No custom theme (one exception: the story mode, see
`docs/DECISIONS.md`). Prefer an Alliance Auth or corptools pattern over
inventing one.

JavaScript and CSS live in `eos_wrapped/static/eos_wrapped/`, never inline in a
template - `sri_static` cannot hash inline code, and `collectstatic` has to
see the file. Run `collectstatic` after every change to them.

## Tests

Every change gets a test, and every new test gets checked against the broken
version: put the fault back, run the test, confirm it fails, restore the
file. A test that passes against the broken code tests nothing.

Test users get no password, and tests log in with `force_login`. Django
hashes a password with PBKDF2 at about 0.2 seconds a user.

A test that reads or saves `WrappedConfiguration` inherits from
`SnapshotTestCase` or carries `@override_settings(SOLO_CACHE=None)`:
django-solo caches the singleton in the instance's Redis, which the test run
shares, so a test would otherwise overwrite the dev instance's configuration
and read it instead of its own.

The same holds for the locks of `fetch_zkill` (`LOCK_KEY`) and of the
snapshot builds (`SNAPSHOT_LOCK_KEY`), both in the default cache: a test
that runs one of the tasks or renders the Status page carries
`@override_settings(CACHES=<LocMemCache>)` and clears the cache in
`setUp`, or it blocks or releases the dev instance's real run. The values
of the ranking (`RANKING_KEY`) live there too: a test that renders it
inherits from `ReviewTestCase`.

## Translations

Seven catalogues, as in eos-tax: `de`, `es`, `fr_FR`, `it_IT`, `ko_KR`, `ru`,
`zh_Hans`. They are only touched at a commit. Plural forms: de/es/fr/it 2,
ko/zh 1, ru 3. `makemessages` and `compilemessages` run from `eos_wrapped/`,
through the instance's `manage.py` by path, with the locales named (`-a`
does nothing).

- EVE jargon stays English in every language: Corporation, Alliance,
  Character, Main, ...
- A `#, fuzzy` entry is not compiled by msgfmt, and gettext's guess is
  usually wrong. Read every one.
- After `compilemessages`, check that the `.mo` files are newer than their
  `.po` - a command chained behind a non-zero exit never runs, silently.
- Fill `.po` files with the Edit tool; `msgfmt --check -o /dev/null <file>`
  after any bulk edit.
- `makemessages` without `--no-location`: the flag strips every `#:` line
  from all catalogues at once.
- A `%` in a translatable text breaks the catalogues; Korean: never write a
  bare `%` the msgid does not have.

## Committing

Commits and pushes only go through the skills `/commit` and `/push`, never
unasked; both read `## Release` above. While working on a feature, run only
the affected test modules - the full suite runs at `/commit`.

`CHANGELOG.md` is written along with every change, unasked, under
`[Unreleased]`. An entry says what was wrong and why the fix is the fix.

## Editing files

Write patch scripts with the Write tool and run them by path - never build
them with shell heredocs: an apostrophe or a backtick gets executed by bash
before Python sees the text. Every patch script asserts its anchor occurs
exactly once before it replaces anything. For a small, unambiguous change the
Edit tool is one step instead of two - use it.

If a hook refuses the file tools on the `\\wsl.localhost\...` share, write
the file to a Windows path and copy it in through `wsl.exe` (`cp` from
`/mnt/c/...`).

## Keeping a session cheap

Every request re-sends the whole conversation, so a long session costs
several times what the same work costs in a fresh one. One session per
topic; start a new one when the subject changes.
