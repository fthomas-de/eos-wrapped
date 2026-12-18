# Handover

Where the work on `eos-wrapped` stands, for the next session. Describes a
moment; where it contradicts the code, the code is right. At most 300 lines:
`/push` rewrites it and never appends.

Elsewhere: lasting rules and traps in `CLAUDE.md`, the history in
`CHANGELOG.md`, the user's lasting decisions in `docs/DECISIONS.md` - read
that one only when a task touches it (`grep -n <topic> docs/DECISIONS.md` or
one section), not at session start.

## State

- Version: `0.0.47`, 2026-12-18, tag `v0.0.47` (`0.0.20`, `0.0.24`,
  `0.0.25`, `0.0.33`, `0.0.34`, `0.0.36`, `0.0.41` and `0.0.42` have no tag)
- Production ran `0.0.31` on 2026-12-16; on 2026-12-18 the user called it
  "up to date" with the whole year built, the version not named. A
  zKillboard run takes about 3.5 hours, whatever is new (about one character a
  second), and the kills of 5 characters were missing after one (Open 2).
  `purge_old_wallet_data` is not scheduled there.
- Not deployed, as far as known: `0.0.32` to `0.0.47` (`0.0.47` changes
  documentation only). Prod steps for all of
  them together, before 2026-12-31 (the net worth of 2026 is only built while
  December runs):
  1. Check that aa-contacts is installed there and loads the alliance's
     contacts (asked on 2026-12-17, not answered). Without them only kills of
     the own alliance are left out, and the Status page says so.
  2. Install `v0.0.47`, `python manage.py migrate eos_wrapped` (0008 to 0011),
     `python manage.py collectstatic --noinput`, restart AA and the workers.
  3. Let a whole zKillboard run finish: `0.0.38` stores the victim, so every
     kill is fetched once more. Until then kills of blues still count.
  4. *Rebuild 2026* once (`SNAPSHOT_FORMAT` is 8). The workers must reach
     market.fuzzwork.co.uk (ore prices; until one fetch succeeded the mining
     value stays 0 ISK) and esi.evetech.net (item prices for the net worth;
     without them the running month keeps no net worth).
- What the app does: a yearly review page per main ("Wrapped") with sums,
  top lists and the net worth (Open 4) from monthly snapshots (`Stat`) of corptools data and
  zKillboard kills and losses, plus a *Highlights* card (longest streak of
  active days, most active month, biggest kill (ships only, no
  structures) and biggest loss with ship, most ships lost of one type
  (main and alts, the year added up, without capsules, shuttles and
  corvettes), biggest
  single market purchase/sale, most NPCs in a day, biggest bounty tick by
  kills and by ISK); sharing per year and a ranking: one grid of
  30 cards, records and year totals, sorted and coloured by theme (`THEMES`
  in `review.py`: PvP, PvE, mining, industry, trade, general). Every card
  counts all players with a character in the alliance now (checked on every
  view), "Anonymous" unless shared; a kill of several players
  stands once, with "+N" and a tooltip for the others; the viewer's own rows
  are marked "You", for the viewer only, and whoever is not among the ten best
  of a card sees their own row with its place below them. The values behind the
  ranking are cached (`RANKING_KEY`, with the version in it, so an update starts
  afresh), renewed after every snapshot build; names and shares are read live.
  Industry has three groups (manufacturing, reactions, research and copying),
  each ranked by the most runs of one item (`ONE_ITEM` in `review.py`; for
  research the blueprint worked on) and by the job fees; the review also shows
  all runs, jobs and the top items. The biggest sale and purchase are ranked
  too, with item and quantity.
  Kills of blues count nowhere (`alliance_contacts()` in `snapshot.py`: standing
  above 0 in the alliance's list in aa-contacts, and the own alliance). The ship of the biggest kill and loss
  links to zKillboard (in the ranking only once someone on it has shared).
  A ranking category ticked on the Settings page (`PublicRanking`, the
  keys of `LABELS` in `review.py`, for every year) names
  everyone, shared or not, always with the zKillboard link, but without a
  link to a review that is not shared.
  Cards, slides and the rows of *Highlights* stand in the order of `THEMES`, as the
  ranking does (the cards by hand in `CARDS`, a test compares the two).
  Cards and slides carry the colour of their theme, an icon with a tooltip marks the
  values of one character (`SINGLE_CHARACTER`), among them the skill points
  gained: those of the best character, not the sum. A switch on the review page, on at first, hides the
  empty categories (Bootstrap's collapse, no script of our own).
  Banner per year, the main's portrait, a symbol in every card title and
  the item's icon next to its row (EVE image server) and a story mode
  (full-screen slides: intro, highlights, one per card with data; large
  pictures of the favourite ship and the biggest kill's, the latter on the
  highlights and the PvP slide; numbers that count up, the place in the
  ranking, twelve monthly bars, a quiz about the favourite ship before the PvP
  slide, a last slide with the best places, a pilot title and a link to the
  ranking; arrows, arrow keys, mouse wheel). The ranking links back to the
  viewer's own year below the banner.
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
  All snapshot builds share one lock. The page also says whether a run is
  needed (characters whose kills all lack `victim_corporation_id`) or a rebuild (closed months
  not built or with an older `SNAPSHOT_FORMAT`) and how many kills arrived in a
  month since it was built (`late_kills`). A *Settings* page (same permission)
  chooses the alliance, makes rankings public and opens and closes
  years (`ActiveYear`): an inactive year is a 404 except for `view_status`,
  a new one starts inactive, and the menu leads to the latest active one.
  Every page shows the installed version at the bottom right (`app_version`
  in `base.html`), for everyone. A *Data basis* card on the Status page shows
  how much data the running year was built from (`source_counts()` in
  `snapshot.py`, stored per month on `SnapshotMonth.sources`): rows of each
  source added up over the months, what is owned (assets, orders, implants)
  from the build of the running month only, a dash where no month has counts.

## Open

1. **First production run before 2026-12-31** (user, by the README's
   *First run*).
   - zKillboard: the Status page (since `0.0.32`) says whether characters still
     hold kills from before the victim was stored; the next run, nightly or by *Start
     run*, fetches those from the start of the year again.
   - Then build the year: *Rebuild 2026* on the Status page, or `python
     manage.py eos_wrapped_backfill 2026` in `tmux`, which can be measured
     with `/usr/bin/time -v` (peak memory estimated 200-400 MB per month,
     not measured; with the button it is the worker's memory). Both
     overwrite months that exist; a later re-run drops mains who left the
     alliance since.
   - Once the year is built, the user posts
     `https://<auth>/eos_wrapped/2026/?story=1` in Discord (README,
     *Sharing the link*).
   - Should structures still lead the biggest kills after the rebuild: the
     victim's ship is missing (`victim_ship_type_id` null) or the SDE there
     does not know it; both count as a ship. The user has a read-only shell
     query for it (runs, kills without ship, top 5, build times).
2. **Kills of 5 characters missing on production** (reported 2026-12-16).
   The user then reported many read timeouts of zKillboard (2026-12-17), the
   likely cause. Since `0.0.42` a request without an answer is tried twice with
   60 seconds each, and a complete run tries up to 30 missing characters once
   more by itself. Look at *Last errors* on the Status page after the first run
   with it. Once the characters are fetched, *Rebuild 2026*, or their kills from
   closed months stay out of the review.
3. **January 2027**: the menu stays on 2026 until someone presses *Activate*
   for 2027 on the Settings page; 2027 appears there from 1 January. Its
   pictures are in place. *Rebuild <year>* then works on 2027, not on 2026.
4. Net worth (unreleased, 2026-12-17): must be built on production while
   December is running, so before 2026-12-31: after that, December is closed
   and keeps whatever it had. The workers must reach `esi.evetech.net`. On
   dev 2026-12 was built with it on 2026-12-17 (from the shell, about 149
   billion ISK for E 'o, the Hel valued by its adjusted price), the card and
   the ranking card seen in Chrome in the dark theme. Not seen: the story
   slide, the light theme, a phone. Check on production: the total of a known player, how much counts
   as 0 ISK (abyssal modules have no average price), the pilot title
   "Magnate" (not checked against the game's own titles).
5. Market values, after the rebuild on production: look at "Sold", "Bought",
   the biggest purchase and sale. Since `0.0.34` purchases are read from
   `market_escrow`, only those with an item (numbers in `docs/DECISIONS.md`,
   *Trade*), so "Bought" is rather too low. The
   biggest sale and purchase are in the ranking since `0.0.42`: check there that
   item and quantity look right. aa_dev has no such entries. Look at the mining value too:
   aa_dev has no ore price stored, so the fetch is covered by tests only as
   far as known.
6. After the rollout: watch the Status page and `log/extensions.log`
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
   a big fleet kill not seen. `tooltips.js` has no automated test.
   The "You" mark was seen on dev in the dark theme, on rows shared and not;
   a kill under someone else's name and a light theme not.
   The industry cards (0.0.43) were not looked at in a browser, neither in the
   ranking nor on the review and its slides: aa_dev has no industry jobs or job
   fees, so tests only. Check on production:
   - the fees of research and copying, above all invention: `SCIENCE_REF_TYPES`
     in `review.py` takes every research ref_type of the journal, but under
     which of them invention is booked was not verified;
   - jobs, runs and products are thin, and stay so (user, 2026-12-18, only
     documented): corptools stored 121,386 of the 269,628 jobs of 2026 whose
     fee is in the journal, none of E 'o's (boosters and reactions, delivered
     soon after), because it asks ESI without `include_completed`. The fees
     are complete. Details in `docs/DECISIONS.md`, *Industry*. Jobs paid by a
     corporation wallet are missing on top;
   - the long card titles on a phone.
   Icons of blueprints come from `item_icon_url`, which goes by the English
   name ending in "Blueprint" or "Reaction Formula".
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
   cards with values.
   The ranking took 6.8 seconds of computing on production with `0.0.31`, 6.3
   of them in the database; about 3 of the 10 seconds the user counted are not
   explained. Measure again after the rollout. If much is left, look outside the
   computing (template, the rest of Auth, the browser). The renewal of the
   cache by a real build, and a viewer's own row below ten others, are covered
   by tests; the row was seen on dev with a sample row put in by script, dark
   theme only. The notes of the Status page were seen on dev in yellow only.
   "Run needed" can stay for a character whose old killmails zKillboard no
   longer lists: no run completes those.
   The switch (0.0.35) was seen on dev in both themes, the final order of the
   buttons in the dark one, with a shared review. Not seen: a real phone, and
   the label "Only you can see this page", covered by a test.
   Of `0.0.38` the hint in the ranking, the icons on the Settings page, the
   link on the last slide and the two yellow notes of the Status page were seen
   on dev in the dark theme. Not seen: the note about missing contacts, the
   tooltips opened, the links followed, the light theme, a phone.
   The *Data basis* card (0.0.46) was seen on dev in the dark theme with only
   2026-12 in format 8; light theme, a phone and production amounts not.
   The version at the bottom (0.0.39) was seen on dev on the Settings page in
   the dark theme; the other three pages are covered by a test.
   *Mined volume* (0.0.40) was seen on dev empty only; it is covered by tests.
   The filter for blues worked on dev on 2026-12-17: the one kill, of the own
   alliance, is gone from the review since its victim is stored, its loss stays.
   Standings change: whoever is blue at the build is left out for the whole
   year, so a rebuild can change closed months.
7. Story mode, seen on dev only:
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
     bounty data, so they first show with production amounts.
   - `0.0.33` (counting numbers, bars, places, quiz, pilot title, smaller
     *Highlights* and *PvP* slides): what was looked at in a browser is not
     recorded here. Look at the story with production amounts before the link
     is posted.
   - The order of the ranking (0.0.44) was read off the page on dev, cards and
     slides; the story was not clicked through in it.
   - Not looked at under `prefers-reduced-motion`.
   - The intro has its own pictures since 0.0.23, landscape and, on an
     upright screen, portrait. Looked at with both years at 1600 x 900 and
     375 x 812, not on a real phone; on a narrower phone the lettering may
     touch the edge. The arrows at the sides are hard to see on the pictures,
     and the portrait covers part of "SYSTEMS VISITED" in 2027's landscape
     picture. The user knows both and has not asked for a change.
   - The fade-in of the slides (jerk fixed in 0.0.23) was measured in a
     browser, forwards and back; no automated test covers it.
8. Pictures exist for 2026 and 2027 only; the user removed 2025 and 2028 on
   purpose. A year without them shows the page header and the plain gradient.
   A new year needs three files in `static/eos_wrapped/`:
   `banner-<year>.webp` (2000 x 500), `intro-<year>.webp` (3840 x 2160, never
   scaled down, WebP quality 90, about 0.8 MB) and
   `intro-portrait-<year>.webp` (9:16; like the banner about 0.2 MB, quality
   85-88), then `collectstatic` and a CHANGELOG entry. Files copied in from
   Windows bring `*:Zone.Identifier` files along: delete them before the
   commit (one named `...ica:Zone.Identifier` lies there untracked, not ours). The browser shows the old picture until a hard reload (Ctrl+F5).
9. Known limit: three characters zKillboard always fails on, in a row,
   stop the run at the same place every night (six pauses, then stop).
   *Fetch missing* gets past them, at most 30 characters per click.
10. Tooling: `aa-test` without `EOS_TEST_DB` used `test_myauth` and
   `--fresh` dropped it; run with `EOS_TEST_DB=test_eos_wrapped` until
   `aa-test` derives the name from the repo (aa-app-skills).

Ideas for later are in `docs/DECISIONS.md`, section *Later*.

## Dev instance

- Installed editable, listed in `local.py` with both beat entries,
  migrations 0001-0011 applied (2026 active, no public category),
  `collectstatic` run up to `0.0.36` (no new static files since). Celery beat
  does not run on dev (only a worker), so nothing fires on its own.
- The dev server (`http://127.0.0.1:8000`, inside WSL; the user is logged
  in there in Chrome) and two Celery workers, started 16:45 and 18:12 CET, were
  up on 2026-12-17. The server showed the code of `0.0.45`; the workers run code
  older than `0.0.43`: restart them before a build, or it stores an old format
  and renews the cached ranking under an old key. New static files need `collectstatic` before the page renders them
  (manifest storage); a new template tag module needs a server reload.
- Alliance "Invidia Gloriae Comes" configured, 5 characters, 159 contacts in
  aa-contacts. All snapshots 2025-12 to 2026-12 were rebuilt on 2026-12-18 at
  09:33 UTC in format 5 (by whom unknown, likely the old workers), so the
  Status page asks for a rebuild (format 8). No industry jobs or job fees.
  `ZkillKill` holds 2 rows with their victim, the kill and the loss of one
  killmail within the alliance. The last run (16:38 UTC) went through. No ore
  prices. E 'o (user 2) has shared 2026.
- Test runs log into the dev instance's `log/extensions.log` too
  (`build_snapshot` lines for 2027-01 and similar come from tests).
