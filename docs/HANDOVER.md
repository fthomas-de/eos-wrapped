# Handover

Where the work on `eos-wrapped` stands, for the next session. Describes a
moment; where it contradicts the code, the code is right. At most 300 lines:
`/push` rewrites it and never appends.

Elsewhere: lasting rules and traps in `CLAUDE.md`, the history in
`CHANGELOG.md`, the user's lasting decisions in `docs/DECISIONS.md` - read
that one only when a task touches it (`grep -n <topic> docs/DECISIONS.md` or
one section), not at session start.

## State

- Version: `0.0.31`, 2026-12-16, tag `v0.0.31` (`0.0.20`, `0.0.24` and
  `0.0.25` have no tag)
- Production was installed as `0.0.7` on 2026-12-14. On 2026-12-16 the user
  reported a zKillboard run there (duration 3:24, unit not said) and that
  the top two entries of the ranking were still there after it, later that
  the kills of 5 characters are still missing (Open 2). The version it runs
  now was not said; ask. `purge_old_wallet_data` is not scheduled
  there.
- Not known to be deployed: `0.0.8` to `0.0.31`. Prod steps, all at once:
  install `v0.0.31`, `python manage.py migrate eos_wrapped` (0002 to 0007;
  0005 activates 2026, without it no year opens), `collectstatic` (banners,
  intro pictures, `banner.css`, `story.js`, `story.css`, `ranking.js`,
  `status.js`),
  restart AA, workers and beat (the workers need the new tasks `build_year`
  and `fetch_missing`), then give
  `eos_wrapped | general | Can view the zKillboard and snapshot status`
  to the admins. The first zKillboard run on `0.0.31` fetches every
  character from 2026-01-01 again once (killmails without zKillboard's solo
  mark do not count as had, also those a version from `0.0.12` on fetched)
  and fills in the mark and the victim's ship. Only after it *Rebuild 2026*
  (see Open 1): it counts the solo kills (0 until then), takes the structures
  out of the biggest kills, stores the killmail that merges a fleet kill
  into one row, that of the biggest loss for its zKillboard link, the
  favourite Ansiblex routes and the losses per ship type (`pvp_lost_ships`,
  new in `0.0.29`: a year built before it needs another rebuild, or the
  card *Most ships lost of one type* stays empty or short). A
  zKillboard run alone changes nothing in the ranking, and the nightly build
  only the running and the previous month. No ranking category is public
  after the install: tick them on the Status page (card *Public rankings*).
- What the app does: a yearly review page per main ("Wrapped") with sums
  and top lists from monthly snapshots (`Stat`) of corptools data and
  zKillboard kills and losses, plus a *Highlights* card (longest streak of
  active days, most active month, biggest kill (ships only, no
  structures) and biggest loss with ship, most ships lost of one type
  (main and alts, the year added up, without capsules, shuttles and
  corvettes), biggest
  single market purchase/sale, most NPCs in a day, biggest bounty tick by
  kills and by ISK); sharing per year and a ranking: one grid of
  24 cards, records and year totals, sorted and coloured by theme (`THEMES`
  in `review.py`: PvP, PvE, mining, industry, trade, general). Every card
  counts all players, "Anonymous" unless shared; a kill of several players
  stands once, with "+N" and a tooltip for the others; the viewer's own rows
  are marked "You", for the viewer only. The ship of the biggest kill and loss
  links to zKillboard (in the ranking only once someone on it has shared).
  A ranking category ticked on the Status page (`PublicRanking`, the
  keys of `LABELS` in `review.py`, for every year) names
  everyone, shared or not, always with the zKillboard link, but without a
  link to a review that is not shared.
  Banner per year, the main's portrait, a symbol in every card title and
  the item's icon next to its row (EVE image server) and a story mode
  (full-screen slides: intro, highlights, one per card with data; large
  pictures of the favourite ship and the biggest kill's, the latter on the
  highlights and the PvP slide; arrows, arrow keys, mouse wheel).
  `/eos_wrapped/<year>/`
  leads everyone to their own review of that year, `?story=1` starts the
  story on every visit. The year's banner at the top of Alliance Auth's
  dashboard (`dashboard_story`, order -1) links there for who has
  `basic_access` and data for the latest active year. Numbers use dots as
  thousands separator in every language (filter `dotted`). A *Status* page
  (permission `view_status`) shows the zKillboard run, characters up to
  date and missing, the last errors and when each month was built, and
  shows a progress bar while a run goes on or is paused (`status.js` fetches
  the page every 15 seconds and swaps the card in; steps of one batch, 30
  characters), and starts the jobs by hand: *Start run* (`fetch_zkill`), *Fetch missing*
  (`fetch_missing`: the characters the latest run left out, each once, at
  most 30 per click, shown only after a run with characters missing) and
  *Rebuild <year>* (`build_year`, asks first). The first two share a lock.
  All snapshot builds share one lock. The card *Years* there opens and closes
  years (`ActiveYear`): an inactive year is a 404 except for `view_status`,
  a new one starts inactive, and the menu leads to the latest active one.

## Open

1. **First production run before 2026-12-31** (user, by the README's
   *First run*).
   - zKillboard: the first run on `0.0.7` fetched 84,908 killmails in 25
     minutes, then three read timeouts in a row stopped it. Those rows lack
     the solo mark, so the next run on `0.0.31` takes every character from
     the start of the year again (25+ minutes, pauses instead of stopping on
     timeout streaks).
   - On `0.0.7` there is no lock: a start by hand must not overlap the
     01:00 beat run.
   - After the install the run can be started with *Start run* on the
     Status page.
   - Then build the year: *Rebuild 2026* on the Status page, or `python
     manage.py eos_wrapped_backfill 2026` in `tmux`, which can be measured
     with `/usr/bin/time -v` (peak memory estimated 200-400 MB per month,
     not measured; with the button it is the worker's memory). Both
     overwrite months that exist; a later re-run drops mains who left the
     alliance since.
   - Once the year is built, the user posts
     `https://<auth>/eos_wrapped/2026/?story=1` in Discord (README,
     *Sharing the link*); it needs `0.0.16` or later on production.
   - Should structures still lead the biggest kills after the rebuild: the
     victim's ship is missing (`victim_ship_type_id` null) or the SDE there
     does not know it; both count as a ship. The user has a read-only shell
     query for it (runs, kills without ship, top 5, build times).
2. **Kills of 5 characters missing on production** (reported 2026-12-16).
   The cause is not known: the user was asked for the lines of these
   characters under *Last errors* on the Status page. *Fetch missing* tries
   them again but does not help if they fail the same way every time; on a
   read timeout, a longer `TIMEOUT` in `zkill.py` is the next thing to try.
   Characters missing without an error were probably never tried. Once they
   are fetched, *Rebuild 2026*, or their kills from January to October stay
   out of the review.
3. **January 2027**: the menu stays on 2026 until someone presses *Activate*
   for 2027 on the Status page; 2027 appears there from 1 January. Its
   pictures are in place. *Rebuild <year>* then works on 2027, not on 2026.
4. Market highlights, not verified: aa_dev has no `market_transaction`
   entries. Not known whether fills of one's own buy orders are booked as
   `market_transaction` or `market_escrow`, nor how often corptools filled
   the item text into `reason`. The user was given a read-only shell query
   for production (counts per ref_type, with text, positive/negative in
   2026); decide after its numbers.
   Until then the ranking leaves the biggest purchase and sale out
   (`RANKED_RECORDS` in `review.py`); the review page shows them. The
   ranking's "Sold" and "Bought" (0.0.31) read `market_transaction` too:
   "Bought" is too low if fills of own buy orders are booked as escrow.
5. After the rollout: watch the Status page and `log/extensions.log`
   (`eos_wrapped` lines); look at the page with production amounts. The
   Status page was seen in Chrome on dev (2026-12-16), without *Fetch
   missing*: it shows only after a run with characters missing, so the button
   is covered by tests only. Two real zKillboard runs went through on dev on
   2026-12-16 (13:54 and 15:21 UTC, 5 characters, about 10 seconds, no
   errors), and all months were rebuilt right after the second; who started
   them, and whether by the buttons, is not known. The rebuild question was
   looked at as a static copy only; the tests mock the queue.
   The progress bar (0.0.28) was looked at with sample values only, and
   `status.js` run against a stub of `fetch` in a browser (running, paused,
   server down, end of the run): no automated test, not seen with a real
   run. After *Start run* the page needs one reload by hand if the worker has
   not begun yet.
   The dashboard banner (0.0.28) was seen on dev in the dark theme and
   clicked; at 375 px width its button covers part of the picture. Not seen:
   a real phone, the light theme, the plain card of a year without a banner.
   The icons (0.0.18) were looked at as a static copy with sample data from
   the test database only; the ship next to the biggest kill and loss
   appears once the zKillboard run and the rebuild have filled it in.
   The merged kills and their tooltip (0.0.19) were looked at with sample
   rows only, by mouse; touch and keyboard not tried, and the names line of
   a big fleet kill not seen. `ranking.js` has no automated test.
   The "You" mark was seen on dev in the dark theme, on rows shared and not;
   a kill under someone else's name and a light theme not.
   The five ranking cards of `0.0.27` were seen on dev empty only ("Nobody
   yet."): aa_dev has no such data. The cards for manufacturing and reactions
   count the character wallet only and may stay thin on production when jobs
   are paid by corporation wallets (on dev all 104 manufacturing entries are);
   look at them after the rollout.
   *Most ships lost of one type* (0.0.29) was checked as HTML only, on dev
   with sample rows rolled back: not looked at in a browser. On dev the card
   stays empty, the only loss there is a shuttle.
   The zKillboard links and the *Years* card (0.0.23) were looked at as static
   copies in the light theme; no link was followed and no year switched in a
   browser, both are covered by tests.
   The public categories (0.0.30) were ticked, saved and looked at on dev in
   the dark theme, but only with a player who has shared: the row of one who
   has not (name, no link) is covered by tests only.
   The themed ranking and the grouped *Public rankings* card (0.0.31) were
   seen on dev in the dark theme. Not seen: the light theme, a phone, the
   "Public" badge on a coloured header (light since 0.0.31), the two trade
   cards with values. The ranking page now always sums up all players; its
   run time with production amounts is not measured.
6. Story mode, seen on dev only:
   - `story.js` (first-visit start, arrow keys, mouse wheel, replay) has
     no automated test - the Django tests run no JavaScript. The wheel
     handler was checked against a stub of the carousel in a browser
     (scroll first, one slide per gesture, sideways swipe), not yet with a
     real mouse or touchpad. The start logic (first visit, `?story=1`,
     blocked storage) was checked against a stub in Node only, and the
     link through the EVE SSO login not at all.
   - Highlights card and slide checked only server-side on dev (Claude in
     Chrome refused 127.0.0.1 then; since 2026-12-16 it opens it). The three
     ratting highlights (0.0.13) are covered by tests only: aa_dev has no
     bounty data, so they first show with production amounts. Since
     `0.0.29` the slide holds one more figure; whether it still fits
     without scrolling was not looked at.
   - The PvP slide with the biggest kill (0.0.26) was looked at with sample
     values at 1536 x 695, where it scrolls a little; not on a phone, and
     not with a real ship (dev's snapshot has none until a rebuild). A long weapon
     name moves the weapon to a second line. Solo kills (0.0.27) add a fifth
     figure to it; not looked at since.
   - Not looked at under `prefers-reduced-motion`.
   - The intro has its own pictures since 0.0.23, landscape and, on an
     upright screen, portrait. Looked at with both years at 1600 x 900 and
     375 x 812, not on a real phone; on a narrower phone the lettering may
     touch the edge. The arrows at the sides are hard to see on the pictures,
     and the portrait covers part of "SYSTEMS VISITED" in 2027's landscape
     picture. The user knows both and has not asked for a change.
   - The fade-in of the slides (jerk fixed in 0.0.23) was measured in a
     browser, forwards and back; no automated test covers it.
7. Pictures exist for 2026 and 2027 only; the user removed 2025 and 2028 on
   purpose. A year without them shows the page header and the plain gradient.
   A new year needs three files in `static/eos_wrapped/`:
   `banner-<year>.webp` (2000 x 500), `intro-<year>.webp` (3840 x 2160, never
   scaled down, WebP quality 90, about 0.8 MB) and
   `intro-portrait-<year>.webp` (9:16; like the banner about 0.2 MB, quality
   85-88), then `collectstatic` and a CHANGELOG entry. Files copied in from
   Windows bring `*:Zone.Identifier` files along: delete them before the
   commit. The browser shows the old picture until a hard reload (Ctrl+F5).
8. Known limit: three characters zKillboard always fails on, in a row,
   stop the run at the same place every night (six pauses, then stop).
   *Fetch missing* gets past them, at most 30 characters per click.
9. Tooling: `aa-test` without `EOS_TEST_DB` used `test_myauth` and
   `--fresh` dropped it; run with `EOS_TEST_DB=test_eos_wrapped` until
   `aa-test` derives the name from the repo (aa-app-skills).

Ideas for later are in `docs/DECISIONS.md`, section *Later*.

## Dev instance

- Installed editable, listed in `local.py` with both beat entries,
  migrations 0001-0007 applied (2026 active, no public category), `collectstatic` run for
  `0.0.28` (`0.0.29` to `0.0.31` have no new static files).
  Celery beat does not run on dev (only a worker), so nothing fires on its
  own.
- The dev server (`http://127.0.0.1:8000`, inside WSL; the user is logged
  in there in Chrome) and the Celery worker were both up on
  2026-12-16; the worker was started that day at 11:41 CET and runs code
  from before the solo mark and the losses per ship type, so restart it
  before starting any job. New static files need
  `collectstatic` before the page renders them (manifest storage); a new
  template tag module needs a server reload.
- Alliance "Invidia Gloriae Comes" configured, 5 characters. The snapshots
  2025-12 to 2026-12 were rebuilt on 2026-12-16 at 15:21 UTC, with data in
  2026-01, -09 and -10. Main E 'o (user 2) has a biggest kill with ship and
  killmail, but a biggest loss without killmail and no solo kills:
  `ZkillKill` holds 2 rows (killmail 132833840), both still without `solo`
  after the run of 15:21. Restart the worker, then *Start run* and *Rebuild
  2026* fill them in. E 'o has shared 2026. 2 `ZkillRun` rows.
- Test runs log into the dev instance's `log/extensions.log` too
  (`build_snapshot` lines for 2027-01 and similar come from tests).
